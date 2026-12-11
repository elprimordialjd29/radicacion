"""Pruebas del otrosí en el bot de radicación (sin SIE). Correr con el venv del bot (pandas, playwright):
    .venv/bin/python tests/test_otrosi.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sie_bot as S  # noqa: E402


def test_otrosi_hasta_febrero_2027():
    # bot/otrosi.json: {"2026": "2027-02"}
    meta = {"PMS-44001-2026-30": {"inicio": "2026-03-01", "fin": "2026-12-31"},
            "ASE-44001-2026-2": {"inicio": "2026-03-01", "fin": "2026-10-31"},
            "PMS-44001-2027-3": {"inicio": "2027-03-01", "fin": "2027-12-31"}}
    S.aplicar_otrosi(meta)
    assert meta["PMS-44001-2026-30"]["fin_otrosi"] == "2027-02-28"
    assert meta["PMS-44001-2026-30"]["fin"] == "2026-12-31"           # el fin del contrato no cambia
    assert "fin_otrosi" not in meta["ASE-44001-2026-2"]                # terminó antes de diciembre
    assert "fin_otrosi" not in meta["PMS-44001-2027-3"]                # vigencia 2027 sin otrosí
    # la consulta automática de enero y febrero de 2027 sí consulta el contrato 2026; la de marzo ya no
    assert S.vigente_en(meta["PMS-44001-2026-30"], 2027, [1])
    assert S.vigente_en(meta["PMS-44001-2026-30"], 2027, [1, 2])
    assert not S.vigente_en(meta["PMS-44001-2026-30"], 2027, [3])
    assert not S.vigente_en(meta["ASE-44001-2026-2"], 2027, [1])
    assert S.vigente_en(meta["PMS-44001-2026-30"], 2026, [12])


def test_otrosi_tambien_pgp_y_los_que_empezaron_despues():
    # decisión del usuario (11-dic-2026): los PGP tienen el mismo otrosí, y vale para todos los contratos de la
    # vigencia que terminan en diciembre, aunque hayan empezado después (cápita en mayo o agosto; PGP en enero,
    # febrero o agosto)
    meta = {"PGP-44001-2026-05-SM": {"inicio": "2026-01-01", "fin": "2026-12-31"},
            "PGP-20001-2026-07-OD": {"inicio": "2026-02-01", "fin": "2026-12-31"},
            "PGP-44078-2026-11-MD": {"inicio": "2026-08-01", "fin": "2026-12-31"},
            "ASE-44001-2026-60": {"inicio": "2026-08-01", "fin": "2026-12-31"}}
    S.aplicar_otrosi(meta)
    for c, m in meta.items():
        assert m.get("fin_otrosi") == "2027-02-28", c
        assert m["fin"] == "2026-12-31", c
    assert S.vigente_en(meta["PGP-44078-2026-11-MD"], 2027, [2])
    assert not S.vigente_en(meta["PGP-44078-2026-11-MD"], 2027, [3])
    assert not S.vigente_en(meta["PGP-44078-2026-11-MD"], 2026, [7])      # empezó en agosto


if __name__ == "__main__":
    pruebas = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for p in pruebas:
        p()
        print("ok", p.__name__)
    print(f"{len(pruebas)} pruebas bien")
