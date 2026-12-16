# Changelog

## 0.21.6 — 2026-12-16
- **Cuando el SIE se cae, la lista ya no se llena de errores** (reporte del usuario: «salió varias veces este
  error»). Una madrugada el servidor del SIE no respondió por varias horas: las consultas programadas fallaron con el
  mensaje técnico del navegador (`net::ERR_CONNECTION_TIMED_OUT`) y cada reintento salía como otra tarjeta de «Error».
  - El servidor distingue «el SIE no respondía» (no es un error de la app) y lo dice así, en español
    (`worker/caida_sie.py`).
  - Mientras un reintento espera porque el SIE no respondía, el servidor revisa cada 5 min si volvió (una sola
    petición a la página de ingreso, sin usuario ni clave) y, apenas vuelve, la consulta corre. Antes esperaba su hora
    (hasta 1 hora).
  - En «Consultas recientes» y «Actualizaciones recientes», la consulta y sus reintentos son una sola tarjeta: la más
    reciente, con cuántos intentos fallaron antes.
  - «Los filtrados arriba» sin filtro cuenta como «Todos»: si ya hay una igual en cola (p. ej. el reintento de la
    programada), se adelanta esa en vez de correr dos veces lo mismo.
  - Prueba: `test_caida_sie.py` (6).

## 0.21.5 — 2026-12-15
- **Liquidación LMA: todo lo que tenga curso de vida empieza por PRIMERA INFANCIA** (pedido del usuario). Los seis
  cursos de vida van siempre primero y en su orden (PRIMERA INFANCIA, INFANCIA, ADOLESCENTES, JOVENES, ADULTOS, ADULTO
  MAYOR), aunque el Excel del SIE de algunas prefacturas («… SIN PMS») empiece en JOVENES. En el ⬇ Excel, una hoja con
  algún curso de vida trae los seis (en 0 los que no tienen valor); en el detalle, con «—». Los contratos sin curso de
  vida (ASE, ASB, EB, DNT, PAI, RCV, MD) siguen con solo sus conceptos con valor. Valores sin cambios.
  - Prueba: `test_liquidacion_datos.py` (16).

## 0.21.4 — 2026-12-15
- **Liquidación LMA: las columnas de concepto vuelven al orden del Excel del SIE.** La app usaba un solo orden para
  todos los contratos, tomado de la prefactura más nueva. Una prefactura nueva de otro contrato que empieza en
  JOVENES le cambió el orden a todos: 887 celdas de 51 contratos salían con un orden distinto al de su Excel (p. ej.
  JOVENES antes que PRIMERA INFANCIA). Ahora el orden respeta el Excel de cada prefactura (si un Excel trae A antes
  que B, A va antes que B; si dos Excel no coinciden, manda lo que dicen más prefacturas). Las 2.672 celdas de 2026
  quedan en el orden de su Excel del SIE, y una prefactura nueva ya no reordena las demás.
  - Prueba: `test_liquidacion_datos.py` (15).

## 0.21.3 — 2026-12-12
- **Tablero: la cápita vuelve a empezar en marzo.** Desde que entraron los PGP (que empiezan en enero), la tabla de
  Atenciones por mes y los botones de meses sacaban enero y febrero para todos los contratos, aunque se filtrara
  solo cápita o un municipio sin PGP. Los datos no cambiaron: ninguna radicación de cápita cambió de mes. Ahora los
  meses salen de los contratos que dejan los filtros (cápita desde marzo, PGP desde enero, cada contrato desde su
  inicio). Con el filtro «Cápita», las cifras del Tablero son las mismas de antes de los PGP.
- **Atenciones fuera de la vigencia del contrato.** Si un RIPS trae atenciones de un mes en que el contrato no estaba
  vigente (p. ej. febrero en un contrato que empezó el 1 de marzo), esa celda sale en gris como «fuera de
  vigencia», con sus usuarios y descargas tal cual vienen del SIE. Ya no cuenta como mes con RIPS en el Tablero ni
  en la gráfica, y no entra al Unificado. La etiqueta «⬇ Unificado» dice los meses del contrato («Mar–Dic»).

## 0.21.2 — 2026-12-11
- **Liquidación LMA: año mal digitado en la descripción.** En el SIE, las primeras partes de la liquidación PGP de
  enero y febrero de 2026 dicen «ENERO 2025» y «FEBRERO 2025», pero sus fechas son de 2026 y solo traen contratos
  2026 (la tercera parte del mismo mes sí dice 2026). La app las ponía en 2025 y a 6 contratos PGP les faltaban
  enero y febrero. Ahora, si el mes de la descripción es el de las fechas y solo el año difiere, manda el año de
  las fechas, y la prefactura sale en «Revisar» con el aviso. Si el mes no coincide, sigue mandando la descripción.
  - Prueba: `test_liquidacion_datos.py` (14).

## 0.21.1 — 2026-12-11
- **Otrosí también para los PGP** (decisión del usuario): igual que la cápita, se radican hasta febrero de 2027,
  también los que empezaron después de enero. Antes no les llegaba porque su número termina en una sigla
  (`PGP-…-2026-05-SM`) y la vigencia se leía solo de números como `PMS-…-2026-30`; ahora la lee
  `modalidad.vigencia` para el bot (consulta de enero y febrero de 2027) y para la Liquidación LMA.
  - Tablero: en PGP cuentan las atenciones de enero y febrero de 2027 (llegan en sus facturas de esos meses); en la
    cápita, solo enero (su febrero llega con la cápita de marzo).
  - Reporte: esos dos meses van al mismo tope mensual de cada contrato, contado desde su propio inicio.
  - Con Modalidad = PGP, las atenciones de diciembre salían «Sin RIPS» en vez de «en plazo». Corregido.
  - Detalle del contrato: «N mes(es) sin factura» cuenta también los meses del otrosí. El valor ya los sumaba y el
    número no (cápita y PGP).
  - El ingreso dice «Radicación Cápita y PGP».
  - Pruebas: `test_pgp.py` (6), `test_liquidacion_datos.py` (13) y `test_otrosi.py` (2, con el venv del servidor).

## 0.21.0 — 2026-12-11
- **Modalidad PGP.** Entran los 10 contratos PGP 2026 (Pago Global Prospectivo) junto a los 144 de cápita. Los
  prestadores que ya existían (mismo NIT) conservan el nombre que ya tenían. En el SIE
  salen con «Capita RS/RC» (columna «Tipo Contrato» = PGP) y la consulta automática los trae con los demás.
  - Filtro **Modalidad** (Todas, Cápita, PGP): Tablero, Reporte, Frecuencia de uso, Liquidación LMA, consultas y
    descargas trabajan con esa modalidad. «Tipo» muestra solo sus tipos y los archivos llevan `_PGP` o `_Capita`.
  - **El mes de cada factura sigue su modalidad.** En PGP cada factura trae el RIPS de las atenciones de ese mismo
    mes y no hay factura inicial en cero; en la cápita trae las del mes anterior. El bot guarda el periodo con la
    regla de cada contrato (`bot/modalidad.py`) y corrige una sola vez lo PGP ya guardado con la regla de la
    cápita. Tablero, Reporte, Frecuencia de uso y descargas de RIPS por mes de atención usan la misma regla.
  - Reporte: tarjeta y hoja Excel **Por modalidad**. Textos, columna del mes y validación factura vs RIPS según la
    modalidad («mismo mes» en PGP). La factura PGP del mes en curso no sale como pendiente.
  - Frecuencia de uso: PGP cuenta todos los códigos de sus RIPS. TODOS sigue la modalidad elegida (toda la
    cápita, todos los PGP o toda la EPS).
  - El listado de contratos lo manda el servidor: un tablero abierto desde antes ya no borra contratos nuevos al
    lanzar una consulta.
  - Un número del listado no era el del SIE (`-4-` en vez de `-04-`): queda con el número del SIE.
  - El otrosí (hasta febrero de 2027) no se aplica a los PGP.
  - Pruebas: `bot/tests/test_pgp.py` (5) y `bot/tests/test_pgp_bot.py` (3, con el venv del servidor).

## 0.20.0 — 2026-12-03
- **El TXT que entrega la app ya no trae líneas corridas, y un botón nuevo baja el original del SIE.** El SIE no
  protege las comas del nombre del medicamento u otro servicio ni las del n.º de autorización de la consulta, y
  esas filas llegan con campos de más (ver 0.19.1). Ahora el **TXT** que sale de la app (tablero por mes, unificado
  y `/api/rips-ext` de las apps conectadas, como la Evaluación Asistencial) cambia por **punto** la coma de ese
  texto («NAPROXENO 2,5% 80 ml» → «NAPROXENO 2.5% 80 ml»; «POLIMIXINA B, NEOMICINA…» → «POLIMIXINA B. NEOMICINA…»),
  y cada campo queda en su posición. Todo lo demás sale byte por byte igual: códigos, cantidades, fechas,
  documentos, valores, codificación y saltos de línea. Si una fila arreglada no cuadra (fecha que no es fecha,
  número que no es número o tipo de documento que no son letras), se entrega como vino.
  - Verificado en los 2.422 soportes guardados: 2.178 salen idénticos (no tienen líneas corridas) y 244 traen filas
    arregladas (7.375 de medicamentos, 915 de otros servicios y 1 consulta). Ninguna queda corrida ni sin arreglar.
    Solo cambian comas por punto, y la lectura (JSON 2275) de todos los demás campos es idéntica.
  - Botón **SIE**, al lado de TXT y JSON y también en el unificado: el TXT original del SIE, idéntico byte por
    byte (`formato=sie`, nombre con `_original_SIE`). Los archivos guardados no se tocan. El JSON no cambia: ahí el
    nombre conserva su coma.
  - Pruebas en `bot/tests/test_rips_corridas.py` (de 5 a 10).

## 0.19.1 — 2026-12-03
- **Líneas «corridas» en medicamentos y otros servicios: así vienen del SIE; ahora se leen bien en todos los
  módulos.** El plano RIPS del SIE separa los campos con comas y no protege las comas del nombre del medicamento u
  otro servicio («NAPROXENO 2,5% 80 ml», «POLIMIXINA B, NEOMICINA, BETAMETASONA, LIDOCAINA»): esas filas traen
  campos de más y, abiertas en Excel, se ven corridas (7.373 de 804.254 líneas de medicamentos en 35 contratos;
  915 de 704.702 de otros servicios en 9). La descarga en TXT sigue idéntica al SIE.
  - Frecuencia de uso, motores **asistencial** y **solo medicamentos** (ASE, ASB, EB, CMP, PAI, MD, MDC, MD-RCV):
    leían por posición y en esas filas tomaban la cantidad de otra columna (p. ej. 173 unidades de naproxeno en
    vez de 1) y cortaban el nombre. Corregido: asistencial 3.529.696 → 3.192.263 unidades de medicamentos (16
    contratos; ASB-20570-2026-03 pasa de 189.163 a 13.867); solo medicamentos 16.323.031 → 15.685.916. Por las
    comas, otros servicios y la matriz 3280 no cambian hoy (el arreglo también deja el nombre completo).
  - Frecuencia de uso, motor **asistencial**: una fila con fecha y una «M» o «F» suelta en el nombre («CONSEJERIA
    EN LACTANCIA M», «SONDA FOLEY N.12 X UNDSONDA F») se tomaba como el comienzo de los usuarios y se saltaba el
    resto de la sección (lógica copiada de la Evaluación Asistencial, pensada para archivos sin encabezados). En el
    plano del SIE cada sección trae su encabezado y ya no se salta nada: se recuperan 6.912 registros en 6
    contratos ASB/ASE (4.571 de otros servicios, 2.310 de enfermería, 22 de laboratorio, 5 de urgencias y 4 de
    hospitalización).
  - Una consulta con coma en el número de autorización («+M,G», PMS-20001-2026-7) se leía con código «G»; ahora
    890201 en el JSON, TODOS, curso de vida y 3280.
  - El JSON 2275, TODOS, catálogo (DNT) y curso de vida ya unían bien el nombre (verificado en todas las líneas).
  - Pruebas en `bot/tests/test_rips_corridas.py`. La frecuencia de uso se recalcula sola (nuevas versiones de caché).

## 0.19.0 — 2026-12-01
- **Otrosí de los contratos 2026: se consultan y radican hasta febrero de 2027** (última fecha de radicación).
  Se configura en `bot/otrosi.json` (`{"2026": "2027-02"}`); aplica a los contratos 2026 que terminan el 31-dic.
  - La consulta automática de enero y febrero de 2027 **sigue consultando los contratos 2026** (antes los habría
    tomado como fuera de vigencia y no los habría buscado en el SIE).
  - En el año 2026, todos los módulos muestran después de diciembre **«Enero (otro sí)»** y **«Febrero (otro
    sí)»** (meses de cápita/radicación; en el Tablero, por mes de atención: diciembre llega con la radicación de
    enero y «Enero (otro sí)» con la de febrero). Durante el otrosí el tablero abre en 2026.
  - «Consultar en el SIE» deja marcar «Ene (otro sí)» y «Feb (otro sí)» (se envían como consulta de 2027).
  - Reporte: esos meses van al mismo tope mensual del contrato; el saldo del contrato suma el otrosí (meses ×
    tope) sin cambiar el valor del Excel. Descargas de RIPS, unificado, Frecuencia de uso y Liquidación LMA
    entienden los meses del otrosí.
- Liquidación LMA: una actualización completa solo da por anuladas las prefacturas de los años que vio (con el
  otrosí, una corrida de 2027 no apaga las de 2026).

## 0.18.3 — 2026-12-01
- La barra de arriba de las tablas anchas ahora **se ve siempre**: la dibuja la página (en Mac el sistema
  escondía la barra hasta que uno se desplazaba). Tiene **flechas ‹ ›** que corren la tabla casi un ancho de
  pantalla, un control para **arrastrar**, clic en la pista para ir a ese punto y rueda/trackpad sobre ella.
  Sigue fija arriba de la pantalla mientras se recorre la tabla, en todos los módulos. La barra de abajo
  también se ve siempre en Chrome, Brave, Edge y Safari.

## 0.18.2 — 2026-12-01
- **Barra para desplazarse a la derecha también ARRIBA de cada tabla ancha**, en todos los módulos (Tablero,
  Reporte, Frecuencia de uso, Liquidación LMA, Servidor y las ventanas de detalle). Se mueve junto con la de
  abajo y queda fija en la parte de arriba de la pantalla mientras se recorre la tabla; solo aparece cuando la
  tabla no cabe. Las dos barras se ven siempre (también en Mac).

## 0.18.1 — 2026-11-27
- El permiso de la liquidación ahora es **«Ver y descargar liquidación LMA»**: con él se ven la pestaña y se
  bajan **todos sus Excel** (general Subsidiado/Contributivo, XLS de cada mes, consolidado por contrato y el
  original del SIE) sin necesitar «Descargar reportes». El rol «Liquidación LMA (ver y descargar)» queda solo
  con ese permiso.

## 0.18.0 — 2026-11-27
- **Permiso propio para la Liquidación LMA: «Ver liquidación LMA»** (Usuarios y permisos). Se puede marcar a
  cualquier usuario, sea cual sea su rol (antes la pestaña iba con «Ver reporte»). Sus Excel piden además
  «Descargar reportes»; «Actualizar desde el SIE» sigue pidiendo «Lanzar consultas al SIE».
- Roles: Analista y Reporte (ver y descargar) lo traen marcado; rol nuevo **«Liquidación LMA (ver y
  descargar)»**. El administrador tiene todos.
- Nadie pierde acceso: a los usuarios que ya veían la pestaña (los que tenían «Ver reporte») se les marcó el
  permiso nuevo al instalar esta versión.

## 0.17.3 — 2026-11-27
- Liquidación LMA, «Última actualización desde el SIE»: si la última fue **parcial** (los filtrados o un
  reintento de algunos contratos) se muestra también la **última completa**, y los avisos de esa completa
  siguen en «Revisar».
- Reintento de la programada que cortó el reinicio del servidor: 144/144 contratos, 272 prefacturas, 0 errores;
  2.445 valores idénticos al Excel del SIE y todos de la última prefactura.

## 0.17.2 — 2026-11-27
- **Si sale error, reintenta** (regla del usuario), en la liquidación LMA y en las consultas:
  - Si el servicio del servidor se reinicia en medio de una corrida (p. ej. la actualización automática del
    sistema, que la madrugada del 27-nov cortó la liquidación programada en el contrato 10), la corrida se marca
    con error y **se vuelve a poner en cola sola** (5, 10, 20, 30 min y luego cada hora; máximo 10 intentos).
  - El bot de liquidación hace una **segunda pasada** dentro de la misma corrida con los contratos que fallaron y
    las prefacturas que no se pudieron bajar; si aún quedan errores, termina con error y el reintento automático
    va **solo con los contratos que faltaron**.
- Régimen de la prefactura **tolerante a errores de digitación del SIE** («CONTRIBBUTIVO», «CONTRIBUTIBO»,
  «SUBSIDADO»…). Si la descripción no dice el régimen (p. ej. «PRUEBA MARZO PMS-20001-2026-7 …»), se **deduce por
  los afiliados** de sus contratos comparados con las prefacturas del mismo mes que sí lo dicen, y queda el aviso
  en «Revisar». Antes esas prefacturas quedaban por fuera (hoy no cambiaban ningún valor: todas tenían una
  posterior).
- Verificación de la primera corrida completa: 2.445 valores contrato-mes-régimen idénticos al Excel del SIE y
  todos tomados de la última prefactura.

## 0.17.1 — 2026-11-26
- Liquidación LMA: **descargas como las de los RIPS**.
  - **Individual**: en cada celda (contrato, mes y régimen) un enlace **XLS** con esa liquidación en el formato
    del Excel del SIE; si ese mes tuvo liquidaciones anteriores, van en una segunda hoja con la diferencia.
  - **Consolidado** del contrato (como el «Unificado» de RIPS): bajo cada contrato «⬇ Consolidado Mar–Nov · XLS»,
    un solo Excel con todos los meses elegidos, hoja Subsidiado y hoja Contributivo, total al final.
  - En el detalle (clic en un valor): «⬇ Excel de este mes», «⬇ Consolidado del contrato» y «⬇ Original del SIE»
    (el Excel de la prefactura tal como lo baja la impresora). Worker `GET /liquidacion/prefactura/{n}`,
    Vercel `/api/liquidacion?prefactura=n` (permiso «Descargar reportes»).
- Aviso «Actualización desde el SIE en curso» mientras corre el bot (los valores se van completando y la
  pestaña se recarga cada minuto y al terminar). Gráfica con etiquetas cortas (cabe en el celular).

## 0.17.0 — 2026-11-26
- **Nueva pestaña «💵 Liquidación LMA»** (al lado de Frecuencia de uso, permiso «Ver reporte»), con el
  estilo del Tablero: indicadores, valor liquidado por mes, última actualización, tarjeta «🔄 Actualizar
  desde el SIE» (los dos regímenes siempre marcados) y pestañas Liquidación por mes · Prefacturas · Revisar.
- **Bot nuevo `bot/liquidacion.py`**: entra al SIE → Gestión de Sistema Financiero → Ordenes de Pago →
  **Prefactura**, busca cada contrato del listado, recorre todas las páginas y descarga cada prefactura con el
  **ícono de la impresora** (Excel «estadistica.xlsx»: una fila por contrato con TOTAL, AFILIADOS y el valor
  por curso de vida, ruta o servicio). Solo consulta y descarga: no cambia nada en el SIE.
- **Siempre la última**: por contrato, mes y régimen vale la prefactura de número más alto que trae ese
  contrato, aunque sea un ajuste hecho meses después (p. ej. marzo reliquidado en julio) o una «PRUEBA».
  Cada Excel descargado actualiza **todos** los contratos que trae (hay liquidaciones múltiples: partes,
  reliquidaciones, liquidaciones de un solo contrato). Las anteriores quedan como historial (↻ en la celda).
- **Valores tal cual del Excel del SIE** (sin recalcular ni redondear). Mes: el nombre del mes de la
  descripción (las fechas a veces están mal); régimen: SUBSIDIADO → RS, CONTRIBUTIVO → RC.
- Control en cada corrida: TOTAL = suma de los conceptos (cuando el Excel trae detalle) y cada prefactura
  trae los contratos con que se encontró; lo que no cuadre queda en «Revisar». Una prefactura que ya no sale
  en el SIE (anulada o reversada) deja de contarse tras una corrida completa.
- **Excel con una hoja «Subsidiado» y otra «Contributivo»**: una fila por contrato y mes con las columnas del
  Excel del SIE (NIT, IPS, contrato, TOTAL, AFILIADOS y conceptos) más departamento, mes y prefactura usada;
  total al final en negrilla.
- Corre en la **misma cola** de las consultas (una sesión del SIE a la vez): **cada 12 horas** después de la
  consulta programada (12 m y 12 a. m.) y a mano con «▶ Actualizar desde el SIE» (permiso «Lanzar consultas
  al SIE»; todos los contratos o los filtrados). Datos aparte en `bot/worker_datos/liquidacion.db` (no toca
  la radicación). Worker: `GET /liquidacion`, `POST /liquidacion/actualizar`, `GET /consultas?tipo=liquidacion`;
  Vercel: `/api/liquidacion` (sin funciones nuevas).

## 0.16.1 — 2026-11-26
- Hoja «Curso de vida CUPS» **solo con códigos CUPS**: fuera códigos que no son CUPS («0», «000», «00016»…),
  códigos propios (DI, PYM, I1, PM…), los que la tabla CUPS de SISPRO dice que no existen y los medicamentos.
  Un código cuenta como CUPS si tiene 6 caracteres y es numérico o está en la tabla oficial de SISPRO o en las
  matrices.
- Se quita la hoja de resumen «Curso de vida» (repetía lo de «Curso de vida CUPS»).

## 0.16.0 — 2026-11-26
- **Excel de frecuencia: hojas «Curso de vida» y «Curso de vida CUPS»** (todas las categorías, también DNT,
  medicamentos y TODOS). Cada registro del RIPS va al curso de vida del usuario según su edad a la fecha de
  esa atención (fecha de nacimiento del RIPS): primera infancia 0-5, infancia 6-11, adolescencia 12-17,
  juventud 18-28, adultez 29-59, vejez 60+ (y «sin edad»).
  - «Curso de vida»: por contrato y curso de vida, usuarios atendidos, **cantidad de CUPS distintos**, veces,
    medicamentos (registros) y **oportunidad**: días entre la atención y la radicación de su factura en el
    SIE (promedio, mínimo, máximo).
  - «Curso de vida CUPS»: el detalle por CUPS con su descripción, veces y oportunidad.
- Servidor: motor «cv» (worker/motores.py: resumen_cv, en caché por RIPS y contrato), endpoint
  `GET /frecuencia/cursos` (Vercel: `/api/frecuencia-cursos`), precálculo con los demás.

## 0.15.0 — 2026-11-25
- **Modalidad en todas las categorías de la frecuencia de uso**, también **DNT** (catálogo): marca gris por
  CUPS y selector de modalidad. Medicamentos (MD, MDC, MD-RCV) no traen modalidad en el RIPS: van en «Sin
  modalidad».
- **Excel con una columna de veces por cada modalidad** (Intramural, Extramural unidad móvil, domiciliaria,
  jornada de salud, Telemedicina…), «Sin modalidad (medicamentos y otros servicios)» y al final el **total**;
  una fila por contrato y actividad (antes, una fila por modalidad). Con una sola modalidad elegida: columna
  «Modalidad» y sus veces. DNT conserva sus columnas de niños y %.

## 0.14.8 — 2026-11-24
- **Unificado con el formato exacto del SIE.** El título «****USUARIOS****|» de cada mes quedaba en medio
  de los usuarios (uno por mes unido). Ahora cada sección lleva marcador, línea en blanco y título una sola
  vez, y después todos los registros de todos los meses en orden. Un solo mes «unificado» es idéntico byte
  por byte al archivo del SIE; verificado en todos los contratos.

## 0.14.7 — 2026-11-24
- **RIPS unificado (consolidado) con todo, igual al SIE.** Antes quitaba los usuarios repetidos entre meses
  (y dentro de un mes), así que sus usuarios no daban la suma de los meses (KANKUAMA abr–jun RS: 6.364 en vez
  de 9.830). Ahora trae TODAS las líneas de cada mes tal cual el SIE: usuarios 9.830, consultas 10.183,
  procedimientos 27.125, medicamentos 2.305, otros servicios 7.486 y 3 facturas = suma de abril, mayo y junio
  (verificado línea por línea contra los planos bajados del SIE). El JSON unificado agrupa por factura.

## 0.14.6 — 2026-11-24
- **Usuarios del RIPS idénticos al SIE.** El lector contaba como usuario la línea de título
  «****USUARIOS****|» que el SIE pone al inicio de la sección: todos los meses salían con 1 usuario de más
  (KANKUAMA abril 3.802 → 3.801). Ahora se saltan los títulos de sección; usuarios = registros del archivo
  de usuarios del SIE, sin quitar repetidos (igual al SIE). Verificado con los planos bajados del SIE el
  24-nov (md5 idénticos a los del servidor): usuarios 5.974 / 3.801 / 3.342 / 2.687 / 2.781 y servicios
  24.153 / 17.512 / 15.405 / 14.182 / 15.476 (marzo–julio RS). Se recalcularon los usuarios de todas las
  radicaciones guardadas.

## 0.14.5 — 2026-11-24
- **Último cargue = número de recepción RIPS más alto** (orden real de carga en el SIE). La «Fecha Recepción»
  puede quedar vieja: al volver a cargar el RIPS de una factura ya radicada, el SIE le deja la fecha original
  (KANKUAMA: recepción 608497 cargada en noviembre con fecha 19 oct, misma factura FCKS567).
- Pantalla de RIPS: **fecha del último cargue** (la de recepción o, si el bot vio el cargue después, la
  fecha en que lo detectó), marca **«↻ dd/mm»** cuando el mes se volvió a cargar (la ayuda dice qué cargue
  reemplazó, sus usuarios y cuándo dejó de estar radicado) y **«✕ Anulado · sin nuevo cargue»** cuando el
  RIPS del mes se anuló en el SIE y aún no lo vuelven a cargar (en vez de «Sin RIPS»).
- El bot envía al tablero, de los cargues que quedaron NO VIGENTE, el año, la fuente, la factura, usuarios y
  servicios.

## 0.14.4 — 2026-11-24
- **RIPS: siempre el último cargue.** Si un prestador vuelve a cargar el RIPS del mismo mes y régimen, el
  bot (12:00 m y 12:00 a. m.) ya baja la radicación nueva y marca la anterior «NO VIGENTE» cuando el SIE la
  quita (verificado: KANKUAMA PMS-20001-2026-8 re-radicó abril–julio RS el 10–11 nov). Nuevo: cuando el SIE
  deja **las dos radicaciones vigentes**, la pantalla de RIPS, la descarga TXT/JSON (mes y unificado) y la
  frecuencia de uso usan **solo la última** (fecha de recepción más reciente; si empatan, la recepción mayor).
  Hoy aplica a PMS-44078-2026-48 (cápita abril RC: 477209 reemplaza 475952) y PMS-44560-2026-59 (cápita julio
  RS: 474852 reemplaza 472815). En la celda, la ayuda dice qué cargue reemplazó. Los valores radicados del
  reporte no cambian (siguen lo que el SIE tiene radicado; los posibles duplicados se marcan aparte).

## 0.14.3 — 2026-11-24
- Frecuencia de uso: el **periodo** del Excel (fila «Periodo», nombre del archivo) y de la pantalla es el de
  los meses de atención que **sí tienen RIPS radicados**, no «todos los meses»: p. ej. «marzo a septiembre de
  2026 (meses de atención con RIPS radicados)»; si hay huecos, «marzo a mayo y julio de 2026». El servidor
  devuelve `meses_datos` en `/frecuencia`.

## 0.14.2 — 2026-11-24
- Excel de frecuencia **solo con la cantidad de actividades** (frecuencia de uso): se quitan «Pacientes con
  este servicio» / «Pacientes del programa» (base del %), «Pacientes que lo recibieron» y el %, que no se
  entendían. Queda: ubicación · contrato · prestador · modalidad · programa o tipo de servicio · actividad ·
  CUPS · **Veces** (Unidades en medicamentos). La fila «Cómo leer» del encabezado lo explica. DNT no cambia.

## 0.14.1 — 2026-11-24
- **Excel de frecuencia con la modalidad en cada fila**: con «Todas las modalidades», cada actividad de cada
  contrato sale en una fila por modalidad (Intramural, Extramural jornada de salud, unidad móvil,
  domiciliaria, Telemedicina…) con sus veces, pacientes y %; lo que el RIPS no trae con modalidad
  (medicamentos y otros servicios) va en la fila «Sin modalidad (medicamentos y otros servicios)». La suma
  de las filas da el total de la pantalla (PMS: 3.080.197).
- Columna más clara: «Pacientes con este servicio» ahora es **«Pacientes atendidos en el tipo de
  servicio»** (pacientes distintos con cualquier servicio de ese tipo: la base del %, por eso se repite en
  los códigos del mismo tipo); en 3280, «Pacientes del programa». El % lleva el mismo nombre de su base y
  el encabezado del Excel trae una fila «Cómo leer» que explica cada columna.

## 0.14.0 — 2026-11-24
- **Modalidad de realización** en la frecuencia de uso (PMS, RCV, asistenciales y TODOS), del campo
  `modalidadGrupoServicioTecSal` de consultas y procedimientos, siempre con su **descripción**:
  Intramural, Extramural unidad móvil, Extramural domiciliaria, Extramural jornada de salud,
  Telemedicina interactiva, no interactiva, telexperticia y telemonitoreo.
  - Debajo de cada actividad, en gris, cuántas veces se hizo en cada modalidad (total).
  - Selector «Todas las modalidades / …» para ver solo una; el Excel trae la columna «Modalidad» y el
    nombre del archivo la incluye. Medicamentos y otros servicios no traen modalidad en el RIPS.
- TODOS: el grupo aparte ahora se llama **«CUPS SIN CLASIFICAR · Consultas / Procedimientos / Otros
  servicios»** y sus nombres salen de la **tabla oficial CUPS de SISPRO** (CUPSRips, consultada el
  2026-11-24; `worker/config/cups_nombres_web.json`, 379 CUPS). Los 24 códigos que no existen en esa
  tabla (p. ej. 123456, 039145, 089020) dicen «Código que no existe en la tabla CUPS (SISPRO)».
  Los clasificados siguen con los nombres de las matrices.

## 0.13.3 — 2026-11-24
- **Frecuencia de uso TODOS (toda la EPS) clasificada solo con las matrices** (sin buscar afuera): cada
  código va a su **tipo de servicio de la Evaluación Asistencial** (asistencias, especialidades,
  complementarias —laboratorio, imágenes—, cada vacuna PAI, TAB, urgencias, hospitalización,
  medicamentos), si no a su **área de la matriz 3280** (cursos de vida, materna, RCV, demanda inducida
  y salud mental) y si no al **catálogo cargado** (DNT…), con el nombre que trae esa matriz. Lo que no
  está en ninguna queda **aparte**, al final: «FUERA DE LAS MATRICES · Consultas / Procedimientos /
  Otros servicios».
- Nombres sin hueco: «Sin nombre en las matrices», «Medicamento sin nombre en el RIPS» y los registros de
  urgencias y hospitalización con su nombre.

## 0.13.2 — 2026-11-24
- Frecuencia de uso asistencial (ASE, ASB, EB, CMP, PAI), medicamentos y TODOS: **las descripciones ya no
  salen en blanco**. El RIPS no trae el nombre de consultas ni procedimientos; ahora se toma del nuevo
  `worker/config/cups_nombres.json` (439 CUPS con su nombre oficial, sacados de los archivos de la EPS
  «VALORES POR SERVICIO Y CUPS» y «CAPITA DE RECUPERACION DE LA SALUD»; vacunas PAI y traslados por su
  tipo de servicio). Orden: nombre oficial del CUPS → nombre que trae el RIPS → descripción 3280 → «Sin
  nombre en el catálogo de CUPS». Ej.: 890101 «ATENCION (VISITA) DOMICILIARIA, POR MEDICINA GENERAL»,
  890401 «INTERCONSULTA POR MEDICINA GENERAL», 890301 «CONSULTA DE CONTROL O DE SEGUIMIENTO POR MEDICINA
  GENERAL». La matriz 3280 no cambia.

## 0.13.1 — 2026-11-24
- **Frecuencia de uso: que crucen todas las actividades.** La copia de la matriz 3280 traía CUPS que
  ningún prestador reporta (glicemia 903901/904332, colesterol 903902…, citología 910101…, 59
  actividades). Se corrigen en `worker/config/res3280_correcciones.json` con las fórmulas del Excel de
  la matriz y los códigos que sí vienen en los RIPS de la EPS (verificados con conteos: % embarazadas,
  % RCV, sexo y edad). La copia del evaluador no se toca. De 389 actividades por programa solo quedan
  sin registros en toda la EPS las de especialistas que no se reportan en cápita (cardiología,
  endocrinología, nefrología, oftalmología, ecocardiograma).
- Variantes de código unidas: `*PYM02RIA-37`, `PYM02R`, `PYM02RIAS`, `PYMRIA04` → PYMxxRIA (asesorías
  VIH, preservativos, mama, próstata); `*DI0001-1` → DI0001-1; `9062491` → 906249.
- **Demanda inducida completa**: cada curso de vida con sus 6 subcódigos (DI0001-1…6, …, DI0006-1…6) y
  el código sin subcódigo; DI0007, DI0008, DI0009 (incl. educación familiar DI0009-1) y DI00011 con
  todos los subcódigos que reportan. Salud mental con I11412 (estilos de vida saludable) y los PM
  (PM00011, PM00012, PM00013, PM0009). PyM con autoexamen de mama (PYM05RIA) y solicitud de mamografía
  (PYM07RIA); RCV con relación proteinuria/creatinuria (PYM00RIA).
- Grupo final **«OTROS CÓDIGOS DE PyM REPORTADOS (no están en la matriz 3280)»**: los DI/PM/PYM/I1 que
  vienen en los RIPS y no tienen actividad, para que no se pierda ninguno.
- **Agrupación (reglas del usuario: es frecuencia de uso, no evaluación)**: cursos de vida solo por
  **edad** (antes Z108 metía al paciente en jóvenes, adultez y vejez a la vez); el diagnóstico solo arma
  las rutas **RCV y materna/prenatal**; cada registro cuenta en todos los programas que le apliquen,
  **sin finalidad, sin valor único y sin quitar duplicados**. DM + HTA = pacientes con las dos. IVE
  (O04), parto (O60–O84, Z37, Z38, P) y posparto (Z39, O85–O92, Z38, P) por su propio diagnóstico, para
  que no repitan a todas las embarazadas.
- **Contratos de medicamentos (MD, MDC, MD-RCV): solo medicamentos**, en unidades.
- Medicamentos de la forma asistencial: se cuentan también los repetidos (mismo paciente, código y
  fecha).
- **Sin filas vacías**: en pantalla y en Excel solo salen las actividades con registros en lo que se
  está viendo (DNT sigue igual).
- El tipo «MD» ya no incluye los contratos «MD-RCV» (mismo tipo que en pantalla).

## 0.13.0 — 2026-11-24
- **Frecuencia de uso para todos los tipos de contrato** y opción **TODOS (toda la EPS)**. Cada tipo se
  cuenta como en su aplicación:
  - **PMS y RCV (incl. MD-RCV): matriz 3280**, versión sencilla pedida por el usuario: los 25 programas
    y 156 actividades de `res3280_cups.json` (copia del evaluador 3280); cada registro con un CUPS de la
    actividad (o el nombre del medicamento) cuenta en los pacientes del programa —curso de vida por edad a
    la última atención del mes y rutas por diagnóstico (embarazo, DM, HTA…)—, **sin finalidad ni valor
    único**. Opción «Contar en todos los pacientes».
  - **ASE, ASB, EB, MD, MDC, CMP, PAI: Evaluación Cápita Asistencial**: el mismo mapa CUPS → tipo de
    servicio (`asistencial_cups.json`, copia de la app) y las mismas reglas de lectura del TXT
    (medicamentos y otros servicios por cantidad, urgencias, traslados).
  - **DNT**: su catálogo de CUPS y diagnósticos (sin cambios).
  - **TODOS**: todos los códigos reportados en los RIPS de la EPS, por tipo de servicio o, si no está en
    el mapa, por el archivo RIPS.
- Cálculo **en segundo plano** (proceso aparte) con barra de avance; cada RIPS se resume una vez y cada
  contrato queda en caché (`worker_datos/frecuencia_cache/`). Al terminar cada consulta al SIE y al
  arrancar el worker se precalcula lo que cambió.
- Pantalla: selector con el tipo y su forma de contar, buscador de CUPS/actividad, columnas según el
  tipo (programa, tipo de servicio, archivo RIPS). Excel en formato lista para todos los tipos.
- Departamento también para contratos con prefijo doble (MD-RCV).

## 0.12.11 — 2026-11-24
- Excel de frecuencia de uso: vuelve el **bloque de datos del reporte arriba de cada hoja** (título,
  periodo, régimen, margen, plazo, corte de datos, generado por y fuente), como en la primera versión;
  la tabla empieza en la fila 10 con sus filtros y queda fija al desplazarse.

## 0.12.10 — 2026-11-24
- Excel de frecuencia de uso: solo filas de contratos (sin filas «TOTAL / TODOS LOS PRESTADORES»).
  Cada niño se cuenta dentro de su contrato, así que la suma de los contratos da el total
  (verificado: 55 de 55 CUPS y diagnósticos cuadran). En pantalla se mantiene la columna Total.

## 0.12.9 — 2026-11-24
- Excel de frecuencia de uso sin columnas repetidas: un solo juego de cifras (Veces, Niños que lo
  recibieron, % del grupo), el mismo de la pantalla; si está marcado «Contar en todos los pacientes»
  el Excel trae esas cifras (y lo dice en el nombre del archivo). Se quitaron «Veces (todos)» y
  «Pacientes (todos)», que repetían lo mismo en cada grupo. Columnas ordenadas: ubicación · contrato ·
  prestador · grupo · DX · niños en el grupo · actividad · CUPS · cifras.

## 0.12.8 — 2026-11-24
- Excel de frecuencia de uso simplificado: solo hojas **Frecuencia CUPS** y **Diagnósticos**; sin columna
  «Nivel» ni filas de municipio/departamento (se filtran por sus columnas); una fila por contrato y al
  final las filas del **TOTAL** en negrilla. Se quitaron las hojas Resumen e Info.

## 0.12.7 — 2026-11-24
- Excel de frecuencia de uso: **encabezado fijo** (la fila 1 queda visible al desplazarse), en negrilla
  con fondo azul y filtros; los nombres de los **prestadores** también en las filas de municipio,
  departamento y total. Se genera con ExcelJS (cdnjs, se carga solo al descargar).

## 0.12.6 — 2026-11-24
- Excel de frecuencia de uso rehecho en **formato lista**: una fila por contrato × CUPS (y por
  municipio, departamento y total, con la columna Nivel), columnas fijas (departamento, municipio,
  contrato, prestador, grupo, actividad, CUPS, DX, niños del grupo, veces, niños, % del grupo, veces y
  pacientes en todos), encabezado en la fila 1 con **filtros**. Hojas: Frecuencia CUPS, Diagnósticos,
  Resumen e Info (datos del reporte y cómo leerlo).

## 0.12.5 — 2026-11-24
- Frecuencia de uso: la columna **Total** pasa al final; cada columna de contrato muestra número de
  contrato, prestador, **municipio y departamento** (y la de municipio, su departamento). El Excel
  también deja el total al final y agrega municipio y departamento en la hoja Resumen.

## 0.12.4 — 2026-11-23
- Frecuencia de uso: si se busca un prestador o contrato, se muestra **solo su valor** (sin la columna
  del total de todos los contratos) y las tarjetas de arriba son de lo buscado; sin búsqueda se ve el
  total y la columna por departamento, municipio o contrato.

## 0.12.3 — 2026-11-20
- Frecuencia de uso más clara: columna **DX que corresponde** al lado de cada CUPS (diagnósticos de su
  grupo); cabecera de cada grupo con «niños en este grupo», sus diagnósticos y color por severidad
  (riesgo, moderada, severa); cada celda muestra veces, niños y **% del grupo** con barra; recuadro
  «Cómo leer»; columna total resaltada de forma uniforme. El Excel incluye la columna DX.

## 0.12.2 — 2026-11-20
- Frecuencia de uso: **cargar el catálogo desde un archivo Excel** (.xlsx/.xls/.csv) en «⬆ Cargar CUPS
  y diagnósticos». Se lee en el navegador: busca la fila de encabezado con ACTIVIDAD (o GRUPO) ·
  DESCRIPCIÓN DEL CUPS · CUPS (aunque haya títulos arriba o columnas de más), rellena los grupos de
  celdas combinadas y toma los diagnósticos (CIE-10 · GRUPO) de cualquier hoja. Llena los campos
  para revisarlos antes de guardar.

## 0.12.1 — 2026-11-20
- **Por grupo** (p. ej. riesgo de desnutrición, aguda moderada, aguda severa): el catálogo se pega con
  tres columnas GRUPO · DESCRIPCIÓN · CUPS (celdas combinadas de Excel se rellenan hacia abajo) y los
  diagnósticos con su grupo; cada CUPS de un grupo se cuenta en los pacientes con diagnóstico de ese
  grupo (la clasificación es por mes: si en un mes un paciente tiene varios grupos, queda en el más severo). Opción «Contar en
  todos los pacientes».

## 0.12.0 — 2026-11-20
- **Frecuencia de uso** (nueva pestaña, permiso «Ver reporte»): cuántas veces se reportó cada CUPS
  en los RIPS (consultas, procedimientos, medicamentos y otros servicios) y cuántos pacientes
  distintos, por **total del tipo de contrato** (p. ej. todos los DNT), **departamento**,
  **municipio** y **contrato**. - Tabla de **diagnósticos** (CIE-10, principal o relacionados) agrupados (riesgo, aguda moderada,
  aguda severa…): pacientes y atenciones.
- **Catálogo por tipo de contrato** (DNT, PMS, ASE…): el administrador pega desde Excel las
  columnas DESCRIPCIÓN · CUPS (varios CUPS por celda) y CIE-10 · GRUPO. Actividades sin código se
  listan aparte. Excel con hojas CUPS, Diagnósticos y Resumen.
- Usa los meses de atención y el régimen elegidos arriba; la búsqueda de prestador/contrato limita
  las columnas. Cada RIPS se lee una sola vez y queda en caché (`worker_datos/frecuencia_cache/`).
  Departamento = código DIVIPOLA del número de contrato (20 Cesar, 44 La Guajira, 47 Magdalena…).

## 0.11.0 — 2026-11-17
- **Descarga RIPS unificada**: al elegir varios meses (p. ej. Jul–Sep o Mar–Sep) aparece, debajo
  de cada contrato, «⬇ Unificado» con TXT y JSON por régimen. Un solo archivo con las
  atenciones de todos esos meses: cada sección (consultas, procedimientos, urgencias,
  medicamentos, otros servicios…) trae las líneas de todos los meses; usuarios sin repetir;
  todas las facturas. Mismo formato y codificación del SIE (unir un solo mes da el archivo
  original byte por byte). Solo descarga: los soportes guardados no se modifican.
  Más de 4 MB → se entrega en .zip. (`rips_json.unir_planos`, worker `/rips?meses=`.)
- **Reintentos automáticos**: si una consulta al SIE falla se vuelve a poner en cola sola
  (5, 10, 20, 30 min y luego cada hora; hasta 10 intentos); se omite si otra igual ya terminó
  bien. Correo de aviso si el SIE no deja iniciar sesión o si se agotan los intentos.
- **SIE lento**: páginas con 90 s de espera y 3 intentos; el clic en «Ingresar» ya no espera
  la navegación (causaba «Locator.click: Timeout 30000ms»); el ingreso se reintenta 3 veces.
  El error muestra el aviso del SIE (p. ej. «El usuario ingresado se encuentra inactivo»).
- **Régimen fijo**: las consultas siempre incluyen RS y RC (tablero y servidor).
- Atenciones por mes: el nombre del mes aparece dentro de cada celda; buscar un número de
  contrato exacto (o elegirlo en las sugerencias) muestra solo ese contrato.

## 0.10.0 — 2026-10-29
- **Datos y usuarios en el servidor**: Vercel Blob (plan Hobby) se suspendió por exceder la
  cuota de operaciones. Ahora el tablero lee los datos (`bot/descargas/dashboard.json`) y los
  usuarios (`bot/worker_datos/usuarios.json`) del worker del VPS; ya no se usa Blob.
- **Seguridad**: bloqueo de 15 min tras 5 claves erradas del mismo usuario o 10 desde la
  misma IP; registro de intentos sin permiso (clave errada, token inválido en la API o
  directo al servidor, permiso negado, admin desde IP nueva) en Servidor → Seguridad;
  alertas por correo (`deploy/configurar_alertas.py`); las sesiones se cierran al cambiar la
  clave, desactivar el usuario o cambiar sus permisos; cabeceras CSP, HSTS, nosniff,
  Referrer-Policy y Permissions-Policy.
- Lecturas tolerantes a fallas pasajeras (reintentos y última copia buena) en Vercel y en el
  tablero («Reconectando…» en vez de error).
- Roles nuevos: «Descarga RIPS (solo tablero)» y «Reporte (ver y descargar)».
- `api/rips-ext` (evaluador externo) entrega por defecto el RIPS por **mes de atención**
  (antes daba la cápita inicial en cero para el primer mes).
- Atenciones por mes: solo las columnas de los meses filtrados, contratos con RIPS primero y
  aviso corto cuando un mes elegido aún está en plazo.
- Se retiró el modo «rápido» (sin soportes): siempre se descargan los soportes RIPS.

## 0.9.0 — 2026-10-15
- **Resumen del reporte**: valor contratado, radicado (RS/RC), sin radicar vencido, radicado de
  más fuera del margen (facturas y contratos por régimen) y **saldo de los contratos** con
  «¿alcanza para los meses que faltan?»; barra con meses radicados, vencidos, en plazo y por
  venir. Saldo también por prestador, por contrato, en el detalle y en los Excel.
- Desviación por prestador/contrato: columnas ordenables (Desv. %, Desviación $, Ejecución),
  ranking, barra por %, filtro de % mínimo; la relación de contratos en Excel respeta el orden.
- Tablero por **mes de atención** (gráfica e indicadores coinciden con la tabla RIPS); meses en
  plazo muestran el % parcial recibido.
- Horas con zona horaria (sin duraciones negativas); el worker cierra siempre las conexiones
  SQLite (una fuga agotaba los 1024 archivos y dejaba el tablero con error).

## 0.8.1 — 2026-10-07
- **Validación factura (SIE) vs RIPS** en cada radicación: número de factura del RIPS, valor de
  la factura, fechas de las atenciones, usuarios y servicios; ✓ si las atenciones son del mes
  anterior a la cápita, ⚠ si son de otro mes, de varios meses o si el RIPS viene en cero fuera
  del primer mes. También en el Excel (columnas «Facturas vs RIPS» y «Validación»).
- `bot/completar_rips.py`: completa esos datos en el historial desde los soportes ya descargados.

## 0.8.0 — 2026-10-07
- **Modelo de cápita vencido**: mes de cápita = mes de las atenciones del RIPS + 1; el soporte
  en cero es la cápita del primer mes de vigencia (`INICIAL`). Migración única del historial.
- Detalle: valores y % encima de cada barra, explicación mes a mes, sin columna RIPS
  redundante; recepciones muestran el mes de las atenciones.

## 0.7.1 — 2026-10-07
- **Facturas duplicadas**: análisis de radicaciones vigentes con los soportes RIPS (mismo
  número de factura, mismo contrato+régimen+periodo, servicios idénticos ≥80 %), con usuarios
  en común, servicios idénticos y diferencia de valor; sección en el Reporte y Excel con el
  detalle de servicios repetidos. Corre en un proceso aparte (≈60 MB) y se precalcula al
  terminar cada consulta.

## 0.7.0 — 2026-10-07
- **Validación**: auditoría contra el SIE (todos los estados) — las facturas anuladas no se
  suman; si una radicación deja de figurar como Radicado se marca NO VIGENTE y se excluye.
- Alertas: posible factura duplicada (mismo mes y régimen, valores ±0,5 %), cifra atípica,
  fuera del margen y contratos que superan su valor total.
- Meses **en plazo** de radicación (configurable 1–3 meses) no cuentan como pendientes ni
  como esperado exigible.
- Reporte rediseñado (cabecera, parámetros, alertas, tablas) y detalle con gráfica mensual
  (RS/RC vs tope y franja del margen).
- **Descargas**: Excel del reporte (Resumen, Por prestador, Por contrato, Detalle mensual,
  Alertas, Sin radicar) y del detalle; impresión / PDF.
- **Monitoreo del servidor** (solo administradores): memoria, disco, CPU, servicios,
  cola de consultas, programación y almacenamiento de la app.

## 0.6.0 — 2026-10-06
- **Usuarios y roles**: pantalla de ingreso propia (sin la ventana del navegador), sesión
  firmada en cookie HttpOnly por 12 h. Usuario inicial `admin` (se pide cambiar la clave).
- Permisos por usuario: ver reporte, lanzar consultas al SIE, descargar RIPS, descargar
  reportes (Excel/CSV) y administrar usuarios; roles base Administrador, Analista,
  Auditor RIPS y Solo consulta. Se validan en el servidor (API) y se ocultan en la interfaz.
- Usuarios en Vercel Blob privado con clave cifrada (scrypt). Cambiar mi clave, crear,
  editar, desactivar, restablecer clave y eliminar usuarios.
- Reporte: desviación = radicado por encima del tope + margen aceptable (±5–20 %).

## 0.5.0 — 2026-10-06
- **Pestaña Reporte**:
  1. Prestadores con más periodos sin radicar (meses, contratos y valor esperado en riesgo).
  2. Valor contrato vs radicado: esperado = VALOR CONTRATO ÷ meses de vigencia × meses
     vigentes elegidos; desviación en $ y % de ejecución con barra (meta 100%),
     agrupable por prestador o contrato y ordenable. Exporta a CSV.
- Dashboard: varios meses a la vez (chips + Desde/Hasta), gráfica que sigue la selección
  con animación, pendientes agrupados por contrato, descarga RIPS separada por régimen.
- Consultas programadas a las 12:00 m y 12:00 a. m. (hora Colombia).

## 0.4.1 — 2026-10-06
- Reparación: 644 radicaciones tenían el mes por fecha de recepción (consulta rápida);
  se recalcularon desde los soportes (288 consultas RS+RC sin errores).
- **Periodo estimado (≈)**: 233 radicaciones reales tienen el soporte RIPS del SIE vacío
  (solo encabezado de factura). Se les asigna el mes siguiente al último periodo
  confirmado del mismo contrato y régimen; se reemplaza si luego llega un soporte con fechas.
- `--solo-publicar`: recalcula estimados y republica sin consultar el SIE.

## 0.4.0 — 2026-10-06
- **Descarga de RIPS por mes**: botones TXT (archivo plano original del SIE) y JSON
  (estructura Res. 2275: factura → usuarios → servicios) en cada mes radicado y en
  cada radicación. Si hay varias radicaciones, se entregan en un .zip.
- `bot/rips_json.py`: convertidor plano → JSON 2275 (consultas, procedimientos,
  urgencias, hospitalización, medicamentos y otros servicios), verificado contra
  soportes reales.
- **Régimen Subsidiado y Contributivo**: el bot consulta Capita RS y Capita RC en la
  misma sesión; filtro de régimen en el dashboard y elección de régimen al consultar.
- El periodo ya no puede tomar fechas de USUARIOS (fechas de nacimiento) como respaldo.

## 0.3.1 — 2026-10-06
- Corrección: el bot hacía clic en el buscador general de la barra superior
  (`cmdGeneralSearch`) en lugar del Buscar del formulario (`#cmdBuscar`), y leía
  los registros por defecto de 2022.
- El soporte RIPS se descarga con el botón "descargar el soporte de Rips" de cada fila.
- Probado en el VPS con ASB-20001-2026-36: 6 radicaciones; periodo de marzo de 2026
  según 1.546 consultas del soporte.

## 0.3.0 — 2026-10-06
- **100% web**: las consultas al SIE se lanzan desde el dashboard y corren en el VPS
  (`worker/app.py`, FastAPI + cola, una consulta a la vez) con avance en vivo,
  cancelar y descarga del Excel.
- API `/api/consultas` y `/api/excel` en Vercel (puente con token al worker).
- Usuarios con nombre (`DASHBOARD_USUARIOS`); cada consulta registra quién la lanzó.
- Dashboard: botón Buscar, mes "Todos" y sugerencias por prestador.
- Bot en modo servidor: lee los contratos en JSON, no pide nada por teclado y no usa
  funciones de macOS.
- Archivos de despliegue en `deploy/` y guía en `docs/SERVIDOR.md`.

## 0.2.0 — 2026-10-06
- Repositorio con control de cambios, documentación y despliegue en Vercel.
- Dashboard: cumplimiento por mes, matriz contrato × mes, pendientes, radicaciones,
  historial de corridas, exportación CSV, modo oscuro.
- API `/api/subir` (token) y `/api/datos`, con Vercel Blob privado y acceso con clave.
- Bot: lee el Excel CONTRATOS_CAPITADOS (prestador, NIT, municipio, vigencia).
- Bot: omite los meses fuera de vigencia del contrato.
- Bot: el historial guarda el periodo, las fechas de atención y la fuente.
- Bot: opciones `--solo`, `--incluir-fuera-vigencia` y `--no-publicar`.
- Corrección: la columna IPS ya no se confunde con "Recepción RIPS".

## 0.1.0 — 2026-10-06
- Bot Playwright: login, Consulta Recepción, filtros Cápita/Radicado por contrato.
- Periodo tomado del soporte RIPS (`ARCHIVO-CONSULTAS`).
- Excel con Resumen, Detalle, Novedades, Pendientes y Revisar.
- Historial SQLite y notificación de macOS.
