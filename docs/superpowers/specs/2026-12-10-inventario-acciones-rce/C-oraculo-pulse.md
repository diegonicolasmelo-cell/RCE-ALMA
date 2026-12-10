# C · Oráculo (sim_srv.js), Pulse y guardias — RCE-KINE (solo lectura, 10-dic-2026)

Clon: `/Users/manuelfuentes/Developer/RCE-KINE`. No se modificó nada del repo. Verificado: el ejemplo de la sección 1 corre (ver resultado).

## 1. Oráculo: `build/sim/sim_srv.js` (230 líneas)

**Carga.** `fs.readFileSync` de 23 archivos `v2/*.gs` en este orden: infra_respuesta, infra_util, infra_fechas, dominio_validacion, dominio_calculos, dominio_texto, svc_camas, svc_evoluciones, svc_procedimientos, svc_timeline, svc_evaluaciones, svc_turnos, svc_stats, svc_indicadores, svc_auditoria, svc_entrega, svc_eventos, svc_equipos, svc_rem, svc_coordinacion, **svc_pulse, svc_kaptus**, api. Los une con `\n;\n` y hace `(0, eval)(codigo)` (eval indirecto, sin vm): todas las funciones y `var` quedan globales en Node (`global.pulseAtender`, `global.api`, etc.).

**Qué NO se carga de los .gs reales (se reemplaza o falta):** `repo.gs` (toda la capa repo*), `webapp.gs` (doGet/doPost), `svc_movil.gs`, `svc_movil_migracion.gs`, svc_backup, svc_docs, svc_gsa, svc_notificaciones, svc_plantillas, svc_rem_plantilla, spike. Los `repo*`, `leerConfig/escribirConfig/configVal`, `conLock`, `autorizar`, `auditar`, `_tz` se definen a mano en JS (semántica copiada de repo.gs, con ajustes: `repoLeerColumnas` RECORTA columnas y marca `_PARCIAL`; `repoBuscarPorId` devuelve foto; `repoUpsert` reescribe la fila completa; fila = índice+2).

**Qué simula:**
- Hojas: `DB` = objeto `{NOMBRE_HOJA: [filas como objetos]}` (24 hojas pre-declaradas: CAMAS_ESTADO, EVOLUCIONES, KINESIOLOGOS, CONFIG, AUDIT_LOG, KAPTUS_CONTROLES, etc.). Sin tipos/columnas de hoja: una fila es un objeto libre; no hay validación de esquema.
- `CONFIG` (objeto) = hoja de configuración; por defecto `AUTH_DEV_MODE:'TRUE', NUM_CAMAS:'12'`.
- `SIM = {fecha:'2026-07-01', hora:'10:00:00'}`: `hoyISO()` y `ahoraTS()` se sobreescriben para leerlo (el reloj se mueve mutando SIM). `_horaAhora/_tsAhora` salen de ahí vía infra_fechas.
- `PropertiesService.getScriptProperties()` (get/set/delete/getKeys sobre un objeto, no exportado: se accede por `global.PropertiesService`).
- `CacheService.getScriptCache()` con memoria y TTL real (usa `Date.now()`, NO SIM). `global.__simCacheReset()`.
- `LockService` (no-op), `conLock = fn => fn()`.
- `Utilities`: getUuid (`uuid-N`), computeDigest SHA_256/MD5 reales (crypto), base64Encode/Decode, sleep, newBlob; **`formatDate` lanza error a propósito** (varias guardias lo redefinen: ver abajo).
- `MailApp.sendEmail` → array `MAILS`. `DriveApp` falso. `SpreadsheetApp` lanza «sin Sheets» salvo flush.
- Auth: `autorizar` siempre ok (email sim@rce.cl, firma = la declarada o «Klgo. Simulador»).
- Semillas: 9 fases clínicas (CATALOGOS), 12 camas, 3 kinesiólogos (DMV, MFB, CSR), 2 ventiladores.

**Qué NO simula:** `ContentService` (por eso `pulsePuerta(e)` y `doPost/doGet` NO se pueden llamar; se llama `pulseAtender(obj)`), `HtmlService`, `Session`, `UrlFetchApp`, `ScriptApp`, `Utilities.parseDate/formatDate` real, zonas horarias (todo es reloj de pared), concurrencia/locks reales, límites de cuota/tiempo/tamaño de GAS, cabeceras HTTP, `SpreadsheetApp` (tipos de celda, fechas como Date, fórmulas), tamaño de payload de google.script.run. Las sesiones de Pulse en PropertiesService y las del modo Coordinación en CacheService sí funcionan.

**API pública** (`module.exports = { api, DB, SIM, CONFIG, MAILS }`):
- `api(accion, datos, token)`: dispatcher real de api.gs (acciones tipo `GET_TODAS_CAMAS`, `GUARDAR_EVOLUCION`, `GET_EVOLUCION`…). Devuelve `{ok, data|error}`.
- Sembrar: mutar `DB.HOJA.push({...})`, `Object.assign` sobre filas de `DB.CAMAS_ESTADO`, `CONFIG.CLAVE = 'valor'`, `SIM.fecha/hora`.
- Leer lo guardado: inspeccionar `DB.HOJA` (`DB.AUDIT_LOG`, `DB.EVOLUCIONES`…), `global.__simMails`/`MAILS`.
- Todo lo demás está en `global` (las guardias llaman `global.pulseAtender`, `global._pulseHuellaPin`, etc.).

**¿Sirve para svc_movil / svc_kaptus / svc_pulse?**
- **svc_pulse y svc_kaptus: sí, tal cual**, vía `global.pulseAtender(cuerpo)` (todas las acciones Kaptus entran por ahí; no hace falta doPost). Guardias que ya lo hacen: pulse_lectura, kaptus_enlace, kaptus_subida, historia_entrega, inventario_reconciliar.
- **svc_movil.gs: no sirve**: no está en ARCHIVOS y su `mov_*` lee/escribe con `SpreadsheetApp.getActiveSpreadsheet().getSheetByName(...)` (hojas del servidor Kaptus), que el sim hace lanzar. Habría que agregar un doble de SpreadsheetApp con hojas en memoria (getSheetByName, getRange().getValues/setValues, appendRow, getLastRow…) además de cargar svc_movil(+migracion) en ARCHIVOS. `movilEsDelCelular` depende de `mov_tokenValido` (tokens en properties).
- **doGet/doPost (webapp.gs)**: no cargado; necesitaría `ContentService.createTextOutput(...).setMimeType` y `ContentService.MimeType.JSON` y `HtmlService` dobles. Para paridad Django basta con comparar `pulseAtender(cuerpo)` (objeto JSON), que es lo que `pulsePuerta` serializa.
- Para oráculo reutilizable fuera del repo: faltaría exportar también `global` (o un `call(nombre,...args)`), un `reset()` de DB/CONFIG/PROPS/cache (hoy PROPS es privado al módulo y no se resetea), y `formatDate` real si el reloj cruza medianoche.

**Ejemplo mínimo (probado, ver abajo)** — scriptlet en `/private/tmp/claude-501/s/529330060127/scratchpad/ej/ej.js`:
```js
const S = require('/Users/manuelfuentes/Developer/RCE-KINE/build/sim/sim_srv.js');
const pad = n => String(n).padStart(2,'0');
S.SIM.fecha = '2026-07-01'; S.SIM.hora = '10:00:00';
global.Utilities.formatDate = (d,tz,f) => d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());
const P = global.PropertiesService.getScriptProperties();
S.CONFIG.PULSE_ACTIVO = 'TRUE';
P.setProperty('PULSE_APP_TOKEN','tok'); P.setProperty('PULSE_PIN_PEPPER','pim');
S.DB.CAMAS_ESTADO[2] = { ID_CAMA:'3', OCUPADA:true, PATIENT_ID:'pid-3', EDAD:60, SEXO:'M',
  VIA_AEREA:'TOT', SOPORTE:'VM', MODO:'ACVC', FECHA_INGRESO:'2026-06-28' };
const k = S.DB.KINESIOLOGOS.find(x=>x.FIRMA==='DMV'); k.PIN_SAL='sal';
k.PIN_HUELLA = global._pulseHuellaPin('1234','sal');
const l = global.pulseAtender({ token:'tok', accion:'login', usuario:'DMV', pin:'1234' });
const r = global.pulseAtender({ token:'tok', accion:'lectura', sesion:l.sesion });
console.log(l.ok, l.turnoKey, l.vence, r.ok, r.camas.length, S.api('GET_TODAS_CAMAS', {}, null).ok);
```
**Resultado de `node ej.js`:** `login true 2026-07-01-Dia 2026-07-01 21:00` · `lectura true 12 camas, 55 campos por cama` · `api GET_TODAS_CAMAS ok:true` · AUDIT_LOG con 2 filas (PULSE_LOGIN, PULSE_LECTURA). Funciona. Notas: sin definir PIN la clave `PULSE_*` hace que la puerta responda PUERTA_CERRADA; nombres reales de campos sembrados son los de la hoja (ID_CAMA, PATIENT_ID…); el login real del sim usa la huella real SHA-256 iterada 1000 veces (determinista, sirve para paridad con Django: `base64(sha256(...))` iterado sobre `sal:pin:pimienta`, y cada vuelta pasa el base64 como string UTF-8, no los bytes).

## 2. `v2/svc_pulse.gs` (605 líneas): puerta y acciones

Entrada: `pulsePuerta(e)` línea 93 (parsea JSON de `e.postData.contents`, responde JSON) → `pulseAtender(cuerpo)` línea 105 (testeable). Todo POST JSON `{token, accion, ...}`; siempre llama `_memoReset()` antes. Errores internos → `{ok:false,error:'ERROR_INTERNO'}`.

Orden de despacho (importa para paridad):
1. Acciones **Kaptus con su propia llave `KAPTUS_SERVIDOR_TOKEN`** (propiedad del script, independiente de PULSE_*, y requieren `kaptusEnlaceActivo()`; ignoran PULSE_ACTIVO): `desdeKaptus` (l.109, kaptusDesdeServidor), `historiasEntrega`, `inventarioEquipos`, `ubicarEquipos`, `fichaEquipo`, `altaEquipo`, `ingresoKaptus`, `egresoKaptus`, `misCamas`, `guardarHistoria`, `correccionesEventos` (svc_kaptus.gs; no auditadas aquí en detalle, fuera del alcance de «Pulse» pero ESCRIBEN: camas, equipos, KAPTUS_CONTROLES, historia).
2. Si `CONFIG.PULSE_ACTIVO != TRUE` → `{ok:false,error:'PUERTA_CERRADA'}`. Si falta `PULSE_APP_TOKEN` o `PULSE_PIN_PEPPER` (PropertiesService) → PUERTA_CERRADA. Cuerpo no objeto → PETICION_INVALIDA. `cuerpo.token !== PULSE_APP_TOKEN` → TOKEN_INVALIDO.
3. switch `accion`: `login`, `definirPin`, `lectura`, `subirControles` (→ kaptusSubirControles, sesión Pulse); otro → ACCION_DESCONOCIDA.

| Acción | Función:línea | Auth | Entrada | Salida |
|---|---|---|---|---|
| login | pulseLogin:216 | token app + FIRMA/PIN | `usuario`, `pin` | ok: `{ok:true, sesion, firma, vence('yyyy-MM-dd HH:mm'), turnoKey}`. Errores: CREDENCIALES_INVALIDAS, USUARIO_BLOQUEADO(+`minutos`), PIN_NO_DEFINIDO, PIN_DEBE_CAMBIARSE, OCUPADO |
| definirPin | pulseDefinirPin:251 | token app + PIN actual | `usuario`, `pinActual`, `pinNuevo` (4–12 chars, distinto del actual) | `{ok:true}`; errores PIN_INVALIDO, CREDENCIALES_INVALIDAS, USUARIO_BLOQUEADO, PIN_NO_DEFINIDO, PIN_ACTUAL_INCORRECTO |
| lectura | pulseLectura:556 | token app + `sesion` válida (pulseSesion:382) | `sesion` | ver lista cerrada abajo; errores SESION_INVALIDA, ERROR_INTERNO, LECTURA_RECHAZADA |
| subirControles | kaptusSubirControles (svc_kaptus:166) | token app + `sesion` (con gracia KAPTUS_GRACIA_MIN) | `sesion`, `controles[{id,cama,patientId,horaToma,datos,eventos}]` | `{ok,recibidos,rechazados}` (ESCRIBE KAPTUS_CONTROLES) |
| coordPinRestablecer | l.309 (no es acción de la puerta; va por `api()` COORD_*) | sesión de coordinación (`coordExigirSesion(token)`) | `token`, `firma` | `ok({firma, accion:'pin_restablecido', pinTemporal})` |

Reglas de login/PIN: huella `base64(sha256)` iterada 1000 veces sobre `sal:pin:pimienta` (l.145; pimienta en PropertiesService `PULSE_PIN_PEPPER`). 5 fallos seguidos → bloqueo 15 min (cuenta vuelve a 0), campos en KINESIOLOGOS (`PIN_SAL, PIN_HUELLA, PIN_FALLIDOS, PIN_BLOQUEO_HASTA, PIN_TEMPORAL`). Login correcto resetea fallos. PIN temporal correcto → PIN_DEBE_CAMBIARSE (sin sesión). `definirPin` con PIN errado suma fallo. `definirPin` OK cierra todas las sesiones de la firma. Firma se normaliza `trim().toUpperCase()` y debe estar ACTIVO.

Sesión: token = `FIRMA.<2 uuid sin guiones>`; en PropertiesService `pulse_ses_<FIRMA>` = JSON `[{h:huella sha256 'pulse-ses|'+token, v:vence, k:turnoKey}]`, máx 3 por firma, vence en el próximo corte de turno (TURNO_DIA_INICIO / TURNO_NOCHE_INICIO de CONFIG; con el sim por defecto Día→21:00, Noche→día siguiente 09:00 aprox. «20:00» si CONFIG cambia).

**Lectura, salida exacta** (validada por `pulseValidarLectura:534`; un campo extra rechaza la respuesta ENTERA → `LECTURA_RECHAZADA`):
- Primer nivel (`PULSE_CAMPOS_LECTURA`): `ok, leidoEn, turnoKey, firma, origen('RCE'), camas, misCamas` (misCamas = array de números de cama asignados a la firma en el tablero del turno vigente, vía obtenerAsignacionTurno).
- Por cama (`PULSE_CAMPOS_CAMA`, **55 campos**, uno por cada cama 1..NUM_CAMAS, default 18): `CAMA, OCUPADA, PATIENT_ID, EDAD, SEXO, DIAS_ESTADIA, AISLAMIENTO, AISL_MICRO, VIA_AEREA, SOPORTE, MODO, TOT_CM_LABIO, DIAS_VM, REVISAR_EN_RCE` + 41 de hoja: `HOJA_ESTADO('vigente'|'anterior'|'ambigua'|'sin_evolucion'|''), HOJA_TURNO_KEY, HOJA_TIMESTAMP, HOJA_FIRMA, HOJA_VIA_AEREA, HOJA_SED_FARMACOS, HOJA_CON_DVA, HOJA_GCS_TOT/O/V/M, HOJA_SAS, HOJA_SOPORTE, HOJA_MODO, HOJA_SOPORTE_FINAL, HOJA_MODO_FINAL, HOJA_VT, HOJA_TI, HOJA_FLUJO, HOJA_FR, HOJA_PEEP, HOJA_EPAP, HOJA_PS, HOJA_PINSP, HOJA_IPAP, HOJA_IPAP_MAX, HOJA_PMAX, HOJA_PMEDIA, HOJA_PPL, HOJA_DP, HOJA_CESR, HOJA_AUTOPEEP, HOJA_IE, HOJA_TOBIN, HOJA_VOL_MIN, HOJA_LITROS, HOJA_TEMP, HOJA_FIO2, HOJA_SPO2, HOJA_PIC, HOJA_PPC` (mapa HOJA_x → columna de EVOLUCIONES en `_PULSE_HOJA_DIRECTAS`:47 y `_PULSE_HOJA_GCS`:60). Todos primitivos (número o string; vacío = ''). Nunca NOMBRE, RUT, DIAGNOSTICO, textos libres.
- Reglas: cama no ocupada → todo vacío (OCUPADA false). `DIAS_VM` solo si SOPORTE=='VM'; `TOT_CM_LABIO` solo si VIA_AEREA=='TOT'; `AISL_MICRO` solo si AISLAMIENTO; GCS solo dígitos («1T»→1); HOJA_CON_DVA = true si HEMO_DVA empieza con «DVA», '' si vacío; HOJA_SED_FARMACOS = nombres del catálogo {Fentanyl, Propofol, Midazolam, Ketamina, Precedex} unidos con ' · '; HOJA_FIRMA solo si es firma de KINESIOLOGOS. Elección de evolución: `_pulseElegirEvolucion:432` (vigente del mismo pid/turno; adopta UNA sin pid del turno; si no, la anterior más reciente del MISMO pid con TURNO_KEY < vigente; dos candidatas → 'ambigua' + REVISAR_EN_RCE=true; sin pid no mira atrás). RUT en un string de la cama (regex `_PULSE_RE_RUT:527`) → ese campo se vacía, REVISAR_EN_RCE=true, se audita.
- Hojas que lee: CAMAS_ESTADO (vía obtenerTodasLasCamas, incluye cálculos DIA_ESTADIA/DIAS_VM), EVOLUCIONES (solo 9+4+34 columnas `_PULSE_EVO_COLS`:73), KINESIOLOGOS, CONFIG (NUM_CAMAS, turnos), la asignación del turno (TURNOS_ASIGNACION). Dependencias no declaradas en el archivo: turnoLogicoServidor, _tsInicioTurno, _msDeTS, obtenerAsignacionTurno, ok/err/ERR, esVerdadero, auditar.
- Escribe: lectura NO escribe datos clínicos; sí escribe AUDIT_LOG (PULSE_LECTURA, PULSE_LECTURA_CAMPO_VACIADO, PULSE_LECTURA_RECHAZADA) y, en login/definirPin, KINESIOLOGOS (fallos/bloqueo/huella) y PropertiesService (sesiones). Caché: ninguna (lectura fresca; `_memoReset()` al entrar).

## 3. Guardias (`build/checks/`)

- **167 archivos .js** (el CLAUDE.md dice 165; la lista buena es `ls`). Nombres: snake_case por tema (`pulse_lectura.js`, `kaptus_subida.js`, `movil_panel.js`…).
- Corredor: `node build/verificar.js [filtro] [-j N] [--ver nombre]` (4 en paralelo, ~70 s; descubre solas las .js; juzga por código de salida; busca Chromium de Playwright en `~/Library/Caches/ms-playwright` o `CHROMIUM_PATH`). No hay package.json en la raíz; `build/node_modules/playwright-core` es la dependencia. Cada guardia se corre sola con `node build/checks/<x>.js`.
- Conteo (grep): **102 mencionan playwright/chromium** (navegador), **18 usan sim_srv** (servidor); son: coordinacion, episodio_no_se_mezcla, episodio_turno, equipos_grilla, filtros_ultima_edicion, guardado_por_episodio, guardado_viajes, historia_entrega, historial_unidad, integridad, inventario_reconciliar, kaptus_enlace, kaptus_subida, ktm_no_se_pierde, pulse_lectura, pve_no_toca_los_dias, timeline_no_ajeno, vm_por_horas (episodio_turno, pve_no_toca_los_dias y vm_por_horas están en ambos grupos). El resto (~50) son Node puro sobre texto de los .gs/index (regex/ lectura de archivos).
- **Servidor (ejemplo):** `pulse_lectura.js` — `require('../sim/sim_srv.js')`, ajusta `SIM`, redefine `Utilities.formatDate`, siembra camas/KINESIOLOGOS, llama `global.pulseAtender(...)`, helpers `eq/si`, acumula `fails` y sale con `process.exit(fails.length?1:0)`.
- **Navegador (ejemplo):** `movil_panel.js` (y la gran mayoría): `chromium.launch({executablePath: process.env.CHROMIUM_PATH})`, `page.addInitScript(PUENTE)` que define `window.google = {script:{run:{withSuccessHandler(okF){return {withFailureHandler(){return {api(a){ setTimeout(()=>okF({ok:true,data:...}),5) }}}}}}}}` (stub trivial), `page.goto('file://.../v2/index.html')` (se carga el index.html **directo del disco, no el cohete**), luego `page.evaluate(...)` manipulando globals de la app (`DB`, `$`, `abrirPanel`, `guardar`…).
- **Híbrido (sim_e2e.js, pero el patrón sirve a varias):** `page.exposeFunction('__gasApi', (a,d,t)=>JSON.stringify(S.api(a,d,t)))` + `addInitScript` que reemplaza `google.script.run.withSuccessHandler().withFailureHandler().api(a,d,t)` por una llamada a `__gasApi`; compila el index quitando scriptlets `<?= ... ?>`. Así el cliente REAL habla con el servidor REAL (los .gs en Node).
- **Cambios para montar contra Django:** (a) en vez de `exposeFunction→S.api`, el init script hace `fetch(BASE+'/rce/api',{method:'POST',body:JSON.stringify({accion,datos,token})})` y llama `okF(r)` si `r.ok` o `failF(r.error)`; (b) o, mejor, reemplazar `google.script.run` por un adaptador servido con el propio index (ver §4); (c) sembrar la base de Django en vez de `DB` (fixtures por API de prueba o endpoint de test); (d) el reloj: `SIM` no existe, hay que fijar fecha/hora en Django (variable de entorno/endpoint de test o `freezegun`) y las guardias que mueven el reloj en turnos (sim_e2e `turno()`, las de turnos/vm_por_horas) dependen de eso; (e) las guardias sim_srv que leen `DB.*` directamente tendrían que leer vía ORM o endpoint de inspección; (f) `file://` → `http://` (CORS/cookies/CSRF); (g) PUENTE de «datos fijos» (movil_panel) no cambia.

## 4. Cómo llama index.html al servidor

- `v2/index.html:5759-5775`: puente `function api(accion, datos)` (línea **5764**) = Promise sobre `google.script.run.withSuccessHandler(r=> r.ok? res(r.data): rej(new Error(r.error))).withFailureHandler(e=>rej(...)).api(accion, datos||{}, TOKEN)` (línea 5769-5772). Detecta `typeof google==='undefined'` → rechaza `'offline'`.
- `function gs(accion, datos, ok, fail)` (línea **5777**): envoltorio con callbacks que usa casi toda la app; si el mensaje coincide `/Sesión no válida|Inicia sesión/i` → `mostrarLogin()`; si no, `toast('❌ '+msg)`.
- `google.script.run` solo aparece en la línea 5769 (y un comentario en 19128 sobre payloads grandes de base64: límite de GAS). `TOKEN` (línea 5760) = id_token de Google (GIS); vacío con AUTH_DEV_MODE. Otras llamadas de arranque: `GET_LOGIN_INFO`, `GET_CONFIG_UI`, `GET_TODAS_CAMAS`.
- **Adaptador a `fetch('/rce/api')`:** basta reemplazar el cuerpo de `api()` (líneas 5764-5775) por `fetch('/rce/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({accion,datos:datos||{},token:TOKEN})}).then(r=>r.json()).then(r=> r&&r.ok? r.data : Promise.reject(new Error((r&&r.error)||'Error desconocido')))`, conservando `'offline'` en fallo de red. Contrato a respetar: respuesta `{ok, data|error}`; el error textual debe seguir coincidiendo con `/Sesión no válida|Inicia sesión/i` para forzar login. Las guardias de navegador ya tienen un único punto de sustitución (`window.google`), así que pueden seguir parchándolo o inyectar el `fetch`.
- **Formato «cohete»** (`build/empaquetar_cohete.js`): minifica `v2/index.html` (quita sangría, líneas vacías y comentarios HTML), lo pasa a base64 en trozos de 16000, y genera una página cargadora 100 % ASCII con `VERSION` escrita a mano; el navegador decodifica con `atob` y lo inyecta con `document.write`. Motivo: el bootstrap de Google (userCodeAppPanel) fallaba con el HTML grande/caracteres especiales. Con Django no hace falta: se sirve el index plano (las guardias ya montan el plano, no el cohete). `build/index_vNNN_cohete.html` son las salidas históricas.

## Hallazgos / avisos para el porte
- sim_srv no carga svc_movil/webapp: para paridad de «móvil» y de doGet/doPost se necesita doble de SpreadsheetApp y ContentService.
- Reloj del sim = reloj de pared sin zona; `formatDate` prohibido (las guardias lo redefinen); cuidado con `Date.now()` en caché y en `_pulsePinTemporal` (aleatorio: no comparable).
- El oráculo en `pulseAtender` es determinista salvo uuid (`uuid-N`) y PIN temporal.
- No se vio ningún dato real de paciente en lo leído (las guardias usan pacientes ficticios).
