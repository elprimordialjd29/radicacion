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

CAT = [{"contrato": "PMS-47001-2026-54"}, {"contrato": "ASE-44001-2026-1"}, {"contrato": "MD-RCV-20001-2026-58"},
       {"contrato": "PGP-44001-2026-05-SM"}, {"contrato": "PGP-20001-2026-4-UR"}]


def test_modalidad_por_numero_de_contrato():
    assert F.modalidad_contrato("PGP-44001-2026-05-SM") == "PGP"
    assert F.modalidad_contrato(" pgp-20001-2026-4-UR ") == "PGP"
    assert F.modalidad_contrato("PMS-47001-2026-54") == "Cápita"
    assert F.modalidad_contrato("MD-RCV-20001-2026-58") == "Cápita"
    assert F.modalidad_contrato("") == "Cápita" and F.modalidad_contrato(None) == "Cápita"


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
    assert sel("TODOS", "PGP") == ["PGP-44001-2026-05-SM", "PGP-20001-2026-4-UR"]
    assert sel("PGP") == ["PGP-44001-2026-05-SM", "PGP-20001-2026-4-UR"]
    assert sel("PMS", "PGP") == ["PMS-47001-2026-54"]          # un tipo concreto no depende de la modalidad
    assert sel("TODOS", "otra cosa") == [c["contrato"] for c in CAT]   # valor desconocido = sin filtro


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
