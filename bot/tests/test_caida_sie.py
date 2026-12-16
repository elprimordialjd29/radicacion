"""Pruebas: cuando el SIE se cae, la cola no lo muestra como una falla de la app (sin SIE ni navegador). Correr con el
venv del bot (las de la cola necesitan FastAPI; sin él se omiten):
    .venv/bin/python tests/test_caida_sie.py

Caso real (16-dic-2026): el servidor del SIE no respondió de las 12:00 a. m. a pasadas las 7:00 a. m. La cola hizo 9
intentos por cada consulta programada (radicación y liquidación), la lista se llenó de «Error» con el mensaje técnico
del navegador y, cuando el SIE volvió, el reintento siguiente seguía esperando su hora."""
import http.server
import json
import os
import re
import socket
import sys
import tempfile
import threading

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "..", "worker"))
import caida_sie as C  # noqa: E402

URL = "http://asdempleados.dusakawiepsi.com:8080/sie_dusakawi/login.xhtml"
PILA = ['  File "…/playwright/_impl/_connection.py", line 632, in wrap_api_call',
        '    raise rewrite_error(error, f"{parsed_st[\'apiName\']}: {error}") from None']
# finales reales de los registros del 16-dic: el navegador no logra abrir el ingreso del SIE
SIN_CONEXION = ["[06:57:29] Abriendo login del SIE…", "[06:58:59]   el SIE no respondió a tiempo; reintento 2/3 en 15 s…",
                "Traceback (most recent call last):", *PILA,
                f"playwright._impl._errors.Error: Page.goto: net::ERR_CONNECTION_TIMED_OUT at {URL}",
                "Call log:", f'  - navigating to "{URL}", waiting until "domcontentloaded"']
SIN_RESPUESTA = ["[00:00:09] Abriendo login del SIE…", "[00:01:39]   el SIE no respondió a tiempo; reintento 2/3 en 15 s…",
                 "Traceback (most recent call last):", *PILA,
                 "playwright._impl._errors.TimeoutError: Page.goto: Timeout 90000ms exceeded.",
                 "Call log:", f'  - navigating to "{URL}", waiting until "domcontentloaded"']
# lo que NO es caída del SIE
LOGIN = ["[08:00:01] Abriendo login del SIE…",
         "No se pudo iniciar sesión. SIE dice: El usuario ingresado se encuentra inactivo"]
REINICIO = ["Interrumpida: el servicio del servidor se reinició en medio de la corrida (p. ej. actualización automática)"]
OTRO = ["Traceback (most recent call last):", "KeyError: 'VALOR'"]
BOTON = ["Traceback (most recent call last):", *PILA,
         "playwright._impl._errors.TimeoutError: Locator.click: Timeout 30000ms exceeded."]


def test_sie_caido_solo_cuando_el_sie_no_responde():
    assert C.sie_caido(SIN_CONEXION) and C.sie_caido(SIN_RESPUESTA)
    for log in (LOGIN, REINICIO, OTRO, BOTON, []):
        assert not C.sie_caido(log), log


def test_motivo_el_aviso_del_sie_o_el_ultimo_error():
    assert C.motivo(LOGIN).startswith("No se pudo iniciar sesión. SIE dice:")
    assert C.motivo(SIN_CONEXION).startswith("playwright._impl._errors.Error: Page.goto: net::ERR_CONNECTION_TIMED_OUT")
    assert C.motivo(REINICIO).startswith("Interrumpida")
    assert C.motivo([]) == "sin detalle"


def test_la_direccion_del_sie_es_la_del_bot():
    src = open(os.path.join(AQUI, "..", "sie_bot.py"), encoding="utf-8").read()
    assert C.LOGIN_URL == re.search(r'^BASE_URL = "([^"]+)"', src, re.M).group(1) + "/login.xhtml"


def _sie_de_prueba(codigo):
    class Pagina(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(codigo)
            self.end_headers()
            self.wfile.write(b"<html>ingreso</html>")

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), Pagina)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}/sie/login.xhtml"


def test_sie_responde():
    for codigo, esperado in ((200, True), (503, False)):   # 503: el servidor web arriba pero la app del SIE caída
        s, url = _sie_de_prueba(codigo)
        try:
            assert C.sie_responde(url, timeout=5) is esperado, codigo
        finally:
            s.shutdown()
    libre = socket.socket()
    libre.bind(("127.0.0.1", 0))
    puerto = libre.getsockname()[1]
    libre.close()
    assert C.sie_responde(f"http://127.0.0.1:{puerto}/sie/login.xhtml", timeout=5) is False   # nadie escucha


# ------------------------------------------------------------------ la cola (worker/app.py)
_APP = []


def _app():
    """worker/app.py con sus datos en una carpeta temporal (nunca la base real) y sin los hilos de fondo (la cola y el
    vigía): la prueba llama sus funciones a mano. None si no está FastAPI (p. ej. fuera del venv del servidor)."""
    if not _APP:
        try:
            import fastapi  # noqa: F401
        except ImportError:
            _APP.append(None)
            return None
        os.environ["RADICACION_DATOS"] = tempfile.mkdtemp(prefix="caida_sie_")
        os.environ["WORKER_TOKEN"] = "prueba"
        arrancar = threading.Thread.start
        threading.Thread.start = lambda self: None
        try:
            import app
        finally:
            threading.Thread.start = arrancar
        assert str(app.DATOS).startswith(os.environ["RADICACION_DATOS"]) and app.TOKEN == "prueba"
        with open(os.path.join(app.DATOS, "contratos.json"), "w", encoding="utf-8") as f:
            json.dump([{"contrato": c} for c in ("A", "B", "C")], f)
        _APP.append(app)
    return _APP[0]


def _fila(app, cid, estado, inicio=None, intento=1, reintento_de=None, espera_sie=None, contratos="[]", meses="[1, 2]",
          tipo="radicacion", no_antes=None):
    with app.db() as con:
        con.execute("INSERT INTO consultas (id, creada, usuario, anio, meses, contratos, sin_soportes, estado, total, "
                    "hechos, regimenes, intento, reintento_de, tipo, inicio, fin, espera_sie, no_antes) "
                    "VALUES (?,?,'programada',2026,?,?,0,?,0,0,'RC,RS',?,?,?,?,?,?,?)",
                    (cid, inicio or app.ahora(), meses, contratos, estado, intento, reintento_de, tipo, inicio, inicio,
                     espera_sie, no_antes))


def test_la_cola_espera_al_sie_y_corre_apenas_vuelve():
    app = _app()
    if not app:
        print("  (sin FastAPI: se omiten las pruebas de la cola)")
        return
    # 1) falla porque el SIE no responde → el reintento espera al SIE desde esa hora, con un mensaje claro
    _fila(app, "a1", "error", inicio="2026-12-16T00:00:02-05:00")
    app.programar_reintento("a1", SIN_RESPUESTA)
    r2 = app.q1("SELECT * FROM consultas WHERE reintento_de='a1'")
    assert r2["estado"] == "en_cola" and r2["intento"] == 2 and r2["no_antes"] > app.ahora()
    assert r2["espera_sie"] == "2026-12-16T00:00:02-05:00"
    resumen = app.q1("SELECT resumen FROM consultas WHERE id='a1'")["resumen"]
    assert "El SIE no respondía" in resumen and "playwright" not in resumen, resumen
    # 2) el reintento vuelve a fallar igual: sigue esperando desde la primera caída
    app.actualizar(r2["id"], estado="error", inicio="2026-12-16T00:22:05-05:00")
    app.programar_reintento(r2["id"], SIN_CONEXION)
    r3 = app.q1("SELECT * FROM consultas WHERE intento=3")
    assert r3["reintento_de"] == "a1" and r3["espera_sie"] == "2026-12-16T00:00:02-05:00"
    # 3) el vigía: con el SIE aún caído no hace nada; cuando vuelve, el reintento corre ya (no espera su hora)
    assert app.revisar_sie(responde=lambda url: False) == 0
    assert app.q1("SELECT no_antes FROM consultas WHERE id=?", (r3["id"],))["no_antes"]
    assert app.revisar_sie(responde=lambda url: True) == 1
    assert app.q1("SELECT no_antes FROM consultas WHERE id=?", (r3["id"],))["no_antes"] is None
    # 4) usuario inactivo o clave: no es caída del SIE (sigue como antes)
    _fila(app, "b1", "error", inicio="2026-12-16T08:00:00-05:00")
    app.programar_reintento("b1", LOGIN)
    r = app.q1("SELECT * FROM consultas WHERE reintento_de='b1'")
    assert r["espera_sie"] is None
    assert "SIE dice" in app.q1("SELECT resumen FROM consultas WHERE id='b1'")["resumen"]
    # 5) el vigía no adelanta lo que no espera al SIE
    assert app.revisar_sie(responde=lambda url: True) == 0
    assert app.q1("SELECT no_antes FROM consultas WHERE id=?", (r["id"],))["no_antes"]


def test_todos_los_contratos_uno_por_uno_es_todos():
    # «Los filtrados arriba» sin filtro = todos: si ya hay una igual en cola (p. ej. el reintento de la programada),
    # se adelanta esa en vez de correr dos veces lo mismo
    app = _app()
    if not app:
        return
    # (meses 3 y 4: los reintentos de la prueba anterior son de 1 y 2 y también serían «iguales»)
    _fila(app, "p10", "en_cola", intento=10, reintento_de="p1", meses="[3, 4]", no_antes="2099-01-01T00:00:00-05:00")
    r = app.crear(app.NuevaConsulta(anio=2026, meses=[4, 3], contratos=["C", "A", "B"], usuario="admin"),
                  x_token="prueba")
    assert r == {"id": "p10", "duplicada": True}, r
    assert app.q1("SELECT no_antes FROM consultas WHERE id='p10'")["no_antes"] is None
    r = app.crear(app.NuevaConsulta(anio=2026, meses=[3, 4], contratos=["A"], usuario="admin"), x_token="prueba")
    assert "duplicada" not in r and app.q1("SELECT contratos FROM consultas WHERE id=?", (r["id"],))["contratos"] == '["A"]'
    # liquidación LMA: igual
    _fila(app, "l10", "en_cola", intento=10, reintento_de="l1", tipo="liquidacion", meses="[]",
          no_antes="2099-01-01T00:00:00-05:00")
    r = app.liquidacion_actualizar(app.NuevaLiquidacion(anio=2026, contratos=["B", "C", "A"], usuario="admin"),
                                   x_token="prueba")
    assert r == {"id": "l10", "duplicada": True}, r


if __name__ == "__main__":
    pruebas = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    fallas = 0
    for t in pruebas:
        try:
            t()
            print("ok   ", t.__name__)
        except (AssertionError, AttributeError, KeyError, IndexError, TypeError) as e:
            fallas += 1
            print("FALLA", t.__name__, type(e).__name__, e)
    print(f"{len(pruebas) - fallas} de {len(pruebas)} pruebas bien")
    sys.exit(1 if fallas else 0)
