# Mapa de datos: RCE-KINE 3.0 y Kaptus Kine (para la mudanza a Django)

Fecha: 9-dic-2026. Estado: borrador de inventario, solo lectura sobre el código; nada de producción se tocó.

**Para qué sirve.** Manuel pidió que la base nueva de kinesiología «siga la lógica de la actual» y que sea «la base de cada uno de los elementos que guarda el RCE KINE 3.0». Este archivo dice, sin interpretar, qué guarda hoy cada pieza, quién lo lee y lo escribe, y adónde iría en Django. Complementa `inventario-rce-kine.md` (inventario general); no lo repite.

**De dónde sale.**
- RCE-KINE (planilla de Diego, Apps Script): rama `origin/main` del repo RCE-KINE, carpeta `v2/` (`esquema.gs`, `svc_movil.gs`, `svc_pautas.gs`, `svc_rem.gs`, `svc_kaptus.gs`, `api.gs`, `infra_auth.gs`, etc.).
- Kaptus Kine (app del teléfono): `upstream/main` de RCE-ALMA, carpeta `src/` (`datos/db.ts`, `core/tipos.ts`, `core/dotacion.ts`).
- Kaptus TENS: `backend/tens-apps-script/` y `servidor/tens/` del worktree.
- Las listas de columnas se generaron con un script de Node que evalúa `esquema.gs` (no se copiaron a mano).

**Reglas de este archivo.** Sin nombres, RUT ni correos reales; sin valores de claves, tokens ni IDs de carpetas (solo los nombres de las claves). El repo es público.

Leyenda: 🔒 dato identificable del paciente · 👤 dato del personal · ✍️ texto libre o JSON que puede arrastrar datos clínicos.

---

## 0. Bloques que nombró Manuel

Manuel enumeró: «registro de signos vitales, ventilación mecánica, oxigenoterapia, procedimientos, exámenes, pacientes y sus datos». Dónde vive cada uno hoy:

| Bloque | Dónde vive (hoja → familias o columnas) | Reglas clínicas que lo tocan (archivo:función) | Quién lo lee / quién lo escribe |
|---|---|---|---|
| **Signos vitales** | `EVOLUCIONES`: familia `HEMO_` (`HEMO_FC`, `HEMO_PA`, `HEMO_PAM`, `HEMO_PIC`, `HEMO_PPC`, `HEMO_ARRITMIA`, `HEMO_ARRITMIA_TIPO`, `HEMO_META_PAM`, `HEMO_DVA`, `HEMO_NUM_DVA`, `HEMO_MULTI_DVA`, `HEMO_ESTADO`, `HEMO_TENDENCIA`), `VENT_SPO2`, `VENT_TEMP`, `SED_GCS_*` (Glasgow), `SED_SAS`, `SED_S5Q`, `SED_CAM_ICU`, `NEURO_*`. Del teléfono: `KAPTUS_CONTROLES.DATOS_JSON` (`KAP_FC`, `KAP_PAS`, `KAP_PAD`, `KAP_PAM`, `KAP_PIC`, `KAP_ETCO2`, `SED_GCS_*`, `SED_SAS`, `KAP_VIGILIA`) y `MOVIL_CONTROLES.json` (fc, pas, pad, spo2, glasgow, sas, s5q, neuro). | `svc_kaptus.gs:_kaptusLimpiarDatos` (rangos `_KAPTUS_RANGOS`: un valor imposible se descarta); `dominio_validacion.gs:validarPayloadEvolucion` y `_rango`; semáforo de DVA (`KAP_DVA_NIVEL`, tipo `NivelRiesgoDva` en `src/core/tipos.ts`); suspensión automática de sedación y DVA al guardar un control (eventos `SUSPENSION_SEDACION`, `SUSPENSION_DVA`). | **Lee:** kinesiólogo (web y teléfono), interno, médico (solo lectura), coordinación. **Escribe:** kinesiólogo e interno (web: evolución; teléfono: control); coordinación corrige (`COORD_CORREGIR_VALOR`, `COORD_ANULAR_CONTROL`). Médico y Supervisión: el servidor rechaza su registro (`svc_movil.gs:mov_rechazoPorPerfil_`). |
| **Ventilación mecánica** | `EVOLUCIONES`: `VENT_*` (vía aérea, soporte, modo, ~43 columnas de parámetros: VT, FR, PEEP, presiones, IPAP/EPAP, FiO2, flujo, Ti, P0.1, cuff), `CALC_*` (ml/kg, driving pressure, Tobin, I:E, vol. minuto, CESR), `VA_*`, `TOT_*`, `TQT_*`, `INTUB_*`, `EXT_*`, `DECAN_*`, `PVE_*`, `DESVINC_*`, `REINTUB_*`, `DIAS_VM*`, `FECHA_INICIO_VM`, `N_REINTUB`, `VFON_*`. `CAMAS_ESTADO`: `VIA_AEREA`, `TOT_NUMERO`, `TOT_CM_LABIO`, `TQT_TIPO`, `TQT_CALIBRE`, `SOPORTE`, `MODO`, `FECHA_INICIO_VA`, `TS_INICIO_VA`, `VA_PREV_DIAS`, `VA_KAPTUS_JSON`, `WEAN_PVE_JSON`, `WEAN_CAND_PVE`. `REINTUBACIONES` (hoja propia), `INDICADORES_HISTORICO`. Equipos: `VENTILADORES`, `MOVIMIENTOS_VM`, `FALLAS_VM`, `CHECK_EQUIPOS`. Teléfono: `MOVIL_CONTROLES.json` (modalidad + 20 parámetros), `KAPTUS_EVENTOS` (INTUBACION, EXTUBACION, REINTUBACION, AUTOEXTUBACION, PVE*, DESVINCULACION, RECONEXION, CAMBIO_TUBO, TQT…). | `dominio_calculos.gs:calcularRespiratorio` y `calcularPI` (peso ideal); `dominio_validacion.gs:validarPVE`, `validarTransicionVA`, `validarSBC`; vínculo cama-paciente en `svc_kaptus.gs:kaptusDesdeServidor` (rechaza `CAMA_VACIA`, `PACIENTE_YA_NO_ESTA`, `ANTES_DEL_INGRESO`, `HORA_FUTURA`); días de VM por bloques de 24 h desde `TS_INICIO_VA` (comentario en `esquema.gs`); `src/core/pve.ts`, `fisiologia.ts`. | **Lee:** kinesiólogo, interno, médico, coordinación; TENS no. **Escribe:** kinesiólogo e interno; coordinación corrige. Los equipos (ventiladores) los escribe el kinesiólogo en la web o desde el teléfono (`altaEquipo`, `fichaEquipo`, `ubicarEquipos`). |
| **Oxigenoterapia** | **No tiene hoja ni familia propia.** Vive dentro de la ventilación: `VENT_SOPORTE` y `VENT_MODO` dicen el dispositivo (cánula, mascarilla, alto flujo, VNI…; la lista sale de la hoja `CATALOGOS`), más `VENT_FIO2`, `VENT_LITROS`, `VENT_FLUJO`, `VENT_TEMP` (humidificador), `VENT_IPAP`/`VENT_EPAP`/`VENT_IPAP_MIN`/`VENT_IPAP_MAX` (VNI), `DISP_HUMID_FECHA`, `DISP_HEPA_FECHA`, `DISP_HME_FECHA`, `FILTRO_TIPO`. `CAMAS_ESTADO`: `SOPORTE`, `MODO`, `FECHA_INICIO_SOPORTE`, `DISP_*`. Teléfono: en el control, `ventilacion.flujo`, `temperatura`, `fuga`; tipos de equipo `ALTO_FLUJO`, `HUMIDIFICADOR`, `NEBULIZADOR`, `VMNI`. | `src/core/fio2.ts` (conversión de FiO2); `catalogos.ts` (campos por modalidad `CAMPOS_POR_MODALIDAD`); frecuencias de cambio de filtro, sonda y HME en `CONFIG` (`FREC_HME_DIAS`, `FREC_HEPA_DIAS`, `FREC_SONDA_DIAS`). | Igual que ventilación mecánica. |
| **Procedimientos** | Hoja `PROCEDIMIENTOS` (11 columnas: tipo, nombre, descripción por evolución). `EVOLUCIONES`: `PROC_*` (imagen, pabellón, asistencia médica, RCP con ciclos y hora), `INTUB_*`, `TQT_*`, `EXT_*`, `DECAN_*`, `MUE_*` (muestras), `EX_CULT_RESULTADO`. Hitos en `TIMELINE`. Teléfono: `KAPTUS_EVENTOS` (IMAGEN, ASISTENCIA, CULTIVO, TRASLADO, EQUIPOS, FILTRO, RONDA, INTUBACION, TQT, DECANULACION…) y `MOVIL_EVENTOS.json` (47 tipos, p. ej. `PCR`, `TRASLADO_IMAGEN`, `TOMA_CULTIVO`, `ASISTENCIA_PROCEDIMIENTO`). | Códigos REM: 601171 (asistencias de vía aérea) y 1010922 (PTO, primera bipedestación) en `svc_rem.gs`; `svc_procedimientos.gs`; `validarKTM` para terapia motora. | **Lee/escribe:** kinesiólogo e interno; coordinación corrige o anula (`ANULAR_EVENTO`, `COORD_ANULAR_*`). Médico y Supervisión no escriben. |
| **Exámenes** (gases y laboratorio) | `GSA_IMPORTADAS` (30 columnas: pH, PaCO2, PaO2, HCO3, EB, SatO2, FiO2, PaFi, lactato, Hb, Hto, plaquetas, INR, K, Na, glicemia, PCR, leucocitos, más archivo de origen, estado, detalle). `EVOLUCIONES`: `GSA_*`, `LAB_*`, `VENT_PAFI`. Las gasometrías llegan como **PDF en una carpeta de Drive**, se leen con texto y se asignan a un episodio (`gsaImportarPendientes`, `gsaPegarCama`, `gsaAsignar`, `gsaDescartar`). Acción `examenes` del teléfono: pide por `pid` y recibe hasta 200 tomas con 18 valores (ph, paco2, pao2, hco3, eb, sao2, fio2, pafi, lact, hb, hto, leuco, plaq, pcr, inr, k, na, glic) de origen `lab`, `pegado` o `evolucion`; **no se guardan** en el servidor del teléfono (`svc_movil.gs:mov_examenesDesdeRce` → `svc_kaptus.gs:kaptusExamenes`). En Kaptus, la escala `GSA` se anota como evaluación y se traspasa al RCE. Enlaces `SYNAPSE_URL` y `LIS_URL` (CONFIG) para abrir imagen y laboratorio. | `svc_gsa.gs:gsaParsear` (lee el texto del PDF), `_gsaEpisodioPorRut` (une el PDF al episodio por RUT; el RUT no se guarda aquí), trigger diario 06:30 (`instalarTriggerGSA`); `src/core/informe-lab.ts` (lector de informes en el teléfono). | **Lee:** kinesiólogo, interno, médico, coordinación (`GET_GSA_DIA`, `GET_GSA_PENDIENTES`). **Escribe:** el importador automático y el kinesiólogo (`GSA_PEGAR`, `GSA_ASIGNAR`, `GSA_DESCARTAR`); coordinación anula (`COORD_ANULAR_GSA`). |
| **Pacientes y sus datos** | `CAMAS_ESTADO` (93 columnas: la cama y el paciente que está ahora; 🔒 `NOMBRE`, `EDAD`, `RUT`, `COD_PACIENTE`, `COD_HOSPITAL`, `DIAGNOSTICO`, `DIAG_REM`). `ARCHIVO_PACIENTES` (44 columnas: episodios cerrados). `EVOLUCIONES.PAC_*` (copia del paciente en cada turno). `IMPORTAR` (hoja de carga). Teléfono: `MOVIL_EPISODIOS.json` (sin identidad), `MOVIL_REFERENCIA.dato` (identidad **cifrada**) e IndexedDB `identidades` (solo PC de estación). Cuando el teléfono pide historias baja nombre y edad (y RUT) **solo en memoria**, según los interruptores `KAPTUS_NOMBRES_CELULAR` y `KAPTUS_RUT_CELULAR`. | Identidad separada del dato clínico (token distinto: llave de app vs llave de estación); RUT y `COD_HOSPITAL` no van a REM, tablero ni exportaciones anonimizadas (comentarios en `esquema.gs`); reingresos por RUT (`GET_RUT_PREVIO`, `episodiosPorRut`) o por `huellaPersona` en el teléfono; `mov_validarSinIdentidad` rechaza el lote con llaves de identidad; Pulse nunca entrega nombre ni RUT (`svc_pulse.gs`). Ley 19.628. | **Lee:** kinesiólogo e interno (web: con nombre y RUT; teléfono: según interruptores), médico (nombre y edad si el interruptor está encendido), Supervisión y Coordinación (RUT o CP al listar pautas). **Escribe:** kinesiólogo (`INGRESAR_PACIENTE`, `GUARDAR_IDENTIFICACION`, `DAR_ALTA`, `DESEGRESAR`, traslados); desde el teléfono, `ingresoRce` y `egresoRce` crean y dan de alta en el RCE; coordinación corrige la ficha (`COORD_CORREGIR`). |

### 0.1 Bloques que existen y Manuel no nombró

Son parte del inventario (ya no se discute si entran: entran). Solo dicen qué son y dónde viven.

| Bloque | Qué es | Dónde vive |
|---|---|---|
| Evolución y texto clínico | El texto de la evolución del turno (automático y manual), el plan, los pendientes y la firma | `EVOLUCIONES`: `TEXTO_*`, `PLAN_*`, `ANOTACIONES_JSON`; `CAMAS_ESTADO.TEXTO_EVO_DIA` y `TEXTO_EVO_NOCHE`; `PLANTILLAS_EVOLUCION` |
| Línea de tiempo | Hitos del episodio (ingreso, cambios de vía aérea, eventos) | `TIMELINE`; `CAMAS_ESTADO.TIMELINE_JSON`; `ARCHIVO_PACIENTES.TIMELINE_JSON` |
| Sedación y conciencia | SAS, S5Q, CAM-ICU, Glasgow, bloqueo neuromuscular, infusiones | `EVOLUCIONES.SED_*`; teléfono: `controles.infusiones` |
| Kinesiología respiratoria y motora | Secreciones, aspiración, técnicas, KTM por niveles, EMS, IMT | `EVOLUCIONES`: `RESP_*`, `KTM_*`; `CAMAS_ESTADO.KTM_*`, `KTR_*`; eventos `KTM`, `IMT` |
| Destete (PVE) y extubación | Pruebas de ventilación espontánea, extubación, falla post extubación, reintubación | `EVOLUCIONES`: `PVE_*`, `EXT_*`, `APNEA_*`; `REINTUBACIONES`; `CAMAS_ESTADO.WEAN_*` |
| Evaluaciones funcionales | MRC, FSS-ICU, dinamometría, PIM/PEM, ecografía muscular, CPAx, Barthel, Charlson, APACHE II, SOFA | `EVALUACIONES` (13 columnas); `EVOLUCIONES`: `EVAL_*`, `CPAX_*`, `BARTHEL`, `CHARLSON`; `CAMAS_ESTADO.ULT_*` |
| Categorización SOCHIMI | Carga respiratoria y motora de cada paciente | `EVOLUCIONES.CAT_*`; `CAMAS_ESTADO.CAT_*`; matrices editables en `CAT_MATRICES` |
| Adecuación del esfuerzo terapéutico, metas, UPOT | Decisiones y metas del episodio | `CAMAS_ESTADO`: `AET_*`, `UPOT_*`, `METAS_JSON`; `EVOLUCIONES.AET_*` |
| Equipos, filtros y stock | Ventiladores, ubicación, fallas con foto, mantención, stock de insumos y revisión del equipo por turno | `VENTILADORES`, `MOVIMIENTOS_VM`, `FALLAS_VM`, `STOCK_EQUIPOS`, `MOVIMIENTOS_STOCK`, `CHECK_EQUIPOS`; fotos en una carpeta de Drive |
| Entrega de turno | Resumen que se pasa al colega, historia de entrega, quién entrega y recibe | `ENTREGAS_TURNO`; `CAMAS_ESTADO.HISTORIA_*`; asignación de camas por turno en Propiedades del script (`ASIG_TURNO_*`) |
| Archivo de pacientes y años anteriores | Episodios cerrados y evoluciones viejas | `ARCHIVO_PACIENTES`, `EVOLUCIONES_ARCHIVO`; planillas «Histórico <año>» (CONFIG `HISTORICO_<año>`) |
| Indicadores e informes | Indicadores mensuales y el formulario REM 28 | `INDICADORES_HISTORICO`, `ESTADISTICAS_REM`, `REM_28` |
| Pautas IAAS y supervisión de aspiración | Pautas de cumplimiento aplicadas por Supervisión o Coordinación; pauta 22 desde el teléfono | `PAUTAS_APLICADAS`; evento `SUPERVISION_SUCCION` en `KAPTUS_EVENTOS`; `MOVIL_APK` (pauta APK por turno) |
| Notificaciones y sugerencias | Avisos del sistema y sugerencias de los usuarios | `NOTIFICACIONES`, `SUGERENCIAS` |
| Auditoría | Quién hizo qué | `AUDIT_LOG` (RCE web), `MOVIL_AUDITORIA` (teléfono) |
| Personal y accesos | Dotación, firmas, PIN, claves de coordinación, cumpleaños | `KINESIOLOGOS`, `MOVIL_USUARIOS`, Propiedades del script (`coord_*`, `MOVIL_PASE_*`) |
| Configuración | Interruptores, cortes clínicos, textos de banner, listas | `CONFIG`, `CATALOGOS`, `CAT_MATRICES` |
| Documentos de la unidad y respaldos | Carpeta de documentos que se enlazan en la portada; respaldo diario de la planilla | Carpetas de Drive (ver «Cobertura») |


---

## Parte 1. Hojas y columnas

Todo lo de las hojas de `ESQUEMA` sale de evaluar `v2/esquema.gs` con Node (no se transcribió a mano). Las filas de encabezado (`headerRows`) están en cada hoja. Tipos válidos del esquema: `texto, entero, decimal, bool, fecha, ts, uuid, email, json`. Los tipos `texto, fecha, ts, uuid, email, json` se guardan como texto en la celda (para que Sheets no reinterprete fechas ni RUT).

Leyenda de marcas: 🔒 dato identificable del paciente (nombre, RUT, edad, diagnóstico, código de hospital/paciente) · 👤 dato del personal (correo, nombre, firma, cumpleaños, PIN) · ✍️ texto libre o JSON que puede arrastrar datos clínicos o identidad si alguien los escribe (no es identificable por sí mismo). `PATIENT_ID` es un uuid al azar: no se marca, pero sigue siendo clave de un paciente.

### 1.1 Resumen de hojas

| Hoja | Columnas | Filas de encabezado |
|---|---|---|
| CONFIG | 2 | 1 |
| CATALOGOS | 4 | 1 |
| CAT_MATRICES | 6 | 1 |
| CAMAS_ESTADO | 93 | 2 |
| EVOLUCIONES | 396 | 3 |
| EVOLUCIONES_ARCHIVO | 396 | 3 |
| PROCEDIMIENTOS | 11 | 1 |
| TIMELINE | 11 | 1 |
| ARCHIVO_PACIENTES | 44 | 1 |
| VENTILADORES | 18 | 1 |
| MOVIMIENTOS_VM | 9 | 1 |
| FALLAS_VM | 9 | 1 |
| STOCK_EQUIPOS | 11 | 1 |
| MOVIMIENTOS_STOCK | 13 | 1 |
| KINESIOLOGOS | 12 | 1 |
| ESTADISTICAS_REM | 12 | 1 |
| TURNOS | 3 | 1 |
| INDICADORES_HISTORICO | 15 | 1 |
| REINTUBACIONES | 17 | 1 |
| ENTREGAS_TURNO | 13 | 1 |
| SUGERENCIAS | 7 | 1 |
| AUDIT_LOG | 9 | 1 |
| IMPORTAR | 9 | 1 |
| NOTIFICACIONES | 9 | 1 |
| GSA_IMPORTADAS | 30 | 1 |
| PLANTILLAS_EVOLUCION | 9 | 1 |
| EVALUACIONES | 13 | 1 |
| CHECK_EQUIPOS | 11 | 1 |
| KAPTUS_CONTROLES | 12 | 1 |
| KAPTUS_EVENTOS | 12 | 1 |

Total ESQUEMA: **30 hojas** y **1216 columnas** (EVOLUCIONES y EVOLUCIONES_ARCHIVO cuentan 396 cada una). Fuera de ESQUEMA: 8 hojas `MOVIL_*`, `PAUTAS_APLICADAS` y `REM_28` (más abajo). El comentario de `esquema.gs` que dice «195 columnas» está desactualizado: son 396 medidas.

### 1.2 Hojas del ESQUEMA (todas menos EVOLUCIONES)

#### CONFIG (2 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `CLAVE` | texto |  |
| 2 | `VALOR` | texto |  |

#### CATALOGOS (4 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `TIPO` | texto |  |
| 2 | `VALOR` | texto |  |
| 3 | `ORDEN` | entero |  |
| 4 | `ACTIVO` | bool |  |

#### CAT_MATRICES (6 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `MATRIZ` | texto |  |
| 2 | `VARIABLE` | texto |  |
| 3 | `ACTIVA` | bool |  |
| 4 | `UMBRAL_2` | texto |  |
| 5 | `UMBRAL_3` | texto |  |
| 6 | `ORDEN` | entero |  |

#### CAMAS_ESTADO (93 columnas)

<details><summary>Ver las 93 columnas</summary>

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_CAMA` | texto |  |
| 2 | `OCUPADA` | bool |  |
| 3 | `STATUS_CAMA` | texto |  |
| 4 | `PATIENT_ID` | uuid |  |
| 5 | `COD_PACIENTE` | texto | 🔒 |
| 6 | `NOMBRE` | texto | 🔒 |
| 7 | `EDAD` | entero | 🔒 |
| 8 | `SEXO` | texto |  |
| 9 | `TALLA_CM` | decimal |  |
| 10 | `PESO_IDEAL_KG` | decimal |  |
| 11 | `BARTHEL` | entero |  |
| 12 | `ECF` | texto |  |
| 13 | `DIAGNOSTICO` | texto | 🔒 |
| 14 | `DIAG_REM` | texto | 🔒 |
| 15 | `AISLAMIENTO` | bool |  |
| 16 | `AISL_MICRO` | texto |  |
| 17 | `VIA_AEREA` | texto |  |
| 18 | `TOT_NUMERO` | texto |  |
| 19 | `TOT_CM_LABIO` | texto |  |
| 20 | `TQT_TIPO` | texto |  |
| 21 | `SOPORTE` | texto |  |
| 22 | `MODO` | texto |  |
| 23 | `FECHA_INGRESO` | fecha |  |
| 24 | `FECHA_INICIO_VA` | fecha |  |
| 25 | `FECHA_INICIO_SOPORTE` | fecha |  |
| 26 | `FASE_JSON` | json |  |
| 27 | `KTM_NIVEL` | texto |  |
| 28 | `KTM_SUSP` | bool |  |
| 29 | `FIRMA_KINE` | texto | 👤 |
| 30 | `AUTOR_EMAIL` | email | 👤 |
| 31 | `TEXTO_EVO_DIA` | texto | ✍️ |
| 32 | `TEXTO_EVO_NOCHE` | texto | ✍️ |
| 33 | `ULTIMO_TURNO_KEY` | texto |  |
| 34 | `TIMELINE_JSON` | json | ✍️ |
| 35 | `KTR_DIA` | entero |  |
| 36 | `KTM_DIA` | texto |  |
| 37 | `PROC_DIA` | texto |  |
| 38 | `FIRMA_DIA` | texto | 👤 |
| 39 | `KEY_DIA` | texto |  |
| 40 | `KTR_NOCHE` | entero |  |
| 41 | `PROC_NOCHE` | texto |  |
| 42 | `FIRMA_NOCHE` | texto | 👤 |
| 43 | `KEY_NOCHE` | texto |  |
| 44 | `CHARLSON` | entero |  |
| 45 | `INGRESO_TIPO` | texto |  |
| 46 | `CAT_KINE` | entero |  |
| 47 | `CAT_RESP_PJE` | entero |  |
| 48 | `CAT_MOTOR_PJE` | entero |  |
| 49 | `CAT_RESP_NIVEL` | texto |  |
| 50 | `CAT_MOTOR_NIVEL` | texto |  |
| 51 | `ULT_COOP` | texto |  |
| 52 | `ULT_MRC` | entero |  |
| 53 | `ULT_MRC_FECHA` | texto |  |
| 54 | `ULT_FSS` | entero |  |
| 55 | `ULT_FSS_FECHA` | texto |  |
| 56 | `ULT_DINAMO` | decimal |  |
| 57 | `DISP_HME_FECHA` | texto |  |
| 58 | `DISP_HEPA_FECHA` | texto |  |
| 59 | `DISP_TC_FECHA` | texto |  |
| 60 | `DISP_HUMID_FECHA` | texto |  |
| 61 | `WEAN_PVE_JSON` | json |  |
| 62 | `WEAN_CAND_PVE` | bool |  |
| 63 | `RUT` | texto | 🔒 |
| 64 | `DISP_CONFIRMADO` | bool | 👤 |
| 65 | `APACHE2` | entero |  |
| 66 | `TQT_CALIBRE` | texto |  |
| 67 | `TS_INGRESO` | texto |  |
| 68 | `TS_INICIO_VA` | texto |  |
| 69 | `TS_INICIO_SOPORTE` | texto |  |
| 70 | `CORRECCIONES_JSON` | json | ✍️ |
| 71 | `ULT_PS` | decimal |  |
| 72 | `ULT_PIM` | decimal |  |
| 73 | `ULT_PIM_FECHA` | texto |  |
| 74 | `ULT_MRC_FIRMA` | texto | 👤 |
| 75 | `ULT_FSS_FIRMA` | texto | 👤 |
| 76 | `ULT_PIM_FIRMA` | texto | 👤 |
| 77 | `AET_ACTIVA` | bool |  |
| 78 | `AET_NIVEL` | texto |  |
| 79 | `AET_FECHA` | texto |  |
| 80 | `UPOT_ACTIVO` | bool |  |
| 81 | `UPOT_MEDIDAS` | texto |  |
| 82 | `UPOT_FECHA` | texto |  |
| 83 | `DISP_EDIT_JSON` | json |  |
| 84 | `HISTORIA_ENTREGA` | texto | ✍️ |
| 85 | `HISTORIA_FIRMA` | texto | 👤 |
| 86 | `HISTORIA_FECHA` | texto |  |
| 87 | `VA_PREV_DIAS` | entero |  |
| 88 | `TS_DATOS_VA` | texto |  |
| 89 | `METAS_JSON` | texto | ✍️ |
| 90 | `TS_METAS` | texto |  |
| 91 | `VA_KAPTUS_JSON` | texto |  |
| 92 | `COD_HOSPITAL` | texto | 🔒 |
| 93 | `RESIDENTE` | texto | 👤 |

</details>

#### PROCEDIMIENTOS (11 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_PROC` | texto |  |
| 2 | `ID_EVOLUCION` | texto |  |
| 3 | `ID_CAMA` | texto |  |
| 4 | `PATIENT_ID` | uuid |  |
| 5 | `FECHA` | fecha |  |
| 6 | `TURNO` | texto |  |
| 7 | `TIPO_PROC` | texto |  |
| 8 | `NOMBRE_PROC` | texto |  |
| 9 | `DESCRIPCION` | texto | ✍️ |
| 10 | `AUTOR_EMAIL` | email | 👤 |
| 11 | `TIMESTAMP` | ts |  |

#### TIMELINE (11 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_HITO` | texto |  |
| 2 | `ID_CAMA` | texto |  |
| 3 | `PATIENT_ID` | uuid |  |
| 4 | `FECHA` | fecha |  |
| 5 | `TURNO` | texto |  |
| 6 | `TIPO` | texto |  |
| 7 | `TEXTO` | texto | ✍️ |
| 8 | `AUTOR` | texto | 👤 |
| 9 | `AUTOR_EMAIL` | email | 👤 |
| 10 | `TIMESTAMP` | ts |  |
| 11 | `DATOS_JSON` | json | ✍️ |

#### ARCHIVO_PACIENTES (44 columnas)

<details><summary>Ver las 44 columnas</summary>

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_ARCHIVO` | texto |  |
| 2 | `PATIENT_ID` | uuid |  |
| 3 | `CAMA_ORIGEN` | texto |  |
| 4 | `COD_PACIENTE` | texto | 🔒 |
| 5 | `FECHA_INGRESO` | fecha |  |
| 6 | `FECHA_EGRESO` | fecha |  |
| 7 | `DIAS_TOTAL` | entero |  |
| 8 | `DIAS_VM_TOTAL` | entero |  |
| 9 | `DIAS_VA_TOTAL` | entero |  |
| 10 | `NOMBRE` | texto | 🔒 |
| 11 | `EDAD` | entero | 🔒 |
| 12 | `SEXO` | texto |  |
| 13 | `DIAGNOSTICO` | texto | 🔒 |
| 14 | `DIAG_REM` | texto | 🔒 |
| 15 | `MOTIVO_EGRESO` | texto |  |
| 16 | `DESTINO_EGRESO` | texto |  |
| 17 | `KTR_TOTAL` | entero |  |
| 18 | `TURNOS_VM` | entero |  |
| 19 | `TURNOS_KTM` | entero |  |
| 20 | `TURNOS_KTMC` | entero |  |
| 21 | `EXTUBACION_OK` | bool |  |
| 22 | `REINTUBACION` | bool |  |
| 23 | `BARTHEL_INGRESO` | entero |  |
| 24 | `BARTHEL_EGRESO` | entero |  |
| 25 | `FSS_EGRESO` | entero |  |
| 26 | `MRC_SS_EGRESO` | entero |  |
| 27 | `FIRMA_RESPONSABLE` | texto | 👤 |
| 28 | `AUTOR_EMAIL` | email | 👤 |
| 29 | `OBSERVACIONES` | texto | ✍️ |
| 30 | `TIMELINE_JSON` | json | ✍️ |
| 31 | `APNEA_JSON` | json |  |
| 32 | `BDT_JSON` | json |  |
| 33 | `FASE_FINAL` | texto |  |
| 34 | `DAUCI` | bool |  |
| 35 | `MRC_INTERP` | texto |  |
| 36 | `FSS_INTERP` | texto |  |
| 37 | `DINAMO_INTERP` | texto |  |
| 38 | `DINAMO_EGRESO` | decimal |  |
| 39 | `CPAX_EGRESO` | entero |  |
| 40 | `RUT` | texto | 🔒 |
| 41 | `APACHE2` | entero |  |
| 42 | `TS_INGRESO` | texto |  |
| 43 | `CORRECCIONES_JSON` | json | ✍️ |
| 44 | `DESEGRESO_JSON` | json | ✍️ |

</details>

#### VENTILADORES (18 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_VM` | texto |  |
| 2 | `NOMBRE` | texto |  |
| 3 | `MARCA` | texto |  |
| 4 | `MODELO` | texto |  |
| 5 | `NUM_SERIE` | texto |  |
| 6 | `NUM_INVENTARIO` | texto |  |
| 7 | `ANIO_ADQ` | entero |  |
| 8 | `UBIC_TIPO` | texto |  |
| 9 | `UBIC_DETALLE` | texto | ✍️ |
| 10 | `FECHA_UBICACION` | texto |  |
| 11 | `ESTADO` | texto |  |
| 12 | `ACTIVO` | bool |  |
| 13 | `OBS` | texto |  |
| 14 | `TIMESTAMP` | ts |  |
| 15 | `FECHA_MANT` | texto |  |
| 16 | `FECHA_MANT_PROX` | texto |  |
| 17 | `CATEGORIA` | texto |  |
| 18 | `EN_USO` | bool |  |

#### MOVIMIENTOS_VM (9 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_MOV` | texto |  |
| 2 | `ID_VM` | texto |  |
| 3 | `TIMESTAMP` | ts |  |
| 4 | `FECHA` | texto |  |
| 5 | `DESDE` | texto |  |
| 6 | `HACIA` | texto |  |
| 7 | `MOTIVO` | texto |  |
| 8 | `FIRMA` | texto | 👤 |
| 9 | `AUTOR_EMAIL` | email | 👤 |

#### FALLAS_VM (9 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_FALLA` | texto |  |
| 2 | `ID_VM` | texto |  |
| 3 | `NOMBRE_VM` | texto |  |
| 4 | `TIMESTAMP` | ts |  |
| 5 | `FECHA` | fecha |  |
| 6 | `DESCRIPCION` | texto | ✍️ |
| 7 | `FOTO_URL` | texto | ✍️ |
| 8 | `FIRMA` | texto | 👤 |
| 9 | `AUTOR_EMAIL` | email | 👤 |

#### STOCK_EQUIPOS (11 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_STOCK` | texto |  |
| 2 | `NOMBRE` | texto |  |
| 3 | `MARCA` | texto |  |
| 4 | `MODELO` | texto |  |
| 5 | `CATEGORIA` | texto |  |
| 6 | `CANTIDAD` | entero |  |
| 7 | `ESTADO` | texto |  |
| 8 | `ACTIVO` | bool |  |
| 9 | `OBS` | texto |  |
| 10 | `TIMESTAMP` | ts |  |
| 11 | `ASIGNACION_JSON` | json |  |

#### MOVIMIENTOS_STOCK (13 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_MOV` | texto |  |
| 2 | `ID_STOCK` | texto |  |
| 3 | `NOMBRE` | texto |  |
| 4 | `TIMESTAMP` | ts |  |
| 5 | `FECHA` | texto |  |
| 6 | `DELTA` | entero |  |
| 7 | `CANTIDAD_FINAL` | entero |  |
| 8 | `MOTIVO` | texto |  |
| 9 | `DETALLE` | texto | ✍️ |
| 10 | `FIRMA` | texto | 👤 |
| 11 | `AUTOR_EMAIL` | email | 👤 |
| 12 | `DESDE` | texto |  |
| 13 | `HACIA` | texto |  |

#### KINESIOLOGOS (12 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `FIRMA` | texto | 👤 |
| 2 | `NOMBRE` | texto | 👤 |
| 3 | `EMAIL` | email | 👤 |
| 4 | `APOYO` | bool |  |
| 5 | `ACTIVO` | bool |  |
| 6 | `TRATAMIENTO` | texto | 👤 |
| 7 | `CUMPLE` | texto | 👤 |
| 8 | `PIN_SAL` | texto | 👤 |
| 9 | `PIN_HUELLA` | texto | 👤 |
| 10 | `PIN_FALLIDOS` | entero | 👤 |
| 11 | `PIN_BLOQUEO_HASTA` | texto | 👤 |
| 12 | `PIN_TEMPORAL` | bool | 👤 |

#### ESTADISTICAS_REM (12 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `MES` | texto |  |
| 2 | `INGRESOS` | entero |  |
| 3 | `DIAS_CAMA` | entero |  |
| 4 | `TURNOS_VM` | entero |  |
| 5 | `TURNOS_KTM` | entero |  |
| 6 | `TURNOS_KTMC` | entero |  |
| 7 | `SUM_KTR` | entero |  |
| 8 | `KTR_PROM` | decimal |  |
| 9 | `DIAG_JSON` | json |  |
| 10 | `TEXTO_REM` | texto |  |
| 11 | `GENERADO_TS` | ts |  |
| 12 | `GENERADO_POR` | email | 👤 |

#### TURNOS (3 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `KEY` | texto |  |
| 2 | `DATA` | json |  |
| 3 | `TIMESTAMP` | ts |  |

#### INDICADORES_HISTORICO (15 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `MES` | texto |  |
| 2 | `FUENTE` | texto |  |
| 3 | `PACIENTE_DIAS` | entero |  |
| 4 | `DIAS_VM` | entero |  |
| 5 | `EXTUBACIONES` | entero |  |
| 6 | `REINTUB_48H` | entero |  |
| 7 | `REINTUB_24H` | entero |  |
| 8 | `AUTOEXTUBACIONES` | entero |  |
| 9 | `FUERA_PROTOCOLO` | entero |  |
| 10 | `PVE` | entero |  |
| 11 | `TQT` | entero |  |
| 12 | `ATENCIONES` | entero |  |
| 13 | `EGRESOS` | entero |  |
| 14 | `FALLECIDOS` | entero |  |
| 15 | `NOTAS` | texto | ✍️ |

#### REINTUBACIONES (17 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_REINTUB` | texto |  |
| 2 | `PATIENT_ID` | uuid |  |
| 3 | `TIMESTAMP` | ts |  |
| 4 | `FECHA` | fecha |  |
| 5 | `TURNO` | texto |  |
| 6 | `ID_CAMA` | texto |  |
| 7 | `ID_EVOLUCION` | texto |  |
| 8 | `NOMBRE` | texto | 🔒 |
| 9 | `COD_PACIENTE` | texto | 🔒 |
| 10 | `DIAGNOSTICO` | texto | 🔒 |
| 11 | `TIPO_DESVINCULACION` | texto |  |
| 12 | `MOTIVO` | texto |  |
| 13 | `SOPORTE_PREVIO` | texto |  |
| 14 | `TIEMPO_EXTUBADO` | texto |  |
| 15 | `HORA_REINTUBACION` | texto |  |
| 16 | `KINESIOLOGO` | texto | 👤 |
| 17 | `AUTOR_EMAIL` | email | 👤 |

#### ENTREGAS_TURNO (13 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID` | texto |  |
| 2 | `TIMESTAMP` | ts |  |
| 3 | `FECHA` | fecha |  |
| 4 | `TURNO` | texto |  |
| 5 | `KINE_ENTREGA` | texto | 👤 |
| 6 | `KINE_RECIBE` | texto | 👤 |
| 7 | `AUTOR_EMAIL` | email | 👤 |
| 8 | `CAMAS_N` | entero |  |
| 9 | `OCUPADAS` | entero |  |
| 10 | `EN_VM` | entero |  |
| 11 | `CAMAS_IDS` | texto |  |
| 12 | `NOTAS` | texto | ✍️ |
| 13 | `SNAPSHOT_JSON` | json | ✍️ |

#### SUGERENCIAS (7 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID` | texto |  |
| 2 | `TIMESTAMP` | ts |  |
| 3 | `FIRMA` | texto | 👤 |
| 4 | `AUTOR_EMAIL` | email | 👤 |
| 5 | `TEXTO` | texto | ✍️ |
| 6 | `ESTADO` | texto |  |
| 7 | `NOTA_COORD` | texto |  |

#### AUDIT_LOG (9 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID` | texto |  |
| 2 | `TIMESTAMP` | ts |  |
| 3 | `USUARIO_EMAIL` | email | 👤 |
| 4 | `FIRMA` | texto | 👤 |
| 5 | `ACCION` | texto |  |
| 6 | `ENTIDAD` | texto |  |
| 7 | `ID_ENTIDAD` | texto |  |
| 8 | `PATIENT_ID` | uuid |  |
| 9 | `RESUMEN` | texto |  |

#### IMPORTAR (9 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `CAMA` | texto |  |
| 2 | `NOMBRE` | texto | 🔒 |
| 3 | `EDAD` | texto | 🔒 |
| 4 | `SEXO` | texto |  |
| 5 | `FECHA_INGRESO` | texto |  |
| 6 | `DIAGNOSTICO` | texto | 🔒 |
| 7 | `DIAG_REM` | texto | 🔒 |
| 8 | `VIA_SOPORTE` | texto |  |
| 9 | `TALLA` | texto |  |

#### NOTIFICACIONES (9 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_NOTIF` | texto |  |
| 2 | `TS` | ts |  |
| 3 | `FECHA` | texto |  |
| 4 | `TIPO` | texto |  |
| 5 | `TITULO` | texto |  |
| 6 | `DETALLE` | texto | ✍️ |
| 7 | `REF_CAMA` | texto |  |
| 8 | `AUTOR` | texto | 👤 |
| 9 | `ORIGEN_ID` | texto |  |

#### GSA_IMPORTADAS (30 columnas)

<details><summary>Ver las 30 columnas</summary>

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_GSA` | texto |  |
| 2 | `PATIENT_ID` | uuid |  |
| 3 | `ID_CAMA` | texto |  |
| 4 | `FECHA` | texto |  |
| 5 | `HORA` | texto |  |
| 6 | `TURNO_KEY` | texto |  |
| 7 | `PH` | decimal |  |
| 8 | `PACO2` | decimal |  |
| 9 | `PAO2` | decimal |  |
| 10 | `HCO3` | decimal |  |
| 11 | `EB` | decimal |  |
| 12 | `SATO2` | decimal |  |
| 13 | `FIO2` | decimal |  |
| 14 | `PAFI` | decimal |  |
| 15 | `LACTATO` | decimal |  |
| 16 | `HB` | decimal |  |
| 17 | `HTO` | decimal |  |
| 18 | `PLAQUETAS` | decimal |  |
| 19 | `INR` | decimal |  |
| 20 | `K` | decimal |  |
| 21 | `NA` | decimal |  |
| 22 | `GLICEMIA` | decimal |  |
| 23 | `PCR` | decimal |  |
| 24 | `ARCHIVO` | texto | ✍️ |
| 25 | `ARCHIVO_ID` | texto |  |
| 26 | `PETICION` | texto | ✍️ |
| 27 | `TS_IMPORT` | ts |  |
| 28 | `ESTADO` | texto |  |
| 29 | `DETALLE` | texto | ✍️ |
| 30 | `LEUCOCITOS` | decimal |  |

</details>

#### PLANTILLAS_EVOLUCION (9 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID` | texto |  |
| 2 | `DUENO` | texto | 👤 |
| 3 | `CASO` | texto |  |
| 4 | `NOMBRE` | texto |  |
| 5 | `CUERPO` | texto | ✍️ |
| 6 | `ACTIVO` | bool |  |
| 7 | `ORDEN` | entero |  |
| 8 | `ACTUALIZADO` | ts |  |
| 9 | `ACTUALIZADO_POR` | texto | 👤 |

#### EVALUACIONES (13 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_EVAL` | texto |  |
| 2 | `PATIENT_ID` | uuid |  |
| 3 | `ID_CAMA` | texto |  |
| 4 | `FECHA` | fecha |  |
| 5 | `TURNO` | texto |  |
| 6 | `ESCALA` | texto |  |
| 7 | `TOTAL` | texto |  |
| 8 | `ITEMS_JSON` | json | ✍️ |
| 9 | `FIRMA` | texto | 👤 |
| 10 | `ORIGEN` | texto |  |
| 11 | `ID_EVOLUCION` | texto |  |
| 12 | `ANULADA` | bool |  |
| 13 | `TIMESTAMP` | ts |  |

#### CHECK_EQUIPOS (11 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_CHECK` | texto |  |
| 2 | `TURNO_KEY` | texto |  |
| 3 | `FECHA` | texto |  |
| 4 | `TURNO` | texto |  |
| 5 | `ID_CAMA` | texto |  |
| 6 | `HORA` | texto |  |
| 7 | `FIRMA` | texto | 👤 |
| 8 | `AUTOR_EMAIL` | email | 👤 |
| 9 | `ESTADO` | texto |  |
| 10 | `DETALLE_JSON` | json | ✍️ |
| 11 | `TIMESTAMP` | ts |  |

#### KAPTUS_CONTROLES (12 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_CONTROL` | texto |  |
| 2 | `ID_CAMA` | texto |  |
| 3 | `PATIENT_ID` | texto |  |
| 4 | `FECHA` | texto |  |
| 5 | `TURNO` | texto |  |
| 6 | `TURNO_KEY` | texto |  |
| 7 | `HORA_TOMA` | texto |  |
| 8 | `FIRMA` | texto | 👤 |
| 9 | `ESTADO` | texto |  |
| 10 | `DATOS_JSON` | json | ✍️ |
| 11 | `EVENTOS_JSON` | json | ✍️ |
| 12 | `RECIBIDO_EN` | ts |  |

#### KAPTUS_EVENTOS (12 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_EVENTO` | texto |  |
| 2 | `ID_CAMA` | texto |  |
| 3 | `PATIENT_ID` | texto |  |
| 4 | `FECHA` | texto |  |
| 5 | `TURNO` | texto |  |
| 6 | `TURNO_KEY` | texto |  |
| 7 | `HORA` | texto |  |
| 8 | `CODIGO` | texto |  |
| 9 | `FIRMA` | texto | 👤 |
| 10 | `ESTADO` | texto |  |
| 11 | `DATOS_JSON` | json | ✍️ |
| 12 | `RECIBIDO_EN` | ts |  |

#### EVOLUCIONES y EVOLUCIONES_ARCHIVO (396 columnas cada una)

Las dos hojas tienen **exactamente las mismas 396 columnas** (`EVOLUCIONES_ARCHIVO` guarda lo que sale de la hoja viva al archivar; ambas usan `_COLS_EVOLUCIONES`). Tienen 3 filas de encabezado. Una fila = una evolución de un turno de un paciente (clave natural: cama + turno + episodio).

Familias por prefijo (el prefijo es lo que va antes del primer `_`; no es una regla del sistema, es solo para agrupar):

| Prefijo | Cols | Qué guarda (mi lectura, sin leer todas las reglas) | Marcas |
|---|---|---|---|
| ID | 2 | Identificadores de la fila (ID_EVOLUCION, ID_CAMA) |  |
| PATIENT | 1 | Id del episodio (PATIENT_ID) |  |
| COD | 1 | Código del paciente | 🔒 |
| TURNO | 2 | Turno y clave de turno |  |
| FECHA | 4 | Fechas (turno, inicio de VM/VNI/TQT) |  |
| ES | 2 | Banderas ingreso/reingreso |  |
| TIMESTAMP | 1 | Hora de guardado |  |
| AUTOR | 1 | Autor (correo) | 👤 |
| DIA | 1 | Día de estadía |  |
| DIAS | 5 | Días de VM, VA, VNI previos |  |
| PAC | 15 | Snapshot del paciente (nombre, edad, diagnóstico, talla, Barthel…) | 🔒 |
| FASE | 1 | Fase clínica |  |
| SED | 13 | Sedación y conciencia (SAS, S5Q, CAM-ICU, Glasgow, BNM) |  |
| HEMO | 14 | Hemodinamia y signos vitales (FC, PA, PAM, PIC, DVA, arritmia) |  |
| EX | 5 | Examen físico (murmullo, ruidos, cultivo) |  |
| VENT | 43 | Vía aérea, soporte, modo y parámetros ventilatorios, oxigenoterapia (litros, temperatura), cuff |  |
| VA | 2 | Vía aérea externa |  |
| TOT | 3 | Tubo endotraqueal |  |
| N | 1 | Nº de reintubaciones |  |
| CALC | 7 | Cálculos (ml/kg, driving pressure, Tobin, etc.) |  |
| KTM | 29 | Kinesiterapia motora (niveles, EMS, Borg, suspensión) |  |
| RESP | 25 | Kinesiología respiratoria (secreciones, aspiración, técnicas) |  |
| PVE | 7 | Prueba de ventilación espontánea | ✍️ |
| EXT | 13 | Extubación | ✍️ |
| DECAN | 8 | Decanulación | ✍️ |
| AET | 2 | Adecuación del esfuerzo terapéutico |  |
| MUE | 5 | Muestras |  |
| EVAL | 38 | Evaluaciones funcionales (MRC, FSS, dinamometría, PIM, ecografía…) |  |
| APNEA | 3 | Test de apnea |  |
| BDT | 2 | Balance / BDT |  |
| PROC | 10 | Procedimientos (imagen, pabellón, RCP…) | ✍️ |
| PLAN | 4 | Plan, pendientes y firma | ✍️👤 |
| TEXTO | 4 | Texto de la evolución (generado y manual) | ✍️ |
| REINTUB | 17 | Reintubación |  |
| INTUB | 25 | Intubación y parámetros pre/post | ✍️ |
| LAB | 6 | Laboratorio / gases del turno |  |
| CPAX | 11 | CPAx |  |
| FILTRO | 1 | Filtros |  |
| UPOT | 2 | Upot (movilización) |  |
| DISP | 3 | Dispositivos (fechas de HME, HEPA, humidificador) |  |
| LEGACY | 1 | Campo legado |  |
| TQT | 18 | Traqueostomía (cambio, técnica, parámetros) | ✍️ |
| BARTHEL | 1 | Barthel |  |
| CHARLSON | 1 | Charlson |  |
| CAT | 5 | Categorización SOCHIMI |  |
| EDU | 1 | Educación |  |
| GSA | 11 | Gasometría |  |
| DESVINC | 8 | Desvinculación y reconexión de VM | ✍️ |
| VFON | 4 | Voz / fonación | ✍️ |
| PRONO | 2 | Prono |  |
| SUPINO | 1 | Supinación |  |
| NEURO | 3 | Neuro (DVE, PIC) |  |
| ANOTACIONES | 1 | Anotaciones del turno | ✍️ |

Total: 396 columnas en 53 familias.

<details><summary>Ver las 396 columnas completas (en orden de la hoja)</summary>

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_EVOLUCION` | texto |  |
| 2 | `ID_CAMA` | texto |  |
| 3 | `PATIENT_ID` | uuid |  |
| 4 | `COD_PACIENTE` | texto | 🔒 |
| 5 | `TURNO_KEY` | texto |  |
| 6 | `FECHA` | fecha |  |
| 7 | `TURNO` | texto |  |
| 8 | `ES_INGRESO` | bool |  |
| 9 | `ES_REINGRESO` | bool |  |
| 10 | `TIMESTAMP` | ts |  |
| 11 | `AUTOR_EMAIL` | email | 👤 |
| 12 | `DIA_ESTADIA` | entero |  |
| 13 | `DIAS_VM` | entero |  |
| 14 | `DIAS_VA` | entero |  |
| 15 | `PAC_NOMBRE` | texto | 🔒 |
| 16 | `PAC_COD` | texto | 🔒 |
| 17 | `PAC_EDAD` | entero | 🔒 |
| 18 | `PAC_SEXO` | texto |  |
| 19 | `PAC_TALLA` | decimal |  |
| 20 | `PAC_PESO_IDEAL` | decimal |  |
| 21 | `PAC_BARTHEL` | entero |  |
| 22 | `PAC_ECF` | texto |  |
| 23 | `PAC_DIAGNOSTICO` | texto | 🔒 |
| 24 | `PAC_DIAG_REM` | texto | 🔒 |
| 25 | `PAC_AISLAMIENTO` | bool |  |
| 26 | `PAC_AISL_MICRO` | texto |  |
| 27 | `PAC_AISL_LISTA` | json |  |
| 28 | `FASE_JSON` | json |  |
| 29 | `SED_TIPO` | texto |  |
| 30 | `SED_SAS` | texto |  |
| 31 | `SED_S5Q` | texto |  |
| 32 | `SED_COOPERACION` | texto |  |
| 33 | `SED_CAM_ICU` | texto |  |
| 34 | `SED_GCS_O` | entero |  |
| 35 | `SED_GCS_V` | entero |  |
| 36 | `SED_GCS_M` | entero |  |
| 37 | `SED_GCS_TOT` | entero |  |
| 38 | `SED_BNM` | bool |  |
| 39 | `HEMO_ESTADO` | texto |  |
| 40 | `HEMO_DVA` | texto |  |
| 41 | `HEMO_MULTI_DVA` | bool |  |
| 42 | `HEMO_NUM_DVA` | entero |  |
| 43 | `HEMO_TENDENCIA` | bool |  |
| 44 | `HEMO_TEND_TIPO` | texto |  |
| 45 | `EX_MP` | texto |  |
| 46 | `EX_RUIDOS` | texto |  |
| 47 | `EX_RUIDOS_LOC` | texto |  |
| 48 | `VENT_VIA_AEREA` | texto |  |
| 49 | `VA_EXTERNO` | bool |  |
| 50 | `VA_EXTERNO_DIAS` | entero |  |
| 51 | `VENT_TOT_NUM` | texto |  |
| 52 | `VENT_TOT_CM` | texto |  |
| 53 | `TOT_FIJACION` | texto |  |
| 54 | `VENT_TQT_TIPO` | texto |  |
| 55 | `VENT_TQT_CALIBRE` | texto |  |
| 56 | `FECHA_INICIO_TQT` | fecha |  |
| 57 | `VENT_SOPORTE` | texto |  |
| 58 | `VENT_MODO` | texto |  |
| 59 | `VENT_ADAPTADO` | texto |  |
| 60 | `VENT_H_ACTIVA` | bool |  |
| 61 | `DIAS_VM_PREVIOS` | entero |  |
| 62 | `FECHA_INICIO_VM` | fecha |  |
| 63 | `DIAS_VNI_PREVIOS` | entero |  |
| 64 | `FECHA_INICIO_VNI` | fecha |  |
| 65 | `N_REINTUB` | entero |  |
| 66 | `VENT_VT` | decimal |  |
| 67 | `VENT_FR` | decimal |  |
| 68 | `VENT_PEEP` | decimal |  |
| 69 | `VENT_PMAX` | decimal |  |
| 70 | `VENT_PMEDIA` | decimal |  |
| 71 | `VENT_PPL` | decimal |  |
| 72 | `VENT_AUTOPEEP` | decimal |  |
| 73 | `VENT_PINSP` | decimal |  |
| 74 | `VENT_PS` | decimal |  |
| 75 | `VENT_IPAP` | decimal |  |
| 76 | `VENT_EPAP` | decimal |  |
| 77 | `VENT_IPAP_MIN` | decimal |  |
| 78 | `VENT_IPAP_MAX` | decimal |  |
| 79 | `VENT_VT_ASEG` | decimal |  |
| 80 | `VENT_FLUJO` | decimal |  |
| 81 | `VENT_TI` | decimal |  |
| 82 | `VENT_FIO2` | decimal |  |
| 83 | `VENT_SPO2` | decimal |  |
| 84 | `VENT_TEMP` | decimal |  |
| 85 | `VENT_LITROS` | decimal |  |
| 86 | `VENT_PMUSC` | decimal |  |
| 87 | `VENT_P01` | decimal |  |
| 88 | `VENT_DPOCC` | decimal |  |
| 89 | `VENT_RISETIME` | decimal |  |
| 90 | `VENT_CAB_RSS` | texto |  |
| 91 | `VENT_CAB_RSS_DESC` | texto |  |
| 92 | `CALC_ML_KG` | texto |  |
| 93 | `CALC_VOL_MIN` | texto |  |
| 94 | `CALC_IE` | texto |  |
| 95 | `CALC_DP` | texto |  |
| 96 | `CALC_CESR` | texto |  |
| 97 | `CALC_TOBIN` | texto |  |
| 98 | `CALC_IROX` | texto |  |
| 99 | `KTM_REALIZADA` | bool |  |
| 100 | `KTM_SUSPENDIDA` | bool |  |
| 101 | `KTM_NO_REALIZADA` | bool |  |
| 102 | `KTM_NO_RAZON` | texto |  |
| 103 | `KTM_NO_COMENTARIO` | texto |  |
| 104 | `KTM_CONTRA_TIPO` | texto |  |
| 105 | `KTM_CONTRA_CAT` | texto |  |
| 106 | `KTM_CONTRA_RAZON` | texto |  |
| 107 | `KTM_CONTRA_MANUAL` | texto |  |
| 108 | `KTM_NIVEL_KTR` | texto |  |
| 109 | `KTM_ASISTENCIA` | texto |  |
| 110 | `KTM_TIEMPO_MIN` | entero |  |
| 111 | `KTM_ALERTA` | bool |  |
| 112 | `KTM_ALERTA_CAT` | texto |  |
| 113 | `KTM_ALERTA_RAZ` | texto |  |
| 114 | `KTM_UMA` | texto |  |
| 115 | `KTM_IMT` | bool |  |
| 116 | `KTM_IMT_FREQ` | texto |  |
| 117 | `KTM_IMT_INT` | texto |  |
| 118 | `KTM_IMT_T` | texto |  |
| 119 | `KTM_IMT_DES` | texto |  |
| 120 | `RESP_KTR_CANT` | entero |  |
| 121 | `RESP_SIN_KTR` | bool |  |
| 122 | `RESP_SOF` | bool |  |
| 123 | `RESP_SNF` | bool |  |
| 124 | `RESP_SET` | bool |  |
| 125 | `RESP_ATOS` | bool |  |
| 126 | `RESP_INHALO` | bool |  |
| 127 | `RESP_SECR_QTY` | texto |  |
| 128 | `RESP_SECR_CAR` | texto |  |
| 129 | `RESP_SECR_REOL` | texto |  |
| 130 | `RESP_CULT_FECHAS` | texto |  |
| 131 | `RESP_CULT_OBJ` | texto |  |
| 132 | `RESP_POS_SED` | bool |  |
| 133 | `RESP_POS_DCLD` | bool |  |
| 134 | `RESP_POS_DCLI` | bool |  |
| 135 | `RESP_POS_PRONO` | bool |  |
| 136 | `RESP_POS_SUPINO` | bool |  |
| 137 | `RESP_POS_LIBRE` | texto |  |
| 138 | `RESP_PRONO_TS` | texto |  |
| 139 | `RESP_SUPINO_TS` | texto |  |
| 140 | `RESP_PRONO_HORA` | texto |  |
| 141 | `RESP_SUPINO_HORA` | texto |  |
| 142 | `PVE_RESULTADO` | texto |  |
| 143 | `PVE_FR_MOTIVOS` | json |  |
| 144 | `PVE_SC_RAZON` | texto |  |
| 145 | `PVE_VAL` | texto |  |
| 146 | `EXT_OCURRIO` | bool |  |
| 147 | `EXT_HORA` | texto |  |
| 148 | `EXT_TS` | json |  |
| 149 | `EXT_TIPO` | texto |  |
| 150 | `EXT_MOTIVO` | texto |  |
| 151 | `EXT_POST_DET` | texto | ✍️ |
| 152 | `EXT_REINTUB` | bool |  |
| 153 | `EXT_REINTUB_RAZ` | texto |  |
| 154 | `EXT_PE_VA` | texto |  |
| 155 | `EXT_PE_SOP` | texto |  |
| 156 | `EXT_PE_MODO` | texto |  |
| 157 | `DECAN_OCURRIO` | bool |  |
| 158 | `DECAN_HORA` | texto |  |
| 159 | `DECAN_TIPO` | texto |  |
| 160 | `DECAN_QUEDA_DISP` | texto |  |
| 161 | `DECAN_QUEDA_FLUJO` | texto |  |
| 162 | `DECAN_QUEDA_SPO2` | texto |  |
| 163 | `DECAN_DET` | texto | ✍️ |
| 164 | `DECAN_RECANUL` | bool |  |
| 165 | `VENT_VIA_AEREA_FINAL` | texto |  |
| 166 | `VENT_SOPORTE_FINAL` | texto |  |
| 167 | `VENT_MODO_FINAL` | texto |  |
| 168 | `AET_ACTIVA` | bool |  |
| 169 | `AET_NIVEL` | texto |  |
| 170 | `MUE_REALIZADAS` | bool |  |
| 171 | `MUE_TIPOS_JSON` | json |  |
| 172 | `MUE_RESULTADOS_JSON` | json |  |
| 173 | `EX_CULT_RESULTADO` | texto |  |
| 174 | `EVAL_FECHA` | fecha |  |
| 175 | `EVAL_T_REALIZAR` | bool |  |
| 176 | `EVAL_NIVEL_MOTOR` | texto |  |
| 177 | `EVAL_T_MRC` | entero |  |
| 178 | `EVAL_T_DINAMO` | decimal |  |
| 179 | `EVAL_T_FSS` | entero |  |
| 180 | `EVAL_T_PIM` | decimal |  |
| 181 | `EVAL_T_PEM` | decimal |  |
| 182 | `EVAL_T_FEM` | decimal |  |
| 183 | `EVAL_T_GROSOR` | decimal |  |
| 184 | `EVAL_T_HALLAZGOS` | texto |  |
| 185 | `EVAL_T_PMANT_VA` | texto |  |
| 186 | `APNEA_JSON` | json |  |
| 187 | `APNEA_ULTIMO` | texto |  |
| 188 | `BDT_JSON` | json |  |
| 189 | `BDT_ULTIMO` | texto |  |
| 190 | `PROC_JSON` | json | ✍️ |
| 191 | `PROC_RESUMEN` | texto | ✍️ |
| 192 | `PROC_CANTIDAD` | entero |  |
| 193 | `PLAN_PLANES` | texto | ✍️ |
| 194 | `PLAN_NOTA_TURNO` | texto | ✍️ |
| 195 | `PLAN_FIRMA_KINE` | texto | 👤 |
| 196 | `TEXTO_GENERADO` | texto | ✍️ |
| 197 | `TEXTO_AUTO` | texto | ✍️ |
| 198 | `TEXTO_MANUAL` | bool |  |
| 199 | `REINTUB_HORA` | texto |  |
| 200 | `INTUB_OCURRIO` | bool |  |
| 201 | `INTUB_HORA` | texto |  |
| 202 | `INTUB_DET` | texto | ✍️ |
| 203 | `REINTUB_SOP_PREV` | texto |  |
| 204 | `EVAL_T_CUAD_D` | decimal |  |
| 205 | `EVAL_T_CUAD_I` | decimal |  |
| 206 | `EVAL_T_HECKMATT` | texto |  |
| 207 | `EVAL_T_FED_D` | decimal |  |
| 208 | `EVAL_T_FED_I` | decimal |  |
| 209 | `EVAL_T_EXC_D` | decimal |  |
| 210 | `EVAL_T_EXC_I` | decimal |  |
| 211 | `PAC_CHARLSON` | entero |  |
| 212 | `PAC_INGRESO_TIPO` | texto |  |
| 213 | `EXT_VISAGE` | entero |  |
| 214 | `EXT_SCORE_VA` | entero |  |
| 215 | `LAB_PH` | decimal |  |
| 216 | `LAB_PACO2` | decimal |  |
| 217 | `LAB_PAO2` | decimal |  |
| 218 | `LAB_HCO3` | decimal |  |
| 219 | `LAB_LACTATO` | decimal |  |
| 220 | `LAB_PAFI` | decimal |  |
| 221 | `HEMO_FC` | texto |  |
| 222 | `HEMO_PA` | texto |  |
| 223 | `HEMO_PAM` | entero |  |
| 224 | `HEMO_PIC` | entero |  |
| 225 | `HEMO_PPC` | entero |  |
| 226 | `KTM_BORG` | texto |  |
| 227 | `MUE_HORA_TOMA` | texto |  |
| 228 | `MUE_CON_ATB` | bool |  |
| 229 | `VENT_FECHA_FILTRO` | texto |  |
| 230 | `VENT_FECHA_SONDA` | texto |  |
| 231 | `EVAL_FSS_IT1` | entero |  |
| 232 | `EVAL_FSS_IT2` | entero |  |
| 233 | `EVAL_FSS_IT3` | entero |  |
| 234 | `EVAL_FSS_IT4` | entero |  |
| 235 | `EVAL_FSS_IT5` | entero |  |
| 236 | `EVAL_MRC_D1` | entero |  |
| 237 | `EVAL_MRC_D2` | entero |  |
| 238 | `EVAL_MRC_D3` | entero |  |
| 239 | `EVAL_MRC_D4` | entero |  |
| 240 | `EVAL_MRC_D5` | entero |  |
| 241 | `EVAL_MRC_D6` | entero |  |
| 242 | `EVAL_MRC_I1` | entero |  |
| 243 | `EVAL_MRC_I2` | entero |  |
| 244 | `EVAL_MRC_I3` | entero |  |
| 245 | `EVAL_MRC_I4` | entero |  |
| 246 | `EVAL_MRC_I5` | entero |  |
| 247 | `EVAL_MRC_I6` | entero |  |
| 248 | `CPAX_IT1` | entero |  |
| 249 | `CPAX_IT2` | entero |  |
| 250 | `CPAX_IT3` | entero |  |
| 251 | `CPAX_IT4` | entero |  |
| 252 | `CPAX_IT5` | entero |  |
| 253 | `CPAX_IT6` | entero |  |
| 254 | `CPAX_IT7` | entero |  |
| 255 | `CPAX_IT8` | entero |  |
| 256 | `CPAX_IT9` | entero |  |
| 257 | `CPAX_IT10` | entero |  |
| 258 | `CPAX_TOTAL` | entero |  |
| 259 | `EX_RUIDOS_JSON` | json |  |
| 260 | `FILTRO_TIPO` | texto |  |
| 261 | `REINTUB_TOT_N` | texto |  |
| 262 | `REINTUB_TOT_CM` | texto |  |
| 263 | `REINTUB_MODO` | texto |  |
| 264 | `REINTUB_PARAMS` | texto |  |
| 265 | `EVAL_DEGLUCION` | texto |  |
| 266 | `APNEA_TEST` | texto |  |
| 267 | `UPOT_ACTIVO` | bool |  |
| 268 | `UPOT_MEDIDAS` | bool |  |
| 269 | `INTUB_SOP_PREVIO` | texto |  |
| 270 | `TOT_CAMBIO` | bool |  |
| 271 | `DISP_HME_FECHA` | texto |  |
| 272 | `DISP_HEPA_FECHA` | texto |  |
| 273 | `DISP_HUMID_FECHA` | texto |  |
| 274 | `LEGACY_IPAP_MAX_DUP` | decimal |  |
| 275 | `TOT_CAMBIO_MOTIVO` | texto |  |
| 276 | `TQT_CAMBIO` | bool |  |
| 277 | `TQT_CAMBIO_MOTIVO` | texto |  |
| 278 | `TQT_OCURRIO` | bool |  |
| 279 | `TQT_HORA` | texto |  |
| 280 | `TQT_TECNICA` | texto |  |
| 281 | `TQT_DET` | texto | ✍️ |
| 282 | `BARTHEL_JSON` | json |  |
| 283 | `CHARLSON_JSON` | json |  |
| 284 | `CAT_KINE` | entero |  |
| 285 | `CAT_RESP_PJE` | entero |  |
| 286 | `CAT_MOTOR_PJE` | entero |  |
| 287 | `CAT_RESP_NIVEL` | texto |  |
| 288 | `CAT_MOTOR_NIVEL` | texto |  |
| 289 | `KTM_EMS` | bool |  |
| 290 | `PLAN_PENDIENTES` | json | ✍️ |
| 291 | `HEMO_ARRITMIA` | bool |  |
| 292 | `HEMO_ARRITMIA_TIPO` | texto |  |
| 293 | `HEMO_META_PAM` | bool |  |
| 294 | `KTM_EMS_FREQ` | texto |  |
| 295 | `KTM_EMS_INT` | texto |  |
| 296 | `KTM_EMS_PULSO` | texto |  |
| 297 | `KTM_EMS_T` | texto |  |
| 298 | `KTM_EMS_GRUPO` | texto |  |
| 299 | `EVAL_IMS` | texto |  |
| 300 | `VENT_PAFI` | decimal |  |
| 301 | `KTM_CANT` | entero |  |
| 302 | `EDU_REALIZADA` | bool |  |
| 303 | `VENT_CUFF_EST` | texto |  |
| 304 | `VENT_CUFF_CMH2O` | decimal |  |
| 305 | `PVE_SC_DET` | texto | ✍️ |
| 306 | `GSA_TOMADA` | bool |  |
| 307 | `GSA_HORA` | texto |  |
| 308 | `GSA_PH` | decimal |  |
| 309 | `GSA_PAO2` | decimal |  |
| 310 | `GSA_PACO2` | decimal |  |
| 311 | `GSA_HCO3` | decimal |  |
| 312 | `GSA_EB` | decimal |  |
| 313 | `GSA_LACTATO` | decimal |  |
| 314 | `GSA_SAO2` | decimal |  |
| 315 | `GSA_FIO2` | decimal |  |
| 316 | `GSA_INTERP` | texto |  |
| 317 | `DESVINC_OCURRIO` | bool |  |
| 318 | `DESVINC_HORA` | texto |  |
| 319 | `DESVINC_A` | texto |  |
| 320 | `DESVINC_RECONEXION` | bool |  |
| 321 | `DESVINC_HORA_RECON` | texto |  |
| 322 | `DESVINC_HORAS` | decimal |  |
| 323 | `DESVINC_MOTIVO` | texto |  |
| 324 | `DESVINC_DET` | texto | ✍️ |
| 325 | `VFON_USADA` | bool |  |
| 326 | `VFON_MIN` | entero |  |
| 327 | `VFON_TOL` | texto |  |
| 328 | `VFON_DET` | texto | ✍️ |
| 329 | `INTUB_VA_PREVIA` | texto |  |
| 330 | `INTUB_MODO_PREVIO` | texto |  |
| 331 | `INTUB_VA_POST` | texto |  |
| 332 | `INTUB_SOP_POST` | texto |  |
| 333 | `INTUB_MODO_POST` | texto |  |
| 334 | `INTUB_TOT_N` | texto |  |
| 335 | `INTUB_TOT_CM` | texto |  |
| 336 | `INTUB_VT` | decimal |  |
| 337 | `INTUB_FR` | decimal |  |
| 338 | `INTUB_PEEP` | decimal |  |
| 339 | `INTUB_FIO2` | decimal |  |
| 340 | `INTUB_SPO2` | decimal |  |
| 341 | `TQT_SOP_POST` | texto |  |
| 342 | `TQT_MODO_POST` | texto |  |
| 343 | `TQT_PARAMS` | texto |  |
| 344 | `INTUB_PMAX` | decimal |  |
| 345 | `INTUB_PPL` | decimal |  |
| 346 | `INTUB_PMEDIA` | decimal |  |
| 347 | `INTUB_AUTOPEEP` | decimal |  |
| 348 | `INTUB_PS` | decimal |  |
| 349 | `INTUB_PINSP` | decimal |  |
| 350 | `INTUB_FLUJO` | decimal |  |
| 351 | `INTUB_TI` | decimal |  |
| 352 | `INTUB_PAFI` | decimal |  |
| 353 | `PROC_IMAGEN` | bool |  |
| 354 | `PROC_PABELLON` | bool |  |
| 355 | `PROC_ASIST_MED` | bool |  |
| 356 | `PROC_RCP` | bool |  |
| 357 | `PROC_RCP_CICLOS` | entero |  |
| 358 | `PROC_RCP_HORA` | texto |  |
| 359 | `PROC_RCP_DET` | texto | ✍️ |
| 360 | `REINTUB_SOP_POST` | texto |  |
| 361 | `REINTUB_VT` | decimal |  |
| 362 | `REINTUB_FR` | decimal |  |
| 363 | `REINTUB_PEEP` | decimal |  |
| 364 | `REINTUB_FIO2` | decimal |  |
| 365 | `REINTUB_SPO2` | decimal |  |
| 366 | `REINTUB_PMAX` | decimal |  |
| 367 | `REINTUB_PPL` | decimal |  |
| 368 | `REINTUB_AUTOPEEP` | decimal |  |
| 369 | `REINTUB_PS` | decimal |  |
| 370 | `REINTUB_PAFI` | decimal |  |
| 371 | `TQT_VT` | decimal |  |
| 372 | `TQT_FR` | decimal |  |
| 373 | `TQT_PEEP` | decimal |  |
| 374 | `TQT_FIO2` | decimal |  |
| 375 | `TQT_SPO2` | decimal |  |
| 376 | `TQT_PMAX` | decimal |  |
| 377 | `TQT_PPL` | decimal |  |
| 378 | `TQT_PS` | decimal |  |
| 379 | `TQT_PAFI` | decimal |  |
| 380 | `TEXTO_BLOQUES` | texto | ✍️ |
| 381 | `RESP_PRONO_EVENTO` | bool |  |
| 382 | `RESP_SUPINO_EVENTO` | bool |  |
| 383 | `PRONO_INICIO_TS` | texto |  |
| 384 | `SUPINO_TS` | texto |  |
| 385 | `PRONO_HORAS` | decimal |  |
| 386 | `DIAS_VNI` | entero |  |
| 387 | `RESP_SNT` | bool |  |
| 388 | `SED_SAS_META` | texto |  |
| 389 | `SED_VIGIL` | bool |  |
| 390 | `SED_FARMACOS` | texto |  |
| 391 | `NEURO_DVE` | bool |  |
| 392 | `NEURO_DVE_ALTURA` | decimal |  |
| 393 | `NEURO_PIC_CAPTOR` | bool |  |
| 394 | `ANOTACIONES_JSON` | json | ✍️ |
| 395 | `PVE_SUP_SIN_EXT` | bool |  |
| 396 | `PVE_SUP_SIN_EXT_RAZ` | texto |  |

</details>

### 1.3 Hojas de Kaptus Kine en el mismo libro (`MOVIL_*`, `PAUTAS_APLICADAS`, `REM_28`)

Estas **no** están en `ESQUEMA`: las crea `mov_inicializarLibro()` (svc_movil.gs) y `pau_*` (svc_pautas.gs) con listas de encabezados propias y **sin tipos** (el código no declara tipos; abajo va el tipo que se deduce del uso, marcado «deducido»). Son «solo agregar»: nunca se edita ni se borra una fila; una corrección es una fila nueva.

#### MOVIL_EPISODIOS, MOVIL_CONTROLES, MOVIL_EVENTOS, MOVIL_APK (4 columnas cada una)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `id` | texto (deducido) |  |
| 2 | `episodioId` | texto (uuid, deducido) |  |
| 3 | `registradoEn` | ts ISO (deducido) |  |
| 4 | `json` | json: el registro entero del teléfono (ver 1.4) | ✍️ |

Dentro de `json` viaja el registro tal como lo guarda el teléfono; el servidor **rechaza** cualquier lote con llaves de identidad (`nombre, rut, ficha, fechaNacimiento, direccion, telefono, prevision, identidad, edad, diagnostico…`; lista `mov_LLAVES_PROHIBIDAS`). Por eso lo clínico lleva solo rango de edad y categoría REM. Se exceptúan `rutAutor` y `rutTitular`, que en realidad guardan el **correo** del profesional (nombres históricos).

#### MOVIL_REFERENCIA (4 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `id` | texto (deducido) |  |
| 2 | `episodioId` | texto (deducido) |  |
| 3 | `registradoEn` | ts ISO (deducido) |  |
| 4 | `dato` | texto cifrado: la identidad del paciente (nombre, RUT, ficha, edad, diagnóstico) viaja cifrada y solo la estación la abre | 🔒 |

Solo se escribe y se lee con la **llave de estación** (acciones `guardarReferencia`, `purgarReferencia`, y recurso `referencia`). Se purga al alta. La fila `_verificacion` nunca se borra (comprueba la clave de la unidad).

#### MOVIL_USUARIOS (9 columnas; es la dotación del teléfono)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `correo` | texto | 👤 |
| 2 | `sal` | texto (sal del PIN) | 👤 |
| 3 | `hashPin` | texto (huella del PIN) | 👤 |
| 4 | `nombre` | texto | 👤 |
| 5 | `turno` | texto (T1…T4, SUBROGANCIA, REEMPLAZO) |  |
| 6 | `rol` | texto (KINE_CLINICO, COORDINACION, INTERNO, MEDICO, SUPERVISION) |  |
| 7 | `museo` | SÍ/TRUE/vacío (ve el Museo en prueba) |  |
| 8 | `tester` | SÍ/TRUE/vacío (ve las 2 camas de prueba) |  |
| 9 | `admin` | SÍ/vacío (ve la Auditoría en Kaptus) |  |

No tiene columna de cumpleaños (esa vive en `KINESIOLOGOS.CUMPLE`). `mov_leerDotacion()` entrega al teléfono correo, nombre, turno, rol, museo, tester y admin; **nunca** la sal ni la huella.

#### MOVIL_AUDITORIA (4 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `registradoEn` | ts ISO (deducido) |  |
| 2 | `usuario` | texto (correo del profesional o vacío) | 👤 |
| 3 | `accion` | texto (rechazo_identidad, rechazo_solo_lectura, rechazo_solo_medico, …) |  |
| 4 | `detalle` | texto (cama/tipo/motivo; sin contenido clínico) |  |

#### MOVIL_PENDIENTES_RCE (3 columnas)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `id` | texto |  |
| 2 | `creado` | ts ISO (deducido) |  |
| 3 | `json` | json: ítems ya traducidos al idioma del RCE que no se pudieron entregar; se reintentan hasta 7 días | ✍️ |

#### PAUTAS_APLICADAS (18 columnas; `pau_COLUMNAS` en svc_pautas.gs)

| # | Columna | Tipo | Marca |
|---|---|---|---|
| 1 | `ID_PAUTA_APL` | texto (deducido) |  |
| 2 | `TS_REGISTRO` | ts (deducido) |  |
| 3 | `FECHA` | fecha (deducido) |  |
| 4 | `PAGINA` | texto (deducido) |  |
| 5 | `VERSION` | texto (deducido) |  |
| 6 | `APLICO` | texto (nombre del profesional que aplicó la pauta) (deducido) | 👤 |
| 7 | `APLICO_CORREO` | email (deducido) | 👤 |
| 8 | `SUPERVISADO` | texto (nombre de la persona observada) (deducido) | 👤 |
| 9 | `ESTAMENTO` | texto (deducido) |  |
| 10 | `ID_CAMA` | texto (deducido) |  |
| 11 | `PATIENT_ID` | texto (deducido) |  |
| 12 | `PRODUCTO` | texto (deducido) |  |
| 13 | `RESPUESTAS` | json/texto (marcas de cada requisito) (deducido) |  |
| 14 | `CUMPLE` | bool (deducido) |  |
| 15 | `OBSERVACION` | texto (deducido) | ✍️ |
| 16 | `ESTADO` | texto (vigente|anulado) (deducido) |  |
| 17 | `ANULADA_POR` | texto (deducido) | 👤 |
| 18 | `TS_ANULACION` | ts (deducido) |  |

El RUT del paciente **no** se guarda aquí: se guarda cama y episodio y el RUT se resuelve al listar (solo para Supervisión y Coordinación). Son evaluaciones de personas (qué hizo un colega): tratar como dato sensible del personal.

#### REM_28 (sin columnas fijas)

No es una tabla: es **una copia del formulario oficial REM 28** que `svc_rem.gs` dibuja celda a celda (con celdas combinadas, colores y bordes) a partir de `EVOLUCIONES`, `ARCHIVO_PACIENTES`, etc. Se borra y se reescribe entera cada vez (`hoja.clear()`), con título en filas 1 y 2 y el informe desde la fila 4. Lo que **sí** se persiste como datos es la hoja `ESTADISTICAS_REM` (12 columnas: MES, INGRESOS, DIAS_CAMA, TURNOS_VM/KTM/KTMC, SUM_KTR, KTR_PROM, DIAG_JSON, TEXTO_REM, GENERADO_TS, GENERADO_POR). Es un informe agregado: sin RUT ni nombre.

### 1.4 Lo que Kaptus Kine guarda en el teléfono (IndexedDB)

Fuente: `src/datos/db.ts` (upstream/main). Base **Dexie** llamada `upc-pulse`, versión 1. El teléfono escribe primero acá y después sincroniza, así funciona sin WiFi.

| Tabla local | Índices | Forma del registro | Notas |
|---|---|---|---|
| `episodios` | id, cama, activo | `Episodio`: id, cama, rangoEdad (nunca la edad exacta), sexo, tallaCm, categoriaRem, viaAereaActual, calibre/fijación, tipoCanula, diasViaPrevios, metas, ingresadoEn, correcciones de vía, equipos en sala, monitoreo (capnografía/PIC/DVE), rutTitular (= correo), faseClinica, activo, egreso, huellaPersona, pidRce (enlace al PATIENT_ID del RCE) | Sin nombre ni RUT. |
| `controles` | id, episodioId, registradoEn | `Control`: hora, autor (correo), corrige, FC, PAS, PAD, SpO2, vía aérea, ventilación (modalidad + 20 parámetros: FR, VT, flujo, Ti, presión, PEEP, FiO2, FR total, VT espirado, P pico, plateau, media, autoPEEP, vol. minuto, temperatura, fuga, presión máx., I:E, compliance, P de oclusión), esfuerzo, neuro (EtCO2, PIC, DVE), infusiones (sedantes, vasoactivos, BNM con dosis), SAS, vigilia, Glasgow, S5Q, kine respiratoria (auscultación, secreciones, tos, deglución, test azul), terapia física, observaciones | Solo se agrega: una corrección es un control nuevo con `corrige`. |
| `eventos` | id, episodioId, registradoEn | `EventoClinico`: unión de 47 tipos encontrados (ver 1.5) con campos comunes id, episodioId, hora, registradoEn, rutAutor (correo), comentario | Solo se agrega. |
| `apk` | id, episodioId, turno | `ValidacionApk`: turno, fecha, hora, siglas, versionPauta, `marcas` (una por criterio: "1", "0", "NA"), resultado (CUMPLE/NO_CUMPLE), observación | Pauta APK, una por turno. |
| `identidades` | episodioId | `IdentidadPaciente`: nombre, rut, ficha, edad, diagnóstico 🔒 | **Solo en el PC de la estación**; el código dice que nunca existe ni se lee en el celular. Ver «Sin verificar»: el celular recibe nombre/edad/RUT desde el RCE solo en memoria. |
| `cola` | ++id, tipo, proximoIntento, estado | `EntradaCola`: tipo (episodio/control/evento/apk), registroId, payload serializado, intentos, creadoEn, proximoIntento, ultimoError, estado (pendiente/bloqueada) | Cola de subida; `bloqueada` = el servidor la rechazó por traer identidad. |
| `meta` | clave | `{clave, valor}` | Claves que encontré: `borradores`, `codigoPcr`, `sesion`, `huellas` (huella dactilar del teléfono), `huellaNo`, `tokenEstacion`, `conexion`, `dotacion`, `ultimoErrorSync`, `ultimaLectura`, `epocaDatos`, `borradosAplicados`, `reasignadosAplicados`, `rellenoRce:v2`, `rellenoRce:intento:v2`, `urlExec`, `urlSitio`, `carpetaApk`, `claveUnidad`, `supervisionEnterado`, `pasePautas`, `paisajeVistos`, `verEpisodio:<id>`, `misCamas`, `ultimaSubida`. Contienen llaves y sesión: son del dispositivo, no se migran. |

Además hay `localStorage` para preferencias (`kapta:tema`, `kapta:estilo`, `kapta:dictado`, `kapta:acento`, `kaptus:medico:r`, `kapta:dictado-aviso`) y para el enlace de la mudanza (`src/datos/mudanza.ts`). No son datos clínicos.

### 1.5 Tipos de evento que puede anotar el teléfono

Del tipo `EventoClinico` (`src/core/tipos.ts`): AET, AJUSTE_RCE, AJUSTE_TUBO, ANULACION_EVENTO, ASISTENCIA_FBC, ASISTENCIA_PROCEDIMIENTO, AUTOEXTUBACION, CAMBIO_CANULA, CAMBIO_EQUIPOS, CAMBIO_FILTRO, CAMBIO_HMEF, CAMBIO_TUBO, CONTROL_PVE, CORRECCION_EVENTO, DECANULACION, DESVINCULACION, EDUCACION, EVALUACION_PUNTUAL, EVALUACION_PVE, EVENTO_CENTINELA, EVENTO_LIBRE, EXTUBACION_PROGRAMADA, FALLA_POST_EXTUB, FIN_BNM, FIN_PVE, HISTORIA_MEDICA, IMT, INICIO_BNM, INICIO_PRONO, INICIO_PVE, METAS, NOTA_ENTREGA, PCR, PVE_NO_REALIZADA, PVE_SIN_EXTUBAR, REEVAL_POST_EXTUB, REINTUBACION, RONDA_EQUIPOS, SUPERVISION_SUCCION, SUPINACION, SUSPENSION_DVA, SUSPENSION_SEDACION, TERAPIA_FISICA, TOMA_CULTIVO, TRAQUEOSTOMIA, TRASLADO_CAMA, TRASLADO_IMAGEN (47; los extraje por búsqueda de texto, puede faltar alguno).

Cuando el teléfono sube al RCE, ya tradujo cada ítem a un código del RCE. Los códigos que acepta `KAPTUS_EVENTOS` en el RCE (svc_kaptus.gs) son: INTUBACION, EXTUBACION, REINTUBACION, AUTOEXTUBACION, EXTUBACION_ACCIDENTAL, PVE, PVE_FIN, PVE_NO_REALIZADA, PVE_SIN_EXTUBAR, FALLA_POST_EXTUB, TQT, DECANULACION, DESVINCULACION, RECONEXION, CAMBIO_TUBO, CAMBIO_CANULA, AJUSTE_TUBO, SUSPENSION_SEDACION, FIN_BNM, SUSPENSION_DVA, PRONO, SUPINO, KTM, AET, IMT, EDUCACION, CULTIVO, IMAGEN, ASISTENCIA, EVALUACION, TRASLADO, EQUIPOS, FILTRO, RONDA, NOTA, NOTA_ENTREGA, METAS, SUPERVISION_SUCCION, APK, EGRESO, y las marcas ANULACION y CORRECCION (que no se muestran).

Campos que viajan en `KAPTUS_CONTROLES.DATOS_JSON` (lista cerrada `KAPTUS_CAMPOS`, con rangos de validación): vía aérea y soporte (VENT_VIA_AEREA, VENT_SOPORTE, VENT_MODO); parámetros (VENT_VT, FLUJO, TI, FR, PEEP, EPAP, PS, IPAP, IPAP_MAX, PMAX, PMEDIA, PPL, AUTOPEEP, FIO2, SPO2, LITROS, TEMP); cálculos (CALC_ML_KG, DP, CESR, IE, TOBIN, VOL_MIN); conciencia y hemodinamia (SED_GCS_*, SED_SAS, SED_TIPO, SED_FARMACOS, HEMO_DVA, HEMO_NUM_DVA, KAP_FC, PAS, PAD, PAM, PIC, ETCO2, KAP_DVA_DETALLE/NIVEL, KAP_SED_DETALLE, KAP_OTRAS_DETALLE, KAP_VIGILIA); tubo y cánula (KAP_TOT_N/CM, KAP_TQT_N/TIPO); kinesiología (RESP_SECR_REOL/CAR/QTY, KTM_NIVEL_KTR); y DVE, tos, flujo pico de tos, deglución, P de oclusión, test azul, asincronía, observación (KAP_*). Un texto que parezca RUT se descarta.

---

## Parte 2. Perfiles y permisos reales

En el sistema actual **no hay una tabla de permisos**. Hay tres puertas distintas, cada una con su propia forma de decir «quién eres»:

1. **Web del RCE (PC/tablet del hospital):** entra con cuenta Google. Basta estar en la hoja `KINESIOLOGOS` con `ACTIVO` verdadero (`infra_auth.gs:autorizar` y `firmaDeEmail`; la firma que declara el formulario debe ser la tuya). Dentro del despachador `api.gs` **no vi ninguna comprobación de rol**: cualquier kinesiólogo activo puede ejecutar cualquier acción que no empiece con `COORD_`. El modo Coordinación es otra puerta aparte (clave propia, ver abajo). Con `CONFIG.AUTH_DEV_MODE = TRUE` entra cualquiera (el valor por defecto es FALSE).
2. **Teléfono (Kaptus Kine) y PC de estación:** el servidor (`svc_movil.gs`) pide primero una **llave de la app** (`MOVIL_APP_TOKEN_HASH`, la tienen todos los equipos) y, para identidad, una **llave de estación** (`MOVIL_STATION_TOKEN_HASH`, solo los PC de estación). Después el profesional entra con correo + PIN contra `MOVIL_USUARIOS` (`mov_login`). El rol sale de la columna `rol` de esa hoja (`mov_leerDotacion`). Lo que cada rol puede subir lo decide `mov_rechazoPorPerfil_`.
3. **Pulse (app anterior, UPC-Pulse):** puerta propia con FIRMA + PIN de `KINESIOLOGOS` (`svc_pulse.gs:pulseLogin`), apagada por defecto (`CONFIG.PULSE_ACTIVO = FALSE`).

### 2.1 Perfiles que existen en el código

| Perfil | ¿Existe? | Web del RCE | Teléfono / Kaptus Kine | Evidencia |
|---|---|---|---|---|
| **Kinesiólogo clínico** | Sí (`KINE_CLINICO`). Es también el valor por defecto: cualquier rol que Kaptus no reconoce se trata como kinesiólogo clínico | **Lee** todo lo que la web muestra (camas, evoluciones, historial, equipos, indicadores, REM, notificaciones, gases). **Escribe** todo lo no-`COORD_`: ingresar, dar de alta, mover camas, guardar evolución y hitos, identificación, metas, historia de entrega, entregas de turno, REM, equipos y stock, gases, plantillas, evaluaciones, sugerencias | **Lee** todas las camas de su elección y la dotación. **Escribe** episodios, controles, eventos y APK; todo menos las 4 cosas solo-médico. Acciones al RCE: `ingresoRce`, `egresoRce`, `misCamas`, `guardarHistoria`, `ubicarEquipos`, `altaEquipo`, `fichaEquipo` | `api.gs` (switch), `infra_auth.gs:autorizar`, `svc_movil.gs:mov_procesarPost`, `src/core/dotacion.ts:fijarDotacion` (default `KINE_CLINICO`) |
| **Interno** | Existe **solo como rol de Kaptus** (`INTERNO`). Firma «Int.» en vez de «Klgo.». No encontré ningún permiso distinto del kinesiólogo clínico | No existe como rol. Para entrar tendría que estar activo en `KINESIOLOGOS` | Igual que el kinesiólogo (`puedeRegistrar` solo distingue médico y supervisión) | `src/core/dotacion.ts:puedeRegistrar`, `tituloProfesional`; `src/core/tipos.ts:Profesional` |
| **Médico** | Sí (`MEDICO`), desde 24-nov-2026 | **No existe** en la web: no hay perfil médico en el despachador. Solo entra al RCE si además está en `KINESIOLOGOS` | **Lee** todas las camas (consulta, entrega, signos vitales, sábana, escalas). **Escribe solo** `HISTORIA_MEDICA` y las escalas `APACHE_II`, `SOFA`, `CHARLSON` (y su traducción al RCE como `EVALUACION`). Cualquier otro registro firmado por médico: `SOLO_LECTURA`. Esas 4 cosas firmadas por otro perfil desde 7-dic-2026: `SOLO_MEDICO` | `svc_movil.gs:mov_rechazoPorPerfil_`, `mov_esSoloMedico_`, `mov_CORTE_SOLO_MEDICO`; `src/core/dotacion.ts:soloLectura/puedeRegistrar`; `src/medico/MedicoPc.tsx` |
| **Supervisión (Enfermería)** | Sí (`SUPERVISION`), desde 7-dic-2026 | No existe en la web | **Lee** las camas (no registra nada clínico, no ingresa, no da de alta, no registra equipos). **Escribe solo** pautas IAAS con un **pase** (`pautaGuardar`, `pautaListar`, `pautaAnular` → `PAUTAS_APLICADAS`). El pase dura 90 días y se corta si Coordinación quita el rol | `svc_movil.gs:mov_rechazoPorPerfil_` (`superv`), `mov_autorSoloLectura_`; `svc_pautas.gs:pau_esRolPautas`, `pau_crearPase`, `pau_sesion`; `src/supervision/Supervision.tsx` |
| **Coordinación** | Sí, **dos veces**: rol `COORDINACION` en Kaptus y «modo Coordinación» en la web | Modo aparte: clave propia por usuario (hash y sal en Propiedades `coord_hash_*`/`coord_sal_*`, fallos en `coord_fallidos_*`, clave temporal `coord_temp_*`); sesión de 30 min en caché. **Lee** ficha, avisos, supervisiones, anulados. **Escribe** correcciones (`COORD_CORREGIR`, `COORD_CORREGIR_EVENTO`, `COORD_CORREGIR_VALOR`), anular/restaurar (`COORD_ANULAR_CONTROL`, `COORD_RESTAURAR_EVENTO`, `COORD_ANULAR_GSA`), unir duplicados del celular (`COORD_MOVIL_DUPLICADOS`, `COORD_MOVIL_UNIR`), PIN y clave (`COORD_PIN_RESTABLECER`, `COORD_RESTABLECER`, `COORD_CAMBIAR_CLAVE`). Cada una vuelve a exigir la sesión dentro del servicio (no en el despachador) | Teléfono: todo lo del kinesiólogo **más** la pantalla de Supervisión (pautas IAAS con pase, pauta 22 y documento del mes) y anular/corregir eventos | `api.gs` (bloque «MODO COORDINACIÓN»), `svc_coordinacion.gs:_coordAbrirSesion`, `coordEntrar`; `svc_pautas.gs:pau_esRolPautas`; `src/celular/TabEventos.tsx` (`esCoord`) |
| **Apoyo** | Es una **marca**, no un perfil: columna `KINESIOLOGOS.APOYO`. Solo muestra «(apoyo)» en las listas de firma. En el control del teléfono existe `esControlApoyo`. No vi permisos distintos | Marca en la lista de firmas (`index.html`, roster) | `Control.esControlApoyo` | `esquema.gs:KINESIOLOGOS`; `api.gs:equipoDeLaHoja`; `src/core/tipos.ts:Control` |
| **Administrador** | Es una **marca** (`MOVIL_USUARIOS.admin`), no un rol | — | Ve la 🛡️ Auditoría (`auditoriaLeer`): el servidor vuelve a mirar `admin` en la hoja en cada llamada; sin contenido clínico ni RUT | `svc_movil_auditoria.gs:mau_sesion`, `mau_leer` |
| **Tester** | Marca (`MOVIL_USUARIOS.tester`) | Camas de prueba (19 y 20): lo que se hace allí también llega al RCE | Ve las 2 camas de prueba | `src/core/tipos.ts:Profesional`; `svc_kaptus.gs:KAPTUS_CAMAS_PRUEBA` |
| **Museo** | Marca (`MOVIL_USUARIOS.museo`) | — | Ve el «Museo» (la sala en 8 bits) mientras está en prueba | `src/celular/Celular.tsx` (`conMuseo`), `src/celular/SalaOchoBits.tsx` |
| **Estación (PC de respaldo)** | No es una persona: es una **llave** | — | Con la llave de estación: `guardarReferencia` y `purgarReferencia` (escribe y borra identidad cifrada en `MOVIL_REFERENCIA`) y lee el recurso `referencia`. Archiva las APK localmente antes de purgar la identidad | `svc_movil.gs:mov_procesarPost` (`esAccionIdentidad`), `mov_procesarGet`; `src/estacion/` |
| **Pulse** | Existe como **puerta** (FIRMA + PIN de `KINESIOLOGOS`), apagada por defecto | — | **Lee** una lista cerrada de campos de las camas y la hoja de cada cama del turno; las camas que el tablero le asigna a su firma. **Escribe** controles de enlace (`kaptusSubirControles` → `KAPTUS_CONTROLES`) con sesión de Pulse. Nunca nombre, RUT ni diagnóstico | `svc_pulse.gs` (cabecera, `pulseLogin`, `pulseLectura`), `svc_kaptus.gs:kaptusSubirControles` |
| **Kinesiólogo de la planilla antigua de Kaptus** | Puerta anterior (`backend/apps-script/Codigo.gs` de RCE-ALMA); el comentario de `svc_movil.gs` dice que se trajo al RCE el 9-dic-2026 | — | Ver nota en «Sin verificar» | `backend/apps-script/Codigo.gs` |

### 2.2 Perfiles que **no** existen en el código del RCE Kine

- **TENS:** no hay rol `TENS` en `MOVIL_USUARIOS` ni en Kaptus Kine (`fijarDotacion` mapea cualquier rol desconocido a `KINE_CLINICO`: un TENS cargado ahí entraría como kinesiólogo, ojo). El rol `TENS` existe **solo** en Kaptus TENS (`servidor/tens/models.py: Persona.rol`, valores `TENS` y `COORDINACION`).
- **Jefatura (de TENS) y jefatura de la unidad:** no hay un rol `JEFATURA` en ningún código que leí. En Kaptus TENS la «jefatura» pendiente (P06) no existe todavía; el único rol de mando es `COORDINACION` (con segundo factor y permiso `tens.administrar`, `servidor/coordinacion/permisos.py`). En el RCE Kine, jefatura es Coordinación.
- **Supervisión de turno / enfermería con escritura clínica:** no. Supervisión solo escribe pautas IAAS.
- **Dispositivo «estación» como usuario:** es una llave, no una persona (ver tabla).
- **Pacientes, familias o externos:** ninguno.

### 2.3 Perfiles del servicio Kaptus TENS (otra app, mismo hospital)

| Perfil | Lee | Escribe | Evidencia |
|---|---|---|---|
| **TENS** | El censo limpio (cama, ocupada, ingreso, sexo, rango de edad) y sus propios registros | Registros de control (temperatura, clase, ml, no medida, observación) y pertenencias, en su propia base | `servidor/tens/models.py`, `servicio/acceso.py`, `servicio/pertenencias.py` |
| **Coordinación (TENS)** | Lista de personas y sesiones | Altas y ediciones de personas, roles, turnos | `servidor/tens/servicio/coordinacion.py`, `servidor/coordinacion/vistas.py` |

### 2.4 Resumen: qué lee y qué escribe cada perfil de Kaptus Kine por hoja

(Resumen mío a partir del código de arriba; ver «Sin verificar».)

| Perfil | Lee | Escribe |
|---|---|---|
| Kinesiólogo clínico / interno | MOVIL_* (incremental), dotación, historias de entrega, inventario de equipos, exámenes | MOVIL_EPISODIOS, MOVIL_CONTROLES, MOVIL_EVENTOS, MOVIL_APK; por reenvío, KAPTUS_CONTROLES, KAPTUS_EVENTOS, CAMAS_ESTADO (ingreso, egreso, vía aérea, metas, equipos, historia) |
| Médico | Lo mismo, solo lectura | MOVIL_EVENTOS (solo HISTORIA_MEDICA y escalas APACHE II, SOFA, Charlson) |
| Supervisión | Camas y pautas del mes | PAUTAS_APLICADAS |
| Coordinación | Todo lo anterior + supervisiones, anulados | Lo del kinesiólogo + PAUTAS_APLICADAS + correcciones (MOVIL_EVENTOS con `corrige`, KAPTUS_EVENTOS marcas ANULACION/CORRECCION) |
| Administrador | MOVIL_AUDITORIA, MOVIL_PENDIENTES_RCE, AUDIT_LOG (7 días, sin contenido clínico) | — |
| Estación | MOVIL_REFERENCIA | MOVIL_REFERENCIA (guardar y purgar) |

---

## Parte 3. Flujos entre piezas

### 3.1 Diagrama de texto

```
 TELÉFONO (Kaptus Kine)                RCE-KINE (Apps Script + planilla)             TENS
 IndexedDB: episodios,                                                                 
 controles, eventos, apk,              ┌─ MOVIL_EPISODIOS / CONTROLES /               Kaptus TENS
 cola, meta                            │  EVENTOS / APK   (copia "sin identidad",     (servicio propio)
   │                                   │  solo se agrega)                                │
   │ sincronizar (llave de app)        │                                                 │ cada 1 min
   ├──────────────────────────────────▶│                                                 ▼
   │   + paraRce (ya traducido)        ├─ reenvío al tiro (si KAPTUS_ENLACE_ACTIVO)   Puente del censo
   │                                   │      ▼                                       (Apps Script aparte)
   │                                   │  KAPTUS_CONTROLES, KAPTUS_EVENTOS,              │ lee CAMAS_ESTADO
   │                                   │  CAMAS_ESTADO (vía aérea, metas, equipos),      │ (planilla) o pide
   │                                   │  alta/ingreso (darAlta / ingresarPaciente)      │ "historias" (llave)
   │                                   │      └ si falla: MOVIL_PENDIENTES_RCE           ▼
   │◀──────────────────────────────────┤  (reintenta hasta 7 días)                    copia limpia:
   │  lectura incremental (desde=...)  │                                              pid, cama, ingreso,
   │  dotación, historias, inventario, │  PC de estación (llave de estación)          sexo, rango de edad
   │  exámenes, correcciones           │   ◀▶ MOVIL_REFERENCIA (identidad cifrada)
   │                                   │
   │ pautaGuardar (pase)               └─ PAUTAS_APLICADAS  (Supervisión / Coordinación)
   ▼
 Pulse (puerta propia, apagada) ──▶ lectura en lista cerrada de campos
```

### 3.2 Qué sube Kaptus Kine al RCE

| Qué | Acción / puerta | Hoja destino | Notas |
|---|---|---|---|
| Episodios, controles, eventos, APK (formato del teléfono) | `sincronizar` (`svc_movil.gs:mov_sincronizar`, llave de app, candado de 30 s, máx. 200 por lote) | `MOVIL_EPISODIOS`, `MOVIL_CONTROLES`, `MOVIL_EVENTOS`, `MOVIL_APK` | Solo se agrega; el UUID del teléfono evita duplicados. Se rechaza el lote entero si trae llaves de identidad (`PAYLOAD_CON_IDENTIDAD`) o un perfil no autorizado |
| Lo mismo ya traducido al idioma del RCE (`paraRce`) | Reenvío inmediato servidor a servidor, solo si `KAPTUS_ENLACE_ACTIVO = TRUE` y existe la llave `KAPTUS_SERVIDOR_TOKEN` (`mov_reenviarAlRce_` → `kaptusDesdeServidor`) | `KAPTUS_CONTROLES`, `KAPTUS_EVENTOS`; efectos en `CAMAS_ESTADO` (vía aérea, metas, equipos, filtros, ronda, traslado) y `TIMELINE` | La cama decide el episodio (Kaptus no conoce el `PATIENT_ID` del RCE). Rechazos: cama vacía, paciente ya no está, antes del ingreso, hora futura |
| Lo que no pudo entregarse | Cola del servidor | `MOVIL_PENDIENTES_RCE` | Reintento con cada sincronía hasta 7 días; después queda en `MOVIL_AUDITORIA` |
| Ingreso de un paciente | `ingresoRce` → `kaptusIngreso` → `ingresarPaciente` | `CAMAS_ESTADO` (y lo que escribe el ingreso en `EVOLUCIONES`/`TIMELINE`) | Con la hora del celular |
| Alta | `egresoRce` o evento `EGRESO` → `darAltaPaciente` | `CAMAS_ESTADO` (libera), `ARCHIVO_PACIENTES` (archiva), `EVOLUCIONES_ARCHIVO` | El RCE da el alta oficial |
| Historia de entrega | `guardarHistoria` → `kaptusGuardarHistoria` | `CAMAS_ESTADO.HISTORIA_ENTREGA/FIRMA/FECHA` | Sin nombre ni RUT (se reemplazan antes de guardar) |
| Camas de la jornada | `misCamas` → `kaptusMisCamas` | Asignación del turno (Propiedades `ASIG_TURNO_*`) | |
| Equipos | `ubicarEquipos`, `altaEquipo`, `fichaEquipo` | `VENTILADORES`, `MOVIMIENTOS_VM` | |
| Correcciones de PC | Lectura incremental (`MOVIL_RCE_CORR_DESDE`) | `MOVIL_EVENTOS` con `corrige` | Lo corregido en el RCE por Coordinación vuelve al teléfono |
| Pautas IAAS | `pautaGuardar`, `pautaAnular` (pase) | `PAUTAS_APLICADAS` | Solo Supervisión y Coordinación |
| Identidad (solo estación) | `guardarReferencia`, `purgarReferencia` (llave de estación) | `MOVIL_REFERENCIA` | Cifrada; se purga al alta |
| Errores del celular y claves | `errorCelular`, `login`, `definirPin` | `MOVIL_AUDITORIA`, `MOVIL_USUARIOS` (PIN) | |

### 3.3 Qué baja al teléfono

| Qué | Acción / recurso | De qué hoja | Con o sin identidad |
|---|---|---|---|
| Lectura incremental | `GET` con `desde=<ISO>` → `mov_leer` | `MOVIL_EPISODIOS`, `MOVIL_CONTROLES`, `MOVIL_EVENTOS`, `MOVIL_APK` (+ lista de episodios borrados y la «época» de datos) | Sin identidad |
| Dotación | recurso `dotacion` → `mov_leerDotacion` | `MOVIL_USUARIOS` | Correo y nombre del personal; nunca sal ni huella |
| Historias de entrega, pendientes y plan | `historias` → `kaptusHistoriasEntrega` (hasta 20 camas) | `CAMAS_ESTADO` (historia) y la última evolución del paciente (pendientes, plan) | Texto con RUT se descarta. **Nombre y edad** viajan solo en memoria si `KAPTUS_NOMBRES_CELULAR` es TRUE (por defecto TRUE). **RUT** solo si `KAPTUS_RUT_CELULAR` es TRUE y hay `SYNAPSE_URL` o `LIS_URL` (por defecto TRUE) |
| Censo de camas | dentro de `historias` (`_kaptusCenso`) | `CAMAS_ESTADO` | pid, cama, ingreso, sexo, rango de edad, talla |
| Inventario de equipos | `inventario` → `kaptusInventarioEquipos` | `VENTILADORES` | Solo nombre, tipo y ubicación |
| Exámenes de un episodio | `examenes` → `kaptusExamenes` (por `pid`, no por cama) | `GSA_IMPORTADAS`, `EVOLUCIONES` | Sin identidad; no se guarda en el teléfono-servidor |
| Auditoría | `auditoriaLeer` (admin) | `MOVIL_AUDITORIA`, `MOVIL_PENDIENTES_RCE`, `AUDIT_LOG` | Sin contenido clínico ni RUT |
| Pautas del mes | `pautaListar` (pase) | `PAUTAS_APLICADAS` | El RUT o CP del paciente se resuelve al listar |
| Identidad cifrada (solo PC de estación) | recurso `referencia` | `MOVIL_REFERENCIA` | Cifrada |

### 3.4 Qué lee Kaptus TENS del censo

- **Puente** (`backend/tens-apps-script/Censo.gs` + `Logica.gs`): proyecto de Apps Script independiente, privado, **solo lectura** respecto del RCE. Dos caminos configurados en la propiedad `ORIGEN`:
  - `PLANILLA`: abre la planilla del RCE y lee de `CAMAS_ESTADO` solo las columnas `ID_CAMA`, `OCUPADA`, `PATIENT_ID`, `SEXO`, `EDAD`, `FECHA_INGRESO`, `TS_INGRESO` (`Logica.gs` línea de «encabezados que necesita»). La `EDAD` exacta **se lee** y se convierte en rango; no se guarda.
  - `LLAVE`: llama al `/exec` del RCE con la acción `historias` y la llave de la app del celular; no más de una consulta cada 2 minutos (cada una deja fila en la auditoría del RCE).
- **Lo que guarda el puente** (Propiedades `CENSO_FILAS`, `CENSO_EN`, `ESTADO`, `ESTADO_EN`, `ULTIMA_CONSULTA`): una copia limpia con `pid, cama, ingreso, sexo, rangoEdad, ocupando, vistoEn`. Nunca nombre, RUT, edad exacta ni diagnóstico.
- **Servidor TENS en Django** (`servidor/tens/`): la tabla `Paciente` guarda la misma copia (`pid`, `cama`, `ingreso`, `sexo`, `rango_edad`, `ocupando`, `visto_en`); `CensoEnsayo` es una fuente ficticia de ensayo. `servicio/censo.py:refrescar` es «todo o nada»: si una fila llega con forma inesperada, no toca nada. Origen según el ajuste `origenCenso` (`ENSAYO` por defecto).
- **Hojas del RCE que toca este flujo:** solo `CAMAS_ESTADO` (camino planilla) o ninguna directamente (camino llave; el RCE internamente lee `CAMAS_ESTADO` y `EVOLUCIONES`). No escribe en ninguna.

### 3.5 Hojas que toca cada flujo (matriz)

| Flujo | Lee | Escribe |
|---|---|---|
| Sincronizar (teléfono → RCE) | MOVIL_USUARIOS (perfil) | MOVIL_EPISODIOS/CONTROLES/EVENTOS/APK, MOVIL_AUDITORIA, MOVIL_PENDIENTES_RCE |
| Reenvío al RCE | CAMAS_ESTADO, KINESIOLOGOS (firma), KAPTUS_* | KAPTUS_CONTROLES, KAPTUS_EVENTOS, CAMAS_ESTADO, TIMELINE, AUDIT_LOG; y por alta: ARCHIVO_PACIENTES, EVOLUCIONES_ARCHIVO |
| Lectura incremental | MOVIL_* | — |
| Historias y censo | CAMAS_ESTADO, EVOLUCIONES, CONFIG | — |
| Exámenes | GSA_IMPORTADAS, EVOLUCIONES | — |
| Pautas IAAS | MOVIL_USUARIOS, CAMAS_ESTADO (RUT al listar) | PAUTAS_APLICADAS; Propiedades `MOVIL_PASE_*` |
| Estación | MOVIL_REFERENCIA | MOVIL_REFERENCIA |
| Censo TENS | CAMAS_ESTADO | — |
| Web del RCE (evolución) | casi todas | EVOLUCIONES, CAMAS_ESTADO, PROCEDIMIENTOS, TIMELINE, EVALUACIONES, AUDIT_LOG, … |
| Importar gases | Drive (PDF), CAMAS_ESTADO | GSA_IMPORTADAS, AUDIT_LOG |

---

## Parte 4. Cobertura: elemento actual → tabla nueva

Una fila por cada cosa que el RCE KINE 3.0 persiste. Regla: una tabla por hoja, con **las mismas columnas** (nombres en minúscula al pasar a Django; los tipos `texto/fecha/ts/uuid/email/json` pasan a sus tipos reales: `CharField/TextField`, `DateField`, `DateTimeField`, `UUIDField`, `EmailField`, `JSONField`). Los nombres de tablas son una propuesta simple, sin prefijo de app. «— (excepción a decidir por Manuel)» = a mi juicio no debería mudarse tal cual; digo por qué.

### 4.1 Hojas del ESQUEMA (30)

| Elemento | Dónde vive hoy | Tabla / destino previsto en Django | Nota |
|---|---|---|---|
| CONFIG (2 col) | Hoja `CONFIG` | `configuracion` (clave, valor) | Incluye interruptores (`KAPTUS_*`, `PULSE_ACTIVO`, `AUTH_DEV_MODE`), cortes clínicos, banners, ids de carpetas y de planillas históricas (`HISTORICO_<año>`). Los ids de carpetas de Drive no sirven fuera de Drive |
| CATALOGOS (4) | Hoja | `catalogo` | Listas desplegables (tipo, valor, orden, activo) |
| CAT_MATRICES (6) | Hoja | `matriz_categorizacion` | Editable por coordinación sin tocar código |
| CAMAS_ESTADO (93) | Hoja, 2 filas de encabezado | `cama_estado` | Una fila por cama (18 + 2 de prueba). Lleva identidad: 🔒 `nombre`, `edad`, `rut`, `cod_paciente`, `cod_hospital`, `diagnostico`. Hoy es la «fuente viva» del censo para TENS |
| EVOLUCIONES (396) | Hoja, 3 filas de encabezado | `evolucion` | Una fila por evolución de turno. 396 columnas: o una tabla ancha como hoy, o la ancha más JSON; decisión de diseño, no de este mapa |
| EVOLUCIONES_ARCHIVO (396) | Hoja | `evolucion_archivo` | Mismas 396 columnas. Podría ser la misma tabla con una marca `archivada`; se deja separada para respetar «misma lógica» |
| PROCEDIMIENTOS (11) | Hoja | `procedimiento` | |
| TIMELINE (11) | Hoja | `hito_timeline` | |
| ARCHIVO_PACIENTES (44) | Hoja | `archivo_paciente` | Episodios cerrados; lleva 🔒 nombre, edad, RUT, diagnóstico |
| VENTILADORES (18) | Hoja | `ventilador` | Inventario de equipos (VM, VNI, CNAF, apoyo) |
| MOVIMIENTOS_VM (9) | Hoja | `movimiento_vm` | |
| FALLAS_VM (9) | Hoja; la foto en Drive | `falla_vm` | `foto_url` apunta a Drive: ver 4.4 |
| STOCK_EQUIPOS (11) | Hoja | `stock_equipo` | |
| MOVIMIENTOS_STOCK (13) | Hoja | `movimiento_stock` | |
| KINESIOLOGOS (12) | Hoja | `kinesiologo` | 👤 correo, nombre, cumpleaños (día y mes, sin año), huella y sal del PIN, contador de fallos. Los secretos del PIN pasan al sistema de claves de Django, no se copian tal cual |
| ESTADISTICAS_REM (12) | Hoja | `estadistica_rem` | Mensual, agregada |
| TURNOS (3) | Hoja | — (excepción a decidir por Manuel) | No encontré ningún uso directo en `v2/*.gs`: solo aparece en listas de hojas. La asignación real de camas por turno vive en Propiedades (`ASIG_TURNO_*`). Confirmar si está vacía antes de descartarla |
| INDICADORES_HISTORICO (15) | Hoja | `indicador_historico` | Cifras mensuales cargadas a mano o calculadas |
| REINTUBACIONES (17) | Hoja | `reintubacion` | 🔒 nombre, cod_paciente, diagnóstico |
| ENTREGAS_TURNO (13) | Hoja | `entrega_turno` | `snapshot_json` guarda la foto de las camas al entregar |
| SUGERENCIAS (7) | Hoja | `sugerencia` | |
| AUDIT_LOG (9) | Hoja | `auditoria` | Registro de acciones; en Django conviene que sea solo agregar |
| IMPORTAR (9) | Hoja | — (excepción a decidir por Manuel) | Hoja de carga masiva inicial (cama, nombre, edad, diagnóstico…). No encontré uso en `v2/*.gs` fuera de las listas de mantenimiento. Si ya no se usa, no se muda; si se usa, `importacion_paciente` (con 🔒) |
| NOTIFICACIONES (9) | Hoja | `notificacion` | |
| GSA_IMPORTADAS (30) | Hoja; el PDF de origen en Drive | `gasometria_importada` | Ver 4.4 por los PDF |
| PLANTILLAS_EVOLUCION (9) | Hoja | `plantilla_evolucion` | |
| EVALUACIONES (13) | Hoja | `evaluacion` | |
| CHECK_EQUIPOS (11) | Hoja | `check_equipo` | |
| KAPTUS_CONTROLES (12) | Hoja | `kaptus_control` | `datos_json` y `eventos_json` con los campos de la lista cerrada |
| KAPTUS_EVENTOS (12) | Hoja | `kaptus_evento` | Incluye las marcas ANULACION y CORRECCION |

### 4.2 Hojas fuera del ESQUEMA

| Elemento | Dónde vive hoy | Tabla / destino previsto en Django | Nota |
|---|---|---|---|
| MOVIL_EPISODIOS (4) | Hoja `MOVIL_EPISODIOS` | `movil_episodio` | Solo agregar. El `json` es el registro del teléfono |
| MOVIL_CONTROLES (4) | Hoja | `movil_control` | Idem |
| MOVIL_EVENTOS (4) | Hoja | `movil_evento` | Idem |
| MOVIL_APK (4) | Hoja | `movil_apk` | Idem |
| MOVIL_REFERENCIA (4) | Hoja | `movil_referencia` | Identidad cifrada 🔒; en Django decidir si se mantiene este canal cifrado o se guarda la identidad en `cama_estado`/`archivo_paciente` con control de acceso. Es el punto más sensible del mapa |
| MOVIL_USUARIOS (9) | Hoja | `movil_usuario` | 👤 correo, nombre, sal y huella del PIN, rol, marcas museo/tester/admin. Hay dos listas de personal (esta y `KINESIOLOGOS`): decidir si se unen |
| MOVIL_AUDITORIA (4) | Hoja | `movil_auditoria` | |
| MOVIL_PENDIENTES_RCE (3) | Hoja | — (excepción a decidir por Manuel) | Es una cola de reenvío entre dos proyectos de Apps Script. Si Kaptus y el RCE pasan a una sola base, la cola desaparece. Antes de descartarla hay que vaciarla |
| PAUTAS_APLICADAS (18) | Hoja | `pauta_aplicada` | 👤 quién aplicó y quién fue supervisado |
| REM_28 | Hoja dibujada (formulario) | — (excepción a decidir por Manuel): se **regenera** desde `estadistica_rem` y `evolucion` | No es dato fuente. Si se quiere conservar cada versión mensual, tabla `informe_rem28` con el texto/PDF y la fecha |
| Hojas «Histórico <año>» (otras planillas) | Planillas de Google, una por año, ids en `CONFIG.HISTORICO_<año>` | `evolucion_archivo` y `archivo_paciente` (importar) | `mantenimiento.gs` mueve evoluciones viejas ahí. No las vi: confirmar contenido y años |
| Hoja `_llaves_para_rce` | Hoja temporal creada por `exportar_llaves_para_rce.gs` (repo RCE-ALMA) | — (excepción a decidir por Manuel) | Es un paso de instalación con llaves; no es dato y no debe migrarse |

### 4.3 Lo que vive fuera de las hojas: Propiedades del script (solo nombres, sin valores)

| Elemento | Dónde vive hoy | Tabla / destino previsto en Django | Nota |
|---|---|---|---|
| `KAPTUS_SERVIDOR_TOKEN` | Propiedad | — (excepción a decidir por Manuel) | Llave entre dos proyectos; en Django ya no hay enlace. Secreto: no se migra |
| `MOVIL_APP_TOKEN_HASH` / `MOVIL_APP_TOKEN` (antigua) | Propiedad | — (excepción a decidir por Manuel) | Llave de la app: secreto, se genera una nueva. No se migra |
| `MOVIL_STATION_TOKEN_HASH` / `MOVIL_STATION_TOKEN` (antigua) | Propiedad | — (excepción a decidir por Manuel) | Llave de estación: idem |
| `MOVIL_REGISTRO_LLAVES_HASTA` | Propiedad | — | Ventana temporal del primer registro de llaves; no es dato |
| `MOVIL_PIN_PEPPER`, `PULSE_PIN_PEPPER`, `PULSE_APP_TOKEN` | Propiedad | — (excepción a decidir por Manuel) | Secretos. Los PIN se rehacen con el hasher de Django (los hash actuales no sirven) |
| `RCE_URL`, `RCE_TOKEN` (puerta de Kaptus al RCE) | Propiedad del proyecto de Kaptus | — | Desaparecen si es un solo sistema |
| `MOVIL_EPISODIOS_BORRADOS` | Propiedad (lista JSON) | `movil_episodio_borrado` | Ids que los teléfonos deben borrar de su copia local |
| `MOVIL_DATOS_EPOCA` | Propiedad | `ajuste_sistema` (clave, valor) | Marca de «época» para que los teléfonos vacíen su copia tras una limpieza |
| `MOVIL_RCE_CORR_DESDE` | Propiedad | `ajuste_sistema` | Cursor de lectura de correcciones |
| `MOVIL_REASIGNADOS` | Propiedad (últimas 400 notas `{de, a}`) | `movil_reasignado` | Cada teléfono mueve su paciente de un episodio a otro |
| `MOVIL_PASE_<huella>` | Propiedad (una por pase vigente) | `pase_sesion` (huella, correo, rol, nombre, vence) | Pases de Supervisión/Coordinación (90 días). Solo huella, no el pase |
| `coord_hash_*`, `coord_sal_*`, `coord_fallidos_*`, `coord_temp_*` (por usuario) | Propiedades | `cuenta_coordinacion` | Clave de coordinación. Los hash no se copian: se reponen claves temporales |
| `ASIG_TURNO_<clave de turno>` | Propiedades (30 más recientes) | `asignacion_turno` (turno_key, json) | Equipo y reparto de camas del turno |
| `BACKUP_FOLDER_ID` | Propiedad | — (excepción a decidir por Manuel) | Carpeta de respaldos de Drive; en Django lo reemplaza el respaldo del servidor |

### 4.4 Lo que vive fuera de las hojas: caché, Drive, correo, activadores

| Elemento | Dónde vive hoy | Tabla / destino previsto en Django | Nota |
|---|---|---|---|
| Caché `firma_<correo>` (5 min) | CacheService | — (excepción a decidir por Manuel) | Solo acelera; no guarda estado durable |
| Caché `gis_<…>` (token de Google validado) | CacheService | — | Idem |
| Caché `coordses_<token>` (30 min) | CacheService | Sesión de Django (no tabla propia) | **Sí es estado**: la sesión de coordinación vive solo en caché y se pierde al vencer |
| Caché `coordcod_<usuario>` (código de recuperación por correo) | CacheService | — (excepción a decidir por Manuel) | Función escrita pero apagada (`COORD_RECUPERA_CORREO = FALSE`) |
| Caché `DOCS_LISTA` (5 min) y `rce_corr_reciente` (60 s) | CacheService | — | Solo aceleran |
| Respaldo diario de la planilla (`RCE_KINE_backup_<fecha>`), carpeta `RCE_KINE_backups` | Drive, 03:00; rotación por `BACKUP_MAX_DIARIOS` | — (excepción a decidir por Manuel) | Es un respaldo de Sheets; en Django lo reemplaza el respaldo de la base. Guardar el último como respaldo de la migración |
| Documentos de la unidad (`DOCS_FOLDER`, carpeta «Documentos de la unidad») | Drive | `documento_unidad` (título, enlace o archivo) | `svc_docs.gs` solo **enlaza** (no sube ni borra). Los archivos hay que copiarlos o seguir enlazándolos |
| Fotos de fallas de ventiladores (`FALLAS_FOTOS_FOLDER`) | Drive; la URL en `FALLAS_VM.FOTO_URL` | `falla_vm` con campo de archivo (`ImageField`) | Hay que descargar cada foto y reemplazar la URL. No son públicas |
| PDF de gasometrías (`GSA_CARPETA_ID`, subcarpeta de copiados) | Drive | `gasometria_importada` con campo de archivo, o — (excepción a decidir por Manuel) | El PDF trae nombre y RUT del paciente 🔒 (se usa para unir al episodio). Decidir si se conserva el PDF o solo los valores |
| Correo de recuperación de clave de coordinación | MailApp | — | Función apagada |
| Activadores (`backupDiario` 03:00, `gsaImportarDesdeTrigger` 06:30) | ScriptApp | Tareas programadas del servidor | No son datos, pero son comportamiento a replicar |
| Planilla vieja de Kaptus (`MOVIL_ID_PLANILLA_KAPTUS`, `svc_movil_migracion.gs`) | Otra planilla | Importación única, luego — | Es el origen histórico de la dotación y de los episodios del teléfono |

### 4.5 Lo que vive en el dispositivo (no se migra, se regenera)

| Elemento | Dónde vive hoy | Destino en Django | Nota |
|---|---|---|---|
| IndexedDB `upc-pulse`: `episodios`, `controles`, `eventos`, `apk`, `cola`, `meta` | Teléfono y PC | Siguen igual; la app se vuelve a apuntar al servidor nuevo | `src/datos/mudanza.ts` ya prepara el aviso de cambio de dirección |
| IndexedDB `identidades` | PC de estación | Sigue en la estación | La identidad no se baja al celular desde aquí |
| `localStorage` (tema, estilo, dictado, acento) | Dispositivo | — (excepción a decidir por Manuel): preferencia local | No son datos del paciente |

---

## Sin verificar

Lo que dejo dicho con honestidad. Nada de esto lo confirmé contra producción ni con una ejecución real.

1. **Solo leí código.** No abrí las planillas vivas: no sé cuántas filas hay, si las columnas de producción coinciden con `esquema.gs` (la reparación puede haber dejado columnas extra o en otro orden) ni si hay hojas que existan en producción y no en el código.
2. **Tipos de las hojas `MOVIL_*` y `PAUTAS_APLICADAS`:** el código no declara tipos; los puse «deducidos» por el uso.
3. **«No hay comprobación de rol en la web»:** lo concluyo de leer el despachador de `api.gs` y `autorizar`. No leí cada servicio por si alguno mira algo por dentro (por ejemplo, un permiso de `APOYO`). Tampoco leí `index.html` (enorme), así que lo que la pantalla esconde por perfil no lo cubrí.
4. **Perfil «interno»:** no encontré diferencias de permiso con el kinesiólogo; puede haberlas en pantallas del teléfono que no leí entero (solo hice búsquedas de texto).
5. **Tabla 0, «quién lee»:** el médico y Supervisión ven nombre/edad/RUT en el teléfono según `KAPTUS_NOMBRES_CELULAR` y `KAPTUS_RUT_CELULAR`; leí que la respuesta de `historias` no distingue por rol, pero no probé lo que cada pantalla muestra.
6. **Lista `VENT_SOPORTE` / oxigenoterapia:** que los valores salgan de `CATALOGOS` es mi lectura; no abrí `CATALOGOS` ni `catalogos.ts` entero. Tampoco comprobé qué dispositivos de oxígeno están definidos.
7. **Descripción de las familias de EVOLUCIONES** (la columna «qué guarda»): es mi lectura de los nombres; no leí la regla clínica de cada familia (hay ~10 000 líneas de `index.html` y 34 `.gs`). Las 396 columnas y sus tipos son exactos; el significado clínico de algunas (`MUE_`, `BDT_`, `UPOT_`, `VFON_`, `EDU_`) es deducido.
8. **Qué escribe el alta/ingreso desde el teléfono** en `EVOLUCIONES`/`TIMELINE`/`ARCHIVO_PACIENTES`: lo deduzco de que llama a `ingresarPaciente` y `darAltaPaciente`; no leí cada línea de esas funciones.
9. **Interruptores:** los valores por defecto (`AUTH_DEV_MODE`, `PULSE_ACTIVO`, `KAPTUS_NOMBRES_CELULAR`, `KAPTUS_RUT_CELULAR`, `KAPTUS_ENLACE_ACTIVO`) son los de `esquema.gs`; **el valor en producción puede ser otro.**
10. **`IndexedDB.identidades`:** el código dice que solo existe en el PC de estación, pero no probé en un teléfono real que no se llene.
11. **Hojas `TURNOS` e `IMPORTAR`:** no encontré uso en `v2/*.gs` por búsqueda de texto; podrían usarse desde `index.html` o por el repositorio genérico (`repo.gs`). Por eso están como excepción a decidir.
12. **Planillas «Histórico <año>»:** sé que existen por `mantenimiento.gs`, no las inspeccioné.
13. **El backend viejo de Kaptus** (`backend/apps-script/Codigo.gs`) no lo leí a fondo: el comentario de `svc_movil.gs` dice que su lógica se trajo al RCE, pero puede seguir desplegado.
14. **Jefatura de TENS (P06) y puente de Kaptus TENS (C):** el código leído no tiene rol de jefatura; no sé si hay otro código pendiente de subir.
15. **Los tipos de evento del teléfono** (47) salen de una búsqueda de texto de `tipo: "…"` en `src/core/tipos.ts` (rama `upstream/main`); puede faltar alguno.
16. **El worktree de TENS** (`servidor/tens`, `backend/tens-apps-script`) se leyó del disco del worktree, no de `upstream/main`: puede diferir de lo que está en `main`.
17. **Datos del personal:** marqué 👤 por el nombre de la columna (correo, firma, autor, PIN…). Una firma es una sigla de tres letras: la traté como dato del personal por prudencia.
18. **Marcas 🔒:** las puse por nombre de columna. Un texto libre (✍️) o un JSON puede contener datos de un paciente aunque no esté marcado 🔒; el código los revisa solo con una expresión regular de RUT.
