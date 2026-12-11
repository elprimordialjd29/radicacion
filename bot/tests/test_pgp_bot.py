"""Pruebas de la modalidad PGP en el bot de radicación (sin SIE). Correr con el venv del bot (pandas, playwright):
    .venv/bin/python tests/test_pgp_bot.py

En el SIE cada factura PGP trae el RIPS de las atenciones de su MISMO mes y no hay factura inicial en cero
(verificado el 11-dic-2026 en los 8 contratos PGP con radicaciones); la cápita trae las del mes anterior."""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pandas as pd  # noqa: E402
import sie_bot as S  # noqa: E402

COLS = list(S.COLS_HIST)


def _fila(**k):
    base = dict.fromkeys(COLS)
    base.update(estado="Radicado", regimen="RS", valor=1.0, fecha_recepcion="2026/03/10 08:00")
    base.update(k)
    return base


def _con_db(filas, migrado=True):
    """historial.db temporal con esas filas; «migrado» = como si la migración de PGP ya hubiera corrido."""
    d = tempfile.mkdtemp()
    S.DB = __import__("pathlib").Path(d) / "historial.db"
    con = S.abrir_db()
    if not migrado:
        con.execute("DELETE FROM migraciones WHERE nombre='pgp_mes_atencion'")
    for f in filas:
        con.execute(f"INSERT INTO registros ({','.join(f)}) VALUES ({','.join('?' * len(f))})", list(f.values()))
    con.commit()
    con.close()


def _periodos():
    con = sqlite3.connect(S.DB)
    r = {c: (a, m, fu) for c, a, m, fu in con.execute("SELECT clave, periodo_anio, periodo_mes, fuente FROM registros")}
    con.close()
    return r


def test_preparar_mes_de_la_factura_por_modalidad():
    df = pd.DataFrame({"Contrato Consultado": ["PMS-1-2026-1", "PGP-1-2026-01-SM", "PGP-1-2026-01-SM", "PMS-1-2026-1", "PGP-1-2026-01-SM"],
                       "Periodo Año": [2026, 2026, 2026, 2026, None], "Periodo Mes N": [3, 3, 12, 12, None],
                       "Valor AF": ["$1", "$2", "$3", "$4", "$5"]})
    out = S.preparar(df)
    got = [(None if pd.isna(a) else int(a), m if isinstance(m, str) else None) for a, m in zip(out["Año"], out["Mes"])]
    assert got == [(2026, "Abril"), (2026, "Marzo"), (2026, "Diciembre"), (2027, "Enero"), (None, None)], got
    assert list(out["Mes atención"][:4]) == ["Marzo", "Marzo", "Diciembre", "Diciembre"]


def test_pgp_sin_factura_inicial_en_cero():
    # PGP no tiene «cápita inicial»: un soporte sin atenciones va al primer mes libre, marcado como ESTIMADO (a revisar)
    _con_db([_fila(clave="PGP|1", contrato="PGP-1-2026-01-SM", recepcion="1", periodo_anio=2026, periodo_mes=2, fuente="CONSULTAS"),
             _fila(clave="PGP|2", contrato="PGP-1-2026-01-SM", recepcion="2", periodo_anio=2026, periodo_mes=3, fuente="CONSULTAS"),
             _fila(clave="PGP|3", contrato="PGP-1-2026-01-SM", recepcion="3", fuente="SIN FECHAS"),
             _fila(clave="CAP|1", contrato="PMS-1-2026-1", recepcion="4", periodo_anio=2026, periodo_mes=2, fuente="CONSULTAS"),
             _fila(clave="CAP|2", contrato="PMS-1-2026-1", recepcion="5", fuente="SIN FECHAS")])
    meta = {"PGP-1-2026-01-SM": {"inicio": "2026-01-01"}, "PMS-1-2026-1": {"inicio": "2026-01-01"}}
    S.estimar_periodos(meta)
    p = _periodos()
    assert p["PGP|3"][:2] == (2026, 1) and p["PGP|3"][2].startswith("ESTIMADO"), p["PGP|3"]
    assert p["CAP|2"][:2] == (2026, 1) and p["CAP|2"][2].startswith("INICIAL"), p["CAP|2"]   # cápita: igual que antes


def test_migracion_pgp_guardado_con_la_regla_de_la_capita():
    # lo que se guardó antes de la regla PGP (mes de atención + 1) se corrige una sola vez; la cápita no se toca
    _con_db([_fila(clave="PGP|1", contrato="PGP-1-2026-01-SM", recepcion="1", periodo_anio=2026, periodo_mes=2, fuente="CONSULTAS"),
             _fila(clave="PGP|2", contrato="PGP-1-2026-01-SM", recepcion="2", periodo_anio=2027, periodo_mes=1, fuente="OTROS SERVICIOS"),
             _fila(clave="CAP|1", contrato="PMS-1-2026-1", recepcion="3", periodo_anio=2026, periodo_mes=2, fuente="CONSULTAS")],
            migrado=False)
    con = sqlite3.connect(S.DB)
    con.execute("INSERT INTO consultas VALUES ('PGP-1-2026-01-SM', 2026, 2, 'RS', 'x', 'RADICADO')")
    con.execute("INSERT INTO consultas VALUES ('PMS-1-2026-1', 2026, 2, 'RS', 'x', 'RADICADO')")
    con.commit()
    con.close()
    S.abrir_db().close()          # corre la migración
    S.abrir_db().close()          # la segunda vez no hace nada
    p = _periodos()
    assert p["PGP|1"][:2] == (2026, 1) and p["PGP|2"][:2] == (2026, 12) and p["CAP|1"][:2] == (2026, 2), p
    con = sqlite3.connect(S.DB)
    quedan = [r[0] for r in con.execute("SELECT contrato FROM consultas")]
    con.close()
    assert quedan == ["PMS-1-2026-1"], quedan   # las consultas PGP se vuelven a registrar en la próxima consulta


if __name__ == "__main__":
    pruebas = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    fallas = 0
    for t in pruebas:
        try:
            t()
            print("ok   ", t.__name__)
        except Exception as e:   # noqa: BLE001
            fallas += 1
            print("FALLA", t.__name__, type(e).__name__, e)
    print(f"{len(pruebas) - fallas} de {len(pruebas)} pruebas bien")
    sys.exit(1 if fallas else 0)
