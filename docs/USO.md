# Uso

## Tablero (https://radicacion.vercel.app)

Las tablas anchas tienen la barra para correr a la derecha **arriba y abajo**. La de arriba se ve siempre,
queda fija en la parte de arriba de la pantalla mientras se baja por la tabla y tiene flechas ‹ › (corren casi
un ancho de pantalla), un control para arrastrar y clic en la pista para ir a ese punto.

### Filtros
Año, Régimen, **Modalidad** (Todas, Cápita o PGP), Tipo, Municipio y **Buscar** (prestador, contrato o NIT).
Si escribes un número de contrato completo, o lo eliges en las sugerencias, se muestra **solo ese contrato**;
si eliges el prestador, todos sus contratos. Meses: chips (varios a la vez) o rango **Desde / Hasta**.
Con una modalidad elegida, **Tipo** muestra solo los tipos de esa modalidad y todo trabaja solo con esos
contratos: Tablero, Reporte, Frecuencia de uso, Liquidación LMA, «Los filtrados arriba» al consultar el SIE y
las descargas (el nombre del archivo lleva `_PGP` o `_Capita`). Ver [Modalidad PGP](#modalidad-pgp).

### Pestañas del Tablero
| Pestaña | Qué muestra |
|---|---|
| Atenciones por mes (RIPS) | Contrato × **mes de atención** (fechas dentro del RIPS): usuarios RS/RC, descarga TXT/JSON/SIE por mes y **Unificado** |
| Pendientes | Contratos con meses vencidos sin RIPS |
| Radicaciones | Cada radicación: recepción, factura, fechas de atención, valor, fuente del periodo |
| Corridas | Historial de consultas al SIE |

Cada celda de Atenciones por mes lleva el nombre del mes arriba. ⏳ = aún en plazo, ✕ = sin RIPS,
— = fuera de vigencia.

Los meses de la tabla (y de los botones de meses) salen de los contratos que dejan los filtros de arriba: con
solo cápita la tabla empieza en marzo; con PGP, en enero; un contrato que empezó en mayo, en mayo. Si un RIPS
trae atenciones de un mes fuera de la vigencia del contrato (p. ej. febrero en un contrato que empezó en marzo),
esa celda sale en gris como **fuera de vigencia**, con sus usuarios y descargas, pero no cuenta en el Tablero ni
entra al Unificado.

### Descarga unificada de varios meses
1. Elige los meses (p. ej. Jul, Ago, Sep o Desde Marzo / Hasta Septiembre).
2. Debajo de cada contrato aparece **⬇ Unificado Jul–Sep** con **RS** y **RC**, cada uno **TXT**, **JSON** y **SIE**
   (solo los meses del contrato: la cápita desde marzo, o desde el mes en que empezó).
3. El archivo trae en cada sección (consultas, procedimientos, urgencias, medicamentos, otros
   servicios…) las líneas de **todos** esos meses; usuarios sin repetir; todas las facturas.
   Nombre: `RIPS_<contrato>_atenciones_2026-07_a_2026-09_RS_unificado.txt`. Si pasa de 4 MB baja en .zip.

### Botones TXT, JSON y SIE
- **TXT**: el RIPS listo para usar. Si el SIE dejó una coma dentro de un nombre («NAPROXENO 2,5% 80 ml»), va con
  punto («NAPROXENO 2.5% 80 ml») para que la fila no se corra al abrirla en Excel o en otra app. Nada más cambia.
  Es el mismo que reciben las apps conectadas, como la Evaluación Asistencial.
- **JSON**: el RIPS en el formato de la Resolución 2275.
- **SIE**: el archivo original del SIE, idéntico. Abierto en Excel, algunas filas pueden verse corridas.

### Consultar en el SIE
Meses de atención y contratos (filtrados o todos); el régimen es siempre **RS y RC**. La consulta
corre en el servidor (se puede cerrar la página). Si falla, se reintenta sola y se ve como
«reintento automático #N · correrá a las HH:MM». No hace falta lanzarla de nuevo. La consulta y sus reintentos se
ven en **una sola tarjeta** (la más reciente, con cuántos intentos fallaron antes).

**Si el SIE se cae** (su servidor no responde; no es un error de esta app), la tarjeta dice «⏸ esperando al SIE, que
no responde desde …». El servidor revisa cada 5 minutos si volvió (una sola visita a la página de ingreso, sin usuario
ni clave) y la consulta corre sola apenas vuelve. Si mientras tanto lanzas la misma consulta («Todos» o «Los
filtrados arriba» sin filtro), se adelanta la que espera en vez de correr dos veces lo mismo.

### Reporte (permiso «Ver reporte»)
Resumen (valor contratado, radicado RS/RC, sin radicar vencido, radicado de más fuera del margen,
saldo de los contratos y si alcanza), facturas duplicadas, alertas, desviación por prestador o
contrato (ordenable por %, $ o ejecución; filtro de % mínimo), periodos sin radicar y tabla
detallada con saldo. Clic en una fila → detalle mes a mes con gráfica. Descargas en Excel y PDF.
Si la lista trae contratos cápita y PGP, la tarjeta **Por modalidad** (y la hoja del mismo nombre en el Excel)
separa las cifras del resumen en Cápita y PGP.

### Frecuencia de uso (permiso «Ver reporte»)
Elige el **tipo de contrato** (o **TODOS**: toda la EPS o, con una modalidad elegida arriba, toda la cápita o
todos los PGP), los meses de atención arriba y la vista
**Departamento / Municipio / Contrato**. La última columna es el **Total**. Cada celda: veces que se
reportó y, debajo, pacientes distintos y % del grupo. El selector dice cómo se cuenta cada tipo:

| Tipo | Cómo se cuenta | Grupos |
|---|---|---|
| PMS, RCV | Matriz 3280 (frecuencia de uso, no evaluación): se busca el CUPS de cada actividad; cursos de vida por **edad**; el diagnóstico solo para las rutas **RCV y materna/prenatal**; cada registro cuenta en todos los programas que le apliquen, sin finalidad, sin valor único ni quitar duplicados. Al final, los códigos de PyM que reportan y la matriz no trae | Programas 3280 |
| MD, MDC, MD-RCV | Solo los **medicamentos** (unidades), como la Evaluación Asistencial | Medicamentos |
| ASE, ASB, EB, CMP, PAI | Igual que la Evaluación Cápita Asistencial (mapa CUPS → tipo de servicio; medicamentos y otros servicios por cantidad, sin quitar repetidos) | Tipos de servicio |
| DNT (o un tipo con catálogo cargado) | Catálogo de CUPS y diagnósticos por grupo | Grupos del catálogo |
| PGP | Todos los códigos de sus RIPS (servicios de especialidad), igual que TODOS | Igual que TODOS |
| TODOS | Todos los códigos de todos los RIPS de la EPS, clasificados solo con las matrices (Evaluación Asistencial: asistencias, especialidades, complementarias, PAI…; matriz 3280; catálogos cargados) | Tipo de servicio, área 3280, catálogo y, aparte, «CUPS SIN CLASIFICAR» (nombre oficial de SISPRO) |

Solo se muestran las actividades con registros (no salen filas vacías); con «Contar en todos los
pacientes» aparecen también las que solo tienen registros fuera del grupo.
**Curso de vida y oportunidad**: el Excel trae la hoja «Curso de vida CUPS»: por contrato, curso de vida y
CUPS (solo códigos CUPS), las veces y la oportunidad = días entre la atención y la radicación de la factura en
el SIE (promedio, mínimo, máximo). La edad es la del usuario a la fecha de cada atención.
**Modalidad de realización** (PMS, RCV, asistenciales, TODOS y PGP): debajo de cada actividad, en gris, cuántas veces se hizo en
cada modalidad (Intramural, Extramural unidad móvil, domiciliaria, jornada de salud, Telemedicina…); el
selector «Todas las modalidades» deja ver una sola (solo consultas y procedimientos traen modalidad).
La primera vez de cada tipo se calcula en segundo plano (barra de avance); después abre al instante.
Usa el buscador para encontrar un CUPS o una actividad. ⬇ Excel: una fila por contrato y CUPS/actividad.

**Cargar el catálogo** (administrador): «⬆ Cargar CUPS y diagnósticos» → tipo de contrato y
**📄 Cargar desde Excel** (el archivo con las columnas ACTIVIDAD · DESCRIPCIÓN DEL CUPS · CUPS y, en la
misma hoja o en otra, CIE-10 · GRUPO), o pegar desde Excel: actividades (GRUPO · DESCRIPCIÓN · CUPS; el grupo puede estar en una celda combinada;
varios CUPS en una celda separados por coma o punto y coma) y diagnósticos (CIE-10 · GRUPO, con el
mismo nombre de grupo). Reemplaza el catálogo anterior de ese tipo.

### Liquidación LMA (permiso «Ver y descargar liquidación LMA»)
Lo que el SIE liquidó a cada contrato, cápita o PGP, mes a mes, sacado de **Gestión de Sistema Financiero →
Ordenes de Pago → Prefactura** (Excel del ícono de la impresora). Usa los filtros de arriba (año, régimen,
modalidad, tipo, municipio, buscador y meses). Las prefacturas PGP («LIQUIDACION PGP <MES> 2026 …») no traen
afiliados y se liquidan por anticipado (pago prospectivo), así que pueden tener meses que aún no se radican.

- **Regla: siempre la última.** Por contrato, mes y régimen vale la prefactura de número más alto que trae
  ese contrato, aunque se haya hecho meses después (un ajuste de marzo hecho en julio reemplaza a marzo) o
  diga «PRUEBA». Los valores son los del Excel del SIE, sin recalcular.
- **Orden de las columnas de concepto** (detalle y ⬇ Excel): lo que tenga curso de vida empieza por **PRIMERA
  INFANCIA**, con los seis cursos de vida en su orden (PRIMERA INFANCIA, INFANCIA, ADOLESCENTES, JOVENES, ADULTOS,
  ADULTO MAYOR); los que no tienen valor salen en 0 en el Excel y con «—» en el detalle. Después, los demás conceptos
  en el orden del Excel del SIE. Los contratos sin curso de vida (ASE, ASB, EB, DNT, PAI…) traen solo sus conceptos
  con valor. Una prefactura nueva de otro contrato con otro orden no cambia el orden.
- **Mes de cada prefactura**: el que nombra su descripción, aunque las fechas digan otro (hay prefacturas que
  dicen ABRIL con fechas de marzo). Si la descripción nombra el mes de las fechas pero con otro año
  («ENERO 2025» con fechas de enero 2026), el año es el de las fechas. Las dos salen en «Revisar» con su aviso.
- **Liquidación por mes**: valor y afiliados por régimen (RS / RC) y la prefactura usada. «↻» = hubo
  liquidaciones anteriores de ese mes. Clic en un valor: detalle por concepto (curso de vida, ruta o
  servicio) y las liquidaciones anteriores con su diferencia. Algunos contratos traen solo el TOTAL.
- **Prefacturas**: las prefacturas de los contratos filtrados, cuáles se usan y cuáles quedaron reemplazadas.
- **Revisar**: contratos sin liquidación, avisos de la última actualización y prefacturas con mes o
  régimen dudosos o que ya no salen en el SIE.
- **⬇ Excel (Subsidiado y Contributivo)**: una hoja por régimen, una fila por contrato y mes con las columnas
  del Excel del SIE y el total al final.
- **Descargas por contrato** (como los RIPS): **XLS** en cada celda = la liquidación de ese mes y régimen
  (con las anteriores de ese mes en otra hoja); **⬇ Consolidado** bajo el contrato = todos los meses elegidos
  en un solo Excel (hoja Subsidiado y hoja Contributivo). En el detalle también está **⬇ Original del SIE**:
  el Excel de la prefactura tal como lo baja la impresora (trae todos sus contratos).
- **🔄 Actualizar desde el SIE** (permiso «Lanzar consultas al SIE»): todos los contratos o los filtrados;
  siempre los dos regímenes. Tarda unos 20 a 25 minutos con todos. También corre sola cada 12 horas, después de
  la consulta programada de radicación. **Si sale error, se reintenta sola** (primero dentro de la misma corrida
  y luego en cola: 5, 10, 20, 30 min y cada hora); en «Actualizaciones recientes» se ve a qué hora correrá. Si el
  SIE no responde, corre sola apenas vuelve (se revisa cada 5 min), igual que la consulta de radicación.

### Servidor (solo administradores)
Memoria, disco, CPU, servicios, cola de consultas, almacenamiento y **Seguridad** (intentos sin
permiso, bloqueos, estado del correo de alertas).

## Bot por línea de comandos

```bash
cd bot
.venv/bin/python sie_bot.py septiembre                  # un mes
.venv/bin/python sie_bot.py agosto septiembre --anio 2026
.venv/bin/python sie_bot.py septiembre --solo PMS-XXXXX-2026-NN   # prueba con 1 contrato
.venv/bin/python sie_bot.py --todos                     # sin filtro de mes
```

| Opción | Qué hace |
|---|---|
| `--regimen RS,RC` | Regímenes a consultar (por defecto los dos) |
| `--tipo Capita` | Tipo Contrato (elige la opción que contiene "Capita", p. ej. "Capita RS") |
| `--contratos RUTA` | Excel o .txt de contratos (por defecto `SIE_CONTRATOS` del `.env`) |
| `--solo C1 C2` | Consultar solo esos contratos |
| `--incluir-fuera-vigencia` | Consulta también contratos que no estaban vigentes en el mes |
| `--sin-soportes` | No descarga soportes (no recomendado; el tablero ya no lo ofrece) |
| `--por-recepcion` | Filtra por Fecha Recepción aunque se descarguen soportes |
| `--oculto` | Navegador sin ventana |
| `--no-publicar` | No sube nada al dashboard |

## Otrosí (contratos 2026 hasta febrero de 2027)
Los contratos 2026 terminan el 31-dic-2026, pero por otrosí se radican hasta **febrero de 2027** (última fecha
de radicación). Vale para **cápita y PGP** y para todos los que terminan en diciembre, **sin importar el mes en que
empezaron** (marzo, mayo, agosto…; los PGP en enero, febrero o agosto). En el año 2026 del tablero, después de
diciembre salen **«Enero (otro sí)»** y **«Febrero (otro sí)»**; la consulta automática los sigue consultando y en
«Consultar en el SIE» se pueden marcar. En el Tablero (meses de atención), en la cápita las atenciones de diciembre
llegan con la radicación de enero y «Enero (otro sí)» con la de febrero; en el PGP cada factura trae su mismo mes,
así que «Enero (otro sí)» y «Febrero (otro sí)» llegan con sus facturas de enero y febrero. En el Reporte esos meses
van al mismo tope mensual del contrato (valor ÷ meses de su vigencia, contados desde su inicio). Se cambia en
`bot/otrosi.json` (p. ej. `{"2026": "2027-03"}` si el otrosí se alarga a marzo) y se despliega.

## Modalidad PGP
Los contratos **PGP** (Pago Global Prospectivo, número `PGP-…`) se manejan junto a los de cápita. En el SIE salen
con el mismo filtro «Capita RS/RC» y la consulta automática los trae con los demás.

- **El mes es otro**: cada factura PGP trae el RIPS de las atenciones de **ese mismo mes** (la de enero trae las de
  enero) y **no hay factura inicial en cero**. En la cápita la factura de cada mes trae las del mes anterior. La
  app lo tiene en cuenta en todo: Tablero (mes de atención), Reporte (mes de la factura), Frecuencia de uso y
  descargas de RIPS. El texto de cada pantalla y del Excel dice cuál regla aplica.
- **Plazos**: la factura PGP de un mes se radica desde el mes siguiente, igual que las atenciones de la cápita.
  La del mes en curso no sale como pendiente.
- **Tope mensual**: valor del contrato ÷ meses de vigencia, como en la cápita. El PGP es un valor fijo cada mes,
  así que el margen (±10 % por defecto) señala lo que se sale de ese valor.
- **Validación factura vs RIPS**: la factura PGP debe traer las atenciones de su mismo mes. Un RIPS en cero se
  marca para revisar.
- **Frecuencia de uso**: PGP cuenta todos los códigos de sus RIPS, como TODOS.
- **Liquidación LMA**: el SIE también liquida los PGP («LIQUIDACION PGP <MES> 2026 …»), sin afiliados y por
  anticipado. Vale la misma regla: siempre la última prefactura por contrato, mes y régimen.
- **Otrosí**: el mismo de la cápita, hasta febrero de 2027 (ver [Otrosí](#otrosí-contratos-2026-hasta-febrero-de-2027)):
  las facturas PGP de enero y febrero de 2027, con sus atenciones de esos meses, van con el contrato 2026.
- Valor del contrato: listado `CONTRATOS_PGP_2026`. Para agregar contratos ver `docs/SERVIDOR.md`.

## Cómo se decide el periodo (mes de cápita) — modelo VENCIDO

La cápita se radica vencida: **la radicación de cada mes trae el RIPS de las atenciones del
mes anterior** (la de abril trae las de marzo) y **la cápita del primer mes va con el RIPS en
cero**. Por eso:

- Mes de cápita = mes de las atenciones del soporte (ARCHIVO-CONSULTAS) **+ 1**.
- Soporte en cero (solo encabezado de factura) = **primer mes de vigencia** del contrato
  (fuente `INICIAL`); si ese mes ya está ocupado, el mes anterior al primer periodo confirmado,
  y si no, el siguiente libre (fuente `ESTIMADO`).
- **PGP**: mes de la factura = mes de las atenciones (sin + 1). Un soporte PGP en cero queda `ESTIMADO`, a revisar
  (ver [Modalidad PGP](#modalidad-pgp)).

### Detalle del cálculo de fechas

Se usa el mismo procedimiento que se hace a mano:

1. En cada fila de Consulta Recepción se descarga el **soporte RIPS** (el ícono de la
   hoja, al lado del ojo).
2. Dentro del archivo se buscan las fechas de la sección `ARCHIVO-CONSULTAS`
   (p. ej. `2026-04-21` → **abril 2026**).
3. Si hay fechas de varios meses, gana el mes con más registros y se marca como
   "varios meses".
4. Si no hay consultas, se usan las fechas de las otras secciones (nunca las de FACTURAS).
5. Sin fechas o con error en la descarga → hoja **"Revisar (sin periodo)"**.

Los soportes quedan en `bot/descargas/soportes/<contrato>/` y no se vuelven a descargar.

## Vigencia

Un contrato **no se consulta** para meses anteriores a su INICIO ni posteriores a su
FIN, según el Excel de contratos. Aparece como **FUERA DE VIGENCIA**, no como pendiente.

## Excel generado (`bot/descargas/`)

| Hoja | Contenido |
|---|---|
| Resumen | Contrato × mes: radicados, valor y estado |
| Detalle | Todos los registros del periodo, con fechas de atención |
| Novedades | Lo radicado o cambiado desde la corrida anterior |
| Pendientes | Contratos vigentes sin radicación |
| Revisar (sin periodo) | Soportes sin fecha o con error |

## Si algo falla

El bot guarda una captura y el HTML en `bot/logs/`. Con eso se ajustan los
selectores si el SIE cambia su pantalla.
