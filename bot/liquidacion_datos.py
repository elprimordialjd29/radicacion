"""
Liquidación LMA — datos de las prefacturas de cápita del SIE
(Gestión de Sistema Financiero > Ordenes de Pago > Prefactura, Excel del ícono de la impresora).

Sin Playwright: lo usan el bot (liquidacion.py) para guardar lo descargado y el worker para armar
el JSON de la pestaña «Liquidación LMA».

Reglas del usuario:
  * Por contrato, mes y régimen vale SIEMPRE la última prefactura que lo trae (la de consecutivo más
    alto), aunque sea un ajuste hecho meses después (p. ej. marzo reliquidado en julio) o una «PRUEBA».
  * Los valores salen tal cual del Excel que baja la impresora (no se recalculan ni se redondean).
  * Una prefactura trae muchos contratos: cada Excel actualiza todos los contratos que trae.
  * Siempre los dos regímenes (subsidiado y contributivo).

Base de datos aparte (worker_datos/liquidacion.db): no toca historial.db de la radicación.
"""
import json
import re
import sqlite3
import unicodedata
from pathlib import Path

import modalidad

BASE = Path(__file__).resolve().parent
DB = BASE / "worker_datos" / "liquidacion.db"
CARPETA = BASE / "descargas" / "prefacturas"

MESES = {"ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5, "JUNIO": 6, "JULIO": 7,
         "AGOSTO": 8, "SEPTIEMBRE": 9, "SETIEMBRE": 9, "OCTUBRE": 10, "NOVIEMBRE": 11, "DICIEMBRE": 12,
         "ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "JUN": 6, "JUL": 7, "AGO": 8, "SEP": 9, "SEPT": 9,
         "OCT": 10, "NOV": 11, "DIC": 12}
NOMBRE_MES = ["", "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE",
              "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
# columnas fijas del Excel del SIE (el resto son los conceptos: cursos de vida, rutas o servicios)
FIJAS = {"NIT": "nit", "NOMBRE IPS": "ips", "MUNICIPIO": "municipio", "NUMERO CONTRATO": "contrato",
         "TOTAL": "total", "AFILIADOS": "afiliados"}
TOLERANCIA = 1.0   # pesos: TOTAL vs suma de conceptos (el SIE redondea el TOTAL)


def sin_tildes(s):
    return unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper().strip()


# ------------------------------------------------------------------ base de datos
def abrir(ruta=DB):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta, timeout=30)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS prefacturas(
            consecutivo INTEGER PRIMARY KEY, descripcion TEXT, fecha_ini TEXT, fecha_fin TEXT,
            anio INTEGER, mes INTEGER, regimen TEXT, aviso TEXT, columnas TEXT, n_filas INTEGER,
            vigente INTEGER DEFAULT 1, primera_vez TEXT, ultima_descarga TEXT, ultima_vista TEXT);
        CREATE TABLE IF NOT EXISTS prefactura_filas(
            consecutivo INTEGER, contrato TEXT, nit TEXT, ips TEXT, municipio TEXT,
            total REAL, afiliados REAL, conceptos TEXT, PRIMARY KEY (consecutivo, contrato));
        CREATE TABLE IF NOT EXISTS busquedas(
            contrato TEXT, consecutivo INTEGER, fecha TEXT, PRIMARY KEY (contrato, consecutivo));
        CREATE TABLE IF NOT EXISTS corridas(
            inicio TEXT PRIMARY KEY, fin TEXT, contratos INTEGER, consultados INTEGER, prefacturas INTEGER,
            descargadas INTEGER, errores TEXT, avisos TEXT, completa INTEGER);
    """)
    return con


# ------------------------------------------------------------------ periodo y régimen
def periodo(descripcion, fecha_ini="", fecha_fin=""):
    """(año, mes, régimen, aviso) de una prefactura.

    El mes sale del NOMBRE del mes en la descripción, porque las fechas a veces están mal
    («… SUBSIDIADO ABRIL 2026» con fechas de marzo); si la descripción no nombra un mes, se usa la
    fecha inicial. Régimen: SUBSIDIADO → RS, CONTRIBUTIVO → RC (también «RS»/«RC» sueltos)."""
    d = sin_tildes(descripcion)
    fi = re.match(r"\s*(\d{4})\D(\d{1,2})", str(fecha_ini or ""))
    a_fi, m_fi = (int(fi.group(1)), int(fi.group(2))) if fi else (None, None)
    avisos = []

    nombrados = []
    for pal in re.findall(r"[A-Z]+", d):
        m = MESES.get(pal)
        if m and m not in nombrados:
            nombrados.append(m)
    if len(nombrados) == 1:
        mes = nombrados[0]
    elif nombrados:
        mes = m_fi if m_fi in nombrados else nombrados[0]
        avisos.append("la descripción nombra varios meses (" + ", ".join(NOMBRE_MES[m] for m in nombrados) +
                      f"); se tomó {NOMBRE_MES[mes]}")
    else:
        mes = m_fi
        if mes is None:
            avisos.append("no se pudo saber el mes (ni la descripción ni la fecha inicial lo dicen)")
    if nombrados and m_fi and mes != m_fi:
        avisos.append(f"la descripción dice {NOMBRE_MES[mes]} pero la fecha inicial es {fecha_ini}; se tomó {NOMBRE_MES[mes]}")

    anios = re.findall(r"(?<!\d)(20\d{2})(?!\d)", d)
    anio = int(anios[0]) if anios else a_fi
    # año mal digitado: si el mes de la descripción es el de las fechas y solo el año difiere, mandan las fechas
    # (caso real: «LIQUIDACION PGP ENERO 2025 …» con fechas de enero 2026 y solo contratos 2026)
    if anios and a_fi and anio != a_fi and mes == m_fi:
        avisos.append(f"la descripción dice {anio} pero las fechas son de {a_fi}; se tomó {a_fi}")
        anio = a_fi

    # tolera errores de digitación del SIE: «CONTRIBBUTIVO», «CONTRIBUTIBO», «SUBSIDADO»…
    rs = bool(re.search(r"SUBSI|\bRS\b", d))
    rc = bool(re.search(r"CONTRI|\bRC\b", d))
    regimen = "RS" if rs and not rc else "RC" if rc and not rs else ""
    if not regimen:
        avisos.append("la descripción nombra los dos regímenes" if rs and rc
                      else "la descripción no dice si es subsidiado o contributivo")
    return anio, mes, regimen, "; ".join(avisos)


# ------------------------------------------------------------------ Excel de la impresora
def num(v):
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v))
    if not s:
        return 0.0
    if "," in s and "." in s:          # 1.234.567,89
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:             # 12.818.852 (puntos de miles)
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def leer_excel(ruta):
    """Lee «estadistica.xlsx» → (conceptos en el orden del Excel, {contrato: fila}, avisos).
    fila = {nit, ips, municipio, total, afiliados, conceptos: {nombre: valor}} con los valores tal cual."""
    from openpyxl import load_workbook
    wb = load_workbook(ruta, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        idx, conceptos, filas, avisos, encabezado = {}, [], {}, [], False
        for r in ws.iter_rows(values_only=True):
            if not encabezado:
                nombres = [sin_tildes(v) for v in r]
                if "NUMERO CONTRATO" in nombres:
                    encabezado = True
                    for i, n in enumerate(nombres):
                        if n in FIJAS and FIJAS[n] not in idx:
                            idx[FIJAS[n]] = i
                        elif n:
                            conceptos.append((i, " ".join(str(r[i]).split())))
                continue
            celda = lambda k: r[idx[k]] if k in idx and idx[k] < len(r) else None
            contrato = str(celda("contrato") or "").strip()
            if not contrato:
                continue
            fila = {"nit": str(celda("nit") or "").strip(), "ips": str(celda("ips") or "").strip(),
                    "municipio": str(celda("municipio") or "").strip(),
                    "total": num(celda("total")), "afiliados": num(celda("afiliados")),
                    "conceptos": {n: num(r[i]) for i, n in conceptos if i < len(r) and r[i] not in (None, "")}}
            if contrato in filas:      # el mismo contrato dos veces en una prefactura: se suman
                p = filas[contrato]
                avisos.append(f"el contrato {contrato} viene en varias filas; se sumaron")
                p["total"] += fila["total"]
                p["afiliados"] += fila["afiliados"]
                for k, v in fila["conceptos"].items():
                    p["conceptos"][k] = p["conceptos"].get(k, 0.0) + v
            else:
                filas[contrato] = fila
        if not encabezado:
            raise ValueError("el Excel no trae la columna NÚMERO CONTRATO")
        return [n for _, n in conceptos], filas, avisos
    finally:
        wb.close()


# ------------------------------------------------------------------ guardar
def registrar(con, consecutivo, descripcion, fecha_ini, fecha_fin, ahora):
    """La prefactura salió en una búsqueda: guarda o actualiza su descripción, fechas y periodo."""
    anio, mes, reg, aviso = periodo(descripcion, fecha_ini, fecha_fin)
    previo = con.execute("SELECT regimen, aviso FROM prefacturas WHERE consecutivo=?", (consecutivo,)).fetchone()
    if previo and not reg and previo[0]:
        reg, aviso = previo     # régimen deducido antes por los afiliados (la descripción no lo dice): se conserva
    if previo:
        con.execute("UPDATE prefacturas SET descripcion=?, fecha_ini=?, fecha_fin=?, anio=?, mes=?, regimen=?, aviso=?, "
                    "vigente=1, ultima_vista=? WHERE consecutivo=?",
                    (descripcion, fecha_ini, fecha_fin, anio, mes, reg, aviso, ahora, consecutivo))
    else:
        con.execute("INSERT INTO prefacturas (consecutivo, descripcion, fecha_ini, fecha_fin, anio, mes, regimen, aviso, "
                    "vigente, primera_vez, ultima_vista) VALUES (?,?,?,?,?,?,?,?,1,?,?)",
                    (consecutivo, descripcion, fecha_ini, fecha_fin, anio, mes, reg, aviso, ahora, ahora))


def guardar_excel(con, consecutivo, conceptos, filas, ahora):
    """Reemplaza las filas de la prefactura con lo que trae su Excel recién descargado."""
    con.execute("UPDATE prefacturas SET columnas=?, n_filas=?, ultima_descarga=? WHERE consecutivo=?",
                (json.dumps(conceptos, ensure_ascii=False), len(filas), ahora, consecutivo))
    con.execute("DELETE FROM prefactura_filas WHERE consecutivo=?", (consecutivo,))
    con.executemany("INSERT INTO prefactura_filas VALUES (?,?,?,?,?,?,?,?)",
                    [(consecutivo, c, f["nit"], f["ips"], f["municipio"], f["total"], f["afiliados"],
                      json.dumps(f["conceptos"], ensure_ascii=False)) for c, f in filas.items()])


def deducir_regimenes(con):
    """Prefacturas cuya descripción no dice el régimen (p. ej. «PRUEBA MARZO PMS-20001-2026-7 …»): se deduce
    comparando los afiliados de cada contrato con los de las prefacturas del mismo mes que sí lo dicen
    (subsidiado y contributivo difieren mucho en afiliados). Solo si todos los contratos apuntan al mismo
    régimen, cerca (≤ 15 %) de ese y lejos (≥ 50 %) del otro. Devuelve los avisos."""
    avisos = []
    sin = con.execute("SELECT consecutivo, anio, mes, descripcion FROM prefacturas "
                      "WHERE COALESCE(regimen,'')='' AND mes IS NOT NULL").fetchall()
    for k, anio, mes, desc in sin:
        votos, n = set(), 0
        for contrato, af in con.execute("SELECT contrato, afiliados FROM prefactura_filas WHERE consecutivo=?", (k,)).fetchall():
            dist = {}
            for rg, af2 in con.execute(
                    "SELECT p.regimen, f.afiliados FROM prefactura_filas f JOIN prefacturas p ON p.consecutivo=f.consecutivo "
                    "WHERE f.contrato=? AND p.anio=? AND p.mes=? AND p.regimen IN ('RS','RC') AND p.consecutivo<>?",
                    (contrato, anio, mes, k)):
                d = abs((af or 0) - (af2 or 0)) / max(af or 0, af2 or 0, 1)
                dist[rg] = min(d, dist.get(rg, 9))
            if not dist:
                continue
            rg = min(dist, key=dist.get)
            otro = dist.get("RC" if rg == "RS" else "RS", 9)
            votos.add(rg if dist[rg] <= 0.15 and otro >= 0.5 else "?")
            n += 1
        if n and len(votos) == 1 and "?" not in votos:
            rg = votos.pop()
            nota = (f"la descripción no dice el régimen; por los afiliados de sus {n} contrato(s) es "
                    f"{'subsidiado' if rg == 'RS' else 'contributivo'}")
            con.execute("UPDATE prefacturas SET regimen=?, aviso=? WHERE consecutivo=?", (rg, nota, k))
            avisos.append(f"Prefactura {k} «{desc}»: {nota}.")
    return avisos


def guardar_busqueda(con, contrato, consecutivos, ahora):
    con.execute("DELETE FROM busquedas WHERE contrato=?", (contrato,))
    con.executemany("INSERT OR IGNORE INTO busquedas VALUES (?,?,?)", [(contrato, k, ahora) for k in consecutivos])


def marcar_vigentes(con, vistos):
    """Solo tras una corrida completa (todos los contratos consultados sin error): la prefactura que ya no
    sale en ninguna búsqueda (se anuló o se reversó en el SIE) deja de contarse. Solo se revisan los años de
    las prefacturas que salieron en esta corrida (con el otrosí, una corrida de 2027 no apaga las de 2026)."""
    anios = {a for (a,) in con.execute(
        f"SELECT DISTINCT anio FROM prefacturas WHERE consecutivo IN ({','.join('?' * len(vistos))})", list(vistos))
        if a} if vistos else set()
    for a in anios:
        con.execute("UPDATE prefacturas SET vigente=0 WHERE anio=?", (a,))
    con.executemany("UPDATE prefacturas SET vigente=1 WHERE consecutivo=?", [(k,) for k in vistos])


def registrar_corrida(con, inicio, fin, contratos, consultados, prefacturas, descargadas, errores, avisos, completa):
    con.execute("INSERT OR REPLACE INTO corridas VALUES (?,?,?,?,?,?,?,?,?)",
                (inicio, fin, contratos, consultados, prefacturas, descargadas,
                 json.dumps(errores, ensure_ascii=False), json.dumps(avisos[:300], ensure_ascii=False), int(completa)))
    # se guardan las últimas 60 corridas
    con.execute("DELETE FROM corridas WHERE inicio NOT IN (SELECT inicio FROM corridas ORDER BY inicio DESC LIMIT 60)")


# ------------------------------------------------------------------ validación
def validar(con, listados, descargadas, catalogo=None):
    """Avisos para revisar a mano: TOTAL ≠ suma de conceptos, prefactura que sale al buscar un contrato
    pero cuyo Excel no lo trae, y prefacturas sin mes o régimen claros."""
    avisos = []
    cat = set(catalogo or [])
    for contrato, lst in listados.items():
        for k in lst:
            if k in descargadas and not con.execute(
                    "SELECT 1 FROM prefactura_filas WHERE consecutivo=? AND contrato=?", (k, contrato)).fetchone():
                avisos.append(f"La prefactura {k} sale al buscar {contrato}, pero su Excel no trae ese contrato.")
    for k in sorted(descargadas):
        for contrato, total, conceptos in con.execute(
                "SELECT contrato, total, conceptos FROM prefactura_filas WHERE consecutivo=?", (k,)):
            if cat and contrato not in cat:
                continue
            suma = sum(json.loads(conceptos or "{}").values())
            # algunos contratos (p. ej. asistenciales) vienen solo con el TOTAL, sin detalle: eso no es error
            if suma and abs((total or 0) - suma) > TOLERANCIA:
                avisos.append(f"Prefactura {k}, contrato {contrato}: TOTAL {total:,.0f} y la suma de los conceptos "
                              f"{suma:,.2f} no coinciden.")
    for k, desc, aviso in con.execute("SELECT consecutivo, descripcion, aviso FROM prefacturas WHERE aviso<>'' AND vigente=1 "
                                      "ORDER BY consecutivo"):
        if k in descargadas or not descargadas:
            avisos.append(f"Prefactura {k} «{desc}»: {aviso}.")
    return avisos


# ------------------------------------------------------------------ JSON para la pestaña
OTROSI = BASE / "otrosi.json"


def meses_otrosi(contrato, fin, anio):
    """Meses de otrosí (bot/otrosi.json, p. ej. {"2026": "2027-02"} → 2) de un contrato de la vigencia `anio` que
    termina en diciembre: esos meses del año siguiente se radican con el contrato («Enero (otro sí)»…)."""
    try:
        cfg = json.loads(OTROSI.read_text(encoding="utf-8")) if OTROSI.exists() else {}
    except ValueError:
        return 0
    hasta = str(cfg.get(str(anio)) or "")
    if modalidad.vigencia(contrato) != int(anio) or not re.fullmatch(r"\d{4}-\d{2}", hasta):   # cápita y PGP
        return 0
    if fin and str(fin)[:7] != f"{anio}-12":
        return 0
    a, m = map(int, hasta.split("-"))
    return max(0, (a - anio) * 12 + m - 12)


# los seis cursos de vida (Res. 3280), en su orden. Regla del usuario: lo que tenga curso de vida empieza por PRIMERA
# INFANCIA (las prefacturas «SIN PMS» del SIE empiezan en JOVENES y no traen PRIMERA INFANCIA)
CURSOS_VIDA = (r"PRIMERA INFANCIA", r"INFANCIA", r"ADOLESCEN", r"(JOVEN|JUVENTUD)", r"(ADULTOS?|ADULTEZ)\b(?! MAYOR)",
               r"(ADULTO MAYOR|VEJEZ)")


def curso_de_vida(nombre):
    """0 = PRIMERA INFANCIA, 1 = INFANCIA, 2 = ADOLESCENTES, 3 = JOVENES, 4 = ADULTOS, 5 = ADULTO MAYOR; None si el
    concepto no es un curso de vida (VACUNACION, MATERNO PERINATAL, PEDIATRIA…)."""
    n = sin_tildes(nombre)
    return next((i for i, patron in enumerate(CURSOS_VIDA) if re.match(patron, n)), None)


def ordenar_conceptos(columnas_por_prefactura):
    """Un solo orden de columnas de concepto que respeta el orden de CADA Excel del SIE (listas de la más vieja a la
    más nueva): si un Excel trae A antes que B, A va antes que B. Si dos Excel ordenan distinto un par, manda lo que
    dicen más prefacturas y, empatados, el de la más vieja; lo que el SIE no ordena entre sí, por primera aparición.
    Los cursos de vida van siempre primero y en su orden (PRIMERA INFANCIA … ADULTO MAYOR)."""
    votos, rango = {}, {}
    for cols in columnas_por_prefactura:
        cols = list(dict.fromkeys(cols))
        for i, a in enumerate(cols):
            rango.setdefault(a, len(rango))
            for b in cols[i + 1:]:
                votos[(a, b)] = votos.get((a, b), 0) + 1
    antes = {n: set() for n in rango}            # concepto → los que van antes
    for (a, b), v in votos.items():
        w = votos.get((b, a), 0)
        if v > w or (v == w and rango[a] < rango[b]):
            antes[b].add(a)
    orden, puestos, faltan = [], set(), set(rango)
    while faltan:
        libres = [n for n in faltan if antes[n] <= puestos]
        n = min(libres or faltan, key=rango.get)   # sin libres = órdenes en círculo: se rompe por primera aparición
        orden.append(n)
        puestos.add(n)
        faltan.discard(n)
    cursos = sorted((n for n in orden if curso_de_vida(n) is not None), key=curso_de_vida)   # estable: empates, como venían
    return cursos + [n for n in orden if curso_de_vida(n) is None]


def armar(con, catalogo, anio):
    """Por contrato (del listado), régimen y mes: la última prefactura que lo trae, con sus valores tal cual del
    Excel y las liquidaciones anteriores de ese mes (las que reemplazó). Con otrosí, los meses del año siguiente
    que se radican con el contrato van como 13 (enero), 14 (febrero)…"""
    cat = {c["contrato"]: c for c in catalogo}
    otrosi = {c: meses_otrosi(c, x.get("fin"), anio) for c, x in cat.items()}
    prefs = {}
    for r in con.execute("SELECT consecutivo, descripcion, fecha_ini, fecha_fin, anio, mes, regimen, aviso, columnas, "
                         "n_filas, vigente, primera_vez, ultima_descarga FROM prefacturas WHERE anio IN (?, ?)",
                         (anio, anio + 1)):
        prefs[r[0]] = r
    grupos = {}     # (contrato, régimen, mes de la vista) → filas de la más nueva a la más vieja
    nuestros = {}   # consecutivo → [contratos del listado, valor]
    mes_vista = {}  # consecutivo → mes en la vista del año (13, 14… si es del otrosí)
    for k, contrato, nit, ips, muni, total, afil, conceptos in con.execute(
            "SELECT f.consecutivo, f.contrato, f.nit, f.ips, f.municipio, f.total, f.afiliados, f.conceptos "
            "FROM prefactura_filas f JOIN prefacturas p ON p.consecutivo=f.consecutivo "
            "WHERE p.anio IN (?, ?) ORDER BY f.consecutivo DESC", (anio, anio + 1)):
        if contrato not in cat:
            continue
        p = prefs[k]
        mes = p[5]
        if p[4] == anio + 1:   # año siguiente: solo los meses del otrosí del contrato
            if not mes or mes > otrosi.get(contrato, 0):
                continue
            mes = 12 + mes
        mes_vista[k] = mes
        n = nuestros.setdefault(k, [0, 0.0])
        n[0] += 1
        n[1] += total or 0
        if not p[10] or not mes or p[6] not in ("RS", "RC"):
            continue   # no vigente, o sin mes / régimen: se lista en «Revisar», no se usa
        grupos.setdefault((contrato, p[6], mes), []).append((k, nit, ips, muni, total, afil, conceptos))

    # orden de los conceptos: uno solo que respeta el orden de columnas del Excel del SIE de CADA prefactura de la
    # vista, así cada contrato sale como en su Excel aunque llegue una prefactura nueva de otro contrato con otro orden
    # (antes mandaba la prefactura más nueva y una de otro contrato le cambió el orden a todos)
    en_vista = sorted({x[0] for lst in grupos.values() for x in lst})
    secuencias = [json.loads(prefs[k][8] or "[]") for k in en_vista]
    conocidos = {n for sq in secuencias for n in sq}
    sueltos = sorted({n for lst in grupos.values() for n in json.loads(lst[0][6] or "{}")} - conocidos)   # no debería haber
    conceptos = ordenar_conceptos(secuencias + [[n] for n in sueltos])
    pos = {nom: i for i, nom in enumerate(conceptos)}

    liq, info, uso = {}, {}, {}
    for (contrato, rg, mes), lst in grupos.items():
        k, nit, ips, muni, total, afil, cjson = lst[0]
        cv = {}
        for nom, v in json.loads(cjson or "{}").items():
            if nom not in pos:
                pos[nom] = len(conceptos)
                conceptos.append(nom)
            if v:
                cv[str(pos[nom])] = v
        liq.setdefault(contrato, {}).setdefault(rg, {})[str(mes)] = {
            "p": k, "t": total, "af": afil, "c": cv, "prev": [[x[0], x[4], x[5]] for x in lst[1:]]}
        uso[k] = uso.get(k, 0) + 1
        if contrato not in info or k > info[contrato][3]:
            info[contrato] = [nit, ips, muni, k]

    ult = con.execute("SELECT inicio, fin, contratos, consultados, prefacturas, descargadas, errores, avisos, completa "
                      "FROM corridas ORDER BY inicio DESC LIMIT 1").fetchone()
    corrida = None
    if ult:
        previa = con.execute("SELECT 1 FROM corridas WHERE inicio<? LIMIT 1", (ult[0],)).fetchone()
        corrida = {"inicio": ult[0], "fin": ult[1], "contratos": ult[2], "consultados": ult[3], "prefacturas": ult[4],
                   "descargadas": ult[5], "errores": json.loads(ult[6] or "{}"), "avisos": json.loads(ult[7] or "[]"),
                   "completa": bool(ult[8]), "primera": not previa,
                   "nuevas": sorted((k for k, p in prefs.items() if (p[11] or "") >= ult[0]), reverse=True)}
        if not ult[8]:   # la última fue parcial (algunos contratos o con errores): también la última completa
            c = con.execute("SELECT inicio, fin, contratos, consultados, prefacturas, descargadas, avisos FROM corridas "
                            "WHERE completa=1 ORDER BY inicio DESC LIMIT 1").fetchone()
            if c:
                corrida["ultima_completa"] = {"inicio": c[0], "fin": c[1], "contratos": c[2], "consultados": c[3],
                                              "prefacturas": c[4], "descargadas": c[5]}
                # los avisos de la última completa siguen valiendo (la parcial solo revisó algunos contratos)
                corrida["avisos"] += [a for a in json.loads(c[6] or "[]") if a not in corrida["avisos"]]
    return {
        "anio": anio,
        "corrida": corrida,
        "conceptos": conceptos,
        "cursos": [i for i, n in enumerate(conceptos) if curso_de_vida(n) is not None],   # índices, en su orden
        "pref": {str(k): {"d": p[1], "fi": p[2], "ff": p[3], "m": mes_vista.get(k, p[5]), "r": p[6], "av": p[7] or "", "vig": int(p[10] or 0),
                          "n": nuestros.get(k, [0, 0])[0], "v": nuestros.get(k, [0, 0])[1], "uso": uso.get(k, 0),
                          "nuevo": p[11], "bajada": p[12]}
                 for k, p in sorted(prefs.items(), reverse=True) if k in nuestros or (p[4] == anio and (p[7] or ""))},
        "liq": liq,
        "info": {c: v[:3] for c, v in info.items()},
        "sin": sorted(c for c in cat if c not in liq),
    }
