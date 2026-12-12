# Oráculo de paridad · bloque 1 (puertas del celular)

`scripts/movil-oraculo.cjs` ejecuta el código **real** de Diego (RCE-KINE: `build/sim/sim_srv.js` + `v2/svc_movil.gs`,
`webapp.gs`, `infra_lock.gs`, `infra_log.gs`, y por el simulador `svc_kaptus.gs`, `svc_pulse.gs`, `svc_camas.gs`,
`svc_equipos.gs`…) con hojas en memoria, reproduce los escenarios de `escenarios/` y deja en `grabaciones/` qué respondió
cada paso y qué quedó guardado. **Las grabaciones son la especificación que el lado Django debe reproducir.** Todo dato
es inventado (`@inventado.test`, RUT con dígito verificador válido pero inventados, llaves y PIN de juguete).

```bash
npm run movil:oraculo -- grabar            # regenera todas las grabaciones (o: grabar 05_sincronizar_enlace)
npm run movil:oraculo -- comprobar         # vuelve a ejecutar; código 1 si alguna grabación cambió
npm run movil:oraculo -- ver 11_cola_pendientes   # resumen por paso
```

El código de Diego se lee de `RCE_KINE_DIR` (por defecto `~/Developer/RCE-KINE`); no se copia aquí ni se modifica.
`comprobar` ignora el commit anotado: falla solo si cambia el comportamiento (sirve para detectar que Diego cambió algo).

## Escenario (`escenarios/<nombre>.json`)

```jsonc
{ "nombre": "…", "descripcion": "…",
  "hereda": "_comun",                 // opcional: fusiona otro archivo (config/propiedades/llaves por clave; siembra
                                      //   concatenando filas por hoja; pasos de la base primero)
  "reloj": {"fecha": "2026-07-01", "hora": "10:00"},   // hora de pared de America/Santiago ("HH:mm" o "HH:mm:ss")
  "camas": 14,                        // filas de CAMAS_ESTADO (1..N, libres); por defecto NUM_CAMAS
  "config": {"NUM_CAMAS": "12", "KAPTUS_ENLACE_ACTIVO": "TRUE"},  // hoja CONFIG del RCE (parte vacía)
  "llaves": {"app": "…", "estacion": "…", "app2": "…"},
  "llavesBajada": {"app": "app2", "estacion": "estacion2"},      // con qué llaves se hace la bajada final
  "propiedades": {"MOVIL_APP_TOKEN_HASH": "@huella:app", "X": null},  // null = no existe
  "sinHojasMovil": ["MOVIL_PENDIENTES_RCE"],   // hojas MOVIL_* que no existen al partir
  "siembra": {
    "CAMAS_ESTADO": [{"ID_CAMA": "3", "OCUPADA": true, …}],      // se fusiona por ID_CAMA
    "KINESIOLOGOS": […], "VENTILADORES": […], "EVOLUCIONES": […], "KAPTUS_EVENTOS": […],  // filas columna→valor
    "MOVIL_USUARIOS": [{"correo", "nombre", "turno", "rol", "museo", "tester", "pin": "1234"}],  // pin → sal+hash
    "MOVIL_EVENTOS": [{"registro": {…}}]       // o {"id","episodioId","registradoEn","json": {…}}
  },
  "pasos": [ … ] }
```

Base: todas las hojas del RCE vacías (salvo los catálogos clínicos del simulador), camas libres, Propiedades y CONFIG solo
las del escenario, y las 8 hojas `MOVIL_*` creadas por `mov_inicializarLibro()` de Diego. `_comun.json` siembra la
dotación (Ana APF con correo en KINESIOLOGOS, Bruno BES sin correo → firma por iniciales, Carla médico, Dario sin PIN y
sin firma en el RCE), Zoe ZZQ (solo en KINESIOLOGOS), 5 equipos (uno «De baja») y las camas 3 (TOT/VM) y 5 (CNAF).

**Pasos** (uno de): `post` (cuerpo → `doPost` con `postData.contents` = JSON), `postCrudo` (texto tal cual), `get`
(parámetros → `doGet`), `config` (cambia CONFIG), `propiedades` (cambia o borra con `null`), `sembrar` (agrega filas
como en `siembra`: lo que haría el PC del RCE), `editor` (función de editor: `mov_abrirRegistroLlaves`,
`mov_limpiarTodoCONFIRMAR`, `mov_limpiarPacienteCONFIRMAR` con `vars`, `mov_reenviarPendientesRce`). Opcionales:
`nota`, `reloj` (mueve el reloj antes del paso; queda movido) y `candadoFalla: [n]` (el intento n.º n de tomar el candado
en ese paso, contando `tryLock` y `waitLock` desde 1, falla).

Marcadores en `post`/`get`/`propiedades`: `"@<llave>"` → la llave; `"@huella:<llave>"` → su SHA-256 hex;
`"@pidCama:N"` → el PATIENT_ID que tiene en ese momento la cama N del RCE; `"@largo:N"` → `"x"` × N;
`{"@repetir": N, "plantilla": {…}}` → N copias con `{n}` = 0001, 0002…; `"@pase:<correo>"` → el último pase que
recibió ese correo en un `login` de la corrida (regla `pase_al_azar`). Si algún paso crea la hoja `PAUTAS_APLICADAS`
(svc_pautas.gs), el final la vuelca también.

## Grabación (`grabaciones/<nombre>.json`)

```jsonc
{ "oraculo": {"repo": "RCE-KINE", "commit": "<hash>"}, "escenario": "…", "reloj": {…},
  "pasos": [{"respuesta": {…JSON exacto que recibe el teléfono…}, "nota": "…"}],   // uno por paso del escenario
  "final": {
    "hojas": {"MOVIL_*": [{col: valor}] | null si no existe, "KAPTUS_CONTROLES": …, "CAMAS_ESTADO": …, "AUDIT_LOG": …,
              "<otra hoja del RCE que haya cambiado, p. ej. TIMELINE>": …},
    "propiedades": {"<clave que cambió respecto de la siembra>": "valor" | null si se borró},
    "vistaRce": {"turnoActual": "…", "porEpisodio": [{"pid", "controles": kaptusControlesDeEpisodio(pid),
                 "eventos": kaptusEventosDeEpisodio(pid), "controlesDelTurno": {"<turnoKey>": kaptusControlesDelTurno(pid, tk)}}]},
    "bajada": {"leer", "dotacion", "historias", "inventario", "referencia"} } }
```

- Respuestas especiales: `{"_html": "index"}` (GET sin token ni recurso sirve la app), `{"_config"|"_propiedades"|"_sembrado"|"_editor"…}` para pasos de control.
- `final` se arma **en este orden**: primero la `bajada` (GET `?token&desde=` — que tiene el efecto lateral de traer
  correcciones del RCE —, GET `recurso=dotacion`, POST `historias` con todas las camas, POST `inventario`, GET
  `recurso=referencia`), después `vistaRce`, y al final el volcado de hojas y propiedades. Por eso las hojas incluyen lo
  que dejó la bajada (p. ej. `KAPTUS_HISTORIAS` y `KAPTUS_INVENTARIO` en AUDIT_LOG).
- Hojas del RCE: columnas de `esquema.gs` en su orden, vacío = `""`. Hojas `MOVIL_*`: encabezado de la fila 1; la
  columna `json` queda como texto. `pid` de los vistaRce y filas en el orden en que aparecen (camas ocupadas, luego
  KAPTUS_CONTROLES, KAPTUS_EVENTOS, ARCHIVO_PACIENTES).
- Enmascarado: todo id aleatorio (`Utilities.getUuid`, `uid()`, `AUD_<ms>_<azar>`) → `«id»`, también dentro de otro
  texto (`MOV_«id»`). En `MOVIL_USUARIOS`, `sal` no vacía → `«sal»` y `hashPin` → `«hash:<pin>»` si verifica uno de los PIN
  que aparecen en el escenario (fórmula de Diego `mov_hashPin`), si no `«hash»`.
- Fechas: el reloj es fijo dentro de un paso; `new Date()`/`Date.now()` siguen al `SIM` de Diego en hora de Santiago,
  así que `servidorEn`, `registradoEn` de auditoría, etc. se graban con su valor real y deben coincidir.

## Qué simula y qué no

Simula: puerta real (`doPost`/`doGet` → `movilPost`/`movilGet` o `pulsePuerta`), `ContentService` (se graba el JSON),
hojas `MOVIL_*` como matrices (getRange/getValues/setValues/appendRow/deleteRow(s)/getLastRow/getDataRange),
`PropertiesService` y `CacheService` (TTL con el reloj simulado), `LockService` con fallas inyectadas, `conLock` y
`auditar` reales, `Utilities.formatDate/parseDate` con zona (incluye horario de verano), digest real.
No simula: la coerción de tipos de Sheets (fechas/números que Sheets convertiría al escribir: aquí se guarda el valor tal
cual), concurrencia real, cuotas/tiempos de Apps Script, `UrlFetchApp` externo (el enlace es siempre `LOCAL`, HTTP 200),
el HTML de la app, la capa `repo*`/`leerConfig` real (se usan los dobles del simulador de Diego: objetos, `repoUpsert`
reescribe la fila).

## Escenarios (22, 306 pasos)

Todos grabados contra RCE-KINE **0b22283** (tanda 3, 12-dic-2026): para `comprobar`los, `RCE_KINE_DIR` debe apuntar a
un árbol de ese commit (p. ej. uno sacado con `git archive 0b22283` del clon de RCE-KINE).

| Escenario | Cubre |
|---|---|
| 01_puerta_llaves | token inválido → PUERTA_CERRADA (Pulse apagado) / TOKEN_INVALIDO (Pulse encendido), sin token, ACCION_DESCONOCIDA, JSON ilegible/vacío/no objeto, GET sin llave o con la llave equivocada, GET → HTML, llave de app en identidad y de estación en app, registrarLlaves cerrado/abierto/vencido/huella inválida, registrarEstacion, desdeKaptus con llave mala |
| 02_puerta_llave_legada | MOVIL_APP_TOKEN/MOVIL_STATION_TOKEN en claro; registrar huella borra la legada; sin hoja MOVIL_AUDITORIA |
| 03_ingreso_pin_dotacion | login ok/normaliza correo/campo `rut`/no encontrado/sin PIN/PIN incorrecto/PIN numérico; definirPin primero, corto, inexistente, actual faltante/incorrecto/correcto, largo, candado (ERROR_INTERNO); dotación con filas sin @, sin nombre, mayúsculas, museo/tester |
| 04_sincronizar_apagado | 4 hojas, duplicados dentro/fuera del lote, vacío, PAYLOAD_CON_IDENTIDAD anidado y en paraRce, valor con RUT en llave permitida, SOLO_LECTURA (controles y paraRce), >200 (escritura parcial), sin id, OCUPADO_REINTENTAR, enlace sin llave |
| 05_sincronizar_enlace | CONTROL y EVENTO (PRONO, NOTA, APK, SUPERVISION_SUCCION, KTM, EXTUBACION), limpieza de datos (rango, lista, RUT, tope 300), firmas (correo, iniciales, KAPTUS), los 10 rechazos por ítem, HORA_FUTURA en el borde de 10 min, reenvío sin reescritura, relleno, MODO a la cama, pid en otra cama, madrugada y cortes 08:59/09:00/21:30 |
| 06_efectos_via_metas_filtros | METAS (nueva/vieja), vaFin extubación/reintubación (VA_KAPTUS_JSON una vez por turno), no pisa lo más nuevo, relleno, vaFin inválido, FILTRO hme/hepa/tc (manda el último), k y fecha inválidas, cama vacía, RONDA y ronda en cama de prueba |
| 07_efectos_equipos | lista más reciente por cama, VM reemplazado al pasillo, VNI/CNAF al pasillo, VM sin reemplazo queda sin uso, desconocido y de baja, dos VM a una cama (lote rechazado), reenvío y relleno no mueven, pid redirige |
| 08_efectos_traslado | traslado con pid + control del mismo lote, ya aplicado, «UCI-03», todas las ramas de rechazo, sin pid, relleno, TRASLADO_FALLO |
| 09_efectos_egreso | EGRESO → ARCHIVO_PACIENTES (Domicilio, FALLECIMIENTO, OTROS), relleno, pid que ya no está, reenvío |
| 10_efectos_anulacion_correccion | anulación y corrección del mismo episodio, de otro episodio, con hora inválida, marcas antes que su evento (otro lote y mismo lote), corrección con `anula:true` |
| 11_cola_pendientes | apagado, nada (y crea la hoja), en_espera (`candadoFalla:[2]`), entrega de pendientes, rce_perdido a 8 días, rce_sin_candado (`[3]`), reenvío desde el editor, 201 ítems |
| 12_historias | anonimización (nombre/partes/RUT), última evolución, nombres/RUT/enlaces por CONFIG, URL inválida, camas basura/repetidas/>20, pid con forma inválida fuera del censo, apagado |
| 13_equipos_sueltos | inventario, ubicarEquipos (todas las ramas y >12), altaEquipo (creado/ya_existe/inválidos/médico), fichaEquipo (serie/confirmar/inválida/inexistente/sin equipo), apagado |
| 14_ingreso_egreso_rce | ingresoRce libre con y sin nombre, completar, sin cambios, RUT manda, OTRO_PACIENTE por RUT/pid/hora, RUT inválido (celular y RCE), cama inválida (celular y RCE), médico, apagado; egresoRce egresado/ya_estaba/EN_OTRA_CAMA/SIN_VINCULO/médico/fallecimiento/cama inexistente/apagado |
| 15_mis_camas_historia | misCamas ok, cambio de dueño de cama, FIRMA_DESCONOCIDA, TURNO_LLENO, turno Noche de madrugada; guardarHistoria anonimiza, vacía, solo RUT, 1000/1001, cama vacía/inválida, médico, apagado |
| 16_referencia | guardarReferencia nueva/upsert/no cifrado (parcial)/no texto/sin episodioId/vacía/>200/candado; purgarReferencia (incluida `_verificacion`), candado, llave de app; GET referencia |
| 17_lectura_correcciones | `desde` por texto, filas sin registradoEn, JSON roto, época y borrados, correcciones y anulaciones del RCE (invierno y verano), corrección a evento ausente, origen no RCE, caché de 60 s, cursor «<», limpiarTodo |
| 18_supervision_huella_error | Supervisión en solo lectura (sincronizar en las 5 tablas, orden de tablas, antes que el médico, rol del pedido ignorado; ingresoRce/egresoRce/altaEquipo), entradaHuella (ok, `rut`, no encontrado, vacío, llave de estación) y errorCelular (dígitos largos → «#», recorte a 200, número/lista/objeto, sin detalle, no encontrado) |
| 19_pase_pautas_auditoria | (necesita `svc_movil_auditoria.gs`) pase del login (Supervisión, Coordinación, admin; kine sin admin no), pautas sin pase/pase inventado/admin sin rol (SESION_PAUTAS), pautaGuardar ok/repetida y cada validación en su orden, pauta con paciente (episodio, sin RUT), pautaListar con «RUT o CP», pautaAnular propia/ya anulada/inexistente/ajena/pasadas 24 h/Coordinación, auditoriaLeer sin pase, sin admin y del admin. El mes por defecto de pautaListar no se graba (el simulador no tiene `Session`): lo cubre `test_pautas.py` |
| 20_perfil_medico | qué sube cada perfil (`mov_rechazoPorPerfil_`): el médico sube su historia y sus tres escalas y la EVALUACION al RCE; no sube episodio, control, APK, otro evento, otra escala ni otro ítem de paraRce (SOLO_LECTURA y su detalle); un kine o sin autor no sube esas cuatro cosas desde el corte (incluido el borde) → SOLO_MEDICO; antes del corte pasan; el primer evento que falla decide; en paraRce solo cuenta `autor` |
| 21_ajuste_rce | AJUSTE_RCE: control anulado y restaurado (episodio desde MOVIL_CONTROLES, registradoEn = hora del RCE + j ms), evento restaurado, VALORES (objeto y `{}`), valores ilegibles o no objeto, anulación de evento por la vía de siempre, control ausente, hora inválida, id en eventos y controles; cursor «<» con descarte por id. La rama «recibido ilegible → hora del servidor» no se graba: el `parseDate` del simulador es más permisivo que el de Apps Script (la cubre `test_registros.py`) |
| 22_pid_intubacion | ANTES_DEL_INGRESO sin pid; con el pid de la estadía de la cama entra (también el relleno); relleno sin pid rechazado sin `rce_rechazo`; pid fuera de la unidad → PACIENTE_YA_NO_ESTA; pid de otra cama va a esa cama sin freno de hora; INTUBACION → «Intubación» y vía aérea TOT/VM en la cama |
| 23_paciente_a_la_vista | lo que manda la app desde `fix/celular-manda-pid`: guardarHistoria con `pid` (anonimización, 1000 letras, cama vacía, médico, cama que cambió de paciente) e ingresoRce con `pidVisto` (primer ingreso, reintento tras un corte, paciente del censo, otro paciente, vista libre ya ocupada, RUT que calza con otro paciente a la vista y con la cama vista libre). Diego descarta los dos campos (da lo mismo con y sin ellos); donde Django rechaza, va en `diferencias.json` (diferencia 30). En 14 y 15 quedan los pedidos de una app anterior, sin esos campos |

**Sin cubrir** (no se alcanzan sin tocar el código de Diego): `rce.estado:"error"` (excepción dentro del reenvío),
`RCE_SIN_RESPUESTA` (el enlace local siempre da HTTP 200), `DEMASIADOS` de desdeKaptus (svc_movil topa en 200),
`OCUPADO` de las acciones sueltas del RCE, `NO_SE_INGRESO`/`NO_SE_EGRESO`/`NO_SE_GUARDO`/`NO_SE_CREO`/`SIN_INVENTARIO`
(fallas internas de funciones del RCE), la coerción de tipos de Sheets, la puerta Pulse (`login`/`lectura`/
`subirControles`, flujo anterior) y las funciones de editor de limpieza por paciente/antiguos y de migración.

## Sorpresas del código de Diego (para quien porte)

1. Un POST con llave de app inválida **no** da `TOKEN_INVALIDO`: cae a Pulse y responde `PUERTA_CERRADA`; los GET sí dan `TOKEN_INVALIDO`, y un GET sin token ni recurso sirve HTML.
2. Una llave prohibida en cualquier nivel (incluida `paraRce[].datos.nombre`/`edad`) rechaza **todo** el lote; un lote >200 o un registro sin id da `ERROR_INTERNO` **después** de escribir las hojas anteriores (sin transacción). En `guardarReferencia`, `DATO_NO_CIFRADO` llega tras actualizar filas existentes.
3. El mismo id nunca reescribe: en `MOVIL_*` gana el primero y en `KAPTUS_*` el reenvío solo confirma. Pero `EGRESO` no se guarda como evento, así que su reenvío vuelve a procesarse y da `PACIENTE_YA_NO_ESTA`.
4. `TRASLADO` sin `pid`: la cama se mueve, pero el evento queda en la cama de origen (ya vacía) y se rechaza `CAMA_VACIA`; con origen vacío y destino ocupado el traslado se da por hecho y el ítem igual se rechaza `CAMA_VACIA`.
5. Equipos: `avisosEquipos` no llega al teléfono (solo a AUDIT_LOG); dos VM a una cama rechazan el lote entero en silencio; la firma de los movimientos sale solo del correo (sin las iniciales → `KAPTUS`).
6. `rce_sin_candado` responde `{estado:"entregado"}` sin conteos y deja en la cola ítems ya entregados (salen en el próximo reenvío). Los rechazados nunca se reintentan.
7. `desde` compara **texto** contra el `registradoEn` del cliente (`…13:00:00Z` > `…13:00:00.000Z`); las correcciones del RCE llevan `registradoEn` del servidor, el cursor avanza aunque la corrección se descarte y la caché de 60 s se marca antes de preguntar.
8. `definirPin` sin `pinActual` cuando ya hay PIN da `PIN_ACTUAL_INCORRECTO`; el primer PIN lo fija cualquiera con la llave de app; no hay intentos ni bloqueo.
9. Rangos distintos: el celular acepta cama 1..40 y el RCE 1..NUM_CAMAS+2 (→ `RCE_CAMA_INVALIDA`); historia ≤1000 en el celular y 20000 en el RCE; `HORA_FUTURA` tolera 10 min inclusive; la ronda en una cama de prueba se pierde en silencio.
10. `historias`: el censo repite camas si el teléfono las repite; una cama con `pid` de forma inválida sale del censo pero su historia viaja; el RCE cambia el nombre y **cada parte de ≥3 letras** por «Paciente»; svc_movil descarta `diagnostico`, `ingreso`, `dias`, `turnoPlan`, `tqtTipo`, `metas`.
11. `ingresoRce`: el RUT manda sobre el `pid` (mismo RUT con otro pid → completa); RUT con dígito malo pasa el celular y lo frena el RCE.
12. `purgarReferencia` puede borrar la fila `_verificacion` (solo `limpiarTodo` la protege). `guardarHistoria`, `fichaEquipo`, `misCamas` y `ubicarEquipos` no frenan al médico.

## Lado Django: corredor y diferencias declaradas

`movil/pruebas/paridad.py` repite cada escenario contra `/movil/exec` y `movil/pruebas/test_paridad.py` lo compara en
tres partes por escenario: `pasos`, `final_movil` (hojas `MOVIL_*`, propiedades de datos, bajada `leer`/`dotacion`/
`referencia`) y `final_rce` (hojas del RCE, `vistaRce`, bajada `historias`/`inventario`). Lo que aún depende del enlace
con el RCE está en `PENDIENTES_DEL_ENLACE` como `xfail(strict=True)` con su motivo.

Las diferencias deliberadas de un escenario van en **`diferencias.json`** (los escenarios no se tocan):
`{"<escenario>": [{"paso": n | "final", "ruta": "hojas.MOVIL_X[0]" | "" (todo), "motivo": "…", "esperadoDjango": …}]}`.
Una declaración cubre su ruta y lo que cuelga de ella, y **siempre** lleva `esperadoDjango`: el valor exacto que
Django tiene que dar ahí (sin él taparía cualquier error bajo la ruta). Solo se admite sin él con `sinEsperado`
(motivo explícito). Lo exige `test_paridad.py::test_toda_diferencia_declarada_trae_el_valor_que_debe_dar_django`.
Las reglas de equivalencia generales (llaves en el `.env`, enlace sin llave, PIN en `Credencial`, sesión en `login`,
`detalle` de ERROR_INTERNO, etc.) están en `paridad.REGLAS` y en `servidor/LEEME.md`.
