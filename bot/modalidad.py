"""Modalidad de contratación de cada contrato (Cápita o PGP) y el mes que paga cada factura.

- Cápita (modelo vencido): la factura de cada mes trae el RIPS de las atenciones del mes ANTERIOR y la del primer
  mes va con el RIPS en cero → mes de la factura = mes de atención + 1.
- PGP (Pago Global Prospectivo, contratos «PGP-…»): la factura de cada mes trae el RIPS de las atenciones de ese
  MISMO mes y no hay factura en cero → mes de la factura = mes de atención (visto en el SIE el 11-dic-2026 en los
  8 contratos PGP con radicaciones: enero trae las atenciones de enero, …).

En el SIE las dos salen con el filtro «Capita RS/RC»; su columna «Tipo Contrato» dice «Capitado» o «PGP».
El tablero (index.html: modalidadDe, desfase) usa la misma regla."""
import re


def tipo_contrato(contrato):
    """Tipo igual que en la pantalla (tipoDe): «MD-RCV-20001-…» → MD-RCV, «PGP-44001-…» → PGP."""
    m = re.match(r"^[A-Z]+(?:-[A-Z]+)?(?=-\d)", str(contrato or "").strip().upper())
    return m.group(0) if m else ""


def vigencia(contrato):
    """Año de la vigencia según el número: «PMS-44001-2026-30» → 2026, «PGP-44001-2026-05-SM» → 2026 (los PGP
    terminan en una sigla). None si el número no la trae. Con ella se busca el otrosí (bot/otrosi.json)."""
    m = re.search(r"-(\d{4})-\d+(?:-[A-Z]+)?$", str(contrato or "").strip().upper())
    return int(m.group(1)) if m else None


def modalidad_de(contrato):
    return "PGP" if tipo_contrato(contrato).split("-")[0] == "PGP" else "Cápita"


def desfase(contrato):
    """Meses entre las atenciones del RIPS y la factura que las trae: cápita 1, PGP 0."""
    return 0 if modalidad_de(contrato) == "PGP" else 1


def _mes(anio, mes):
    a, m = divmod(int(anio) * 12 + int(mes) - 1, 12)
    return a, m + 1


def mes_factura(anio, mes_atencion, contrato):
    """(año, mes) de la factura que trae las atenciones de ese mes (mes 13, 14… = año siguiente)."""
    return _mes(anio, int(mes_atencion) + desfase(contrato))


def mes_atencion(anio, mes_factura_, contrato):
    """(año, mes) de las atenciones que trae la factura de ese mes."""
    return _mes(anio, int(mes_factura_) - desfase(contrato))
