"""Pruebas de liquidacion_datos (sin SIE). Correr:  python bot/tests/test_liquidacion_datos.py
(o con pytest). La prueba del Excel necesita openpyxl (está en el venv del bot)."""
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import liquidacion_datos as LD  # noqa: E402


def test_periodo_mes_de_la_descripcion():
    assert LD.periodo("LIQUIDACION CONTRATOS SEPTIEMBRE 2026 SUBSIDIADO PMS", "2026/09/01", "2026/09/30")[:3] == (2026, 9, "RS")
    assert LD.periodo("LIQUIDACION DE CONTRATOS CONTRIBUTIVO - MARZO 2026", "2026/03/01", "2026/03/31")[:3] == (2026, 3, "RC")
    # la descripción manda sobre las fechas (caso real: dice ABRIL con fechas de marzo)
    a, m, r, aviso = LD.periodo("LIQUIDACION DE CONTRATOS DNT-44001-2026-01 ASE-44001-2026-44 SUBSIDIADO ABRIL 2026",
                                "2026/03/01", "2026/03/31")
    assert (a, m, r) == (2026, 4, "RS") and "fecha inicial" in aviso
    # sin año en la descripción: el de la fecha inicial
    assert LD.periodo("LIQUIDACION CONTRATOS DUSAKAWI IPS ABRIL CONTRIBUTIVO PMS", "2026/04/01", "")[:3] == (2026, 4, "RC")
    # plurales, tildes y palabras truncadas
    assert LD.periodo("LIQUDACION DE CONTRATOS SUBSIDIADOS MARZO 2026", "2026/03/01", "")[:3] == (2026, 3, "RS")
    assert LD.periodo("LIQUIDACIÓN CAPITA CUARTA PARTE MARZO 2026 CONTRIBUTIV", "2026/03/01", "")[:3] == (2026, 3, "RC")
    # «MAYOR» no es mayo; sin mes en la descripción se usa la fecha inicial
    assert LD.periodo("CAPITA ADULTO MAYOR SUBSIDIADO", "2026/07/01", "")[1] == 7
    # las fechas pueden decir hasta noviembre: el mes es el de la descripción
    assert LD.periodo("PRUEBA CAPITA CONTRIBUTIVO JUNIO 2026 SIN PMS", "2026/06/01", "2026/11/30")[:3] == (2026, 6, "RC")



def test_anio_mal_digitado_en_la_descripcion():
    # caso real (SIE, dic-2026): las primeras partes de enero y febrero 2026 del PGP dicen «2025» en la descripción,
    # con fechas de 2026 y solo contratos 2026 (la «TERCERA PARTE» del mismo mes sí dice 2026). Si el MES de la
    # descripción es el de las fechas, el año que manda es el de las fechas
    a, m, r, aviso = LD.periodo("LIQUIDACION PGP ENERO 2025 SUBSIDIADO", "2026/01/01", "2026/01/31")
    assert (a, m, r) == (2026, 1, "RS") and "2025" in aviso
    assert LD.periodo("LIQUIDACION PGP FEBRERO 2025 CONTRIBUTIVO SEGUNDA PARTE", "2026/02/01", "2026/02/28")[:3] == (2026, 2, "RC")
    # si el mes tampoco coincide, sigue mandando la descripción (enero 2027 hecha con fechas de diciembre)
    assert LD.periodo("LIQUIDACION SUBSIDIADO ENERO 2027", "2026/12/01", "2026/12/31")[:3] == (2027, 1, "RS")
    # en la pestaña queda en enero 2026 del contrato
    con = _bd()
    _pref(con, 1402, "LIQUIDACION PGP ENERO 2025 SUBSIDIADO", "2026/01/01", {"PGP-20001-2026-04-UR": (89851326, 0)})
    j = LD.armar(con, [{"contrato": "PGP-20001-2026-04-UR", "fin": "2026-12-31"}], 2026)
    assert j["liq"]["PGP-20001-2026-04-UR"]["RS"]["1"]["p"] == 1402

def test_regimen_con_errores_de_digitacion():
    # casos reales del SIE
    assert LD.periodo("LIQUIDACION CAPITA SEGUNDA PARTE MARZO 2026 CONTRIBBUTIVO PMS", "2026/03/01", "")[2] == "RC"
    assert LD.periodo("LIQUIDACION CONTRATOS PMS-44430-2026-14 CONTRIBUTIBO JUNIO 2026", "2026/06/01", "")[2] == "RC"
    assert LD.periodo("LIQUIDACION SUBSIDADO JULIO 2026", "2026/07/01", "")[2] == "RS"
    assert LD.periodo("LIQUIDACION DE CONTRATOS AGOSTO 2026", "2026/08/01", "")[2] == ""   # «CONTRATOS» no es contributivo


def test_deducir_regimen_por_afiliados():
    con = _bd()
    _pref(con, 1888, "PRUEBA CAPITA SUBSIDIADO MARZO 2026 PMS", "2026/03/01", {"PMS-7": (294664116, 12792), "PMS-31": (213900105, 13319)})
    _pref(con, 1889, "PRUEBA CAPITA CONTRIBUTIVO MARZO 2026 PMS", "2026/03/01", {"PMS-7": (30365811, 1150), "PMS-31": (13289408, 718)})
    _pref(con, 1950, "PRUEBA MARZO PMS-7 PMS-31", "2026/03/01", {"PMS-7": (300000000, 12800), "PMS-31": (214000000, 13320)})
    assert con.execute("SELECT regimen FROM prefacturas WHERE consecutivo=1950").fetchone()[0] == ""
    LD.deducir_regimenes(con)
    reg, aviso = con.execute("SELECT regimen, aviso FROM prefacturas WHERE consecutivo=1950").fetchone()
    assert reg == "RS" and "afiliados" in aviso
    # ya deducido, una nueva búsqueda (misma descripción sin régimen) no lo borra
    LD.registrar(con, 1950, "PRUEBA MARZO PMS-7 PMS-31", "2026/03/01", "", "2026-11-28T00:00:00-05:00")
    assert con.execute("SELECT regimen FROM prefacturas WHERE consecutivo=1950").fetchone()[0] == "RS"
    # y cuenta como la última de marzo subsidiado
    assert LD.armar(con, [{"contrato": "PMS-7"}], 2026)["liq"]["PMS-7"]["RS"]["3"]["p"] == 1950
    # si los afiliados no se parecen a ninguno, no se adivina
    _pref(con, 1951, "AJUSTE MARZO PMS-7", "2026/03/01", {"PMS-7": (1000, 6000)})
    LD.deducir_regimenes(con)
    assert con.execute("SELECT regimen FROM prefacturas WHERE consecutivo=1951").fetchone()[0] == ""


def test_periodo_avisos():
    assert "no dice si es subsidiado" in LD.periodo("LIQUIDACION MARZO 2026", "2026/03/01", "")[3]
    assert LD.periodo("LIQUIDACION MARZO 2026", "2026/03/01", "")[2] == ""
    assert "varios meses" in LD.periodo("AJUSTE MARZO EN JULIO 2026 SUBSIDIADO", "2026/07/01", "")[3]
    assert LD.periodo("AJUSTE MARZO EN JULIO 2026 SUBSIDIADO", "2026/07/01", "")[1] == 7   # la fecha decide entre los nombrados


def test_num():
    assert LD.num(1127387.0) == 1127387.0
    assert LD.num("1.234.567,89") == 1234567.89
    assert LD.num("$12.818.852") == 12818852.0      # puntos de miles
    assert LD.num("350148.42") == 350148.42
    assert LD.num(None) == 0.0 and LD.num("") == 0.0


def _bd():
    return LD.abrir(os.path.join(tempfile.mkdtemp(), "l.db"))


def _pref(con, k, desc, fi, filas, ahora="2026-11-26T10:00:00-05:00"):
    LD.registrar(con, k, desc, fi, fi, ahora)
    conceptos = ["PRIMERA INFANCIA 0 A 5 AÑOS", "VACUNACION"]
    LD.guardar_excel(con, k, conceptos, {c: {"nit": "1", "ips": "IPS " + c, "municipio": "RIOHACHA", "total": t,
                                             "afiliados": af, "conceptos": {"PRIMERA INFANCIA 0 A 5 AÑOS": t - 10, "VACUNACION": 10}}
                                         for c, (t, af) in filas.items()}, ahora)


def test_siempre_la_ultima_por_contrato_mes_y_regimen():
    con = _bd()
    _pref(con, 1647, "LIQUIDACION DE CONTRATOS SUBSIDIADO - MARZO 2026", "2026/03/01", {"PMS-1": (100, 5), "PMS-2": (200, 9)})
    _pref(con, 1648, "LIQUIDACION DE CONTRATOS CONTRIBUTIVO - MARZO 2026", "2026/03/01", {"PMS-1": (30, 1)})
    # ajuste de marzo hecho en julio (consecutivo más alto) que solo trae PMS-1
    _pref(con, 1716, "LIQUIDACION SUBSIDIADO MARZO 2026 AJUSTE", "2026/03/01", {"PMS-1": (150, 6)})
    # prueba posterior: también cuenta (siempre la última)
    _pref(con, 1888, "PRUEBA CAPITA SUBSIDIADO ABRIL 2026 PMS", "2026/04/01", {"PMS-2": (210, 9)})
    cat = [{"contrato": "PMS-1"}, {"contrato": "PMS-2"}, {"contrato": "ASB-9"}]
    j = LD.armar(con, cat, 2026)
    assert j["liq"]["PMS-1"]["RS"]["3"]["p"] == 1716 and j["liq"]["PMS-1"]["RS"]["3"]["t"] == 150
    assert j["liq"]["PMS-1"]["RS"]["3"]["prev"] == [[1647, 100, 5]]
    assert j["liq"]["PMS-2"]["RS"]["3"]["p"] == 1647          # el ajuste no traía PMS-2: sigue la 1647
    assert j["liq"]["PMS-1"]["RC"]["3"]["t"] == 30             # contributivo aparte
    assert j["liq"]["PMS-2"]["RS"]["4"]["p"] == 1888
    assert j["sin"] == ["ASB-9"]
    c = j["liq"]["PMS-1"]["RS"]["3"]["c"]
    assert sum(c.values()) == 150 and j["conceptos"][0] == "PRIMERA INFANCIA 0 A 5 AÑOS"
    assert j["pref"]["1716"]["uso"] == 1 and j["pref"]["1647"]["uso"] == 1



def _pref_cols(con, k, desc, fi, contrato, columnas, ahora="2026-11-26T10:00:00-05:00"):
    """Prefactura con las columnas de concepto en el orden de SU Excel del SIE (valor 1 en cada una)."""
    LD.registrar(con, k, desc, fi, fi, ahora)
    LD.guardar_excel(con, k, columnas, {contrato: {"nit": "1", "ips": "IPS", "municipio": "RIOHACHA", "total": len(columnas),
                                                  "afiliados": 1, "conceptos": {c: 1 for c in columnas}}}, ahora)


def test_orden_de_los_conceptos_el_del_excel_del_sie_de_cada_contrato():
    # caso real (dic-2026): una prefactura NUEVA de otro contrato trae otro orden de columnas (empieza en JOVENES) y la
    # app, que tomaba el orden de la prefactura más nueva, le cambió el orden a todos los contratos. Cada contrato
    # debe salir con el orden de SU Excel del SIE, sin importar las prefacturas de los demás
    PI, INF, ADO, JOV, ADU, VAC, DEM, POS = ("PRIMERA INFANCIA 0 A 5 AÑOS", "INFANCIA 6 A 11 AÑOS", "ADOLESCENTES 12 A 17 AÑOS",
                                             "JOVENES 18 A 28 AÑOS", "ADULTOS 29 A 59 AÑOS", "VACUNACION",
                                             "DEMANDA INDUCIDA", "ATENCION POSPARTO BINOMIO MADRE E HIJO")
    sie_kankuama = [PI, INF, ADO, JOV, ADU, VAC, DEM, POS]
    con = _bd()
    _pref_cols(con, 1888, "PRUEBA CAPITA SUBSIDIADO MARZO 2026 PMS", "2026/03/01", "PMS-20001-2026-50", sie_kankuama)
    _pref_cols(con, 1927, "PRUEBA CAPITA CONTRIBUTIVO JUNIO 2026 SIN PMS", "2026/06/01", "ASE-9", [JOV, ADU, VAC, DEM])
    _pref_cols(con, 1926, "LIQUIDACION DE CONTRATO PAI-44001-2026-60 CONTRIBUTIVO NOVIEMBRE", "2026/11/01", "PAI-1", [VAC, POS])
    cat = [{"contrato": "PMS-20001-2026-50"}, {"contrato": "ASE-9"}, {"contrato": "PAI-1"}]
    j = LD.armar(con, cat, 2026)

    def orden(contrato, rg, mes):   # conceptos de la celda en el orden en que la app los muestra
        c = j["liq"][contrato][rg][str(mes)]["c"]
        return [j["conceptos"][int(i)] for i in sorted(c, key=int)]
    assert orden("PMS-20001-2026-50", "RS", 3) == sie_kankuama
    assert orden("ASE-9", "RC", 6) == [JOV, ADU, VAC, DEM]
    assert orden("PAI-1", "RC", 11) == [VAC, POS]
    # y no cambia cuando llega otra prefactura más nueva con otro orden
    # (aunque esa nueva los ordene al revés: manda lo que dicen más prefacturas)
    _pref_cols(con, 1950, "LIQUIDACION CONTRATOS SUBSIDIADO DICIEMBRE 2026", "2026/12/01", "ASE-9", [VAC, JOV])
    j = LD.armar(con, cat, 2026)
    assert orden("PMS-20001-2026-50", "RS", 3) == sie_kankuama


def test_cursos_de_vida_siempre_primero():
    # regla del usuario (dic-2026): lo que tenga curso de vida empieza por PRIMERA INFANCIA, y los seis cursos de vida van
    # primero y en su orden, aunque un Excel del SIE los traiga después de otros conceptos (las prefacturas «SIN PMS»
    # empiezan en JOVENES y no traen PRIMERA INFANCIA)
    PI, INF, ADO, JOV, ADU, MAY = ("PRIMERA INFANCIA 0 A 5 AÑOS", "INFANCIA 6 A 11 AÑOS", "ADOLESCENTES 12 A 17 AÑOS",
                                   "JOVENES 18 A 28 AÑOS", "ADULTOS 29 A 59 AÑOS", "ADULTO MAYOR DE 60 A 80 Y MAS")
    VAC, MAT, PED = "VACUNACION", "MATERNO PERINATAL - CONTROL PRENATAL", "PEDIATRIA"
    con = _bd()
    _pref_cols(con, 1830, "LIQUIDACION CONTRATOS OCTUBRE 2026 CONTRIBUTIVO SIN PMS", "2026/10/01", "CMP-1", [JOV, ADU, MAY, VAC, MAT, PED])
    _pref_cols(con, 1831, "LIQUIDACION CONTRATOS OCTUBRE 2026 SUBSIDIADO", "2026/10/01", "PMS-1", [VAC, PI, ADO])
    _pref_cols(con, 1832, "LIQUIDACION CONTRATOS NOVIEMBRE 2026 SUBSIDIADO", "2026/11/01", "ASE-1", [PED, VAC])
    j = LD.armar(con, [{"contrato": "CMP-1"}, {"contrato": "PMS-1"}, {"contrato": "ASE-1"}], 2026)
    assert j["conceptos"][:5] == [PI, ADO, JOV, ADU, MAY]          # los cursos de vida que hay, en su orden
    assert [j["conceptos"][i] for i in j["cursos"]] == [PI, ADO, JOV, ADU, MAY]
    assert j["conceptos"][5:] == [VAC, MAT, PED]                  # lo demás, en el orden de los Excel del SIE
    assert LD.curso_de_vida(INF) == 1 and LD.curso_de_vida("ADULTO MAYOR (60 Y MAS)") == 5
    assert LD.curso_de_vida("ADULTOS 29 A 59 AÑOS") == 4 and LD.curso_de_vida("ATENCION POSPARTO BINOMIO MADRE E HIJO") is None

def test_prefactura_no_vigente_no_cuenta():
    con = _bd()
    _pref(con, 10, "LIQUIDACION SUBSIDIADO MAYO 2026", "2026/05/01", {"PMS-1": (100, 5)})
    _pref(con, 11, "LIQUIDACION SUBSIDIADO MAYO 2026 CORREGIDA", "2026/05/01", {"PMS-1": (120, 5)})
    LD.marcar_vigentes(con, {10})      # la 11 ya no sale en el SIE (se reversó)
    j = LD.armar(con, [{"contrato": "PMS-1"}], 2026)
    assert j["liq"]["PMS-1"]["RS"]["5"]["p"] == 10
    LD.registrar(con, 11, "LIQUIDACION SUBSIDIADO MAYO 2026 CORREGIDA", "2026/05/01", "", "2026-11-27T10:00:00-05:00")
    assert LD.armar(con, [{"contrato": "PMS-1"}], 2026)["liq"]["PMS-1"]["RS"]["5"]["p"] == 11   # volvió a salir


def test_corrida_parcial_muestra_la_ultima_completa():
    con = _bd()
    _pref(con, 10, "LIQUIDACION SUBSIDIADO MAYO 2026", "2026/05/01", {"PMS-1": (100, 5)})
    LD.registrar_corrida(con, "2026-11-27T07:38:09-05:00", "2026-11-27T07:58:30-05:00", 144, 144, 272, 272, {}, ["aviso completa"], True)
    LD.registrar_corrida(con, "2026-11-27T07:58:31-05:00", "2026-11-27T07:59:40-05:00", 1, 1, 32, 32, {}, [], False)
    k = LD.armar(con, [{"contrato": "PMS-1"}], 2026)["corrida"]
    assert k["consultados"] == 1 and not k["completa"]
    assert k["ultima_completa"]["consultados"] == 144 and k["ultima_completa"]["prefacturas"] == 272
    assert k["avisos"] == ["aviso completa"]


def test_otrosi_enero_y_febrero_del_anio_siguiente():
    # bot/otrosi.json: {"2026": "2027-02"} → los contratos 2026 que terminan en diciembre se radican hasta febrero 2027
    assert LD.meses_otrosi("PMS-44001-2026-30", "2026-12-31", 2026) == 2
    assert LD.meses_otrosi("PMS-44001-2026-30", "2026-10-31", 2026) == 0     # terminó antes de diciembre: sin otrosí
    assert LD.meses_otrosi("PMS-44001-2027-30", "2027-12-31", 2027) == 0     # vigencia sin otrosí
    con = _bd()
    _pref(con, 1900, "LIQUIDACION SUBSIDIADO DICIEMBRE 2026", "2026/12/01", {"PMS-44001-2026-30": (100, 5)})
    _pref(con, 1950, "LIQUIDACION SUBSIDIADO ENERO 2027", "2027/01/01", {"PMS-44001-2026-30": (110, 5), "PMS-1-2027-1": (9, 1)})
    _pref(con, 1960, "LIQUIDACION SUBSIDIADO FEBRERO 2027", "2027/02/01", {"PMS-44001-2026-30": (120, 5)})
    _pref(con, 1970, "LIQUIDACION SUBSIDIADO MARZO 2027", "2027/03/01", {"PMS-44001-2026-30": (130, 5)})
    cat = [{"contrato": "PMS-44001-2026-30", "fin": "2026-12-31"}, {"contrato": "PMS-1-2027-1", "fin": "2027-12-31"}]
    j = LD.armar(con, cat, 2026)
    rs = j["liq"]["PMS-44001-2026-30"]["RS"]
    assert rs["12"]["p"] == 1900 and rs["13"]["p"] == 1950 and rs["14"]["p"] == 1960 and "15" not in rs
    assert j["pref"]["1950"]["m"] == 13 and "1970" not in j["pref"]
    assert "PMS-1-2027-1" not in j["liq"]        # el contrato 2027 no entra en la vista 2026



def test_otrosi_tambien_en_pgp():
    # decisión del usuario (11-dic-2026): los PGP tienen el mismo otrosí que la cápita, también los que empezaron
    # después; su número termina en una sigla («-SM», «-MD»…)
    assert LD.meses_otrosi("PGP-44001-2026-05-SM", "2026-12-31", 2026) == 2
    assert LD.meses_otrosi("PGP-44078-2026-11-MD", "2026-12-31", 2026) == 2
    con = _bd()
    _pref(con, 1980, "LIQUIDACION PGP ENERO 2027 SUBSIDIADO", "2027/01/01", {"PGP-44001-2026-05-SM": (500, 0)})
    _pref(con, 1990, "LIQUIDACION PGP MARZO 2027 SUBSIDIADO", "2027/03/01", {"PGP-44001-2026-05-SM": (500, 0)})
    j = LD.armar(con, [{"contrato": "PGP-44001-2026-05-SM", "fin": "2026-12-31"}], 2026)
    rs = j["liq"]["PGP-44001-2026-05-SM"]["RS"]
    assert rs["13"]["p"] == 1980 and "15" not in rs          # enero 2027 entra (otrosí); marzo 2027 ya no

def test_marcar_vigentes_solo_en_los_anios_vistos():
    con = _bd()
    _pref(con, 30, "LIQUIDACION SUBSIDIADO MAYO 2026", "2026/05/01", {"PMS-1-2026-1": (100, 5)})
    _pref(con, 31, "LIQUIDACION SUBSIDIADO ENERO 2027", "2027/01/01", {"PMS-1-2026-1": (100, 5)})
    _pref(con, 32, "LIQUIDACION SUBSIDIADO FEBRERO 2027 ANULADA", "2027/02/01", {"PMS-1-2026-1": (100, 5)})
    LD.marcar_vigentes(con, {31})     # una corrida que solo vio prefacturas de 2027
    vig = dict(con.execute("SELECT consecutivo, vigente FROM prefacturas"))
    assert vig == {30: 1, 31: 1, 32: 0}   # la de 2026 no se apaga; la 32 (2027) ya no salió en el SIE


def test_validar():
    con = _bd()
    _pref(con, 20, "LIQUIDACION SUBSIDIADO JUNIO 2026", "2026/06/01", {"PMS-1": (100, 5)})
    con.execute("UPDATE prefactura_filas SET total=105 WHERE consecutivo=20")     # TOTAL ≠ suma de conceptos
    avisos = LD.validar(con, {"PMS-1": [20], "PMS-3": [20]}, {20}, ["PMS-1", "PMS-3"])
    assert any("PMS-3" in a and "no trae ese contrato" in a for a in avisos)
    assert any("no coinciden" in a for a in avisos)
    # sin detalle por concepto (solo TOTAL) no es error
    con.execute("UPDATE prefactura_filas SET conceptos='{}' WHERE consecutivo=20")
    assert not any("no coinciden" in a for a in LD.validar(con, {}, {20}, ["PMS-1"]))


def test_leer_excel():
    try:
        from openpyxl import Workbook
    except ImportError:
        print("  (sin openpyxl: se omite test_leer_excel)")
        return
    wb = Workbook()
    ws = wb.active
    ws.title = "DATOS"
    ws.append(["NIT", "NOMBRE IPS", "MUNICIPIO", "NÚMERO CONTRATO", "TOTAL", "AFILIADOS", "PRIMERA INFANCIA 0 A 5 AÑOS",
               "VACUNACION", None, None])
    ws.append(["900", "IPS UNO", "RIOHACHA", "PMS-44001-2026-30", 1127387.0, 52.0, 9270.0, 57512.0])
    ws.append(["901", "IPS DOS", "MAICAO", "PMS-44430-2026-1", 10.0, 1.0, 4.0, 6.0])
    ws.append([None, None, None, None, None, None])
    ruta = os.path.join(tempfile.mkdtemp(), "estadistica.xlsx")
    wb.save(ruta)
    conceptos, filas, avisos = LD.leer_excel(ruta)
    assert conceptos == ["PRIMERA INFANCIA 0 A 5 AÑOS", "VACUNACION"]
    assert filas["PMS-44001-2026-30"]["total"] == 1127387.0 and filas["PMS-44001-2026-30"]["afiliados"] == 52.0
    assert filas["PMS-44001-2026-30"]["conceptos"]["VACUNACION"] == 57512.0
    assert len(filas) == 2 and not avisos


if __name__ == "__main__":
    pruebas = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for p in pruebas:
        p()
        print("ok", p.__name__)
    print(f"{len(pruebas)} pruebas bien")
