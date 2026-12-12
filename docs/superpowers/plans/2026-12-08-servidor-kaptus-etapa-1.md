# Servidor Kaptus · Etapa 1 (Django con el contrato de TENS, en local) — plan de implementación

> **Cambio de destino (11-dic-2026, decisión de Manuel):** el servidor Django (Kaptus y todo el RCE) se despliega en
> la cuenta DirectAdmin nueva **`kaptus`** (dirección `kaptus.kaironda.com`, subdominio prestado de Kaironda desde el 11-dic-2026; alias SSH `kaptus-hosting`, `/home/kaptus`,
> mismo servidor `da006.servidoresph.com`, Python 3.13). Lo que este documento cuenta como comprobado en la cuenta
> FICLI (alias de SSH viejo, `kaptus.ficli.nexsecure.cl`) queda como registro de lo que se vio ese día; los pasos y
> nombres que siguen vigentes están en `servidor/despliegue/GUION.md` («Valores del host nuevo»).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Meta:** un servidor Django que corre en local y contesta igual que el servicio actual de Kaptus TENS
(`backend/tens-apps-script/Logica.gs`), de modo que la app de TENS funcione contra él sin cambios.

**Arquitectura:** un proyecto Django en `servidor/` con una sola app, `tens`. Las reglas puras (turnos,
vigencia, sumas, validación) van en `tens/logica/` sin base de datos; lo que toca la base va en
`tens/servicio/`; una sola vista recibe el `POST`. La paridad se prueba de tres formas: los casos de
`src/tens/servicio/logica.test.ts` portados a Python, un comparador que manda las mismas peticiones al
servidor de ensayo actual y a Django, y la prueba de punta a punta existente apuntada a Django.

**Stack:** Python 3.12 o superior en `servidor/.venv` · Django 5.2 LTS · pytest + pytest-django · SQLite para
desarrollo y pruebas · Node 22 (ya en el repo) para el comparador y la prueba de punta a punta.

**Diseño:** `docs/superpowers/specs/2026-12-08-servidor-kaptus-django-design.md` (leerlo antes de empezar).

**Fuente de verdad del contrato:** `backend/tens-apps-script/Logica.gs` y `Codigo.gs`. Cada tarea nombra las
funciones que porta; quien implementa las lee ahí. Si este plan y `Logica.gs` discrepan en algo que no esté
en «Diferencias deliberadas», manda `Logica.gs`.

## Condiciones globales

- Rama `feature/servidor-kaptus-etapa-1` creada desde `develop` del fork (`origin`), con `git pull` antes.
  Nunca se trabaja ni se pushea sobre `main`. PR hacia `develop` con checklist de cómo probarlo.
- Todo el código nuevo vive en `servidor/`, salvo `scripts/tens-paridad.cjs`, el cambio en `e2e/tens.cjs`,
  `package.json`, `.gitignore` y el workflow nuevo. **No se modifica** `src/`, ni `backend/tens-apps-script/`.
- Python siempre en `servidor/.venv`. Dependencias fijadas en `servidor/requirements.txt`
  (`Django>=5.2.8,<5.3`) y `servidor/requirements-dev.txt` (`pytest`, `pytest-django`). Sin Django REST
  Framework. Si Django 5.2 no instala o falla en el Python del Mac (3.14), crear el venv con 3.12 o 3.13 y
  anotarlo en el LEEME; no subir de versión mayor de Django sin avisar.
- Nombres de código en español, como el resto del repo. Mensajes de commit en español, terminados con la
  línea `Co-Authored-By` de la sesión.
- Secretos solo por variables de entorno leídas en `servidor/kaptus/settings.py`; nunca en el repo.
  `servidor/.env.example` lista los nombres sin valores reales.
- Ninguna respuesta, tabla ni registro de auditoría contiene nombre, RUT, edad exacta ni diagnóstico de un
  paciente; ni un PIN, un código de activación, un token de sesión o la llave en claro.
- Todas las horas se guardan en UTC con precisión de milisegundos y salen como las da
  `Date.prototype.toISOString()`: `2026-12-10T12:00:00.000Z`.
- «Hora local» para turnos y día de balance es `America/Santiago` (ajuste `KAPTUS_ZONA`).
- El workflow nuevo lleva `concurrency` con `cancel-in-progress: true`, `timeout-minutes` y solo corre con
  cambios en `servidor/**`, `scripts/tens-paridad.cjs` o el propio workflow.
- Datos de ensayo únicamente. No hay ningún dato real en esta etapa.

## Diferencias deliberadas con `Logica.gs`

1. **Paciente desconocido:** un registro bien formado cuyo `pid` no está en el censo se **acepta** con
   `revisar = true` (en `Logica.gs` se rechaza con `PACIENTE`). Diseño §6.2.
2. **Dos horas por registro:** `recibido_en` (hora de primera recepción; es la que viaja en `recibidoEn`) y
   `cursor_en` (hora en que **este** servidor lo guardó; ordena la bajada y sale en `hasta`). En esta etapa
   valen lo mismo. Diseño §6.2.
3. **PIN:** se guarda con `django.contrib.auth.hashers.make_password(pin + PIMIENTA)`, no con sha256 y sal.
4. **Archivo:** en vez de una hoja aparte, el registro lleva `archivado_en`; un archivado no participa en
   vigencia, sumas ni novedades, y reenviar su `id` responde «aceptado» sin duplicar.
5. **Hora sin zona:** `horaControl` (o `ingreso` del censo) sin `Z` ni desfase se rechaza por formato.
   `Date.parse` la tomaría como hora local del servidor.

## Fuera de esta etapa

Pantalla de coordinación, roles aplicados y límite de intentos por tiempo (etapa 2); publicación en
DirectAdmin y respaldos (etapa 2); segundo servidor, intercambio y lista de direcciones en la app (etapa 3);
Docker y copia de la UCI (etapa 4; Docker no está instalado en el Mac de desarrollo); puente del censo real
(etapa 5). En esta etapa coordinación opera por comandos de `manage.py`.

## Foco de revisión

Cinco condiciones que el diseño implica y que una persona se va a encontrar. Cada una tiene su prueba en la
tarea dueña.

1. **Dos teléfonos sincronizan al mismo tiempo o el reloj del servidor retrocede:** ningún registro puede
   quedar con `cursor_en` menor o igual al de uno ya entregado, o un teléfono no lo bajaría nunca. → Tarea 6.
2. **Números en el JSON:** `cama: 1` debe salir `1` y no `1.0`; `tempC` con un decimal; `ml` entero. La app
   descarta lo que no calza con su forma. → Tarea 3.
3. **Cuerpo roto:** texto que no es JSON, un arreglo, `null`, o más de 5 MB responde `200 {ok:false,
   error:"FORMATO"}`; un error interno responde `INTERNO` sin traza ni detalle. → Tarea 7.
4. **Fecha mal formada o sin zona** en `horaControl` → el registro va a `rechazados` con `FORMATO`; el resto
   del lote se procesa. → Tarea 2 y Tarea 6.
5. **Reenvío de un registro ya archivado** → `aceptados`, una sola fila. → Tarea 6.

---

## Estructura de archivos

```
servidor/
  manage.py
  requirements.txt · requirements-dev.txt · pytest.ini · .env.example · LEEME.md
  kaptus/            settings.py · urls.py · wsgi.py
  tens/
    models.py        tablas (Tarea 3)
    formato.py       iso(), leer_iso(), numero_json(), fila de registro/paciente → JSON
    reloj.py         ahora() con desfase de ensayo
    logica/          tiempo.py · vigentes.py · sumas.py · registro.py · censo.py   (puro, sin ORM)
    servicio/        config.py · acceso.py · censo.py · sincronizar.py · archivo.py · coordinacion.py
    vistas.py        punto único POST, salud, permisos de origen
    ensayo.py        rutas /_ensayo/* (solo con KAPTUS_ENSAYO=1)
    management/commands/   tens_codigo · tens_desbloquear · tens_desactivar · tens_refrescar_censo ·
                           tens_archivar · tens_ensayo
    pruebas/         test_*.py
  paridad/escenarios/*.json
scripts/tens-paridad.cjs
.github/workflows/servidor.yml
```

---

### Tarea 1: Esqueleto, salud y CI

**Archivos:** crear `servidor/manage.py`, `servidor/kaptus/{__init__,settings,urls,wsgi}.py`,
`servidor/tens/{__init__,apps,vistas}.py`, `servidor/tens/pruebas/{__init__,test_salud}.py`,
`servidor/{requirements.txt,requirements-dev.txt,pytest.ini,.env.example,LEEME.md}`,
`.github/workflows/servidor.yml`; modificar `.gitignore` (agregar `servidor/.venv/`, `*.sqlite3`,
`__pycache__/`).

**Interfaces — produce:** ajustes en `settings`: `KAPTUS_LLAVE_HASH: str`, `KAPTUS_PIMIENTA: str`,
`KAPTUS_ZONA: str = "America/Santiago"`, `KAPTUS_ORIGENES: list[str]` (orígenes permitidos; `["*"]` solo en
ensayo), `KAPTUS_ENSAYO: bool`, `SECRET_KEY`, `DEBUG` (de `DEBUG=true` en el entorno), `DATABASES` desde
`DATABASE_URL` o SQLite `servidor/db.sqlite3` por defecto. `USE_TZ = True`, `TIME_ZONE = "UTC"`.
Con `DEBUG` apagado y sin `SECRET_KEY`, `KAPTUS_LLAVE_HASH` o `KAPTUS_PIMIENTA`, el arranque falla con un
mensaje que nombra la variable que falta.

- [ ] **Paso 1: prueba que falla** — `test_salud.py`:

```python
def test_salud_responde_ok(client):
    r = client.get("/salud")
    assert r.status_code == 200
    assert r.json() == {"ok": True}

def test_sin_secretos_y_sin_debug_no_arranca(settings_sin_secretos):
    # importar settings con DEBUG apagado y KAPTUS_PIMIENTA vacía
    # → django.core.exceptions.ImproperlyConfigured cuyo mensaje contiene "KAPTUS_PIMIENTA"
```

- [ ] **Paso 2:** `cd servidor && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest -q` → FALLA (no existe la ruta).
- [ ] **Paso 3:** crear el proyecto y la vista `salud(request) -> JsonResponse` en `tens/vistas.py`, ruta `/salud`.
- [ ] **Paso 4:** `.venv/bin/pytest -q` → pasa.
- [ ] **Paso 5:** `servidor.yml`: en `pull_request` y `push` (ramas distintas de `main`) con `paths` de las
  condiciones globales; `ubuntu-latest`, Python 3.12, `timeout-minutes: 10`, pasos `pip install` y `pytest -q`.
- [ ] **Paso 6:** commit «Servidor Kaptus: esqueleto Django, salud y CI».

### Tarea 2: Reglas puras

Porta de `Logica.gs`: `tensConfigPorDefecto`, `tensClases`, `tensRangosEdad`, `tensRangoEdad`, `tensALas`,
`tensTurno`, `tensDiaBalance`, `tensMasNuevo`, `tensIndice`, `tensResolver`, `tensVigentes`,
`tensCadenaAnulada`, `tensSumaVacia`, `tensAcumular`, `tensTotales`, `tensTextoCorto`,
`tensNormalizarRegistro`, `tensPacienteDesdeFila`.

**Archivos:** crear `servidor/tens/formato.py`, `servidor/tens/logica/{__init__,tiempo,vigentes,sumas,registro,censo}.py`,
`servidor/tens/pruebas/{test_formato,test_tiempo,test_vigentes,test_sumas,test_registro,test_censo_puro}.py`.

**Interfaces — produce.** Los registros y pacientes circulan en esta capa como `dict` con **las mismas
claves del contrato** (`horaControl`, `recibidoEn`, `rangoEdad`…), con horas como texto ISO:

- `formato.iso(dt: datetime) -> str` · `formato.leer_iso(texto: object) -> datetime | None` (None si no es
  texto, no es fecha o no trae zona) · `formato.numero_json(n: float | int) -> int | float` (entero si es
  entero).
- `tiempo.CONFIG_POR_DEFECTO: dict` = `{horaDia: 8, horaNoche: 20, tempMin: 34, tempMax: 41, mlMax: 2000,
  minutosDoble: 30, minutosReloj: 5, horasAtras: 24}` · `tiempo.turno(f: datetime, c: dict, zona: str) ->
  {"tipo": "DIA"|"NOCHE", "inicio": datetime, "fin": datetime}` · `tiempo.dia_balance(f, c, zona) ->
  {"inicio", "fin"}`.
- `vigentes.indice(regs: list[dict]) -> Indice` (con `por_id`, `hijos`, `raices`) ·
  `vigentes.resolver(raiz: dict, hijos: dict) -> dict` · `vigentes.vigentes(regs) -> list[dict]` ·
  `vigentes.cadena_anulada(ix: Indice, id: str) -> bool`.
- `sumas.CLASES = ["DIURESIS","VOMITO","DEPOSICION","DRENAJE","SNG","OTRA"]` ·
  `sumas.totales(registros: list[dict], paciente: dict, ahora: datetime, config: dict, zona: str) -> dict`
  con la forma `{"turno": S, "dia": S, "ingreso": S}`, `S = {"ml": int, "porClase": {...}, "sinMedir": {...}}`.
- `registro.normalizar(b: object) -> dict | None`.
- `censo.RANGOS_EDAD` (17 textos, con raya `–` como en `Logica.gs`) · `censo.rango_edad(edad) -> str` ·
  `censo.paciente_desde_fila(f: object, visto_en: str) -> dict | None`.

- [ ] **Paso 1: pruebas que fallan.** Portar los casos de `src/tens/core/{tiempo,vigentes,sumas,validar,censo}.test.ts`
  que aplican al servidor, más estos, con sus valores:

```python
def test_iso_tiene_milisegundos_y_z():
    assert iso(datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)) == "2026-12-10T12:00:00.000Z"

def test_leer_iso_rechaza_sin_zona_y_basura():
    assert leer_iso("2026-12-10T12:00:00") is None
    assert leer_iso("ayer") is None and leer_iso(5) is None
    assert leer_iso("2026-12-10T09:00:00-03:00") == datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

def test_turno_en_hora_de_chile():
    # 10-dic-2026 07:59 Chile (10:59Z) → NOCHE desde 9-dic 20:00 hasta 10-dic 08:00 local
    # 10-dic-2026 08:00 Chile (11:00Z) → DIA hasta 20:00 local

def test_mas_nuevo_empate_gana_id_mayor(): ...
def test_cadena_con_ciclo_no_se_cuelga(): ...          # a corrige b, b corrige a
def test_normalizar_redondea_temp_a_un_decimal():       # 36.55 → 36.6 (misma regla que Math.round(x*10)/10)
def test_normalizar_perdida_sin_ml_ni_no_medida_es_none(): ...
def test_normalizar_anulacion_sin_corrige_es_none(): ...
def test_normalizar_hora_sin_zona_es_none(): ...        # Foco 4
def test_rango_edad(): assert rango_edad(67) == "65–69" and rango_edad(130) == "80 y más" and rango_edad(-1) == ""
def test_totales_igual_que_el_nucleo():                 # los 12 registros de «tensTotales = totales del núcleo» en logica.test.ts
```

- [ ] **Paso 2:** `.venv/bin/pytest tens/pruebas -q` → FALLA.
- [ ] **Paso 3:** implementar los seis módulos. El redondeo de `tempC` usa `math.floor(x * 10 + 0.5) / 10`
  (el `round` de Python redondea al par y no coincide con JS).
- [ ] **Paso 4:** `.venv/bin/pytest tens/pruebas -q` → pasa.
- [ ] **Paso 5:** commit «Servidor Kaptus: reglas puras de turnos, vigencia, sumas y validación».

### Tarea 3: Tablas y forma de salida

**Archivos:** crear `servidor/tens/models.py`, migración inicial, `servidor/tens/servicio/{__init__,config}.py`,
`servidor/tens/pruebas/{test_modelos,test_config}.py`; ampliar `formato.py`.

**Interfaces — produce:**

- Modelos: `Registro(id: str pk ≤64, pid, cama: float, tipo, hora_control, temp_c: float|None, clase,
  ml: int|None, no_medida, obs, autor, corrige: str|None, anulado: bool, motivo, recibido_en, cursor_en
  (índice), revisar: bool, archivado_en|None)` · `Paciente(pid pk, cama, ingreso, sexo, rango_edad, ocupando,
  visto_en)` · `CensoEnsayo(pid, cama, ingreso, sexo, edad)` · `Persona(correo único en minúsculas, nombre,
  turno, rol = "TENS", estado = "ACTIVA", pin: str = "", fallos: int = 0, bloqueada: bool, codigo_huella: str = "")` ·
  `Sesion(huella única, persona FK, abierta, vence, equipo, cerrada|None)` · `Ajuste(clave pk, valor)` ·
  `Auditoria(en, quien, accion, detalle)` · `Candado(id = 1)`.
- `formato.registro_a_json(r: Registro) -> dict` con exactamente las 16 claves de `tensColumnas().REGISTROS`,
  en ese orden · `formato.paciente_a_json(p: Paciente) -> dict` con las 7 claves de `tensPacienteVisible`.
- `servicio.config.leer() -> {"config": dict, "escritura": bool, "origenCenso": str}` (porta `tensLeerConfig`)
  · `servicio.config.prop(clave) -> str | None` · `servicio.config.poner_prop(clave, valor)` (guardan en
  `Ajuste` con prefijo `prop:`) · `servicio.config.auditar(ahora, quien, accion, detalle)`.

- [ ] **Paso 1: pruebas que fallan:**

```python
def test_registro_a_json_claves_y_numeros(db):
    r = Registro.objects.create(id="r1", pid="pid-01", cama=1.0, tipo="TEMPERATURA", temp_c=36.5, ...)
    j = registro_a_json(r)
    assert list(j) == ["id","pid","cama","tipo","horaControl","tempC","clase","ml","noMedida","obs",
                       "autor","corrige","anulado","motivo","recibidoEn","revisar"]
    assert json.dumps(j["cama"]) == "1" and j["tempC"] == 36.5        # Foco 2
    assert j["recibidoEn"].endswith("Z") and len(j["recibidoEn"]) == 24

def test_paciente_a_json_no_lleva_campos_extra(db): ...   # solo pid,cama,ingreso,sexo,rangoEdad,ocupando,vistoEn
def test_config_por_defecto_y_escritura(db):
    assert leer() == {"config": CONFIG_POR_DEFECTO, "escritura": True, "origenCenso": "ENSAYO"}
    Ajuste.objects.create(clave="escritura", valor="no"); assert leer()["escritura"] is False
    Ajuste.objects.create(clave="mlMax", valor="abc");   assert leer()["config"]["mlMax"] == 2000
```

- [ ] **Paso 2–4:** correr (falla), implementar modelos + `makemigrations`, correr (pasa).
- [ ] **Paso 5:** commit «Servidor Kaptus: tablas y forma de salida del contrato».

### Tarea 4: Ingreso, sesiones y coordinación

Porta: `tensNormalizarCorreo`, `tensBuscarPersona`, `tensHuellaCodigo`, `tensCerrarSesiones`, `tensFallo`,
`tensLlaveValida`, `tensAbrirSesion`, `tensEntrar`, `tensActivar`, `tensSesionVigente`, `tensSalir`,
`tensCodigoActivacion`, `tensDesbloquear`, `tensDesactivar`.

**Archivos:** crear `servidor/tens/servicio/{acceso,coordinacion}.py`, `servidor/tens/reloj.py`,
`servidor/tens/pruebas/{conftest,test_acceso,test_coordinacion}.py`.

**Interfaces — produce:**

- `reloj.ahora() -> datetime` (UTC, truncado a milisegundos; suma el desfase de ensayo si lo hay) ·
  `reloj.fijar(iso: str | None)`.
- `acceso.llave_valida(cuerpo: dict) -> bool` (sha256 de `cuerpo["llave"]` contra `KAPTUS_LLAVE_HASH`,
  comparación en tiempo constante) · `acceso.entrar(cuerpo, ahora) -> dict` · `acceso.activar(cuerpo, ahora)
  -> dict` · `acceso.salir(cuerpo, ahora) -> dict` · `acceso.sesion_vigente(token: object, ahora) ->
  Persona | None`.
- `coordinacion.codigo_activacion(correo, ahora) -> str | None` (8 hex en mayúsculas) ·
  `coordinacion.desbloquear(correo, ahora) -> bool` · `coordinacion.desactivar(correo, ahora) -> bool`.
- `conftest.py`: fixtures `llave` (pone `KAPTUS_LLAVE_HASH` para `"ensayo"`), `persona_activa(correo, pin="1234")`,
  `censo_de_seis` (pid-01…pid-06 como el servidor de ensayo), `pedir(cuerpo, ahora=AHORA) -> dict`,
  `sesion_tens1 -> str` (token de `tens1@ensayo.cl` ya dentro), `registro(**parcial) -> dict` (los mismos
  valores por defecto que `registro()` de `logica.test.ts`) y
  `sincronizar_con(sesion, registros, ahora=AHORA, desde="") -> dict` (las tres las usa la Tarea 6).

Valores fijos: sesión vence a las **13 horas**; token de 64 hex, se guarda solo su sha256; 5 fallos seguidos
(de PIN o de código) bloquean, cierran las sesiones de la persona y auditan `bloqueo`; el PIN tiene de 4 a 8
dígitos; correo inexistente responde `PIN`; se purgan sesiones vencidas hace más de 24 h; respuesta de
`entrar`/`activar`: `{ok, sesion, vence, persona: {nombre, rol}, config, servidorEn}`.

- [ ] **Paso 1: pruebas que fallan.** Portar uno a uno, con el mismo nombre, los 9 casos del bloque
  «entrar y activar» de `logica.test.ts`, más:

```python
def test_pin_no_queda_en_claro_en_ninguna_tabla(db, persona_activa): ...   # "1234" no aparece en Persona, Sesion ni Auditoria
def test_token_no_se_guarda(db):  ...                                       # Sesion.huella != token y len == 64
def test_codigo_es_de_un_uso_y_8_hex_mayusculas(db): ...
def test_desbloquear_pone_fallos_en_cero(db): ...
```

- [ ] **Paso 2–4:** correr (falla), implementar, correr (pasa).
- [ ] **Paso 5:** commit «Servidor Kaptus: ingreso con PIN, sesiones, bloqueo y coordinación».

### Tarea 5: Censo y archivo

Porta: `tensRefrescarCenso`, `tensPacienteVisible`, `tensArchivar`.

**Archivos:** crear `servidor/tens/servicio/{censo,archivo}.py`, `servidor/tens/pruebas/{test_censo,test_archivo}.py`.

**Interfaces — produce:** `censo.refrescar(ahora, filas_origen: object) -> dict` (`{ok: True, ocupadas: n}` o
`{ok: False, error: "FORMATO_CENSO"}`; si falla no toca la copia; pone la prop `CENSO_EN`) ·
`censo.filas_de_ensayo() -> list[dict]` (lee `CensoEnsayo`) · `censo.visibles(ahora) -> list[dict]` (ocupan
cama o `visto_en` hace menos de 7 días, ordenados por cama) · `archivo.archivar(ahora) -> dict` (marca
`archivado_en` en los registros de pacientes fuera del censo hace más de 7 días; audita `archivar`).

- [ ] **Paso 1: pruebas que fallan.** Portar los casos «censo con forma inesperada → no se toca la copia» y
  «tensArchivar mueve solo registros de pacientes fuera del censo hace más de 7 días», más:

```python
def test_paciente_que_desaparece_queda_ocupando_false_y_conserva_visto_en(db): ...
def test_pid_repetido_en_el_origen_rechaza_todo_el_censo(db): ...
def test_edad_exacta_no_se_guarda(db): ...        # Paciente no tiene campo edad; rango_edad == "65–69" para 67
```

- [ ] **Paso 2–4:** correr (falla), implementar, correr (pasa).
- [ ] **Paso 5:** commit «Servidor Kaptus: copia del censo y archivo».

### Tarea 6: Sincronizar

Porta `tensSincronizar` con las diferencias deliberadas 1, 2, 4 y 5.

**Archivos:** crear `servidor/tens/servicio/sincronizar.py`, `servidor/tens/pruebas/test_sincronizar.py`.

**Interfaces — consume:** `acceso.sesion_vigente`, `config.leer`, `censo.visibles`, `registro.normalizar`,
`vigentes.*`, `sumas.totales`, `formato.*`. **Produce:** `sincronizar.sincronizar(cuerpo: dict, ahora:
datetime) -> dict` con `{ok, aceptados, rechazados, novedades, hasta, pacientes, censoEn, totales, config,
servidorEn}` · `sincronizar.siguiente_cursor(ahora) -> datetime`.

Reglas que el código debe cumplir además de las de `Logica.gs`:

- Toda la parte que escribe corre dentro de `transaction.atomic()` tomando primero
  `Candado.objects.select_for_update().get(pk=1)`. Si la base no entrega el candado (tiempo agotado), la
  respuesta es `{ok: False, error: "OCUPADO_REINTENTAR"}`.
- `siguiente_cursor(ahora)` = el mayor entre `ahora` y (último `cursor_en` guardado + 1 ms). Todos los
  registros nuevos de una misma petición comparten ese valor en `cursor_en` y en `recibido_en`.
- Novedades: `cursor_en > desde`, orden `(cursor_en, id)`, tope 500 sin partir un mismo instante (misma regla
  de recorte que `Logica.gs`); `hasta` = `cursor_en` del último enviado, o `desde` si no hay, o `null`.
  `desde` que no sea una fecha válida se trata como vacío.
- Paciente desconocido: se acepta con `revisar = True`. Paciente conocido: `revisar` = no ocupa cama y
  `horaControl > vistoEn`.
- Motivos de rechazo que quedan: `FORMATO`, `CORRIGE`, `ANULADO`. `rechazados[].id` se recorta a 64.
- Los archivados no entran en índice de vigencia, sumas ni novedades; su `id` reenviado va a `aceptados`.

- [ ] **Paso 1: pruebas que fallan.** Portar con el mismo nombre los 14 casos del bloque «sincronizar» de
  `logica.test.ts`, cambiando solo el de paciente desconocido, más el foco:

```python
def test_paciente_desconocido_se_acepta_con_revisar(db, sesion_tens1):
    r = sincronizar_con(sesion_tens1, [registro(id="x1", pid="pid-99")])
    assert r["aceptados"] == ["x1"] and r["rechazados"] == []
    assert Registro.objects.get(id="x1").revisar is True

def test_cursor_no_retrocede_si_el_reloj_retrocede(db, sesion_tens1):          # Foco 1
    a = sincronizar_con(sesion_tens1, [registro(id="a")], ahora=T)
    b = sincronizar_con(sesion_tens1, [registro(id="b")], ahora=T - timedelta(seconds=5))
    assert b["hasta"] > a["hasta"]
    assert [n["id"] for n in sincronizar_con(sesion_tens1, [], desde=a["hasta"])["novedades"]] == ["b"]

def test_lote_con_una_fecha_sin_zona_rechaza_solo_ese(db, sesion_tens1):        # Foco 4
    r = sincronizar_con(sesion_tens1, [registro(id="ok"), registro(id="mal", horaControl="2026-12-10T10:00:00")])
    assert r["aceptados"] == ["ok"] and r["rechazados"] == [{"id": "mal", "motivo": "FORMATO"}]

def test_reenvio_de_un_archivado_es_aceptado_sin_duplicar(db, sesion_tens1): ...  # Foco 5
def test_desde_invalido_se_trata_como_vacio(db, sesion_tens1): ...
```

- [ ] **Paso 2–4:** correr (falla), implementar, correr (pasa).
- [ ] **Paso 5:** commit «Servidor Kaptus: sincronizar con cursor propio y candado».

### Tarea 7: Punto de entrada HTTP y comandos de coordinación

Porta `tensProcesar` y el `doPost` de `Codigo.gs`.

**Archivos:** modificar `servidor/tens/vistas.py`, `servidor/kaptus/urls.py`; crear los comandos
`tens_codigo`, `tens_desbloquear`, `tens_desactivar`, `tens_refrescar_censo`, `tens_archivar` en
`servidor/tens/management/commands/`; `servidor/tens/pruebas/{test_http,test_comandos}.py`.

**Interfaces — produce:** `POST /` y `POST /exec` (misma vista, sin CSRF) · `OPTIONS` → 204 con los permisos
de origen · `GET /salud`.

Reglas: el cuerpo se lee como texto sea cual sea el `Content-Type` (la app manda `text/plain`); tope 5 000 000
de caracteres; siempre HTTP 200 con JSON en `POST`; orden de comprobación: `FORMATO` → `LLAVE` → acción
(`entrar`, `activar`, `sincronizar`, `salir`; otra → `ACCION`); cualquier excepción → `INTERNO` y la traza va
al log del servidor, nunca a la respuesta. `Access-Control-Allow-Origin` devuelve el origen pedido solo si
está en `KAPTUS_ORIGENES` (o `*` si la lista es `["*"]`).

- [ ] **Paso 1: pruebas que fallan:**

```python
@pytest.mark.parametrize("cuerpo", ["no soy json", "[1,2]", "null", '"texto"', ""])
def test_cuerpo_roto_es_formato_con_200(client, cuerpo):                         # Foco 3
    r = client.post("/exec", data=cuerpo, content_type="text/plain;charset=utf-8")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "FORMATO"}

def test_cuerpo_de_mas_de_5_mb_es_formato(client): ...                            # Foco 3
def test_error_interno_no_filtra_detalle(client, monkeypatch):                    # Foco 3
    # sincronizar lanza RuntimeError("secreto") → {"ok": False, "error": "INTERNO"} y "secreto" no está en r.content
def test_llave_equivocada_accion_inexistente_y_sesion_inventada(client, llave):   # los 3 pasos de scripts/tens-probar-servicio.cjs
def test_origen_no_permitido_no_recibe_cabecera(client, settings): ...
def test_flujo_completo_por_http(client, llave, persona_activa, censo_de_seis):   # entrar → sincronizar con 1 registro → salir → SESION
def test_comando_tens_codigo_imprime_solo_el_codigo(db, capsys): ...
```

- [ ] **Paso 2–4:** correr (falla), implementar, correr (pasa).
- [ ] **Paso 5:** commit «Servidor Kaptus: punto de entrada HTTP y comandos de coordinación».

### Tarea 8: Modo de ensayo y comparador de paridad

**Archivos:** crear `servidor/tens/ensayo.py`, comando `tens_ensayo`, `servidor/tens/pruebas/test_ensayo.py`,
`scripts/tens-paridad.cjs`, `servidor/paridad/escenarios/{ingreso,sincronizar,correcciones,censo}.json`;
modificar `servidor/kaptus/urls.py`, `package.json` (script `"tens:paridad": "node scripts/tens-paridad.cjs"`).

**Interfaces — produce:**

- Con `KAPTUS_ENSAYO=1`, y solo entonces, las mismas rutas de control que `scripts/tens-servidor-ensayo.cjs`:
  `POST /_ensayo/censo {filas}`, `POST /_ensayo/reloj {iso|null}`, `POST /_ensayo/apagar-censo {apagado?}`,
  `GET /_ensayo/registros` → `{ok: true, registros: [...]}`. Sin la variable responden 404.
- `python manage.py tens_ensayo` : usa una base SQLite temporal nueva, migra, siembra lo mismo que
  `preparar()` del servidor de ensayo (llave «ensayo», `tens1@ensayo.cl` y `tens2@ensayo.cl` activadas con PIN
  1234, 6 camas pid-01…pid-06 con las mismas edades y sexos) y escucha en `HOST` (127.0.0.1) y `PUERTO`
  (8791). En ensayo el censo se refresca desde `CensoEnsayo` al atender una petición si pasó más de 60 s
  desde la última vez y no está apagado.
- `scripts/tens-paridad.cjs`: levanta el servidor de ensayo de Node y `tens_ensayo` de Django en puertos
  libres, fija el mismo reloj en ambos, reproduce cada escenario contra los dos y compara las respuestas.
  Antes de comparar reemplaza por marcadores estables (según orden de aparición) los tokens de sesión y
  todas las horas generadas por el servidor (`servidorEn`, `vence`, `recibidoEn`, `hasta`, `censoEn`,
  `vistoEn`). Un escenario puede declarar `"difiere": {"paso": n, "esperadoDjango": {...}}` para las
  diferencias deliberadas. Sale con código distinto de cero si hay una diferencia no declarada e imprime el
  paso y las dos respuestas.
- Formato de escenario: `{"nombre": str, "pasos": [{"control"?: ruta, "cuerpo": {...}, "guardar"?: {"sesion":
  "S1"}}]}`; un valor `"$S1"` en un cuerpo se sustituye por lo guardado.

Escenarios mínimos: **ingreso** (PIN bueno, 5 malos → `BLOQUEADA`, llave mala, acción inexistente);
**sincronizar** (lote, reenvío del mismo lote, dos teléfonos, `desde`/`hasta`; `SOLO_LECTURA` queda
cubierto solo por las pruebas de Python, porque no hay ruta de control para cambiarlo); **correcciones** (corregir, anular, corregir un anulado →
`ANULADO`, corregir inexistente → `CORRIGE`, y paciente desconocido con `difiere`); **censo** (egreso por
`/_ensayo/censo`, registro posterior a la salida → `revisar`, censo apagado conserva `censoEn`).

- [ ] **Paso 1: pruebas que fallan** — `test_ensayo.py`:

```python
def test_rutas_de_ensayo_dan_404_sin_la_variable(client, settings): ...
def test_reloj_fijado_se_refleja_en_servidorEn(client, ensayo): ...
def test_censo_de_ensayo_reemplaza_y_refresca(client, ensayo): ...
def test_siembra_igual_que_el_servidor_de_node(db):     # 2 personas activadas, 6 pacientes, rangos de edad esperados
```

- [ ] **Paso 2–4:** correr (falla), implementar, correr (pasa).
- [ ] **Paso 5:** escribir el comparador y los cuatro escenarios. Correr `npm run tens:paridad` → esperado:
  los cuatro escenarios «IGUAL», con una sola diferencia declarada (paciente desconocido).
- [ ] **Paso 6:** commit «Servidor Kaptus: modo de ensayo y comparador de paridad con Logica.gs».

### Tarea 9: La app contra Django, de punta a punta

**Archivos:** modificar `e2e/tens.cjs` (solo el arranque del servidor, cerca de la línea 108);
`servidor/LEEME.md`; `package.json` no cambia.

**Interfaces — consume:** `python manage.py tens_ensayo` (Tarea 8).

- [ ] **Paso 1:** en `e2e/tens.cjs`, si `E2E_TENS_SERVIDOR=django`, levantar
  `servidor/.venv/bin/python servidor/manage.py tens_ensayo` con las mismas variables `PUERTO`, `HOST` y `TZ`
  en vez del guion de Node. Sin la variable, el comportamiento es el de hoy.
- [ ] **Paso 2:** `npm run build && npm run build:tens && NODE_PATH=$(npm root -g) npm run e2e:tens` → debe
  salir igual que antes del cambio (línea base; anotar el resultado).
- [ ] **Paso 3:** lo mismo con `E2E_TENS_SERVIDOR=django`. Esperado: los mismos puntos OK que la línea base.
  El único punto que puede diferir es uno que dependa del rechazo `PACIENTE`; si existe, se anota en el
  LEEME con su identificador y no se toca la app. Cualquier otra diferencia es un defecto del servidor: se
  corrige con una prueba nueva en la tarea dueña antes de seguir.
- [ ] **Paso 4:** `servidor/LEEME.md`: cómo crear el venv, correr las pruebas, levantar el ensayo, correr
  paridad y la prueba de punta a punta; lista de variables de entorno; las cinco diferencias deliberadas.
- [ ] **Paso 5:** verificación final, todo en verde: `cd servidor && .venv/bin/pytest -q` ·
  `npm run check` · `npm run tens:paridad` · la prueba de punta a punta con Django.
- [ ] **Paso 6:** commit «Servidor Kaptus: la app de TENS de punta a punta contra Django», push y PR hacia
  `develop` con este checklist de prueba local:
  - `cd servidor && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest -q`
  - `npm ci && npm run check`
  - `npm run tens:paridad`
  - `npm run build && npm run build:tens && E2E_TENS_SERVIDOR=django NODE_PATH=$(npm root -g) npm run e2e:tens`

---

## Autorrevisión (hecha al escribir)

- **Cobertura del diseño, etapa 1:** contrato único por acciones (T7), mismas reglas y validaciones (T2, T4,
  T5, T6), sesión en el cuerpo y permisos de origen (T7), aceptación con `revisar` (T6), `recibidoEn` de
  primera recepción y cursor aparte (T3, T6), PIN con el mecanismo de Django (T4), sin nombre ni RUT (T3, T5),
  pruebas de paridad (T2, T4, T6, T8) y «la app funciona contra él sin cambios» (T9). Lo demás del diseño está
  en «Fuera de esta etapa».
- **Requisitos comprobados en el Mac el 8-dic-2026:** Python 3.14.7 con `Django 5.2.20`, `pytest` y
  `pytest-django` instalan, migran y pasan `manage.py check` en un venv; `zoneinfo` conoce `America/Santiago`;
  Node 24.21 con `node_modules` instalado y `npm run check` en verde (893 pruebas); `gh` con sesión iniciada.
  Docker no está instalado y esta etapa no lo usa.
- **Playwright no está instalado de forma global.** Hay una copia en
  `/Users/manuelfuentes/Developer/kaironda-demo-video/node_modules` con su Chromium ya descargado. Para la
  Tarea 9 usar `NODE_PATH=/Users/manuelfuentes/Developer/kaironda-demo-video/node_modules` en vez de
  `NODE_PATH=$(npm root -g)`. Si esa copia deja de servir, pedirle a Manuel que instale Playwright; no
  instalarlo por cuenta propia.
- **Sin verificar:** la versión de Python y el motor de base del DirectAdmin de FICLI (se comprueba al
  planificar la etapa 2 y puede obligar a fijar otra versión de Django).
