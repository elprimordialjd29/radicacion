"""Pruebas de la modalidad PGP (Pago Global Prospectivo), sin SIE ni servidor. Correr:
    python3 bot/tests/test_pgp.py

En el SIE (Consulta Recepción) el filtro «Capita RS/RC» trae también los contratos PGP; su columna «Tipo Contrato» dice
«PGP» y su número empieza por «PGP-». La app los separa por modalidad: Cápita o PGP."""
import os
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
BOT = os.path.join(AQUI, "..")
sys.path.insert(0, BOT)
sys.path.insert(0, os.path.join(BOT, "..", "worker"))
import frecuencia as F  # noqa: E402
import modalidad as MOD  # noqa: E402

CAT = [{"contrato": "PMS-47001-2026-54"}, {"contrato": "ASE-44001-2026-1"}, {"contrato": "MD-RCV-20001-2026-58"},
       {"contrato": "PGP-44001-2026-05-SM"}, {"contrato": "PGP-20001-2026-04-UR"}]


def test_modalidad_por_numero_de_contrato():
    assert F.modalidad_contrato("PGP-44001-2026-05-SM") == "PGP"
    assert F.modalidad_contrato(" pgp-20001-2026-04-UR ") == "PGP"
    assert F.modalidad_contrato("PMS-47001-2026-54") == "Cápita"
    assert F.modalidad_contrato("MD-RCV-20001-2026-58") == "Cápita"
    assert F.modalidad_contrato("") == "Cápita" and F.modalidad_contrato(None) == "Cápita"


def test_mes_de_la_factura_por_modalidad():
    # cápita (modelo vencido): la factura de cada mes trae las atenciones del mes ANTERIOR
    assert MOD.mes_factura(2026, 3, "PMS-47001-2026-54") == (2026, 4)
    assert MOD.mes_factura(2026, 12, "ASE-44001-2026-1") == (2027, 1)
    # PGP: la factura de cada mes trae las atenciones de ese MISMO mes (así radican en el SIE)
    assert MOD.mes_factura(2026, 1, "PGP-44001-2026-05-SM") == (2026, 1)
    assert MOD.mes_factura(2026, 12, "PGP-44001-2026-05-SM") == (2026, 12)
    assert MOD.mes_factura(2026, 13, "PGP-20001-2026-04-UR") == (2027, 1)      # 13 = enero del año siguiente
    assert MOD.mes_atencion(2026, 1, "PMS-1-2026-1") == (2025, 12)
    assert MOD.mes_atencion(2026, 1, "PGP-1-2026-01-SM") == (2026, 1)
    assert MOD.desfase("PMS-1-2026-1") == 1 and MOD.desfase("PGP-1-2026-01-SM") == 0
    assert MOD.modalidad_de("PGP-SM-44001-2026-1") == "PGP"                     # prefijo compuesto: sigue siendo PGP


def test_frecuencia_busca_cada_mes_de_atencion_en_su_factura():
    # atenciones de marzo: en cápita llegan con la factura de abril; en PGP con la de marzo
    import json
    import sqlite3
    d = tempfile.mkdtemp()
    bot, datos, hist = os.path.join(d, "bot"), os.path.join(d, "datos"), os.path.join(d, "historial.db")
    os.makedirs(datos)
    con = sqlite3.connect(hist)
    con.execute("CREATE TABLE registros(contrato TEXT, recepcion TEXT, regimen TEXT, fecha_recepcion TEXT, "
                "periodo_anio INTEGER, periodo_mes INTEGER, fuente TEXT, estado TEXT)")
    filas = [("PMS-1-2026-1", "10", "RS", "2026/05/01", 2026, 4, "CONSULTAS", "Radicado"),
             ("PGP-1-2026-01-SM", "20", "RS", "2026/04/01", 2026, 3, "CONSULTAS", "Radicado"),
             ("PGP-1-2026-01-SM", "21", "RS", "2026/05/01", 2026, 4, "CONSULTAS", "Radicado")]
    con.executemany("INSERT INTO registros VALUES (?,?,?,?,?,?,?,?)", filas)
    con.commit()
    for c, rec, _r, _f, _a, _m, _fu, _e in filas:
        carpeta = os.path.join(bot, "descargas", "soportes", c)
        os.makedirs(carpeta, exist_ok=True)
        open(os.path.join(carpeta, f"{rec}__soporte.txt"), "w").close()
    fr = F.Frecuencia(datos, bot)
    recs = lambda rutas: [os.path.basename(r).split("__")[0] for r in rutas]
    assert recs(fr._archivos_contrato(con, "PMS-1-2026-1", 2026, [3], "")) == ["10"]
    assert recs(fr._archivos_contrato(con, "PGP-1-2026-01-SM", 2026, [3], "")) == ["20"]
    assert recs(fr._archivos_contrato(con, "PGP-1-2026-01-SM", 2026, [4], "")) == ["21"]
    con.close()
    # el motor por catálogo (cápita: PMS, RCV…) recorre los meses con la misma regla y no debe romperse
    with open(os.path.join(datos, "frecuencia_catalogo.json"), "w", encoding="utf-8") as f:
        json.dump({"PMS": {"actividades": [{"codigo": "890201", "grupo": "HTA"}],
                           "diagnosticos": [{"codigo": "I10", "grupo": "HTA"}], "grupos": ["HTA"]}}, f)
    res = fr.calcular("PMS", 2026, [3], "", [{"contrato": "PMS-2-2026-1", "municipio": "X"}], hist)
    assert res.get("contratos_tipo") == 1 and res.get("meses_datos") == [], res


def test_frecuencia_de_uso_pgp_cuenta_todos_los_codigos():
    # PGP son servicios de especialidad (salud mental, oncología, oftalmología…): se cuentan todos los códigos del RIPS
    with tempfile.TemporaryDirectory() as d:
        fr = F.Frecuencia(d, BOT)
        assert fr.motor_de("PGP") == "todos"
        assert fr.motor_de("PMS") == "3280" and fr.motor_de("ASE") == "asis" and fr.motor_de("MDC") == "med"
        assert fr.motor_de("TODOS") == "todos"


def test_todos_por_modalidad():
    # TODOS = toda la EPS; con la modalidad elegida en el tablero, solo los contratos de esa modalidad
    sel = lambda tipo, mod="": [c["contrato"] for c in F.contratos_de(tipo, CAT, mod)]
    assert sel("TODOS") == [c["contrato"] for c in CAT]
    assert sel("TODOS", "Cápita") == ["PMS-47001-2026-54", "ASE-44001-2026-1", "MD-RCV-20001-2026-58"]
    assert sel("TODOS", "PGP") == ["PGP-44001-2026-05-SM", "PGP-20001-2026-04-UR"]
    assert sel("PGP") == ["PGP-44001-2026-05-SM", "PGP-20001-2026-04-UR"]
    assert sel("PMS", "PGP") == ["PMS-47001-2026-54"]          # un tipo concreto no depende de la modalidad
    assert sel("TODOS", "otra cosa") == [c["contrato"] for c in CAT]   # valor desconocido = sin filtro


def test_vigencia_del_contrato_por_su_numero():
    # el otrosí (bot/otrosi.json) se busca por la vigencia del número; los PGP terminan en una sigla («-SM», «-MD»…)
    assert MOD.vigencia("PMS-44001-2026-30") == 2026
    assert MOD.vigencia("MD-RCV-20001-2026-58") == 2026
    assert MOD.vigencia("PGP-44001-2026-05-SM") == 2026
    assert MOD.vigencia(" pgp-44078-2026-11-md ") == 2026
    assert MOD.vigencia("PMS-44001-2027-3") == 2027
    assert MOD.vigencia("") is None and MOD.vigencia(None) is None and MOD.vigencia("PMS-44001") is None


if __name__ == "__main__":
    pruebas = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    fallas = 0
    for t in pruebas:
        try:
            t()
            print("ok   ", t.__name__)
        except (AssertionError, AttributeError) as e:
            fallas += 1
            print("FALLA", t.__name__, type(e).__name__, e)
    print(f"{len(pruebas) - fallas} de {len(pruebas)} pruebas bien")
    sys.exit(1 if fallas else 0)
