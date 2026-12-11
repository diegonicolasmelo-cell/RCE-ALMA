# Servidor Kaptus · Etapa 2 (principal publicado en DirectAdmin, coordinación y respaldos) — plan de implementación

> **Cambio de destino (11-dic-2026, decisión de Manuel):** el servidor Django (Kaptus y todo el RCE) se despliega en
> la cuenta DirectAdmin nueva **`kaptus`** (dirección `kaptus.kaironda.com`, subdominio prestado de Kaironda desde el 11-dic-2026; alias SSH `kaptus-hosting`, `/home/kaptus`,
> mismo servidor `da006.servidoresph.com`, Python 3.13). Lo que este documento cuenta como comprobado en la cuenta
> FICLI (alias de SSH viejo, `kaptus.ficli.nexsecure.cl`) queda como registro de lo que se vio ese día; los pasos y
> nombres que siguen vigentes están en `servidor/despliegue/GUION.md` («Valores del host nuevo»).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Estado:** borrador para aprobación de Manuel (8-dic-2026). Nada de este plan se ha implementado ni desplegado.

**Meta:** el servidor de la etapa 1 publicado como principal en el DirectAdmin de FICLI, con pantalla web de
coordinación protegida por segundo factor, límite de intentos, respaldo diario cifrado fuera del servidor con
restauración ensayada, punto de salud y registro externo de caídas. Sigue siendo **solo censo de ensayo**.

**Arquitectura:** el mismo proyecto Django de `servidor/` corre bajo Passenger (selector Python de CloudLinux)
detrás de LiteSpeed, con MariaDB 11.4 como base. La pantalla de coordinación es una segunda app Django,
`coordinacion`, con vistas propias (no el admin de Django) que llaman a funciones de servicio de `tens`. Las
tareas periódicas (censo, archivo, respaldo, limpieza) son comandos de `manage.py` que corre el cron del usuario.
Las caídas las mide un vigía externo en Apps Script de Manuel, que no cae cuando cae el DirectAdmin.

**Stack:** Python 3.12 (selector de CloudLinux; 3.13 también disponible) · Django 5.2 LTS · `mysqlclient` 2.2 ·
`django-otp` (TOTP) · `segno` (QR) · MariaDB 11.4 · `age` y `rclone` para el respaldo · Apps Script + vitest
para el vigía.

**Diseño:** `docs/superpowers/specs/2026-12-08-servidor-kaptus-django-design.md` (§4, §6.6, §6.7, §6.8 y §7).
Plan anterior: `docs/superpowers/plans/2026-12-08-servidor-kaptus-etapa-1.md`. Estado del código:
`servidor/LEEME.md`.

## Lo que se comprobó del DirectAdmin (8-dic-2026, solo lectura por `ssh -o BatchMode=yes ficli-hosting`)

| Pregunta | Respuesta comprobada | Evidencia |
|---|---|---|
| ¿Corre Django 5.2? | **Sí.** Python 3.10.22, 3.11.18, 3.12.16 y 3.13.18 habilitados (Django 5.2 pide ≥ 3.10) | `cloudlinux-selector get --json --interpreter python` |
| ¿Cómo se publica una app Python? | Selector Python de CloudLinux con **Passenger** activo (`passenger_active: true`), servidor web LiteSpeed. Ya corren así `ficli-app` y `ficli-app-staging` (`passenger_wsgi.py`, punto de entrada `application`, secretos en `.env.passenger` con permisos 600) | `ls ~/ficli-app`, `/usr/local/lsws` |
| Base de datos | **MariaDB 11.4.13**; no hay PostgreSQL. `mysql_config`, `gcc` y `make` presentes | `mysql --version`, `mysqladmin --version` |
| Tareas programadas | Cron del usuario disponible, con `CRON_TZ=America/Santiago` y `MAILTO` ya definidos; Kaironda ya tiene 6 tareas | `crontab -l` (solo horarios) |
| SSH | Sí, por el alias `ficli-hosting` (el host crudo pide contraseña y se cuelga) | sesión de diagnóstico |
| Salida a internet | HTTPS a pypi.org responde 200 | `curl` |
| Respaldo externo | `age` y `rclone` ya instalados en `~/gestor-offsite/bin/` (Kaironda respalda cifrado a Google Drive) | `ls`, claves de `config-host.json` |
| Aislamiento | Cuenta dentro de un LVE de CloudLinux (`/lve.slice/lve1766`); disco compartido con 802 G libres | `/proc/self/cgroup`, `df` |

**Sin verificar** (va en la Tarea 0): límite de memoria y de procesos del LVE; que `mysqlclient` compile en el
virtualenv; versión del **servidor** MariaDB (solo se vio el cliente); si Passenger entrega la IP real en
`REMOTE_ADDR` y si `request.is_secure()` es verdadero detrás de LiteSpeed; cuota de disco de la cuenta.

**Hallazgo de seguridad para Manuel:** `cloudlinux-selector get --json` imprime las variables de entorno de cada
app **con su valor**: en el diagnóstico apareció el código de invitación de `ficli-app-staging`. No se repite
aquí. Conviene rotarlo, y este plan nunca guarda secretos en las variables del panel ni corre ese comando sin
filtrar.

## Condiciones globales

- Rama por tarea (`feature/servidor-kaptus-etapa-2-<tema>`) desde `develop` del fork (`origin`), con `git pull`
  antes. Nunca sobre `main`; nunca se toca `upstream` (Diego). PR hacia `develop` con checklist corrido.
- Todo el código nuevo vive en `servidor/`, salvo el vigía (`backend/kaptus-vigia/` y su prueba en
  `src/kaptus-vigia/`) y el workflow. **No se modifica** `src/tens/` ni `backend/tens-apps-script/`: la app de
  TENS no cambia en esta etapa.
- Python siempre en `servidor/.venv` (local) o en el virtualenv del selector (servidor), nunca el del sistema.
  Dependencias nuevas fijadas en `servidor/requirements.txt`: `mysqlclient>=2.2.1,<2.3`, `django-otp>=1.5,<2`,
  `segno>=1.6,<2`. Nada más sin avisar.
- **Secretos:** solo en `~/kaptus-app/.env` del servidor (permisos 600), que **carga Manuel**. Nunca en el
  repo, en el panel del selector, en un comando que quede en el historial, ni en una salida que se pegue en el
  chat o en un PR. `servidor/.env.example` lista los nombres sin valores.
- Ninguna respuesta, tabla, registro, respaldo sin cifrar ni manifiesto contiene nombre, RUT, edad exacta ni
  diagnóstico; ni PIN, código de activación, token, contraseña, semilla TOTP o llave en claro.
- Las pruebas de la etapa 1 (292 en SQLite) siguen pasando, y además pasan **completas sobre MariaDB 11.4** en
  CI. La paridad 4/4 y la e2e de la app contra Django siguen igual.
- Todo workflow nuevo o tocado lleva `concurrency` (`cancel-in-progress: true`), `timeout-minutes` y
  `paths-ignore` de `**/*.md` y `docs/**`.
- Horas como en la etapa 1: UTC con milisegundos; turnos y cron en `America/Santiago`.
- **Solo censo de ensayo.** Ningún dato real entra al servidor en esta etapa (diseño §4, etapa 0 pendiente).
- **Portones de producción** (cualquier tarea que toque el servidor): se despliega solo lo mergeado en `main`,
  siempre con respaldo previo de base y código; crear la base, el subdominio, el certificado, la app del
  selector y cambiar el crontab necesitan el OK de Manuel en el chat para esa acción; un cambio de datos en
  producción (`UPDATE`, `DELETE`, restauración sobre la base viva) necesita su OK explícito y antes el ensayo
  sobre una copia. Si el modo auto o un permiso bloquea un paso, no se rodea: se dice qué falta.

## Diferencias deliberadas (se suman a las 5 de la etapa 1, `servidor/LEEME.md`)

6. **Límite de intentos:** pasado el límite por origen o por correo, `entrar` y `activar` responden
   `OCUPADO_REINTENTAR` sin revisar el PIN ni el código, y se audita `limite`. Se usa ese código porque la app
   ya lo muestra («El servicio está ocupado. Intenta de nuevo en unos segundos.», `src/tens/ui/Entrar.tsx`) y
   así no hay que cambiarla. `Logica.gs` no tiene límite.
7. **Salud ampliada:** `GET /salud` responde más campos (Tarea 6) y `503` si la base no contesta. No es parte
   del contrato de la app.
8. **Roles en el servidor:** `Persona.rol` solo admite `TENS` o `COORDINACION`. Ambos anotan desde el teléfono,
   como hoy (diseño §6.6: no cambia quién corrige o anula). Administrar se hace **solo** en la pantalla de
   coordinación, con cuenta de Django que tenga el permiso `tens.administrar` y segundo factor verificado. El
   menú de la planilla deja de existir para este servidor.

## Fuera de esta etapa

- Segundo servidor, intercambio, sesiones compartidas y la lista de direcciones en la app (etapa 3).
- Copia viva en la UCI y guion de «promover» (etapa 4). Puente del censo real y apertura al equipo (etapa 5).
- Avisos por canal distinto del correo. Cambiar la regla de quién corrige o anula.

## Foco de revisión

1. **Colación de MariaDB:** por defecto compara sin distinguir mayúsculas ni espacios finales; dos `id` como
   `a1` y `A1` (o `a1` y `a1 `) son dos registros distintos y deben seguir siéndolo. Lo fija la Tarea 1.
2. **La API del teléfono no pide CSRF ni cookie:** al sumar sesiones y CSRF para la pantalla, un `POST /` sin
   cookie desde el origen de la app debe seguir respondiendo como en la etapa 1. Lo fija la Tarea 4.
3. **IP detrás de LiteSpeed:** si `REMOTE_ADDR` es la del proxy, el límite por origen bloquearía a toda la UCI a
   la vez; si se confía en `X-Forwarded-For` sin control, cualquiera lo falsea. La Tarea 3 lee la IP de un solo
   lugar configurable y la Tarea 0 comprueba cuál es el correcto.
4. **Respaldo que «corre» pero no sirve:** un volcado vacío, cortado o cifrado con la llave equivocada debe
   fallar en voz alta (salida ≠ 0, correo del cron), nunca subir ni rotar. Lo fija la Tarea 7.
5. **Varios procesos de Passenger:** el límite de intentos y el bloqueo deben valer entre procesos (en base, no
   en memoria), y el candado debe serializar en MariaDB como en SQLite. Lo fijan las Tareas 1 y 3.

## Estructura de archivos

```
servidor/
  requirements.txt                    # + mysqlclient, django-otp, segno
  passenger_wsgi.py                   # entrada de Passenger: carga .env y expone `application`
  kaptus/entorno.py                   # cargar_env(ruta) -> dict, sin pisar lo que ya esté en os.environ
  kaptus/settings.py                  # MariaDB, auth/sesiones/OTP, cabeceras HTTPS, KAPTUS_IP_CABECERA
  tens/models.py                      # + Intento; Meta.permissions de Persona: ("administrar", …)
  tens/migrations/0004_colacion_mariadb.py, 0005_intento_y_permiso.py
  tens/servicio/limite.py             # límite de intentos por clave y ventana
  tens/servicio/coordinacion.py       # + alta, editar, poner_escritura, guardar_censo_ensayo, auditoria_reciente
  tens/servicio/salud.py              # estado() para /salud
  tens/servicio/respaldo.py           # retención pura, huella, volcado, cifrado y subida
  tens/management/commands/kaptus_minuto.py, kaptus_noche.py, kaptus_respaldo.py,
                           kaptus_huella.py, kaptus_coordinacion_crear.py
  coordinacion/                       # app nueva: urls, vistas, formularios, plantillas (CSS en línea)
  despliegue/GUION.md, empaquetar.sh, crontab.txt, RESTAURAR.md
backend/kaptus-vigia/Vigia.gs, Logica.gs, appsscript.json
src/kaptus-vigia/vigia.test.ts
.github/workflows/servidor.yml        # + trabajo con MariaDB 11.4
```

---

### Tarea 0: Comprobaciones pendientes y decisiones de Manuel (sin código)

Antes de escribir código se cierran las incógnitas que pueden cambiar el plan. Las comprobaciones de solo lectura
las corre el agente; lo que crea algo en el servidor lleva el OK de Manuel.

- [ ] **Paso 1 (agente, solo lectura): límites del LVE y versión del servidor MariaDB**

```bash
ssh -o BatchMode=yes ficli-hosting 'cat /proc/self/status | grep -E "VmRSS|Threads"; ulimit -u; ulimit -n'
```
```bash
ssh -o BatchMode=yes ficli-hosting 'mysql -V; ls -l /var/lib/mysql/mysql.sock; quota -s 2>&1 | tail -3'
```
Esperado: se anotan los valores en este plan. La versión del servidor MariaDB se lee con
`SELECT VERSION();` cuando exista la base (Paso 4); se acepta ≥ 10.5 (mínimo de Django 5.2).

Resultados (8-dic-2026, solo lectura):
- ✅ `ulimit -u` 761017, `ulimit -n` 1024, `ulimit -v` ilimitado; 32 núcleos visibles.
- ❌ Límite de memoria y de procesos del LVE: `memory.max`/`pids.max` del cgroup `lve1766` no son legibles para el usuario. Sin verificar.
- ✅ Cliente MariaDB 11.4.13; socket `/var/lib/mysql/mysql.sock` presente. Versión del **servidor**: pendiente hasta que exista la base.
- ❌ `quota` no está instalado en el host; `du -sh ~` = 3,3 G usados. Cuota de la cuenta sin verificar.
- ✅ `/usr/include/mysql/mysql.h` y `mysql_config` 11.4.13 presentes: indicio fuerte de que `mysqlclient` compila (confirmado en el Paso 2).
- Resultado del 9-dic-2026: pkg-config del servidor roto (envoltorio que llama a rpm); se usa MYSQLCLIENT_CFLAGS/LDFLAGS desde mysql_config.
- En CI (`mariadb:11.4`): la batería completa pasa sobre MariaDB (corrida 48214569029); sin la 0004 fallan 6 pruebas (corrida 48214383910).

- [x] **Paso 2 (agente, con OK de Manuel porque crea una carpeta temporal): ¿compila `mysqlclient`?**

✅ 9-dic-2026, con OK de Manuel: Python 3.12 + `MYSQLCLIENT_CFLAGS`/`MYSQLCLIENT_LDFLAGS` desde `mysql_config` → `(2, 2, 8, 'final', 0) 5.2.20`; carpeta `~/tmp/prueba-mysqlclient` borrada (comprobado). La alternativa B (SQLite) no hace falta.

```bash
ssh -o BatchMode=yes ficli-hosting '/opt/alt/python312/bin/python3 -m venv ~/tmp/prueba-mysqlclient && MYSQLCLIENT_CFLAGS="$(mysql_config --cflags)" MYSQLCLIENT_LDFLAGS="$(mysql_config --libs)" ~/tmp/prueba-mysqlclient/bin/pip install "mysqlclient>=2.2.1,<2.3" "Django>=5.2.8,<5.3" && ~/tmp/prueba-mysqlclient/bin/python -c "import MySQLdb, django; print(MySQLdb.version_info, django.get_version())"; rm -rf ~/tmp/prueba-mysqlclient'
```
Esperado: imprime `(2, 2, …)` y `5.2.x`, y la carpeta se borra. **Si falla:** el plan pasa a la alternativa B
(SQLite en archivo, `~/kaptus-data/kaptus.sqlite3`, que ya está probada en la etapa 1 con transacciones
`IMMEDIATE`); la Tarea 1 se reduce a fijar esa ruta y el respaldo usa `sqlite3 .backup`. Se le avisa a Manuel
antes de seguir. PyMySQL no sirve: Django 5.2 rechaza su versión simulada de `mysqlclient`.

- [x] **Paso 3: preguntas que solo Manuel responde** (respondidas el 9-dic-2026)

1. **Dirección pública:** `kaptus.ficli.nexsecure.cl` **(decidido por Manuel)**; reemplazada el 11-dic-2026 por
   `kaptus.kaironda.com` en la cuenta `kaptus` (ver el guion). El subdominio y su certificado
   Let's Encrypt se crean en el panel de DirectAdmin (Paso 4).
2. **Origen de la app (propuesta del agente; Manuel lo dejó a criterio):** `KAPTUS_ORIGENES` lleva los dos
   orígenes de GitHub Pages, `https://fuentessmanuel.github.io,https://diegonicolasmelo-cell.github.io`, porque
   aún no se decide desde cuál de las dos copias se publica Kaptus TENS (pendiente P10). En la Tarea 9 se deja
   uno solo si P10 ya está decidido para entonces. Sin verificar que el fork tenga GitHub Pages activo.
3. **Respaldo:** Google Drive con `rclone`, igual que Kaironda, en una carpeta propia `kaptus-respaldos`
   **(Manuel aceptó la propuesta)**. Remoto propuesto: `drive-kaptus:kaptus-respaldos`.
4. **Vigía de caídas (propuesta del agente; Manuel lo dejó a criterio):** Apps Script en la cuenta de Google de
   Manuel con planilla propia, gratis (Tarea 8). UptimeRobot queda descartado.
5. **Primeras cuentas de coordinación:** dos, Manuel y Diego Melo, cada una con su propio segundo factor
   **(decidido por Manuel)**. Ningún correo real va en el repo: se escriben solo en la terminal del servidor al
   crearlas (Tareas 4 y 9).
6. **Rotar el código de invitación de `ficli-app-staging`:** **pendiente de Manuel**, fuera del camino crítico
   de este plan. No bloquea ninguna tarea.

- [ ] **Paso 4: lo que carga o crea Manuel (portón; el agente no ve los valores)**

| Qué | Dónde | Lo hace |
|---|---|---|
| Base y usuario de Kaptus con contraseña (en la cuenta `kaptus`: `kaptus_kaptus`, ya creada el 11-dic-2026) | Panel DirectAdmin → MySQL Management | Manuel |
| Subdominio y certificado SSL | Panel DirectAdmin → Subdomains / SSL | Manuel (o el agente con su OK, si el panel tiene acceso por API; sin verificar) |
| App Python (3.12, raíz `kaptus-app`, URL del subdominio, entrada `passenger_wsgi.py`) | Panel → Setup Python App, o `cloudlinux-selector create` con su OK | agente con OK, **sin** variables de entorno en el panel |
| `~/kaptus-app/.env` (600): `SECRET_KEY`, `KAPTUS_LLAVE_HASH`, `KAPTUS_PIMIENTA`, `DATABASE_URL`, `ALLOWED_HOSTS`, `KAPTUS_ORIGENES` (los dos de GitHub Pages, Paso 3.2), `KAPTUS_IP_CABECERA`, `KAPTUS_HTTPS_CABECERA` | por SSH, con su editor | Manuel |
| Llave pública de `age` (el agente la puede ver; la privada **nunca** sale del Mac de Manuel) y remoto de `rclone` | `~/kaptus-respaldo/` | Manuel |

- [ ] **Paso 5: anotar resultados y decisiones en este plan y en el HANDOFF**

Una línea por comprobación (`✅/❌ + qué + por qué`). Si algo obliga a cambiar el alcance, se le dice a Manuel
antes de empezar la Tarea 1.

---

### Tarea 1: MariaDB como base, con la misma conducta que SQLite

**Files:**
- Modify: `servidor/kaptus/settings.py` (rama `mysql` de `_base_de_datos`), `servidor/requirements.txt`
- Create: `servidor/tens/migrations/0004_colacion_mariadb.py`, `servidor/tens/pruebas/test_mariadb.py`
- Modify: `.github/workflows/servidor.yml`

**Interfaces:**
- Consumes: modelos y candado de la etapa 1 (`acceso.candado`, `acceso.bajo_candado`).
- Produces: `DATABASE_URL=mysql://…` funciona; `pytest` corre igual con `DATABASE_URL` de pruebas en MariaDB
  (`settings_pruebas.py` respeta `KAPTUS_PRUEBAS_DB` si está, si no SQLite en memoria).

- [ ] **Paso 1: escribir las pruebas que fallan** (se saltan con `pytest.mark.skipif` si `connection.vendor != "mysql"`)

```python
def test_id_distingue_mayusculas_y_espacio_final(sesion_tens1, censo_de_seis):
    r1 = sincronizar_con(sesion_tens1, registro(id="a1")); r2 = sincronizar_con(sesion_tens1, registro(id="A1"))
    r3 = sincronizar_con(sesion_tens1, registro(id="a1 "))
    assert Registro.objects.count() == 3

def test_conexion_utf8mb4_estricta():
    with connection.cursor() as c:
        c.execute("SELECT @@character_set_connection, @@sql_mode")
        juego, modo = c.fetchone()
    assert juego == "utf8mb4" and "STRICT_TRANS_TABLES" in modo

def test_texto_fuera_del_plano_basico_vuelve_igual(sesion_tens1, censo_de_seis):
    sincronizar_con(sesion_tens1, registro(id="emoji", obs="🙂 ok"))
    assert Registro.objects.get(pk="emoji").obs == "🙂 ok"
```

- [ ] **Paso 2: correrlas contra MariaDB local o el servicio de CI y ver que fallan**

Run: `KAPTUS_PRUEBAS_DB=mysql://root:prueba@127.0.0.1:3306/kaptus_pruebas .venv/bin/pytest tens/pruebas/test_mariadb.py -v`
Esperado: FAIL (la colación por defecto junta `a1`, `A1` y `a1 `).

- [ ] **Paso 3: implementar**

`_base_de_datos()` para `mysql` agrega `OPTIONS = {"charset": "utf8mb4", "isolation_level": "read committed",
"init_command": "SET sql_mode='STRICT_TRANS_TABLES'"}` y `CONN_MAX_AGE = 60`. La migración `0004` es un
`RunPython` que no hace nada fuera de `mysql` y en MariaDB corre
`ALTER TABLE <tabla> CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_nopad_bin` para todas las tablas de
`tens` (`nopad`: el espacio final cuenta). Reversa: no-op.

- [ ] **Paso 4: toda la batería sobre MariaDB**

Run: `KAPTUS_PRUEBAS_DB=mysql://… .venv/bin/pytest -q` y `.venv/bin/pytest -q` (SQLite)
Esperado: ambas en verde con el mismo número de pruebas (salvo las 3 `skipif` en SQLite). Si una prueba de
candado o de orden falla solo en MariaDB, se corrige el servicio, no la prueba.

- [ ] **Paso 5: CI** — `servidor.yml` suma un trabajo `pruebas-mariadb` con `services: mariadb: image:
mariadb:11.4`, `timeout-minutes: 15`, la misma `concurrency` y `paths-ignore` de `**/*.md` y `docs/**`.

- [ ] **Paso 6: commit** `Servidor Kaptus: MariaDB con colación binaria sin relleno y pruebas en CI`

---

### Tarea 2: Entrada de Passenger, `.env` y cabeceras HTTPS

**Files:**
- Create: `servidor/passenger_wsgi.py`, `servidor/kaptus/entorno.py`, `servidor/tens/pruebas/test_entorno.py`
- Modify: `servidor/kaptus/settings.py`, `servidor/.env.example`

**Interfaces:**
- Produces: `cargar_env(ruta: Path) -> dict[str, str]` (lee `CLAVE=valor`, ignora vacías y `#`, no pisa lo que ya
  esté en `os.environ`, falla con `ImproperlyConfigured` si el archivo no es 600 y no estamos en `DEBUG`).
  Ajustes nuevos: `KAPTUS_IP_CABECERA` (vacío = `REMOTE_ADDR`; si no, nombre de cabecera de la que se toma el
  **último** valor), `KAPTUS_HTTPS_CABECERA` (vacío = confiar en `is_secure()`; si no, `"NOMBRE=valor"` para
  `SECURE_PROXY_SSL_HEADER`).

- [ ] **Paso 1: pruebas que fallan**

```python
def test_cargar_env_no_pisa_lo_existente(tmp_path, monkeypatch):
    monkeypatch.setenv("A", "ya"); f = tmp_path / ".env"; f.write_text("A=otro\nB=2\n# c\n\n"); f.chmod(0o600)
    assert cargar_env(f) == {"B": "2"} and os.environ["A"] == "ya"

def test_env_legible_por_otros_se_rechaza_sin_debug(tmp_path, settings):
    f = tmp_path / ".env"; f.write_text("A=1\n"); f.chmod(0o644)
    with pytest.raises(ImproperlyConfigured): cargar_env(f, debug=False)

def test_sin_debug_cookies_seguras_y_hsts(settings_produccion):
    assert settings_produccion.SESSION_COOKIE_SECURE and settings_produccion.CSRF_COOKIE_SECURE
    assert settings_produccion.SECURE_HSTS_SECONDS == 31536000
    assert settings_produccion.SESSION_COOKIE_SAMESITE == "Strict"
```
(Fixtures que ya existen en `tens/pruebas/conftest.py`: `llave`, `dotacion`, `persona_activa`, `pedir`, `sesion_tens1`, `censo_de_seis`, `registro`, `sincronizar_con`; las demás que nombra este plan se crean en la tarea que las usa.)
(`settings_produccion` es una fixture que recarga `kaptus.settings` con `DEBUG` vacío y variables de ensayo.)

- [ ] **Paso 2: verlas fallar** — Run: `.venv/bin/pytest tens/pruebas/test_entorno.py -v` · Esperado: FAIL (no existe `kaptus.entorno`).

- [ ] **Paso 3: implementar** `cargar_env`; `passenger_wsgi.py` lo llama con `Path(__file__).parent / ".env"`
antes de `get_wsgi_application()`. Con `DEBUG` apagado: `SECURE_SSL_REDIRECT`, cookies seguras y `HttpOnly`,
`SameSite=Strict`, HSTS de un año sin `preload`, `X_FRAME_OPTIONS = "DENY"`, `SECURE_CONTENT_TYPE_NOSNIFF`,
`SECURE_REFERRER_POLICY = "same-origin"`.

- [ ] **Paso 4: verlas pasar y la batería completa** — Run: `.venv/bin/pytest -q` · Esperado: todo verde.

- [ ] **Paso 5: commit** `Servidor Kaptus: entrada de Passenger, .env 600 y cabeceras HTTPS`

---

### Tarea 3: Límite de intentos por tiempo y por origen

**Files:**
- Create: `servidor/tens/servicio/limite.py`, `servidor/tens/migrations/0005_intento_y_permiso.py`, `servidor/tens/pruebas/test_limite.py`
- Modify: `servidor/tens/models.py` (`Intento`), `servidor/tens/servicio/procesar.py`, `servidor/tens/vistas.py`

**Interfaces:**
- Consumes: `procesar(cuerpo, ahora)`, `acceso.error`, `acceso.normalizar_correo`.
- Produces: `class Intento(clave: CharField(200, db_index), en: DateTimeField(db_index))`;
  `limite.excedido(clave: str, ahora: datetime, maximo: int, ventana: timedelta) -> bool`;
  `limite.anotar(clave: str, ahora: datetime) -> None`; `limite.limpiar(ahora: datetime) -> int` (borra lo de
  más de 24 h); `origen_de(request) -> str` en `vistas.py` según `KAPTUS_IP_CABECERA`;
  `procesar(cuerpo, ahora, origen: str = "")` (el parámetro nuevo es opcional, la paridad no cambia).
- Valores (propuesta, en `settings`): `KAPTUS_LIMITE_FALLOS_ORIGEN = (20, 15 min)`,
  `KAPTUS_LIMITE_FALLOS_CORREO = (10, 15 min)`, `KAPTUS_LIMITE_PETICIONES_ORIGEN = (600, 1 min)`.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_veinte_fallos_desde_un_origen_cortan_entrar(persona_activa, ahora):
    for i in range(20): procesar(entrar(correo=f"x{i}@e.test", pin="0000"), ahora, origen="10.0.0.1")
    r = procesar(entrar(correo=persona_activa.correo, pin="1234"), ahora, origen="10.0.0.1")
    assert r == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert Auditoria.objects.filter(accion="limite").exists()

def test_otro_origen_no_queda_cortado(persona_activa, ahora): ...  # mismo bucle, otro origen → ok True

def test_la_ventana_vence(persona_activa, ahora): ...  # 15 min + 1 ms después → ok True

def test_diez_fallos_por_correo_cortan_aunque_cambie_el_origen(persona_activa, ahora): ...

def test_limite_no_suma_al_contador_de_pin(persona_activa, ahora):
    # un intento cortado por límite no cuenta como fallo de PIN ni acerca el bloqueo de 5
    ...; assert Persona.objects.get(pk=persona_activa.pk).fallos == 0

def test_origen_toma_el_ultimo_valor_de_la_cabecera(rf, settings):
    settings.KAPTUS_IP_CABECERA = "HTTP_X_FORWARDED_FOR"
    assert origen_de(rf.post("/", HTTP_X_FORWARDED_FOR="1.1.1.1, 2.2.2.2")) == "2.2.2.2"

def test_auditoria_de_limite_no_guarda_pin_ni_codigo(...): ...
```

- [ ] **Paso 2: verlas fallar** — Run: `.venv/bin/pytest tens/pruebas/test_limite.py -v` · Esperado: FAIL.

- [ ] **Paso 3: implementar.** Solo cuentan como fallo las respuestas `PIN`, `CODIGO` y `SIN_ACTIVAR` de
`entrar`/`activar` (claves `f:o:<origen>` y `f:c:<correo>`); toda petición cuenta para `p:o:<origen>`. La
comprobación ocurre antes de revisar PIN o código. `Intento` vive en la base (vale entre procesos de Passenger)
y se escribe dentro de `bajo_candado`. La migración 0005 crea `Intento` y el permiso
`("administrar", "Administrar dotación, códigos y configuración")` en `Persona.Meta.permissions`.

- [ ] **Paso 4: verlas pasar, batería completa y paridad** — Run: `.venv/bin/pytest -q && cd .. && npm run tens:paridad` · Esperado: verde y 4/4 IGUAL.

- [ ] **Paso 5: commit** `Servidor Kaptus: límite de intentos por origen y por correo`

---

### Tarea 4: Cuentas de coordinación con segundo factor

**Files:**
- Create: `servidor/coordinacion/{__init__,apps,urls,vistas,formularios,permisos}.py`, `servidor/coordinacion/models.py` (`InvitacionCoordinacion`), `servidor/coordinacion/migrations/0001_initial.py`, `servidor/coordinacion/templates/coordinacion/{base,entrar,segundo_factor,invitacion}.html`, `servidor/tens/management/commands/kaptus_coordinacion_crear.py`, `servidor/coordinacion/pruebas/test_cuentas.py`
- Modify: `servidor/kaptus/settings.py`, `servidor/kaptus/urls.py`, `servidor/tens/vistas.py`

**Interfaces:**
- Consumes: `limite.excedido/anotar`, `origen_de`.
- Produces: `@coordinacion_requerida` (en `permisos.py`): exige usuario autenticado, `is_verified()` de
  `django-otp` y permiso `tens.administrar`; sin sesión → redirige a `/coordinacion/entrar`; sin segundo factor
  → `/coordinacion/segundo-factor`; sin permiso → 403. Rutas bajo `/coordinacion/`. Comando
  `kaptus_coordinacion_crear --correo X` (pide la contraseña con `getpass` dos veces, crea el usuario con el
  permiso, crea un `TOTPDevice` confirmado e imprime el QR del `otpauth://` en la terminal con `segno`, **una**
  vez; no acepta la contraseña por argumento). Con `--invitar` no pide contraseña: crea el usuario sin contraseña
  utilizable y con el permiso, y imprime **una vez** un enlace de un solo uso
  `https://<dominio>/coordinacion/invitacion/<token>` que vence en 24 h (se guarda solo la huella sha256 del
  token, en el modelo nuevo `InvitacionCoordinacion(usuario, huella, vence, usada_en)`). En esa página la persona
  invitada pone su contraseña, escanea **su** QR y confirma un código TOTP; recién entonces el dispositivo queda
  confirmado y la invitación usada. Así la segunda cuenta (Diego) tiene su propio segundo factor sin que Manuel
  vea su contraseña ni su QR.
- Ajustes: `INSTALLED_APPS` suma `django.contrib.auth`, `contenttypes`, `sessions`, `messages`, `django_otp`,
  `django_otp.plugins.otp_totp`, `coordinacion`; `MIDDLEWARE` suma `SecurityMiddleware`, `SessionMiddleware`,
  `CsrfViewMiddleware`, `AuthenticationMiddleware`, `OTPMiddleware`, `MessageMiddleware`,
  `XFrameOptionsMiddleware`. `SESSION_COOKIE_AGE = 8 h`. Sin `django.contrib.admin`.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_api_del_telefono_sigue_sin_csrf_ni_cookie(client_sin_csrf_estricto, llave):
    r = client_sin_csrf_estricto.post("/", data=json.dumps({"llave": llave, "accion": "x"}),
                                      content_type="text/plain", HTTP_ORIGIN="https://app.example.test")
    assert r.status_code == 200 and r.json()["error"] == "ACCION"

def test_sin_segundo_factor_no_entra_a_dotacion(client, coordinadora): ...  # login ok, GET /coordinacion/ → 302 a segundo-factor
def test_con_totp_valido_entra(client, coordinadora_con_totp): ...          # 200
def test_sin_permiso_administrar_da_403(client, usuario_verificado_sin_permiso): ...
def test_cinco_contraseñas_erradas_cortan_la_cuenta_15_minutos(client, coordinadora): ...
def test_codigo_totp_repetido_no_sirve_dos_veces(client, coordinadora_con_totp): ...
def test_comando_crear_no_acepta_contraseña_por_argumento(): ...           # CommandError si llega --password
def test_invitacion_crea_dispositivo_propio_y_se_usa_una_vez(client): ...  # contraseña + TOTP válido → entra; 2º uso → 404
def test_invitacion_vencida_o_con_codigo_errado_no_confirma(client): ...   # 24 h + 1 s → 404; TOTP errado → sin dispositivo confirmado
def test_invitacion_guarda_solo_la_huella_del_token(): ...                 # el token impreso no está en la base
def test_cookie_de_sesion_secure_httponly_strict_sin_debug(...): ...
```
(`client_sin_csrf_estricto` = `Client(enforce_csrf_checks=True)`.)

- [ ] **Paso 2: verlas fallar** — Run: `.venv/bin/pytest coordinacion/pruebas/test_cuentas.py -v` · Esperado: FAIL.

- [ ] **Paso 3: implementar.** `tens.vistas.entrada` y las rutas `/_ensayo/*` llevan `@csrf_exempt` (la app
manda el cuerpo como `text/plain` sin cookies; su protección es la llave y la sesión del cuerpo). Inicio de
sesión en dos pasos (correo + contraseña, luego código TOTP de 6 dígitos con `django_otp.login`). Límites:
5 fallos por cuenta y 20 por origen en 15 min, con `limite`. Auditoría `coord_entrar`, `coord_fallo` (sin
contraseña ni código).

- [ ] **Paso 4: verlas pasar, batería completa y e2e** — Run: `.venv/bin/pytest -q`, `npm run tens:paridad`, `E2E_TENS_SERVIDOR=django NODE_PATH=$(npm root -g) npm run e2e:tens` · Esperado: verde, 4/4 IGUAL, 24 puntos OK.

- [ ] **Paso 5: commit** `Servidor Kaptus: cuentas de coordinación con TOTP`

---

### Tarea 5: Pantalla de coordinación

**Files:**
- Modify: `servidor/tens/servicio/coordinacion.py`, `servidor/coordinacion/{urls,vistas,formularios}.py`
- Create: plantillas `dotacion.html`, `persona.html`, `codigo.html`, `configuracion.html`, `censo_ensayo.html`, `auditoria.html`; `servidor/tens/pruebas/test_coordinacion_servicio.py`, `servidor/coordinacion/pruebas/test_pantalla.py`

**Interfaces:**
- Consumes: `coordinacion.codigo_activacion/desbloquear/desactivar` (etapa 1), `ensayo.reemplazar_censo`,
  `censo.refrescar`, `config.leer`, `config.poner_prop`, `@coordinacion_requerida`.
- Produces (todas con `quien: str` = correo de la cuenta de coordinación, para la auditoría):
  `alta_persona(correo, nombre, turno, rol, quien, ahora) -> Persona | str` (str = código de error
  `CORREO_REPETIDO | ROL | TURNO | FORMATO`); `editar_persona(id, nombre, turno, rol, quien, ahora) -> bool | str` (False si no existe; str = código
  `FORMATO | ROL | TURNO`; turnos válidos `T1`..`T4`);
  `poner_escritura(activa: bool, quien, ahora) -> None`;
  `guardar_censo_ensayo(filas: list[dict], quien, ahora) -> dict` (mismo resultado que `reemplazar_censo`, y
  refresca); `auditoria_reciente(n: int = 200) -> list[Auditoria]`. Las tres funciones de la etapa 1 suman el
  parámetro `quien` (por defecto `"coordinacion"`, así los comandos siguen igual).
- Rutas: `/coordinacion/` (dotación), `/coordinacion/persona/<id>`, `/coordinacion/persona/<id>/codigo` (POST;
  muestra el código **una vez**, con `Cache-Control: no-store`), `/coordinacion/persona/<id>/desbloquear`,
  `/coordinacion/persona/<id>/desactivar`, `/coordinacion/configuracion` (interruptor «Solo lectura» y origen
  del censo ENSAYO/PUENTE; PUENTE queda deshabilitado con el texto «Disponible en la etapa 5»),
  `/coordinacion/censo-ensayo`, `/coordinacion/auditoria`. Todo cambio es POST con CSRF.

- [ ] **Paso 1: pruebas de servicio que fallan**

```python
def test_alta_rechaza_rol_desconocido(ahora): assert alta_persona("a@e.test","A","DIA","JEFA","m@e.test",ahora) == "ROL"
def test_alta_normaliza_correo_y_rechaza_repetido(ahora): ...
def test_poner_escritura_falso_hace_que_sincronizar_responda_solo_lectura(sesion_tens1, ahora): ...
def test_codigo_emitido_audita_quien_y_no_el_codigo(ahora):
    c = codigo_activacion("a@e.test", ahora, quien="m@e.test")
    a = Auditoria.objects.filter(accion="codigo_emitido").last()
    assert a.quien == "m@e.test" and c not in a.detalle
def test_guardar_censo_ensayo_con_fila_mala_no_toca_el_censo(ahora): ...  # FORMATO_CENSO, censo igual
```

- [ ] **Paso 2: pruebas de pantalla que fallan**

```python
def test_dotacion_lista_sin_mostrar_huellas(cliente_coord, persona_activa):
    html = cliente_coord.get("/coordinacion/").content.decode()
    assert persona_activa.correo in html and persona_activa.pin not in html
def test_codigo_se_muestra_una_vez_y_no_se_guarda_en_cache(cliente_coord, persona): ...
def test_post_sin_csrf_da_403(cliente_coord_csrf_estricto, persona): ...
def test_cada_ruta_sin_segundo_factor_redirige(client, usuario_sin_otp): ...  # parametrizada sobre todas las rutas
def test_desbloquear_reinicia_fallos(cliente_coord, persona_bloqueada): ...
```

- [ ] **Paso 3: verlas fallar** — Run: `.venv/bin/pytest tens/pruebas/test_coordinacion_servicio.py coordinacion/pruebas/test_pantalla.py -v` · Esperado: FAIL.

- [ ] **Paso 4: implementar** servicio y vistas. Plantillas en español, sin JavaScript, CSS en línea en
`base.html` (no hay archivos estáticos que servir), usables en el teléfono. Textos de botones: «Dar de alta»,
«Emitir código de activación», «Desbloquear», «Desactivar», «Guardar censo de ensayo», «Solo lectura».

- [ ] **Paso 5: verlas pasar y batería completa** — Run: `.venv/bin/pytest -q` · Esperado: verde.

- [ ] **Paso 6: commit** `Servidor Kaptus: pantalla de coordinación`

---

### Tarea 6: Salud, tareas de cada minuto y de cada noche

**Files:**
- Create: `servidor/tens/servicio/salud.py`, `servidor/tens/management/commands/kaptus_minuto.py`, `kaptus_noche.py`, `servidor/despliegue/crontab.txt`, `servidor/tens/pruebas/test_salud.py`
- Modify: `servidor/tens/vistas.py` (`salud`)

**Interfaces:**
- Produces: `salud.estado(ahora) -> dict` con `{"ok": bool, "base": "ok"|"falla", "version": str (commit
  corto, de `servidor/VERSION` que escribe `empaquetar.sh`), "censoEn": iso|None, "respaldoEn": iso|None,
  "servidorEn": iso}`; `GET /salud` responde 200 con eso o 503 con `ok: false` si la base no contesta; nunca
  incluye conteos de pacientes ni nombres. `respaldoEn` se lee del ajuste `RESPALDO_EN` que escribe la Tarea 7.
  `kaptus_minuto`: el mismo refresco del censo que hoy hace `ensayo.refrescar_si_toca()` al atender un `POST` (que con origen ENSAYO termina en `censo.refrescar(ahora, filas_origen)`), pero sin esperar una petición. `kaptus_noche`:
  `archivo.archivar(ahora)`, `limite.limpiar(ahora)`, limpieza de sesiones de Django vencidas.
- `crontab.txt` (se instala en la Tarea 9, con OK):
  `* * * * *` minuto · `20 3 * * *` noche · `45 3 * * *` respaldo — cada línea con `cd ~/kaptus-app &&
  ~/virtualenv/kaptus-app/3.12/bin/python manage.py …` y `>> ~/kaptus-data/cron.log 2>&1`, salvo el respaldo,
  cuya salida de error va al correo del cron.

- [ ] **Paso 1: pruebas que fallan** — `test_salud_responde_campos_sin_datos_de_pacientes`,
`test_salud_503_si_la_base_falla` (monkeypatch del cursor que lanza `OperationalError`),
`test_minuto_refresca_censo_de_ensayo`, `test_noche_archiva_y_limpia_intentos_viejos`,
`test_crontab_usa_los_comandos_que_existen` (lee `crontab.txt` y comprueba que cada `manage.py <cmd>` exista).
- [ ] **Paso 2: verlas fallar** — Run: `.venv/bin/pytest tens/pruebas/test_salud.py -v` · Esperado: FAIL.
- [ ] **Paso 3: implementar.**
- [ ] **Paso 4: verlas pasar y batería completa** — Run: `.venv/bin/pytest -q` · Esperado: verde.
- [ ] **Paso 5: commit** `Servidor Kaptus: salud ampliada y tareas del cron`

---

### Tarea 7: Respaldo diario cifrado fuera del servidor (30 diarios, 12 mensuales)

**Files:**
- Create: `servidor/tens/servicio/respaldo.py`, `servidor/tens/management/commands/kaptus_respaldo.py`, `kaptus_huella.py`, `servidor/despliegue/RESTAURAR.md`, `servidor/tens/pruebas/test_respaldo.py`

**Interfaces:**
- Produces:
  `que_borrar(nombres: list[str], hoy: date, diarios: int = 30, mensuales: int = 12) -> list[str]` (pura; los
  nombres son `diarios/AAAA-MM-DD.sql.gz.age` y `mensuales/AAAA-MM.sql.gz.age`; nunca borra el de hoy ni un
  nombre que no calce con el formato);
  `huella() -> dict` (por tabla de `tens`: conteo y sha256 de los `pk` ordenados; sin datos de pacientes);
  `respaldar(ahora) -> dict` (volcado → comprobación → gzip → `age -R` → `rclone copyto` → rotación → ajuste
  `RESPALDO_EN`). Programas y rutas por ajustes: `KAPTUS_RESPALDO_VOLCADO` (`mariadb-dump`),
  `KAPTUS_RESPALDO_AGE`, `KAPTUS_RESPALDO_RCLONE`, `KAPTUS_RESPALDO_DESTINATARIO` (archivo de llave
  **pública**), `KAPTUS_RESPALDO_REMOTO` (p. ej. `drive-kaptus:kaptus-respaldos`). La contraseña de la base va
  en un `~/.my.cnf` 600 que carga Manuel, nunca en la línea de comandos.
- Junto a cada respaldo sube `…​.huella.json` (sin cifrar: solo conteos y sha256) para comparar al restaurar.

- [ ] **Paso 1: pruebas que fallan**

```python
def test_conserva_30_diarios_y_12_mensuales():
    nombres = [f"diarios/{d:%Y-%m-%d}.sql.gz.age" for d in dias(date(2026,1,1), 400)] + \
              [f"mensuales/{m}.sql.gz.age" for m in meses("2025-01", 24)]
    borrar = que_borrar(nombres, date(2027,2,4))
    assert len([n for n in nombres if n not in borrar and n.startswith("diarios/")]) == 30
    assert len([n for n in nombres if n not in borrar and n.startswith("mensuales/")]) == 12

def test_no_borra_nombres_ajenos(): assert "diarios/otra-cosa.txt" not in que_borrar(["diarios/otra-cosa.txt"], date(2027,1,1))

def test_volcado_vacio_falla_sin_subir_ni_rotar(programas_falsos, tmp_path):
    programas_falsos.volcado(salida=b"")
    with pytest.raises(CommandError): call_command("kaptus_respaldo")
    assert programas_falsos.rclone.llamadas == []

def test_volcado_sin_marca_de_fin_falla(programas_falsos): ...   # falta "-- Dump completed"
def test_age_falla_no_sube(programas_falsos): ...
def test_el_primero_del_mes_tambien_va_a_mensuales(programas_falsos): ...
def test_contraseña_no_aparece_en_argumentos(programas_falsos): ...  # ninguna llamada lleva -p ni password
def test_huella_no_contiene_textos_de_registros(sesion_tens1, censo_de_seis): ...
```
(`programas_falsos` = fixture que escribe scripts de shell en `tmp_path` que registran sus argumentos y
apunta los ajustes `KAPTUS_RESPALDO_*` a ellos.)

- [ ] **Paso 2: verlas fallar** — Run: `.venv/bin/pytest tens/pruebas/test_respaldo.py -v` · Esperado: FAIL.

- [ ] **Paso 3: implementar.** `mariadb-dump --defaults-extra-file=~/.my.cnf --single-transaction
--routines --default-character-set=utf8mb4 <base>`; se exige la línea final `-- Dump completed`. Archivo
temporal en `~/kaptus-data/tmp/` con permisos 600 y borrado en `finally`. Con SQLite (alternativa B):
`sqlite3 <archivo> ".backup <tmp>"`. Rotación con `rclone lsf` + `rclone deletefile` solo de lo que devuelve
`que_borrar`.

- [ ] **Paso 4: verlas pasar y batería completa** — Run: `.venv/bin/pytest -q` · Esperado: verde.

- [ ] **Paso 5: escribir `RESTAURAR.md`** (ensayo en el Mac de Manuel; la llave privada nunca sube al
servidor): bajar el último con `rclone copy`, `age -d -i <llave privada>`, cargarlo en una base MariaDB de
prueba (local con Homebrew, o una base `kaptus_ensayo` vacía que crea Manuel en el panel de la cuenta `kaptus`),
`manage.py migrate --check` y `manage.py kaptus_huella` contra esa base; debe dar exactamente el
`huella.json` del respaldo. Al terminar se borran la base de prueba y el archivo descifrado.

- [ ] **Paso 6: commit** `Servidor Kaptus: respaldo cifrado con rotación y guion de restauración`

---

### Tarea 8: Vigía externo de caídas (Apps Script)

**Files:**
- Create: `backend/kaptus-vigia/Logica.gs`, `backend/kaptus-vigia/Vigia.gs`, `backend/kaptus-vigia/appsscript.json`, `src/kaptus-vigia/vigia.test.ts`

**Interfaces:**
- Consumes: `GET /salud` (Tarea 6).
- Produces (en `Logica.gs`, pura, cargada en la prueba como `src/tens/servicio/cargar.ts` carga `Logica.gs`):
  `vigiaEvaluar(anterior: {estado: "ARRIBA"|"ABAJO", desde: iso, fallosSeguidos: number} | null,
  sonda: {ok: boolean, ms: number, codigo: number|null, error: string|null}, ahora: iso)
  -> {estado, desde, fallosSeguidos, evento: null | {tipo: "CAIDA"|"VUELTA", inicio: iso, fin: iso|null,
  minutos: number|null}}`. Se declara caída tras **2** sondas fallidas seguidas (cada 5 min); la vuelta, a la
  primera buena. `Vigia.gs`: disparador de tiempo cada 5 min, `UrlFetchApp` con 20 s, escribe cada evento en la
  hoja «Caídas» (inicio, fin, minutos, motivo) y una fila por sonda en «Sondas» (se recorta a 90 días), y manda
  un correo a Manuel en cada `CAIDA` y `VUELTA`. Sin llaves: `/salud` es público.
- `backend/kaptus-vigia/LEEME.md` no se crea; las instrucciones de instalación van en `servidor/despliegue/GUION.md`.

- [ ] **Paso 1: pruebas que fallan** — `una sonda fallida no declara caída`, `dos fallidas seguidas declaran
CAIDA con inicio en la primera`, `una buena tras caída da VUELTA con minutos`, `timeout cuenta como fallida`,
`503 con ok:false cuenta como fallida`, `respuesta 200 sin ok:true cuenta como fallida`.
- [ ] **Paso 2: verlas fallar** — Run: `npx vitest run src/kaptus-vigia` · Esperado: FAIL.
- [ ] **Paso 3: implementar** `Logica.gs` y `Vigia.gs`.
- [ ] **Paso 4: verlas pasar y la batería de la app** — Run: `npm test` · Esperado: verde.
- [ ] **Paso 5: commit** `Kaptus: vigía de caídas en Apps Script`

**Despliegue (manual, lo hace Manuel):** crear el proyecto de Apps Script y su planilla, pegar los tres archivos,
poner la URL de `/salud` en las propiedades del script y autorizar el disparador. El agente prepara el paquete y
le dice exactamente qué pegar.

---

### Tarea 9: Guion de despliegue y primera publicación

**Files:**
- Create: `servidor/despliegue/GUION.md`, `servidor/despliegue/empaquetar.sh`
- Modify: `servidor/LEEME.md` (sección «Producción»: dónde vive, comandos, variables nuevas, diferencias 6–8), `servidor/.env.example`

**Interfaces:**
- Consumes: todo lo anterior mergeado en `main`.
- Produces: `empaquetar.sh <commit>` → `kaptus-<commit>.tar.gz` (`git archive` de `servidor/` + `VERSION`) y
  su `.sha256`. Disposición en el servidor: código en `~/kaptus-app` (raíz de la app del selector), datos y logs
  en `~/kaptus-data`, respaldos previos en `~/kaptus-data/predeploy/<fecha>`, llave pública y `rclone.conf` en
  `~/kaptus-respaldo`.

- [ ] **Paso 1: escribir `GUION.md`** con cada comando y su salida esperada, en este orden: (1) respaldo previo
  de base (`kaptus_respaldo --solo-local`) y de código (`tar` de `~/kaptus-app`); (2) `scp` del paquete;
  (3) `sha256sum -c`; (4) extraer sobre `~/kaptus-app` conservando `.env`; (5) `pip install -r
  requirements.txt` en `~/virtualenv/kaptus-app/3.12`; (6) `manage.py migrate --noinput` y `manage.py check
  --deploy`; (7) `touch ~/kaptus-app/tmp/restart.txt`; (8) `curl -sS https://<dominio>/salud` con `version`
  igual al commit; (9) comprobar el efecto prometido por el cambio. Si un paso sale distinto, se detiene.
  Incluye «Volver atrás»: restaurar el tar de código y, solo con OK de Manuel, la base.
- [ ] **Paso 2: probar `empaquetar.sh`** — Run: `bash servidor/despliegue/empaquetar.sh HEAD && tar -tzf kaptus-*.tar.gz | head && sha256sum -c kaptus-*.sha256` · Esperado: lista de `servidor/…`, `VERSION`, `OK`; ningún `.env`, `db.sqlite3` ni `.venv` dentro.
- [ ] **Paso 3: commit, PR, checklist corrido, CI verde, merge a `develop`, release `develop` → `main`.**
- [ ] **Paso 4 (portón): preparar el servidor** con lo de la Tarea 0, Paso 4 (Manuel carga base, `.env`,
  `.my.cnf`, llave pública y `rclone`; el agente crea la app del selector **con su OK**). Comprobación sin ver
  secretos: `stat -c '%a %n' ~/kaptus-app/.env ~/.my.cnf` da `600`.
- [ ] **Paso 5: primer despliegue** siguiendo `GUION.md` paso a paso, mostrando cada comando y su salida.
  Comprobar `KAPTUS_IP_CABECERA` y `KAPTUS_HTTPS_CABECERA`: con una petición de prueba, `limite` debe anotar la IP
  pública del Mac de Manuel (no la de LiteSpeed) y `/coordinacion/entrar` debe servirse por HTTPS sin bucle de
  redirección. Si no, se ajustan en `.env` (lo hace Manuel) y se repite.
- [ ] **Paso 6: las dos cuentas de coordinación** — Manuel corre en su terminal, por SSH:
  `cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.12/bin/python manage.py kaptus_coordinacion_crear --correo <el suyo>`
  y escanea su QR. Después
  `~/virtualenv/kaptus-app/3.12/bin/python manage.py kaptus_coordinacion_crear --correo <el de Diego> --invitar`
  y le hace llegar a Diego el enlace por un canal privado; Diego pone su contraseña y escanea **su** QR antes de
  24 h. El agente no ve contraseñas, QR ni el enlace. Se comprueba sin verlos: dos cuentas con el permiso
  `tens.administrar` y un dispositivo TOTP confirmado cada una (conteo de solo lectura con `manage.py shell -c`).
- [ ] **Paso 7 (portón): instalar el crontab** — con OK de Manuel, se agrega `crontab.txt` al crontab actual
  sin tocar las líneas de Kaironda (respaldo del crontab previo en `~/kaptus-data/`).
- [ ] **Paso 8: criterio de la etapa (diseño §7)** — Manuel, desde la pantalla de coordinación, da de alta su
  persona de ensayo, emite un código y carga el censo de ensayo; en un **teléfono real** configura la app con el
  enlace al servidor nuevo, activa, y anota un control. El agente lo comprueba con
  `manage.py shell -c` de solo lectura (conteo de `Registro` con `revisar=False` del día, sin mostrar campos).
- [ ] **Paso 9: respaldo y restauración ensayada** — correr `kaptus_respaldo` a mano, ver el archivo en el
  destino, y Manuel hace el ensayo de `RESTAURAR.md` en su Mac: la huella restaurada coincide. Se borran las
  copias descifradas.
- [ ] **Paso 10: vigía** — Manuel instala el vigía (Tarea 8); se comprueba una fila en «Sondas». Se apaga la app
  a propósito unos 12 minutos (`cloudlinux-selector stop`, con OK) y debe quedar una fila en «Caídas» y llegar
  el correo de caída y el de vuelta.
- [ ] **Paso 11: cierre** — HANDOFF y memoria con el estado exacto (producción, solo ensayo), nota del vault
  actualizada, y lo que no se pudo ver dicho como tal.

## Solo en dispositivo real

- Tarea 9, Paso 8: anotar desde un teléfono real con la app instalada (requiere el teléfono de Manuel).
- Tarea 4/9: escanear el QR del segundo factor (requiere la app de autenticación de Manuel y, para su cuenta, la de Diego).

## Autorrevisión (hecha al escribir)

- **Cobertura del diseño:** publicar en DirectAdmin (T0, T2, T9) · pantalla de coordinación con cuenta propia y
  segundo factor (T4, T5) · roles en el servidor (T3 permiso, T4, T5; diferencia 8) · límite por tiempo y por
  origen (T3) · respaldo cifrado fuera del servidor 30/12 con restauración ensayada (T7, T9 P9) · salud y
  registro de caídas (T6, T8) · guion con respaldo previo (T9) · solo censo de ensayo (condiciones globales).
  El archivo nocturno automático de §6.7 entra en `kaptus_noche` (T6). El aviso a Manuel de §6.8 lo da el vigía
  por correo (T8); el aviso por intercambio atrasado queda para la etapa 3.
- **Huecos conocidos:** la conducta exacta de IP y HTTPS detrás de LiteSpeed solo se confirma desplegando
  (T9 P5); la alternativa B (SQLite) solo se activa si falla la T0 P2.
- **Nombres:** `limite.excedido/anotar/limpiar`, `origen_de`, `coordinacion_requerida`, `salud.estado`,
  `que_borrar`, `huella`, `respaldar`, `vigiaEvaluar` se usan igual en todas las tareas.
