"""
Worker de radicación — corre en el servidor (VPS) junto al bot.

Recibe consultas desde el dashboard (vía /api/consultas de Vercel, con token),
las pone en cola y las ejecuta UNA a la vez con bot/sie_bot.py (Playwright).
Al terminar, el bot publica los resultados en el dashboard.

Endpoints (todos exigen el header x-token = WORKER_TOKEN):
  GET  /salud
  GET  /consultas                 últimas consultas (estado, progreso)
  POST /consultas                 nueva consulta
  GET  /consultas/{id}            detalle + log
  GET  /consultas/{id}/excel      descarga el Excel generado
  POST /consultas/{id}/cancelar   cancela (en cola o corriendo)
  GET  /consultas?tipo=liquidacion   actualizaciones de la liquidación LMA (misma cola)
  GET  /liquidacion?anio=         liquidación LMA por contrato, régimen y mes (prefacturas del SIE)
  POST /liquidacion/actualizar    pone en cola la actualización desde el SIE (bot/liquidacion.py)
"""
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing, contextmanager
from zoneinfo import ZoneInfo
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

RAIZ = Path(__file__).resolve().parent.parent
BOT = RAIZ / "bot"
DATOS = Path(os.getenv("RADICACION_DATOS") or BOT / "worker_datos")   # las pruebas usan una carpeta temporal
DATOS.mkdir(exist_ok=True)
DB = DATOS / "consultas.db"
CATALOGO = DATOS / "contratos.json"

load_dotenv(BOT / ".env")
TOKEN = os.getenv("WORKER_TOKEN", "")
sys.path.insert(0, str(BOT))
import rips_json  # noqa: E402  (convertidor plano → JSON Res. 2275)
from modalidad import mes_factura  # noqa: E402  (Cápita / PGP: mes de la factura que trae cada mes de atención)
from seguridad import Seguridad, enviar_correo  # noqa: E402
from frecuencia import Frecuencia, ultimos_por_regimen  # noqa: E402
import caida_sie as CAIDA  # noqa: E402  (el SIE caído no es una falla de la consulta)
PY = str(BOT / ".venv" / "bin" / "python")

app = FastAPI(title="Radicación worker", docs_url=None, redoc_url=None)
_lock = threading.Lock()
SEG = Seguridad(DATOS / "seguridad.db")
FREC = Frecuencia(DATOS, BOT)


def _ip(request):
    return (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else ""))


@app.middleware("http")
async def _vigilar(request: Request, call_next):
    # Vercel siempre llama con el token correcto: cualquier 401 aquí es alguien de afuera probando el servidor
    resp = await call_next(request)
    if resp.status_code == 401:
        try:
            SEG.registrar("token_invalido_servidor", ip=_ip(request), ruta=request.url.path,
                          detalle=f"{request.method} directo al servidor (puerto 8443)",
                          agente=request.headers.get("user-agent", ""))
        except Exception:
            pass
    return resp


_hay_trabajo = threading.Event()
_proceso = {"id": None, "popen": None}


# ------------------------------------------------------------------ base de datos
# Cada operación abre su conexión y SIEMPRE la cierra (antes se acumulaban conexiones abiertas
# hasta agotar el límite de 1024 archivos del proceso y el servicio dejaba de responder).
@contextmanager
def db():
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def q1(sql, params=()):
    with db() as con:
        return con.execute(sql, params).fetchone()


def qall(sql, params=()):
    with db() as con:
        return con.execute(sql, params).fetchall()


def _iniciar_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS consultas(
            id TEXT PRIMARY KEY, creada TEXT, usuario TEXT, anio INTEGER, meses TEXT,
            contratos TEXT, sin_soportes INTEGER, estado TEXT, total INTEGER, hechos INTEGER,
            actual TEXT, inicio TEXT, fin TEXT, excel TEXT, resumen TEXT, log TEXT)""")
        cols = {r[1] for r in con.execute("PRAGMA table_info(consultas)")}
        if "regimenes" not in cols:
            con.execute("ALTER TABLE consultas ADD COLUMN regimenes TEXT DEFAULT 'RS'")
        # reintentos automáticos: n.º de intento, consulta original y hora mínima para correr
        # espera_sie: el intento anterior falló porque el SIE no respondía; hora desde la que no responde
        for col, tipo in (("intento", "INTEGER DEFAULT 1"), ("reintento_de", "TEXT"), ("no_antes", "TEXT"),
                          ("espera_sie", "TEXT")):
            if col not in cols:
                con.execute(f"ALTER TABLE consultas ADD COLUMN {col} {tipo}")
        # tipo de trabajo en la misma cola (una sola sesión del SIE a la vez): radicación o liquidación LMA
        if "tipo" not in cols:
            con.execute("ALTER TABLE consultas ADD COLUMN tipo TEXT DEFAULT 'radicacion'")


_iniciar_db()


def ahora():
    """Hora actual CON zona horaria (el navegador la convierte bien a la hora local)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


_TZ_ANTIGUA = ZoneInfo("Europe/Berlin")   # las horas guardadas antes del 8-oct no traían zona (hora del VPS)


def _con_zona(t):
    if not t or not isinstance(t, str) or len(t) < 19 or t[19:20] in ("+", "-", "Z"):
        return t
    try:
        return datetime.fromisoformat(t).replace(tzinfo=_TZ_ANTIGUA).isoformat(timespec="seconds")
    except ValueError:
        return t


def fila(r, con_log=False):
    d = dict(r)
    for k in ("creada", "inicio", "fin", "espera_sie"):
        d[k] = _con_zona(d.get(k))
    d["meses"] = json.loads(d["meses"] or "[]")
    d["contratos"] = json.loads(d["contratos"] or "[]")
    d["n_contratos"] = len(d["contratos"])
    if len(d["contratos"]) > 20:
        d["contratos"] = d["contratos"][:20] + ["…"]
    d["tiene_excel"] = bool(d.pop("excel"))
    log = d.pop("log") or ""
    if con_log:
        d["log"] = log[-15000:]
    return d


def actualizar(cid, **campos):
    with _lock, db() as con:
        con.execute(f"UPDATE consultas SET {', '.join(k + '=?' for k in campos)} WHERE id=?",
                    [*campos.values(), cid])


def auth(tok):
    if not TOKEN or tok != TOKEN:
        raise HTTPException(401, "Token inválido")


# ------------------------------------------------------------------ ejecución
RE_PROG = re.compile(r"\[(\d+)/(\d+)\]\s+(\S+)")
RE_TOTAL = re.compile(r"se consultan (\d+)\)")


def real(anio, m):
    """Mes de la vista del año de la vigencia → (año, mes) reales: 13 = enero del año siguiente (otrosí), 14 = febrero…"""
    t = anio * 12 + (m - 1)
    return t // 12, t % 12 + 1


def capita_de(anio, m, contrato):
    """Mes de atención m (1-24) → mes de la factura que trae su RIPS: cápita el mes siguiente (modelo vencido),
    PGP el mismo mes."""
    return mes_factura(anio, m, contrato)


def tipo_de(r):
    return (r["tipo"] if "tipo" in r.keys() else None) or "radicacion"


def ejecutar(r):
    cid = r["id"]
    contratos = json.loads(r["contratos"])
    liquidacion = tipo_de(r) == "liquidacion"
    if liquidacion:
        # liquidación LMA: prefacturas del SIE (Gestión de Sistema Financiero), siempre RS y RC
        args = [PY, "-u", str(BOT / "liquidacion.py"), "--anio", str(r["anio"]), "--oculto",
                "--contratos", str(CATALOGO)]
        if contratos:
            args += ["--solo", *contratos]
    else:
        args = [PY, "-u", str(BOT / "sie_bot.py")]
        meses = json.loads(r["meses"])
        args += [str(m) for m in meses] if meses else ["--todos"]
        args += ["--anio", str(r["anio"]), "--oculto", "--contratos", str(CATALOGO)]
        if contratos:
            args += ["--solo", *contratos]
        # el modo rápido (sin soportes) se retiró del tablero: siempre se descargan los soportes
        args += ["--regimen", r["regimenes"] or "RS,RC"]

    actualizar(cid, estado="corriendo", inicio=ahora())
    log, excel = [], None
    p = subprocess.Popen(args, cwd=BOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, bufsize=1, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    _proceso.update(id=cid, popen=p)
    for linea in p.stdout:
        linea = linea.rstrip()
        log.append(linea)
        campos = {"log": "\n".join(log[-400:])}
        if (m := RE_TOTAL.search(linea)):
            campos["total"] = int(m.group(1))
        if (m := RE_PROG.search(linea)):
            campos.update(hechos=int(m.group(1)), total=int(m.group(2)), actual=m.group(3).rstrip(":"))
        if linea.startswith("@@EXCEL "):
            excel = linea[8:].strip()
        actualizar(cid, **campos)
    code = p.wait()
    _proceso.update(id=None, popen=None)
    resumen = "\n".join(l for l in log if l.startswith(" ") and ":" in l)[-2000:]
    cancelada = q1("SELECT estado FROM consultas WHERE id=?", (cid,))["estado"] == "cancelando"
    actualizar(cid, estado="cancelada" if cancelada else ("terminada" if code == 0 else "error"),
               fin=ahora(), excel=excel, resumen=resumen,
               log="\n".join(log[-400:]))
    if not cancelada and code != 0:
        programar_reintento(cid, log)
    if liquidacion:
        _LIQ_CACHE.clear()
        return
    try:   # deja listo el análisis de duplicados con los datos nuevos
        _duplicados(esperar=True)
    except Exception:
        pass
    precalentar_frecuencia()   # y la frecuencia de uso (en segundo plano)


# Si una consulta falla (SIE caído, lento, usuario inactivo un rato…) se vuelve a poner en cola sola,
# esperando cada vez más: 5, 10, 20, 30 min y luego cada hora, hasta MAX_INTENTOS. Si falló porque el SIE no
# respondía, además el vigía mira cada 5 min si volvió y, apenas vuelve, la corre (no espera su hora).
MAX_INTENTOS = 10
ESPERAS_MIN = [5, 10, 20, 30, 60, 60, 60, 60, 60]
_motivo = CAIDA.motivo


def programar_reintento(cid, log):
    r = q1("SELECT * FROM consultas WHERE id=?", (cid,))
    intento = (r["intento"] or 1)
    motivo = _motivo(log)
    login = "iniciar sesión" in motivo or "inactivo" in motivo.lower()
    caido = CAIDA.sie_caido(log)
    espera_sie = (r["espera_sie"] or r["inicio"] or r["creada"]) if caido else None   # desde la primera caída
    if intento >= MAX_INTENTOS:
        actualizar(cid, resumen=f"{CAIDA.AVISO} Falló {intento} veces seguidas; no se reintenta más: la próxima "
                                "consulta programada (cada 12 horas) lo vuelve a intentar." if caido else
                   f"Falló {intento} veces seguidas; no se reintenta más. Último error: {motivo}")
        threading.Thread(target=enviar_correo, daemon=True, args=(
            "⚠ Radicación cápita: la consulta al SIE sigue fallando",
            f"La consulta {r['reintento_de'] or cid} falló {intento} veces seguidas y ya no se reintenta.\n\n"
            f"Último error: {motivo}\n\nRevisa en radicacion.vercel.app → Consultas recientes → Ver detalle.")).start()
        return
    espera = ESPERAS_MIN[min(intento - 1, len(ESPERAS_MIN) - 1)]
    if login:
        espera = max(espera, 30)   # usuario inactivo / clave: dar tiempo a que lo reactiven
    cuando = datetime.now().astimezone() + timedelta(minutes=espera)
    nuevo = uuid.uuid4().hex[:10]
    # el bot de liquidación dice qué contratos faltaron («@@REINTENTAR …»): el reintento va solo con esos
    pedido = next((l.split()[1:] for l in reversed(log) if l.startswith("@@REINTENTAR ")), None)
    contratos = json.dumps(sorted(set(pedido))) if pedido else r["contratos"]
    with _lock, db() as con:
        con.execute("INSERT INTO consultas (id, creada, usuario, anio, meses, contratos, sin_soportes, estado, total, "
                    "hechos, regimenes, intento, reintento_de, no_antes, tipo, espera_sie) "
                    "VALUES (?,?,?,?,?,?,0,'en_cola',0,0,?,?,?,?,?,?)",
                    (nuevo, ahora(), r["usuario"], r["anio"], r["meses"], contratos, r["regimenes"],
                     intento + 1, r["reintento_de"] or cid, cuando.isoformat(timespec="seconds"), tipo_de(r),
                     espera_sie))
    if caido:
        actualizar(cid, resumen=f"{CAIDA.AVISO} Reintento automático #{intento + 1}: se revisa cada "
                                f"{CAIDA.SONDEO_MIN} min si el SIE volvió y corre solo apenas vuelva (a más tardar a "
                                f"las {cuando.strftime('%I:%M %p')}).")
    else:
        actualizar(cid, resumen=f"Reintento automático #{intento + 1} programado para las "
                                f"{cuando.strftime('%I:%M %p')}. Error: {motivo}")
    if login and intento == 1:   # el usuario del SIE necesita atención de una persona: avisar una vez
        threading.Thread(target=enviar_correo, daemon=True, args=(
            "⚠ Radicación cápita: el SIE no dejó iniciar sesión",
            f"{motivo}\n\nSe reintentará automáticamente cada vez con más espera. Si el usuario del SIE está "
            "inactivo o cambió la clave, actívalo o actualiza la clave con deploy/guardar_clave.py.")).start()


def _hay_exito_posterior(r):
    # si después de la falla otra consulta igual ya terminó bien (p. ej. la programada), el reintento sobra
    return q1("SELECT 1 FROM consultas WHERE estado='terminada' AND anio=? AND meses=? AND contratos=? "
              "AND regimenes=? AND creada>? AND COALESCE(tipo,'radicacion')=?",
              (r["anio"], r["meses"], r["contratos"], r["regimenes"], r["creada"], tipo_de(r)))


def bucle():
    # al arrancar, lo que quedó "corriendo" de un reinicio se marca como error y se REINTENTA solo
    # (p. ej. la actualización automática del sistema reinició el servicio en medio de la corrida)
    cortadas = [x["id"] for x in qall("SELECT id FROM consultas WHERE estado='corriendo'")]
    with db() as con:
        con.execute("UPDATE consultas SET estado='error', fin=? WHERE estado IN ('corriendo','cancelando')",
                    (ahora(),))
    for cid in cortadas:
        try:
            programar_reintento(cid, ["Interrumpida: el servicio del servidor se reinició en medio de la corrida "
                                      "(p. ej. actualización automática del sistema)"])
        except Exception as e:
            print(f"[cola] no se pudo reintentar {cid}: {e}", flush=True)
    while True:
        r = q1("SELECT * FROM consultas WHERE estado='en_cola' AND (no_antes IS NULL OR no_antes<=?) "
               "ORDER BY creada LIMIT 1", (ahora(),))
        if not r:
            _hay_trabajo.wait(30)
            _hay_trabajo.clear()
            continue
        if r["reintento_de"] and _hay_exito_posterior(r):
            actualizar(r["id"], estado="cancelada", fin=ahora(), resumen="Reintento omitido: otra consulta igual ya terminó bien.")
            continue
        try:
            ejecutar(r)
        except Exception as e:  # nunca matar el bucle
            actualizar(r["id"], estado="error", fin=ahora(),
                       resumen=f"Error interno: {e}")


def revisar_sie(responde=None):
    """Una pasada del vigía: si hay reintentos esperando porque el SIE no respondía, una sola petición a la página de
    ingreso del SIE (sin iniciar sesión); si contesta, esos reintentos corren ya. Devuelve cuántos adelantó."""
    esperan = [x["id"] for x in qall("SELECT id FROM consultas WHERE estado='en_cola' AND espera_sie IS NOT NULL "
                                     "AND no_antes IS NOT NULL AND no_antes>?", (ahora(),))]
    if not esperan or not (responde or CAIDA.sie_responde)(CAIDA.LOGIN_URL):
        return 0
    with _lock, db() as con:
        con.executemany("UPDATE consultas SET no_antes=NULL WHERE id=? AND estado='en_cola'", [(x,) for x in esperan])
    _hay_trabajo.set()
    return len(esperan)


def vigia_sie():
    while True:
        time.sleep(CAIDA.SONDEO_MIN * 60)
        try:
            if (n := revisar_sie()):
                print(f"[vigía] el SIE volvió: {n} reintento(s) corren ya", flush=True)
        except Exception as e:  # nunca matar el vigía
            print(f"[vigía] {e}", flush=True)


threading.Thread(target=bucle, daemon=True).start()
threading.Thread(target=vigia_sie, daemon=True).start()


# ------------------------------------------------------------------ API
class Contrato(BaseModel):
    contrato: str
    prestador: Optional[str] = ""
    nit: Optional[str] = ""
    municipio: Optional[str] = ""
    inicio: Optional[str] = ""
    fin: Optional[str] = ""
    estado_contrato: Optional[str] = ""
    valor_contrato: Optional[str] = ""


class NuevaConsulta(BaseModel):
    anio: int = Field(ge=2020, le=2100)
    meses: List[int] = []
    contratos: List[str] = []          # vacío = todos los del catálogo
    catalogo: List[Contrato] = []      # listado completo (lo manda el dashboard)
    usuario: str = "desconocido"
    sin_soportes: bool = False
    regimenes: List[str] = ["RS", "RC"]


# Datos del tablero y usuarios: viven en el servidor (antes en Vercel Blob, que en plan Hobby
# se suspendió por exceder la cuota de operaciones). El bot ya deja la copia en descargas/dashboard.json.
TABLERO = BOT / "descargas" / "dashboard.json"
USUARIOS = DATOS / "usuarios.json"


@app.get("/datos")
def datos_tablero(x_token: str = Header("")):
    auth(x_token)
    if not TABLERO.exists():
        raise HTTPException(404, "Aún no hay datos")
    return FileResponse(TABLERO, media_type="application/json")


@app.get("/usuarios")
def usuarios_leer(x_token: str = Header("")):
    auth(x_token)
    if not USUARIOS.exists():
        raise HTTPException(404, "Sin usuarios")
    return FileResponse(USUARIOS, media_type="application/json")


@app.put("/usuarios")
async def usuarios_guardar(request: Request, x_token: str = Header("")):
    auth(x_token)
    cuerpo = await request.body()
    try:
        u = json.loads(cuerpo)
        assert isinstance(u, dict) and u
    except Exception:
        raise HTTPException(400, "JSON de usuarios inválido")
    tmp = USUARIOS.with_suffix(".tmp")
    tmp.write_text(json.dumps(u, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(USUARIOS)   # escritura atómica
    return {"ok": True, "usuarios": len(u)}


class EventoSeg(BaseModel):
    tipo: str = Field(max_length=40)
    ip: str = Field("", max_length=64)
    usuario: str = Field("", max_length=60)
    ruta: str = Field("", max_length=200)
    detalle: str = Field("", max_length=500)
    agente: str = Field("", max_length=300)
    es_admin: bool = False


@app.post("/seguridad/evento")
def seguridad_evento(e: EventoSeg, x_token: str = Header("")):
    auth(x_token)
    if e.tipo == "login_ok":
        SEG.ingreso_ok(e.ip, e.usuario, e.es_admin)
        return {"bloqueado": False, "minutos": 0}
    return SEG.registrar(e.tipo, e.ip, e.usuario, e.ruta, e.detalle, e.agente)


@app.get("/seguridad/estado")
def seguridad_estado(ip: str = "", usuario: str = "", x_token: str = Header("")):
    auth(x_token)
    b, m = SEG.estado(ip, usuario)
    return {"bloqueado": b, "minutos": m}


@app.get("/seguridad")
def seguridad_listar(limite: int = 100, x_token: str = Header("")):
    auth(x_token)
    return SEG.listar(min(500, max(1, limite)))


@app.post("/seguridad/prueba")
def seguridad_prueba(x_token: str = Header("")):
    auth(x_token)
    ok, msg = enviar_correo("✅ Radicación cápita: prueba de alertas",
                            "Este es un correo de prueba. Las alertas de seguridad llegarán a esta dirección.")
    return {"ok": ok, "mensaje": msg}


# ------------------------------------------------------------------ frecuencia de uso (CUPS / diagnósticos)
class CatalogoFrec(BaseModel):
    actividades: str = Field("", max_length=200_000)
    diagnosticos: str = Field("", max_length=100_000)
    usuario: str = Field("", max_length=60)


@app.get("/frecuencia/catalogo")
def frecuencia_catalogo(x_token: str = Header("")):
    auth(x_token)
    return FREC.catalogo()


@app.put("/frecuencia/catalogo/{tipo}")
def frecuencia_guardar(tipo: str, c: CatalogoFrec, x_token: str = Header("")):
    auth(x_token)
    if not re.fullmatch(r"[A-Za-z]{1,6}", tipo):
        raise HTTPException(400, "Tipo de contrato inválido")
    try:
        return FREC.guardar_catalogo(tipo, c.actividades, c.diagnosticos, c.usuario)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/frecuencia/cursos")
def frecuencia_cursos(tipo: str, anio: int, meses: str, regimen: str = "", x_token: str = Header(""),
                      contratacion: str = ""):
    """Hoja de curso de vida y oportunidad (días atención → radicación) del Excel de frecuencia."""
    return frecuencia(tipo, anio, meses, regimen, "", x_token, motor="cv", contratacion=contratacion)


@app.get("/frecuencia")
def frecuencia(tipo: str, anio: int, meses: str, regimen: str = "", modalidad: str = "", x_token: str = Header(""),
               motor: str = "", contratacion: str = ""):
    auth(x_token)
    try:
        lista = sorted({int(m) for m in meses.split(",") if m.strip()})
    except ValueError:
        raise HTTPException(400, "meses inválidos")
    if not lista or any(m < 1 or m > 24 for m in lista):   # 13, 14… = meses del otrosí (año siguiente)
        raise HTTPException(400, "meses inválidos")
    regimen = regimen.upper() if regimen.upper() in ("RS", "RC") else ""
    hist = BOT / "historial.db"
    if not hist.exists():
        raise HTTPException(404, "Sin historial")
    meta = json.loads(CATALOGO.read_text(encoding="utf-8")) if CATALOGO.exists() else []
    return FREC.solicitar(tipo, anio, lista, regimen, meta, hist, modalidad=modalidad.strip(),
                          motor="cv" if motor == "cv" else None, modalidad_contratacion=contratacion.strip())


def _meses_activos(anio):
    """Los meses que el tablero muestra en «Todos» (igual que mesesActivos del tablero)."""
    hoy = datetime.now()
    lim = 12 if anio < hoy.year else hoy.month
    meta = json.loads(CATALOGO.read_text(encoding="utf-8")) if CATALOGO.exists() else []
    hist = BOT / "historial.db"
    con_reg = set()
    if hist.exists():
        with closing(sqlite3.connect(hist)) as con:
            con_reg = {m for (m,) in con.execute("SELECT DISTINCT periodo_mes FROM registros WHERE periodo_anio=?", (anio,))}
    out = []
    for m in range(1, min(12, lim) + 1):
        ini_m, fin_m = f"{anio}-{m:02d}-01", f"{anio}-{m:02d}-31"
        if m in con_reg or any((not c.get("inicio") or c["inicio"] <= fin_m) and (not c.get("fin") or c["fin"] >= ini_m) for c in meta):
            out.append(m)
    return out or [hoy.month]


def precalentar_frecuencia():
    """Deja calculada la frecuencia de uso de todos los tipos (y TODOS) con los meses que el tablero muestra
    por defecto, para que abra al instante. Solo calcula lo que cambió (caché por archivo y por contrato)."""
    try:
        anio = datetime.now().year
        meta = json.loads(CATALOGO.read_text(encoding="utf-8")) if CATALOGO.exists() else []
        tipo_de = lambda c: (re.match(r"^[A-Z]+(?:-[A-Z]+)?(?=-\d)", c) or re.match(r"^[^-]+", c)).group(0)   # = tipoDe del tablero
        tipos = sorted({tipo_de(c["contrato"].upper()) for c in meta}) + ["TODOS"]
        meses = _meses_activos(anio)
        for t in tipos:
            if FREC.motor_de(t) != "dx":
                FREC.solicitar(t, anio, meses, "", meta, BOT / "historial.db")
            FREC.solicitar(t, anio, meses, "", meta, BOT / "historial.db", motor="cv")   # hoja de curso de vida
    except Exception as e:
        print(f"[frecuencia] no se pudo precalcular: {e}", flush=True)


@app.get("/salud")
def salud(x_token: str = Header("")):
    auth(x_token)
    pendientes = q1("SELECT COUNT(*) FROM consultas WHERE estado='en_cola'")[0]
    return {"ok": True, "corriendo": _proceso["id"], "en_cola": pendientes,
            "catalogo": CATALOGO.exists()}


@app.get("/consultas")
def listar(limit: int = 20, tipo: str = "radicacion", x_token: str = Header("")):
    auth(x_token)
    tipo = "liquidacion" if tipo == "liquidacion" else "radicacion"
    rs = qall("SELECT * FROM consultas WHERE COALESCE(tipo,'radicacion')=? ORDER BY creada DESC LIMIT ?",
              (tipo, min(limit, 100)))
    return [fila(r) for r in rs]


def _todos_o(pedidos, validos):
    """Los contratos pedidos, ordenados; [] (= todos) si son todos los del listado («Los filtrados arriba» sin filtro):
    así una consulta igual que ya está en cola (p. ej. el reintento de la programada) se adelanta en vez de repetirse."""
    pedidos = sorted(set(pedidos))
    return [] if set(pedidos) == validos else pedidos


@app.post("/consultas")
def crear(c: NuevaConsulta, x_token: str = Header("")):
    auth(x_token)
    if any(m < 1 or m > 12 for m in c.meses):
        raise HTTPException(400, "Mes inválido")
    regs = ["RC", "RS"]   # siempre los dos regímenes (subsidiado y contributivo)
    if not regs:
        raise HTTPException(400, "Elige al menos un régimen (RS o RC)")
    # El listado de contratos vive en el servidor (worker_datos/contratos.json); el tablero manda el que tenía al
    # abrirse y solo sirve para crearlo si aún no existe: un tablero abierto desde antes no borra contratos nuevos.
    if c.catalogo and not CATALOGO.exists():
        CATALOGO.write_text(json.dumps([x.model_dump() for x in c.catalogo], ensure_ascii=False),
                            encoding="utf-8")
    if not CATALOGO.exists():
        raise HTTPException(400, "No hay listado de contratos en el servidor")
    validos = {x["contrato"] for x in json.loads(CATALOGO.read_text(encoding="utf-8"))}
    desconocidos = [x for x in c.contratos if x not in validos]
    if desconocidos:
        raise HTTPException(400, f"Contratos que no están en el listado: {desconocidos[:5]}")
    contratos = _todos_o(c.contratos, validos)
    activa = q1("SELECT id FROM consultas WHERE estado IN ('en_cola','corriendo') AND anio=? "
                          "AND meses=? AND contratos=? AND regimenes=? AND COALESCE(tipo,'radicacion')='radicacion'",
                          (c.anio, json.dumps(sorted(c.meses)), json.dumps(contratos),
                           ",".join(regs)))
    if activa:
        # si la igual es un reintento que está esperando su hora, se adelanta: corre ya
        actualizar(activa["id"], no_antes=None)
        _hay_trabajo.set()
        return {"id": activa["id"], "duplicada": True}
    cid = uuid.uuid4().hex[:10]
    with _lock, db() as con:
        con.execute("INSERT INTO consultas (id, creada, usuario, anio, meses, contratos, sin_soportes, "
                    "estado, total, hechos, regimenes) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, ahora(), c.usuario[:60], c.anio,
                     json.dumps(sorted(c.meses)), json.dumps(contratos), int(c.sin_soportes),
                     "en_cola", (len(contratos) or len(validos)) * len(regs), 0, ",".join(regs)))
    _hay_trabajo.set()
    return {"id": cid}


@app.get("/consultas/{cid}")
def detalle(cid: str, x_token: str = Header("")):
    auth(x_token)
    r = q1("SELECT * FROM consultas WHERE id=?", (cid,))
    if not r:
        raise HTTPException(404, "No existe")
    return fila(r, con_log=True)


@app.get("/consultas/{cid}/excel")
def excel(cid: str, x_token: str = Header("")):
    auth(x_token)
    r = q1("SELECT excel FROM consultas WHERE id=?", (cid,))
    if not r or not r["excel"]:
        raise HTTPException(404, "Sin Excel")
    ruta = (BOT / r["excel"]).resolve() if not os.path.isabs(r["excel"]) else Path(r["excel"]).resolve()
    if BOT.resolve() not in ruta.parents or not ruta.exists():
        raise HTTPException(404, "Sin Excel")
    return FileResponse(ruta, filename=ruta.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/consultas/{cid}/cancelar")
def cancelar(cid: str, x_token: str = Header("")):
    auth(x_token)
    r = q1("SELECT estado FROM consultas WHERE id=?", (cid,))
    if not r:
        raise HTTPException(404, "No existe")
    if r["estado"] == "en_cola":
        actualizar(cid, estado="cancelada", fin=ahora())
    elif r["estado"] == "corriendo" and _proceso["id"] == cid:
        actualizar(cid, estado="cancelando")
        _proceso["popen"].terminate()
    return {"ok": True}


# ------------------------------------------------------------------ liquidación LMA
# Prefacturas de cápita del SIE (Gestión de Sistema Financiero > Prefactura). El bot liquidacion.py corre en la
# MISMA cola que las consultas de radicación (tipo='liquidacion'): nunca hay dos sesiones del SIE a la vez.
import liquidacion_datos as LIQ  # noqa: E402  (sin Playwright)

_LIQ_CACHE = {}


class NuevaLiquidacion(BaseModel):
    anio: int = Field(ge=2020, le=2100)
    contratos: List[str] = []          # vacío = todos los del catálogo
    usuario: str = "desconocido"


@app.get("/liquidacion")
def liquidacion(anio: int, x_token: str = Header("")):
    """Por contrato, régimen y mes: la última prefactura que lo trae, con los valores tal cual del Excel del SIE."""
    auth(x_token)
    if not LIQ.DB.exists():
        return {"anio": anio, "corrida": None, "conceptos": [], "pref": {}, "liq": {}, "info": {}, "sin": [],
                "vacio": True, "generado": ahora()}
    marca = (anio, LIQ.DB.stat().st_mtime, CATALOGO.stat().st_mtime if CATALOGO.exists() else 0)
    if _LIQ_CACHE.get("marca") != marca:
        meta = json.loads(CATALOGO.read_text(encoding="utf-8")) if CATALOGO.exists() else []
        with closing(LIQ.abrir(LIQ.DB)) as con:
            datos = LIQ.armar(con, meta, anio)
        datos["generado"] = ahora()
        _LIQ_CACHE.clear()
        _LIQ_CACHE.update(marca=marca, datos=datos)
    return _LIQ_CACHE["datos"]


@app.get("/liquidacion/prefactura/{n}")
def liquidacion_prefactura(n: int, x_token: str = Header("")):
    """El Excel tal como lo bajó la impresora del SIE (trae todos los contratos de esa prefactura)."""
    auth(x_token)
    ruta = LIQ.CARPETA / f"{n}.xlsx"
    if not ruta.exists():
        raise HTTPException(404, "Esa prefactura no está descargada")
    return FileResponse(ruta, filename=f"Prefactura_{n}_SIE.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/liquidacion/actualizar")
def liquidacion_actualizar(c: NuevaLiquidacion, x_token: str = Header("")):
    """Pone en cola la actualización desde el SIE (todos los contratos o los indicados; siempre RS y RC)."""
    auth(x_token)
    if not CATALOGO.exists():
        raise HTTPException(400, "No hay listado de contratos en el servidor")
    validos = {x["contrato"] for x in json.loads(CATALOGO.read_text(encoding="utf-8"))}
    desconocidos = [x for x in c.contratos if x not in validos]
    if desconocidos:
        raise HTTPException(400, f"Contratos que no están en el listado: {desconocidos[:5]}")
    contratos = json.dumps(_todos_o(c.contratos, validos))
    activa = q1("SELECT id FROM consultas WHERE estado IN ('en_cola','corriendo') AND tipo='liquidacion' "
                "AND contratos=?", (contratos,))
    if activa:
        actualizar(activa["id"], no_antes=None)
        _hay_trabajo.set()
        return {"id": activa["id"], "duplicada": True}
    cid = uuid.uuid4().hex[:10]
    with _lock, db() as con:
        con.execute("INSERT INTO consultas (id, creada, usuario, anio, meses, contratos, sin_soportes, estado, total, "
                    "hechos, regimenes, tipo) VALUES (?,?,?,?,?,?,0,'en_cola',?,0,'RC,RS','liquidacion')",
                    (cid, ahora(), c.usuario[:60], c.anio, "[]", contratos, len(json.loads(contratos)) or len(validos)))
    _hay_trabajo.set()
    return {"id": cid}


# ------------------------------------------------------------------ RIPS
def _limpio(x):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(x)).strip("_") or "sin_nombre"


@app.get("/rips")
def rips(contrato: str, anio: int, mes: str = "", regimen: str = "", formato: str = "txt", por: str = "capita",
         meses: str = "", x_token: str = Header("")):
    """Soporte(s) RIPS de un contrato para un periodo de atención (y régimen).
    Un archivo → se entrega directo; varios → .zip. formato = txt (plano del SIE sin líneas corridas: la coma del
    nombre pasa a punto, rips_json.alinear_bytes) | sie (archivo original del SIE, idéntico) | json (Res. 2275)."""
    auth(x_token)
    formato = formato.lower()
    if formato not in ("txt", "json", "sie"):
        raise HTTPException(400, "formato debe ser txt, sie o json")
    hist = BOT / "historial.db"
    if not hist.exists():
        raise HTTPException(404, "Sin historial")
    if meses:
        return _rips_unificado(contrato, anio, meses, regimen, formato, hist)
    try:   # "mes" llega como texto (puede venir vacío desde el tablero)
        mes = int(mes)
    except ValueError:
        raise HTTPException(400, "Falta el mes")
    if mes < 1 or mes > 24:
        raise HTTPException(400, "Mes inválido")
    if por == "atencion":
        # por MES DE LAS ATENCIONES del RIPS (cápita: mes de la factura - 1; PGP: el mismo); excluye los RIPS en cero
        a_cap, m_cap = capita_de(anio, mes, contrato)
        sql = ("SELECT recepcion, regimen, fecha_recepcion FROM registros WHERE contrato=? AND periodo_anio=? "
               "AND periodo_mes=? AND (fuente LIKE 'CONSULTAS%' OR fuente LIKE 'OTROS%') AND estado NOT LIKE 'NO VIGENTE%'")
        params = [contrato, a_cap, m_cap]
    else:
        sql = ("SELECT recepcion, regimen, fecha_recepcion FROM registros WHERE contrato=? AND periodo_anio=? "
               "AND periodo_mes=? AND estado NOT LIKE 'NO VIGENTE%'")
        params = [contrato, *real(anio, mes)]
    if regimen:
        sql += " AND regimen=?"
        params.append(regimen.upper())
    with closing(sqlite3.connect(hist)) as con:
        filas = ultimos_por_regimen(con.execute(sql, params).fetchall())   # si volvió a cargar: solo el último
    carpeta = BOT / "descargas" / "soportes" / _limpio(contrato)
    archivos = []
    for recepcion, reg, _ in filas:
        encontrados = sorted(carpeta.glob(f"{_limpio(recepcion)}__*"))
        if encontrados:
            archivos.append((recepcion, reg or "", encontrados[0]))
    if not archivos:
        raise HTTPException(404, "No hay soportes descargados para ese periodo")

    a_r, m_r = real(anio, mes)
    base = f"RIPS_{_limpio(contrato)}_{'atenciones_' if por == 'atencion' else ''}{a_r}-{m_r:02d}"
    ext, marca = _ext_rips(formato)
    def nombre(rec, reg):
        return f"{base}_{reg or 'NA'}_rec{_limpio(rec)}{marca}.{ext}"

    def contenido(ruta):
        if formato == "json":
            return rips_json.convertir(ruta).encode("utf-8")
        datos = ruta.read_bytes()   # el guardado no se toca: el arreglo es solo en lo que se entrega
        return datos if formato == "sie" else rips_json.alinear_bytes(datos)

    tipo = "application/json" if formato == "json" else "text/plain; charset=latin-1"
    if len(archivos) == 1:
        rec, reg, ruta = archivos[0]
        datos = contenido(ruta)
        # Vercel no deja pasar respuestas > 4.5 MB: los archivos grandes van comprimidos en .zip
        if len(datos) <= 4_000_000:
            return Response(datos, media_type=tipo,
                            headers={"Content-Disposition": f'attachment; filename="{nombre(rec, reg)}"'})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rec, reg, ruta in archivos:
            z.writestr(nombre(rec, reg), contenido(ruta))
    if buf.tell() > 4_400_000:
        raise HTTPException(413, "El RIPS de ese periodo es demasiado grande para descargarlo en línea; "
                                 "filtra por régimen o descarga cada radicación por separado.")
    sufijo = f"_{regimen.upper()}" if regimen else ""
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{base}{sufijo}_{ext}{marca}.zip"'})


def _ext_rips(formato):
    """(extensión, marca del nombre): el original del SIE baja como .txt con «_original_SIE» en el nombre."""
    return ("json", "") if formato == "json" else ("txt", "_original_SIE" if formato == "sie" else "")


def _rips_unificado(contrato, anio, meses, regimen, formato, hist):
    """UN solo RIPS con las atenciones de varios meses (p. ej. jul+ago+sep): cada sección trae las
    líneas de todos los meses. Solo para descargar; los archivos guardados no se modifican."""
    try:
        lista = sorted({int(m) for m in meses.split(",") if m.strip()})
    except ValueError:
        raise HTTPException(400, "meses inválidos")
    if not lista or any(m < 1 or m > 24 for m in lista):   # 13, 14… = meses del otrosí (año siguiente)
        raise HTTPException(400, "meses inválidos")
    regimen = regimen.upper()
    if regimen not in ("RS", "RC"):
        raise HTTPException(400, "Elige el régimen (RS o RC) para el unificado")
    carpeta = BOT / "descargas" / "soportes" / _limpio(contrato)
    textos, incluidos = [], []
    with closing(sqlite3.connect(hist)) as con:
        for m in lista:   # mes de atención m → viene en la factura de m+1 (cápita) o de m (PGP)
            a_cap, m_cap = capita_de(anio, m, contrato)
            filas = ultimos_por_regimen(con.execute(   # si volvió a cargar ese mes: solo el último cargue
                "SELECT recepcion, regimen, fecha_recepcion FROM registros WHERE contrato=? AND periodo_anio=? "
                "AND periodo_mes=? AND regimen=? AND (fuente LIKE 'CONSULTAS%' OR fuente LIKE 'OTROS%') "
                "AND estado NOT LIKE 'NO VIGENTE%'", (contrato, a_cap, m_cap, regimen)).fetchall())
            for rec, _, _ in filas:
                enc = sorted(carpeta.glob(f"{_limpio(rec)}__*"))
                if enc:
                    textos.append(rips_json.leer_archivo(enc[0]))
                    incluidos.append(m)
    if not textos:
        raise HTTPException(404, "No hay RIPS con atenciones en esos meses")
    plano = rips_json.unir_planos(textos)
    (a1, m1), (a2, m2) = real(anio, min(incluidos)), real(anio, max(incluidos))
    ext, marca = _ext_rips(formato)
    nombre = f"RIPS_{_limpio(contrato)}_atenciones_{a1}-{m1:02d}_a_{a2}-{m2:02d}_{regimen}_unificado{marca}.{ext}"
    if formato == "json":
        d = rips_json.a_json(plano)
        datos = json.dumps(d[0] if len(d) == 1 else d, ensure_ascii=False, indent=1).encode("utf-8")
        tipo = "application/json"
    else:   # mismo formato y codificación del SIE; txt además sin líneas corridas
        datos = (plano if formato == "sie" else rips_json.alinear_plano(plano)).encode("latin-1", "replace")
        tipo = "text/plain; charset=latin-1"
    if len(datos) <= 4_000_000:
        return Response(datos, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(nombre, datos)
    if buf.tell() > 4_400_000:
        raise HTTPException(413, "El unificado es demasiado grande para descargarlo en línea; elige menos meses.")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{nombre.rsplit(".", 1)[0]}.zip"'})


# ------------------------------------------------------------------ monitoreo (solo lectura)
def _meminfo():
    d = {}
    for linea in Path("/proc/meminfo").read_text().splitlines():
        k, v = linea.split(":", 1)
        d[k] = int(v.strip().split()[0]) * 1024
    return d


def _cpu_pct(intervalo=0.4):
    def leer():
        p = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
        return sum(p), p[3] + p[4]
    import time as _t
    t1, i1 = leer(); _t.sleep(intervalo); t2, i2 = leer()
    return round(100 * (1 - (i2 - i1) / max(t2 - t1, 1)), 1)


def _tam(ruta):
    total = 0
    for raiz, _, archivos in os.walk(ruta):
        for a in archivos:
            try:
                total += os.path.getsize(os.path.join(raiz, a))
            except OSError:
                pass
    return total


def _servicio(nombre):
    r = subprocess.run(["systemctl", "show", nombre, "-p", "ActiveState,SubState,ActiveEnterTimestamp,MemoryCurrent,NRestarts"],
                       capture_output=True, text=True)
    d = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
    mem = d.get("MemoryCurrent", "")
    return {"nombre": nombre, "estado": d.get("ActiveState", "?"), "sub": d.get("SubState", ""),
            "desde": d.get("ActiveEnterTimestamp", ""), "reinicios": d.get("NRestarts", ""),
            "memoria": int(mem) if mem.isdigit() else None}


@app.get("/monitor")
def monitor(x_token: str = Header("")):
    auth(x_token)
    import shutil
    m = _meminfo()
    disco = shutil.disk_usage("/")
    carga = os.getloadavg()
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    timer = subprocess.run(["systemctl", "show", "radicacion-programada.timer", "-p", "NextElapseUSecRealtime,LastTriggerUSec"],
                           capture_output=True, text=True).stdout
    tdat = dict(l.split("=", 1) for l in timer.splitlines() if "=" in l)
    estados = {r[0]: r[1] for r in qall("SELECT estado, COUNT(*) FROM consultas GROUP BY estado")}
    ult = [fila(r) for r in qall("SELECT * FROM consultas WHERE fin IS NOT NULL ORDER BY creada DESC LIMIT 12")]
    hist = BOT / "historial.db"
    registros = 0
    if hist.exists():
        with closing(sqlite3.connect(hist)) as h:
            registros = h.execute("SELECT COUNT(*) FROM registros").fetchone()[0]
    procesos_chrome = 0
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                procesos_chrome += "chrom" in (p / "comm").read_text(errors="ignore")
            except OSError:
                pass
    return {
        "hora": ahora(),
        "sistema": {"cpus": os.cpu_count(), "cpu_pct": _cpu_pct(), "carga": [round(x, 2) for x in carga],
                    "uptime_seg": int(uptime)},
        "memoria": {"total": m["MemTotal"], "disponible": m["MemAvailable"], "usada": m["MemTotal"] - m["MemAvailable"],
                    "swap_total": m.get("SwapTotal", 0), "swap_usada": m.get("SwapTotal", 0) - m.get("SwapFree", 0)},
        "disco": {"total": disco.total, "usado": disco.used, "libre": disco.free},
        "almacenamiento": {"soportes_rips": _tam(BOT / "descargas" / "soportes"), "excel": _tam(BOT / "descargas") - _tam(BOT / "descargas" / "soportes"),
                            "historial_db": hist.stat().st_size if hist.exists() else 0, "logs": _tam(BOT / "logs"),
                            "navegador": _tam(Path.home() / ".cache" / "ms-playwright")},
        "servicios": [_servicio(s) for s in ("radicacion-worker", "nginx", "evaluador3280", "pocketbase")],
        "programacion": {"proxima": tdat.get("NextElapseUSecRealtime", ""), "ultima": tdat.get("LastTriggerUSec", "")},
        "cola": {"corriendo": _proceso["id"], "por_estado": estados, "chromium_procesos": procesos_chrome},
        "datos": {"radicaciones_historial": registros,
                  "soportes_descargados": sum(1 for _ in (BOT / "descargas" / "soportes").rglob("*")) if (BOT / "descargas" / "soportes").exists() else 0},
        "ultimas_consultas": ult,
        "seguridad": SEG.listar(60),
    }



# ------------------------------------------------------------------ facturas duplicadas
# El análisis corre en un PROCESO APARTE (lee cientos de soportes): si consume memoria,
# no afecta al worker. El resultado se guarda en disco y se reutiliza mientras no cambien los datos.
DUP_JSON = DATOS / "duplicados.json"


def _clave_datos():
    hist = BOT / "historial.db"
    sop = BOT / "descargas" / "soportes"
    return f"{hist.stat().st_mtime if hist.exists() else 0}-{sop.stat().st_mtime if sop.exists() else 0}"


_dup_estado = {"calculando": False}


def _recalcular_duplicados(clave):
    try:
        tmp = DUP_JSON.with_suffix(".tmp")
        r = subprocess.run([PY, str(BOT / "duplicados.py"), "--json", str(tmp)], cwd=BOT,
                           capture_output=True, text=True, timeout=900)
        if r.returncode == 0 and tmp.exists():
            tmp.replace(DUP_JSON)
            (DATOS / "duplicados.clave").write_text(clave)
    finally:
        _dup_estado["calculando"] = False


def _duplicados(esperar=False):
    """Devuelve el último análisis guardado AL INSTANTE. Si los datos cambiaron, lo recalcula en
    segundo plano (proceso aparte); la próxima consulta ya trae el resultado nuevo."""
    clave = _clave_datos()
    marca = DATOS / "duplicados.clave"
    vigente = DUP_JSON.exists() and marca.exists() and marca.read_text() == clave
    if not vigente and not _dup_estado["calculando"]:
        _dup_estado["calculando"] = True
        if esperar:
            _recalcular_duplicados(clave)
        else:
            threading.Thread(target=_recalcular_duplicados, args=(clave,), daemon=True).start()
    if DUP_JSON.exists():
        datos = json.loads(DUP_JSON.read_text(encoding="utf-8"))
        datos["actualizando"] = _dup_estado["calculando"]
        return datos
    return {"resumen": None, "pares": [], "actualizando": True}


@app.get("/duplicados")
def duplicados_json(x_token: str = Header("")):
    auth(x_token)
    return _duplicados()


@app.get("/duplicados/excel")
def duplicados_excel(x_token: str = Header("")):
    auth(x_token)
    if not DUP_JSON.exists():
        raise HTTPException(409, "El análisis de duplicados se está preparando; intenta en un minuto.")
    ruta = DATOS / f"Facturas_duplicadas_{datetime.now():%Y%m%d_%H%M}.xlsx"
    r = subprocess.run([PY, str(BOT / "duplicados.py"), "--excel-desde", str(DUP_JSON), str(ruta), str(CATALOGO)],
                       cwd=BOT, capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not ruta.exists():
        raise HTTPException(500, "Error generando el Excel: " + (r.stderr or "")[-400:])
    for viejo in sorted(DATOS.glob("Facturas_duplicadas_*.xlsx"))[:-3]:
        viejo.unlink(missing_ok=True)
    return FileResponse(ruta, filename=ruta.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# al arrancar el worker, completar en segundo plano lo que falte de la frecuencia de uso
threading.Thread(target=precalentar_frecuencia, daemon=True).start()
