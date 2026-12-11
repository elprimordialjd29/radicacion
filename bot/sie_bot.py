#!/usr/bin/env python3
"""
SIE Dusakawi — Bot de seguimiento de radicación (Cápita)

Flujo:
  1. Inicia sesión en el SIE (asdempleados.dusakawiepsi.com:8080/sie_dusakawi)
  2. Abre Gestión de Cuentas Médicas > Consulta Recepción
  3. Para cada contrato de contratos.txt: Tipo Régimen + Tipo Contrato Cápita +
     Estado = Radicado -> Buscar -> lee todos los registros de la tabla
  4. Filtra por los meses pedidos (Fecha Recepción), guarda Excel y compara
     con la corrida anterior para avisar qué se radicó nuevo.

Uso:
  python sie_bot.py enero febrero
  python sie_bot.py enero febrero --anio 2026 --regimen RS
  python sie_bot.py --todos            (sin filtro de mes)
  python sie_bot.py enero --oculto     (sin ver el navegador)
"""
import argparse
import getpass
import os
import re
import sqlite3
import subprocess
import sys
import json
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd

import modalidad
import rips_json
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = Path(__file__).resolve().parent
BASE_URL = "http://asdempleados.dusakawiepsi.com:8080/sie_dusakawi"
LOGIN_URL = f"{BASE_URL}/login.xhtml"
CONSULTA_URL = (f"{BASE_URL}/pages/audit/reception_consulta_support_rips/"
                "reception_consulta_support_rips.xhtml?SW_CREACION_EPS=1")

DESCARGAS = BASE / "descargas"
LOGS = BASE / "logs"
DB = BASE / "historial.db"

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}
NOMBRE_MES = {v: k.capitalize() for k, v in MESES.items() if k != "setiembre"}


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def notificar(titulo, texto):
    """Notificación nativa de macOS (no falla si no se puede)."""
    if sys.platform != "darwin":
        return
    texto = texto.replace('"', "'")
    try:
        subprocess.run(["osascript", "-e",
                        f'display notification "{texto}" with title "{titulo}"'],
                       check=False, capture_output=True)
    except Exception:
        pass


# ----------------------------------------------------------------- contratos
def cargar_contratos(ruta):
    """Devuelve (lista de contratos, {contrato: datos del listado}).
    Acepta el Excel CONTRATOS_CAPITADOS (MUNICIPIO, NIT, prestador, No. CONTRATO,
    INICIO, FIN, ESTADO DEL CONTRATO, VALOR CONTRATO) o un .txt con uno por línea."""
    ruta = Path(ruta).expanduser()
    if not ruta.exists():
        sys.exit(f"No existe el listado de contratos: {ruta}\n"
                 "Configura SIE_CONTRATOS en bot/.env con la ruta del Excel.")
    meta = {}
    if ruta.suffix.lower() == ".json":
        # [{"contrato": "...", "prestador": "...", "inicio": "YYYY-MM-DD", ...}, ...]
        filas = json.loads(ruta.read_text(encoding="utf-8"))
        valores = []
        for f in filas:
            c = str(f.get("contrato", "")).strip()
            if c:
                valores.append(c)
                meta[c] = {k: str(f.get(k) or "") for k in ("prestador", "nit", "municipio", "inicio",
                                                          "fin", "estado_contrato", "valor_contrato")}
    elif ruta.suffix.lower() in (".xlsx", ".xls", ".csv"):
        df = pd.read_csv(ruta, dtype=str) if ruta.suffix.lower() == ".csv" \
            else pd.read_excel(ruta, dtype=str)
        cols = [str(c) for c in df.columns]
        df.columns = cols
        c_con = next((c for c in cols if "contrat" in c.lower() and "estado" not in c.lower()
                      and "valor" not in c.lower()), cols[0])
        busca = lambda *k: next((c for c in cols if all(x in c.lower() for x in k)), None)
        c_nit = busca("nit")
        # el nombre del prestador viene en una columna sin título junto al NIT
        c_pre = busca("prestador") or busca("ips") or next(
            (c for c in cols if c.startswith("Unnamed") or not c.strip()), None)
        campos = {"prestador": c_pre, "nit": c_nit, "municipio": busca("municip"),
                  "inicio": busca("inicio"), "fin": busca("fin"),
                  "estado_contrato": busca("estado"), "valor_contrato": busca("valor", "contrato")}
        valores = []
        for _, r in df.iterrows():
            v = str(r[c_con]).strip() if pd.notna(r[c_con]) else ""
            if not v:
                continue
            valores.append(v)
            meta[v] = {k: (str(r[c]).strip() if c and pd.notna(r[c]) else "")
                       for k, c in campos.items()}
            for k in ("inicio", "fin"):
                meta[v][k] = meta[v][k][:10]
    else:
        valores = ruta.read_text(encoding="utf-8").splitlines()
    vistos, lista = set(), []
    for v in valores:
        v = str(v).strip()
        if v and not v.startswith("#") and v not in vistos:
            vistos.add(v)
            lista.append(v)
    return lista, aplicar_otrosi(meta)


OTROSI = BASE / "otrosi.json"


def aplicar_otrosi(meta):
    """Otrosí (bot/otrosi.json, p. ej. {"2026": "2027-02"}): los contratos de esa vigencia que terminan en diciembre
    se siguen consultando y radicando hasta ese mes. Agrega «fin_otrosi» (último día de ese mes); «fin» queda igual,
    así el tope mensual del reporte (valor ÷ meses de vigencia) no cambia."""
    try:
        cfg = json.loads(OTROSI.read_text(encoding="utf-8")) if OTROSI.exists() else {}
    except ValueError:
        cfg = {}
    for c, m in meta.items():
        vig = modalidad.vigencia(c)   # cápita y PGP («PGP-…-2026-05-SM»): el mismo otrosí, sin importar el inicio
        hasta = str(cfg.get(str(vig)) or "") if vig else ""
        if not re.fullmatch(r"\d{4}-\d{2}", hasta) or str(m.get("fin") or "")[:7] != f"{vig}-12":
            continue
        a, mm = map(int, hasta.split("-"))
        m["fin_otrosi"] = (pd.Timestamp(a, mm, 1) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d")
    return meta


def vigente_en(meta, anio, meses):
    """True si el contrato está vigente en al menos uno de los meses pedidos (con el otrosí, hasta su último mes)."""
    if not meses or not meta.get("inicio"):
        return True
    ini = pd.to_datetime(meta.get("inicio"), errors="coerce")
    fin = pd.to_datetime(meta.get("fin_otrosi") or meta.get("fin") or f"{anio}-12-31", errors="coerce")
    for m in meses:
        p_ini = pd.Timestamp(anio, m, 1)
        p_fin = p_ini + pd.offsets.MonthEnd(0)
        if (pd.isna(ini) or ini <= p_fin) and (pd.isna(fin) or fin >= p_ini):
            return True
    return False


def parsear_meses(tokens):
    meses = []
    for t in tokens:
        t = t.strip().lower()
        if t.isdigit() and 1 <= int(t) <= 12:
            meses.append(int(t))
        elif t in MESES:
            meses.append(MESES[t])
        else:
            sys.exit(f"Mes no reconocido: {t}")
    return sorted(set(meses))


# ------------------------------------------------------------ helpers de UI
def esperar_ajax(page, timeout=60000):
    """Espera a que PrimeFaces/jQuery terminen sus peticiones AJAX."""
    try:
        page.wait_for_function(
            """() => {
                const pfOk = !window.PrimeFaces || !PrimeFaces.ajax ||
                             PrimeFaces.ajax.Queue.isEmpty();
                const jqOk = !window.jQuery || jQuery.active === 0;
                return pfOk && jqOk;
            }""", timeout=timeout)
    except PWTimeout:
        log("  (aviso) el servidor tardó demasiado en responder")
    page.wait_for_timeout(400)


def xp_label(texto):
    # primer elemento visible cuyo texto propio es exactamente `texto`
    return f"(//*[not(self::script) and not(self::th) and normalize-space(text())='{texto}'])[1]"


def campo_texto(page, label):
    return page.locator(
        f"xpath={xp_label(label)}/following::input[not(@type='hidden')][1]")


def menu_de(page, label):
    return page.locator(
        f"xpath={xp_label(label)}/following::div[contains(concat(' ',normalize-space(@class),' '),' ui-selectonemenu ')][1]")


def valor_menu(page, label):
    try:
        return menu_de(page, label).locator(".ui-selectonemenu-label").inner_text(timeout=3000).strip()
    except Exception:
        return ""


def elegir_menu(page, label, deseado):
    """Selecciona en un selectOneMenu de PrimeFaces. Coincidencia exacta y,
    si no hay, la primera opción que CONTIENE el texto (sin tildes/mayúsculas)."""
    menu = menu_de(page, label)
    menu.wait_for(state="visible", timeout=20000)
    menu_id = menu.get_attribute("id")
    menu.click()
    panel = page.locator(f"[id='{menu_id}_panel']")
    panel.wait_for(state="visible", timeout=10000)
    items = panel.locator("li.ui-selectonemenu-item")
    textos = [t.strip() for t in items.all_inner_texts()]

    def norm(s):
        s = s.lower()
        for a, b in zip("áéíóú", "aeiou"):
            s = s.replace(a, b)
        return s.strip()

    idx = next((i for i, t in enumerate(textos) if norm(t) == norm(deseado)), None)
    if idx is None:
        idx = next((i for i, t in enumerate(textos) if norm(deseado) in norm(t)), None)
    if idx is None:
        page.keyboard.press("Escape")
        raise RuntimeError(f"'{deseado}' no está en '{label}'. Opciones: {textos}")
    items.nth(idx).click()
    esperar_ajax(page)
    return textos[idx]


def evidencia(page, nombre):
    """Guarda captura + HTML para diagnosticar fallos."""
    LOGS.mkdir(exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    try:
        page.screenshot(path=str(LOGS / f"{marca}_{nombre}.png"), full_page=True)
        (LOGS / f"{marca}_{nombre}.html").write_text(page.content(), encoding="utf-8")
        log(f"  evidencia guardada en logs/{marca}_{nombre}.png")
    except Exception:
        pass


# --------------------------------------------------------------- navegación
def ir(page, url, intentos=3):
    """page.goto con reintentos: el SIE a veces tarda más de un minuto en responder."""
    for i in range(intentos):
        try:
            return page.goto(url, wait_until="domcontentloaded", timeout=90000)
        except PWTimeout:
            if i == intentos - 1:
                raise
            log(f"  el SIE no respondió a tiempo; reintento {i + 2}/{intentos} en {15 * (i + 1)} s…")
            page.wait_for_timeout(15000 * (i + 1))


def aviso_sie(page):
    """Texto del aviso amarillo/rojo que muestra el SIE (p. ej. 'El usuario ingresado se encuentra inactivo')."""
    try:
        t = page.locator(".ui-messages, .ui-growl, .ui-message").all_inner_texts()
        return " ".join(" ".join(t).split())[:200]
    except Exception:
        return ""


def iniciar_sesion(page, usuario, clave, anio, intentos=3):
    """Ingresa al SIE; si el SIE tarda en responder al botón Ingresar, vuelve a intentar."""
    for i in range(intentos):
        try:
            return _iniciar_sesion(page, usuario, clave, anio)
        except PWTimeout:
            if i == intentos - 1:
                raise
            log(f"  el SIE tardó demasiado en el ingreso; reintento {i + 2}/{intentos} en {20 * (i + 1)} s…")
            page.wait_for_timeout(20000 * (i + 1))


def _iniciar_sesion(page, usuario, clave, anio):
    log("Abriendo login del SIE…")
    ir(page, LOGIN_URL)
    page.locator("xpath=//label[normalize-space()='Usuario']/following::input[1]").fill(usuario)
    page.locator("input[type=password]").fill(clave)
    anio_in = page.locator("xpath=//label[normalize-space()='Año Trabajo']/following::input[1]")
    if anio_in.count():
        anio_in.fill(str(anio))
    # el SIE puede tardar más de 30 s en entrar: no esperar la navegación dentro del clic
    page.get_by_role("button", name="Ingresar").click(no_wait_after=True)
    try:
        page.wait_for_url(re.compile(r"home\.xhtml|index\.xhtml"), timeout=90000)
    except PWTimeout:
        if "login" in page.url:
            evidencia(page, "login_fallido")
            msg = aviso_sie(page)
            sys.exit(f"No se pudo iniciar sesión. SIE dice: {msg}" if msg
                     else "No se pudo iniciar sesión. Revisa usuario/clave en el archivo .env")
    log("Sesión iniciada ✔")


def abrir_consulta(page):
    log("Abriendo Consulta Recepción…")
    ir(page, CONSULTA_URL)
    esperar_ajax(page)
    if page.locator(f"xpath={xp_label('Número Contrato Prestador')}").count() == 0:
        # Plan B: entrar por el menú como lo haría una persona
        log("  entrando por el menú Gestión de Cuentas Médicas…")
        ir(page, f"{BASE_URL}/medical_accounts.xhtml?URL_ANTERIOR=medical_accounts")
        page.get_by_text("Consulta Recepción", exact=True).first.click()
        page.wait_for_load_state("domcontentloaded")
        esperar_ajax(page)
    campo_texto(page, "Número Contrato Prestador").wait_for(state="visible", timeout=30000)
    log("Consulta Recepción lista ✔")


def configurar_filtros(page, regimen, tipo_contrato, estado, cantidad):
    """Pone Tipo Régimen, Tipo Contrato, Estado y Cantidad (solo si cambiaron)."""
    if regimen and valor_menu(page, "Tipo Régimen").lower() != regimen.lower():
        log(f"  Tipo Régimen → {elegir_menu(page, 'Tipo Régimen', regimen)}")
    if tipo_contrato.lower() not in valor_menu(page, "Tipo Contrato").lower():
        log(f"  Tipo Contrato → {elegir_menu(page, 'Tipo Contrato', tipo_contrato)}")
    if estado.lower() not in valor_menu(page, "Estado").lower():
        log(f"  Estado → {elegir_menu(page, 'Estado', estado)}")
    cant = campo_texto(page, "Cantidad")
    if cant.count() and cant.input_value() != str(cantidad):
        cant.fill(str(cantidad))


LEER_TABLA_JS = r"""
() => {
  const tablas = [...document.querySelectorAll('.ui-datatable')];
  const dt = tablas.find(t => [...t.querySelectorAll('thead th')]
                     .some(th => th.innerText.trim() === 'Estado'));
  if (!dt) return {headers: [], rows: [], next: false};
  const headers = [...dt.querySelectorAll('thead th')]
                    .map(th => th.innerText.replace(/\s+/g, ' ').trim());
  const rows = [...dt.querySelectorAll('tbody > tr')]
     .filter(tr => !tr.classList.contains('ui-datatable-empty-message'))
     .map(tr => [...tr.children].map(td => td.innerText.replace(/\s+/g, ' ').trim()));
  const nx = dt.querySelector('.ui-paginator-next');
  const next = !!nx && !nx.classList.contains('ui-state-disabled');
  return {headers, rows, next};
}
"""


# Columna (0 = primera) del ícono "hoja" que descarga el soporte de RIPS,
# el que está justo después del ojo.
COL_SOPORTE = 3
SOPORTES = DESCARGAS / "soportes"


def limpiar_nombre(s):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(s)).strip("_") or "sin_nombre"


def descargar_soporte(page, fila, contrato, recepcion):
    """Clic en la hojita de la fila y guarda el archivo. Si ya se descargó
    antes, reutiliza el archivo (no vuelve a bajarlo)."""
    carpeta = SOPORTES / limpiar_nombre(contrato)
    carpeta.mkdir(parents=True, exist_ok=True)
    previos = list(carpeta.glob(f"{limpiar_nombre(recepcion)}__*"))
    if previos:
        return previos[0]
    boton = fila.locator('button[title*="soporte de Rips"]').first
    if not boton.count():  # respaldo: 4ª columna de íconos
        boton = fila.locator("td").nth(COL_SOPORTE).locator("a, button").first
    with page.expect_download(timeout=90000) as dl:
        boton.click()
    d = dl.value
    destino = carpeta / f"{limpiar_nombre(recepcion)}__{limpiar_nombre(d.suggested_filename)}"
    d.save_as(str(destino))
    esperar_ajax(page)
    return destino


def leer_textos(ruta):
    """Devuelve el texto del soporte (soporta .txt o .zip con varios archivos)."""
    ruta = Path(ruta)
    datos = []
    if zipfile.is_zipfile(ruta):
        with zipfile.ZipFile(ruta) as z:
            datos = [z.read(n) for n in z.namelist() if not n.endswith("/")]
    else:
        datos = [ruta.read_bytes()]
    textos = []
    for b in datos:
        for enc in ("utf-8", "latin-1"):
            try:
                textos.append(b.decode(enc))
                break
            except UnicodeDecodeError:
                continue
    return "\n".join(textos)


RE_FECHA = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")


def periodo_soporte(ruta):
    """Saca el periodo de atención de la sección ARCHIVO-CONSULTAS.
    Si no hay consultas, usa las fechas de los demás servicios.
    Nunca usa USUARIOS (fechas de nacimiento) ni FACTURAS."""
    secciones = rips_json.leer_plano(leer_textos(ruta))
    # lo que trae el RIPS "por dentro": n.º de factura, usuarios y servicios
    fac = ""
    if secciones.get("FACTURAS"):
        c = rips_json._campos(secciones["FACTURAS"][0])
        fac = c[1] if len(c) > 1 else ""
    dentro = {"Factura RIPS": fac, "Usuarios RIPS": len(secciones.get("USUARIOS", [])),
              "Servicios RIPS": sum(len(v) for k, v in secciones.items() if k not in ("USUARIOS", "FACTURAS"))}

    def fechas_de(lineas):
        return [(int(a), int(m), int(d)) for l in lineas for a, m, d in RE_FECHA.findall(l)]

    fuente = "CONSULTAS"
    fechas = fechas_de(secciones.get("CONSULTAS", []))
    if not fechas:
        fuente = "OTROS SERVICIOS"
        fechas = fechas_de([l for k, v in secciones.items()
                            if k not in ("FACTURAS", "USUARIOS", "CONSULTAS") for l in v])
    if not fechas:
        return {"Periodo Año": None, "Periodo Mes N": None, "Fecha atención mín": "",
                "Fecha atención máx": "", "Nº registros con fecha": 0, "Fuente periodo": "SIN FECHAS",
                "Meses en RIPS": 0, **dentro}
    conteo = Counter((a, m) for a, m, _ in fechas)
    (anio, mes), _ = conteo.most_common(1)[0]
    fmt = lambda f: f"{f[0]:04d}-{f[1]:02d}-{f[2]:02d}"
    return {"Periodo Año": anio, "Periodo Mes N": mes,
            "Fecha atención mín": fmt(min(fechas)), "Fecha atención máx": fmt(max(fechas)),
            "Nº registros con fecha": len(fechas),
            "Fuente periodo": fuente + (" (varios meses)" if len(conteo) > 1 else ""),
            "Meses en RIPS": sum(1 for v in conteo.values() if v >= 0.1 * len(fechas)), **dentro}


def buscar_contrato(page, contrato, con_soportes=True, regimen=""):
    campo = campo_texto(page, "Número Contrato Prestador")
    campo.fill("")
    campo.fill(contrato)
    # OJO: la barra superior tiene otro botón "buscar" (cmdGeneralSearch) que abre un diálogo
    # de búsqueda en el menú; el de la consulta es #cmdBuscar dentro del formulario formMtto.
    boton = page.locator("#cmdBuscar")
    if not boton.count():
        boton = page.locator("form#formMtto button", has_text="Buscar").first
    boton.click()
    esperar_ajax(page)
    page.wait_for_timeout(800)

    tabla = page.locator(".ui-datatable").filter(
        has=page.locator("th", has_text="Estado")).first
    headers, filas, extras = [], [], []
    for _ in range(200):  # páginas
        data = page.evaluate(LEER_TABLA_JS)
        headers = data["headers"] or headers
        for i, r in enumerate(data["rows"]):
            filas.append(r)
            info = {}
            if con_soportes:
                # índice de "Recepción RIPS" para nombrar el archivo
                idx = next((k for k, h in enumerate(headers) if "recepci" in h.lower()
                            and "rips" in h.lower() and "usuario" not in h.lower()), None)
                recepcion = r[idx] if idx is not None and idx < len(r) else f"fila{len(filas)}"
                try:
                    ruta = descargar_soporte(page, tabla.locator("tbody > tr").nth(i),
                                             contrato, recepcion)
                    info = periodo_soporte(ruta)
                    info["Archivo soporte"] = str(ruta.relative_to(BASE))
                    log(f"    soporte {recepcion}: periodo "
                        f"{info['Periodo Mes N'] or '?'}/{info['Periodo Año'] or '?'}")
                except Exception as e:
                    info = {"Fuente periodo": "ERROR DESCARGA: " + str(e).splitlines()[0][:100]}
                    log(f"    soporte {recepcion}: no se pudo descargar")
            extras.append(info)
        if not data["next"]:
            break
        page.locator(".ui-datatable .ui-paginator-next").first.click()
        esperar_ajax(page)

    if not filas:
        return pd.DataFrame()
    n = max(len(r) for r in filas)
    headers = (headers + [""] * n)[:n]
    # columnas sin título = íconos de acción -> se descartan
    nombres = [h if h else f"_c{i}" for i, h in enumerate(headers)]
    df = pd.DataFrame([(r + [""] * n)[:n] for r in filas], columns=nombres)
    df = df[[c for c in df.columns if not c.startswith("_c")]]
    df.insert(0, "Contrato Consultado", contrato)
    df.insert(1, "Régimen", regimen)
    if con_soportes:
        df = pd.concat([df, pd.DataFrame(extras)], axis=1)
    return df


# ------------------------------------------------------------- procesamiento
def col(df, *claves):
    if len(claves) == 1:  # coincidencia exacta primero (evita que "ips" caiga en "Recepción RIPS")
        exacta = next((c for c in df.columns if c.strip().lower() == claves[0]), None)
        if exacta:
            return exacta
    for c in df.columns:
        lc = c.lower()
        if all(k in lc for k in claves):
            return c
    return None


def a_numero(v):
    s = re.sub(r"[^\d,.-]", "", str(v))
    if not s:
        return 0.0
    s = s.replace(".", "").replace(",", ".")  # formato $12.818.852
    try:
        return float(s)
    except ValueError:
        return 0.0


def preparar(df, por_soporte=True):
    """Año/Mes = periodo de atención sacado del soporte RIPS (ARCHIVO-CONSULTAS).
    Con --por-recepcion se usa la Fecha Recepción del SIE."""
    if por_soporte and "Periodo Mes N" in df.columns:
        # Periodo = mes de la FACTURA que trae esas atenciones (bot/modalidad.py). Cápita, modelo VENCIDO: la
        # radicación de un mes trae el RIPS del mes ANTERIOR (la de abril trae las de marzo) → atención + 1.
        # PGP: cada factura trae las atenciones de su MISMO mes → atención + 0.
        a_at = pd.to_numeric(df["Periodo Año"], errors="coerce")
        m_at = pd.to_numeric(df["Periodo Mes N"], errors="coerce")
        des = df["Contrato Consultado"].map(modalidad.desfase)
        total = a_at * 12 + (m_at - 1) + des          # meses desde el año 0 (NaN si el soporte no trae fechas)
        df["Mes atención"] = m_at.map(NOMBRE_MES)
        df["Año"] = (total // 12).where(m_at.notna())
        df["Mes"] = (total % 12 + 1).where(m_at.notna()).map(NOMBRE_MES)
    else:
        c_fecha = col(df, "fecha", "recep")
        f = pd.to_datetime(df[c_fecha], errors="coerce", format="mixed") if c_fecha else pd.NaT
        df["Año"] = f.dt.year
        df["Mes"] = f.dt.month.map(NOMBRE_MES)
        df["Fuente periodo"] = "FECHA RECEPCIÓN"
    df = df.drop(columns=["Periodo Mes N"], errors="ignore")
    c_valor = col(df, "valor")
    df["Valor (número)"] = df[c_valor].map(a_numero) if c_valor else 0.0
    return df


COLS_HIST = {
    "clave": "TEXT PRIMARY KEY", "contrato": "TEXT", "recepcion": "TEXT", "ips": "TEXT",
    "fecha_recepcion": "TEXT", "estado": "TEXT", "radicacion": "TEXT", "valor": "REAL",
    "primera_vez": "TEXT", "ultima_vez": "TEXT", "periodo_anio": "INTEGER",
    "periodo_mes": "INTEGER", "fecha_min": "TEXT", "fecha_max": "TEXT", "fuente": "TEXT",
    "regimen": "TEXT", "factura": "TEXT", "n_usuarios": "INTEGER", "n_servicios": "INTEGER", "meses_rips": "INTEGER",
}


def abrir_db():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS registros(" +
                ", ".join(f"{k} {v}" for k, v in COLS_HIST.items()) + ")")
    existentes = {r[1] for r in con.execute("PRAGMA table_info(registros)")}
    for k, v in COLS_HIST.items():
        if k not in existentes:
            con.execute(f"ALTER TABLE registros ADD COLUMN {k} {v.replace('PRIMARY KEY', '')}")
    # qué contrato + mes se consultó y cuándo (para distinguir "pendiente" de "no consultado")
    cols = {r[1] for r in con.execute("PRAGMA table_info(consultas)")}
    if cols and "regimen" not in cols:  # versión anterior sin régimen → se migra como RS
        con.execute("ALTER TABLE consultas RENAME TO consultas_v1")
    con.execute("""CREATE TABLE IF NOT EXISTS consultas(
        contrato TEXT, anio INTEGER, mes INTEGER, regimen TEXT, fecha TEXT, resultado TEXT,
        PRIMARY KEY (contrato, anio, mes, regimen))""")
    if cols and "regimen" not in cols:
        con.execute("INSERT OR IGNORE INTO consultas SELECT contrato, anio, mes, 'RS', fecha, resultado "
                    "FROM consultas_v1")
        con.execute("DROP TABLE consultas_v1")
    con.execute("CREATE TABLE IF NOT EXISTS migraciones(nombre TEXT PRIMARY KEY, fecha TEXT)")
    if not con.execute("SELECT 1 FROM migraciones WHERE nombre='modelo_vencido'").fetchone():
        # periodos calculados con el mes de atención → mes de cápita (+1); los estimados se recalculan
        con.execute("""UPDATE registros SET
              periodo_anio = periodo_anio + CASE WHEN periodo_mes = 12 THEN 1 ELSE 0 END,
              periodo_mes = CASE WHEN periodo_mes = 12 THEN 1 ELSE periodo_mes + 1 END
            WHERE periodo_mes IS NOT NULL AND (fuente LIKE 'CONSULTAS%' OR fuente LIKE 'OTROS%')""")
        con.execute("""UPDATE registros SET periodo_anio = NULL, periodo_mes = NULL, fuente = 'SIN FECHAS'
            WHERE fuente LIKE 'ESTIMADO%'""")
        con.execute("INSERT INTO migraciones VALUES ('modelo_vencido', ?)", (datetime.now().astimezone().isoformat(timespec="seconds"),))
    if not con.execute("SELECT 1 FROM migraciones WHERE nombre='pgp_mes_atencion'").fetchone():
        # PGP: la factura de cada mes trae las atenciones de ese mismo mes. Lo guardado antes con la regla de la
        # cápita (mes de atención + 1) se corrige una vez; los estimados se recalculan y las consultas PGP se
        # vuelven a registrar en la próxima consulta.
        for clave, contrato, a, m, fuente in con.execute(
                "SELECT clave, contrato, periodo_anio, periodo_mes, fuente FROM registros").fetchall():
            if modalidad.desfase(contrato) != 0:
                continue
            if a and m and str(fuente or "").startswith(("CONSULTAS", "OTROS")):
                a_at, m_at = divmod(int(a) * 12 + int(m) - 2, 12)   # un mes antes (se había guardado atención + 1)
                con.execute("UPDATE registros SET periodo_anio=?, periodo_mes=? WHERE clave=?", (a_at, m_at + 1, clave))
            elif str(fuente or "").startswith(("ESTIMADO", "INICIAL")):
                con.execute("UPDATE registros SET periodo_anio=NULL, periodo_mes=NULL, fuente='SIN FECHAS' "
                            "WHERE clave=?", (clave,))
        for (contrato,) in con.execute("SELECT DISTINCT contrato FROM consultas").fetchall():
            if modalidad.desfase(contrato) == 0:
                con.execute("DELETE FROM consultas WHERE contrato=?", (contrato,))
        con.execute("INSERT INTO migraciones VALUES ('pgp_mes_atencion', ?)", (datetime.now().astimezone().isoformat(timespec="seconds"),))
        con.commit()   # la corrección queda guardada aunque quien abrió la base solo lea
    con.execute("""CREATE TABLE IF NOT EXISTS corridas(
        fecha TEXT PRIMARY KEY, meses TEXT, contratos INTEGER, radicados INTEGER,
        pendientes INTEGER, errores INTEGER, novedades INTEGER)""")
    return con


def actualizar_historial(df, regimen):
    """Guarda TODO lo encontrado (cualquier mes) y devuelve lo que es nuevo o cambió."""
    con = abrir_db()
    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    c_rec = col(df, "recepci", "rips") or col(df, "recepci")
    c_ips, c_est = col(df, "ips"), col(df, "estado")
    c_rad = col(df, "radicaci")
    c_fec = col(df, "fecha", "recep")
    hay_previos = con.execute("SELECT COUNT(*) FROM registros").fetchone()[0] > 0
    nuevos = []
    for i, r in df.iterrows():
        g = lambda c: (None if c is None or pd.isna(r.get(c)) else r.get(c))
        clave = f"{r['Contrato Consultado']}|{g(c_rec) or ''}"
        previo = con.execute("SELECT estado, radicacion, fuente FROM registros WHERE clave=?",
                             (clave,)).fetchone()
        est, rad = g(c_est) or "", g(c_rad) or ""
        anio = int(r["Año"]) if pd.notna(r.get("Año")) else None
        mes = MESES.get(str(r.get("Mes") or "").lower())
        datos = dict(contrato=r["Contrato Consultado"], recepcion=g(c_rec) or "",
                     ips=g(c_ips) or "", fecha_recepcion=g(c_fec) or "", estado=est,
                     radicacion=rad, valor=float(r.get("Valor (número)") or 0),
                     periodo_anio=anio, periodo_mes=mes,
                     fecha_min=g("Fecha atención mín") or "", fecha_max=g("Fecha atención máx") or "",
                     fuente=g("Fuente periodo") or "", regimen=r.get("Régimen") or regimen,
                     factura=g("Factura RIPS") or "", n_usuarios=int(g("Usuarios RIPS") or 0),
                     n_servicios=int(g("Servicios RIPS") or 0), meses_rips=int(g("Meses en RIPS") or 0),
                     ultima_vez=ahora)
        if previo is None:
            nuevos.append(i)
            datos.update(clave=clave, primera_vez=ahora)
            con.execute(f"INSERT INTO registros ({','.join(datos)}) VALUES "
                        f"({','.join('?' * len(datos))})", list(datos.values()))
        else:
            if (previo[0], previo[1]) != (est, rad):
                nuevos.append(i)
            # un periodo calculado desde el soporte RIPS no se reemplaza por uno "rápido"
            # (fecha de recepción) ni por un soporte que no se pudo leer
            soporte_previo = (previo[2] or "").startswith(("CONSULTAS", "OTROS", "ESTIMADO", "INICIAL"))
            soporte_nuevo = str(datos["fuente"]).startswith(("CONSULTAS", "OTROS"))
            if soporte_previo and not soporte_nuevo and not (
                    (previo[2] or "").startswith(("ESTIMADO", "INICIAL")) and datos["fuente"] == "SIN FECHAS"):
                for k in ("periodo_anio", "periodo_mes", "fecha_min", "fecha_max", "fuente"):
                    datos.pop(k)
            con.execute(f"UPDATE registros SET {', '.join(k + '=?' for k in datos)} WHERE clave=?",
                        list(datos.values()) + [clave])
    con.commit()
    con.close()
    return df.loc[nuevos], not hay_previos


def marcar_no_vigentes(consultados, df):
    """Si una recepción que estaba 'Radicado' ya no sale en la última consulta exitosa de su
    contrato y régimen (p. ej. se anuló, se devolvió o pasó a ajuste), deja de contarse."""
    presentes = {}
    if df is not None and not df.empty:
        c_rec = col(df, "recepci", "rips") or col(df, "recepci")
        for _, r in df.iterrows():
            presentes.setdefault((r["Contrato Consultado"], r.get("Régimen") or ""), set()).add(str(r.get(c_rec, "")))
    con = abrir_db()
    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    n = 0
    for contrato, reg in consultados:
        vistos = presentes.get((contrato, reg), set())
        for clave, rec in con.execute("SELECT clave, recepcion FROM registros WHERE contrato=? AND COALESCE(regimen,'')=? "
                                      "AND estado NOT LIKE 'NO VIGENTE%'", (contrato, reg)).fetchall():
            if str(rec) not in vistos:
                con.execute("UPDATE registros SET estado=?, ultima_vez=? WHERE clave=?",
                            ("NO VIGENTE (ya no figura como Radicado en el SIE)", ahora, clave))
                n += 1
    con.commit()
    con.close()
    return n


def estimar_periodos(meta=None):
    """Radicaciones cuyo soporte RIPS viene en cero (solo el encabezado de la factura).
    Modelo vencido: la cápita del PRIMER mes no lleva atenciones (la de abril trae las de marzo),
    así que el soporte en cero va al mes anterior al primer periodo confirmado del contrato y
    régimen (fuente INICIAL). Si ese mes ya está ocupado o no hay periodos confirmados, se usa
    el siguiente mes libre después del último confirmado (fuente ESTIMADO).
    PGP no tiene factura inicial en cero: su soporte sin atenciones va al mismo mes, pero como ESTIMADO."""
    meta = meta or {}
    # PGP no tiene factura inicial en cero: el mes es el mismo cálculo, pero queda como ESTIMADO (a revisar)
    inicial = lambda c: ("INICIAL · Cápita inicial (RIPS en cero)" if modalidad.modalidad_de(c) == "Cápita"
                         else "ESTIMADO (soporte PGP sin atenciones)")
    con = abrir_db()
    filas = con.execute("SELECT clave, contrato, regimen, fecha_recepcion, periodo_anio, periodo_mes, fuente "
                        "FROM registros WHERE estado NOT LIKE 'NO VIGENTE%'").fetchall()
    grupos = {}
    for f in filas:
        grupos.setdefault((f[1], f[2] or ""), []).append(f)
    confirmada = lambda fu: str(fu or "").startswith(("CONSULTAS", "OTROS"))
    n = 0
    for (contrato, _), regs in grupos.items():
        fecha = lambda f: pd.to_datetime(f[3], errors="coerce", format="mixed")
        regs.sort(key=lambda f: (fecha(f) if pd.notna(fecha(f)) else pd.Timestamp.max))
        ocupados = {(f[4], f[5]) for f in regs if f[4] and f[5] and confirmada(f[6])}
        sin = [f for f in regs if str(f[6] or "") == "SIN FECHAS" or str(f[6] or "").startswith(("ESTIMADO", "INICIAL"))]
        ini = meta.get(contrato, {}).get("inicio", "")
        ini_t = (int(ini[:4]), int(ini[5:7])) if len(ini) >= 7 else None
        if not sin or not (ocupados or ini_t):
            continue
        for f in sin:
            # 1) primer mes de vigencia del contrato (la cápita inicial va con RIPS en cero)
            # 2) mes anterior al primer periodo confirmado  3) siguiente mes libre tras el último
            previo = None
            if ocupados:
                p0 = min(ocupados)
                previo = (p0[0] - 1, 12) if p0[1] == 1 else (p0[0], p0[1] - 1)
            if ini_t and ini_t not in ocupados and (not ocupados or ini_t < min(ocupados)):
                (a, m), fuente = ini_t, inicial(contrato)
            elif previo and previo not in ocupados and (ini_t is None or previo >= ini_t):
                (a, m), fuente = previo, inicial(contrato)
            elif ocupados:
                a, m = max(ocupados)
                while (a, m) in ocupados:
                    a, m = (a + 1, 1) if m == 12 else (a, m + 1)
                fuente = "ESTIMADO (soporte sin atenciones)"
            else:
                continue
            con.execute("UPDATE registros SET periodo_anio=?, periodo_mes=?, fuente=? WHERE clave=?", (a, m, fuente, f[0]))
            ocupados.add((a, m))
            n += 1
    con.commit()
    con.close()
    return n


def registrar_consultas(resumen, meses, anio, regimen, contratos=None, df=None):
    # meses radicados por contrato y régimen (según el periodo de cada soporte)
    res_reg = {}
    if df is not None and not df.empty:
        for _, r in df.iterrows():
            m = MESES.get(str(r.get("Mes") or "").lower())
            if m:
                res_reg.setdefault(r["Contrato Consultado"], {}).setdefault(r.get("Régimen") or regimen, set()).add(m)
    con = abrir_db()
    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    for _, f in resumen.iterrows():
        if contratos is not None and f["Contrato"] not in contratos:
            continue
        for m in meses:
            # los contratos con error en este régimen ya vienen excluidos (se registran aparte)
            res = "RADICADO" if m in res_reg.get(f["Contrato"], {}).get(regimen, set()) else "SIN RADICAR"
            con.execute("INSERT OR REPLACE INTO consultas VALUES (?,?,?,?,?,?)",
                        (f["Contrato"], anio, m, regimen, ahora, res))
    con.commit()
    con.close()


def guardar_excel(df, contratos, meta, meses, anio, novedades, errores, fuera, sin_periodo=None):
    DESCARGAS.mkdir(exist_ok=True)
    etiqueta = "-".join(NOMBRE_MES[m] for m in meses) if meses else "todos"
    ruta = DESCARGAS / f"Radicacion_Capita_{etiqueta}_{anio}_{datetime.now():%Y%m%d_%H%M}.xlsx"
    visibles = [c for c in df.columns if not c.startswith("_")] if not df.empty else []

    # Matriz contrato x mes: cuántas radicaciones y por qué valor
    filas = []
    for c in contratos:
        sub = df[df["Contrato Consultado"] == c] if not df.empty else df
        m_ = meta.get(c, {})
        fila = {"Contrato": c, "Prestador": m_.get("prestador", ""),
                "Municipio": m_.get("municipio", ""), "Inicio": m_.get("inicio", "")}
        for m in (meses or []):
            sm = sub[sub["Mes"] == NOMBRE_MES[m]] if not sub.empty else sub
            fila[f"{NOMBRE_MES[m]} - Radicados"] = len(sm)
            fila[f"{NOMBRE_MES[m]} - Valor"] = float(sm["Valor (número)"].sum()) if len(sm) else 0.0
        fila["Total radicados"] = len(sub)
        err = next((v for k, v in errores.items() if k == c or k.startswith(c + " (")), None)
        fila["Estado"] = ("ERROR: " + err) if err else \
            "FUERA DE VIGENCIA" if c in fuera else ("RADICADO" if len(sub) else "SIN RADICAR")
        filas.append(fila)
    resumen = pd.DataFrame(filas)

    with pd.ExcelWriter(ruta, engine="openpyxl") as xw:
        resumen.to_excel(xw, sheet_name="Resumen", index=False)
        (df[visibles] if visibles else pd.DataFrame()).to_excel(xw, sheet_name="Detalle", index=False)
        (novedades[[c for c in novedades.columns if not c.startswith("_")]] if len(novedades)
         else pd.DataFrame({"Info": ["Sin novedades"]})).to_excel(xw, sheet_name="Novedades", index=False)
        resumen[resumen["Estado"] == "SIN RADICAR"].to_excel(xw, sheet_name="Pendientes", index=False)
        if sin_periodo is not None and len(sin_periodo):
            sin_periodo[[c for c in sin_periodo.columns if not c.startswith("_")]].to_excel(
                xw, sheet_name="Revisar (sin periodo)", index=False)
        for ws in xw.book.worksheets:
            for colcells in ws.columns:
                ancho = max(len(str(c.value or "")) for c in colcells[:200])
                ws.column_dimensions[colcells[0].column_letter].width = min(max(ancho + 2, 10), 45)
            ws.freeze_panes = "A2"
    return ruta, resumen


# ------------------------------------------------------------------ dashboard
def armar_dashboard(meta, ultima):
    """JSON para el dashboard: todo el historial + el listado de contratos.
    No incluye datos de pacientes (los soportes RIPS se quedan en este equipo)."""
    con = abrir_db()
    con.row_factory = sqlite3.Row
    regs = [dict(r) for r in con.execute(
        "SELECT contrato, recepcion, ips, fecha_recepcion, estado, radicacion, valor, "
        "periodo_anio, periodo_mes, fecha_min, fecha_max, fuente, regimen, primera_vez, "
        "factura, n_usuarios, n_servicios, meses_rips "
        "FROM registros WHERE estado NOT LIKE 'NO VIGENTE%' ORDER BY contrato, periodo_anio, periodo_mes")]
    no_vig = [dict(r) for r in con.execute(
        "SELECT contrato, recepcion, regimen, valor, periodo_anio, periodo_mes, fecha_recepcion, primera_vez, ultima_vez, "
        "fuente, factura, n_usuarios, n_servicios FROM registros WHERE estado LIKE 'NO VIGENTE%'")]
    cons = [dict(r) for r in con.execute("SELECT * FROM consultas")]
    corr = [dict(r) for r in con.execute("SELECT * FROM corridas ORDER BY fecha DESC LIMIT 30")]
    con.close()
    contratos = [{"contrato": k, **v} for k, v in meta.items()]
    return {"generado": datetime.now().astimezone().isoformat(timespec="seconds"), "version": 1,
            "contratos": contratos, "registros": regs, "consultas": cons,
            "corridas": corr, "ultima": ultima, "no_vigentes": no_vig}


def publicar(datos):
    """Sube el JSON al dashboard de Vercel (POST /api/subir con token)."""
    url = (os.getenv("SIE_DASHBOARD_URL") or "").rstrip("/")
    token = os.getenv("SIE_DASHBOARD_TOKEN") or ""
    local = DESCARGAS / "dashboard.json"
    DESCARGAS.mkdir(exist_ok=True)
    local.write_text(json.dumps(datos, ensure_ascii=False, default=str), encoding="utf-8")
    if not url or not token:
        log("Dashboard: sin SIE_DASHBOARD_URL/SIE_DASHBOARD_TOKEN en .env → solo copia local")
        return False
    req = urllib.request.Request(
        f"{url}/api/subir", method="POST",
        data=json.dumps(datos, ensure_ascii=False, default=str).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-token": token})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            log(f"Dashboard actualizado ✔ ({r.status}) {url}")
            return True
    except urllib.error.HTTPError as e:
        log(f"Dashboard: error {e.code} {e.read()[:200]!r}")
    except Exception as e:
        log(f"Dashboard: no se pudo publicar ({e})")
    return False


# ---------------------------------------------------------------------- main
def main():
    load_dotenv(BASE / ".env")
    ap = argparse.ArgumentParser(description="Seguimiento de radicación Cápita en SIE Dusakawi")
    ap.add_argument("meses", nargs="*", help="enero febrero … (o números 1-12)")
    ap.add_argument("--todos", action="store_true", help="no filtrar por mes")
    ap.add_argument("--anio", type=int, default=int(os.getenv("SIE_ANIO", datetime.now().year)))
    ap.add_argument("--regimen", default=os.getenv("SIE_REGIMEN", "RS,RC"),
                    help="Regímenes separados por coma: RS,RC (por defecto ambos)")
    ap.add_argument("--tipo", default=os.getenv("SIE_TIPO_CONTRATO", "Capita"))
    ap.add_argument("--estado", default="Radicado")
    ap.add_argument("--contratos", default=os.getenv("SIE_CONTRATOS", str(BASE / "contratos.xlsx")))
    ap.add_argument("--solo", nargs="*", help="consultar solo estos contratos (prueba)")
    ap.add_argument("--cantidad", type=int, default=5000)
    ap.add_argument("--oculto", action="store_true", help="navegador sin ventana")
    ap.add_argument("--sin-soportes", action="store_true",
                    help="no descargar soportes RIPS (más rápido; usa Fecha Recepción)")
    ap.add_argument("--por-recepcion", action="store_true",
                    help="filtrar meses por Fecha Recepción en vez del periodo del soporte")
    ap.add_argument("--incluir-fuera-vigencia", action="store_true",
                    help="consultar también contratos que no estaban vigentes en esos meses")
    ap.add_argument("--no-publicar", action="store_true", help="no subir al dashboard")
    ap.add_argument("--solo-publicar", action="store_true",
                    help="no consulta el SIE: recalcula estimados y republica el dashboard")
    a = ap.parse_args()

    if not a.meses and not a.todos:
        ap.error("Indica meses (ej: enero febrero) o usa --todos")
    meses = [] if a.todos else parsear_meses(a.meses)
    contratos, meta = cargar_contratos(a.contratos)
    if a.solo_publicar:
        log(f"Periodos asignados a soportes en cero: {estimar_periodos(meta)}")
        publicar(armar_dashboard(meta, {"fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
                                        "anio": a.anio, "meses": meses, "errores": {}, "novedades": []}))
        return
    if a.solo:
        contratos = [c for c in contratos if c in a.solo] or a.solo
    if not contratos:
        sys.exit("El listado de contratos está vacío.")
    regimenes = [r.strip().upper() for r in (a.regimen or "").split(",") if r.strip()] or [""]
    fuera = set() if a.incluir_fuera_vigencia else \
        {c for c in contratos if not vigente_en(meta.get(c, {}), a.anio, meses)}
    a_consultar = [c for c in contratos if c not in fuera]

    usuario = os.getenv("SIE_USUARIO") or input("Usuario SIE: ").strip()
    clave = os.getenv("SIE_CLAVE")
    if not clave:
        if not sys.stdin.isatty():
            sys.exit("ERROR: falta SIE_CLAVE en bot/.env (modo servidor)")
        clave = getpass.getpass("Clave SIE: ")

    log(f"{len(contratos)} contratos ({len(fuera)} fuera de vigencia, se consultan "
        f"{len(a_consultar)}) | meses: {', '.join(NOMBRE_MES[m] for m in meses) or 'todos'} "
        f"{a.anio} | régimen {', '.join(regimenes)} · {a.tipo} · {a.estado}")

    partes, errores = [], {}
    consultados_ok = set()
    sin_periodo = pd.DataFrame()
    if a_consultar:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=a.oculto, slow_mo=0 if a.oculto else 80)
            page = browser.new_page(viewport={"width": 1500, "height": 950},
                                    accept_downloads=True)
            page.set_default_timeout(30000)
            page.set_default_navigation_timeout(90000)
            try:
                iniciar_sesion(page, usuario, clave, a.anio)
                abrir_consulta(page)
                total = len(a_consultar) * len(regimenes)
                n = 0
                for reg in regimenes:
                    tipo = f"{a.tipo} {reg}" if reg else a.tipo   # "Capita RS" / "Capita RC"
                    log(f"=== Régimen {reg or '(sin filtro)'} · {tipo} ===")
                    for contrato in a_consultar:
                        n += 1
                        clave_err = f"{contrato} ({reg})" if len(regimenes) > 1 else contrato
                        for intento in (1, 2):
                            try:
                                configurar_filtros(page, reg, tipo, a.estado, a.cantidad)
                                df = buscar_contrato(page, contrato, not a.sin_soportes, reg)
                                log(f"[{n}/{total}] {contrato} {reg}: {len(df)} registros")
                                if not df.empty:
                                    partes.append(df)
                                consultados_ok.add((contrato, reg))
                                errores.pop(clave_err, None)
                                break
                            except Exception as e:
                                errores[clave_err] = str(e).splitlines()[0][:150]
                                log(f"[{n}/{total}] {contrato} {reg}: error ({errores[clave_err]})")
                                evidencia(page, f"error_{re.sub(r'[^A-Za-z0-9-]', '_', contrato)}_{reg}")
                                if intento == 1:
                                    abrir_consulta(page)  # recargar la página y reintentar
            finally:
                browser.close()

    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(
        columns=["Contrato Consultado", "Mes", "Año", "Valor (número)"])
    novedades, primera = df.iloc[0:0], True
    if df.empty and consultados_ok and not a.sin_soportes:
        marcar_no_vigentes(consultados_ok, df)
    if not df.empty:
        df = preparar(df, not (a.por_recepcion or a.sin_soportes))
        sin_periodo = df[df["Mes"].isna()]
        novedades, primera = actualizar_historial(df, regimenes[0])  # todo lo hallado, todos los meses
        no_vig = marcar_no_vigentes(consultados_ok, df)
        if no_vig:
            log(f"Radicaciones que ya no figuran como Radicado (anuladas/devueltas): {no_vig}")
        estimados = estimar_periodos(meta)
        if estimados:
            log(f"Periodos estimados (soporte RIPS sin atenciones): {estimados}")
        if meses:
            sel = (df["Año"] == a.anio) & (df["Mes"].isin([NOMBRE_MES[m] for m in meses]))
            df = df[sel]
            novedades = novedades[novedades.index.isin(df.index)]

    ruta, resumen = guardar_excel(df, contratos, meta, meses, a.anio, novedades, errores,
                                  fuera, sin_periodo)
    if meses:
        for reg in regimenes:
            con_error = {k.split(" (")[0] for k in errores if k.endswith(f"({reg})") or "(" not in k}
            registrar_consultas(resumen, meses, a.anio, reg,
                                contratos=set(a_consultar) - con_error, df=df)
            if con_error:  # los que fallaron en este régimen quedan como ERROR
                c = abrir_db()
                for ce in con_error:
                    for m in meses:
                        c.execute("INSERT OR REPLACE INTO consultas VALUES (?,?,?,?,?,?)",
                                  (ce, a.anio, m, reg, datetime.now().astimezone().isoformat(timespec="seconds"),
                                   "ERROR: " + next((v for k, v in errores.items() if k.startswith(ce)), "")))
                c.commit()
                c.close()

    radicados = int((resumen["Estado"] == "RADICADO").sum())
    pendientes = int((resumen["Estado"] == "SIN RADICAR").sum())
    con = abrir_db()
    con.execute("INSERT OR REPLACE INTO corridas VALUES (?,?,?,?,?,?,?)",
                (datetime.now().astimezone().isoformat(timespec="seconds"),
                 ",".join(str(m) for m in meses) or "todos", len(contratos), radicados,
                 pendientes, len(errores), 0 if primera else len(novedades)))
    con.commit()
    con.close()

    print("\n" + "=" * 60)
    print(f" Contratos con radicación : {radicados}/{len(contratos)}")
    print(f" Contratos sin radicar    : {pendientes}")
    print(f" Fuera de vigencia        : {len(fuera)}")
    print(f" Contratos con error      : {len(errores)}")
    print(f" Registros del periodo    : {len(df)}")
    if len(sin_periodo):
        print(f" Soportes sin fecha/error : {len(sin_periodo)} (hoja 'Revisar')")
    if not primera:
        print(f" NOVEDADES desde la última vez: {len(novedades)}")
    print(f" Excel: {ruta}")
    print(f"@@EXCEL {ruta}", flush=True)
    print("=" * 60)

    if not a.no_publicar:
        publicar(armar_dashboard(meta, {
            "fecha": datetime.now().astimezone().isoformat(timespec="seconds"), "anio": a.anio,
            "meses": meses, "radicados": radicados, "pendientes": pendientes,
            "fuera_vigencia": len(fuera), "errores": errores,
            "novedades": [] if primera else
            [f"{r['Contrato Consultado']}|{r.get(col(df, 'recepci', 'rips') or '', '')}"
             for _, r in novedades.iterrows()]}))

    aviso = f"{radicados}/{len(contratos)} contratos radicados, {pendientes} pendientes"
    if len(novedades) and not primera:
        aviso = f"{len(novedades)} radicaciones nuevas. " + aviso
    notificar("SIE · Radicación Cápita", aviso)
    if sys.platform == "darwin" and sys.stdout.isatty():
        subprocess.run(["open", str(ruta)], check=False)


if __name__ == "__main__":
    main()
