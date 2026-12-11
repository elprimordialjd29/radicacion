# Arquitectura

## Componentes
| Ruta | Rol |
|---|---|
| `bot/sie_bot.py` | Automatización Playwright del SIE: consulta, descarga de soportes, periodo, Excel, publicación |
| `bot/rips_json.py` | Plano del SIE → JSON Res. 2275 (`convertir`), unión de varios meses (`unir_planos`) y TXT sin líneas corridas para entregar (`alinear_plano`) |
| `bot/duplicados.py` | Análisis de facturas duplicadas (proceso aparte) |
| `bot/otrosi.json` | Otrosí por vigencia (`{"2026": "2027-02"}`): hasta qué mes se consultan y radican los contratos que terminan en diciembre (cápita y PGP, sin importar su inicio; la vigencia sale del número con `modalidad.vigencia`, también en los PGP que terminan en sigla, `-SM`); meses 13, 14… en la vista del año |
| `bot/liquidacion.py` | Playwright: Prefactura del SIE (Gestión de Sistema Financiero), descarga con la impresora |
| `bot/liquidacion_datos.py` | Liquidación LMA sin Playwright: lee el Excel, guarda en `worker_datos/liquidacion.db`, arma el JSON (siempre la última prefactura) |
| `bot/historial.db` | SQLite: `registros`, `consultas`, `corridas`, `migraciones` (no versionado) |
| `bot/descargas/soportes/<contrato>/` | Soportes RIPS tal como los entrega el SIE (no versionados) |
| `worker/app.py` | API FastAPI del VPS: cola de consultas, RIPS, datos, usuarios, monitor, duplicados, seguridad |
| `worker/seguridad.py` | Registro de intentos, bloqueos y alertas por correo |
| `api/*.js` | Funciones de Vercel (puente hacia el worker con `WORKER_TOKEN`) |
| `middleware.js` | Exige sesión válida (cookie HMAC) en todo menos login y endpoints con token |
| `index.html`, `login.html` | Tablero y pantalla de ingreso (HTML + JS, sin build) |

## Flujo en el SIE
1. `login.xhtml`: Usuario, Clave y Año Trabajo → Ingresar (hasta 90 s, 3 intentos; si el SIE
   muestra un aviso, p. ej. «usuario inactivo», se copia al error).
2. `pages/audit/reception_consulta_support_rips/reception_consulta_support_rips.xhtml`
   (si falla, por el menú Gestión de Cuentas Médicas → Consulta Recepción).
3. Filtros: Tipo Régimen (RS y RC, siempre los dos), Tipo Contrato = Capita RS / Capita RC,
   Estado = Radicado, Cantidad = 5000, Número Contrato Prestador. Botón `#cmdBuscar`
   (no `cmdGeneralSearch`, que es la búsqueda global).
4. Se lee la tabla (con paginación) y en cada fila se descarga el soporte RIPS
   (`button[title*="soporte de Rips"]`). Si ya existe, no se vuelve a descargar.

Los campos se ubican por el texto de su etiqueta, no por los ids `j_idt…` de PrimeFaces.

## Reglas de negocio
- **Mes de atención** = mes con más fechas en `ARCHIVO-CONSULTAS` del RIPS (si no hay
  consultas, las demás secciones de servicios; nunca USUARIOS ni FACTURAS).
- **Modalidad de contratación** (`bot/modalidad.py`; en la pantalla `modalidadDe`): número `PGP-…` = **PGP**
  (Pago Global Prospectivo); los demás, **cápita**. En el SIE las dos salen con «Capita RS/RC»; su columna «Tipo
  Contrato» dice «PGP» o «Capitado».
- **Periodo guardado** = mes de la **factura** que trae esas atenciones = mes de atención + desfase:
  - **Cápita, modelo vencido** (desfase 1): la factura de abril trae las atenciones de marzo. La del primer mes de
    vigencia va con el RIPS en cero (`INICIAL · Cápita inicial`).
  - **PGP** (desfase 0): la factura de cada mes trae las atenciones de ese mismo mes y no hay factura en cero (un
    soporte PGP sin atenciones queda `ESTIMADO`, a revisar). Visto en el SIE el 11-dic-2026 en los 8 contratos PGP
    con radicaciones.
  - Toda conversión entre los dos meses usa ese desfase: `modalidad.mes_factura` (bot, frecuencia y `/rips`
    por atención) y `desfase` / `mesPlazo` en la pantalla. Para los plazos, la factura PGP de m cuenta como la cápita
    de m+1: las dos traen las atenciones de m y se radican desde m+1.
- **Tope mensual** = VALOR CONTRATO ÷ meses de vigencia (RS + RC juntos).
- **Desviación** = solo lo radicado por encima del tope + margen aceptable (±10 % por defecto,
  por variación UPC × usuarios). Lo no radicado es saldo, no desviación. > 50 % = atípico.
- **Saldo del contrato** = valor − todo lo radicado; se compara con lo que costarían al tope
  los meses que aún no tienen factura («¿alcanza?»).
- Meses **en plazo** (configurable 1–3 meses) no cuentan como pendientes.
- Radicaciones que dejan de figurar como Radicado en el SIE se marcan **NO VIGENTE** y se excluyen.

## Descarga de RIPS (`GET /rips` del worker)
| Parámetros | Entrega |
|---|---|
| `contrato, anio, mes, regimen, formato, por=capita` | Soportes de la factura de ese mes (cápita o PGP) |
| `… por=atencion` | Soportes con atenciones de ese mes: cápita, factura del mes siguiente; PGP, del mismo mes (excluye los RIPS en cero) |
| `contrato, anio, regimen, formato, meses=7,8,9` | **Unificado**: un solo plano con todas las secciones de esos meses |

TXT = plano del SIE sin líneas corridas (`alinear_plano`: la coma de un nombre o de una autorización pasa a
punto; lo demás, byte por byte igual; Latin-1, CRLF). `formato=sie` = archivo original del SIE, idéntico.
JSON = conversión Res. 2275. Más de 4 MB → .zip (límite de respuesta de Vercel).

## Formato de `dashboard.json`
```json
{
  "generado": "ISO", "version": 1,
  "contratos": [{"contrato","prestador","nit","municipio","inicio","fin","estado_contrato","valor_contrato"}],
  "registros": [{"contrato","recepcion","ips","fecha_recepcion","estado","radicacion","valor","regimen",
                 "periodo_anio","periodo_mes","fecha_min","fecha_max","fuente","primera_vez",
                 "factura","n_usuarios","n_servicios","meses_rips"}],
  "consultas": [{"contrato","anio","mes","regimen","fecha","resultado"}],
  "corridas":  [{"fecha","meses","contratos","radicados","pendientes","errores","novedades"}],
  "ultima": {"fecha","anio","meses","radicados","pendientes","fuera_vigencia","errores","novedades"},
  "no_vigentes": [...]
}
```
No contiene identificaciones de pacientes (solo conteos de usuarios y servicios).
