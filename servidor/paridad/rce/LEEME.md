# Paridad de la pantalla del RCE (bloque 2 de la etapa 4)

Una carpeta por familia (`2a/`, luego `2b/` …). En cada una:

- `escenarios/<nombre>.json`: guion con datos INVENTADOS (`@inventado.test`, `pid-inventado-…`). `_comun.json` es la
  base que heredan (`"hereda"`): `config`, `propiedades` y `tokens` se mezclan por clave, `siembra` se suma por hoja y
  los `pasos` de la base van primero.
- `grabaciones/<nombre>.json`: lo que respondió y guardó el código real de Diego (anota su commit).
- `diferencias.json`: diferencias deliberadas por escenario `{paso | "final", ruta, motivo, esperadoDjango}`.

Pasos: `{"api": "ACCION", "datos": {…}, "token": "tok-…"}`, `{"config": {…}}` (como `escribirConfig`),
`{"sembrar": {HOJA: [filas]}}`, `{"propiedades": {…}}`; cualquiera puede traer `"reloj": {"fecha", "hora"}`.
`coordinacion` declara las cuentas `coordN` (`clave`, `correo`, `temporal`): el oráculo pone la clave con
`_coordGuardarClave` de Diego y la corrida de Django crea la cuenta de coordinación con segundo factor; en los datos
de un paso, `«coord:N»` es el token que devolvió el paso N. `«dato:N:campo»` es `data[campo]` de la respuesta del paso N (familia 2c: el `idArchivo` de un DAR_ALTA). `tokens` declara los ID tokens de Google inventados que el doble de `tokeninfo` reconoce (`email`, `aud`,
`verificado`, `expMin`).

```bash
cd ~/Developer/RCE-ALMA
node scripts/rce-oraculo.cjs grabar 2a          # regenera las grabaciones (necesita ~/Developer/RCE-KINE o RCE_KINE_DIR)
node scripts/rce-oraculo.cjs comprobar          # falla si el código de Diego cambió de comportamiento
node scripts/rce-oraculo.cjs ver 2a 06_boot_unidad
cd servidor && .venv/bin/pytest -q rce/api      # repite cada escenario contra POST /rce/api y compara
```

## Versión de Diego de las grabaciones

Las 63 grabaciones están hechas con la 7.32 (691eb09, publicada en Google el 14-dic-2026; regrabadas el 15-dic-2026). Con
la 7.31 (0b22283) cambiaron 14, casi todas por la regla del rango de hospitalización (diferencia 43 de `servidor/LEEME.md`):
Diego ya no muestra el espejo de otro paciente (ULT_COOP, ULT_PS, MRC, FSS en la tarjeta, la campana, la entrega y la
auditoría), rechaza la evaluación posterior al turno de hoy y responde siempre `fueraDeRango` y `avisoIngreso`. Por eso la
corrida de Django ya no apaga `rango.SIN_FECHA`. Django adoptó lo que le faltaba (Manuel, 15-dic-2026: el techo del rango
y ULT_COOP/ULT_PS sin fecha de ingreso; las dos claves, por criterio técnico) y `PENDIENTES` de
`servidor/rce/api/pruebas/test_paridad.py` quedó vacío. Al regrabar con otra versión:
`RCE_KINE_DIR=<clon en ese commit> node scripts/rce-oraculo.cjs comprobar` primero, y clasificar cada diferencia.

## Qué hace el oráculo además del simulador de Diego (`build/sim/sim_srv.js`)

- Carga los `.gs` reales que el simulador no trae: `infra_lock.gs`, `infra_log.gs`, `infra_auth.gs` (reemplazan los
  dobles de `conLock`, `auditar` y `autorizar`), `svc_plantillas.gs`, `svc_notificaciones.gs`, `svc_docs.gs`, y de
  `mantenimiento.gs` solo `_cierreDatosAnio` y `avisoCierreAnio`.
- `UrlFetchApp` responde como `tokeninfo` con los tokens del escenario; `Date` sigue al reloj del escenario.
- Refleja el mapa CONFIG del simulador en la hoja CONFIG antes de cada paso (`obtenerHistoricos` lee la hoja).
- Devuelve COPIAS de las filas en `repoLeerTodos`/`repoLeerFiltrado` y olvida el memo de ventiladores de
  `svc_eventos.gs` entre pasos: en Apps Script cada petición es un proceso nuevo; en el simulador
  `obtenerTodasLasCamas` mutaba la hoja en memoria y el memo sobrevivía de un paso a otro.

Las reglas de equivalencia del lado Django están en `servidor/rce/api/pruebas/paridad.py` (`REGLAS`).

## Cobertura de la familia 2a (8 escenarios, 66 pasos)

| Escenario | Acciones |
|---|---|
| 01_identidad | GET_LOGIN_INFO, WHOAMI (sin token, otra app, sin verificar, no registrado, inactivo, firma ajena), acción desconocida, escritura sin token |
| 02_modo_prueba | AUTH_DEV_MODE=TRUE (diferencia deliberada) |
| 03_config_catalogos | GET_CONFIG_UI (defectos y valores raros, CAT_MATRICES), GET_CATALOGO, GET_FECHA_HOY, GET_HISTORICOS |
| 04_escrituras | SET_BANNER, AGREGAR_FASE (felices, rechazos auditados `_RECHAZADO`, firma ajena) |
| 05_boot_basico | GET_BOOT: config, fases, plantillas, cumpleaños, dotación, asignación, versión vista y buzón |
| 06_boot_unidad | GET_BOOT con camas ocupadas: días, VM, equipos, metas, evoluciones del día, anexos y campana |
| 07_boot_cierre | GET_BOOT: aviso de cierre de año dentro y fuera de la ventana |
| 08_documentos | GET_DOCUMENTOS (diferencia deliberada: Drive) |

## Cobertura de la familia 2b (5 escenarios, 80 pasos)

| Escenario | Acciones |
|---|---|
| 01_sesion | COORD_ESTADO, COORD_ENTRAR (desconocido, clave mala, espera de 15 min, sin sesión de persona), COORD_SALIR, vencimiento por inactividad |
| 02_claves | COORD_PEDIR_CODIGO y COORD_RECUPERAR (apagadas y con COORD_RECUPERA_CORREO=TRUE: diferencia deliberada), COORD_CAMBIAR_CLAVE, COORD_RESTABLECER, clave temporal |
| 03_ficha_corregir | COORD_FICHA (cama, archivo, no encontrado), COORD_CORREGIR (lista blanca, tipos, RUT, marca de hora, días del egresado, fechas al revés) |
| 04_supervisiones_eventos | COORD_SUPERVISIONES (meses, anuladas, RUT de cama y archivo), COORD_CORREGIR_EVENTO (validaciones, madrugada, segunda corrección, anular) |
| 05_pin | COORD_PIN_RESTABLECER (PIN del celular: diferencia deliberada) |

## Cobertura de la familia 2c (6 escenarios, 99 pasos; escrita contra 0b22283, regrabada con 691eb09)

| Escenario | Acciones |
|---|---|
| 01_lecturas | GET_TODAS_CAMAS, GET_CAMA (ocupada, libre, inexistente, sin id), GET_ARCHIVADOS (desde/hasta/q/limite, deshacible), GET_BUSCAR_PACIENTE (corto, cama, número, sin acentos, en cualquier orden, RUT), GET_RUT_PREVIO, sin sesión |
| 02_ingreso_alta | INGRESAR_PACIENTE (validación, ocupada, edad, firma ajena, ingreso completo), DAR_ALTA (libre, con evoluciones y ventilador), DESEGRESAR (motivo, sin id, otro día, sin instantánea, desegreso, doble clic, cama ocupada por otro, activo en otra cama, al día siguiente) |
| 03_traslados | INTERCAMBIAR_CAMAS (inexistente, dos ocupadas, con una libre), MOVER_A_CAMA_VACIA (origen libre, destino ocupado, inexistente, traslado), LIMPIAR_CAMA (con evoluciones, sin ellas, inexistente) |
| 04_identificacion | GUARDAR_IDENTIFICACION (validaciones y guardado), GUARDAR_HISTORIA_ENTREGA (nombre y RUT en el texto, borrar), GUARDAR_METAS, CONFIRMAR_DISPOSITIVOS |
| 05_revision | GET_ARCHIVADOS con los filtros que la base adelanta (fechas reales, prefijos, fechas fuera de tipo, empates, límite con q, límite negativo); INGRESAR_PACIENTE con fechaIngreso y horaIngreso basura (revisión del PR #48) |
| 06_restos_episodio | Diego 0b22283: DAR_ALTA y LIMPIAR_CAMA vacían los restos del episodio y CORRECCIONES_JSON, INGRESAR_PACIENTE los barre de una cama libre sucia y queda a la fecha y hora exactas (sin fecha u hora inválida, como antes), DESEGRESAR devuelve los restos del propio paciente |

## Cobertura de la familia 2d, parte 1 (3 escenarios `1_*`, 62 pasos; base `_comun_1.json`)

| Escenario | Acciones |
|---|---|
| 1_lecturas | GET_EVOLUCION (sin turno, por clave, por episodio con espacios e id numérico, archivada, ambigua, inexistente, sin sesión), GET_EVOLUCION_PREVIA (previa de Día, racha de válvula de fonación, sin turno), GET_EVOLUCIONES_RECIENTES (límites 2, sin límite, «abc», -1, «3», 0), GET_EVOS_DEL_DIA, GET_REINTUB_N |
| 1_evo_turno | GET_EVO_TURNO: cama rotada, previa, pronación abierta y su cierre con supino, controles y eventos del celular del turno, cama sin evoluciones, episodio solo con eventos, sin turno, token desconocido |
| 1_plantillas | GET_PLANTILLAS, PLANTILLA_GUARDAR (validaciones, comodines, crear, editar, ajena, inexistente, de la unidad sin y con sesión de coordinación), PLANTILLA_RETIRAR (inexistente, ajena, propia, de la unidad sin y con sesión) |

## Familia 2d, parte 2 (base `_comun_2.json`): lo nuevo de 0b22283

Escrita contra 0b22283 y regrabada con 691eb09. `2_02_vm_texto` trae además, desde el port de 7.23, tres pasos con las dosis del celular en el
texto (`KAP_SED_DETALLE`, `KAP_DVA_DETALLE`, `KAP_OTRAS_DETALLE`: vigil con SAS y meta, BNM sin SAS, «(esc. N)» y
separadores vacíos, sin sedación o sin DVA declarada la dosis no se narra). Un detalle que no es texto, con
`< > " ' ` \` o con RUT: Django lo rechaza en GUARDAR_EVOLUCION y lo descarta en el lote del celular (Diego lo narra
tal cual); va en `rce/pruebas/test_logica_dosis_kaptus.py`, no en el oráculo.
`2_04_eventos_anular`: los pasos que anulan traen `motivo`; los pasos 12-15 lo omiten, lo traen corto o con espacios,
y con un tipo desconocido (el motivo se revisa antes). `2_05_ingreso_rotacion`: los dos controles de Kaptus tienen
hora distinta (0b22283 cuenta una vez las copias idénticas).

| Escenario | Acciones |
|---|---|
| 2_06_diego_731 | GUARDAR_EVOLUCION: identidad cruzada (nombre sin tildes ni mayúsculas, RUT con otro formato, propios, nombre de nadie, con PATIENT_ID ajeno, con ES_INGRESO), mensaje de la pestaña vieja; `_evalYaDelCelular` (MRC y FSS iguales al celular de hoy, PIM anulado en el celular, MRC igual al de ayer); GET_EVALUACIONES |

## Cobertura de la familia 2h (4 escenarios, 46 pasos; base `_comun.json`)

| Escenario | Acciones |
|---|---|
| 01_asignacion | GET_ASIGNACION_TURNO (sin clave, clave inválida, vacía, sembrada, no JSON, lista, podada), SET_ASIGNACION_TURNO (clave inválida, JSON roto, equipo de 7, claves numéricas desordenadas, clave extra, sin data, número en el equipo, sin sesión) y la poda a 30 claves |
| 02_entrega | GET_ENTREGA_TURNO: episodio largo con todos los eventos y el corte a 8, weaning prolongado, racha de candidato a PVE, dispositivos (HEPA fijo, HME por modo, T.Care), alertas, último cultivo, cama rotada, ficha heredada, cama libre, cama inexistente, ids numéricos, turno Noche, CONFIG de cortes, sin camas, sin sesión |
| 03_historial | GUARDAR_ENTREGA_TURNO (completa, ceros, sin camas, snapshot cortado a 45 000, otra firma, sin sesión), GET_ENTREGAS_TURNO (sin límite, 1, «abc», -1, «2», 0) |
| 04_endurecimientos | Diferencias deliberadas: idCamas que no es lista, fecha vacía en Noche, turno inventado, asignación null / assign lista / objeto en el equipo, KINE_ENTREGA de la sesión, resumen que no es objeto; GUARDAR_ENTREGA_TURNO sin fecha, 2026-02-30, con hora, turno «Tarde» y sin turno (revisión del PR #58) |

## Cobertura de la familia 2g (4 escenarios, 114 pasos)

| Escenario | Acciones |
|---|---|
| 01_lecturas | GET_VENTILADORES, GET_MOVIMIENTOS_VM (por equipo, todos, límites 1, «abc», -1, « 2 »), GET_FALLAS_VM, GET_HISTORIAL_EQUIPO, GET_STOCK (reparto con basura, último ajuste), GET_MOVS_STOCK (tope 100), GET_GRILLA_EQUIPOS (de día y de madrugada), sin sesión |
| 02_ventiladores | GUARDAR_VENTILADOR, MOVER_VENTILADOR (validaciones, choque de VM, VNI junto al VM, enUso), MOVER_VENTILADORES_LOTE (problemas juntos, choque en el estado final, intercambio), BAJA_VENTILADOR, EQUIPO_EN_USO, REGISTRAR_FALLA_VM sin foto |
| 03_camas_stock | EQUIPO_FILTRO_FECHA, EQUIPO_CHECK (de día y de madrugada), GUARDAR_STOCK, AJUSTAR_STOCK, ASIGNAR_STOCK (límites, asignar, devolver, devolver de una cama que no existe) |
| 04_endurecimientos | Diferencias deliberadas (`2g/diferencias.json`): registros dados de baja, EN_USO y reparto al editar, cama libre o inexistente, patientId ajeno, topes de tipo |

## Cobertura de la familia 2f (4 escenarios, 46 pasos)

| Escenario | Acciones |
|---|---|
| 01_alertas | GET_ALERTAS sobre la unidad de 2a/06 (con fecha, sin fecha, otro día, otra CONFIG) y fechas que Django rechaza (marca de hora, 2099, número: diferencia deliberada), sin sesión |
| 02_buzon_aviso | GET_NOTIFICACIONES (límite por defecto, 2, «1», 500), COORD_AVISO (sin sesión, sesión mala, vacío, 501 caracteres, bien) y avisos con RUT, nombre completo o código de un internado (diferencia deliberada) |
| 03_sugerencias | GUARDAR_SUGERENCIA (bien, vacía, sin firma, firma ajena y texto numérico: diferencias deliberadas, más de 1000), GET_SUGERENCIAS, SET_SUGERENCIA_ESTADO (bien, con nota, estado desconocido, id que no existe) |
| 04_identidad | Revisión del PR #54: RUT con espacios y sin DV, nombre en otro orden y egreso reciente en COORD_AVISO; RUT de ancho completo en GUARDAR_SUGERENCIA; nombre en la nota de SET_SUGERENCIA_ESTADO (diferencias deliberadas); aviso y sugerencia legítimos con camas, fechas, horas y dosis, y la nota cortada en 500 unidades UTF-16 (iguales a Diego) |

## Cobertura de la familia 2e (6 escenarios, 120 pasos; escrita contra 0b22283, regrabada con 691eb09)

| Escenario | Acciones |
|---|---|
| 01_lecturas | GET_TIMELINE (cama, número, sin cama), GET_PROCEDIMIENTOS, GET_HISTORIAL_PACIENTE (episodio, desde la cama, cama libre, egresado), GET_HISTORIAL_UNIDAD (evoluciones completas en columnas, gases, celular), GET_CAMBIOS_NOCHE, GET_EVALUACIONES, sin sesión |
| 02_anexar | ANEXAR_EVENTO: validaciones, ambiguo, candado de coordinación (sin token, vencido, con sesión), dispositivos (hoy, madrugada, hacia atrás), procedimientos, prono/supino con sello del ciclo, cultivo, otro, tipo desconocido |
| 03_anular | ANULAR_ANEXO: validaciones, sin hito, duplicados (TIMESTAMP más cercano), pronación (apaga el reloj), turno pasado sin y con coordinación, doble clic |
| 04_escalas_hitos | EVAL_REGISTRAR (validaciones, rangos, alias, corrección con anulaId), GET_EVALUACIONES, EPISODIO_ESCALA (validaciones, correcciones), AGREGAR_HITO (solo flujos legítimos) |
| 05_revision | Revisión de seguridad del PR #52 (diferencias deliberadas): firma ajena, `patientId` de pestaña vieja, `anulaId` que no calza, fechas inválidas y futuras, AGREGAR_HITO sin cama, en cama vacía o inexistente, con tipos del sistema, autor ajeno o fecha futura |
| 06_revision_2 | 2ª revisión de seguridad del PR #52 (diferencias deliberadas): ANEXAR_EVENTO y ANULAR_ANEXO sobre una evolución del archivo, ANEXAR_EVENTO en cama libre sin evolución, con `patientId` de pestaña vieja, con fecha que V8 corre o futura; EPISODIO_ESCALA con `patientId` ajeno; AGREGAR_HITO con turno inventado; un ANEXAR_EVENTO de control |

## Cobertura de la familia 2i, parte 1 (7 escenarios, 32 pasos; base `_comun.json`)

| Escenario | Acciones |
|---|---|
| 01_unidad_inventada | GET_STATS (sin sesión, sin fechas, al revés, con hora, una sola fecha, cortes MRC raros), GET_INDICADORES (diciembre, dos meses, al revés, formato malo, vacío, 2026-02-30, un día), GET_PIVOT (rango, sin fechas, solo desde, solo hasta) sobre un mes inventado con todos los eventos |
| 02_guardia_indicadores | GET_INDICADORES y GET_STATS con el caso a mano de `build/checks/indicadores.js` |
| 03_guardia_dos_reintubaciones | GET_INDICADORES: tres extubaciones y dos reintubaciones del mismo paciente (66,7 %) |
| 04_guardia_ktm_mes | GET_STATS y GET_PIVOT: `ktm_otro_fundamento.js` §3-5 (vivos y egresados, subregistro) |
| 05_guardia_ktm_variantes | GET_STATS: `ktm_otro_fundamento.js` §9-10 (variantes de mayúsculas, el hueco aparte) |
| 06_guardia_pve | GET_STATS, GET_PIVOT y GET_INDICADORES: `pve_otra_motivo.js` §4-8 |
| 07_guardia_pivot | GET_PIVOT: `pivot.js` (lista blanca aunque la fila traiga nombre y RUT inventados, rango, al revés, sin sesión) |

## Cobertura de la familia 2i, parte 2 (carpeta `2i-2/`, 4 escenarios, 31 pasos)

GENERAR_REM además escribe la hoja visual REM_28 con SpreadsheetApp: el oráculo carga `svc_rem_plantilla.gs` y, solo
durante ese paso, pone un libro de mentira; las cifras que Diego escribe en la hoja se graban aparte (`hojaREM28` del
paso, filas de `_REM_POS`) y las compara `rce/api/pruebas/test_rem.py`, no el corredor de paridad.

| Escenario | Acciones |
|---|---|
| 01_rem_validacion | GENERAR_REM: sin sesión, año/mes faltantes o mal escritos, mes 13 (diferencia deliberada), números, espacios, mes vacío |
| 02_rem_mes | GENERAR_REM con activos y egresados: ingresos y excluidos, egresos (fallecimiento, óbito, sin motivo, PCR), B.2/B.3/B.4/B.6, PTO, vía aérea, conciliación; el mismo mes dos veces y octubre |
| 03_auditoria | GET_AUDITORIA: huecos, transiciones sin evento, evaluaciones, PVE, clones, textos a mano, cortes de CONFIG, orden de camas |
| 04_rem_celular | GENERAR_REM de diciembre con KAPTUS_CONTROLES y KAPTUS_EVENTOS sembrados (Diego 7.27/7.30): FUENTE_REM por defecto (PARALELO: dos columnas, avisos y diferencias por casilla), CELULAR, «evolucion» en minúsculas, valor desconocido, FUENTE_REM_DESDE posterior y noviembre (siempre evolución); anulados, sin ficha, sin PATIENT_ID, DATOS_JSON en texto o roto, EMS una vez por turno, PTO del episodio, escalas formales (y «dinamometría» con tilde, que no cuenta), vía aérea e inicio de VNI |

## Cobertura de la familia 2j (3 escenarios, 31 pasos; escritos contra 0b22283, regrabados con 691eb09)

Diego retiró en la 7.29 la importación de gases por PDF (GSA_IMPORTAR, GET_GSA_PENDIENTES, GSA_ASIGNAR,
GSA_DESCARTAR y el disparador de las 06:30): el paso propio `importador` y el Drive de mentira del oráculo salieron con
ella. Las filas que ya se importaron se siembran tal cual en GSA_IMPORTADAS.

| Escenario | Acciones |
|---|---|
| 01_importadas | GET_GSA_DIA sobre filas «ok», «sin emparejar» y «descartado» que dejó la importación: todas, por pacientes, otra fecha, sin fecha, pid vacío, sin sesión |
| 02_retiradas | Las 4 retiradas con datos que antes escribían, con y sin sesión: no escriben nada; GET_GSA_DIA igual antes y después (diferencia declarada: el mensaje del VALIDACION) |
| 03_pegar | GSA_PEGAR (cama libre, inexistente o sin id, sin valores, textos y no numéricos, fecha y hora del informe o las de ahora, repetido, mismo minuto con otro valor, LEUCOCITOS), GET_GSA_DIA |

## Cifras mes a mes (condición 6 del corte: REM 28 e indicadores iguales en Google y Django)

Corre el código de Diego y el de Django sobre la MISMA exportación `rce-exportacion/1` y compara, mes a mes, las
casillas de la hoja REM_28, las cifras del REM (también `paralelo`), la fila de ESTADISTICAS_REM, GET_INDICADORES y
GET_STATS. Juego inventado, casos y formato: `cifras/LEEME.md`. Las salidas traen SOLO números (se afirma al
escribirlas); las claves que salen de los datos van como huella `h:…`.

```bash
cd ~/Developer/RCE-ALMA/servidor
.venv/bin/python manage.py rce_cifras_juego /tmp/cifras-exp            # el juego inventado como exportación
.venv/bin/python manage.py rce_cifras /tmp/cifras-exp --desde 2026-10 --hasta 2027-01 --fuente PARALELO --salida /tmp/d.json
cd .. && RCE_KINE_DIR=~/Developer/rce-kine-7-32 node scripts/rce-cifras.cjs /tmp/cifras-exp \
  --desde 2026-10 --hasta 2027-01 --fuente PARALELO --salida /tmp/g.json
cd servidor && .venv/bin/python manage.py rce_cifras_comparar /tmp/g.json /tmp/d.json   # error si hay SIN CLASIFICAR
.venv/bin/pytest -q rce/pruebas/test_cifras.py    # Django contra cifras/grabaciones/ (las tres fuentes)
```

Regrabar (cambio de Diego): las tres `--fuente` con `--salida servidor/paridad/rce/cifras/grabaciones/google-<FUENTE>.json`
y actualizar `COMMIT_DIEGO` en `test_cifras.py`. Una diferencia nueva NO se tapa en `cifras/diferencias.json`: solo
entra ahí lo que ya está declarado como deliberado en `servidor/LEEME.md` (campo `leeme`).

`rce_cifras` no toca ninguna base configurada: crea su propia carpeta temporal (prefijo fijo `rce-cifras-`), apunta
el alias `rce` (solo en ese proceso) a un SQLite nuevo ahí y todos los demás alias al motor `dummy` (no sabe
conectarse), comprueba antes de crear tablas que es ese archivo y que no existía (si no, aborta), usa llaves de cifrado
de un solo uso y borra la carpeta al terminar, también si falla o le llega SIGTERM/SIGHUP/SIGINT. SIGKILL no se atrapa:
los restos se buscan por el prefijo y se borran en el último paso del guion. El `.env` del servidor no pisa variables
ya puestas, y `DATABASE_RCE_URL` (MariaDB de producción) queda configurada pero nunca se conecta.

Con una exportación que no es el juego inventado, los dos lados se niegan si falta `RCE_CIFRAS_SAL` (al menos 32 hex,
la misma en los dos): sin ella, las huellas `h:` se revertirían con la sal pública del repositorio. El comparador
falla además si las `meta` no corresponden (rango, fuente, sal, commit de RCE-KINE) o si un mes o bloque viene vacío.

**Con la copia real, los datos no salen del servidor:** los dos lados (Django y `node scripts/rce-cifras.cjs`) corren
allá sobre la misma copia, en una sola sesión, y se trae al chat solo la tabla. Pasos exactos, portones y borrado:
`servidor/despliegue/GUION.md`, «Comparar REM e indicadores con copia real (condición 6)». No hay variante en el Mac.
