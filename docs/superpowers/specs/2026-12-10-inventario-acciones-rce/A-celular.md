# A — Puertas HTTP del celular (Kaptus Kine) en RCE-KINE Apps Script

Fuente: `/Users/manuelfuentes/Developer/RCE-KINE/v2/` (lectura; nada modificado). Citas `archivo:línea`.
Archivos leídos completos: `svc_movil.gs` (1571), `svc_kaptus.gs` (1383). Leídos además por necesidad: `webapp.gs` (puerta), `svc_pulse.gs` (despacho y sesiones; `kaptusSubirControles` entra por ahí), `svc_movil_migracion.gs` (solo cabeceras), fragmentos de `esquema.gs`, `repo.gs`, `infra_*.gs`, `svc_camas.gs`, `svc_equipos.gs`.
Ningún dato de paciente copiado.

Dos advertencias de alcance:
- **No existe `PAUTAS_APLICADAS`** en ningún `.gs` ni archivo del clon (grep sobre todo el repo: 0 resultados). Las pautas (APK, supervisión de aspiración pauta 22) viajan como EVENTOS (`APK`, `SUPERVISION_SUCCION`) en `MOVIL_EVENTOS` / `KAPTUS_EVENTOS`.
- **No existen** en estos archivos ni en el repo: `fijarDotacion`, ni los roles `KINE_CLINICO`, `INTERNO`, `SUPERVISION`, `COORDINACION`. El servidor solo mira si el rol empieza con `MED`/`MÉD` (ver §4).

---

## 1. Enrutamiento HTTP

### 1.1 Entrada
- App web de Apps Script, un solo `/exec`. `webapp.gs:5` `doGet(e)` y `webapp.gs:30` `doPost(e)`.
- **GET** (`webapp.gs:9`): si hay parámetro `token` o `recurso` → `movilGet(p)` (`svc_movil.gs:39`) → `mov_procesarGet(p)` (`svc_movil.gs:207`). Sin ellos, sirve `index.html` (la app de RCE-KINE o `?page=spike`). Parámetros GET: `token`, `recurso` (`referencia`|`dotacion`|ausente), `desde` (ISO 8601).
- **POST** (`webapp.gs:30-37`): cuerpo = `JSON.parse(e.postData.contents)` (el cliente manda `contentType: text/plain;charset=utf-8`, para evitar preflight CORS). Si `movilEsDelCelular(cuerpo)` (`svc_movil.gs:28`) → `movilPost` → `mov_procesarPost` (`svc_movil.gs:159`). Si no → `pulsePuerta(e)` (`svc_pulse.gs:93`) → `pulseAtender(cuerpo)` (`svc_pulse.gs:105`).
- `movilEsDelCelular` es verdadero si: `cuerpo.accion === "registrarLlaves"` (sin token), o `cuerpo.token` es la llave de app (`mov_tokenValido`) o la de estación (`mov_tokenEstacionValido`).
- **La acción se elige con el campo `accion` del cuerpo JSON** (POST). No hay rutas ni verbos.
- JSON ilegible → `cuerpo=null` → cae a Pulse → `PUERTA_CERRADA` (si `PULSE_ACTIVO`=FALSE) o `PETICION_INVALIDA`.

### 1.2 Tres "puertas" distintas (cada una con su llave)
| Puerta | Quién la usa | Llave (campo `token`) | Dónde se valida | Despacho |
|---|---|---|---|---|
| **Celular `mov_*`** | App Kaptus Kine (teléfono/PC) | llave de app (huella SHA-256 en prop `MOVIL_APP_TOKEN_HASH`; o tal cual en `MOVIL_APP_TOKEN` legado). Identidad del paciente: llave de estación (`MOVIL_STATION_TOKEN_HASH`/`MOVIL_STATION_TOKEN`) | `svc_movil.gs:233`, `:251` | `mov_procesarPost` `svc_movil.gs:159` (switch por `accion`) y `mov_procesarGet` `:207` |
| **Enlace servidor `kaptus*`** | (hoy) `svc_movil` hacia sí mismo vía `mov_UrlFetchLocal` (en memoria). También alcanzable por HTTP con la llave | `KAPTUS_SERVIDOR_TOKEN` (prop del script, en claro) + `CONFIG.KAPTUS_ENLACE_ACTIVO`=TRUE | cada función `kaptus*` repite el chequeo (`svc_kaptus.gs:298-300`, etc.) | `pulseAtender` `svc_pulse.gs:108-118` (ANTES de mirar `PULSE_ACTIVO`) |
| **Pulse (prototipo)** | `login` por FIRMA+PIN, `lectura`, `subirControles` | `PULSE_APP_TOKEN` + `PULSE_PIN_PEPPER` (props) + `CONFIG.PULSE_ACTIVO`=TRUE | `svc_pulse.gs:119-124` | `svc_pulse.gs:125-131` |

Nota: el cliente móvil actual usa la puerta 1 (`sincronizar`, etc.). `subirControles` (Pulse, sesión por FIRMA) es el flujo anterior y sigue vivo en `svc_kaptus.gs`.

### 1.3 Sobre de respuesta
- Siempre HTTP 200 y JSON (`mov_respuesta`, `svc_movil.gs:218`, `ContentService` JSON). Éxito: `{ok:true, ...campos}` (plano, **sin** `data` anidado; distinto de `ok(data)` interno del RCE que da `{ok:true,data}`). Error: `{ok:false, error:"CODIGO", ...extras}`.
- Excepción no capturada: `{ok:false, error:"ERROR_INTERNO", detalle:String(err)}` (`svc_movil.gs:37,41`); en Pulse: `{ok:false,error:'ERROR_INTERNO'}` sin detalle (`svc_pulse.gs:132`).
- Las funciones `kaptus*` devuelven el mismo formato plano `{ok, ...}`. (Las funciones internas de RCE `err()`/`ok()` usan `{ok:false,error:msg,codigo}`; `svc_movil` las traduce a `RCE_<error>`.)

### 1.4 Códigos de error
Puerta celular (`svc_movil`): `TOKEN_INVALIDO`, `ACCION_DESCONOCIDA`, `ERROR_INTERNO`, `OCUPADO_REINTENTAR` (sincronizar/guardarReferencia/purgarReferencia: `tryLock(30000)` falló), `PAYLOAD_CON_IDENTIDAD` (+`llaves:[ruta…]`), `SOLO_LECTURA`, `DATO_NO_CIFRADO`, `REGISTRO_CERRADO`, `HUELLA_INVALIDA`, `USUARIO_NO_ENCONTRADO`, `PIN_NO_DEFINIDO`, `PIN_INCORRECTO`, `PIN_DEMASIADO_CORTO`, `PIN_ACTUAL_INCORRECTO`, `RCE_ENLACE_APAGADO`, `RCE_SIN_RESPUESTA` (+`http`), `RCE_<error del RCE>`, `CAMA_INVALIDA`, `RUT_INVALIDO`, `SIN_VINCULO`, `FALTA_EQUIPO`, `HISTORIA_VACIA`, `HISTORIA_LARGA`.
Enlace servidor (`kaptus*`): `ENLACE_APAGADO`, `TOKEN_INVALIDO`, `PETICION_INVALIDA`, `DEMASIADOS`, `CAMA_INVALIDA`, `CAMA_VACIA`, `RUT_INVALIDO`, `NO_SE_INGRESO`, `NO_SE_GUARDO`, `NO_SE_EGRESO`, `NO_SE_CREO`, `NO_SE_PUDO_MOVER`, `OTRO_PACIENTE_EN_CAMA` (+`ingreso`), `EN_OTRA_CAMA` (+`cama`), `SIN_VINCULO`, `SIN_INVENTARIO`, `EQUIPO_NO_EXISTE`, `NOMBRE_INVALIDO`, `CATEGORIA_INVALIDA`, `SERIE_INVALIDA`, `FIRMA_DESCONOCIDA`, `TURNO_LLENO`, `HISTORIA_VACIA`, `HISTORIA_LARGA`.
Rechazos por ítem (en `rechazados[].motivo`): `ID_INVALIDO`, `CAMA_INVALIDA`, `HORA_INVALIDA`, `HORA_FUTURA`, `SIN_EPISODIO`, `DE_OTRA_FIRMA`, `SESION_VENCIDA`, `PACIENTE_YA_NO_ESTA`, `CAMA_VACIA`, `ANTES_DEL_INGRESO`, `EVENTO_DESCONOCIDO`, `TIPO_INVALIDO`, `TRASLADO_CAMAS_INVALIDAS`, `TRASLADO_OTRO_PACIENTE`, `TRASLADO_ORIGEN_VACIA`, `TRASLADO_DESTINO_OCUPADA`, `TRASLADO_FALLO`.
Pulse: `PUERTA_CERRADA`, `PETICION_INVALIDA`, `TOKEN_INVALIDO`, `ACCION_DESCONOCIDA`, `CREDENCIALES_INVALIDAS`, `USUARIO_BLOQUEADO` (+`minutos`), `PIN_NO_DEFINIDO`, `PIN_DEBE_CAMBIARSE`, `PIN_INVALIDO`, `PIN_ACTUAL_INCORRECTO`, `SESION_INVALIDA` (lectura), `SESION_VENCIDA` (subirControles), `OCUPADO` (no `OCUPADO_REINTENTAR`), `LECTURA_RECHAZADA`.

**Sutileza de enrutamiento:** un POST con token de app inválido NO da `TOKEN_INVALIDO`: `movilEsDelCelular`=false, cae a Pulse y responde `PUERTA_CERRADA` (Pulse apagado) o `TOKEN_INVALIDO` (Pulse encendido). `TOKEN_INVALIDO` de `mov_procesarPost` solo sale cuando el token de app es válido pero la acción de identidad (`guardarReferencia`/`purgarReferencia`) exige el de estación (`svc_movil.gs:163-169`). En GET, `TOKEN_INVALIDO` sí sale siempre (`:209,:212`).

### 1.5 Autenticación (resumen)
- Llave de app: cualquier acción de `mov_procesarPost` excepto identidad y `registrarLlaves`. No hay token de sesión del profesional: `login` solo verifica PIN y devuelve `{ok,correo}`; las demás acciones confían en el campo `correo`/`autor` del cuerpo (ver §6).
- Llave de estación: `guardarReferencia`, `purgarReferencia`, GET `recurso=referencia`.
- Llave del enlace (`KAPTUS_SERVIDOR_TOKEN`): `svc_movil` la lee de Propiedades y la inyecta (`svc_movil.gs:589-595`); sin ella o con `kaptusEnlaceActivo()`=FALSE, `mov_enlaceRce_()` devuelve null y las acciones responden "apagado".
- Sesión Pulse: token `FIRMA.<64 hex>`; ver §4.

---

## 2. Tabla de acciones

Convenciones: "RCE" = hojas del RCE propiamente tal. `L`=LockService script lock. `P`=PropertiesService. Roles: el servidor no distingue roles salvo `MEDICO` (solo lectura) en `sincronizar`, `ingresoRce`, `egresoRce`, `altaEquipo` (chequeo `mov_autorSoloLectura_`, `svc_movil.gs:509`). Los demás son abiertos a quien tenga la llave de app.

### 2.1 Puerta celular — svc_movil.gs (19 acciones: 16 POST + 3 GET)

| # | Acción (campo `accion` o GET) | Función (archivo:línea) | Quién | Entrada (campos) | Salida | Lee | Escribe / efecto | P / Cache / L |
|---|---|---|---|---|---|---|---|---|
| 1 | POST `registrarLlaves` | `mov_registrarLlaves` svc_movil.gs:291 | nadie (sin token) pero solo con "registro abierto" (15 min) | `huellaApp?:string(64 hex)`, `huellaEstacion?:string(64 hex)` | `{ok:true}` / `REGISTRO_CERRADO`, `HUELLA_INVALIDA` | P `MOVIL_REGISTRO_LLAVES_HASTA` | P: `MOVIL_APP_TOKEN_HASH`, `MOVIL_STATION_TOKEN_HASH` (borra las legadas `MOVIL_APP_TOKEN`/`MOVIL_STATION_TOKEN`), borra `MOVIL_REGISTRO_LLAVES_HASTA`. Auditoría `llaves_registradas` | P; sin L |
| 2 | POST `registrarEstacion` | `mov_registrarLlaves(null, huella)` :181 | llave de app | `huella:string(64 hex)` | igual que #1 | ídem | ídem (solo huella de estación; exige registro abierto) | P |
| 3 | POST `login` | `mov_login` svc_movil.gs:376 | llave de app | `correo` (o `rut`, legado; se toma `correo||rut`), `pin` | `{ok:true,correo}` / `USUARIO_NO_ENCONTRADO` / `PIN_NO_DEFINIDO` / `PIN_INCORRECTO` | MOVIL_USUARIOS (cols correo,sal,hashPin); P `MOVIL_PIN_PEPPER` | MOVIL_AUDITORIA: `login` / `login_fallido`. Sin contador de fallos, sin bloqueo, sin sesión | P |
| 4 | POST `definirPin` | `mov_definirPin` :389 | llave de app | `correo`(o `rut`), `pinActual?`, `pinNuevo` (≥4 chars, sin máximo) | `{ok:true}` / `PIN_DEMASIADO_CORTO` / `USUARIO_NO_ENCONTRADO` / `PIN_ACTUAL_INCORRECTO` | MOVIL_USUARIOS | MOVIL_USUARIOS col B (`sal`=uuid sin guiones) y col C (`hashPin`). Auditoría `pin_definido`. Primer PIN (hash vacío) se define sin PIN previo | `L.waitLock(20000)` (lanza si no); P pimienta |
| 5 | POST `sincronizar` | `mov_sincronizar` :528 | llave de app; MEDICO rechazado | `episodios[]`, `controles[]`, `eventos[]`, `apk[]` (cada registro `{id:string, episodioId?, registradoEn?:ISO, ...}`), `paraRce[]` (ver §3.5), `rutAutor?` | `{ok:true, episodios:{insertados,duplicados}, controles:{…}, eventos:{…}, apk:{…}, servidorEn:ISO, rce:{estado:"apagado"\|"nada"\|"entregado"\|"en_espera"\|"error", enviados?, rechazados?, enEspera?, pendientes?, detalle?}}` / `PAYLOAD_CON_IDENTIDAD`+`llaves` / `SOLO_LECTURA` / `OCUPADO_REINTENTAR` | MOVIL_USUARIOS (dotación, para detectar MEDICO); ids de cada hoja destino; MOVIL_PENDIENTES_RCE | MOVIL_EPISODIOS, MOVIL_CONTROLES, MOVIL_EVENTOS, MOVIL_APK: fila `[id, episodioId, registradoEn, JSON.stringify(registro)]` (append). Luego reenvío al RCE (#`desdeKaptus`). MOVIL_PENDIENTES_RCE `[id,creado,json]`. MOVIL_AUDITORIA `rechazo_identidad`, `rechazo_solo_lectura`, `rce_rechazo`, `rce_perdido`, `rce_sin_candado` | `L.tryLock(30000)` solo en el guardado; 2º candado (30 s) en reenviar |
| 6 | POST `historias` | `mov_historiasDesdeRce` :960 | llave de app | `camas:int[]` (se toman ≤20, 1..40) | `{ok:true, historias:[{cama,texto,firma,fecha,pendientes:string[],plan}], pacientes?:[{cama,nombre,edad:int\|null,rut?}], censo?:[…§3.4], enlaces?:{synapse,lis}}` / `{ok:true,historias:[],estado:"apagado"}` si enlace apagado / `RCE_SIN_RESPUESTA` / `RCE_<err>` | vía `historiasEntrega` (ver 2.2 #2) | nada (pasa de largo; no se guarda nada aquí) | — |
| 7 | POST `inventario` | `mov_inventarioDesdeRce` :740 | llave de app | — | `{ok:true,equipos:[{nombre≤40,categoria,ubicacion,cama:int\|null,enUso:bool,estado,detalle≤40,serie≤40,marca≤40,modelo≤40}]}` (≤200); apagado: `{ok:true,equipos:[],estado:"apagado"}` | vía `inventarioEquipos` | nada | — |
| 8 | POST `ubicarEquipos` | `mov_ubicarEquiposEnRce` :773 | llave de app | `correo`, `movimientos:[{equipo,tipo,detalle?,enUso?}]` (≤12; `equipo` y `tipo` obligatorios) | `{ok:true,movidos:int,avisos:string[]}` / `RCE_ENLACE_APAGADO` | MOVIL_USUARIOS (para firma = iniciales) | vía `ubicarEquipos` | — |
| 9 | POST `ingresoRce` | `mov_ingresoHaciaRce` :807 | llave de app; MEDICO rechazado | `correo`, `datos:{cama:1..40, rut?, ts?'yyyy-MM-dd HH:mm', via, soporte, modo, sexo, talla, edad, calibre, fijacionCm, nombre, diagnostico, codHospital, residente 'R\d', pid /^[A-Za-z0-9-]{8,64}$/}` | `{ok:true,estado,pid,paciente:{cama,nombre,edad:int\|null,rut},avisos}` / `CAMA_INVALIDA` / `SOLO_LECTURA` / `RUT_INVALIDO` | MOVIL_USUARIOS | vía `ingresoKaptus` (nada se guarda en MOVIL_*) | — |
| 10 | POST `egresoRce` | `mov_egresoHaciaRce` :845 | llave de app; MEDICO rechazado | `correo`, `cama:1..40`, `pid`, `destino` (≤60) | `{ok:true,estado}` / `SIN_VINCULO` / `SOLO_LECTURA` | MOVIL_USUARIOS | vía `egresoKaptus` | — |
| 11 | POST `altaEquipo` | `mov_altaEquipoEnRce` :862 | llave de app; MEDICO rechazado | `correo`, `nombre`≤40, `categoria`≤10, `modelo`≤40 | `{ok:true,estado,equipo,ubicacion}` | MOVIL_USUARIOS | vía `altaEquipo` | — |
| 12 | POST `fichaEquipo` | `mov_fichaEquipoEnRce` :880 | llave de app (¡no chequea MEDICO!) | `correo`, `equipo` (obligatorio→`FALTA_EQUIPO`), `serie?:string`≤40, `confirmar?:bool` | `{ok:true,equipo,serie,confirmado}` | MOVIL_USUARIOS | vía `fichaEquipo` | — |
| 13 | POST `misCamas` | `mov_misCamasEnRce` :905 | llave de app | `correo`, `camas:int[]` (≤30, 1..40, únicas) | `{ok:true,firma,turno}` | MOVIL_USUARIOS | vía `misCamas` | — |
| 14 | POST `guardarHistoria` | `mov_historiaHaciaRce` :936 | llave de app (¡sin chequeo MEDICO!) | `correo`, `cama:1..40`, `texto` (se borran RUT; vacío→`HISTORIA_VACIA`; >1000→`HISTORIA_LARGA`) | `{ok:true,cama,texto≤1000,firma,fecha}` | MOVIL_USUARIOS | vía `guardarHistoria` | — |
| 15 | POST `guardarReferencia` | `mov_guardarReferencia` :1092 | **llave de estación** | `referencias:[{episodioId, registradoEn?, dato:/^v1\.[A-Za-z0-9+/=]+\.[A-Za-z0-9+/=]+$/}]` (≤200) | `{ok:true,guardadas:n}` / `DATO_NO_CIFRADO` / `OCUPADO_REINTENTAR` | MOVIL_REFERENCIA (mapa episodioId→fila) | MOVIL_REFERENCIA: UPSERT por episodioId; fila `[episodioId, episodioId, registradoEn, JSON{episodioId,registradoEn,dato}]` (la col. D se llama `dato` pero guarda un JSON). Auditoría `referencia_guardada` | `L.tryLock(30000)` |
| 16 | POST `purgarReferencia` | `mov_purgarReferencia` :1130 | **llave de estación** | `episodioIds:string[]` | `{ok:true,purgadas:n}` | MOVIL_REFERENCIA | `deleteRow` (borrado físico, de abajo arriba). Auditoría `referencia_purgada` | `L.tryLock(30000)` |
| 17 | GET `?recurso=referencia&token=` | `mov_procesarGet` :208 | llave de estación | — | `{ok:true,referencias:[{episodioId,registradoEn,dato}]}` (todas, sin `desde`) | MOVIL_REFERENCIA | — | — |
| 18 | GET `?recurso=dotacion&token=` | :213 → `mov_leerDotacion` :360 | llave de app | — | `{ok:true,dotacion:[{correo,nombre,turno,rol,museo:bool,tester:bool}]}` | MOVIL_USUARIOS (cols 0,3,4,5,6,7). Omite filas sin "@" en correo o sin nombre. `turno`,`rol` en MAYÚSCULAS | — | — |
| 19 | GET `?token=&desde=ISO` (sin `recurso`) | :215 → `mov_leer` :1242 | llave de app | `desde?:ISO` | `{ok:true, epoca:string, borrados:string[], episodios:[…], controles:[…], eventos:[…], apk:[…], servidorEn:ISO}` (cada elemento = el JSON original del registro) | MOVIL_EPISODIOS/CONTROLES/EVENTOS/APK; P `MOVIL_DATOS_EPOCA`, `MOVIL_EPISODIOS_BORRADOS` (JSON array) | Efecto lateral: `mov_traerCorreccionesRce_` (ver §3.6) escribe MOVIL_EVENTOS y P `MOVIL_RCE_CORR_DESDE` | Cache `rce_corr_reciente` 60 s; `L.tryLock(10000)` |

Funciones solo de editor (no HTTP) en `svc_movil.gs`: `mov_abrirRegistroLlaves` :275 (P `MOVIL_REGISTRO_LLAVES_HASTA`=ahora+15 min), `mov_inicializarLibro` :1287 (crea 8 hojas + pimienta `MOVIL_PIN_PEPPER`=uuid), `mov_limpiarTodoSIMULACRO/CONFIRMAR` :1343/:1352 (borra filas clínicas, fija P `MOVIL_DATOS_EPOCA`=ahora y `MOVIL_EPISODIOS_BORRADOS`="[]"), `mov_limpiarPacienteSIMULACRO/CONFIRMAR` :1389/:1394 (borra filas de un episodio y agrega su id a `MOVIL_EPISODIOS_BORRADOS`, tope 500), `mov_limpiarEpisodiosAntiguos*` :1505/:1515 (quita `edad`/`diagnostico` de MOVIL_EPISODIOS; única excepción a "solo agregar"), `mov_probarHistoriasRce`, `mov_probarEnlaceRce`, `mov_reenviarPendientesRce`. En `svc_movil_migracion.gs`: `movilMigrar*`, `movilNuevaLlaveApp`, `movilCompletar*`. También `mov_doGet`/`mov_doPost` (:108,:120), `mov_servirApp`, `mov_rcePost`/`mov_rceGet` (google.script.run): **no se usan** como puerta (la puerta real es webapp.gs); código heredado.

### 2.2 Enlace servidor — svc_kaptus.gs (11 acciones, entran por `pulseAtender`, llave `KAPTUS_SERVIDOR_TOKEN`)

Todas: primero `if (!llave || !kaptusEnlaceActivo()) → {ok:false,error:'ENLACE_APAGADO'}`; luego `token !== llave → TOKEN_INVALIDO`. `svc_movil` las invoca en memoria (`mov_UrlFetchLocal` llama a `pulseAtender` y finge HTTP 200). Firma de quien anota: `_kaptusFirmaDe(it, firmas)` (§4.5).

| # | `accion` (RCE) ← acción celular | Función (archivo:línea) | Entrada | Salida | Lee | Escribe en RCE (cómo) | P / L |
|---|---|---|---|---|---|---|---|
| 1 | `desdeKaptus` ← `sincronizar`.paraRce | `kaptusDesdeServidor` svc_kaptus.gs:297 | `{token, items:[Item]}` ≤200 (`DEMASIADOS`); lista vacía → `{ok:true,recibidos:[],rechazados:[],enlace:'listo'}`. Item: `{id:string /^[A-Za-z0-9_-]{6,64}$/, tipo:'CONTROL'\|'EVENTO', cama:int, horaToma:'yyyy-MM-dd HH:mm', autor:correo, firma?:iniciales, pid?:string, relleno?:bool, evento?:CODIGO (si EVENTO), datos?:obj, eventos?:[{tipo,hora}] (si CONTROL), equipos?:[{equipo,enUso}]}` | `{ok:true,recibidos:[id],rechazados:[{id,motivo}],avisosEquipos:[string]}` | KINESIOLOGOS (firmas), KAPTUS_EVENTOS, KAPTUS_CONTROLES (ids ya vistos y marcas), CAMAS_ESTADO, VENTILADORES; CONFIG `NUM_CAMAS` | KAPTUS_CONTROLES (upsert), KAPTUS_EVENTOS (upsert/actualizar), y por efecto: CAMAS_ESTADO (`MODO`, vía aérea `_kaptusViaACama`, metas, filtros), `moverACamaVacia` (TRASLADO), `moverVentiladoresLote`+`VENTILADORES`/`MOVIMIENTOS_VM` (equipos), `equipoFiltroFecha`/`equipoCheck` (`CHECK_EQUIPOS`), `darAltaPaciente` (EGRESO → `ARCHIVO_PACIENTES`, limpia cama), AUDIT_LOG (`KAPTUS_ENLACE`, `KAPTUS_EGRESO`) | `_pulseConLock` (10 s) para el lote; los efectos previos toman su propio `conLock`. Sin P propias |
| 2 | `historiasEntrega` ← `historias` | `kaptusHistoriasEntrega` :734 | `{token,camas:int[]}` (≤40) | `{ok:true,historias:[{cama,texto,firma,fecha,pendientes:string[≤8],plan,turnoPlan}], pacientes:[{cama,nombre,edad,diagnostico?,ingreso?,dias?,rut?}], censo:[…], enlaces?:{synapse,lis}}` | CAMAS_ESTADO (`HISTORIA_*`,NOMBRE,RUT,EDAD,DIAGNOSTICO,TS_INGRESO,FECHA_INGRESO…), EVOLUCIONES (última por `TURNO_KEY` máx del `PATIENT_ID`: `PLAN_PENDIENTES`,`PLAN_PLANES`); CONFIG `KAPTUS_NOMBRES_CELULAR`,`KAPTUS_RUT_CELULAR`,`SYNAPSE_URL`,`LIS_URL` | solo AUDIT_LOG `KAPTUS_HISTORIAS` | — |
| 3 | `inventarioEquipos` ← `inventario` | `kaptusInventarioEquipos` :1029 | `{token}` | `{ok:true,equipos:[{nombre,categoria,ubicacion,cama,enUso,estado,detalle,serie,marca,modelo}]}` ordenado por nombre (`localeCompare('es',{numeric:true})`) | VENTILADORES (ACTIVO, no "baja") | AUDIT_LOG `KAPTUS_INVENTARIO` | — |
| 4 | `ubicarEquipos` ← `ubicarEquipos` | `kaptusUbicarEquipos` :1058 | `{token,autor,firma?,movimientos:[{equipo,tipo:CAMA\|BODEGA\|EQUIPOS\|PRESTAMO\|PASILLO,detalle?,enUso?}]}` (≤12) | `{ok:true,movidos,avisos}` / `SIN_INVENTARIO` / `NO_SE_PUDO_MOVER`+avisos | VENTILADORES | `moverVentiladoresLote` (VENTILADORES+MOVIMIENTOS_VM, motivo 'Kaptus · ronda'), `VENTILADORES.EN_USO`; AUDIT_LOG `KAPTUS_UBICAR` | — |
| 5 | `fichaEquipo` ← `fichaEquipo` | `kaptusFichaEquipo` :1215 | `{token,autor,firma?,equipo,serie?:string,confirmar?:bool}` | `{ok:true,equipo,serie,confirmado}` / `SERIE_INVALIDA` / `EQUIPO_NO_EXISTE` / `SIN_INVENTARIO` | VENTILADORES | `VENTILADORES.NUM_SERIE`+`TIMESTAMP`; MOVIMIENTOS_VM (fila DESDE=HACIA, MOTIVO 'Confirmado en Kaptus'); AUDIT_LOG | `conLock` |
| 6 | `altaEquipo` ← `altaEquipo` | `kaptusAltaEquipo` :1188 | `{token,autor,firma?,nombre /^[A-Za-z0-9ÁÉÍÓÚáéíóúÑñº° ._\/-]{2,40}$/,categoria:VM\|VNI\|CNAF\|APOYO,modelo?}` | `{ok:true,estado:'creado'\|'ya_existe',equipo,ubicacion}` | VENTILADORES | `guardarVentilador` (nuevo en BODEGA, obs 'Cargado desde Kaptus (bodega)'); AUDIT_LOG | — |
| 7 | `ingresoKaptus` ← `ingresoRce` | `kaptusIngreso` :1106 | `{token,autor,firma?,cama,ts?,via:TOT\|TQT\|Natural,soporte,modo,sexo:M\|F,talla,edad(15..110),calibre?,fijacionCm?,nombre?,rut?,diagnostico?,codHospital?,residente?,pid?}` | `{ok:true,estado:'ingresado'\|'completado'\|'sin_cambios',pid,paciente:{nombre,edad,rut},avisos}` / `OTRO_PACIENTE_EN_CAMA` / `RUT_INVALIDO` / `CAMA_INVALIDA` | CAMAS_ESTADO | cama libre: `ingresarPaciente` (CAMAS_ESTADO; nombre provisorio `"Sin nombre · cama N"`); cama ocupada: `guardarIdentificacion` (solo completa campos vacíos). AUDIT_LOG `KAPTUS_INGRESO`/`KAPTUS_IDENTIFICACION` | — |
| 8 | `egresoKaptus` ← `egresoRce` | `kaptusEgreso` :850 | `{token,autor,firma?,cama,pid,destino}` | `{ok:true,estado:'egresado'\|'ya_estaba'}` / `EN_OTRA_CAMA`+`cama` / `NO_SE_EGRESO`+`detalle` / `SIN_VINCULO` / `CAMA_INVALIDA` | CAMAS_ESTADO | `darAltaPaciente` (motivo desde `_KAPTUS_DEST_MOTIVO` :844, default 'Traslado a sala'; archiva en ARCHIVO_PACIENTES, libera cama); AUDIT_LOG | — |
| 9 | `misCamas` ← `misCamas` | `kaptusMisCamas` :1255 | `{token,autor,firma,camas:int[]}` | `{ok:true,firma,turno:turnoKey,camas:[n]}` / `FIRMA_DESCONOCIDA` / `TURNO_LLENO` | P `ASIG_TURNO_<turnoKey>` | P `ASIG_TURNO_<turnoKey>` = JSON `{team:[firma],assign:{"<cama>":firma}}`; `_asigPodarViejas`; AUDIT_LOG `KAPTUS_MIS_CAMAS` | `conLock` |
| 10 | `guardarHistoria` ← `guardarHistoria` | `kaptusGuardarHistoria` :713 | `{token,autor,firma?,cama,texto}` | `{ok:true,cama,texto,firma,fecha}` / `HISTORIA_VACIA` / `HISTORIA_LARGA` (>20000) / `CAMA_VACIA` / `NO_SE_GUARDO` | CAMAS_ESTADO | `guardarHistoriaEntrega` → CAMAS_ESTADO `HISTORIA_ENTREGA`,`HISTORIA_FIRMA`,`HISTORIA_FECHA` (texto anonimizado); AUDIT_LOG | `conLock` |
| 11 | `correccionesEventos` ← (GET sin recurso, `mov_traerCorreccionesRce_`) | `kaptusCorreccionesEventos` :576 | `{token,desde?:string 'RECIBIDO_EN'}` | `{ok:true,correcciones:[{id,corrige,en,anula:bool,motivo,firma,recibido}]}` (≤100, orden ascendente) | KAPTUS_EVENTOS (CODIGO='CORRECCION', `DATOS_JSON.origen==='RCE'`, `RECIBIDO_EN >= desde`) | nada | — |

### 2.3 Puerta Pulse que usa svc_kaptus (para completar)

| Acción | Función | Entrada | Salida | Escribe |
|---|---|---|---|---|
| `subirControles` (Pulse, requiere `PULSE_ACTIVO`+`PULSE_APP_TOKEN`) | `kaptusSubirControles` svc_kaptus.gs:166 | `{token(app Pulse), sesion, controles:[{id,cama,patientId,horaToma,datos:{KAPTUS_CAMPOS},eventos:[{tipo,hora}]}]}` ≤60 (`DEMASIADOS`) | `{ok:true,recibidos:[id],rechazados:[{id,motivo}]}` / `SESION_VENCIDA` / `PETICION_INVALIDA` / `OCUPADO` | KAPTUS_CONTROLES (upsert por `ID_CONTROL`; REEMPLAZA si mismo id y misma firma; `DE_OTRA_FIRMA` si otra); AUDIT_LOG `KAPTUS_SUBIR` |
| `login` (Pulse) | `pulseLogin` svc_pulse.gs:216 | `{token,usuario:FIRMA,pin}` | `{ok:true,sesion,firma,vence,turnoKey}` | KINESIOLOGOS (PIN_FALLIDOS, PIN_BLOQUEO_HASTA); P `pulse_ses_<FIRMA>` |
| `definirPin` (Pulse) | `pulseDefinirPin` :251 | `{token,usuario,pinActual,pinNuevo}` (4–12) | `{ok:true}` | KINESIOLOGOS PIN_SAL/HUELLA/…; borra sesiones |
| `lectura` (Pulse) | `pulseLectura` :556 | `{token,sesion}` | `{ok,leidoEn,turnoKey,firma,origen:'RCE',camas:[…lista cerrada…],misCamas:[n]}` | AUDIT_LOG |

No pertenecen a los dos archivos pero sí a Pulse: `pulseLectura` y la lista cerrada `PULSE_CAMPOS_CAMA` (svc_pulse.gs:81-83) / `_PULSE_HOJA_DIRECTAS` (:44-54). Si el celular nuevo no usa Pulse, no hace falta portarlas; preguntar a Diego.

Funciones del RCE (no HTTP, `google.script.run`) definidas en svc_kaptus.gs: `coordCorregirEventoKaptus` :526 (`COORD_CORREGIR_EVENTO`, api.gs:193), `guardarIdentificacion` :922 (api.gs:120), `guardarHistoriaEntrega` :686 (api.gs:122), `guardarMetasCama` :1317 (api.gs:124); lecturas para sábana/evolución: `kaptusControlesDeEpisodio` :220, `kaptusEventosDeEpisodio` :607, `kaptusControlesDelTurno` :908, `_kaptusControlesDeFilas` :228, `_kaptusEventosDeFilas` :615. Utilidades editor: `kaptusGenerarLlaveEnlace` :639 (P `KAPTUS_SERVIDOR_TOKEN` = 2 uuid sin guiones, 64 hex).

### 2.4 Hojas: columnas exactas
**MOVIL_EPISODIOS / MOVIL_CONTROLES / MOVIL_EVENTOS / MOVIL_APK**: `id | episodioId | registradoEn | json` (svc_movil.gs:1291-1294). Fila = `[r.id, r.episodioId||"", r.registradoEn||"", JSON.stringify(r)]` (:498). Esquema libre dentro del JSON (lo define la app TypeScript, fuera del repo).
**MOVIL_REFERENCIA**: `id | episodioId | registradoEn | dato` (:1295), pero `dato` guarda `JSON{episodioId,registradoEn,dato:"v1.<iv>.<datos>"}` (:1111-1112). Fila especial `episodioId="_verificacion"` (`mov_ID_VERIFICACION_REFERENCIA` :1333) nunca se borra con limpiarTodo.
**MOVIL_USUARIOS**: `correo | sal | hashPin | nombre | turno | rol | museo | tester` (`mov_COLUMNAS_USUARIOS` :1323). `museo`/`tester` verdaderos si `TRUE|SI|SÍ|1`.
**MOVIL_AUDITORIA**: `registradoEn | usuario | accion | detalle` (:1297; `usuario` guarda el correo; se llama `rut` en el código). Si la hoja no existe, la auditoría se omite en silencio (:1272).
**MOVIL_PENDIENTES_RCE**: `id | creado | json` (:1298). **MOVIL_APK** guarda pautas APK firmadas.
**KAPTUS_CONTROLES** (esquema.gs:652): `ID_CONTROL, ID_CAMA, PATIENT_ID, FECHA, TURNO, TURNO_KEY, HORA_TOMA, FIRMA, ESTADO('vigente'|'revisar'|'anulado'), DATOS_JSON, EVENTOS_JSON, RECIBIDO_EN`.
**KAPTUS_EVENTOS** (esquema.gs:661): `ID_EVENTO, ID_CAMA, PATIENT_ID, FECHA, TURNO, TURNO_KEY, HORA, CODIGO, FIRMA, ESTADO('vigente'|'anulado'), DATOS_JSON, RECIBIDO_EN`.
**KINESIOLOGOS** (esquema.gs:512): `FIRMA, NOMBRE, EMAIL, APOYO, ACTIVO, TRATAMIENTO, CUMPLE, PIN_SAL, PIN_HUELLA, PIN_FALLIDOS, PIN_BLOQUEO_HASTA, PIN_TEMPORAL`.
**AUDIT_LOG** (infra_log.gs): `ID, TIMESTAMP, USUARIO_EMAIL, FIRMA, ACCION, ENTIDAD, ID_ENTIDAD, PATIENT_ID, RESUMEN`.
**PAUTAS_APLICADAS**: no existe.
Columnas de CAMAS_ESTADO tocadas por estos archivos: `ID_CAMA, PATIENT_ID, OCUPADA, TS_INGRESO, FECHA_INGRESO, NOMBRE, RUT, EDAD, SEXO, DIAGNOSTICO, COD_HOSPITAL, RESIDENTE, TALLA_CM, VIA_AEREA, SOPORTE, MODO, TOT_NUMERO, TOT_CM_LABIO, TQT_CALIBRE, TQT_TIPO, VA_PREV_DIAS, TS_DATOS_VA, TS_INICIO_VA, FECHA_INICIO_VA, TS_INICIO_SOPORTE, FECHA_INICIO_SOPORTE, METAS_JSON, TS_METAS, FASE_JSON, VA_KAPTUS_JSON, DISP_HME_FECHA, DISP_TC_FECHA, DISP_HEPA_FECHA, HISTORIA_ENTREGA, HISTORIA_FIRMA, HISTORIA_FECHA, AISLAMIENTO…`. VENTILADORES: `ID_VM, NOMBRE, ACTIVO, ESTADO, UBIC_TIPO, UBIC_DETALLE, EN_USO, NUM_SERIE, MARCA, MODELO, TIMESTAMP`. MOVIMIENTOS_VM: `ID_MOV, ID_VM, TIMESTAMP, FECHA, DESDE, HACIA, MOTIVO, FIRMA, AUTOR_EMAIL`.

Efectos sobre **EVOLUCIONES, TIMELINE, PROCEDIMIENTOS**: estos dos archivos **no los escriben**. Leen `EVOLUCIONES` (`kaptusHistoriasEntrega`, solo `PLAN_PENDIENTES`,`PLAN_PLANES`,`TURNO_KEY`,`PATIENT_ID`). Lo que sí ocurre indirectamente: `darAltaPaciente` (svc_camas.gs:191) lee EVOLUCIONES/REINTUBACIONES y escribe ARCHIVO_PACIENTES; el resto del RCE (svc_evoluciones.gs:221, :1287-1315, :1459-1495; svc_camas.gs:59-61) LEE KAPTUS_CONTROLES/KAPTUS_EVENTOS para la sábana, el contador de KTR por turno y prellenado. `CONFIG.KAPTUS_EVENTOS_OFICIALES` no se lee en ningún `.gs` (solo comentarios): los eventos del celular NO cuentan para cifras.

---

## 3. Sincronización (subir / bajar)

### 3.1 Subir: `sincronizar` (svc_movil.gs:528)
Orden exacto:
1. `mov_validarSinIdentidad({episodios,controles,eventos,apk,paraRce})` (:424): recorre objetos y arrays en cualquier profundidad; si alguna **llave** (minúsculas) está en `mov_LLAVES_PROHIBIDAS` = `nombre,nombrepaciente,apellido,apellidos,iniciales,rut,run,ficha,nficha,numeroficha,fechanacimiento,fechadenacimiento,direccion,telefono,prevision,identidad,edad,diagnostico` y no en `mov_LLAVES_PERMITIDAS` (`rutautor`,`ruttitular`) → `{ok:false,error:'PAYLOAD_CON_IDENTIDAD',llaves:[ruta]}` y auditoría `rechazo_identidad`. Solo mira llaves, no valores. Rechaza **todo** el lote (incluido cualquier `datos.edad` o `datos.nombre` en `paraRce`).
2. Chequeo MEDICO (`mov_autorSoloLectura_` :509): si algún registro de `episodios|controles|eventos|apk` tiene `rutAutor||rutTitular||autor` (normalizado como correo) de un usuario con `rol` que empieza por `MED`/`MÉD`, o algún `paraRce[].autor` lo es → `SOLO_LECTURA` + auditoría `rechazo_solo_lectura`. (Sí: `rutAutor` guarda un correo.)
3. `L.tryLock(30000)`; si falla → `OCUPADO_REINTENTAR`.
4. Bajo candado, para cada hoja en orden **episodios → controles → eventos → apk**: `mov_agregarRegistros` (:476): vacío → `{insertados:0,duplicados:0}`; si lote >200 registros → `throw` ("Lote demasiado grande para <hoja>") — las hojas anteriores del mismo envío ya quedaron escritas (sin transacción); registro sin `id` → `throw`. Se leen TODOS los ids de la columna A (`mov_idsExistentes`); id repetido → `duplicados++` y se ignora (**el primero gana; no se actualiza**); dentro del mismo lote también se dedupe. Inserta todas las nuevas con un solo `setValues`.
5. `servidorEn = new Date().toISOString()`; se suelta el candado.
6. `resultado.rce = mov_reenviarAlRce_(cuerpo.paraRce||[])` dentro de `try/catch` (error → `{estado:"error",detalle}`) — el guardado nunca falla por el RCE.

Idempotencia: `id` generado en el cliente (cualquier string no vacío en MOVIL_*; en el RCE debe cumplir `/^[A-Za-z0-9_-]{6,64}$/`). Reintentar un `sincronizar` es seguro.

### 3.2 Reenvío al RCE (`mov_reenviarAlRce_` :648)
- Enlace apagado (falta `KAPTUS_SERVIDOR_TOKEN` o `kaptusEnlaceActivo()` false) → `{estado:"apagado"}`; nada se encola.
- Crea MOVIL_PENDIENTES_RCE si falta. Arma el lote: primero `nuevos` (únicos por id), luego los pendientes (`mov_pendientesRce_`), tope **200** (`mov_RCE_MAX_POR_ENVIO`). Sin items → `{estado:"nada"}`.
- Llama `desdeKaptus` con `{accion:'desdeKaptus',token,items}` tras `mov_conFirmaRce_` (agrega `firma`=iniciales a cada item si el `autor` está en la dotación). Resultado `ok===true` = "entregado".
- 2º candado `tryLock(30000)`; si no lo obtiene: auditoría `rce_sin_candado` (solo ids) y devuelve `entregado`/`en_espera` sin tocar la hoja.
- **Entregado**: confirmados = `recibidos[]` ∪ `rechazados[].id`. Se borran de PENDIENTES solo los pendientes enviados y confirmados. Los `nuevos` no confirmados (respuesta incompleta o fuera del tope) se agregan a PENDIENTES. Rechazados no se reintentan: auditoría `rce_rechazo` (≤4000 chars). Devuelve `{estado:"entregado",enviados,rechazados:n,enEspera:n}`.
- **Sin respuesta/no ok**: los `nuevos` pasan a PENDIENTES (si no estaban); los pendientes con `creado` > 7 días (`mov_RCE_MAX_DIAS_PENDIENTE`) se borran con auditoría `rce_perdido` (contenido ≤45000 chars). Devuelve `{estado:"en_espera",pendientes:n}`.
- Nota: un fallo de `desdeKaptus` por `ENLACE_APAGADO`/`TOKEN_INVALIDO` también cuenta como "no entregado" (se encola).

### 3.3 `kaptusDesdeServidor` (svc_kaptus.gs:297): algoritmo del lado RCE
1. Validar llave/enlace/lista (≤200).
2. `ids` del lote; `vistos` = ids ya presentes en KAPTUS_EVENTOS (`ID_EVENTO`) o KAPTUS_CONTROLES (`ID_CONTROL`).
3. `valido(it)`: id regex, cama 1..NUM_CAMAS+2 (`KAPTUS_CAMAS_PRUEBA`=2), `horaToma` regex `^\d{4}-\d{2}-\d{2} ([01]\d|2[0-3]):[0-5]\d$`, no futura (> ahora+10 min), si EVENTO el `evento` (mayúsculas) ∈ `KAPTUS_EVENTOS` (:61-93, 40+ códigos), `tipo` ∈ CONTROL|EVENTO. `conEfecto(it)` = `relleno!==true && !vistos[id] && valido(it)`: solo estos ítems pueden mover camas/equipos/filtros (efectos fuera de la transacción del lote).
4. **TRASLADO primero** (:333): `_kaptusAplicarTraslado` (:886): cama origen/destino de `datos.desde/hasta` (`"UCI-03"`→3), si `it.pid`: ya en destino → ok sin hacer nada; origen con otro pid → `TRASLADO_OTRO_PACIENTE`; origen vacío y destino ocupado → ok; origen vacío → `TRASLADO_ORIGEN_VACIA`; destino ocupado → `TRASLADO_DESTINO_OCUPADA`; si no → `moverACamaVacia`. Ítems no válidos o ya vistos o `relleno` se marcan como ya movidos (ok) sin efecto.
5. **Equipos** (:343): por cama, se aplica la lista `equipos[]` del ítem más reciente (por `horaToma`, `>=`) entre los `conEfecto`; si trae `pid` y la cama actual no tiene ese pid, se re-dirige a la cama donde está HOY ese pid (si ya no está, se ignora). Solo si la cama está ocupada. `_kaptusAplicarEquipos` (:977): máx 8; clave `_eqClave` (:957, normaliza nombres "Meckis 12"="Mek 12", "PB 840 1"="PB 1"…); VM que no viene en la lista queda SIN USO (solo va a PASILLO si entra otro VM; VNI/CNAF ausentes → PASILLO).
6. **FILTRO / RONDA** (:364): eventos ordenados por `horaToma`; re-direccionados por `pid` igual que equipos; solo cama ocupada. `FILTRO` con `datos.fecha` `yyyy-MM-dd` y `datos.k ∈ hme|hepa|tc` → `equipoFiltroFecha`; `RONDA` → `equipoCheck` (hoja CHECK_EQUIPOS, `detalle:{origen:'kaptus',hallazgos}`). Errores se tragan (log).
7. Se precargan `marcas` (anulaciones/correcciones ya guardadas) desde KAPTUS_EVENTOS por CODIGO `ANULACION`/`CORRECCION`, indexadas por evento objetivo.
8. `_pulseConLock` (10 s; si falla → `{ok:false,error:'OCUPADO'}`) sobre el lote, **en el orden de llegada**, por ítem:
   a. traslado fallido → ya está en `rechazados`, se salta;
   b. `vistos[id]` → `recibidos.push(id)` **sin reescribir** (un reenvío confirma y nada más);
   c. validar id/cama/hora/futura;
   d. episodio: la cama manda el episodio; si el celular manda `pid` distinto del de la cama, se busca la cama actual de ese pid (`_kaptusCamaDelPid`); si no está → `PACIENTE_YA_NO_ESTA`; cama sin paciente → `CAMA_VACIA`; `horaToma < TS_INGRESO` → `ANTES_DEL_INGRESO`;
   e. `turnoLogicoServidor(fecha,hora)` (cortes CONFIG `TURNO_DIA_INICIO`=9, `TURNO_NOCHE_INICIO`=21; hora<9 cuenta como Noche del día anterior) → `FECHA, TURNO('Dia'|'Noche'), TURNO_KEY('yyyy-MM-dd-Dia')`;
   f. CONTROL → `repoUpsert KAPTUS_CONTROLES` con `ESTADO:'vigente'`, `DATOS_JSON=_kaptusLimpiarDatos(datos)`, `EVENTOS_JSON=_kaptusLimpiarEventos(eventos)`, `RECIBIDO_EN=ahora`; si no `relleno`, `_kaptusModoACama` (actualiza `MODO` si vía y soporte coinciden y no hay estado más nuevo);
   g. EVENTO: `EGRESO` → se guarda en lista `altas` (no como evento; ejecuta `darAltaPaciente` DESPUÉS de soltar el candado, solo si la cama sigue con el mismo pid; `relleno` se ignora); `ANULACION`/`CORRECCION` se aplican al evento objetivo solo si es del MISMO episodio (`anula` → `ESTADO='anulado'`; `corrige` → `_kaptusAplicarCorreccion` :503: `HORA`,`FECHA`,`TURNO*` nuevos, `DATOS_JSON._horaOriginal` y `_corregido{en,motivo,firma}`); luego `repoUpsert KAPTUS_EVENTOS` con `ESTADO: vigente` (las marcas se guardan con `ESTADO='anulado'` para que no se muestren); `METAS` → `_metasACama` (manda la más nueva por `TS_METAS`); si no `relleno` y `datos.vaFin` → `_kaptusViaACama` (:1342; guarda el estado previo en `VA_KAPTUS_JSON` una vez por turno; no pisa si `ts <= max(TS_INICIO_VA,TS_INICIO_SOPORTE)`); marcas llegadas antes que su objetivo se aplican ahora.
9. Auditoría `KAPTUS_ENLACE`. Respuesta `{ok:true,recibidos,rechazados,avisosEquipos}`.

`_kaptusLimpiarDatos` (:129): solo llaves de `KAPTUS_CAMPOS` (:36-57, ~95 nombres); números finitos dentro de `_KAPTUS_RANGOS` (:123) (fuera de rango = campo descartado, no el control); booleanos; strings recortados (≤200 si termina en `_DETALLE`, ≤300 `KAP_OBS`, ≤80 resto) y descartados si coinciden con `_PULSE_RE_RUT`. `_kaptusLimpiarEventos` (≤10; `tipo` en `KAPTUS_EVENTOS`, `hora` `HH:mm` o ''). `_kaptusDatosEvento` (:593): ≤30 llaves `^[A-Za-z0-9_]{1,30}$` excepto `nombre|rut|run|apellido(s)`; strings ≤140 (`descripcion`,`texto`) u 80, sin RUT.

### 3.4 Bajar
- **Registros del teléfono** (GET #19, `mov_leer`): devuelve TODAS las filas (JSON parseado) de las 4 hojas cuyo `registradoEn` ≥ `desde` (comparación de **strings**: `registradoEn < desde` → se omite; filas con `registradoEn` vacío siempre entran; JSON ilegible se omite). El **cursor** es `servidorEn`/`desde` ISO; el filtro usa el `registradoEn` que puso el cliente al crear el registro, no la hora de llegada al servidor.
- **Estado vigente**: el servidor NO lo calcula al leer: devuelve todas las versiones de cada registro (episodios con distintas versiones, correcciones, anulaciones como registros nuevos) y la app resuelve. Único cálculo de "última versión" en servidor: `mov_episodiosDeLaHoja_` (:1399; por `episodioId`, gana `registradoEn` mayor o igual; `activo !== false`) y `_movilVigentes` (svc_movil_migracion.gs:24) — usados solo para limpieza y migración.
- Campos de control de reset: `epoca` (P `MOVIL_DATOS_EPOCA`; si cambia, cada equipo vacía y re-descarga todo) y `borrados[]` (P `MOVIL_EPISODIOS_BORRADOS`, ids de episodios eliminados a mano; el cliente los quita).
- **Entrega/censo** (`historias`): ver §2.1 #6 y 2.2 #2. `censo[]` (`_kaptusCenso` :810 y filtro en `mov_historiasDesdeRce` :1025-1040): por cada cama pedida, `{cama,ocupada:false}` o `{cama,ocupada:true,pid,ingreso,va,calibre,cm,vaDesde,sexo:'M'|'F'|'',talla:int(100..230)|null,edad:int(0..120)|null,filtros:{hme,tc,hepa}}` (fechas `yyyy-MM-dd` o ''). Un `pid` que no calza `/^[A-Za-z0-9-]{8,64}$/` descarta la cama del censo. Cap 40.
- **Correcciones desde el RCE** (`mov_traerCorreccionesRce_` :1184): se ejecuta al inicio de cada GET #19, máx. 1 vez por minuto (CacheService `rce_corr_reciente` 60 s; la marca se pone ANTES de llamar). Pide `correccionesEventos` con `desde = P MOVIL_RCE_CORR_DESDE`. Para cada una (≤100): si su `corrige` no está en MOVIL_EVENTOS (se mapa `id→episodioId` leyendo cols A-B) o su `en` no es `yyyy-MM-dd HH:mm`, se omite pero el cursor igual avanza; si `anula===true` agrega un registro `{id:"anul-rce-<id>",tipo:"ANULACION_EVENTO",anulaId,motivo,origen:"RCE",hora,registradoEn:ahora,rutAutor:"rce:<firma>",comentario:""}`; si no, `{id:"corr-rce-<id>",tipo:"CORRECCION_EVENTO",corrigeId,en:<ISO UTC de la hora Santiago>,motivo,origen:"RCE",hora,registradoEn:ahora,rutAutor,comentario}`. `Utilities.parseDate(en,"America/Santiago","yyyy-MM-dd HH:mm")` (zona fija en código). Se escribe bajo `L.tryLock(10000)` con `mov_agregarRegistros` (dedupe por id) y se actualiza el cursor al mayor `recibido`.

### 3.5 Forma de `paraRce[]`
Cada ítem lo traduce el teléfono (`src/core/para-rce.ts`, fuera del repo) al idioma del RCE: ver "Item" en §2.2 #1. `autor` = correo; `firma` la completa el servidor.

### 3.6 Reglas de nombre/RUT en el celular
- **Subir**: ningún nombre/RUT viaja en `sincronizar` (validación de llaves, §3.1). Excepción deliberada: `ingresoRce` (nombre, rut, diagnóstico, edad) pasa de largo al RCE y no se guarda en MOVIL_*; `guardarHistoria` borra RUT con regex `\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\b` y el RCE reemplaza el nombre del paciente por "Paciente" (`_historiaAnonima` svc_kaptus.gs:667, además RUT con espacios `_RE_RUT_TEXTO` :664).
- **Bajar** (`kaptusHistoriasEntrega` :774-797):
  - `conNombres` = `CONFIG.KAPTUS_NOMBRES_CELULAR` ≠ 'FALSE' (default TRUE). `conRut` = `CONFIG.KAPTUS_RUT_CELULAR` ≠ 'FALSE' (default TRUE) **y** (`SYNAPSE_URL` o `LIS_URL` no vacía).
  - Si `conNombres||conRut`, por cama ocupada: `nombre = conNombres ? NOMBRE[:80] : ''`; `rut = conRut && rutValido(RUT) ? RUT[:14] : ''`; se omite si ambos vacíos; `edad` solo si `conNombres` (0..120, si no `null`). Con `conNombres` además: `diagnostico[:160]`, `ingreso` (`TS_INGRESO[:16]` o `_statISO(FECHA_INGRESO)[:10]`), `dias` (`diasEntre(FECHA_INGRESO,hoy)`). `rut` solo si `conRut`. `res.enlaces={synapse,lis}` solo si `conRut`.
  - `svc_movil` (`mov_historiasDesdeRce` :1006-1020) vuelve a filtrar: nombre ≤80 y se vacía si contiene un RUT (`/\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\b/`); rut debe calzar `^\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]$`; `edad` 0..120 o null; máx 20 pacientes; **solo reenvía `cama,nombre,edad,rut`** (descarta `diagnostico,ingreso,dias`). `enlaces` solo si URL `^https?://[^\s"'<>]{3,300}$`.
  - Textos: `texto` ≤6000 (se vacía si contiene RUT), `pendientes` ≤8 de ≤140 (se omiten los que tienen RUT), `plan` ≤400 (se vacía si RUT); si los tres están vacíos la cama no se incluye. `firma`,`fecha` tal cual.
  - El teléfono guarda nombre/rut solo en memoria (comentarios; no verificable aquí).
- Regex de RUT en datos de control/evento: `_PULSE_RE_RUT` = `(^|[^\d])\d{1,2}\.?\d{3}\.?\d{3}\s*-\s*[\dkK](?![\dA-Za-z])` (exige guion; un RUT sin guion pasa).

---

## 4. Ingreso, PIN, sesiones, roles, llaves

### 4.1 PIN de la puerta celular (`svc_movil`)
- Hash (`mov_hashPin` :322): `dato = sal + ":" + pin + ":" + pimienta`; 1000 veces: `dato = base64( SHA-256( dato ) )` (la primera sobre el string UTF-8; las siguientes sobre el base64 anterior como texto). `sal` = `Utilities.getUuid()` sin guiones (32 hex). Pimienta = P `MOVIL_PIN_PEPPER` (uuid; la crea `mov_inicializarLibro` si falta; en la mudanza se conserva o cada colega crea PIN nuevo). Resultado en MOVIL_USUARIOS col C.
- **Sin intentos fallidos, sin bloqueo, sin sesión, sin caducidad** en `login`/`definirPin` del celular: solo auditoría `login_fallido`. Longitud mínima 4, sin máximo. Cambiar PIN exige el actual si ya hay hash; si el hash está vacío, **cualquiera con la llave de app puede fijar el primer PIN** de ese correo.
- Dotación (`mov_leerDotacion`): hoja MOVIL_USUARIOS; "Coordinación agrega reemplazos escribiendo una fila nueva" (comentario :340).

### 4.2 Llaves
- App y estación: el primer PC crea la llave en su navegador y registra su **huella SHA-256 hex (64)** con `registrarLlaves`, solo con el registro abierto 15 min desde el editor (`mov_abrirRegistroLlaves`). Comparación: `mov_sha256Hex(token) === huella` (:233-259). Fallback legado: llave en claro `MOVIL_APP_TOKEN`/`MOVIL_STATION_TOKEN` si no hay `_HASH`. `movilNuevaLlaveApp()` (migración :102) genera llave nueva (2 uuid sin guiones) y guarda su huella; borra la legada.
- Comparación con `===` (no tiempo constante).
- `KAPTUS_SERVIDOR_TOKEN`: 64 hex, en claro en Propiedades; compartida con `svc_movil` (mismo proyecto), distinta de las dos anteriores.

### 4.3 Sesiones (solo puerta Pulse, `svc_pulse.gs`)
- `pulseLogin` (:216): `usuario` = FIRMA (case-insensitive) de KINESIOLOGOS, activa; PIN con `_pulseHuellaPin` (misma fórmula, pimienta `PULSE_PIN_PEPPER`, 1000 iter.); fallos en `PIN_FALLIDOS`; 5 fallos seguidos → `PIN_BLOQUEO_HASTA`=ahora+15 min y contador a 0 (`USUARIO_BLOQUEADO`+`minutos`); PIN temporal (`PIN_TEMPORAL`=TRUE) → `PIN_DEBE_CAMBIARSE`; éxito resetea.
- Sesión: token `FIRMA.<uuid><uuid sin guiones>`; en P `pulse_ses_<FIRMA>` solo se guarda `{h: base64(SHA-256('pulse-ses|'+token)), v: vence 'yyyy-MM-dd HH:mm', k: turnoKey}` (máx 3 por firma, `_PULSE_SESIONES_POR_FIRMA`); **vence en el próximo corte de turno** (`_pulseTurnoVigente`: 21:00 si Día, 09:00 del día siguiente si Noche). `_kaptusSesion` (svc_kaptus.gs:106) añade **gracia de 60 min** (`KAPTUS_GRACIA_MIN`); en `subirControles`, sesión vencida solo sirve para controles tomados ANTES de `vence`. Un `definirPin`/restablecer PIN borra las sesiones de la firma (`_pulseCerrarSesionesDe`).
- `coordPinRestablecer` (:309) genera PIN temporal de 6 dígitos (requiere sesión de coordinación, `coordExigirSesion`).

### 4.4 Roles
- En MOVIL_USUARIOS la col `rol` se guarda en MAYÚSCULAS sin validar valor. El servidor solo actúa sobre `rol.indexOf("MED")===0 || "MÉD"` (`mov_autorSoloLectura_` :513). Los demás valores (KINE_CLINICO, INTERNO, SUPERVISION, COORDINACION…) son semántica de la app; no aparecen en el código del servidor (`grep` 0 resultados). Coordinación: anular/corregir eventos viaja como evento `ANULACION`/`CORRECCION` en `paraRce` y el servidor **no verifica el rol** del autor (solo MEDICO bloquea).
- `museo`, `tester` (cols G, H): solo se entregan en la dotación; `tester` = ve las 2 camas de prueba (19 y 20).

### 4.5 Firma (iniciales)
`mov_inicialesRce_` (:613): palabras del nombre; si ≥3 palabras: primera + penúltima + última; si no, todas; primera letra de cada una, sin tildes (`normalize('NFD')`), mayúsculas ("Diego Melo Villagrán"→DMV). `_kaptusFirmaDe` (svc_kaptus.gs:284): 1º correo en `KINESIOLOGOS.EMAIL` → su FIRMA; 2º iniciales enviadas, solo si existe esa FIRMA en KINESIOLOGOS; si no `'KAPTUS'`. `misCamas` exige firma real (≠KAPTUS).

### 4.6 Zona y turnos
`_tz()` = CONFIG `TIMEZONE` (`America/Santiago`); `hoyISO`/`ahoraTS`/`_tsAhora` ('yyyy-MM-dd HH:mm') salen de ahí. Cortes: CONFIG `TURNO_DIA_INICIO`=9, `TURNO_NOCHE_INICIO`=21.

---

## 5. Dependencias fuera de svc_movil.gs / svc_kaptus.gs (para ejecutarlos en Node con hojas en memoria)

**Plataforma Apps Script a simular**: `SpreadsheetApp.getActiveSpreadsheet()` (`getSheetByName`, `insertSheet`, `getRange().getValues/setValues`, `getLastRow`, `appendRow`, `deleteRow(s)`, `setFrozenRows`, `getDataRange`, `flush`), `PropertiesService.getScriptProperties()` (`get/set/deleteProperty`), `CacheService.getScriptCache()` (`get/put` con TTL 60 s), `LockService.getScriptLock()` (`tryLock/waitLock/releaseLock`), `Utilities` (`computeDigest` SHA_256 string→bytes con signo, `base64Encode`, `getUuid`, `parseDate(str,tz,fmt)`, `formatDate`), `ContentService` (respuesta JSON), `UrlFetchApp` (solo si URL≠"LOCAL"), `Logger`, `console`, `HtmlService` (solo `mov_servirApp`).

**Mismas funciones `.gs` requeridas (archivo:línea de definición)**:
- Configuración/hojas: `leerConfig` esquema.gs:742 (+ `_cfgTabla`, `_tz`); `ESQUEMA`/`COL`/`TOTAL_COLS`/`esquemaFilaAObjeto`/`esquemaObjetoAFila` (esquema.gs); `CONFIG` valores por defecto (`NUM_CAMAS`=18, `TURNO_*`, `KAPTUS_*`, `SYNAPSE_URL`, `LIS_URL`, `TIMEZONE`).
- Repo (repo.gs): `repoBuscarPorId` :326, `repoUpsert` :448 (exige objeto completo `_colsExigirCompleto`), `repoActualizar` :384, `repoInsertar` :339, `repoLeerTodos` :22 (filtro por columna), `repoLeerFiltrado` :49, `repoLeerColumnas` :181 (solo Pulse), `repoBuscarFila`.
- Fechas/util: `turnoLogicoServidor` infra_fechas.gs:34, `_tsAhora` :52, `_horaAhora` :46, `hoyISO` :7, `ahoraTS` :11, `diasEntre` :16, `_msDeTS` :213, `_tsInicioTurno` :95, `_restarDias`; `conLock` infra_lock.gs:7 (tryLock 10 s), `ok`/`err`/`ERR` infra_respuesta.gs; `esVerdadero` infra_util.gs:6, `uid` :16, `_memoReset` :57; `auditar` infra_log.gs:6 (→ `repoInsertar AUDIT_LOG`); `_statISO` svc_stats.gs:9.
- Pulse (svc_pulse.gs): `pulseAtender` :105 (despacho), `_pulseConLock` :210, `_pulseAuditar` :199, `_pulseTsMas`, `_pulseAntesDe`, `_pulseFirmaNorm`, `_pulseKine`, `_pulseKineActivo`, `_pulseLeerSesiones`, `_pulseHuellaToken`, `_pulseHuellaPin`, `_PULSE_RE_RUT` :527 (usada por svc_kaptus), `pulseLogin`/`pulseDefinirPin`/`pulseLectura` y sus constantes (`PULSE_CAMPOS_*`, `_PULSE_HOJA_*`).
- Camas (svc_camas.gs): `ingresarPaciente` :95, `darAltaPaciente` :191 (usa EVOLUCIONES, REINTUBACIONES, ARCHIVO_PACIENTES, `_limpiarCamaInterno` :84), `moverACamaVacia` :580, `rutValido` :903, `_rutNormal` :896, `obtenerTodasLasCamas` :8 (Pulse).
- Equipos (svc_equipos.gs): `moverVentiladoresLote` :192, `guardarVentilador` :89, `_vmCategoria` :46, `_vmUbicLabel` :80, `equipoFiltroFecha` :825, `equipoCheck` :855.
- Turnos (svc_turnos.gs): `_ASIG_PREFIX`='ASIG_TURNO_' :11, `_asigPodarViejas` :56, `obtenerAsignacionTurno` :19 (Pulse).
- Coordinación: `coordExigirSesion` svc_coordinacion.gs:177 (solo `coordCorregirEventoKaptus`, `coordPinRestablecer`).
- Cross-calls que existen solo si la función está definida: `kaptusEnlaceActivo` (svc_movil.gs:593 la usa con `typeof`), `movilGet/movilPost/movilEsDelCelular` (webapp.gs).
- Desde el RCE hacia Kaptus (lectores): svc_evoluciones.gs:221, 1287-1315, 1459-1495 y svc_camas.gs:59-61 consumen `kaptusControlesDeEpisodio`, `kaptusEventosDeEpisodio`, `kaptusControlesDelTurno`, `_kaptusControlesDeFilas`, `_kaptusEventosDeFilas`.
- Fuera del repo: la app TypeScript del celular (`src/core/para-rce.ts`, `sanitizar.ts`, `catalogos.ts` RANGOS_EDAD), el generador `build/movil_desde_kaptus.py` y el backend origen `backend/apps-script/Codigo.gs` (repo RCE-ALMA) — comentario svc_movil.gs:4.

---

## 6. Dudas y cosas raras

1. **Sin autenticación del usuario en las acciones tras `login`**: `login` no devuelve token; `sincronizar`, `ingresoRce`, `egresoRce`, `altaEquipo`, etc. se fían de `correo`/`autor`/`rutAutor` que manda el cliente. Cualquiera con la llave de app puede firmar como otro (solo el filtro MEDICO bloquea, y es esquivable usando otro correo).
2. **Fuerza bruta de PIN**: `mov_login` y `mov_definirPin` sin límite ni bloqueo (4-6 dígitos); y quien tenga la llave de app puede fijar el primer PIN de una cuenta sin PIN.
3. **Rutas sin chequeo MEDICO**: `fichaEquipo`, `guardarHistoria` (el comentario del código dice que "el médico es de solo lectura"), `misCamas`, `ubicarEquipos` no llaman `mov_autorSoloLectura_` (sí `ingresoRce`, `egresoRce`, `altaEquipo`, `sincronizar`).
4. **El tope de 1000 de `guardarHistoria`** (`svc_movil.gs:943`) es obsoleto: el RCE acepta `HISTORIA_MAX`=20000 (svc_kaptus.gs:663) y el comentario dice "el mismo del RCE". La respuesta trunca a 1000 y `historias` a 6000.
5. **Datos que el RCE calcula y `svc_movil` descarta**: `pacientes[].diagnostico/ingreso/dias` (svc_kaptus.gs:787-793 vs svc_movil.gs:1017); `historias[].turnoPlan`; y del censo `tqtTipo`, `vaPrevDias`, `tsDatosVa`, `metas`, `tsMetas` (svc_kaptus.gs:826-828 vs svc_movil.gs:1036-1039). Parece defecto de la copia "TAL CUAL" (o filtro intencional), no verificable sin el Codigo.gs original; para el porte decidir qué campos exponer.
6. **Reenvío no actualiza**: `kaptusDesdeServidor` ignora un ítem con id ya visto (devuelve "recibido") aunque traiga datos distintos; solo `subirControles` (Pulse) reemplaza por id. Si la app edita un control con el mismo id vía `sincronizar`, el RCE no ve el cambio. Idem `mov_agregarRegistros`: el primer registro gana.
7. **Cursor por `registradoEn` del cliente**: un teléfono offline que sube después un registro con `registradoEn` antiguo no lo entregará a otros equipos que ya avanzaron `desde` (a menos que la app use un margen; no verificable). Las correcciones que el RCE inyecta usan `registradoEn: ahora` (servidor), así que sí.
8. **Lotes y atomicidad**: >200 por hoja lanza excepción tras haber escrito hojas anteriores (parcial) y responde `ERROR_INTERNO`+`detalle`; `guardarReferencia` hace updates de filas existentes antes de detectar un `DATO_NO_CIFRADO` posterior (parcial, y las nuevas no se agregan).
9. **Correcciones del RCE perdidas**: en `mov_traerCorreccionesRce_` si el evento corregido no está aún en MOVIL_EVENTOS la corrección se descarta y el cursor avanza igual; además la marca de caché de 60 s se pone aunque falle el pedido.
10. **Rangos de cama distintos**: la puerta celular valida 1..40; el RCE valida 1..NUM_CAMAS+2 (20 por defecto). `historias` ≤20 camas en svc_movil vs ≤40 en svc_kaptus.
11. **Enrutamiento**: token de app inválido en POST no da `TOKEN_INVALIDO` sino `PUERTA_CERRADA` (ver §1.4). `mov_doGet`/`mov_doPost` y `mov_rcePost/mov_rceGet` son código muerto como puerta.
12. **`mov_UrlFetchLocal`** simula HTTP 200 siempre; al portar a Django el "enlace" puede ser llamada directa, pero `KAPTUS_ENLACE_ACTIVO` y `KAPTUS_SERVIDOR_TOKEN` siguen gobernando el modo "apagado" (respuestas `estado:"apagado"`/`RCE_ENLACE_APAGADO`).
13. **Hojas de solo agregar vs "ESTADO"**: en MOVIL_* una corrección es un registro nuevo; en KAPTUS_* hay upsert por id + `ESTADO` (`anulado`) y `_horaOriginal`. Dos modelos de verdad conviven; el PRD de fuente única (`PRD_KAPTUS_FUENTE_UNICA.md`, svc_movil.gs:11) prevé unirlos.
14. **Posible coerción de Sheets** (no verificado): ids y `registradoEn` ISO escritos con `setValues` podrían ser convertidos a número/fecha por Sheets; el código compara con `String(...)`. En una BD relacional esto desaparece, pero conviene fijar el formato del cursor.
15. **Mismo código de turno cruzado**: el corte 9/21 deja la madrugada (<09:00) en la Noche del día anterior; una `horaToma` 21:00-23:59 es Noche del mismo día. Portar `turnoLogicoServidor` tal cual.
16. **Excepciones de escritura**: `mov_limpiarEpisodiosAntiguos_` reescribe filas de MOVIL_EPISODIOS (única excepción a append-only); `purgarReferencia` y los `limpiar*` borran físicamente.
17. **`_kaptusCamaDelPid`/`pid`**: mezcla de `pid` (episodio del RCE) devuelto en `ingresoRce`/censo y `patientId` (`subirControles`). En `desdeKaptus` el celular no tiene que conocer `PATIENT_ID`: lo resuelve la cama (o `pid` si viene).
