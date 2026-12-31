# El TENS dentro de RCE Kaptus: plan de implementación

> **Para agentes:** SUB-SKILL OBLIGATORIA: usar superpowers:subagent-driven-development o superpowers:executing-plans
> para ejecutar este plan tarea por tarea. Los pasos usan casillas (`- [ ]`) para el seguimiento.

**Objetivo:** que un TENS entre a `/app/` con su correo y su PIN de Kaptus y vea solo sus funciones. Ve los pacientes
reales de la UPC con nombre (solo en memoria) y anota temperatura, diuresis, otras pérdidas con nombre y pertenencias.
Lee el resumen para ALMA. El servidor decide el rol y el paciente.

**Arquitectura:** el TENS usa la puerta del celular (`/movil/exec`): dotación, `Credencial`, `Sesion` y huella sin
cambios. El rol `TENS` de `MOVIL_USUARIOS` limita las acciones a una lista de permitidas, y una acción nueva,
`tensSincronizar`, entra al servicio de `servidor/tens/` con esa sesión. La copia del censo (`tens.Paciente`) se llena
desde `CAMAS_ESTADO` con la misma función que usa Kaptus kine (`rce.logica.kaptus_acciones.censo`), y una tabla nueva de
estadías permite saber quién ocupaba cada cama a la hora de un control. Las pantallas de `src/tens/ui/` se montan
dentro de `/app/` según el rol y hablan con un adaptador nuevo de `ApiTens`.

**Tecnología:** Django 5.2 (bases `default` y `rce`, enrutador `rce.enrutador.EnrutadorRce`), pytest con
`kaptus.settings_pruebas`, React + TypeScript + Dexie, vitest con `fake-indexeddb`.

**Spec:** `docs/prd/PRD_TENS_EN_RCE_KAPTUS.md` (aprobado el 21-dic-2026). Del `docs/prd/PRD_KAPTUS_TENS.md` (7-dic)
siguen vigentes las sumas, la corrección y anulación, el aviso de doble anotación, el trabajo sin señal y Pertenencias
(R27–R35): este plan no los cambia y sus pruebas actuales tienen que seguir en verde.

## Global Constraints

- Cuatro etapas, en orden. Cada una va en su rama `feature/tens-rce-etapa-N` creada desde `develop` y tiene su PR con
  checklist. **Ningún PR de escritura del RCE se mergea sin revisión independiente**: las etapas 1, 2 y 3 escriben o
  autorizan escrituras, así que las tres la necesitan. El revisor recibe el código, no las conclusiones del autor.
- El patrón de falla conocido es confiar en el paciente o en el autor que manda la pantalla. El rol sale **siempre**
  de la dotación del servidor y el paciente, del censo del servidor (R3, R5). Cada etapa tiene una prueba que manda un
  dato falso desde el «teléfono» y comprueba que se rechaza.
- R11 y NO5: el nombre y el RUT del paciente no se guardan nunca en `tens.*`, en Dexie ni en `localStorage`. Solo
  viven en la memoria de la app.
- Privacidad (ley chilena): las pruebas usan solo datos inventados: correos `@inventado.test`, pids
  `pid-inventado-NNNN` y nombres que se notan falsos («Paciente Inventado Uno»).
- Los turnos son de 08:00 y 20:00 (R8). TENS ya usa `horaDia: 8, horaNoche: 20` (`servidor/tens/logica/tiempo.py`,
  `src/tens/core/tipos.ts`). Este plan **no** toca `TURNO_DIA_INICIO`/`TURNO_NOCHE_INICIO` del RCE (P11).
- Límites provisorios (P10): `tempMin 34`, `tempMax 41`, `mlMax 2000`. Ya están en `CONFIG_POR_DEFECTO` y no se
  cambian.
- Las clases nuevas de pérdida son `DIURESIS` y `OTRA`. `VOMITO`, `DEPOSICION`, `DRENAJE` y `SNG` se siguen leyendo y
  sumando si existen (R6). `detalle` es obligatorio con `OTRA`, mide a lo más 40 unidades UTF-16 y no puede
  parecer un RUT.
- Python solo dentro de `servidor/.venv` (`servidor/LEEME.md` l. 8-12). Las pruebas del servidor corren desde
  `servidor/` con `.venv/bin/pytest -q`, y las del front con `npm run check`.
- Lo que cambia a la puerta del celular se agrega a `movil/puerta.py::DIFERENCIAS` y a la sección «Puerta del celular
  de kinesiología» de `servidor/LEEME.md`, en el mismo orden y con el mismo texto (`movil/pruebas/test_leeme.py` lo
  exige).
- Las pruebas que tocan las dos bases usan `con_bases` de `movil/pruebas/conftest.py`.
- La defensa de rol se apoya en la sesión. Con `MOVIL_EXIGIR_SESION` apagado, un teléfono puede mandar un pedido sin
  sesión y sin declarar el correo del TENS, y entonces nadie lo ve como TENS. Por eso, **antes de dar de alta TENS
  reales (P03) se comprueba en producción que `MOVIL_EXIGIR_SESION=1`**: se lee el ajuste efectivo con `manage.py
  shell -c` (sin mostrar secretos) y se prueba que un pedido sin `sesion` responde `SESION_INVALIDA`. Si está apagado,
  no se activa.

## Review Focus

- **El TENS declara el correo de un kinesiólogo o usa GET.** Si una sesión TENS manda `sincronizar` o
  `guardarHistoria` con el `correo`/`rutAutor` de un kine, o lee con `GET /movil/exec`, la respuesta debe ser
  `SOLO_TENS`. Se prueba en la Tarea 2.
- **Rol escrito a mano en la planilla.** Un rol como ` tens `, `Tens` o `TENS ` tiene que contar como TENS. Un rol
  vacío o desconocido nunca debe dar más permisos que hoy. Con dos filas del mismo correo manda la primera, en el
  servidor (`dotacion.ficha`) y en el front. Se prueba en la Tarea 1 (servidor) y en la Tarea 11 (front: hoy el `Map`
  de `src/core/dotacion.ts` l. 68-70 deja ganar la última fila y un rol desconocido se vuelve `KINE_CLINICO`).
- **Censo a medio traslado.** Si `CAMAS_ESTADO` trae el mismo `PATIENT_ID` en dos camas, `refrescar` rechaza todo el
  censo (`FORMATO_CENSO`). El TENS sigue viendo la última lista, con el aviso de que puede estar atrasada. Se prueba en
  la Tarea 4.
- **Texto libre con datos del paciente.** Un RUT escrito en el `detalle` de «Otra pérdida» se rechaza en el teléfono y
  en el servidor. Se prueba en las Tareas 8 y 9.
- **Teléfono compartido en el cambio de turno.** La sesión vence a las 09:00/21:00 (RCE) y no a las 08:00/20:00. Lo que
  anotó la TENS que se va solo sube con su sesión y nunca a nombre de la que llega. Se prueba en la Tarea 12.

---

## Etapa 1 · Rol TENS y permiso en el servidor (R1, R2, R3, R13)

Hoy un rol `TENS` en `MOVIL_USUARIOS` no está bloqueado en ninguna parte del servidor: `rechazo_por_perfil` solo mira
Supervisión y médico, así que un TENS escribiría como kinesiólogo. **No se agregan TENS a la dotación (P03) hasta que
esta etapa esté en producción.**

### Tarea 1: el rol TENS en la dotación y en el control por perfil

**Files:**
- Modify: `servidor/movil/dotacion.py`
- Test: `servidor/movil/pruebas/test_rol_tens.py` (nuevo)

**Interfaces:**
- Produces: `dotacion.es_tens(correo) -> bool`, que vale `ficha(correo)["rol"].startswith("TENS")`. Usa la
  **primera** fila del correo, como el pase (`dotacion.py` l. 44-56), y nunca cualquier fila. También
  `dotacion.tens() -> set[str]`: los correos cuya primera fila tiene ese rol. `rechazo_por_perfil` y `autor_solo_lectura` tratan a TENS como
  Supervisión: cualquier registro suyo en el lote da `SOLO_LECTURA`. Por eso `es_medico(correo)` también es verdadero
  para TENS, y con eso `ingresoRce`, `egresoRce` y `altaEquipo` lo rechazan.

- [ ] **Paso 1: escribir las pruebas que fallan.** Fixture `con_tens(dotacion)` que agrega la fila
  `{"correo": " Tens.Uno@Inventado.test ", "nombre": "Tens Uno Inventada", "rol": " tens "}`. Pruebas:
  - `test_es_tens_normaliza`: `es_tens("tens.uno@inventado.test") is True` y `es_tens(KINE) is False`.
  - `test_lote_con_autor_tens_se_rechaza` (parametrizada por `episodios`, `controles`, `apk`, `eventos` y `paraRce`):
    `_sinc(pedir, **{tabla: [fila con autor TENS]})["error"] == "SOLO_LECTURA"` y no queda nada escrito
    (`_nada_escrito()`, como en `test_supervision.py`).
  - `test_ingreso_rce_de_tens_es_solo_lectura`: `ingresoRce` con `correo` TENS → `SOLO_LECTURA`.
  - `test_primera_fila_manda` (R13), en los dos sentidos. Con TENS en la primera fila y KINE_CLINICO en la segunda,
    `es_tens` es verdadero y un lote suyo da `SOLO_LECTURA`. Con KINE_CLINICO en la primera y TENS en la segunda,
    `es_tens` es falso y su lote de `sincronizar` se acepta (el kine **no** queda bloqueado).
  - `test_login_tens_y_bloqueo` (R1): con una `Credencial` de PIN inventado, el TENS entra por `login` y recibe
    `sesion`. Al 5.º PIN errado seguido responde `USUARIO_BLOQUEADO`.
- [ ] **Paso 2: correrlas y ver que fallan.** `cd servidor && .venv/bin/pytest -q movil/pruebas/test_rol_tens.py`
  → FAIL (`AttributeError: tens`, y lotes aceptados).
- [ ] **Paso 3: implementar** `tens()` y `es_tens()`. Sumar `tens()` a `supervision()` dentro de
  `rechazo_supervision` y de `autor_solo_lectura` sin renombrar nada (el docstring de `es_medico` ya avisa que el
  nombre quedó corto).
- [ ] **Paso 4: correr la tarea y la suite de movil.** `.venv/bin/pytest -q movil/pruebas` → PASS. También
  `test_supervision.py` y `test_solo_medico.py` sin cambios.
- [ ] **Paso 5: commit.** `git add servidor/movil/dotacion.py servidor/movil/pruebas/test_rol_tens.py && git commit -m "movil: el rol TENS no escribe registros de kinesiología"`

### Tarea 2: lista de acciones permitidas para una sesión TENS

**Files:**
- Modify: `servidor/movil/puerta.py`, `servidor/LEEME.md` (sección de la puerta)
- Test: `servidor/movil/pruebas/test_rol_tens.py`

**Interfaces:**
- Consumes: `dotacion.es_tens` (Tarea 1).
- Produces: `puerta.PERMITIDAS_TENS: frozenset` = `login`, `cerrarSesion`, `definirPin`, `pedirCodigo`,
  `definirConCodigo`, las seis acciones de la huella, `entradaHuella`, `errorCelular`, `historias` y
  `tensSincronizar`. La lista vale para lecturas y escrituras: **`leer` y `dotacion` quedan fuera**, porque `leer`
  entrega episodios, controles y eventos de kinesiología (`registros.leer`). La app del TENS no necesita la dotación
  después de entrar: la lee antes del login, cuando todavía no hay sesión. `puerta.rol_tens(cuerpo, ahora) -> bool` es verdadero si el correo de la sesión vigente **o**
  cualquier correo declarado (`ingreso._autores_declarados`) es TENS. Respuesta de rechazo:
  `{"ok": False, "error": "SOLO_TENS"}` («una sesión TENS pidió algo que no es suyo»), más una línea
  `rechazo_rol_tens` en MOVIL_AUDITORIA con la acción como detalle. Se aplica en `procesar_post` **y** en
  `procesar_get` (l. 343-358): con sesión TENS, un GET de `dotacion` o de la descarga también responde `SOLO_TENS`.
- Produces: `puerta._para_tens(respuesta) -> dict` para `historias`. Devuelve `historias: []`, sin `enlaces`. Cada
  fila de `pacientes` queda **solo con `cama` y `nombre`**: fuera `diagnostico`, `dias`, `ingreso`, `edad` y `rut`
  (`kaptus_acciones.py` l. 262-277), aunque `KAPTUS_RUT_CELULAR` esté encendido. Cada fila de `censo` queda con
  `cama, ocupada, pid, ingreso, sexo, edad`. El registro de accesos se sigue anotando con los pids de
  `_con_registro`, sin cambios.

- [ ] **Paso 1: escribir las pruebas que fallan.** Usar `ingreso.abrir_sesion(TENS, AHORA)` para obtener el token.
  - `test_tens_no_puede_acciones_de_kine` (parametrizada por `sincronizar`, `guardarHistoria`, `ingresoRce`,
    `egresoRce`, `misCamas`, `examenes`, `leer`, `inventario`, `pautaListar`, `auditoriaLeer`): con
    `MOVIL_EXIGIR_SESION` en `True` y en `False` → `error == "SOLO_TENS"`. Lo mismo para `dotacion` por POST.
  - `test_get_con_sesion_tens` (con `leer`, de `conftest.py`): `recurso=dotacion` y la descarga sin `recurso`, con
    `sesion` TENS → `SOLO_TENS`. Con sesión KINE responden como hoy.
  - `test_tens_con_correo_de_kine_en_el_cuerpo` (la pantalla miente): sesión TENS, `accion: "guardarHistoria"`,
    `correo: KINE` → `SOLO_TENS`, y la historia de la cama no cambia.
  - `test_historias_de_tens_sin_textos_de_kine`: con `KAPTUS_NOMBRES_CELULAR=TRUE` y una cama con
    `HISTORIA_ENTREGA` inventada, la respuesta tiene `historias == []`, trae el nombre en `pacientes`, no trae
    `enlaces` y en `censo` no aparecen las llaves `va` ni `filtros`.
  - `test_historias_de_tens_sin_datos_de_mas`: con `KAPTUS_NOMBRES_CELULAR=TRUE`, `KAPTUS_RUT_CELULAR=TRUE`,
    `SYNAPSE_URL` inventada y `DIAGNOSTICO` y `RUT` inventados en `CAMAS_ESTADO`, cada paciente cumple
    `set(p) == {"cama", "nombre"}`, y ni el RUT ni el diagnóstico aparecen en `json.dumps(respuesta)`.
  - `test_kine_sigue_igual`: la misma `historias` con sesión KINE conserva `historias` y `censo` completos.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q movil/pruebas/test_rol_tens.py` → FAIL.
- [ ] **Paso 3: implementar.** En `procesar_post`, después de `revisar_sesion` y antes de `solo_lectura`, y en
  `procesar_get`, después de `revisar_sesion`: si `rol_tens(...)` y la acción (en GET, `dotacion` o `leer` según
  `recurso`) no está en `PERMITIDAS_TENS`, anotar el rechazo y devolver `SOLO_TENS`. El recorte de
  `historias` va en el lambda de `_acciones()`: una función `_para_tens(respuesta)` aplicada cuando `rol_tens`.
  Agregar la diferencia nueva al final de `DIFERENCIAS` y la misma línea en `LEEME.md`.
- [ ] **Paso 4: correr la suite.** `.venv/bin/pytest -q movil/pruebas` → PASS, `test_leeme.py` incluido.
- [ ] **Paso 5: commit.** `git commit -am "movil: una sesión TENS solo usa sus acciones (SOLO_TENS)"`

### Tarea 3: `tensSincronizar` con la sesión de movil

**Files:**
- Modify: `servidor/tens/servicio/sincronizar.py`, `servidor/movil/puerta.py`, `servidor/rce/api/solo_lectura.py`,
  `servidor/movil/pruebas/test_solo_lectura.py`, `servidor/LEEME.md`
- Test: `servidor/movil/pruebas/test_tens_sincronizar.py` (nuevo)

**Interfaces:**
- Produces: `tens.servicio.sincronizar.Quien` (NamedTuple `correo: str, nombre: str`). Nueva función
  `sincronizar_como(quien: Quien, cuerpo: dict, ahora) -> dict`, con el mismo contrato de respuesta que `sincronizar`.
  `sincronizar(cuerpo, ahora)` sigue igual para `/tens/` y por dentro llama a `sincronizar_como` con la `Persona` de
  la sesión de TENS. `pertenencias.recibir` ya usa solo `.correo` y `.nombre`, así que acepta un `Quien`.
- Produces: acción `tensSincronizar` en `puerta._acciones()`. **Siempre exige la sesión**, aunque
  `MOVIL_EXIGIR_SESION` esté apagado, como `coordPendiente`. Sin sesión → `SESION_INVALIDA`. Con sesión de un rol que
  no es TENS → `NO_ES_TENS`, un código aparte para que `SOLO_TENS` tenga un solo significado. Los dos códigos se
  explican en su línea de `DIFERENCIAS`. El nombre sale de `dotacion.ficha(correo)["nombre"]`. Va en
  `ESCRIBEN_POR_SU_CUENTA`, porque escribe solo en la base `default` bajo el candado de TENS y no usa el candado
  clínico, y también en `MOVIL_ESCRITURAS`.

- [ ] **Paso 1: escribir las pruebas que fallan.** Fixture con `CensoEnsayo` de dos camas inventadas y
  `censo.refrescar`.
  - `test_tens_sincroniza_con_su_sesion`: registro TEMPERATURA de `pid-inventado-0001` → `aceptados == [id]` y
    `Registro.objects.get(id=id).autor == "tens.uno@inventado.test"`, aunque el cuerpo traiga `autor: KINE`.
  - `test_reenvio_no_duplica`: el mismo id dos veces → una fila.
  - `test_sin_sesion` → `SESION_INVALIDA`. `test_kine_no_usa_tens_sincronizar` → `NO_ES_TENS`.
  - `test_pertenencia_por_tens_sincronizar` (R10): una VERSION de pertenencias de un pid del censo queda aceptada,
    con `Pertenencia.autor == "Tens Uno Inventada"`, `correo` el de la sesión y `en == AHORA`, aunque el cuerpo
    traiga otro `autor`.
  - `test_solo_lectura_corta`: con `RCE_SOLO_LECTURA=1` → `SOLO_LECTURA` y nada escrito.
  - En `test_solo_lectura.py`, agregar `"tensSincronizar"` al conjunto esperado de `MOVIL_ESCRITURAS`.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q movil/pruebas/test_tens_sincronizar.py` → FAIL
  (`ACCION_DESCONOCIDA`).
- [ ] **Paso 3: implementar** `Quien`, `sincronizar_como` y la acción, más su línea en `DIFERENCIAS` y en
  `LEEME.md`.
- [ ] **Paso 4: correr todo el servidor.** `.venv/bin/pytest -q` → PASS (también `tens/pruebas`: `/tens/` no cambia).
- [ ] **Paso 5: commit.** `git commit -am "tens: tensSincronizar por la puerta del celular con la sesión de Kaptus"`

**Cierre de etapa 1:** PR `feature/tens-rce-etapa-1` → `develop`, con checklist (correr las tres pruebas nuevas y la
suite completa) y revisión independiente antes del merge.

---

## Etapa 2 · Censo real para TENS (R4, R5, R11)

### Tarea 4: el censo de TENS desde `CAMAS_ESTADO`

**Files:**
- Create: `servidor/tens/servicio/censo_rce.py`
- Modify: `servidor/tens/servicio/censo.py`, `servidor/tens/ensayo.py` (solo `refrescar`),
  `servidor/tens/management/commands/kaptus_minuto.py`, `servidor/tens/management/commands/tens_refrescar_censo.py`
- Test: `servidor/tens/pruebas/test_censo_rce.py` (nuevo)

**Interfaces:**
- Produces: `censo_rce.filas_desde_rce(ahora) -> list[dict]` con las filas `{pid, cama, ingreso (ISO con zona),
  sexo, edad}` de cada cama ocupada. Las saca de `kaptus_acciones.censo(ids_de_CAMAS_ESTADO, ahora)` y convierte
  `ingreso` («YYYY-MM-DD HH:MM», hora de Santiago) a ISO con `settings.KAPTUS_ZONA`. No lee ni copia `NOMBRE`, `RUT`
  ni `DIAGNOSTICO`. Sin la base `rce` lanza `censo_rce.SinBaseClinica`.
- Produces: `censo.refrescar_desde_origen(ahora) -> dict`, que lee `config.leer()["origenCenso"]`: con `"RCE"` usa
  `filas_desde_rce` y con cualquier otro valor, `filas_de_ensayo()` (como hoy). `ensayo.refrescar()` y los dos
  comandos llaman a esta función. El valor por defecto sigue siendo `ENSAYO`: producción no cambia hasta que se pone
  el Ajuste (ver «Activación»).

- [ ] **Paso 1: escribir las pruebas que fallan** (`django_db(databases=["default", "rce"])`, con `CAMAS_ESTADO`
  sembrada por `repo.insertar` con `NOMBRE: "Paciente Inventado Uno"`, `RUT` inventado, `TS_INGRESO`, `SEXO`, `EDAD`).
  - `test_filas_sin_identidad`: ninguna fila tiene las llaves `nombre` ni `rut`, y `ingreso` termina en `-03:00`.
  - `test_refrescar_desde_rce`: con `Ajuste(clave="origenCenso", valor="RCE")`, `tens.Paciente` queda con el pid, la
    cama y el rango de edad, y `str(vars(Paciente))` no contiene «Inventado Uno».
  - `test_pid_en_dos_camas` (foco): `refrescar_desde_origen` → `FORMATO_CENSO`, `tens.Paciente` sin cambios y una
    `Auditoria` `censo_rechazado`.
  - `test_sin_base_clinica`: sin el alias `rce` → `{"ok": False, "error": "SIN_BASE_CLINICA"}` y nada cambia.
  - `test_origen_por_defecto_es_ensayo`: sin Ajuste sigue leyendo `CensoEnsayo`.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q tens/pruebas/test_censo_rce.py` → FAIL
  (`ModuleNotFoundError`).
- [ ] **Paso 3: implementar** `censo_rce.py` y `refrescar_desde_origen`.
- [ ] **Paso 4: correr.** `.venv/bin/pytest -q tens/pruebas` → PASS (`test_comandos.py` incluido).
- [ ] **Paso 5: commit.** `git commit -am "tens: el censo de TENS sale de CAMAS_ESTADO con origenCenso=RCE"`

### Tarea 5: estadías, o quién ocupó cada cama y desde cuándo

**Files:**
- Modify: `servidor/tens/models.py`, `servidor/tens/servicio/censo.py`
- Create: `servidor/tens/migrations/0007_estadia.py` (con el `RunPython` de colación de la 0006)
- Test: `servidor/tens/pruebas/test_estadia.py` (nuevo)

**Interfaces:**
- Produces: modelo `tens.Estadia(pid CharField 64, cama FloatField, desde DateTimeField, hasta DateTimeField null)`,
  con índice `(cama, desde)`. Cada `refrescar` exitoso, dentro del mismo candado: abre una estadía si el pid aparece o
  cambia de cama, y cierra (`hasta = ahora`) la que ya no calza. La primera estadía de un pid usa
  `desde = min(ahora, ingreso)`. Las siguientes usan `ahora`.
- Produces: `censo.ocupante(cama: float, hora: datetime) -> str | None`, el pid cuya estadía en esa cama cubre
  `desde <= hora < (hasta o infinito)`.

- [ ] **Paso 1: escribir las pruebas que fallan.** `test_ingreso_abre_estadia`, `test_traslado_cierra_y_abre`
  (pid 1 de cama 4 a cama 5 → dos filas, la de la 4 con `hasta`), `test_alta_cierra`, `test_ocupante_en_el_pasado`
  (a la hora del traslado menos 1 min, `ocupante(4, h) == pid 1`; después, el que entró a la 4) y
  `test_censo_rechazado_no_toca_estadias`.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q tens/pruebas/test_estadia.py` → FAIL.
- [ ] **Paso 3: implementar** el modelo, la migración (`makemigrations tens -n estadia` y después agregar el
  `RunPython` de colación) y la actualización dentro de `refrescar.dentro()`.
- [ ] **Paso 4: correr.** `.venv/bin/pytest -q tens/pruebas` → PASS. Revisar también `python manage.py
  makemigrations --check --dry-run` → «No changes detected».
- [ ] **Paso 5: commit.** `git commit -am "tens: estadías por cama para saber de quién es un control"`

### Tarea 6: el servidor decide de quién es el control (R5)

**Files:**
- Modify: `servidor/tens/servicio/sincronizar.py`, `servidor/tens/logica/sumas.py`, `src/tens/core/sumas.ts`
- Test: `servidor/tens/pruebas/test_destino.py` (nuevo), `servidor/tens/pruebas/test_sumas.py`,
  `src/tens/core/sumas.test.ts`

**Interfaces:**
- Consumes: `censo.ocupante` (Tarea 5).
- Produces: `sincronizar.a_revisar(pid, cama, hora, censo_por_pid) -> bool`, que reemplaza la regla de hoy (l. 193),
  en este orden:
  1. `ocupante(cama, hora) == pid` → `False`.
  2. `ocupante(cama, hora)` es otro pid → `True` (la cama tenía otro paciente: la pantalla estaba vieja).
  3. `pid` ocupa cama en la unidad (`Paciente.ocupando`) → `False`. Es un traslado: el control queda con él y con la
     cama donde se anotó.
  4. Cualquier otro caso → `True`.
- Produces: `sumas.totales` deja fuera los registros con `revisar=True` («no se suma a nadie», R5). Hoy los suma.
  En el teléfono, `totales` y `serieTemperatura` de `src/tens/core/sumas.ts` también los dejan fuera. Así
  `totalesMostrados` (`src/tens/ui/formato.ts` l. 139) no los muestra sumados, aunque el registro siga en la lista
  con su marca «revisar».

- [ ] **Paso 1: escribir las pruebas que fallan.** Todas pasan por `sincronizar_como` con datos inventados:
  - `test_misma_cama` → `revisar False`.
  - `test_traslado_queda_con_el_paciente`: X pasa de la 4 a la 5. Un control de X en la cama 4, anotado antes del
    traslado y subido después, queda con `revisar False` y `cama == 4`.
  - `test_pantalla_vieja_no_manda` (el patrón de falla): Y ocupa la 4 desde las 03:00. Un control de las 04:00 con
    `pid: X, cama: 4` → `revisar True`, y `totales[X]["turno"]["ml"]` no lo suma.
  - `test_paciente_dado_de_alta` y `test_pid_desconocido` → `revisar True`.
  - En `test_sumas.py`: `test_revisar_no_suma`.
  - En `sumas.test.ts`: `revisar no suma` (un PERDIDA de 300 mL con `revisar: true` deja `turno.ml === 0`) y
    `revisar no dibuja temperatura`.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q tens/pruebas/test_destino.py tens/pruebas/test_sumas.py`
  y `npx vitest run src/tens/core/sumas.test.ts` → FAIL.
- [ ] **Paso 3: implementar** `a_revisar` y el filtro en los dos `totales`.
- [ ] **Paso 4: correr.** `.venv/bin/pytest -q` y `npm run check` → PASS.
- [ ] **Paso 5: commit.** `git commit -am "tens: el paciente de un control lo decide el censo del servidor (R5)"`

### Tarea 7: la bitácora de la lectura con la persona real

**Decisión:** el cambio vale también para Kaptus kine. `_auditar_lectura` es una sola función que atiende a los dos.
Desde el 13-dic (`rce/logica/autoria.py`), las escrituras del celular ya se anotan con la persona y no como «pulse», y
dejar las lecturas como «pulse» solo para kine sería mantener dos reglas para la misma línea. El registro de accesos
(`movil/accesos.py`) ya guarda el correo de la sesión. Lo que cambia aquí es AUDIT_LOG.

**Files:**
- Modify: `servidor/movil/puerta.py` (las lecturas también corren dentro de `autoria.subiendo`),
  `servidor/rce/logica/kaptus_acciones.py::_auditar_lectura`
- Test: `servidor/movil/pruebas/test_bitacora_autor.py`, `servidor/rce/pruebas/test_logica_kaptus_acciones.py`

**Interfaces:**
- Produces: `_auditar_lectura` escribe `email = sube.correo` si `autoria.quien_sube().sesion`, o
  `autoria.DECLARADO + correo` si solo lo declara el teléfono, o `"pulse"` si no hay nadie (una llamada que no viene
  del celular). `firma="KAPTUS"` y `entidad="PULSE"` no cambian.

- [ ] **Paso 1: escribir las pruebas que fallan.** `test_historias_anota_la_sesion` (sesión TENS → la fila
  `KAPTUS_HISTORIAS` de AUDIT_LOG tiene `USUARIO_EMAIL == "tens.uno@inventado.test"`), `test_historias_declarado` y
  `test_sin_celular_sigue_pulse`.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q movil/pruebas/test_bitacora_autor.py` → FAIL.
- [ ] **Paso 3: implementar.** Antes de tocarlo, buscar consumidores de «pulse» con `grep -rn '"pulse"'
  servidor/rce servidor/coordinacion servidor/paridad` y nombrarlos en el PR. El revisor confirma que el espejo a
  Google y los reportes de Diego no filtran por ese texto.
- [ ] **Paso 4: correr.** `.venv/bin/pytest -q` → PASS.
- [ ] **Paso 5: commit.** `git commit -am "kaptus: la lectura del censo queda en AUDIT_LOG con la persona"`

**Cierre de etapa 2:** PR con checklist y revisión independiente. **Activación** (después del deploy, con OK de
Manuel en el chat, porque es un cambio de datos en producción): crear `Ajuste origenCenso=RCE` en la base `default`,
con respaldo previo. Hasta entonces el cron sigue con `CensoEnsayo`.

**Resuelta el 25-dic-2026 por código:** con `origenCenso=RCE` la entrada vieja responde `LLAVE` a todos
(`tens/servicio/procesar.py`) y `/app/tens/` lleva a `/app/`. No sacar `KAPTUS_LLAVE_HASH` del `.env`, como dice (a):
sin esa variable el servidor no arranca.

**Condición previa a la activación:** `origenCenso` es uno solo para las dos entradas. Al activarlo, la entrada
vieja `/app/tens/` (llave global y `tens.Persona`) empezaría a servir pids y camas reales a cuentas que no son de
Kaptus. Antes de activar, Manuel decide P02 y se cumple una de estas dos cosas: (a) la entrada vieja queda cerrada,
con `tens.Persona` desactivadas y la llave global retirada del `.env` (la carga Manuel), y se comprueba que `/tens/`
responde `LLAVE` o `SESION`; o (b) el código separa los orígenes, y `/tens/` sigue con el censo de ensayo mientras
`tensSincronizar` usa el del RCE. Esto último sería una tarea más de esta etapa, con su prueba.

---

## Etapa 3 · Catálogo de pérdidas y resumen para ALMA (R6, R9, R10)

### Tarea 8: `detalle` y las clases nuevas en el servidor

**Files:**
- Modify: `servidor/tens/models.py`, `servidor/tens/logica/registro.py`, `servidor/tens/servicio/sincronizar.py`
  (`_a_fila`, `_cabe`), `servidor/tens/formato.py` (`registro_a_json`)
- Create: `servidor/tens/migrations/0008_registro_detalle.py`
- Test: `servidor/tens/pruebas/test_registro.py`, `servidor/tens/pruebas/test_formato.py`

**Interfaces:**
- Produces: `Registro.detalle = CharField(max_length=60, null=True, blank=True)`. El campo `detalle` sale en
  `registro_a_json` (null si falta).
- Produces: en `normalizar`, `detalle = texto_corto(b.get("detalle"), 40)`. Con `clase == "OTRA"` y no anulado se
  exigen `detalle` y `ml` (si falta uno, `None`, o sea FORMATO). Con otra clase, un `detalle` no nulo también da
  `None`. Un `detalle` con `tens.logica.pertenencias.parece_rut(detalle)` verdadero da `None` (la misma regla que
  Pertenencias). Las clases viejas siguen aceptándose sin `detalle`, para que la app de `/app/tens/` siga andando
  mientras P02 está abierto.

- [ ] **Paso 1: escribir las pruebas que fallan.** `test_otra_exige_detalle`, `test_otra_exige_ml` (con `noMedida`
  y sin `ml` → None), `test_detalle_solo_con_otra`, `test_detalle_con_rut_se_rechaza`
  (`"drenaje 12.345.678-5"` → None), `test_detalle_se_recorta_a_40`, `test_vomito_viejo_se_lee` y
  `test_json_lleva_detalle`.
- [ ] **Paso 2: correrlas y ver que fallan.** `.venv/bin/pytest -q tens/pruebas/test_registro.py tens/pruebas/test_formato.py`
  → FAIL.
- [ ] **Paso 3: implementar** el campo, la migración (sin `RunPython`: agregar una columna no cambia la colación de
  la tabla) y la validación.
- [ ] **Paso 4: correr.** `.venv/bin/pytest -q` → PASS, y `makemigrations --check --dry-run` → sin cambios.
- [ ] **Paso 5: commit.** `git commit -am "tens: otra pérdida con detalle obligatorio (R6)"`

### Tarea 9: el catálogo en el teléfono

**Files:**
- Modify: `src/tens/core/tipos.ts`, `src/tens/core/validar.ts`, `src/tens/datos/api.ts` (`registroDesdeServidor`),
  `src/tens/ui/formato.ts`
- Test: `src/tens/core/validar.test.ts`, `src/tens/datos/api.test.ts`

**Interfaces:**
- Produces: `RegistroTens.detalle: string | null`. `CLASES_NUEVAS: readonly ClasePerdida[] = ["DIURESIS", "OTRA"]`
  (lo que ofrece la pantalla). `CLASES_PERDIDA` se queda con las seis, para leer y sumar. `MAX_DETALLE = 40`.
  `validar` devuelve `RECHAZO` con el motivo exacto «Escribe qué pérdida es» si `OTRA` viene sin detalle,
  «Anota la cantidad en mL» si viene sin `ml` y «No escribas datos del paciente» si `pareceRut(detalle)`.

- [ ] **Paso 1: escribir las pruebas que fallan** con esos tres motivos, más `registroDesdeServidor` con y sin
  `detalle` (si falta, queda `null`; si no es texto, devuelve `null` el registro). R7: `DIURESIS` y `OTRA` con
  `ml: 2500` dan `CONFIRMAR` con el aviso de `mlMax` (l. 71), y con `ml: 2000` dan `OK`.
- [ ] **Paso 2: correrlas y ver que fallan.** `npx vitest run src/tens/core/validar.test.ts src/tens/datos/api.test.ts`
  → FAIL.
- [ ] **Paso 3: implementar.**
- [ ] **Paso 4: correr.** `npm run check` → PASS.
- [ ] **Paso 5: commit.** `git commit -am "tens: diuresis y otra pérdida con nombre en el teléfono"`

### Tarea 10: el resumen para ALMA

**Files:**
- Create: `src/tens/core/resumen.ts` (y exportarlo en `src/tens/core/index.ts`)
- Modify: `src/tens/ui/Resumen.tsx` (pasa a dibujar `ResumenAlma`)
- Test: `src/tens/core/resumen.test.ts` (nuevo)

**Interfaces:**
- Produces: `resumenAlma(regs: readonly RegistroTens[], pert: readonly PertenenciaTens[], p: PacienteTens, ahora: Date,
  c: ConfigTens): ResumenAlma`, con `ResumenAlma = { actual: BloqueAlma; anterior: BloqueAlma }` y
  `BloqueAlma = { inicio: Date; fin: Date; temperaturas: {t: Date; tempC: number}[]; tMax: number | null;
  tMin: number | null; diuresis: {total: number; mediciones: {t: Date; ml: number}[]};
  otras: {nombre: string; total: number; mediciones: {t: Date; ml: number}[]}[];
  pertenencias: {vigente: string[]; cambiaronEnTurno: string[]} }`.
  Entran solo los `vigentes()` que no tengan `revisar`. En `otras`, el nombre de una `OTRA` es su `detalle`
  recortado; se agrupa sin distinguir mayúsculas ni espacios repetidos y se muestra la primera forma escrita. Las clases
  viejas usan `NOMBRE_CLASE`. Grupos en orden de primera medición.
- Produces: `textoAlma(b: BloqueAlma): string`, el texto para copiar, con las secciones en este orden y estos
  títulos: `Temperatura`, `Diuresis`, `Otras pérdidas`, `Pertenencias` (R9).

- [ ] **Paso 1: escribir las pruebas que fallan** con `reg()` y `PACIENTE` de `prueba-util.ts`:
  `test_orden_del_texto` (los cuatro títulos en ese orden), `test_max_min`, `test_diuresis_suma_turno`,
  `test_otras_agrupa_vomito_y_Vómito`, `test_vomito_viejo_va_a_otras`, `test_anulado_y_revisar_no_entran`,
  `test_turno_anterior_corta_a_las_8_y_20` y `test_pertenencia_cambiada_en_turno`.
- [ ] **Paso 2: correrlas y ver que fallan.** `npx vitest run src/tens/core/resumen.test.ts` → FAIL.
- [ ] **Paso 3: implementar** `resumen.ts` y cambiar `Resumen.tsx` para que use `resumenAlma`/`textoAlma` en vez de
  sus `Bloque` propios.
- [ ] **Paso 4: correr.** `npm run check` → PASS.
- [ ] **Paso 5: commit.** `git commit -am "tens: resumen para ALMA en el orden de ALMA (R9)"`

**Cierre de etapa 3:** PR con checklist y revisión independiente (cambia lo que acepta el servidor).

---

## Etapa 4 · Pantallas de TENS dentro de `/app/` (P04 recomendado, R2, R4, R14)

### Tarea 11: el rol TENS en el front

**Files:**
- Modify: `src/core/dotacion.ts`, `src/core/tipos.ts` (`Profesional["rol"]`), `src/app/store.ts`
  (`Sesion["rol"]`), `src/celular/pacientesRce.ts`
- Test: `src/core/dotacion.test.ts`

**Interfaces:**
- Produces: `"TENS"` en el tipo de rol. El mapeo de `src/core/dotacion.ts` l. 86 reconoce
  `r.trim().startsWith("TENS")` de forma explícita, **antes** del valor por defecto `KINE_CLINICO`. `indexar()`
  (l. 68-70) deja la **primera** fila de cada correo y no la última, igual que `dotacion.ficha` del servidor (R13). `soloLectura("TENS") === true`, `puedeRegistrar("TENS", …) ===
  false` y `etiquetaRol("TENS") === "TENS · controles y pertenencias"`.
- Produces: `vistaSegunRol(rol): "kine" | "medico" | "supervision" | "tens"` (pura, en `src/core/dotacion.ts`) y
  `reflejaRce(rol, django): boolean` (pura, en `pacientesRce.ts`), que vale `false` para TENS. Así la lectura de
  nombres nunca sube reflejos del RCE a la cola de kinesiología.

- [ ] **Paso 1: escribir las pruebas que fallan.** El texto de rol ` tens ` pasa a `TENS`. Con dos filas del mismo
  correo (TENS y después KINE_CLINICO), `buscarProfesional(correo).rol === "TENS"`, y al revés da `KINE_CLINICO`. Un rol desconocido sigue
  como `KINE_CLINICO`, como hoy, y queda anotado en el PR. Más `vistaSegunRol("TENS") === "tens"` y
  `reflejaRce("TENS", true) === false`.
- [ ] **Paso 2: correrlas y ver que fallan.** `npx vitest run src/core/dotacion.test.ts` → FAIL.
- [ ] **Paso 3: implementar.**
- [ ] **Paso 4: correr.** `npm run check` → PASS.
- [ ] **Paso 5: commit.** `git commit -am "app: el rol TENS en la dotación del teléfono"`

### Tarea 12: el adaptador de `ApiTens` por la puerta del celular, nombres por pid y cola por persona (R4, R11, R14)

**Files:**
- Create: `src/tens/datos/apiMovil.ts`, `src/tens/datos/nombres.ts`
- Modify: `src/tens/datos/db.ts` (versión nueva de Dexie: `cola` con `correo`), `src/tens/datos/sync.ts`
- Test: `src/tens/datos/apiMovil.test.ts`, `src/tens/datos/nombres.test.ts`, `src/tens/datos/sync.test.ts`

**Interfaces:**
- Produces: `crearApiTensMovil(llamar: (cuerpo: Record<string, unknown>) => Promise<unknown>): ApiTens`. Solo
  implementa `sincronizar`, que manda `{accion: "tensSincronizar", sesion, registros, desde, pertenencias}`; `entrar`,
  `activar` y `salir` devuelven `{ok: false, error: "ACCION"}`. Traduce `SESION_INVALIDA` a `"SESION"` y `SOLO_TENS`
  a `"SOLO_LECTURA"`. `llamar` es el transporte que ya usa la app para `/movil/exec`, con la llave.
- Produces: `nombresPorPid(resp: unknown): Map<string, string>`. Une `pacientes[]` (cama → nombre) con el `censo[]`
  **de la misma respuesta** (cama → pid). Una cama sin pid en ese censo no da nombre. El resultado se guarda solo en
  un store de zustand sin persistencia. Sin nombre, la pantalla muestra `Sin nombre · cama N`.
- Produces: `EntradaColaTens.correo: string`. `anotar` lo llena con el correo de la sesión. En
  `OpcionesSincronizador`, `correoActual?: () => string | null`: el sincronizador sube solo las entradas de ese
  correo. Con `SESION` o sin token no borra nada y deja todo pendiente. La entrada vuelve a subir con su
  `horaControl` original.

- [ ] **Paso 1: escribir las pruebas que fallan.**
  - `apiMovil.test.ts`: el cuerpo enviado lleva `accion: "tensSincronizar"` y no lleva `autor`. Los errores se
    traducen.
  - `nombres.test.ts`: `test_une_por_pid_de_la_misma_respuesta`; `test_cama_sin_pid_no_da_nombre`;
    `test_pantalla_vieja` (una respuesta donde la cama 4 cambió de pid asigna el nombre al pid nuevo y no al viejo).
  - `sync.test.ts`: `test_sesion_vencida_no_pierde` (con `SESION`, la entrada sigue `pendiente`; con un token nuevo
    del mismo correo sube con la misma `horaControl`); `test_otra_persona_no_sube_lo_ajeno` (con `correoActual` de
    otra TENS, la entrada no viaja); `test_ni_nombre_en_dexie` (después de `nombresPorPid` y de `anotar`, ningún
    valor de `db.tables` contiene «Inventado Uno»).
- [ ] **Paso 2: correrlas y ver que fallan.** `npx vitest run src/tens/datos` → FAIL.
- [ ] **Paso 3: implementar.** La migración de Dexie le pone `correo: ""` a las entradas viejas. Esas entradas son
  de la entrada vieja de `/app/tens/`, que comparte origen y base local: el adaptador nuevo nunca las sube
  (`test_entrada_vieja_no_sube`).
- [ ] **Paso 4: correr.** `npm run check` → PASS.
- [ ] **Paso 5: commit.** `git commit -am "tens: datos por la puerta del celular, nombres solo en memoria y cola por persona"`

### Tarea 13: la vista de TENS en `/app/`

**Files:**
- Create: `src/tens/VistaTens.tsx` (arma `BaseTens`, `SincronizadorTens` con `crearApiTensMovil`, los nombres y las
  pantallas `Camas`, `Paciente`, `Anotar`, `Resumen` y `Pertenencias` de `src/tens/ui/`)
- Modify: `src/app/App.tsx` (rama `vistaSegunRol(sesion.rol) === "tens"`, con `lazy`, antes de `<Celular />`),
  `src/tens/ui/Anotar.tsx` (ofrece `CLASES_NUEVAS`; con `OTRA`, un campo «¿Qué pérdida es?» de hasta 40 caracteres),
  `src/tens/ui/Paciente.tsx` (la diuresis del turno siempre a la vista, R6)

**Interfaces:**
- Consumes: Tareas 9 a 12.
- Produces: el TENS no ve `Celular`, `VistaMedico` ni `Supervision`. La capa «Vuelve a entrar» (`volverAEntrar`) se
  dibuja **encima** de `VistaTens` sin desmontarla, así que lo que está a medio escribir sigue en pantalla (R14).

- [ ] **Paso 1: escribir la prueba de punta a punta que falla.** Crear `e2e/tens-django.cjs`, copiando cómo
  `e2e/kine-django.cjs` levanta Django en ensayo y siembra la dotación, y sumarla a `e2e:django` en `package.json`.
  Con una fila TENS inventada, `CAMAS_ESTADO` inventada, `origenCenso=RCE` y `KAPTUS_NOMBRES_CELULAR=TRUE`, comprueba:
  - R4: la lista muestra «Cama 1 · Paciente Inventado Uno», y con el interruptor en `FALSE`, «Sin nombre · cama 1»;
  - R2: no aparece ningún botón de kinesiología;
  - R6: «Diuresis» está a la vista, y «Otra pérdida» sin nombre muestra «Escribe qué pérdida es» y no se guarda.

  `node e2e/tens-django.cjs` → FAIL (todavía no existe la vista). El repo no tiene pruebas de componentes: la lógica
  ya quedó probada en las Tareas 9 a 12.
- [ ] **Paso 2: implementar** y volver a correr `npm run check && npm run build && node e2e/tens-django.cjs` → PASS.
- [ ] **Paso 3: verificar en el navegador**, con `servidor` en modo ensayo (`kaptus.settings_ensayo`), una fila TENS
  inventada en `MOVIL_USUARIOS`, `CAMAS_ESTADO` inventada y `origenCenso=RCE`. Hay que ver lo
  que el e2e no cubre:
  - «Diuresis 350 mL» se guarda y sube;
  - el resumen sigue el orden temperatura → diuresis → otras → pertenencias;
  - con la sesión vencida a mano (borrar `movil.Sesion`), el formulario abierto sigue con lo escrito y el control
    sube al volver a entrar.

  Cada ítem va al PR con su captura o su salida de red.
- [ ] **Paso 4: commit.** `git commit -am "app: el TENS ve sus pantallas dentro de Kaptus (P04)"`

**Cierre de etapa 4:** PR con checklist. El ítem «en un teléfono real» va en `## Solo en dispositivo real`.

---

## No incluido y por qué

- **Temperatura en el RCE del PC (O6, R12, P05):** la pantalla de la ficha es de Diego y no está acordada. Los datos
  quedan listos: `tens.Registro` por `pid`, con los anulados y los corregidos resueltos por `vigentes`.
- **Hora de turno del RCE a 08:00/20:00 (R8, P11):** es un cambio de datos en producción y necesita el OK de Manuel,
  respaldo y aviso al equipo. Mientras no se haga, la sesión del celular de un TENS vence a las 09:00/21:00
  (`fechas.fin_del_turno`) y no a las 08:00/20:00. La Tarea 12 evita que eso mezcle autores.
- **Retiro de `/app/tens/`, la llave global y `tens.Persona` (P02):** está sin decidir. Este plan no los toca, y
  `/tens/` sigue aceptando las clases viejas.
- **Balance hídrico (P06):** NO1. Los controles quedan guardados con la hora, el paciente, los mL y el detalle.
- **Límites definitivos (P10):** se usan los del 7-dic, que ya están en `CONFIG_POR_DEFECTO` (34–41 °C, 2000 mL).
- **Quién resuelve los controles «para revisar» (P09):** este plan solo los marca y los deja fuera de las sumas. Falta
  la lista de Coordinación.
- **Atajos de «otras pérdidas» frecuentes (P07):** se escriben a mano.
- **Alta de los TENS reales en la dotación (P03):** es un cambio de datos. Va después de que la etapa 1 esté en
  producción, nunca antes.
