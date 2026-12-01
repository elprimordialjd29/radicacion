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


if __name__ == "__main__":
    test_otrosi_hasta_febrero_2027()
    print("ok test_otrosi_hasta_febrero_2027\n1 prueba bien")
