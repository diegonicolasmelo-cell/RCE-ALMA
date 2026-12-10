# Mudanza del RCE-KINE a Django — etapa 4: contrato (plan)

> **Para quien ejecute con agentes:** usar `superpowers:subagent-driven-development` o
> `superpowers:executing-plans`, tarea por tarea. Los pasos llevan casilla (`- [ ]`).

Fecha: 10-dic-2026 · Diseño: `docs/superpowers/specs/2026-12-09-mudanza-rce-kaptus-django-design.md` (4.2 a 4.6,
6.4, 6.5, 6.6, 6.10, 7 y 8) · Mapa de datos: `docs/superpowers/specs/2026-12-09-mapa-datos-rce-kaptus-kine.md` ·
Inventario de acciones (hecho para este plan): `docs/superpowers/specs/2026-12-10-inventario-acciones-rce/`
(`A-celular.md`, `B-pantalla.md`, `C-oraculo-pulse.md`, `D-app-kaptus.md`).

**Meta de la etapa:** que Django atienda las mismas acciones que hoy atiende el Apps Script del RCE (las del
celular, las de la pantalla y las de Pulse), con las mismas respuestas y dejando guardado lo mismo, y que la
pantalla del RCE y la app Kaptus puedan apuntar a Django sin que el turno note otra diferencia que el ingreso con
PIN.

**Cómo se hace:** cada acción se porta a Python sobre las tablas de `servidor/rce/` (una por hoja) y se prueba dos
veces: con pruebas propias (pytest) y con una **prueba de paridad** contra el oráculo. El oráculo son los `.gs`
reales de Diego ejecutados en Node con hojas en memoria (su simulador `build/sim/sim_srv.js`), corridos sobre
guiones de datos inventados; lo que responde y lo que deja guardado se **graba** en este repo y Django tiene que
reproducirlo. Una diferencia no declarada es un defecto de Django.

**Con qué:** Django 5.2, Python 3.12, pytest; SQLite y MariaDB 11.4; Node 22 solo para grabar el oráculo.

## Límites que mandan en toda la etapa

- La etapa 0 (visto bueno escrito de Diego y de la jefatura) **no está dada**: ningún dato real. Todo con datos
  inventados, que deben verse inventados (`@inventado.test`, llaves `…-inventada`).
- `~/Developer/RCE-KINE` (el repo de Diego) es de **solo lectura**. Su código no se copia a este repo: el grabador
  lo carga desde `RCE_KINE_DIR`. Las grabaciones sí se guardan aquí y anotan el commit de Diego con que se
  hicieron.
- Nada se despliega y no se toca el hosting. Nunca se escribe ni se muestra un secreto: las llaves van al `.env`
  y las carga Manuel.
- Git: rama `feature/…` desde `develop`, PR a `develop` con checklist corrido ítem por ítem, CI verde, merge.
  Nunca a `main`.
- Workflows que se toquen: `concurrency`, `timeout-minutes`, `paths-ignore` de `**/*.md` y `docs/**`.
- La regla dura de hoy se conserva: no se cachean datos clínicos entre peticiones (6.4).
- Las pruebas de `servidor/` pasan en SQLite y en MariaDB.
- Todo lo que no se pregunta y se decide queda escrito en `servidor/LEEME.md` como «decisión tomada sin
  preguntar».

## 1. Lo que mostró el inventario (resumen)

| Puerta | Quién la usa | Acciones | Dónde vive hoy | Detalle |
|---|---|---|---|---|
| Celular | App Kaptus Kine (teléfono y PC de estación) | 16 por POST y 3 lecturas por GET | `v2/svc_movil.gs` | `A-celular.md` §2.1 |
| Enlace al RCE | `svc_movil` hacia `svc_kaptus`, en memoria | 11 (`desdeKaptus`, `historiasEntrega`, `ingresoKaptus`…) | `v2/svc_kaptus.gs` | `A-celular.md` §2.2 |
| Pantalla | `index.html` del RCE | 99 (`api.gs`; 13 sin uso desde la pantalla) | `v2/api.gs` + `svc_*.gs` | `B-pantalla.md` |
| Pulse | Prototipo de lectura | 4 (`login`, `definirPin`, `lectura`, `subirControles`) | `v2/svc_pulse.gs` | `C-oraculo-pulse.md` §2 |

Hallazgos que cambian el plan respecto del diseño:

1. **La app de hoy no usa sesión.** Tras `login` (que solo verifica el PIN) las demás acciones se fían del
   `correo` que manda el teléfono, y no hay bloqueo por intentos. El diseño (6.5) pide sesión por turno y bloqueo
   a los 5 fallos; pero la meta 7 exige que **la app de hoy** siga anotando sin cambios. Ver decisión 1.
2. **Dos capas en el celular.** `svc_movil` guarda lo que sube el teléfono tal cual en `MOVIL_*` y además lo
   reenvía (`paraRce`) a `svc_kaptus`, que es quien escribe en el RCE (`KAPTUS_CONTROLES`, `KAPTUS_EVENTOS`,
   `CAMAS_ESTADO`, equipos, altas). El bloque 1 porta las dos, porque «queda registrado en el RCE» es la segunda.
3. `backend/apps-script/Codigo.gs` (en este repo) es el origen del que Diego copió `svc_movil.gs`. El oráculo es
   el de Diego, que es lo que corre con el RCE.
4. `PAUTAS_APLICADAS`, `fijarDotacion` y los roles `KINE_CLINICO`, `INTERNO`, `SUPERVISION`, `COORDINACION` **no
   existen en el servidor de Diego** (commit `499358a`): el servidor solo distingue el rol que empieza por `MED`
   (solo lectura). Los demás roles los interpreta la app.
5. El oráculo de Diego no carga `svc_movil.gs` ni `webapp.gs`: el grabador de este repo los suma con dobles de
   `SpreadsheetApp` y `ContentService`.
6. La paridad de TENS no corre en CI. La de esta etapa sí: como compara contra **grabaciones**, es pytest puro.
7. La pantalla tiene un único punto de llamada al servidor (`api()` en `index.html:5764`): el adaptador del
   bloque 4 es chico.

## 2. Arquitectura común a todos los bloques

```
escenario (JSON, datos inventados)          servidor/paridad/<bloque>/escenarios/<nombre>.json
   │
   ├─► scripts/<bloque>-oraculo.cjs  ──►  .gs de Diego en Node  ──►  grabación
   │        (solo en el Mac, con RCE_KINE_DIR)                       servidor/paridad/<bloque>/grabaciones/<nombre>.json
   │
   └─► pytest (CI, SQLite y MariaDB): siembra el escenario en la base `rce`, fija el reloj, repite los pasos
        contra las vistas de Django y compara con la grabación:
          1. cada respuesta           (lo que recibe el teléfono o la pantalla)
          2. `final.hojas`            (lo guardado, fila por fila, como estaría en la planilla)
          3. `final.vistaRce`         (lo que mostraría el RCE)
          4. `final.bajada`           (lo que baja al teléfono)
```

- Un escenario puede declarar diferencias deliberadas: `"difiere": [{"paso": n | "final", "ruta": "…",
  "motivo": "…", "esperadoDjango": …}]`. Cada una se copia a `servidor/LEEME.md`, «Diferencias deliberadas».
- Identificadores al azar, sal y hash del PIN se graban como marcadores (`«id»`, `«sal»`, `«hash»`); el
  comparador de Django aplica los mismos marcadores a lo suyo.
- `node scripts/<bloque>-oraculo.cjs comprobar` vuelve a ejecutar el oráculo y falla si una grabación cambió:
  así se detecta un cambio de Diego (6.9). Se corre a mano antes de cada PR de la etapa y queda en el checklist.
- Código de Django: la lógica portada vive en `servidor/rce/logica/` (reglas del RCE: turno, camas, equipos,
  Kaptus) y cada puerta en su app (`movil/`, luego `rce/api/`). Las funciones reciben `ahora` por parámetro
  (reloj inyectable, como `tens/`). Se reutiliza de `tens/`: `formato`, `reloj`, `acceso.bajo_candado`,
  `acceso.sha256`, `limite`. Los candados de Apps Script pasan a transacciones con bloqueo.
- Lectura y escritura de filas: por los modelos de `rce.models.modelo("HOJA")`, con una capa `rce/logica/repo.py`
  que habla en «celdas de la planilla» (la conversión ya existe en `rce/traslado/conversion.py` y `filas.py`),
  para que el código portado se lea al lado del de Diego.

## 3. Bloques

| # | Bloque | Entrega | Paridad | Tamaño estimado |
|---|---|---|---|---|
| 1 | Celular (Kaptus Kine) | App `movil`: las 19 acciones y las 11 del enlace sobre `rce/`; ingreso y llaves | `servidor/paridad/movil/` | L: ~3.000 líneas de `.gs` |
| 2 | Pantalla del RCE | `POST /rce/api` con las 99 acciones, en 10 familias (2a…2j) | `servidor/paridad/rce/<familia>/` | XL: ~11.500 líneas de `.gs`; 10 PR |
| 3 | Pulse | `login`, `definirPin`, `lectura`, `subirControles` con la lista cerrada de 55 campos | `servidor/paridad/pulse/` | S–M: ~600 líneas (o se retira: pregunta 6 del diseño) |
| 4 | `index.html` servido por Django | Página, adaptador de `api()`, ingreso con PIN en la pantalla, batería de guardias contra Django | las guardias de Diego | L |
| 5 | La app Kaptus lee `servidor.json` | Lista de direcciones, sesión del teléfono, `OCUPADO_REINTENTAR` comprobado | pruebas de la app + e2e | M |
| 6 | Ensayo general | Guion de corte y de vuelta atrás sobre una copia inventada; la prueba de la meta 7 contra Apps Script y contra Django | el mismo guion contra los dos | M (más lo que dependa de datos reales) |

Cada bloque es un PR (el 2, uno por familia) que se puede mergear solo: ninguno cambia lo que corre en
producción (`servidor/tens/`), y las rutas nuevas solo existen si está la base `rce` (`DATABASE_RCE_URL`).

### Bloque 1 — Celular (se construye ahora; tareas en la sección 4)

Alcance: las 16 acciones POST y las 3 lecturas GET de `svc_movil.gs`, y las funciones de `svc_kaptus.gs` y de
`svc_camas.gs` / `svc_equipos.gs` / `svc_turnos.gs` que esas acciones ejecutan. Queda fuera: las utilidades de
editor (`mov_limpiar*`, `movilMigrar*`), que pasan a comandos de Django solo si hacen falta, y `subirControles`
(es de Pulse, bloque 3).

### Bloque 2 — Pantalla del RCE (`POST /rce/api`)

Mismo sobre que hoy: entra `{accion, datos, token}` y sale `{ok, data}` o `{ok:false, error, codigo}`. Familias,
en el orden en que conviene portarlas (detalle acción por acción en `B-pantalla.md`):

| PR | Familia | Acciones | `.gs` aprox. | Dificultad | Notas |
|---|---|---|---|---|---|
| 2a | Arranque, catálogos, config, utilidades | 10 | ~1.000 | S (`GET_BOOT`: L) | Incluye el despachador, `autorizar` y la auditoría `AUDIT_LOG` |
| 2b | Coordinación | 12 | ~880 | M | Sesiones de coordinación con las cuentas de `coordinacion/` |
| 2c | Camas y pacientes | 15 | ~1.050 | M (`DAR_ALTA`, `DESEGRESAR`: L) | Reutiliza `rce/logica/camas.py` del bloque 1 |
| 2d | Evoluciones y plantillas | 11 | ~3.300 | L | `GUARDAR_EVOLUCION` (667 líneas) y el texto clínico, idéntico byte a byte |
| 2e | Timeline, procedimientos, eventos, escalas | 11 | ~1.350 | M | |
| 2f | Notificaciones, alertas, sugerencias | 6 | ~370 | S (`GET_ALERTAS`: L) | |
| 2g | Equipos y stock | 18 | ~900 | S/M | Reutiliza `rce/logica/equipos.py`; la foto de fallas deja de ir a Drive |
| 2h | Entrega de turno y asignación | 5 | ~740 | M | Las asignaciones salen de Propiedades a la tabla de configuración protegida |
| 2i | Indicadores, estadísticas, REM, auditoría | 5 | ~1.360 | L | Mismas cifras que Apps Script y que el análisis en Python de Manuel |
| 2j | Gases | 6 | ~560 | L | Hoy lee PDF de Drive con OCR: se reemplaza por el importador con llave propia (6.6, 6.8) |

Para cada familia, en este orden: (1) escenarios y grabaciones del oráculo (`scripts/rce-oraculo.cjs`, que usa
el simulador de Diego tal cual, por `api(accion, datos, token)`); (2) pruebas pytest que fallan; (3) porte;
(4) paridad limpia; (5) las guardias de servidor de Diego que tocan esa familia (18 usan `sim_srv`) reescritas
como pruebas contra Django. Las 13 acciones que la pantalla no usa se portan igual (alguna la usa el celular) pero
al final de su familia.

### Bloque 3 — Pulse

**Retirado por decisión de Manuel, 10-dic-2026** («Pulse está descartado, lo podemos eliminar»; cierra la pregunta
abierta 6). Queda solo `POST /pulse/exec` respondiendo siempre `PUERTA_CERRADA` sin leer el cuerpo
(`servidor/pulse/vistas.py`, sección «Pulse: retirado» de `servidor/LEEME.md`). Lo que sigue era el alcance original:

`POST /pulse/exec` con su llave propia (6.6) y `PULSE_ACTIVO`. `lectura` con la lista cerrada de 55 campos: un
campo de más rechaza toda la respuesta, y nunca sale nombre, RUT ni diagnóstico (prueba dedicada). Sesiones por
firma que vencen en el corte de turno, con 60 minutos de gracia para `subirControles`. Antes de empezar se
pregunta a Diego si Pulse sigue en uso (pregunta abierta 6); si se retira, el bloque se reduce a responder
`PUERTA_CERRADA`.

### Bloque 4 — `index.html` servido por Django

- Vista que sirve el `index.html` plano de la versión congelada (sin «cohete»), con un adaptador que reemplaza
  `api()` (`index.html:5764`) por `fetch('/rce/api')`. El archivo de Diego no se edita a mano: el adaptador se
  inyecta al servirlo, para poder actualizar la pantalla copiando la versión nueva.
- Ingreso con correo + PIN en la pantalla (6.5): sesión por turno, cierre a los 15 minutos sin uso, botón
  «Cambiar de persona», y PIN de nuevo al guardar una evolución si la sesión lleva 15 minutos sin uso.
- Batería de guardias de Diego: las 102 de navegador se corren con un puente que monta la página desde Django
  (`http://`) en vez de `file://`, siembra la base en vez de `DB` y fija el reloj de Django en vez de `SIM`. Las
  que no pasan se listan con su causa.
- Interruptor de solo lectura (7.1, paso 2).

### Bloque 5 — La app Kaptus lee `servidor.json`

- `servidor.json` publicado junto a la app con la lista de direcciones; la app lo lee al arrancar y cada cierto
  tiempo (6.10), reutilizando el patrón de conexión de TENS (`src/tens/datos/conexion.ts`).
- La app guarda y manda la sesión que entrega `login`; cuando todos los teléfonos la mandan, se enciende
  `MOVIL_EXIGIR_SESION` (decisión 1).
- Comprobar en la app real que `OCUPADO_REINTENTAR` no descarta el registro (7.1, paso 2; el inventario dice que
  reintenta con espera creciente: `D-app-kaptus.md` §3).
- e2e de la app (`e2e/flujo.cjs`) contra Django.

### Bloque 6 — Ensayo general

- Un solo guion (`scripts/meta7-guion.cjs`) que hace lo que hace un turno con la app Kaptus (entrar, tomar camas,
  controles, eventos, ingreso, traslado, egreso, historia) y que corre contra Apps Script (el de ensayo) y contra
  Django, y compara lo guardado, lo que muestra el RCE y lo que baja al teléfono: es la prueba de la meta 7.
- Ensayo del corte y de la vuelta atrás (7.1) sobre una copia inventada, con Diego mirando.
- El equipo practica el ingreso con PIN.
- Lo que solo se puede hacer con datos reales o con Diego queda listado aparte (sección 6).

## 4. Bloque 1, tarea por tarea

Archivos:

```
scripts/movil-oraculo.cjs                    grabador: .gs de Diego + dobles; grabar | comprobar | ver
servidor/paridad/movil/escenarios/*.json     guiones con datos inventados
servidor/paridad/movil/grabaciones/*.json    lo que respondió y guardó el oráculo
servidor/paridad/movil/LEEME.md              formato, comandos, cobertura, sorpresas
servidor/rce/logica/repo.py                  filas ⇄ celdas de la planilla; buscar, insertar, actualizar, upsert
servidor/rce/logica/fechas.py                zona, turno lógico, textos de fecha como los escribe el RCE
servidor/rce/logica/config.py                CONFIG con sus valores por defecto; propiedades protegidas
servidor/rce/logica/auditoria.py             AUDIT_LOG
servidor/rce/logica/camas.py                 ingresar, alta, mover a cama vacía, identificación, RUT
servidor/rce/logica/equipos.py               ventiladores, movimientos, filtros, ronda
servidor/rce/logica/turnos.py                asignación de camas del turno
servidor/rce/logica/kaptus.py                las 11 acciones del enlace y las lecturas para la sábana
servidor/movil/                              app Django: modelos propios (PIN, sesión, propiedades), puerta HTTP,
                                             acciones de svc_movil, pruebas
servidor/movil/pruebas/test_paridad.py       repite cada escenario contra Django y compara con la grabación
```

### Tarea 1.1 — Oráculo, escenarios y grabaciones

- [ ] `scripts/movil-oraculo.cjs` carga `sim_srv.js`, `svc_movil.gs` y `webapp.gs` de `RCE_KINE_DIR`; las
      peticiones entran por `doPost`/`doGet`; reloj fijo por paso; marcadores `«id»`, `«sal»`, `«hash»`.
- [ ] Escenarios que cubren las 19 acciones, cada una con su camino feliz y sus errores (lista en
      `servidor/paridad/movil/LEEME.md`).
- [ ] `node scripts/movil-oraculo.cjs grabar` y luego `comprobar` salen con código 0 dos veces seguidas.

### Tarea 1.2 — Base de la lógica del RCE y corredor de paridad

Interfaces que deja (las usan las tareas siguientes):

- `rce.logica.repo`: `leer(hoja) -> list[dict]`, `buscar(hoja, columna, valor) -> dict | None`,
  `insertar(hoja, celdas: dict)`, `actualizar(hoja, columna_id, valor_id, cambios: dict) -> bool`,
  `upsert(hoja, columna_id, celdas: dict)`, `borrar(hoja, columna_id, valor_id)`. Los `dict` son celdas de la
  planilla (columna → valor), no campos de Django.
- `rce.logica.fechas`: `turno_logico(fecha: str, hora: str) -> {"FECHA","TURNO","TURNO_KEY"}`,
  `ts(ahora) -> 'yyyy-MM-dd HH:mm'`, `hoy(ahora) -> 'yyyy-MM-dd'`.
- `rce.logica.config`: `valor(clave) -> str` (CONFIG con los valores por defecto de Diego),
  `propiedad(clave) -> str | None`, `fijar_propiedad(clave, valor)`, `borrar_propiedad(clave)`.
- `movil.pruebas.paridad`: `sembrar(escenario)`, `ejecutar(escenario, cliente) -> list[respuesta]`,
  `volcar_final(escenario) -> dict`, `comparar(grabado, obtenido, difiere) -> list[str]`.

- [ ] Prueba que falla: `test_paridad.py` parametrizado por escenario (al principio, todos fallan o se saltan con
      la lista de pendientes a la vista, nunca en silencio).
- [ ] Pruebas de `repo`, `fechas` (madrugada → Noche del día anterior; 21:00 → Noche del mismo día) y `config`.
- [ ] Implementación. `pytest -q` verde en SQLite.

### Tarea 1.3 — Puerta del celular, llaves, ingreso y hojas `MOVIL_*`

- [ ] Pruebas primero: enrutamiento (`accion`, GET con `token`/`recurso`/`desde`), llave de app y de estación,
      `login`, `definirPin`, dotación, `sincronizar` (las 4 hojas, duplicados, identidad, médico, lote > 200),
      lectura con `desde`, `epoca`, `borrados`, referencia (guardar, purgar, leer).
- [ ] `POST|GET /movil/exec`, `text/plain`, siempre 200 con `{ok, …}`, sin CSRF, como `tens/`.
- [ ] Llaves: `MOVIL_LLAVE_HASH` y `MOVIL_LLAVE_ESTACION_HASH` (SHA-256 de cada llave) en el `.env`; ninguna
      sirve para TENS ni al revés (prueba).
- [ ] PIN y sesiones en modelos propios de `movil` (decisión 2). Bloqueo a los 5 fallos y límite de intentos.
- [ ] Los escenarios de puerta, ingreso, sincronizar sin enlace, referencia y lectura quedan en paridad.

### Tarea 1.4 — Enlace al RCE: `desdeKaptus`

- [ ] Pruebas primero, por regla: validación de ítem, idempotencia, turno, episodio por cama o por `pid`,
      CONTROL (limpieza de datos y rangos), EVENTO (catálogo), TRASLADO, equipos, FILTRO, RONDA, METAS, vía
      aérea, EGRESO, ANULACION y CORRECCION, cola `MOVIL_PENDIENTES_RCE`.
- [ ] `rce.logica.kaptus.desde_servidor(items, ahora) -> dict` y lo que necesita de `camas`, `equipos`.
- [ ] Los escenarios de sincronizar con enlace y de efectos en el RCE quedan en paridad, con `vistaRce`.

### Tarea 1.5 — Acciones sueltas del enlace

- [ ] Pruebas primero y porte de: `historias` (con los interruptores de nombre y RUT), `inventario`,
      `ubicarEquipos`, `ingresoRce`, `egresoRce`, `altaEquipo`, `fichaEquipo`, `misCamas`, `guardarHistoria`,
      y las correcciones que el RCE inyecta en la lectura.
- [ ] Todos los escenarios en paridad; ninguno saltado.

### Tarea 1.6 — Cierre del bloque

- [ ] Registro de accesos: cada respuesta que entrega nombre o RUT deja una fila (6.3).
- [ ] CI: los archivos nuevos entran a los `paths` de `servidor.yml`; pruebas en SQLite y MariaDB.
- [ ] `servidor/LEEME.md`: sección del bloque, variables nuevas, decisiones y diferencias deliberadas.
- [ ] PR a `develop`, checklist corrido, CI verde, merge.

## 5. En qué fijarse al revisar (lo que el diseño implica y es fácil que nadie pruebe)

1. **Un nombre o un RUT que se cuela por el canal clínico**: `sincronizar` debe rechazar todo el lote si alguna
   llave prohibida aparece a cualquier profundidad, y la respuesta de `historias` debe vaciar un texto que
   contenga un RUT. Pruebas en 1.3 y 1.5.
2. **Un reenvío del teléfono** (misma petición dos veces, o a medias): no duplica filas ni repite efectos en
   camas y equipos. Pruebas en 1.3 y 1.4.
3. **Dos teléfonos a la vez sobre la misma cama**: sin filas duplicadas (la base lo impide con una restricción,
   no solo el código) y con `OCUPADO_REINTENTAR` si no se obtiene el bloqueo. Prueba en 1.3, en MariaDB.
4. **La madrugada**: un control de las 03:00 pertenece a la Noche del día anterior. Prueba en 1.2 y escenario.
5. **El paciente que ya se fue o cambió de cama** entre que el teléfono anotó y sincronizó: el registro va al
   episodio correcto o se rechaza con su motivo, nunca al paciente que ocupa ahora la cama. Prueba en 1.4.

## 6. Decisiones tomadas sin preguntar, y qué depende de quién

Decisiones (la opción más conservadora en cada caso; todas se pueden revertir):

1. **La sesión del teléfono se emite pero todavía no se exige.** `login` devuelve además una `sesion` (la app de
   hoy la ignora) y el servidor guarda su huella; con `MOVIL_EXIGIR_SESION=true` las acciones que firman la
   exigen. Queda apagado hasta que la app la mande (bloque 5). Así la app de hoy sigue funcionando (meta 7) y el
   ingreso del diseño (6.5) queda construido. El bloqueo a los 5 fallos y el límite de intentos sí rigen desde ya:
   la app de hoy muestra el código de error que no conoce como un fallo de ingreso.
2. **El PIN no se muda.** El modelo de la etapa 2 no trae sal ni hash (los secretos no se mudan). El PIN vive en
   una tabla propia de `movil` con el cifrado de contraseñas de Django más pimienta. En el corte cada persona
   define su PIN de nuevo. Mientras una cuenta no tiene PIN, lo puede definir quien tenga la llave de la app
   (igual que hoy); cerrar ese hueco (PIN temporal emitido por coordinación) queda para el bloque 4.
3. **`registrarLlaves` y `registrarEstacion` responden `REGISTRO_CERRADO`.** Las llaves ya no las registra un PC:
   van en el `.env` (6.6). Diferencia deliberada.
4. **D5 no se aplica todavía** (rol que el sistema no reconoce): necesita el OK de Manuel y de Diego. Se conserva
   el comportamiento de hoy (el servidor solo trata distinto al médico).
5. **Los interruptores de nombre y RUT en el celular valen apagado si falta la fila** (6.3), al revés que hoy.
   Diferencia deliberada, con su escenario.
6. **Una sola dirección para el celular** (`/movil/exec`) en vez de varias rutas: la app de hoy manda todo a una
   URL con el campo `accion`.
7. **El oráculo es `svc_movil.gs` de Diego**, no `backend/apps-script/Codigo.gs` de este repo.
8. **Los defectos de hoy se portan tal cual** y se listan (por ejemplo, el tope de 1.000 caracteres de
   `guardarHistoria`, o los campos del censo que `svc_movil` descarta): arreglarlos es decisión de Diego.
9. Las utilidades de editor de `svc_movil.gs` no se portan en el bloque 1.

Depende de datos reales: los valores vivos de `CONFIG` (interruptores de nombre y RUT, `NUM_CAMAS`,
`KAPTUS_ENLACE_ACTIVO`), la dotación real, la prueba de la meta 7 con un teléfono real, y la medición del hosting
(etapa 1).

Depende de Diego: el visto bueno del diseño (etapa 0), D1 a D5, si Pulse sigue en uso, qué defectos de hoy se
arreglan en el porte, el congelamiento de la versión (6.9) y el interruptor de solo lectura del Apps Script.

## 7. Cómo se sabe que la etapa está

Las tres paridades (celular, pantalla, Pulse) limpias contra el commit congelado de Diego; la batería de guardias
contra Django con sus excepciones listadas; el guion de la meta 7 da lo mismo contra Apps Script y contra Django;
el ensayo del corte y de la vuelta atrás hecho sobre la copia, con Diego mirando.
