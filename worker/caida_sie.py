"""El SIE caído (su servidor no contesta o no acepta conexiones) no es una falla de la consulta ni de esta app.

Sin Playwright ni FastAPI (se prueba solo, tests/test_caida_sie.py):
- motivo(log): la línea que explica por qué falló una corrida del bot.
- sie_caido(log): ¿falló porque el SIE no respondía? (no por usuario/clave, ni por un contrato, ni por la app)
- sie_responde(url): una sola petición a la página de ingreso del SIE, sin usuario ni clave: ¿ya volvió?

Caso real (16-dic-2026): el SIE no respondió de las 12:00 a. m. a pasadas las 7:00 a. m.
"""
import re
import urllib.request

# la misma dirección que usa el bot (bot/sie_bot.py → BASE_URL; una prueba lo verifica)
LOGIN_URL = "http://asdempleados.dusakawiepsi.com:8080/sie_dusakawi/login.xhtml"
SONDEO_MIN = 5   # mientras un reintento espera porque el SIE no respondía, cada cuánto se mira si volvió
AVISO = "El SIE no respondía: su servidor estaba caído o sin conexión (no es un error de esta app)."

# lo que dice el navegador cuando el servidor del SIE no contesta: errores de red o la página que nunca carga
_RED = re.compile(
    r"net::ERR_(CONNECTION_(TIMED_OUT|REFUSED|RESET|CLOSED|FAILED|ABORTED)|TIMED_OUT|NAME_NOT_RESOLVED|"
    r"NAME_RESOLUTION_FAILED|ADDRESS_UNREACHABLE|INTERNET_DISCONNECTED|NETWORK_CHANGED|EMPTY_RESPONSE|"
    r"SOCKET_NOT_CONNECTED)\b|Page\.goto: Timeout \d+ms exceeded")


def motivo(log):
    """El aviso del SIE (usuario inactivo, clave…) o, si no hay, la última línea de error del registro."""
    for linea in reversed(log):
        if "SIE dice:" in linea or "No se pudo iniciar sesión" in linea:
            return linea.strip()[:300]
    for linea in reversed(log):
        if "Error" in linea or "Timeout" in linea:
            return linea.strip()[:300]
    return (log[-1] if log else "sin detalle")[:300]


def sie_caido(log):
    """True si la corrida falló porque el servidor del SIE no respondía."""
    return bool(log) and bool(_RED.search(motivo(log)))


def sie_responde(url=LOGIN_URL, timeout=60):
    """Una sola petición GET a la página de ingreso (sin iniciar sesión). True si el SIE contesta (HTTP 2xx/3xx)."""
    try:
        pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(pedido, timeout=timeout) as r:
            r.read(2048)
            return 200 <= r.status < 400
    except Exception:   # sin conexión, se agotó el tiempo, 4xx/5xx…
        return False
