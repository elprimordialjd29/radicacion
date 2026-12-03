"""
Convierte el "Archivo plano" de RIPS que descarga el SIE Dusakawi a JSON con la
estructura de la Resolución 2275 de 2023 (una factura → usuarios → servicios).

Formato del plano (secciones separadas por "∞---- ARCHIVO-XXX ----∞|"):
  USUARIOS        campos 2275 tal cual (11)
  FACTURAS        numDocumentoIdObligado, numFactura, tipoNota, numNota
  CONSULTAS, PROCEDIMIENTOS, URGENCIAS, MEDICAMENTOS, OTROS:
                  [numFactura, tipoDocUsuario, numDocUsuario] + campos 2275 del servicio
  (cada línea termina en ",|" → el último campo vacío se descarta)

El orden se verificó contra soportes reales (número y forma de cada campo).
URGENCIAS en el SIE no trae fechaInicioAtencion: se deja en null.
Secciones desconocidas (p. ej. RECIEN_NACIDOS) se incluyen en "seccionesSinMapear".
"""
import json
import re
import sys
from pathlib import Path

USUARIO = ["tipoDocumentoIdentificacion", "numDocumentoIdentificacion", "tipoUsuario", "fechaNacimiento",
           "codSexo", "codPaisResidencia", "codMunicipioResidencia", "codZonaTerritorialResidencia",
           "incapacidad", "consecutivo", "codPaisOrigen"]

# (nombre en JSON 2275, campos después del prefijo, campo de texto libre que puede traer comas: el SIE no las
#  protege y la línea llega con campos de más, «corrida»; _ajustar los vuelve a unir en ese campo)
SERVICIOS = {
    "CONSULTAS": ("consultas", [
        "codPrestador", "fechaInicioAtencion", "numAutorizacion", "codConsulta",
        "modalidadGrupoServicioTecSal", "grupoServicios", "codServicio", "finalidadTecnologiaSalud",
        "causaMotivoAtencion", "codDiagnosticoPrincipal", "codDiagnosticoRelacionado1",
        "codDiagnosticoRelacionado2", "codDiagnosticoRelacionado3", "tipoDiagnosticoPrincipal",
        "tipoDocumentoIdentificacion", "numDocumentoIdentificacion", "vrServicio", "conceptoRecaudo",
        "valorPagoModerador", "numFEVPagoModerador", "consecutivo"], "numAutorizacion"),
    "PROCEDIMIENTOS": ("procedimientos", [
        "codPrestador", "fechaInicioAtencion", "idMIPRES", "numAutorizacion", "codProcedimiento",
        "viaIngresoServicioSalud", "modalidadGrupoServicioTecSal", "grupoServicios", "codServicio",
        "finalidadTecnologiaSalud", "tipoDocumentoIdentificacion", "numDocumentoIdentificacion",
        "codDiagnosticoPrincipal", "codDiagnosticoRelacionado", "codComplicacion", "vrServicio",
        "conceptoRecaudo", "valorPagoModerador", "numFEVPagoModerador", "consecutivo"], None),
    "URGENCIAS": ("urgencias", [
        "codPrestador", "causaMotivoAtencion", "codDiagnosticoPrincipal", "codDiagnosticoPrincipalE",
        "codDiagnosticoRelacionadoE1", "codDiagnosticoRelacionadoE2", "codDiagnosticoRelacionadoE3",
        "condicionDestinoUsuarioEgreso", "codDiagnosticoCausaMuerte", "fechaEgreso", "consecutivo"], None),
    "HOSPITALIZACION": ("hospitalizacion", [
        "codPrestador", "viaIngresoServicioSalud", "fechaInicioAtencion", "numAutorizacion",
        "causaMotivoAtencion", "codDiagnosticoPrincipal", "codDiagnosticoPrincipalE",
        "codDiagnosticoRelacionadoE1", "codDiagnosticoRelacionadoE2", "codDiagnosticoRelacionadoE3",
        "codComplicacion", "condicionDestinoUsuarioEgreso", "codDiagnosticoCausaMuerte", "fechaEgreso",
        "consecutivo"], None),
    "MEDICAMENTOS": ("medicamentos", [
        "codPrestador", "numAutorizacion", "idMIPRES", "fechaDispensAdmon", "codDiagnosticoPrincipal",
        "codDiagnosticoRelacionado", "tipoMedicamento", "codTecnologiaSalud", "nomTecnologiaSalud",
        "concentracionMedicamento", "unidadMedida", "formaFarmaceutica", "unidadMinDispensa",
        "cantidadMedicamento", "diasTratamiento", "tipoDocumentoIdentificacion",
        "numDocumentoIdentificacion", "vrUnitMedicamento", "vrServicio", "conceptoRecaudo",
        "valorPagoModerador", "numFEVPagoModerador", "consecutivo"], "nomTecnologiaSalud"),
    "OTROS": ("otrosServicios", [
        "codPrestador", "numAutorizacion", "idMIPRES", "fechaSuministroTecnologia", "tipoOS",
        "codTecnologiaSalud", "nomTecnologiaSalud", "cantidadOS", "tipoDocumentoIdentificacion",
        "numDocumentoIdentificacion", "vrUnitOS", "vrServicio", "conceptoRecaudo", "valorPagoModerador",
        "numFEVPagoModerador", "consecutivo"], "nomTecnologiaSalud"),
}
ORDEN_SERVICIOS = ["consultas", "procedimientos", "urgencias", "hospitalizacion", "recienNacidos",
                   "medicamentos", "otrosServicios"]
NUMERICOS = {"consecutivo", "vrServicio", "valorPagoModerador", "vrUnitMedicamento", "vrUnitOS",
             "cantidadMedicamento", "diasTratamiento", "cantidadOS", "concentracionMedicamento",
             "unidadMedida", "unidadMinDispensa"}


def _num(v):
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v


def _valor(campo, v):
    v = (v or "").strip()
    if v == "":
        return None
    return _num(v) if campo in NUMERICOS else v


def _campos(linea):
    linea = linea.strip()
    if linea.endswith("|"):
        linea = linea[:-1]
    partes = linea.split(",")
    if partes and partes[-1] == "":  # coma final antes de "|"
        partes = partes[:-1]
    return partes


def _ajustar(partes, n, campo_texto, nombres):
    """Si un texto libre trae comas, hay campos de más: se reúnen en ese campo."""
    if len(partes) <= n or not campo_texto:
        return (partes + [""] * n)[:n]
    i = nombres.index(campo_texto)
    extra = len(partes) - n
    return partes[:i] + [",".join(partes[i:i + extra + 1])] + partes[i + extra + 1:]


def leer_plano(texto):
    secciones, actual = {}, None
    for linea in texto.splitlines():
        m = re.search(r"ARCHIVO-([A-Za-z_]+)", linea)
        if m:
            actual = m.group(1).upper()
            secciones.setdefault(actual, [])
            continue
        s = linea.strip()
        # fuera: líneas vacías, separadores «****|» y títulos de sección («****USUARIOS****|», «****FACTURAS****|»),
        # que el SIE pone al inicio de cada sección y no son registros (contarlos daba un usuario de más)
        if not actual or not s or s == "|" or set(s) <= set("*|") or (s.startswith("*") and "," not in s):
            continue
        secciones[actual].append(s)
    return secciones


def a_json(texto):
    """Devuelve una lista de objetos RIPS 2275 (uno por factura)."""
    sec = leer_plano(texto)
    usuarios = {}
    for l in sec.get("USUARIOS", []):
        u = {k: _valor(k, v) for k, v in zip(USUARIO, (_campos(l) + [""] * 11)[:11])}
        usuarios[(u["tipoDocumentoIdentificacion"], u["numDocumentoIdentificacion"])] = u

    facturas = {}
    for l in sec.get("FACTURAS", []):
        c = (_campos(l) + [""] * 4)[:4]
        facturas[c[1]] = {"numDocumentoIdObligado": c[0] or None, "numFactura": c[1] or None,
                          "tipoNota": c[2] or None, "numNota": c[3] or None}

    # servicios agrupados por factura → usuario
    por_factura = {}
    for clave, (nombre, campos, campo_texto) in SERVICIOS.items():
        n = 3 + len(campos)
        for l in sec.get(clave, []):
            partes = _ajustar(_campos(l), n, campo_texto, ["_f", "_t", "_d"] + campos)
            fac, tdoc, ndoc = partes[0], partes[1], partes[2]
            reg = {k: _valor(k, v) for k, v in zip(campos, partes[3:])}
            if clave == "URGENCIAS":
                reg = {"codPrestador": reg.pop("codPrestador"), "fechaInicioAtencion": None, **reg}
            por_factura.setdefault(fac, {}).setdefault((tdoc, ndoc), {}).setdefault(nombre, []).append(reg)

    salida = []
    for fac in list(facturas) or list(por_factura):
        obj = dict(facturas.get(fac) or {"numDocumentoIdObligado": None, "numFactura": fac,
                                          "tipoNota": None, "numNota": None})
        lista = []
        for (tdoc, ndoc), servs in por_factura.get(fac, {}).items():
            u = dict(usuarios.get((tdoc, ndoc)) or {"tipoDocumentoIdentificacion": tdoc,
                                                    "numDocumentoIdentificacion": ndoc})
            u["servicios"] = {k: servs[k] for k in ORDEN_SERVICIOS if k in servs}
            lista.append(u)
        obj["usuarios"] = lista
        salida.append(obj)

    sin_mapear = {k: v for k, v in sec.items() if k not in SERVICIOS and k not in ("USUARIOS", "FACTURAS")}
    if sin_mapear and salida:
        salida[0]["seccionesSinMapear"] = {k: [_campos(l) for l in v] for k, v in sin_mapear.items()}
    return salida


def _es_dato(s):
    """¿Es un registro? No lo son: líneas vacías, «   |», separadores «****|» ni los títulos de sección que el SIE
    pone al inicio de USUARIOS y FACTURAS («****USUARIOS****|»): esos van una sola vez en el encabezado."""
    s = s.strip()
    return bool(s) and s != "|" and not set(s) <= set("*|") and not (s.startswith("*") and "," not in s)


def _bloques(texto):
    """Plano → lista ordenada de secciones con su marcador, encabezado y líneas de datos (sin tocarlas)."""
    out, actual = [], None
    for linea in texto.splitlines():
        m = re.search(r"ARCHIVO-([A-Za-z_ ]+?)\s*-", linea)
        if m:
            nombre = m.group(1).strip().upper()
            if actual and actual["nombre"] == nombre:      # marcador de cierre
                out.append(actual); actual = None
            else:                                           # marcador de apertura
                if actual:
                    out.append(actual)
                actual = {"nombre": nombre, "marca": linea, "pre": [], "datos": []}
            continue
        if actual is None:
            continue
        if _es_dato(linea):
            actual["datos"].append(linea)
        elif not actual["datos"]:
            actual["pre"].append(linea)                     # renglón en blanco / ****USUARIOS****
    if actual:
        out.append(actual)
    return out


def unir_planos(textos):
    """Une varios planos del SIE (p. ej. julio + agosto + septiembre) en UNO con el mismo formato:
    cada sección (USUARIOS, FACTURAS, CONSULTAS, PROCEDIMIENTOS…) trae TODAS las líneas de todos los meses, tal
    cual las trae el SIE (sin quitar usuarios repetidos): los totales del unificado = la suma de los meses."""
    secciones = {}
    for t in textos:
        for b in _bloques(t):
            s = secciones.setdefault(b["nombre"], {"marca": b["marca"], "pre": b["pre"], "datos": []})
            s["datos"].extend(b["datos"])
    lineas = []
    for s in secciones.values():
        lineas += [s["marca"], *s["pre"], *s["datos"], s["marca"], "   |"]
    return "\r\n".join(lineas) + "\r\n"


# ---- TXT que entrega la app (tablero, unificado y apps conectadas): sin líneas «corridas»
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIPO_DOC = re.compile(r"[A-Za-z]{1,3}")
_N_FIJOS = {"USUARIOS": len(USUARIO), "FACTURAS": 4}


def _cuadra(partes, campos):
    """¿Cada campo quedó en su sitio? La fecha es una fecha, los números son números y el tipo de documento del
    profesional son letras: si la coma de más no estaba en el texto libre, algo de esto queda fuera de sitio."""
    if len(partes) != 3 + len(campos):
        return False
    for campo, v in zip(campos, partes[3:]):
        v = v.strip()
        if campo.startswith("fecha"):
            if not _FECHA.match(v):
                return False
        elif v and campo in NUMERICOS:
            if isinstance(_num(v), str):
                return False
        elif v and campo == "tipoDocumentoIdentificacion" and not _TIPO_DOC.fullmatch(v):
            return False
    return True


def alinear_plano(texto, cuenta=None):
    """TXT para entregar: el plano del SIE tal cual, salvo las líneas «corridas» (texto libre con comas: nombre del
    medicamento u otro servicio, autorización de la consulta): ahí esas comas pasan a punto («NAPROXENO 2,5%» →
    «NAPROXENO 2.5%») y cada campo queda en su posición. Si la línea arreglada no cuadra (fecha, números y tipo de
    documento en su sitio), se deja como vino. `cuenta` (Counter) recibe (sección, "arreglada" | "no cuadra")."""
    lineas, seccion = texto.split("\n"), None   # solo "\n": el "\r" queda en su línea y nada más se mueve
    for k, linea in enumerate(lineas):
        m = re.search(r"ARCHIVO-([A-Za-z_]+)", linea)
        if m:
            seccion = m.group(1).upper()
            continue
        if (seccion not in SERVICIOS and seccion not in _N_FIJOS) or not _es_dato(linea):
            continue
        _, campos, texto_libre = SERVICIOS.get(seccion, (None, None, None))
        n = 3 + len(campos) if campos else _N_FIJOS[seccion]
        extra = len(_campos(linea)) - n
        if extra <= 0:
            continue
        estado = "no cuadra"
        if texto_libre:
            i = 3 + campos.index(texto_libre)
            trozos = linea.split(",")
            trozos[i:i + extra + 1] = [".".join(trozos[i:i + extra + 1])]
            nueva = ",".join(trozos)
            if _cuadra(_campos(nueva), campos):
                lineas[k], estado = nueva, "arreglada"
        if cuenta is not None:
            cuenta[(seccion, estado)] += 1
    return "\n".join(lineas)


def alinear_bytes(datos):
    """alinear_plano sobre los bytes del archivo guardado. Latin-1 de ida y vuelta no pierde ni cambia ningún byte
    (sirve también si el archivo viene en UTF-8: la coma nunca es parte de un carácter de varios bytes)."""
    return alinear_plano(datos.decode("latin-1")).encode("latin-1")


def leer_archivo(ruta):
    b = Path(ruta).read_bytes()
    for enc in ("utf-8", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("latin-1", "replace")


def convertir(ruta):
    """JSON (texto) de un archivo plano: objeto si hay una factura, lista si hay varias."""
    datos = a_json(leer_archivo(ruta))
    return json.dumps(datos[0] if len(datos) == 1 else datos, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    print(convertir(sys.argv[1]))
