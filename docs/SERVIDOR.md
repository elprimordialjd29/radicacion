# Servidor (worker)

Las consultas al SIE necesitan un navegador real (Playwright), y Vercel no puede ejecutarlo.
Corren en el VPS (Contabo, Ubuntu) como servicio. El VPS también guarda los datos del tablero,
los usuarios y los soportes RIPS.

```
Usuarios ─► radicacion.vercel.app ─► api/*.js (Vercel, con WORKER_TOKEN)
                                         │  https://evaluador3280.duckdns.org:8443
                                         ▼
                              VPS: nginx :8443 ─► radicacion-worker (127.0.0.1:8092)
                                         │  cola: una consulta a la vez, reintentos automáticos
                                         ▼
                              bot/sie_bot.py --oculto ─► SIE Dusakawi
                                         │
                                         ▼
                              bot/descargas/dashboard.json ─► /datos ─► tablero
```

| Elemento | Ubicación |
|---|---|
| Código | `/opt/radicacion` (git clone de `elprimordialjd29/radicacion`) |
| Configuración y secretos | `/opt/radicacion/bot/.env` (permisos 600, no versionado) |
| Historial, Excel y soportes RIPS | `bot/historial.db`, `bot/descargas/`, `bot/descargas/soportes/` |
| Datos del tablero | `bot/descargas/dashboard.json` (lo escribe el bot en cada corrida) |
| Listado de contratos | `bot/worker_datos/contratos.json` (cápita y PGP; no versionado: el repo es público) |
| Usuarios del tablero | `bot/worker_datos/usuarios.json` (claves con scrypt, permisos 600) |
| Cola de consultas | `bot/worker_datos/consultas.db` |
| Seguridad | `bot/worker_datos/seguridad.db` (eventos 90 días, IP conocidas, avisos enviados) |
| Liquidación LMA | `bot/worker_datos/liquidacion.db` (prefacturas, filas por contrato, búsquedas, corridas) y `bot/descargas/prefacturas/<n.º>.xlsx` (Excel del SIE) |
| Servicio | `systemctl status radicacion-worker` · logs `journalctl -u radicacion-worker -f` |
| nginx | `/etc/nginx/sites-available/radicacion` (puerto 8443, cert de evaluador3280) |

En el mismo VPS están evaluador3280 y pocketbase: **no se modifican**. La zona horaria del VPS
(Europe/Berlin) no se cambia; el worker corre con `TZ=America/Bogota`.

## Variables en `bot/.env`
| Variable | Uso |
|---|---|
| `SIE_USUARIO`, `SIE_CLAVE` | Ingreso al SIE (la clave la guarda el administrador, ver abajo) |
| `WORKER_TOKEN` | Token que usa Vercel para llamar al worker |
| `SIE_DASHBOARD_URL`, `SIE_DASHBOARD_TOKEN` | Aviso del bot a `/api/subir` (opcional) |
| `ALERTA_SMTP_HOST`, `ALERTA_SMTP_PUERTO`, `ALERTA_SMTP_USUARIO`, `ALERTA_SMTP_CLAVE`, `ALERTA_PARA` | Correo de alertas |

### Cambiar la clave del SIE
Desde una terminal normal del Mac (la clave no se ve ni queda en el historial):
```bash
read -rs "C?Clave SIE: " && printf %s "$C" | ssh root@207.180.243.127 /opt/radicacion/deploy/guardar_clave.py; unset C
```

### Configurar el correo de alertas
```bash
ssh -t root@207.180.243.127 python3 /opt/radicacion/deploy/configurar_alertas.py
```
Con Gmail se usa una **contraseña de aplicación** (requiere verificación en dos pasos). Envía un
correo de prueba y solo guarda si llegó.

## Endpoints del worker (todos con header `x-token`)
| Ruta | Uso |
|---|---|
| `GET /salud` | Estado y consulta en curso |
| `GET/POST /consultas`, `GET /consultas/{id}`, `POST /consultas/{id}/cancelar`, `GET /consultas/{id}/excel` | Cola de consultas. El listado que manda el tablero (`catalogo`) solo se usa si el servidor aún no tiene `contratos.json`: un tablero abierto desde antes no borra contratos nuevos |
| `GET /rips` | Soportes RIPS (`formato=txt` sin líneas corridas, `sie` original idéntico, `json` Res. 2275; por cápita, por atención o unificado con `meses=`) |
| `GET /datos` | `dashboard.json` |
| `GET/PUT /usuarios` | Usuarios del tablero |
| `GET /monitor` | Memoria, disco, CPU, servicios, cola, almacenamiento y seguridad |
| `GET /duplicados`, `GET /duplicados/excel` | Análisis de facturas duplicadas |
| `GET /liquidacion?anio=`, `POST /liquidacion/actualizar`, `GET /consultas?tipo=liquidacion`, `GET /liquidacion/prefactura/{n}` | Liquidación LMA: JSON de la pestaña (última prefactura por contrato, régimen y mes), poner en cola el bot `bot/liquidacion.py` ver sus corridas y bajar el Excel original de una prefactura |
| `GET /frecuencia`, `GET /frecuencia/catalogo`, `PUT /frecuencia/catalogo/{tipo}` | Frecuencia de uso (catálogo en `worker_datos/frecuencia_catalogo.json`). `modalidad` = de realización del RIPS; `contratacion=Cápita\|PGP` acota `tipo=TODOS` a esa modalidad (también en `/frecuencia/cursos`). Si falta calcular responde `{calculando, hechos, total}` y lo calcula aparte (`worker/frecuencia_job.py` con los motores de `worker/motores.py`); cachés en `worker_datos/frecuencia_cache/` (`r_*` por RIPS, `c_*` por contrato) |
| `POST /seguridad/evento`, `GET /seguridad/estado`, `GET /seguridad`, `POST /seguridad/prueba` | Registro, bloqueos y alertas |

Toda respuesta 401 del worker se registra como intento externo (`token_invalido_servidor`).

## Frecuencia de uso
Motores en `worker/motores.py` con copias de las tablas de las otras apps en `worker/config/`
(`res3280_cups.json` del evaluador 3280 y `asistencial_cups.json` de la Evaluación Asistencial: si allá
cambian, copiar de nuevo). Se precalcula al arrancar el worker y al terminar cada consulta.

Las correcciones a la matriz 3280 van en `worker/config/res3280_correcciones.json` (la copia del
evaluador no se toca): `actividades` (CUPS corregidos, con la fuente en `nota`), `nuevas` (códigos que
reportan y la matriz no trae), `rutas` (IVE, parto, posparto por diagnóstico) y `programas` (lista de
actividades o grupos de un programa). Al cambiar el cálculo, subir `VERSIONES` en `motores.py` para que
se recalcule solo ese motor.

Los nombres de CUPS de las pantallas asistencial, medicamentos y TODOS salen de
`worker/config/cups_nombres.json` (se puede editar; no requiere recalcular). Los «CUPS SIN CLASIFICAR» de
TODOS usan `worker/config/cups_nombres_web.json` (tabla CUPSRips de SISPRO). `GET /frecuencia` acepta
`modalidad=01…09` (modalidadGrupoServicioTecSal).

**Líneas «corridas» del plano del SIE.** El SIE separa los campos del RIPS con comas y no protege las comas que
trae el nombre del medicamento u otro servicio (`nomTecnologiaSalud`: «NAPROXENO 2,5% 80 ml», «POLIMIXINA B,
NEOMICINA, …»), ni la del n.º de autorización de la consulta («+M,G»): esas líneas llegan con campos de más
(dic-2026: 7.373 de 804.254 líneas de medicamentos en 35 contratos, 915 de 704.702 de otros servicios en 9 y 1
consulta). El soporte se guarda tal cual lo da el SIE (abierto en Excel por comas, esas filas se ven corridas).
**Al entregarlo en TXT** (tablero, unificado y `/api/rips-ext` de las apps conectadas), `rips_json.alinear_plano`
cambia por punto las comas de ese texto. Cada campo queda en su sitio y el resto sale byte por byte igual; si la
fila arreglada no cuadra (fecha, números, tipo de documento), va como vino. `formato=sie` (botón «SIE» del
tablero) entrega el original idéntico. Al leerlo se vuelve a unir el texto en su campo (tercer valor de `rips_json.SERVICIOS`):
`rips_json._ajustar` (JSON 2275, TODOS, catálogo, curso de vida) y `motores.reunir_texto` (asistencial, solo
medicamentos y 3280, que leen por posición). En el plano del SIE el motor asistencial no adivina la sección de
usuarios por una fecha con «M»/«F» (eso es para archivos sin encabezados): un nombre como «CONSEJERIA EN
LACTANCIA M» saltaba el resto de la sección. Pruebas: `python3 bot/tests/test_rips_corridas.py`.

## Liquidación LMA
`bot/liquidacion.py` (Playwright) entra a Gestión de Sistema Financiero → Prefactura con el mismo usuario del
bot, busca cada contrato del listado (`#cmdBuscar`, vuelve a la primera página del paginador, recorre todas) y
descarga cada prefactura **una vez por corrida** con la impresora (`button:has(.fa-print)`); en cada corrida
se vuelven a bajar todas, para tener los valores que hoy tiene el SIE. `bot/liquidacion_datos.py` (sin
Playwright) lee el Excel, guarda en `liquidacion.db` y arma el JSON: por contrato, régimen y mes la
prefactura de consecutivo más alto (regla del usuario: siempre la última). Corre como trabajo
`tipo='liquidacion'` en la misma cola de `consultas.db`, con los mismos reintentos.

```bash
cd /opt/radicacion/bot && .venv/bin/python liquidacion.py --oculto --contratos worker_datos/contratos.json --solo PMS-44001-2026-30
.venv/bin/python tests/test_liquidacion_datos.py      # pruebas sin SIE
```

## Agregar contratos (cápita o PGP)
El listado vive solo en el servidor (`bot/worker_datos/contratos.json`, una lista de
`{contrato, prestador, nit, municipio, inicio, fin, estado_contrato, valor_contrato}`; fechas `AAAA-MM-DD`,
valor como en el Excel, p. ej. `"$1.234.567.890,12"`). Para agregar contratos: respaldar el archivo
(`cp contratos.json contratos.json.antes_<motivo>_<fecha>`) y agregarlos al final con el mismo formato (si el NIT
ya existe, con el mismo nombre de prestador). La siguiente consulta (la programada o «Consultar en el SIE») los
consulta y los publica en el tablero. La modalidad sale del número: `PGP-…` = PGP; los demás, cápita.

## Consultas programadas y reintentos
- `radicacion-programada.timer` lanza una consulta completa (todos los contratos, RS y RC,
  enero → mes actual) a las **12:00 m y 12:00 a. m. hora Colombia**, como usuario `programada`, y
  después pone en cola la actualización de la **liquidación LMA** (todos los contratos, RS y RC).
- Si una consulta falla, el worker crea un **reintento** en cola (5, 10, 20, 30 min y luego cada
  hora; máximo 10 intentos; si el error es de inicio de sesión espera mínimo 30 min). Se omite si
  otra consulta igual ya terminó bien. Lanzar una consulta igual adelanta el reintento.
- Si el servicio se reinicia con una corrida en curso (p. ej. `apt-daily-upgrade` + needrestart reinician
  servicios hacia las 06:00–07:00 hora del VPS = 00:00–01:00 Colombia), al arrancar la marca con error y le
  programa el reintento.
- El bot de liquidación hace una segunda pasada con lo que falló; si aún quedan errores imprime
  `@@REINTENTAR <contratos>` y sale con código 3: el reintento va solo con esos contratos.
- Correo de aviso si el SIE no deja iniciar sesión (primer fallo) o si se agotan los intentos.

```bash
systemctl list-timers radicacion-programada.timer   # próxima ejecución
systemctl start radicacion-programada.service       # lanzarla ya
```

## Actualizar el servidor
```bash
ssh root@207.180.243.127 /opt/radicacion/deploy/actualizar.sh            # espera a que termine la consulta en curso
ssh root@207.180.243.127 /opt/radicacion/deploy/actualizar.sh --forzar   # reinicia sin esperar
```

## Diagnóstico rápido
- Tablero con «<html>» o 502: `journalctl -u radicacion-worker -n 100` y
  `ls /proc/$(pgrep -f "uvicorn app:app")/fd | wc -l` (fuga de archivos).
- Fallo de login en el SIE: captura en `bot/logs/AAAAMMDD_HHMMSS_login_fallido.png`.
