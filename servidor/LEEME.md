# Servidor Kaptus (Django)

Servidor que replica el contrato de `backend/tens-apps-script/Logica.gs`. Etapa 1: local, solo datos de ensayo.

## Entorno virtual y pruebas
```bash
cd servidor
python3 -m venv .venv          # si Django 5.2 no instala con el Python 3.14 del Mac, crear el venv con 3.12 o 3.13
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
```
Python siempre dentro de `servidor/.venv`, nunca el del sistema.

`requirements.txt` trae `mysqlclient`, que se compila: en local hacen falta las cabeceras de MySQL/MariaDB y
`pkg-config` (solo el trabajo `pruebas-mariadb` de CI compila `mysqlclient`, con las cabeceras que ya trae ubuntu-latest). En el servidor de producción `pkg-config` está roto (envoltorio que llama a `rpm`): allí el `pip install` lleva `MYSQLCLIENT_CFLAGS="$(mysql_config --cflags)" MYSQLCLIENT_LDFLAGS="$(mysql_config --libs)"` (ver `despliegue/GUION.md`, Paso 5). Sin ellas, para SQLite basta
todo menos `mysqlclient`, igual que el trabajo `pruebas` de CI:
```bash
cd servidor
grep -vi '^mysqlclient' requirements.txt > /tmp/req-sin-mysql.txt
grep -v '^-r ' requirements-dev.txt > /tmp/req-dev-sin-r.txt
.venv/bin/pip install -r /tmp/req-sin-mysql.txt -r /tmp/req-dev-sin-r.txt
```

**Pruebas sobre MariaDB** (etapa 2): `KAPTUS_PRUEBAS_DB=mysql://usuario:clave@host:puerto/base .venv/bin/pytest -q`
(la clave url-encoded; Django crea y borra `test_<base>` en utf8mb4 con la colación por defecto, y la migración `0004` la deja en `utf8mb4_nopad_bin`). Sin la variable corren sobre
SQLite y las pruebas `solo_mariadb` de `tens/pruebas/test_mariadb.py` se saltan. El trabajo `pruebas-mariadb` de
`.github/workflows/servidor.yml` las corre contra `mariadb:11.4`.

**MariaDB en el servidor:** `DATABASE_URL=mysql://usuario:clave@host:puerto/base` (clave url-encoded, p. ej. `@`
como `%40`) conecta con `utf8mb4`, `sql_mode='STRICT_TRANS_TABLES'`, `read committed`, a lo más 10 s de espera por
el candado (`innodb_lock_wait_timeout=10`) y `CONN_MAX_AGE=60`. La migración `0004` pasa todas las tablas de `tens`
a `utf8mb4_nopad_bin` (binaria y sin relleno: `a1`, `A1` y `a1 ` son tres `id` distintos, como en SQLite). Un
candado que no llega a tiempo (MariaDB 1205/1213) responde `OCUPADO_REINTENTAR`, igual que «database is locked».
Una tabla nueva de `tens` en una migración futura necesita la misma conversión (o crear la base con esa colación).

## Variables de entorno (ver `.env.example`; los valores reales los carga quien despliega)
| Variable | Para qué |
|---|---|
| `DEBUG` | `true` enciende el modo debug; sin él se exigen `SECRET_KEY`, `KAPTUS_LLAVE_HASH` y `KAPTUS_PIMIENTA` y `ALLOWED_HOSTS` |
| `SECRET_KEY` | llave de Django |
| `KAPTUS_LLAVE_HASH` | hash de la llave que manda la app |
| `KAPTUS_PIMIENTA` | pimienta del hash de los PIN |
| `KAPTUS_ZONA` | zona de turnos y día de balance (por defecto `America/Santiago`) |
| `KAPTUS_ORIGENES` | orígenes CORS separados por coma; `*` también vale si se escribe explícito. Vacío: ninguno, salvo que `KAPTUS_ENSAYO=1`, que lo pone en `*` |
| `KAPTUS_ENSAYO` | `1` abre `/_ensayo/*` y los orígenes `*`; apagado por defecto, también con `DEBUG=true` |
| `ALLOWED_HOSTS` | hosts permitidos, separados por coma |
| `DATABASE_URL` | base real (`sqlite:///…` o `mysql://…`); el comando `tens_ensayo` la ignora |
| `KAPTUS_PRUEBAS_DB` | solo pytest: base de pruebas `mysql://…`; sin ella, SQLite en memoria |
| `HOST`, `PUERTO` | dónde escucha `tens_ensayo` (por defecto `127.0.0.1:8791`) |
| `TZ` | zona del proceso; la e2e fija `America/Santiago` |
| `KAPTUS_URL_PUBLICA` | dirección pública con `https://` (sin barra final) para el enlace de invitación de coordinación; sin ella `kaptus_coordinacion_crear --invitar` falla |
| `MOVIL_LLAVE_HASH`, `MOVIL_LLAVE_ESTACION_HASH` | SHA-256 (hex) de la llave de la app del celular de kinesiología y de la de estación; vacías = `/movil/exec` responde `PUERTA_CERRADA` |
| `MOVIL_PIMIENTA` | pimienta del PIN del celular (propia, no la de TENS); obligatoria si hay llave y `DEBUG` está apagado |
| `MOVIL_EXIGIR_SESION` | `1` = toda acción del celular exige la sesión de `login`; apagado por defecto (la app de hoy no la manda) |
| `MOVIL_SIN_LLAVE` | `1` = la app del celular entra sin enlace, solo con correo y clave, y todo lo demás exige sesión; apagado por defecto (ver «Ingreso sin enlace»); exige `MOVIL_PIMIENTA` y no admite `MOVIL_PRIMER_PIN=libre` |
| `RCE_ESPEJO` | `1` = cada escritura de una hoja del RCE deja su tarea para copiarla a la planilla (`manage.py rce_espejo`); apagado por defecto |
| `RCE_ESPEJO_PLANILLA_ID`, `RCE_ESPEJO_CREDENCIAL` | la planilla que escribe el espejo y la ruta de su credencial de edición (600, fuera del código); distintas de las del lector |
| `MOVIL_PRIMER_PIN` | `temporal` (por defecto: el primer PIN exige el PIN temporal de `manage.py movil_pin_temporal`) o `libre` (como hoy) |
| `MOVIL_CODIGO_CORREO` | `1` = crear o recuperar la clave (celular y `/rce/`) con un código por correo; apagado por defecto; exige las cinco de abajo y, sin `MOVIL_SIN_LLAVE`, queda inactivo (ver «Código por correo») |
| `MOVIL_SMTP_HOST`, `MOVIL_SMTP_PUERTO`, `MOVIL_SMTP_USUARIO`, `MOVIL_SMTP_CLAVE`, `MOVIL_CORREO_REMITENTE` | la casilla que envía los códigos; puerto 465 = SSL, cualquier otro = STARTTLS |
| `MOVIL_CODIGO_TOPE_ORIGEN_HORA`, `MOVIL_CODIGO_TOPE_CORREO_HORA`, `MOVIL_CODIGO_TOPE_CORREO_DIA`, `MOVIL_CODIGO_TOPE_TOTAL_DIA` | topes de los códigos; vacíos = 1000, 3, 6 y 1000 |
| `MOVIL_CONTROLES_DESDE_INGRESO` | `1` = controles y eventos del celular con `pid`, solo desde el turno de ingreso (diferencia 45); apagado por defecto; exige el acuerdo de Manuel y Diego |
| `MOVIL_HUELLA` | `1` = entrar con huella o Face ID verificados por el servidor; apagado por defecto; exige `MOVIL_HUELLA_ORIGEN` y la librería `fido2` (si falta una, no arranca) y, sin `MOVIL_SIN_LLAVE`, queda inactivo |
| `MOVIL_HUELLA_ORIGEN` | la dirección exacta de la app, `https://` y sin ruta (`/app/` no va); `http://localhost` solo con `DEBUG` |
| `MOVIL_PC_RESPALDO` | `1` = el PC que guarda las hojas APK puede tener un permiso propio que no vence con el turno (diferencia 46); apagado por defecto; sin la sesión exigida queda inactivo |
| `MOVIL_RESPALDO_DIAS_EGRESO` | hasta cuántos días después del egreso ese PC puede pedir el RUT para terminar la hoja; 30 por defecto |

## Cuentas de coordinación (etapa 2, Tarea 4)
Administrar se hace solo en `/coordinacion/` (diferencia 8), con una cuenta de Django que tenga el permiso
`tens.administrar` y el segundo factor TOTP verificado (`@coordinacion_requerida` en `coordinacion/permisos.py`). No
hay `django.contrib.admin`. Entrar es en dos pasos: correo y contraseña en `/coordinacion/entrar`, código de 6 dígitos
en `/coordinacion/segundo-factor` (un mismo código no sirve dos veces: `TOTPDevice.last_t`). Límite: 5 contraseñas
o códigos errados por cuenta y 20 por origen en 15 min (claves `c:c:#<sha256 del correo>` y `c:o:<origen>` en
`Intento`); se audita `coord_entrar` y `coord_fallo` sin contraseña ni código. Sesión de 8 h; con `DEBUG` apagado la
cookie es `Secure`, `HttpOnly` y `SameSite=Strict`. La API del teléfono (`POST /`, `/exec`) y `/_ensayo/*` siguen
sin CSRF ni cookie (foco 2).

```bash
cd servidor
.venv/bin/python manage.py kaptus_coordinacion_crear --correo persona@dominio            # pide la contraseña 2 veces e imprime el QR
.venv/bin/python manage.py kaptus_coordinacion_crear --correo persona@dominio --invitar  # imprime un enlace de un solo uso (24 h)
```
La contraseña nunca va por argumento. El QR, la clave manual y el enlace salen solo por la terminal, una vez; del
token de invitación la base guarda solo su sha256. En la invitación la persona pone su contraseña, escanea **su**
QR y confirma un código; recién ahí el dispositivo queda confirmado y la invitación usada.

**Quién lo corre:** `kaptus_coordinacion_crear` lo corre Manuel en su propia terminal por SSH, nunca un agente: su
salida trae la semilla TOTP (QR y clave manual) o el enlace con el token, y no debe quedar en un chat, un PR ni un
registro. El token de invitación va en la URL, así que puede quedar en el log de acceso de LiteSpeed mientras no se
use: conviene usar el enlace pronto (vence a las 24 h y sirve una sola vez; usado o vencido responde 404).

### Usuarios de Kaptus (`/coordinacion/usuarios`, 22-dic-2026)
Lista la dotación (`MOVIL_USUARIOS`) y agrega a una persona, sin entrar al servidor (`coordinacion/usuarios.py`). En Diego no
existe: allí se escribía la fila en la planilla. «Revisar» no guarda; «Crear usuario» vuelve a validar todo bajo el candado
`movil`.
- **Qué escribe:** correo, nombre, turno y rol en `MOVIL_USUARIOS`. Al kinesiólogo, además, su firma ACTIVA en
  `KINESIOLOGOS`, que es lo que abre el RCE del PC; los demás roles entran solo por `/app/`. Todo va junto con la línea
  `alta_usuario` de `MOVIL_AUDITORIA` (usuario = la cuenta de coordinación): las tres en una transacción.
- **Firma:** las iniciales de siempre. Se rechaza si la usa alguien de `KINESIOLOGOS` (activo o no) o de la dotación, con
  cualquier rol: `kaptus_lote.firma_de` busca por iniciales y un médico firmaría como un kinesiólogo. Se resuelve con el
  segundo apellido. «Dr.», «Dra.», «Klgo.» y «Klga.» se quitan del nombre porque la cambiarían.
- **Correo usado antes:** su clave, sesiones, pases, códigos y huellas se borran al crear. Están en la otra base y se confirman
  primero: si después fallara la clínica no queda el usuario, ese acceso viejo ya no existe y se puede reintentar.
- **Qué no hace:** no edita ni da de baja (segunda etapa), no marca `admin`, `museo` ni `tester`, no muestra ningún PIN y no crea
  cuentas de coordinación, aunque el rol sea Coordinación.

La página `/coordinacion/` es la «Lista antigua de TENS» (`tens.Persona`) y no da acceso a Kaptus.

## Respaldo diario (etapa 2, Tarea 7)

`manage.py kaptus_respaldo` (cron 03:45, `despliegue/crontab.txt`) respalda **dos bases**, la de TENS (`default`) y, si hay
`DATABASE_RCE_URL`, la clínica (`rce`), cada una por su cuenta. Vuelca la base (`mariadb-dump
--defaults-file=~/.my.cnf --single-transaction`; con SQLite, `iterdump`), exige la marca final del volcado,
lo comprime, lo cifra con `age -R` (solo llave pública en el servidor) y lo sube con `rclone` a
`KAPTUS_RESPALDO_REMOTO` como `diarios/AAAA-MM-DD.sql.gz.age` (y a `mensuales/AAAA-MM` el día 1 o si falta el del
mes), con su `.huella.json` sin cifrar (conteos y sha256 de pk). Verifica el tamaño subido, rota (30 diarios, 12
mensuales) y recién ahí escribe `RESPALDO_EN` (lo muestra `/salud`). Cualquier falla sale con código ≠ 0 y stderr
al correo del cron, sin subir ni rotar. `--solo-local` cifra a `~/kaptus-data/predeploy/` (respaldo previo al
despliegue). `manage.py kaptus_huella` imprime la huella de la base en JSON. El ensayo de restauración está en
`despliegue/RESTAURAR.md`.

- **La base clínica** va a `rce/diarios/rce-AAAA-MM-DD.*`, `rce/mensuales/rce-AAAA-MM.*` y, en predeploy, `rce-<fecha>.*`.
  Los de TENS conservan su nombre de siempre. Cada base tiene sus 30 diarios y 12 mensuales. Si falla una, la otra se
  respalda igual, y la corrida sale con código ≠ 0 diciendo cuál.
- **Credencial de la clínica:** `KAPTUS_RESPALDO_MYCNF_RCE` (600); vacío usa `KAPTUS_RESPALDO_MYCNF`, que solo sirve si ese
  usuario también lee la base clínica (`GUION.md`, 0.5.1).
- **`/salud`:** `respaldoEn` es el más viejo de los dos (`RESPALDO_EN` y `RESPALDO_RCE_EN`), o `null` si falta uno, y
  `respaldo` dice `ok`, `falta` o `viejo` (más de 26 h). No cambian `ok`: el vigía no mira el respaldo.
- **Huella de la clínica** (`kaptus_huella --base rce`): sin `rce_x_registro_acceso` ni `rce_x_tarea_espejo`, que crecen solas
  mientras alguien usa la pantalla y harían fallar el respaldo por «la base cambió». En el volcado sí van, y
  su conteo se informa en `aparte`. Cada hoja lleva además `contenido` (sha256 de sus `x_huella`): una corrección durante
  el volcado no lo hace fallar, pero esa hoja queda marcada y solo se comparan sus filas. `--comparar ARCHIVO` la contrasta
  con una guardada.
- **El respaldo no trae las llaves** `RCE_LLAVE_IDENTIDAD` y `RCE_LLAVE_HUELLA_RUT`: sin su copia, los nombres y RUT de un
  respaldo restaurado no se recuperan (`GUION.md`, 0.5.2).
- **Llave pública fijada en el repo.** `servidor/despliegue/kaptus-respaldo.age.pub` (ajuste
  `KAPTUS_RESPALDO_DESTINATARIO_FIJADO`) lo agrega **Manuel con un PR**, con su llave pública de age (no es
  secreta). Mientras no exista, `kaptus_respaldo` (también con `--solo-local`) falla sin respaldar nada. El
  destinatario del servidor (`KAPTUS_RESPALDO_DESTINATARIO`) debe traer exactamente las mismas líneas `age1…`; si
  difiere, falla: así un respaldo cifrado con otra llave no llega a existir.
- **El primer respaldo real exige el ensayo completo de `RESTAURAR.md`** (Tarea 9, Paso 9) antes de dar el
  respaldo por bueno.
- **Programas en el servidor:** `age` y `rclone` no están en el PATH del cron. En `~/kaptus-app/.env` van
  `KAPTUS_RESPALDO_AGE=~/gestor-offsite/bin/age`, `KAPTUS_RESPALDO_RCLONE=~/gestor-offsite/bin/rclone` y
  `KAPTUS_RESPALDO_RCLONE_CONF=~/kaptus-respaldo/rclone.conf` (se pasa como `--config`; `RCLONE_CONFIG` también
  llega a rclone si está en el entorno).
- **Papelera de Drive:** `rclone deletefile` en Drive manda lo rotado a la papelera, que sigue ocupando cuota.
  En la sección del remoto de `rclone.conf` va `use_trash = false` para que se borre de verdad.
- Cada corrida toma un candado (`~/kaptus-data/tmp/.candado`): dos respaldos a la vez no corren. Con el candado
  tomado, borra los restos `respaldo-*` y `volcado*` de una corrida que murió (podían ser un volcado en claro).
  Además, exige un `CREATE TABLE` por cada tabla de la huella (un `.my.cnf` que apunta a otra base también trae la
  marca de fin).

## Producción (etapa 2)

Se publica en la cuenta DirectAdmin **`kaptus`** (alias SSH `kaptus-hosting`, `/home/kaptus`, servidor
`da006.servidoresph.com`: CloudLinux, LiteSpeed y el selector de Python con Passenger, Python 3.13, MariaDB 11.4),
con la dirección `kaptus.kaironda.com` (subdominio prestado de Kaironda, decisión de Manuel del 11-dic-2026; ver
«Valores del host nuevo» en el guion). Primer despliegue hecho el 11-dic-2026 (8e783e2); el certificado aún no
estaba emitido ese día.
La app publicada sigue hablando con la cuenta vieja (`kaptus.ficli.nexsecure.cl`) hasta el paso «Cambio de la
dirección de la app» del guion. El paso a paso, con cada comando y su salida esperada, está en
[`despliegue/GUION.md`](despliegue/GUION.md). Solo se despliega lo mergeado en `main`, con respaldo previo.

| Qué | Dónde |
|---|---|
| Código (raíz de la app del selector) | `~/kaptus-app`; `VERSION` trae el commit corto que muestra `/salud` |
| Secretos y ajustes | `~/kaptus-app/.env` (600, lo carga Manuel; ninguna variable en el panel del selector) |
| Python | virtualenv del selector `~/virtualenv/kaptus-app/3.13` |
| Base | MariaDB `kaptus_kaptus` (`utf8mb4_unicode_520_ci`) por socket local; credencial del respaldo en `~/.my.cnf` (600). La clínica, `kaptus_rce` (`GUION.md`, 0.5.1) |
| Datos, log del cron y temporales | `~/kaptus-data` (`cron.log`, `tmp/`, `paquetes/`) |
| Respaldos previos al despliegue | `~/kaptus-data/predeploy/` (base cifrada y `codigo-<fecha>.tar.gz`) |
| Llave pública de age y `rclone.conf` | `~/kaptus-respaldo/` |
| Tareas programadas | `despliegue/crontab.txt`, agregado al crontab sin tocar las líneas que ya tenga la cuenta |
| Vigía de caídas | Apps Script vinculado a una planilla de Manuel (`backend/kaptus-vigia/`) |

```bash
bash servidor/despliegue/empaquetar.sh <commit> [carpeta]   # kaptus-<commit>.tar.gz + .sha256 (en el Mac)
cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate --noinput   # en el servidor
cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py check --deploy
touch ~/kaptus-app/tmp/restart.txt                          # reinicia la app de Passenger
curl -sS https://<D>/salud                                   # version = commit desplegado
```

`empaquetar.sh` toma `servidor/` del commit con `git archive` (solo archivos versionados) y agrega
`servidor/VERSION`; falla si el commit no existe o si el paquete trae `.env`, `*.sqlite3`, `.venv` o
`__pycache__`. En el servidor se extrae con `--strip-components=1`. La prueba es `tens/pruebas/test_empaquetar.py`.

**Variables nuevas de la etapa 2** (todas en `.env.example`): `KAPTUS_IP_CABECERA` y `KAPTUS_HTTPS_CABECERA`
(empiezan vacías y se fijan con las comprobaciones de `GUION.md`), `KAPTUS_URL_PUBLICA`
(`https://<D>`) y las `KAPTUS_RESPALDO_*` (sección «Respaldo diario»). En producción
`DEBUG` y `KAPTUS_ENSAYO` van vacías.

**Diferencias de la etapa 2** (ver «Diferencias deliberadas con Logica.gs»): 6, límite de intentos con
`OCUPADO_REINTENTAR`; 7, `/salud` ampliada con `503`; 8, roles `TENS`/`COORDINACION` y administrar solo en
`/coordinacion/` con segundo factor; 9, semilla TOTP en claro en la base (**aceptada por Manuel el 9-dic-2026**).

## Ensayo y paridad con Logica.gs
```bash
cd servidor
.venv/bin/python manage.py tens_ensayo      # HOST=127.0.0.1 PUERTO=8791; base temporal, datos ficticios
cd .. && npm run tens:paridad                 # Node (Logica.gs) contra Django; -- --ver para un resumen por paso
```
`tens_ensayo` usa `kaptus/settings_ensayo.py` (manage.py lo elige solo para ese comando): nunca la base real ni
`DATABASE_URL`; la llave «ensayo» y la pimienta de ensayo las pone el propio comando. Escenarios en
`servidor/paridad/escenarios/*.json`. Resultado esperado: 5/5 IGUAL y 6 diferencias declaradas.

Personas de ensayo (como el servidor de Node): `tens1@ensayo.cl`, `tens2@ensayo.cl` y `tens3@ensayo.cl`
(«TENS Tres (ensayo)», turno T3), PIN 1234, ya activadas; seis camas `pid-01`…`pid-06`. Rutas de control:
`POST /_ensayo/censo`, `/_ensayo/reloj`, `/_ensayo/apagar-censo`, `GET /_ensayo/registros` y
`GET /_ensayo/pertenencias` → `{ok:true, pertenencias:[…]}`: la hoja PERTENENCIAS en orden de llegada con sus 15
columnas **incluido `correo`** (solo ensayo; nunca va a los teléfonos), `previo` `null` si no había, `entrega` como
texto JSON o `""`, `recibe` `""` si falta y booleanos, como `almacen.leer("PERTENENCIAS")`. El escenario
`pertenencias.json` ejercita crear, editar, conflicto `VERSION`, `RUT` (con y sin puntos, con K, guion `–`),
`FORMATO`, `LARGO`, `PACIENTE`, `SIN_LISTA`, `EN_CENSO`, entrega anticipada (`LISTA_DISTINTA`, `RUT` en `recibe`
y en `a`), `CERRADA`, `EGRESADO`, entrega al egreso, idempotencia, el teléfono sin el campo y el `GET` final; el
comparador pide esa ruta por GET y trata el `en` de las pertenencias como hora del servidor (marcador, como
`recibidoEn`).

## Punta a punta: la app de TENS contra Django
Playwright no se instala en el repo; se toma de una copia que ya exista y se pasa por `NODE_PATH`.
```bash
npm ci
npm run build && npm run build:tens
# Con Playwright instalado globalmente:
E2E_TENS_SERVIDOR=django NODE_PATH=$(npm root -g) npm run e2e:tens
# Sin Playwright global: NODE_PATH apunta a cualquier node_modules que ya tenga Playwright
E2E_TENS_SERVIDOR=django NODE_PATH=/ruta/a/otro-proyecto/node_modules npm run e2e:tens
```
Sin `E2E_TENS_SERVIDOR`, la misma prueba corre contra el servidor de Node (`scripts/tens-servidor-ensayo.cjs`).
Con `django` levanta `servidor/.venv/bin/python servidor/manage.py tens_ensayo` con las mismas `PUERTO`, `HOST` y
`TZ`, espera a que responda y lo detiene al terminar. Ambos servidores dan hoy los mismos 37 puntos OK, 0 FALLA
(9-dic-2026, con las pertenencias de la sección «PRD §9»; la escritura de «otra persona» entra como `tens3`).
Ningún punto de la e2e depende del rechazo `PACIENTE` de los registros (no el de las pertenencias), así que no hay punto que difiera por la diferencia 1.

## Base clínica del RCE-KINE: modelo y traslado (mudanza, etapa 2)

Plan: `docs/superpowers/plans/2026-12-10-mudanza-etapa-2-modelo-y-traslado.md`. Diseño:
`docs/superpowers/specs/2026-12-09-mudanza-rce-kaptus-django-design.md` (6.2, 6.3 y 6.7).

**Estado: construido y probado solo con datos inventados.** La etapa 0 de la mudanza (visto bueno de Diego y de
la jefatura) no está dada: ningún dato real entra a Django, a esta máquina ni al repo. Nada de esto está
desplegado.

La aplicación `rce` es la base de datos de cada elemento que guarda el RCE KINE 3.0:

- **Una tabla por hoja y una columna por columna, con los nombres de Diego** (38 tablas, 1.267 columnas). Los
  modelos se arman desde `rce/esquema/esquema_rce.json`, que se genera evaluando el `v2/esquema.gs` de Diego:

  ```bash
  node scripts/rce-extraer-esquema.cjs <ruta al RCE-KINE>/v2/esquema.gs <commit>
  ```

  Si Diego agrega una columna: regenerar, `python manage.py makemigrations rce` y commit. Las hojas del celular
  (`MOVIL_*`) y `PAUTAS_APLICADAS` no están en `esquema.gs`: van en `rce/esquema/esquema_extra.json`, a mano.
- Cada tabla es un **espejo de su hoja**: `fila` es el número de fila en la planilla. Lo que no calza con el tipo
  declarado (un «SI» en una columna booleana, una fecha en otro formato) deja la columna vacía y se guarda tal
  cual en `x_crudo`: no se pierde ni se arregla nada al trasladar. `x_desborde` guarda los textos cortos que no
  caben dentro de la fila en MariaDB (decisión 10, abajo). Las columnas que el esquema no conoce van
  cifradas en `x_extras`.
- **Nombre, RUT y número de ficha van cifrados** campo a campo (`rce/identidad.py`, lista en
  `rce.esquema.IDENTIDAD`), con una huella con llave del RUT para encontrar reingresos (`x_huella_rut`).
- **Base aparte de la de TENS**: alias `rce` (`DATABASE_RCE_URL`), con enrutador. Sin esa variable no hay base
  clínica: `migrate` no crea ninguna tabla clínica y los comandos `rce_*` se niegan. Cuando exista, sus tablas se
  crean con `python manage.py migrate --database rce`.
- No se trasladan: llaves, secretos, pases y cachés de las Propiedades del script; las columnas de PIN; `REM_28`;
  `_llaves_para_rce`; `MOVIL_PENDIENTES_RCE` (tiene que llegar vacía o el traslado se frena).

### Ensayo de traslado (el comando único)

```bash
cd servidor
DEBUG=true .venv/bin/python manage.py rce_ensayo_traslado --inventados
```

Hace todo de una vez: comprueba que la base de ensayo esté **vacía**, crea las tablas, carga la exportación,
corre las comprobaciones, **repite la carga** (no debe cambiar nada), vuelve a comprobar, **borra todas las
tablas** y escribe que la base quedó vacía. Termina en `RESULTADO DEL ENSAYO: LIMPIO` o sale con error.

- `--inventados` genera y usa el juego de datos inventados (`rce/inventados.py`, con los casos raros del mapa).
  Con una exportación propia: `rce_ensayo_traslado <carpeta>`.
- La base de ensayo es `DATABASE_RCE_ENSAYO_URL` (una base vacía creada en el panel: en hosting compartido no se
  crean ni eliminan bases por SQL). Sin esa variable usa un SQLite temporal, que se elimina.
- Se niega si la base de ensayo ya tiene tablas o si es una base configurada del servidor. Usa llaves de cifrado
  de un solo uso. El informe **no trae valores de celdas**: solo hoja, fila, columna y cuentas.
- `--informe archivo.txt` guarda el informe; `--muestra N --semilla S` compara celda por celda solo N filas por
  hoja (por defecto, todas); `--ignorar-hoja HOJA` declara una hoja de la planilla que no se traslada.

Las comprobaciones (6.7): hojas, filas por hoja, filas por episodio, huella por episodio con sus evoluciones,
suma de cada columna numérica, celda por celda, censo de camas, huérfanas y propiedades. Además lista las
**diferencias declaradas**, que no fallan: celdas fuera de tipo, columnas desconocidas o faltantes, hojas que no
se trasladan, evoluciones con (episodio, `TURNO_KEY`) repetido. **No compara indicadores ni REM**: eso llega con
las reglas clínicas (etapa 4) y lo dice en cada corrida.

Los pasos sueltos, sobre la base clínica configurada (alias `rce`):

```bash
DEBUG=true .venv/bin/python manage.py rce_exportacion_inventada /tmp/exportacion-inventada
DEBUG=true .venv/bin/python manage.py migrate --database rce
DEBUG=true .venv/bin/python manage.py rce_trasladar /tmp/exportacion-inventada
DEBUG=true .venv/bin/python manage.py rce_comprobar /tmp/exportacion-inventada
```

### El traslado se niega si el equipo ya trabaja en Django (14-dic-2026)

Decisión de Manuel: el traslado deja la base igual a la planilla, incluso borrando, así que después del corte no puede
correr. Código: `rce/traslado/bloqueo.py`; pruebas: `rce/pruebas/test_bloqueo_traslado.py`. Se niega, sin cambiar nada, si:

1. está la **marca del corte** (tabla `rce_x_equipo_en_django`, migración `rce.0011`, que solo la crea vacía). La pone
   `rce_equipo_en_django --marcar` (GUION, «La marca del corte») y ningún comando la quita;
2. el espejo está encendido o tiene cola;
3. hay filas en una tabla que solo llena Django: la cola del celular, los egresos aplicados o el repuesto de la bitácora;
4. **algo cambió después del último traslado.** Cada corrida guarda en `CorridaTraslado.resumen["rastro"]` una huella por
   hoja de lo que cargó; agregar, corregir o borrar una fila la cambia. Sin una corrida con rastro, las hojas tienen que estar vacías.

Lo comprueba `carga.trasladar`, no el comando: rige para todo el que la llame, dentro de la transacción de la carga y con el
candado `movil` tomado, que es el de toda escritura. El ensayo corre en su propia base vacía y no se entera.
`rce_equipo_en_django` muestra la base y todas las razones, no solo la primera. Si alguien entra a mirar justo durante la
carga, la base puede elegir deshacerla: no queda nada a medias y el comando dice que se repita.

No cuentan, para que se pueda repetir el traslado después de entrar a mirar y antes de abrir: `AUDIT_LOG`,
`MOVIL_AUDITORIA`, el registro de accesos y el aviso «se publicó la versión…» que agrega solo el sistema al abrir la pantalla. Una
repetición borra esas líneas de bitácora de Django, como hasta ahora. **Con las escrituras cerradas (`RCE_SOLO_LECTURA=1`) ninguna
lectura cambia el rastro:** dos que sí escribían ya no lo hacen en esa ventana. GENERAR_REM responde el informe sin dejar la fila
del mes en ESTADISTICAS_REM, y el celular no baja las correcciones del RCE (las pide al abrir, desde el mismo punto). Con las
escrituras abiertas las dos escriben como siempre, y entonces sí cuentan. Un cambio clínico siempre toca otra hoja (la prueba recorre el catálogo entero).

Límites: un cambio de clave o de PIN vive en la otra base y no se detecta solo (para eso está la marca). Una migración que
reescriba `x_huella`, o cambiar `RCE_LLAVE_HUELLA_RUT`, hace que se niegue sin que nadie haya escrito: es el lado seguro. El
caso excepcional no tiene `--forzar`: GUION, «Trasladar otra vez cuando ya hay datos de Django».

### Formato de la exportación (`rce-exportacion/1`)

Una carpeta con `manifiesto.json` (`formato`, `generado_en`, `origen`, `hojas: {HOJA: {archivo, filas}}`), un
`HOJA.json` por hoja (`{"hoja": …, "valores": [[…], …]}`) y, opcional, `PROPIEDADES.json`. `valores` es lo que
entrega la API de Google Sheets (`values.get` con `UNFORMATTED_VALUE`): todas las filas con las de encabezado,
celdas de texto, número o booleano, filas recortadas a la derecha. Las columnas se ubican por el nombre del
encabezado. La planilla real se exporta con `rce_exportar_planilla` (abajo).

### Exportar la planilla real (`rce_exportar_planilla`)

```bash
cd servidor
.venv/bin/python manage.py rce_exportar_planilla ~/kaptus-data/tmp/exportacion-AAAA-MM-DD
```

Lee la planilla con la API de Google Sheets en **solo lectura** (alcance `spreadsheets.readonly`) con una cuenta de
servicio, y escribe la carpeta en formato `rce-exportacion/1`: `manifiesto.json` y un `HOJA.json` por hoja
(`spreadsheets.get` para la lista de hojas, `values.get` con `UNFORMATTED_VALUE` por hoja). Lógica en
`rce/traslado/planilla.py`; las funciones que escriben el formato están en `rce/traslado/lector.py` y las comparte
con `rce_exportacion_inventada`. Sin dependencias nuevas: el JWT se firma con `cryptography` y las peticiones van
con `urllib.request`.

- Variables (`.env`): `RCE_PLANILLA_ID` (el id de la planilla) y `RCE_PLANILLA_CREDENCIAL` (ruta del JSON de la
  cuenta de servicio). Se niega si falta alguna, si el archivo no existe, si tiene permisos más abiertos que 600 o
  si está dentro del código. La credencial la carga Manuel; Diego comparte la planilla en **solo lectura** con el
  correo de la cuenta de servicio.
- La carpeta de salida nace 700 (puesto antes de la primera escritura) y cada archivo 600. Su carpeta padre debe
  existir (no se crean padres). Se niega si ya existe y no está vacía, o si cae dentro del código desplegado
  (BASE_DIR, la raíz de la app si BASE_DIR es `servidor/`, y todo `~/kaptus-app`) o de lo que sirve el sitio
  (`~/domains`, `~/public_html` y toda ruta con un componente `public`, `public_html`, `htdocs` o `www`).
- Si algo falla, borra lo que alcanzó a escribir; la carpeta entera solo si la creó este proceso (si otro la crea
  en el mismo instante, no la usa ni la borra). Un `SIGKILL` (o un corte del servidor) no deja limpiar y puede
  dejar la carpeta a medias: por eso el guion la borra con `rm -rf` y comprueba que no queda **siempre**, salga
  como salga el comando.
- Las hojas que no son de celdas (gráficos, conectores de datos: `sheetType` distinto de `GRID`) se saltan y se
  nombran en la salida («Hojas saltadas (no son de celdas): …»).
- No sigue redirecciones (urllib reenviaría la cabecera `Authorization`): un 3xx es un error limpio.
- Una excepción inesperada sale solo con el nombre de su clase, sin mensaje ni traceback (podrían traer datos).
- La salida trae solo nombre de hoja, filas y totales: nunca valores de celdas, el token, la credencial ni la URL.
  Un error de Google sale con su código HTTP y la hoja, sin el cuerpo de la respuesta. Cada petición espera hasta
  60 s; 429 y 5xx se reintentan hasta 4 veces (1, 2, 4 y 8 s); 403 y 404 fallan de inmediato.
- `PROPIEDADES.json` **no se escribe**: la API de Sheets no entrega las Propiedades del script (el comando lo dice
  en su salida y el ensayo las da por vacías).
- Después: `rce_ensayo_traslado <carpeta>` y borrar la carpeta (ver «Ensayo de traslado con copia real» en
  `despliegue/GUION.md`).

### Espejo hacia la planilla (`rce_espejo`, diseño 6.8)

Después del corte el equipo escribe en Django; el espejo copia cada fila escrita a la planilla de Google, para poder
volver al Apps Script de Diego sin perder nada. **Nace apagado** (`RCE_ESPEJO` vacío: ni una consulta de más) y **nunca
escribió en la planilla real**. Pasó dos ensayos contra Google el 12-dic-2026 (tabla del GUION), además de las pruebas
contra una planilla en memoria (`rce/pruebas/planilla_falsa.py`). Cómo se enciende, se vigila y se usa al volver atrás: `despliegue/GUION.md`, «Espejo hacia la planilla».

**Cómo funciona.** `rce/logica/repo.py` es el único que escribe hojas (`insertar`, `escribir_fila`, `borrar_filas`; lo
vigila `rce/pruebas/test_espejo_cola.py`). Con el espejo encendido cada escritura deja una tarea en `rce_x_tarea_espejo`
(migración `0007`) **en su misma transacción**, la abra o no quien llama: si la base no acepta la tarea, la escritura tampoco queda.
`manage.py rce_espejo` (cron de cada minuto) lee esas filas de la base, las escribe **enteras en su mismo número** de
fila, las relee y borra solo las tareas que había leído. Repetir da lo mismo; lo que llega entremedio queda en la cola.

| Comando | Qué hace | Código de salida |
|---|---|---|
| `rce_espejo` | copia lo pendiente, hasta 50 peticiones por corrida; con una corrida en curso, no hace nada | 1 si alguna fila falló o Google no respondió |
| `rce_espejo --ahora` | ídem, sin esperar el turno de las filas que fallaron | ídem |
| `rce_espejo --estado` | destino, filas pendientes, antigüedad de la más vieja y errores; no llama a Google | 0 vacía y destino real · 1 quedan filas · 2 espejo apagado · 3 el destino no es la planilla real (`RCE_PLANILLA_ID`), no se sabe, o cambió |
| `rce_espejo --comprobar` | toda la base contra toda la planilla, celda por celda, con permiso de solo lectura; lista además las filas en blanco al medio | 1 si hay diferencias |
| `rce_espejo --pisar HOJA FILA` | escribe una fila que salió `FILA_AJENA`, después de que una persona la miró | 1 si no se pudo |
| `rce_espejo --descartar-ensayo FIN_DEL_ID` | borra la cola y el destino que dejó un ensayo | 1 si se niega |

Ninguno muestra valores: hoja, fila, columna, cuentas y códigos.

**Variables:** `RCE_ESPEJO`, `RCE_ESPEJO_PLANILLA_ID` y `RCE_ESPEJO_CREDENCIAL` (JSON de la cuenta de servicio, permisos
600, fuera del código). Son propias: si faltan se niega, nunca usa las del lector. El lector sigue pidiendo solo lectura.

**Destino.** `RCE_PLANILLA_ID` es siempre la planilla **real**; el espejo la usa solo para comparar. La corrida,
`--comprobar` y `--estado` dicen a qué planilla apuntan (título y 6 últimas letras del id) y si es la real.
`rce_x_destino_espejo` guarda a cuál fue la última escritura confirmada: por eso `--estado` lo sabe sin red, y el
trabajador se niega a seguir si el id cambió con la misma cola.

**Códigos de error de una fila** (espera 2, 4, 8… minutos hasta una hora, o hasta que llegue otra escritura suya; las demás siguen):

| Código | Qué pasó | Qué se hace |
|---|---|---|
| `FILA_AJENA` | la planilla trae ahí algo que Django no escribió ni trasladó (alguien la editó, eliminó una fila o el Apps Script agregó una) | mirar la planilla; si corresponde, `--pisar` |
| `PIN_AJENO` | la fila es de una persona nueva y conserva el PIN de la anterior | vaciar a mano esas celdas de PIN |
| `ENCABEZADO`, `HOJA_NO_EXISTE` | los nombres de columna no son los del esquema, en su orden, o falta la hoja | corregir la planilla |
| `COLUMNA_SIN_LUGAR`, `DATO_SIN_ENCABEZADO` | dato de la base sin columna en la hoja, o al revés | corregir el encabezado |
| `RECHAZADA` | Google no acepta la fila (p. ej. una celda de más de 50.000 caracteres) | corregir el dato en Django |
| `NO_QUEDO_IGUAL` | se escribió y al releerla no es lo que se mandó | es un defecto: avisar |
| `FORMATO_FECHA` | un número cayó en una celda con formato de fecha y se lee como fecha (el Apps Script lo leería igual) | quitarle el formato a esa celda en la planilla; la fila sale sola |
| `BASE_ILEGIBLE` | la fila de hoy no se pudo leer de la base (llave distinta o dato dañado) | revisar la llave de identidad |
| `PREVIA_ILEGIBLE` | la fila se reescribió o borró en Django y la de antes no se podía descifrar: no se sabe si la planilla trae la propia | mirar la planilla y `--pisar` |

**Decisiones tomadas sin preguntar:**
1. **Una tarea por escritura, sin fundirlas.** Quien guarda solo agrega una fila a la cola; no se disputa nada con otro
   escritor ni con el trabajador, y borrar exactamente lo leído cierra la carrera «leí la fila» / «borré la tarea».
2. **La tarea guarda la huella con llave (HMAC) de la fila antes de la escritura.** No es un dato clínico y es lo que
   permite saber si la fila de la planilla es la propia: se exige que la planilla esté como estaba antes de alguna de
   las escrituras pendientes, o ya igual a la base. Comparar solo el id no detecta una edición a mano. Cuesta leer la
   fila anterior en cada escritura, solo con el espejo encendido.
3. **Ni RAW ni USER_ENTERED: `spreadsheets.batchUpdate` con `updateCells`**, que lleva el tipo de cada celda.
   USER_ENTERED interpretaría (`=1+1`, `007`, `2026-12-01`). RAW no, pero `updateCells` además entra entero o no entra,
   permite agregar filas físicas en la misma petición y no toca el formato. Diego escribe con `setValues` sobre columnas
   en formato `@` (`_forzarTexto`): texto queda texto y los números y booleanos conservan su tipo. Aquí se manda lo mismo.
4. **Se relee lo escrito** antes de sacar la tarea: si Google guardara otra cosa, la fila se queda en la cola y se ve.
5. **Fila borrada = fila en blanco, y al volver atrás se quita a mano.** Casi todas las lecturas de Diego filtran por
   cama, paciente, fecha o id y saltan una fila en blanco, pero **no todas**. Visto leyendo el código (0b22283, no
   corriéndolo) en las hojas donde Django borra:
   - **`ARCHIVO_PACIENTES`: sí se ve.** `obtenerArchivados` (`svc_camas.gs`) no descarta filas sin id: la pestaña
     Archivados mostraría un egreso fantasma, vacío, tras deshacer un egreso en Django.
   - **`REINTUBACIONES`:** la reparación manual de `mantenimiento.gs` que cruza cada reintubación con su evolución la
     listaría como «no se encuentra su evolución». Los indicadores, el REM y las estadísticas filtran por fecha.
   - `EVOLUCIONES`, `EVOLUCIONES_ARCHIVO`, `TIMELINE`, `PROCEDIMIENTOS`: no encontré una lectura que la muestre.
   - `MOVIL_*`: el lector del celular salta la fila cuyo JSON no se deja leer.

   El espejo no elimina filas: correría los números de las de abajo. `--comprobar` las lista (también las que ya estaban
   en blanco antes) y el guion las quita al final, con Django fuera. `mantenimiento.gs` elimina las que quedan entre el
   encabezado y el primer dato: **nunca con el espejo encendido**, por lo mismo.
6. **Las filas físicas nuevas copian el formato de la anterior**, como `insertRowsAfter`. Sin el formato `@`, el Apps
   Script convertiría «08:00» en una hora al volver.
7. **El orden entre filas no se garantiza, el contenido final sí:** cada fila va con su estado actual a su número.
8. **Las columnas que el esquema no conoce no se tocan ni se comparan** (Diego escribe solo `TOTAL_COLS`). La excepción
   es la fila eliminada: su apunte se borra con ella, como con el `deleteRow` de Diego; si quedara, se pegaría al
   registro que reutilice ese número. Una fila en blanco que solo tiene un apunte no se usa: `FILA_AJENA`.
9. **El espejo no frena una escritura clínica por no poder leer la fila anterior:** la escritura sigue y la tarea nace
   `PREVIA_ILEGIBLE`. Lo que sí la frena es que la base no acepte la tarea (p. ej. sin la migración `0007`): ahí la
   alternativa es perderla para la planilla sin que nadie se entere.
10. **Un número en una celda con formato de fecha** no se arregla solo (cambiar formatos de la planilla real a ciegas es
   peor): se nombra con `FORMATO_FECHA`.
11. **`--descartar-ensayo` se niega** si el espejo está encendido (siguen entrando escrituras), si el destino de ahora
   o el de la última escritura es `RCE_PLANILLA_ID`, si falta una de las dos variables, si el espejo nunca confirmó una
   escritura (nada ata la cola a un ensayo), si el destino cambió, o si la confirmación no es el final del id. Lo que
   **no** puede detectar: un corte hecho con la copia todavía puesta; de eso avisan `--estado` (código 3) y cada corrida.
12. `rce_trasladar` se niega con el espejo encendido o con cola: cargar la planilla encima borraría lo no copiado. Es una de
   las razones de «El traslado se niega si el equipo ya trabaja en Django».

**Qué NO cubre** (lo repone quien dice el guion de vuelta atrás):
- **Propiedades del script** (turnos asignados `ASIG_TURNO_*`, claves de coordinación, llaves, época y borrados del
  celular). La API de Sheets no llega a ellas.
- **PIN:** sus columnas no se leen, escriben ni vacían. Al volver rigen los PIN de antes del corte.
- **`MOVIL_PENDIENTES_RCE`:** la cola del enlace del celular vive en `rce_x_pendiente_rce`, no es una hoja del esquema.
- **Fotos** de fallas de ventiladores guardadas en el servidor, y las sesiones.

**Visto contra Google (12-dic-2026, planilla con pacientes inventados):** los números en columnas con formato `@` siguen
siendo números, los saltos de línea se conservan y 2.400 escrituras seguidas (1.819 filas) salieron en 2 corridas, 112 s,
sin 429 al escribir. Lo único que no queda igual es un entero que Google no guarda exacto (2^53+1): `NO_QUEDO_IGUAL`.
Dos veces una lectura no respondió en 60 s y la corrida salió con código 1; la siguiente la recuperó (causa sin
identificar). `--comprobar` tarda de 1 a 3 minutos. **Sin verificar:** lo que falta de la tabla del GUION.

### Decisiones tomadas sin preguntar (pendientes de Manuel y Diego)

1. D1 a D4 del diseño no están aprobadas: se aplicó «si se rechaza» (copias del nombre cifradas en cada tabla,
   396 columnas reales en evoluciones, viva y archivo en dos tablas, sin restricción de unicidad).
2. Indicadores y REM no se comparan en esta etapa.
3. La conversión es estricta: nada se normaliza al trasladar; lo raro queda en `x_crudo` y se cuenta.
4. `uuid` y `email` se guardan como texto (hay episodios provisorios `rce-<pid>`).
5. Fechas de la planilla real (`rce_exportar_planilla`): con `UNFORMATTED_VALUE` Google entrega las celdas que
   guarda como fecha como número de serie, pero el traslado espera `AAAA-MM-DD` para el tipo `fecha`
   (`rce/traslado/conversion.py`) y eso es lo que da el Apps Script (`valorCelda` de `scripts/rce-oraculo.cjs`, que
   usa `scripts/ensayo-corte.cjs` al exportar). Cada hoja se lee **dos veces**, con `dateTimeRenderOption`
   `SERIAL_NUMBER` y `FORMATTED_STRING`: las celdas que difieren tienen formato de fecha, hora o duración. Solo se
   toma por fecha un número de serie entre **1900-03-01 y 2100-12-31** (revisión del PR #90): un día entero se
   escribe `AAAA-MM-DD` (exacto, sin pérdida) y uno con hora queda como número de serie. Fuera del rango queda el
   número y se cuenta aparte («celdas con formato de fecha fuera de rango, dejadas como número»): así una hora
   `00:00:00` (serie 0) o una duración `24:00:00` (serie 1) no se vuelven «1899-12-30/31». El piso 1900-03-01
   (serie 61) deja fuera horas y duraciones de hasta 60 días, cubre de sobra las fechas de nacimiento de los
   pacientes más antiguos (1920 o antes) y es el primer día en que Sheets y Excel numeran igual; el techo 2100 no
   lo pasa ninguna fecha clínica. Nada se pierde: lo que no es `AAAA-MM-DD` el traslado lo guarda en `x_crudo` y lo
   cuenta como fuera de tipo. No se usa `FORMATTED_STRING` solo porque depende del formato de cada celda
   (`01/08/2026`) y puede esconder la hora. Si otra celda difiere entre las dos lecturas, la planilla cambió
   mientras se leía y el comando se niega. Límite: una duración entera de más de 60 días se escribiría como fecha
   (no se espera en la planilla; sin verificar contra la real).
5. Pases del teléfono y claves de coordinación no se trasladan (son credenciales).
6. También se cifran `COD_HOSPITAL` y `MOVIL_REFERENCIA.dato`.
7. El ensayo recibe una base vacía y la devuelve vacía; no crea ni elimina la base.
8. No hay aplicación `identidad` aparte: sin D1 no hay tabla de personas.
9. Las hojas «Histórico <año>» no entran: nadie las ha visto.
10. **Tope de fila de MariaDB** (hallazgo del CI): el diseño dice que las 396 columnas reales de evoluciones
    «MariaDB lo soporta». La tabla se crea y las filas normales entran, pero una fila con casi todas sus columnas
    de texto llenas con textos de 21 a 40 bytes pasa el tope de InnoDB (8.126 bytes por fila) y MariaDB la
    rechaza. Para que el traslado nunca se frene por eso, los textos cortos que sobran se guardan sin pérdida en
    `x_desborde` y el informe los cuenta. Es un argumento a favor de aprobar D2 (columnas de uso frecuente
    propias y el resto en JSON).

11. `COD_PACIENTE` y `PAC_COD` quedan **sin cifrar**: el mapa de datos los marca como identificables, pero el
    diseño cifra nombre y RUT. Cifrarlos impide buscar por ellos. **Lo decide Manuel.**
12. El traslado **se niega** si falta una hoja del esquema o si la planilla trae una hoja desconocida (hay que
    declararla con `--ignorar-hoja`), y no deja ignorar una hoja del esquema: así ninguna tabla queda vacía por
    un descuido con las comprobaciones en limpio.

Pendiente conocido: no hay todavía un comando para **cambiar la llave de identidad** (volver a cifrar con una
llave nueva). Hoy, con otra llave, el traslado se detiene con error en vez de mezclar cifrados.

### Qué falta y solo se puede hacer con datos reales (después de la etapa 0)

- Crear en el panel de la cuenta `kaptus` las bases `kaptus_rce` y `kaptus_rce_ensayo` (el panel antepone `kaptus_`), y cargar `DATABASE_RCE_URL`,
  `DATABASE_RCE_ENSAYO_URL`, `RCE_LLAVE_IDENTIDAD` y `RCE_LLAVE_HUELLA_RUT` (las carga Manuel).
- Tres ensayos limpios sobre copias reales, en el servidor, en días distintos.
- Mirar cuántas celdas caen en `x_crudo` y decidir con Diego qué se normaliza; confirmar los formatos reales
  de fecha y hora.
- Revisar `TURNOS`, `IMPORTAR` y las «Histórico <año>»; vaciar `MOVIL_PENDIENTES_RCE`.
- Comparar indicadores y REM contra el simulador de Diego.

## Puerta del celular de kinesiología (`movil/`)

Mudanza etapa 4, bloque 1. Plan: `docs/superpowers/plans/2026-12-10-mudanza-etapa-4-contrato.md`. Inventario del
contrato: `docs/superpowers/specs/2026-12-10-inventario-acciones-rce/A-celular.md`.

### Qué atiende
- Una sola dirección: `GET|POST /movil/exec`. Atiende el contrato de `v2/svc_movil.gs` + `webapp.gs` de Diego, sobre
  la base clínica (alias `rce`).
- Sin el alias `rce` (producción de hoy, sin `DATABASE_RCE_URL`) responde `SIN_BASE_CLINICA` y nada más a quien trae
  una llave válida; sin llave válida, `PUERTA_CERRADA`.
- Con la llave de la app: `login`, `definirPin`, `sincronizar` (hojas `MOVIL_EPISODIOS/CONTROLES/EVENTOS/APK` y
  `paraRce`), lectura incremental (`GET ?token&desde`), dotación (`GET ?recurso=dotacion`) y las acciones que pasan
  al RCE: `historias`, `inventario`, `ubicarEquipos`, `ingresoRce`, `egresoRce`, `altaEquipo`, `fichaEquipo`,
  `misCamas`, `guardarHistoria`.
- Con la llave de la app y además el **pase** del login (tanda 2 del porte de Diego, 0b22283): las pautas IAAS
  (`pautaGuardar`, `pautaListar`, `pautaAnular`; tabla `PAUTAS_APLICADAS`) y la 🛡️ auditoría de administradores
  (`auditoriaLeer`). Ver «Pase, pautas y auditoría (tanda 2)» más abajo.
- Con la llave de estación (el PC): `guardarReferencia`, `purgarReferencia`, `GET ?recurso=referencia` y, con la sesión exigida,
  `leerReferencia` (lo mismo por POST).
- `registrarLlaves` y `registrarEstacion` responden siempre `REGISTRO_CERRADO`.
- El enlace con el RCE es interno (no hay HTTP entre los dos). Lo enciende la fila de CONFIG `KAPTUS_ENLACE_ACTIVO`.
  `sincronizar` pasa `paraRce` a `rce/logica/kaptus_lote.py` (`desdeKaptus`); las acciones sueltas van a
  `rce/logica/kaptus_acciones.py`. Lo que no entra queda en la cola `MOVIL_PENDIENTES_RCE`.
- Código: `movil/` (puerta, ingreso, registros, acciones, enlace, accesos, dotación) y `rce/logica/` (`repo`,
  `fechas`, `config`, `candado`, `auditoria`, `ids`, `js`, `camas`, `equipos`, `turnos`, `kaptus_lote`,
  `kaptus_acciones`).

### Cómo se prueba
```bash
cd servidor
.venv/bin/pytest -q movil/ rce/pruebas/test_logica_*.py   # la puerta y la lógica del RCE
.venv/bin/pytest -q movil/pruebas/test_paridad.py          # los 19 escenarios contra las grabaciones
```
- La paridad repite cada escenario de `paridad/movil/escenarios/` contra `/movil/exec` y lo compara con lo que grabó
  el oráculo (el código real de Diego en Node). Detalle en `paridad/movil/LEEME.md`.
- Comprobar que el oráculo sigue dando lo mismo (desde la raíz del repo; necesita el clon de RCE-KINE en
  `RCE_KINE_DIR`, por defecto `~/Developer/RCE-KINE`):
  ```bash
  npm run movil:oraculo -- comprobar
  ```
  Sale con código 1 si alguna grabación cambió (por ejemplo, porque Diego cambió su código).
- Regrabar, solo si el cambio de Diego es aceptado: `npm run movil:oraculo -- grabar` y volver a correr la paridad.
- Las pruebas `solo_mariadb` corren con `KAPTUS_PRUEBAS_DB=mysql://…` (como el trabajo de CI).
- Los cinco puntos de «En qué fijarse al revisar» del plan tienen su prueba en `movil/pruebas/test_revision.py`.
- `movil/pruebas/test_leeme.py` falla si esta sección deja de nombrar una diferencia o una regla.

### Variables nuevas
Solo los nombres (los valores los carga quien despliega; ver la tabla de variables y `.env.example`):
`MOVIL_LLAVE_HASH`, `MOVIL_LLAVE_ESTACION_HASH`, `MOVIL_PIMIENTA`, `MOVIL_EXIGIR_SESION`, `MOVIL_PRIMER_PIN`, `MOVIL_SIN_LLAVE`, `MOVIL_CODIGO_CORREO`, `MOVIL_SMTP_*`, `MOVIL_CORREO_REMITENTE`, `MOVIL_HUELLA`, `MOVIL_HUELLA_ORIGEN`, `MOVIL_PC_RESPALDO`, `MOVIL_RESPALDO_DIAS_EGRESO`, `MOVIL_CONTROLES_DESDE_INGRESO`. Usa además las que ya
existían: `DATABASE_RCE_URL`, `KAPTUS_ORIGENES`, `KAPTUS_IP_CABECERA`. `RCE_KINE_DIR` es solo del oráculo.

### Registro de accesos (diseño 6.3)
Cada petición cuya respuesta entrega nombre o RUT de un paciente deja **una** fila en `rce.RegistroAcceso`
(`rce_x_registro_acceso`, base clínica): `en` (la hora de la petición), `quien` (correo de la sesión; si no hay, el
`correo` del cuerpo; si no, vacío), `desde` (el origen de `tens.vistas.origen_de`, nada más), `accion` y `episodios`
(los `PATIENT_ID` que salieron). Código: `movil/accesos.py` y `puerta._con_registro`. Pruebas: `movil/pruebas/test_accesos.py`.
- Entregan identidad: `historias` (`pacientes[]` con nombre o RUT) e `ingresoRce` (`paciente{nombre, rut}`, también
  con `sin_cambios`), las dos solo con sus interruptores encendidos. Si el censo del RCE no trae el episodio de una cama, se anota `cama:N`.
- No la entregan: `egresoRce`, `guardarHistoria` (el texto vuelve anonimizado), `inventario`, `ubicarEquipos`,
  `altaEquipo`, `fichaEquipo`, `misCamas`, `sincronizar`, la lectura, la dotación (nombres del personal, no de
  pacientes) y `login`. El nombre provisorio «Sin nombre · cama N» no cuenta como nombre.
- `?recurso=referencia` no se registra: devuelve el bloque cifrado en el PC, no nombre ni RUT en claro.
- Sin nombre ni RUT en la respuesta (interruptores apagados, cama vacía, error) no hay fila.
- Si la fila no se puede escribir, la petición responde `ERROR_INTERNO` y la identidad no sale. Lo que la acción ya
  escribió en el RCE queda (un reintento de `ingresoRce` responde `sin_cambios` y sí queda registrado).
- La paridad no lo ve: el volcado final solo trae hojas del RCE y del celular.

### Decisiones tomadas sin preguntar (puerta del celular)
Las nueve de la sección 6 del plan (todas se pueden revertir):

1. **Plan 1.** La sesión del teléfono se emite pero no se exige: `login` devuelve `sesion` y `vence`; con
   `MOVIL_EXIGIR_SESION` encendido se exige. Apagado hasta que la app la mande (bloque 5). El bloqueo a los 5 fallos
   y el límite de intentos rigen desde ya.
2. **Plan 2.** El PIN no se muda: vive en `movil.Credencial` (hasher de Django más `MOVIL_PIMIENTA`). En el corte
   cada persona define su PIN de nuevo. El hueco del primer PIN ya no queda para el bloque 4: lo cierra la
   decisión 22 (PIN temporal de coordinación).
3. **Plan 3.** `registrarLlaves` y `registrarEstacion` responden `REGISTRO_CERRADO`: las llaves van al `.env`.
4. **Plan 4.** D5 (rol que el sistema no reconoce) no se aplica: el servidor solo trata distinto al médico, como hoy.
5. **Plan 5.** Los interruptores `KAPTUS_NOMBRES_CELULAR` y `KAPTUS_RUT_CELULAR` valen apagado si falta su fila.
6. **Plan 6.** Una sola dirección para el celular: `/movil/exec`.
7. **Plan 7.** El oráculo es `svc_movil.gs` de Diego, no `backend/apps-script/Codigo.gs` de este repo.
8. **Plan 8.** Los defectos de hoy se portan tal cual y se listan abajo; arreglarlos lo decide Diego.
9. **Plan 9.** Las utilidades de editor de `svc_movil.gs` no se portan, salvo `limpiarTodo` (`movil/editor.py`), que
   la paridad necesita; no tiene puerta HTTP.

Las que tomaron los agentes al construir:

10. Las propiedades protegidas (6.2) son la tabla `PropiedadScript` que ya llena el traslado (con un campo
    `actualizado` nuevo), no un modelo aparte: otra tabla dejaría sin ver las propiedades trasladadas. Solo admite
    claves de datos (`esquema.propiedad_se_traslada`); una llave o secreto se rechaza.
11. Los candados (`LockService`) son filas de una tabla propia `rce_x_candado` tomadas con `SELECT … FOR UPDATE`
    dentro de la transacción. En SQLite la espera es la de la conexión (10 s), no la pedida.
12. Un solo candado, «movil», para todo: el celular, el lote del enlace y las funciones de camas y equipos. En Apps
    Script `conLock`, `_pulseConLock` y los `tryLock` de `svc_movil` son el mismo candado del script.
13. Pimienta propia `MOVIL_PIMIENTA` (no la de TENS): cada cliente con sus secretos (6.6).
14. Con `MOVIL_EXIGIR_SESION` encendido, las acciones con la llave de estación (identidad, desde un PC) no exigen
    sesión; las de la llave de la app, todas salvo `login` y `definirPin`.
15. Bloqueo de 15 min al 5.º fallo seguido también en `definirPin` (un PIN actual errado cuenta como fallo). El
    límite por origen y por correo usa `tens.limite` con claves propias (`mf:o:`, `mf:c:#`) y los mismos topes que TENS.
16. `MOVIL_AUDITORIA` gana tres acciones nuevas: `login_bloqueado`, `pin_bloqueado` y `pin_fallido`.
17. La cola `MOVIL_PENDIENTES_RCE` es la tabla `rce_x_pendiente_rce` (modelo `rce.PendienteRce`, base clínica,
    misma transacción que el resto). No se traslada y debe llegar vacía al corte.
18. La marca de 60 s de las correcciones del RCE va en la caché de Django (no es dato clínico) y se mide con el reloj
    del servidor.
19. Registro de accesos: se escribe después de la acción, sin una transacción que la envuelva, para no cambiar cómo
    responde el RCE cuando la base está ocupada. Una cama sin episodio en el censo queda como `cama:N`.
20. **Desviación declarada del plan (sección 5, punto 3).** El plan dice que dos teléfonos a la vez no duplican
    filas porque «la base lo impide con una restricción». Lo construido no usa una restricción de unicidad: usa el
    candado «movil» (una fila de `rce_x_candado` tomada con `SELECT … FOR UPDATE`) y, bajo él, revisa si el `id` ya
    está. Las tablas espejo de las hojas (`MOVIL_*`, `KAPTUS_*`) no pueden llevar una restricción única: el traslado
    de los datos reales de la planilla, que sí traen duplicados, fallaría. Lo fijan `movil/pruebas/test_revision.py`
    (candado simulado en SQLite y candado real en MariaDB, `solo_mariadb`) y la paridad.
21. **Revisión G1.** `ingresoRce` sobre una cama ocupada devolvía nombre y RUT de la base aunque los interruptores
    estuvieran apagados. Ahora la respuesta (ramas `ingresado`, `completado` y `sin_cambios`) usa los mismos
    interruptores que `historias`: nombre y edad con `KAPTUS_NOMBRES_CELULAR`, RUT con `KAPTUS_RUT_CELULAR`; sin la
    fila, apagado. A diferencia de `historias`, el RUT no exige además `SYNAPSE_URL`/`LIS_URL` (así la paridad,
    que no los siembra, no cambia). El nombre provisorio sale siempre. Con ambos apagados no hay fila de accesos.
22. **Revisión G2: primer PIN con PIN temporal.** Ajuste `MOVIL_PRIMER_PIN`: `temporal` (por defecto) o `libre`
    (como hoy). Con `temporal`, una cuenta sin PIN define el primero solo si `pinActual` es un PIN temporal vigente.
    Lo emite coordinación con `manage.py movil_pin_temporal <correo>`: 8 dígitos al azar, se muestra UNA vez por la
    salida, vale 24 h, en la base queda solo su hash con la pimienta, cierra las sesiones del correo y deja
    `pin_temporal` en `MOVIL_AUDITORIA` (sin el PIN). Sirve también para un PIN olvidado. El temporal no sirve para
    `login` (`PIN_NO_DEFINIDO`); los fallos contra él cuentan para el bloqueo. Sin temporal vigente, `definirPin`
    responde `PIN_ACTUAL_INCORRECTO` (sin contar fallo: no hay nada que adivinar). La paridad usa `libre` (regla
    `primer_pin_libre`). **Pendiente para el bloque 5:** comprobar que la app de hoy deja escribir el PIN temporal
    como «PIN actual» al definir el primero. Si no lo deja, el corte usa `libre` solo durante la ventana de
    enrolamiento: lo deciden Manuel y Diego.
23. **Revisión M1: con la sesión exigida nadie firma como otro.** Con `MOVIL_EXIGIR_SESION` encendido, todo ítem
    de `paraRce` debe traer `autor` igual al correo de la sesión, todo registro (`episodios`, `controles`,
    `eventos`, `apk`) algún autor (`rutAutor`, `rutTitular` o `autor`) igual a ese correo, y las acciones que firman
    (`ubicarEquipos`, `ingresoRce`, `egresoRce`, `altaEquipo`, `fichaEquipo`, `misCamas`, `guardarHistoria`) su
    `correo`. Si falta o difiere: `SESION_INVALIDA` y no se escribe nada. La `firma` que manda el cliente en
    `paraRce` se descarta: la calcula el servidor desde el autor. Con el ajuste apagado, como hoy.
24. **Revisión M2: diferencias por escenario sin tapar subárboles.** Toda entrada de `paridad/movil/diferencias.json`
    lleva `esperadoDjango` con el valor exacto (o `sinEsperado` con motivo). Una prueba de humo comprueba que un
    valor distinto bajo las rutas del 04 y del 16 hace fallar la paridad. Alterar solo la grabación bajo una ruta
    declarada no se puede detectar (esa diferencia está declarada): lo que se vigila es lo que da Django.
25. **Revisión M3: límite de peticiones por origen.** `/movil/exec` cuenta toda petición (GET y POST, también la
    cortada) con `tens.limite`, clave propia `mp:o:<origen>` y umbral propio `MOVIL_LIMITE_PETICIONES_ORIGEN` =
    1200 por minuto (en `kaptus/settings.py`, no en el `.env`). Por qué ese número: los teléfonos del hospital salen
    por la misma IP y sincronizan cada 30 s; 25 teléfonos × 2 ciclos por minuto × hasta 24 peticiones por ciclo
    caben. Pasado el tope: `OCUPADO_REINTENTAR` (la app reintenta). La paridad lo sube a un millón (regla
    `limite_de_peticiones`). El de TENS (600, clave `p:o:`) sigue aparte.
26. **Aislamiento READ COMMITTED también en el alias `rce`.** El candado y el reintento del número de fila de
    `repo.insertar` necesitan ver lo que otra conexión ya confirmó. `kaptus/settings.py` arma las dos bases con
    `_base_de_datos`, que en MariaDB pone `isolation_level: read committed`. Lo fija
    `rce/pruebas/test_aislamiento.py` (configuración, y en MariaDB la sesión real). No cambiar a REPEATABLE READ.
27. **Revisión M4: el bloqueo se acepta con su riesgo.** Quien tenga la llave de la app (va dentro de la app
    publicada) puede mandar 5 PIN errados contra el correo de un kine y bloquearlo 15 min, y repetirlo cada 15 min
    para dejarlo fuera del turno. A la inversa, el contador vuelve a 0 tras cada bloqueo (5 intentos cada 15 min,
    unos 480 al día por cuenta) y el PIN mínimo es de 4 caracteres, como hoy. Es el bloqueo estándar que pide el
    diseño (6.5) y no se cambia. Mitigaciones: el límite de fallos por origen y por correo (`mf:o:`, `mf:c:#`), el
    límite de peticiones por origen (decisión 25) y la auditoría `login_fallido`/`pin_fallido` en `MOVIL_AUDITORIA`,
    que deja ver el ataque. Escalar el tiempo, bloquear por (correo, origen) o pedir 6 dígitos queda para Manuel y Diego.

### Diferencias deliberadas con `svc_movil.gs`
Lista única: es `movil/puerta.py::DIFERENCIAS`, en el mismo orden y con el mismo texto. Las diferencias por escenario
de `paridad/movil/diferencias.json` citan estos números.

1. Una excepción responde {ok:false,error:'ERROR_INTERNO'} sin `detalle`: los errores no devuelven datos.
2. POST sin llave válida (o con JSON ilegible) responde PUERTA_CERRADA directo: Pulse es otra puerta (bloque 3).
3. GET sin token ni recurso responde PUERTA_CERRADA: Django no sirve aquí la página de Apps Script.
4. registrarLlaves y registrarEstacion responden siempre REGISTRO_CERRADO: las llaves van al .env (decisión 3).
5. Las llaves se comparan por su huella en tiempo constante; sin MOVIL_LLAVE_HASH la puerta está cerrada.
6. login bloquea 15 min al 5.º fallo seguido (USUARIO_BLOQUEADO + minutos), tiene límite por origen y por correo
   (OCUPADO_REINTENTAR) y devuelve además `sesion` y `vence` (decisiones 1 y 2).
7. definirPin respeta el bloqueo, un PIN actual errado cuenta como fallo y cambiar el PIN cierra las sesiones del
   correo.
8. El PIN vive en movil.Credencial con el hasher de Django más MOVIL_PIMIENTA; no se muda el de la planilla.
9. sincronizar, guardarReferencia y purgarReferencia escriben en UNA transacción: un lote > 200, un registro sin id o
   un DATO_NO_CIFRADO a mitad del lote no dejan nada escrito (hoy queda escrito lo anterior).
10. purgarReferencia borra todas las filas del episodio y ninguna otra (hoy borra solo la última si la planilla trae
    duplicadas, y con un id repetido en el pedido borraría también la fila que sube a su lugar).
11. Si el reenvío al RCE lanza, `rce` es {estado:'error'} sin `detalle`.
12. El enlace con el RCE es una llamada interna: desaparece KAPTUS_SERVIDOR_TOKEN y RCE_SIN_RESPUESTA no lleva `http`.
13. Con MOVIL_EXIGIR_SESION=1 toda acción con la llave de la app (salvo login y definirPin) exige `sesion` y que los
    autores declarados sean el de la sesión (SESION_INVALIDA); además todo ítem de paraRce trae `autor`, todo registro
    algún autor y las acciones que firman su `correo`, y la `firma` del cliente se descarta (la pone el servidor).
    Apagado por defecto: igual que hoy.
14. Sin la base clínica (alias `rce`) toda petición con una llave válida responde SIN_BASE_CLINICA y nada más; sin
    llave válida, PUERTA_CERRADA.
15. historias e ingresoRce dejan una fila en el registro de accesos (diseño 6.3) cuando entregan nombre o RUT; si la
    fila no se puede escribir, responden ERROR_INTERNO y la identidad no sale.
16. KAPTUS_NOMBRES_CELULAR y KAPTUS_RUT_CELULAR valen apagado si falta su fila en CONFIG (decisión 5; hoy, encendido).
17. Del lado del RCE, la parte del lote de desdeKaptus que va bajo candado y cada función de camas y equipos corren en
    una transacción: un error a mitad no deja nada escrito, y el mensaje lleva solo el tipo de error (hoy queda lo
    escrito y el mensaje).
18. Los recortes de texto cuentan unidades UTF-16 como `slice` de JS, pero sin dejar medio carácter suelto.
19. ingresoRce, en sus tres ramas, entrega nombre y edad solo con KAPTUS_NOMBRES_CELULAR encendido y RUT solo con
    KAPTUS_RUT_CELULAR encendido (hoy los entrega siempre).
20. Con MOVIL_PRIMER_PIN=temporal (por defecto) el primer PIN exige como pinActual un PIN temporal vigente de
    coordinación (`manage.py movil_pin_temporal`); sin él, PIN_ACTUAL_INCORRECTO. El temporal no sirve para login
    (PIN_NO_DEFINIDO). Hoy el primer PIN lo define cualquiera con la llave de la app (MOVIL_PRIMER_PIN=libre).
21. Toda petición cuenta por origen (MOVIL_LIMITE_PETICIONES_ORIGEN, 1200 por minuto); pasado el tope responde
    OCUPADO_REINTENTAR. Hoy no hay límite.
22. Con RCE_SOLO_LECTURA=1 (corte, diseño 7.1) las acciones que escriben responden OCUPADO_REINTENTAR sin escribir;
    login, definirPin y las lecturas siguen. Una sesión abierta en la pantalla del RCE no sirve en el celular.
23. Con MOVIL_EXIGIR_SESION, entradaHuella y errorCelular exigen `correo` y que sea el de la sesión (también un
    `rut` declarado cuenta como autor): nadie anota en la auditoría a nombre de otro. Sin el ajuste, igual que hoy.
24. Con RCE_SOLO_LECTURA=1, errorCelular responde OCUPADO_REINTENTAR como en Diego (8e73e64: no está en
    _MOV_ACCIONES_LECTURA); pautaListar y auditoriaLeer siguen (lecturas) y pautaGuardar y pautaAnular se cortan.
25. El pase del login (Supervisión, Coordinación y admin) vive en movil.Pase (solo su huella), no en Propiedades; un
    pase de más de 200 caracteres no se busca; cambiar el PIN o emitir un PIN temporal borra los pases del correo
    (en Diego solo supervisionCrearUsuarios); la pantalla del RCE no recibe pase.
26. Con MOVIL_EXIGIR_SESION, pautaGuardar, pautaListar, pautaAnular y auditoriaLeer exigen además que el pase sea de
    la persona de la sesión (SESION_INVALIDA). Sin el ajuste, basta el pase, como en Diego.
27. pautaGuardar exige una cama entera de 1 a 40 en las pautas con paciente (Diego acepta cualquier parseInt
    distinto de 0); pautaListar entrega la «RUT o CP» solo con KAPTUS_RUT_CELULAR encendido y deja fila en el
    registro de accesos cuando la entrega.
28. auditoriaLeer entrega vacío el `detalle` de las filas del RCE (AUDIT_LOG.RESUMEN es columna de identidad: Diego
    deja ahí nombre y RUT en algunas acciones).
29. errorCelular, antes de cambiar por «#» las corridas de 6 o más dígitos, cambia por «#» todo RUT con o sin
    puntos y guion («12.345.678-9», «9.876.543-k», también pegado a letras): en Diego un RUT con puntos o guion no
    tiene 6 dígitos seguidos y queda entero en la auditoría.
30. guardarHistoria exige el `pid` del paciente que el celular tenía a la vista (sin él, SIN_VINCULO) y lo compara con
    el de la cama (OTRO_PACIENTE_EN_CAMA); ingresoRce en una cama ocupada, sin `pid` ni un RUT (o, si a alguno le
    falta, un código de paciente o número de ficha) que calce, exige en `pidVisto` al paciente de la cama: la hora de
    ingreso ya no une, ni siquiera al minuto. Un `pid` o `pidVisto` de otro paciente se rechaza aunque el RUT calce. Diego guarda por número de cama,
    completa con la hora a menos de 36 h, deja que el RUT mande sobre el pid y descarta los dos campos nuevos.
31. Con MOVIL_SIN_LLAVE=1 (ingreso sin enlace, apagado por defecto) una petición sin llave se atiende como la app:
    login y definirPin van sin sesión y todo lo demás (POST y GET, con o sin llave) la exige con las reglas de
    MOVIL_EXIGIR_SESION; una llave inválida se rechaza y lo de estación sigue con la suya. Todo rechazo de login es
    PIN_INCORRECTO y todo rechazo de definirPin es PIN_ACTUAL_INCORRECTO (también bloqueado o con un correo que no
    existe), y la clave nueva lleva 8 caracteres o más.
32. Con la sesión exigida, el titular de un episodio no cuenta como autor: el servidor le pone `rutAutor` = quien lo
    sube, sin tocar `rutTitular`, y el perfil que se revisa es el de quien sube. La fecha de filtro que la app copia
    del RCE (origen RCE, sin autor) se acepta y queda con `subidoPor`. En Diego se guardan tal como llegan.
33. Con la sesión exigida, `leer` y `dotacion` también se piden por POST, para que la sesión no quede en la URL; sin
    el ajuste responden ACCION_DESCONOCIDA, como en Diego.
34. Con MOVIL_SIN_LLAVE los fallos de ingreso del celular tienen su propio tope por origen
    (MOVIL_LIMITE_FALLOS_ORIGEN, 300 en 15 minutos), aparte del de la pantalla del RCE, que siempre tiene el suyo
    (RCE_LIMITE_FALLOS_ORIGEN, también 300).
35. El PIN temporal es de 8 dígitos (en Diego, 6) y emitirlo borra el bloqueo y los fallos de esa persona, incluido el
    tope por correo: rige también con MOVIL_SIN_LLAVE y MOVIL_EXIGIR_SESION apagados.
36. Con la sesión exigida, `cerrarSesion` borra la sesión que se presenta, y solo esa, y `leerReferencia` entrega por
    POST, con la llave de estación, lo mismo que `?recurso=referencia`, para que esa llave no quede en la URL; sin el
    ajuste ninguna hace nada: ACCION_DESCONOCIDA, o TOKEN_INVALIDO si `leerReferencia` llega con la llave de la app.
37. Con MOVIL_CODIGO_CORREO=1 (apagado por defecto; además exige MOVIL_SIN_LLAVE) `pedirCodigo` y `definirConCodigo`
    dejan crear o recuperar la clave con un código de un solo uso que llega al correo de la dotación; ninguna dice si el
    correo existe. Sin el ajuste responden ACCION_DESCONOCIDA, como en Diego.
38. Una acción que escribe guarda el cambio, su línea de bitácora y su registro de accesos en una sola transacción, o
   no guarda nada y responde OCUPADO_REINTENTAR (la app lo vuelve a mandar). En Diego la auditoría nunca rompe la
   operación: el cambio queda aunque la línea se pierda. Los ingresos, los rechazos y las lecturas siguen aunque la
   línea falle; el PIN (que vive en otra base) no cambia sin su línea.
39. Lo que `sincronizar` manda al RCE entra a la cola de pendientes en la misma transacción que guarda las hojas del
   celular, antes de intentar la entrega, y sale al confirmarse; un ítem con un id que el RCE no acepta no entra y se
   rechaza solo. El lote entero del RCE es otra transacción con su línea KAPTUS_ENLACE. Lo que espera de un paciente
   se entrega antes que su egreso. Si el cierre de la cola no obtiene el candado, lo ya entregado se reenvía y se
   confirma sin repetirlo: controles y eventos por id; los egresos, que no quedan como evento, por id y hora. Un
   egreso con hora anterior (o del mismo minuto) al último desegreso de ese episodio se rechaza EGRESO_DESHECHO, sin
   dar el alta. Un ítem que hace fallar el lote se aparta con ERROR_INTERNO si lo demás entra. En Diego, si no se
   obtiene el candado, lo nuevo que no llegó al RCE se pierde.
40. Lo que escribe el celular se anota con su autor, la cama y el paciente: en AUDIT_LOG (KAPTUS_*; en Diego, «pulse»
   y KAPTUS sin paciente) y en MOVIL_AUDITORIA lo que entra a las hojas del celular (`registros_guardados`) y las
   correcciones del RCE que baja `leer` (`correcciones_rce`), que en Diego no dejan línea. El correo va tal cual si lo
   respalda la sesión y como `declarado:<correo>` si solo lo dice el teléfono (lo que tiene forma de RUT no cuenta como
   correo); si quien sube no es quien firma, se nombran los dos. Es una línea por paciente y autor en cada lote, con tipos, conteos e ids, y a lo más 30 por lote.
   `rce_perdido` ya no copia los registros enteros, solo lo que los ubica. Las columnas son las de Diego.
41. El RUT es obligatorio mientras el paciente esté hospitalizado: ingresoRce en una cama libre sin RUT ni, en NN, un
    código de paciente o número de ficha (con algún número) responde RCE_FALTA_IDENTIFICACION, y leerHistorias dice en
    cada cama del censo si le falta (`faltaRut`), sin mandar el RUT. En Diego el RUT es opcional.
42. Con MOVIL_HUELLA=1 (apagado por defecto; además exige MOVIL_SIN_LLAVE) se puede entrar con una llave del teléfono
    (huella o Face ID) que el servidor verifica: `opcionesIngresoHuella` e `ingresarHuella` van sin sesión, toda
    negativa es HUELLA_NO_RECONOCIDA y la sesión es la misma de `login`, que además trae `huella`. Activarla pide la
    sesión y la clave; cambiar la clave la invalida, y sin su línea de auditoría no abre. Sin el ajuste responden
    ACCION_DESCONOCIDA. En Diego la huella la mira solo el teléfono.
43. Ninguna evaluación fuera de la hospitalización (Manuel, 14-dic-2026; en Diego, desde la 7.32), en la tarjeta, la
    evolución, Coordinación y el celular. Una sola regla, `rce/logica/rango.py`, por turno: desde el turno de ingreso (a
    las 02:00 del 5 es la Noche del 4; sin hora o con una futura, también la Noche del día anterior; el turno de la
    evolución de ingreso, si es el inmediatamente anterior, cuenta mientras Coordinación no fije el ingreso); sin fecha de
    ingreso no hay piso, pero el techo sí vale. Fuera de rango se rechaza entero y sin escribir: EVAL_REGISTRAR, GUARDAR_EVOLUCION con
    evaluaciones nuevas, el evento EVALUACION del celular (ANTES_DEL_INGRESO, aun con `pid`), la corrección de su hora y el
    cambio de la hora de ingreso desde la evolución si deja afuera mediciones que estaban dentro. Coordinación, al cambiar
    el ingreso (también solo la hora) o el egreso, no frena: responde cuántas quedan afuera (`fueraDeRango`). Una hora de
    ingreso futura se rechaza sin escribir; solo de madrugada, una desde las 12:00 con la fecha de hoy pasa al día anterior
    (`avisoIngreso`). Un ULT_MRC, ULT_FSS, ULT_PIM o TS_DATOS_VA fechado fuera del rango es de otro paciente, y también un
    ULT_DINAMO, ULT_COOP o ULT_PS (no llevan fecha) sin un registro propio: se lee vacío (tarjeta, campana, entrega,
    auditoría de calidad), la evolución siguiente no lo arrastra y el ingreso en una cama libre no lo hereda. Al corregir el
    ingreso, el espejo se rehace desde lo propio. `rce_limpiar_espejo` lista cama y campo, y con `--escribir` los vacía
    (cambio de datos: exige el OK de Manuel). Si la cama no tiene ingreso escrito y fijarlo en este turno dejaría afuera
    mediciones propias, la evolución se guarda, el ingreso queda vacío y `avisoIngreso` pide que Coordinación lo escriba. Al
    corregir un turno pasado se juzga con el ingreso ya guardado. Techo (Manuel, 15-dic-2026, como la 7.32): quien sigue
    hospitalizado no tiene nada de un turno posterior al de hoy («posterior al día de hoy»; la Noche en curso pasada la
    medianoche es de ayer y entra). Sin fecha de ingreso, ULT_COOP y ULT_PS se leen vacíos si la cama no tiene
    ULTIMO_TURNO_KEY o es de un turno posterior a hoy (la regla de Diego para ese caso; con fecha de ingreso sigue el
    respaldo por evolución). COORD_CORREGIR responde siempre `fueraDeRango` (0 = ninguna) y GUARDAR_EVOLUCION siempre
    `avisoIngreso` ("" = sin aviso), como Diego. En 0b22283 nada de esto se comprueba.
44. Lo que el RCE rechaza por ANTES_DEL_INGRESO y trae `pid` queda en la cola y se reintenta en cada sincronía, sin tocar
    la cama: si se corrige el ingreso, entra solo y una vez, siempre en su episodio. Sale si el paciente ya no está o a
    los 7 días (`rce_perdido`). No frena el alta, y un egreso nunca espera así. Se anota al empezar a esperar y al salir
    sin entrar. Si mientras esperaba se corrigió su hora, vale la última; si se anuló, entra como anulado y no llega a la
    cama. En Diego todo rechazo sale de la cola.
45. Con MOVIL_CONTROLES_DESDE_INGRESO=1 (apagado por defecto; encenderlo exige el acuerdo de Manuel y Diego) también los
    controles y los demás eventos del celular con `pid` entran solo desde el turno de ingreso: antes, ANTES_DEL_INGRESO, y
    esperan como en la 44. Una anulación pasa siempre (pero no hace entrar un control anterior al ingreso), y una corrección si no deja su evento antes del ingreso. Apagado es
    como en Diego: con `pid` no hay límite (su decisión del 8-dic, para el ingreso escrito tarde en el PC).
46. Con MOVIL_PC_RESPALDO=1 (apagado por defecto; exige la sesión) el PC de las hojas APK puede tener un permiso
    propio que no vence con el turno: lo da y lo quita Coordinación o un administrador (`respaldoAutorizar` pide
    además su clave, `respaldoListar`, `respaldoQuitar`). Sin sesión y con él, de los pacientes con APK firmada, en
    cama o egresados hace a lo más MOVIL_RESPALDO_DIAS_EGRESO días, `respaldoLeer` entrega la ficha del celular (datos
    clínicos y texto libre, sin nombre ni RUT) y sus APK, y `respaldoRun` el RUT, con su fila en el registro de accesos a
    nombre del PC. Si a una ficha le pusieron dos episodios del RCE distintos, su RUT no sale. MOVIL_AUDITORIA lleva
    una línea por día y por IP del uso (`pc_respaldo_uso`) y de los intentos con uno quitado o vencido (`pc_respaldo_rechazado`). No depende de
    KAPTUS_RUT_CELULAR. No sirve para nada más ni escribe datos clínicos. Sin el ajuste responden ACCION_DESCONOCIDA.
    Diego no lo tiene.
47. El rol TENS (primera fila del correo en MOVIL_USUARIOS, rol que empieza con TENS; Manuel, 21-dic-2026) no sube nada
    de kinesiología: el control por perfil lo trata como Supervisión (SOLO_LECTURA, también en ingresoRce, egresoRce y
    altaEquipo). Una sesión TENS, o sin la sesión exigida un correo TENS declarado, solo usa login, cerrarSesion,
    definirPin, pedirCodigo, definirConCodigo, las seis de la huella, entradaHuella, errorCelular, historias, dotacion
    (solo su propia fila, con `parcial`) y tensSincronizar; todo lo demás, por POST o GET (`leer` incluida), responde SOLO_TENS y deja
    `rechazo_rol_tens` en MOVIL_AUDITORIA. tensSincronizar (el servicio de `/tens/`) exige siempre la sesión, aunque
    MOVIL_EXIGIR_SESION esté apagado (sin ella, SESION_INVALIDA; con la de otro rol, NO_ES_TENS), y el autor, el nombre
    y la hora salen de la sesión, de MOVIL_USUARIOS y del servidor. A un TENS, historias le entrega solo cama y nombre
    de cada paciente y del censo cama, ocupada, pid, ingreso, sexo y edad: sin historias, RUT, diagnóstico ni enlaces.
    Sin MOVIL_EXIGIR_SESION un teléfono que no declara el correo del TENS no se reconoce como TENS: antes de dar de alta
    TENS reales tiene que estar encendido. Diego no tiene el rol TENS (lo trata como kinesiólogo).
48. Las lecturas del censo y de los equipos (historias, inventario) dejan en AUDIT_LOG (KAPTUS_HISTORIAS,
    KAPTUS_INVENTARIO; en Diego, «pulse») a la persona: el correo de la sesión, `declarado:<correo>` si solo lo dice el
    teléfono, o «pulse» si no hay nadie a quien nombrar (plan TENS en RCE Kaptus, tarea 7; vale también para
    kinesiología). FIRMA KAPTUS y ENTIDAD PULSE siguen como en Diego. Quién vio un nombre queda además en el registro de
    accesos.
49. historias entrega además el `diagnostico` de cada paciente (hasta 160 caracteres; si lleva un RUT, no sale) solo
    con la sesión vigente de alguien de Supervisión, para su hoja de pacientes (Manuel, 30-dic-2026). A los demás
    perfiles, o con un correo solo declarado, no les llega, como en Diego.

Diferencias que quedan con la versión final de RCE-KINE (7.32, 14-dic-2026), además de lo que ya difería: la evolución que
corrige la hora de ingreso y deja afuera mediciones propias se rechaza (allá se guarda); una hora de ingreso vale hasta 10
minutos adelante (allá, una hora, y queda en «ahora»); el turno de la evolución de ingreso se lee de la propia evolución (allá,
de una marca `TURNO_INGRESO` en la cama) y sirve también en un egresado; ULT_COOP y ULT_PS se respaldan en cada lectura (allá,
al guardar); en una cama sin fecha de ingreso con mediciones previas, el ingreso queda vacío (allá se fija en este turno y lo
previo deja de verse); y en una cama antigua sin hora de ingreso, si la hora del guardado dejaría afuera lo propio, la hora queda vacía.
La pantalla congelada es la de la 7.32 (691eb09): manda el cambio de SOLO la hora y muestra `fueraDeRango` y `avisoIngreso`.

### RUT obligatorio (diferencia 41)

Rige mientras el paciente esté hospitalizado (Manuel, 13-dic-2026; en Diego es opcional). Una regla para
todas las puertas, en `rce/logica/camas.py` (`rut_identifica`, `falta_identificacion`, `vaciado_de_identificacion`):
- ingresar (ingresoRce, INGRESAR_PACIENTE y GUARDAR_EVOLUCION con ES_INGRESO, que es la que usa la pantalla) exige un
  RUT válido o, en NN, un código de paciente o número de ficha con algún número: «NN» no distingue a nadie. Si no,
  FALTA_IDENTIFICACION (RCE_FALTA_IDENTIFICACION en el celular);
- GUARDAR_IDENTIFICACION y COORD_CORREGIR corrigen el RUT, no lo vacían; a un NN no se le quita el código hasta que
  tenga RUT. Un RUT antiguo inválido sí se puede quitar. Sin la clave `rut`, GUARDAR_IDENTIFICACION no lo toca;
- una evolución se guarda siempre: un RUT o un código que no identifican no pisan al que la cama tiene. Un ingreso no
  hereda el RUT ni el código que hayan quedado en una cama libre;
- el censo del celular trae `faltaRut: true` si al paciente le falta un RUT válido, sin mandar el RUT; la pantalla del
  PC marca «Falta RUT» en la tarjeta (`adaptador.js`, 7).
- para decir que dos pacientes son el mismo (o son otro), el código tiene que ser fuerte (`codigo_compara`): tres cifras o
  más, sin ser «NN», la cama o la sala con un número. «NN 7» sirve para ingresar, no para unir. Si el celular ya tenía
  a la vista al paciente de la cama, un código distinto solo se avisa: un NN puede tener código y ficha;
- no se ingresa a quien ya ocupa otra cama, por RUT o código fuerte (`ya_hospitalizado`; RCE_YA_HOSPITALIZADO);
- una evolución no pisa el RUT que corrigió Coordinación, y dos pacientes llamados «NN» no la frenan.
Pruebas: `rce/pruebas/test_rut_obligatorio.py`. Sin migración. **Residuo:** por la puerta del celular, un control o un
traslado SIN `pid` sigue yendo a quien ocupe esa cama, como en Diego; la app ya no los manda así (`src/datos/sync.ts`),
pero una versión anterior sí.

### Reglas de equivalencia de la paridad
Están en `movil/pruebas/paridad.py`, `REGLAS`: cuándo algo de Apps Script equivale a algo de Django.
- `llaves_en_el_env`: MOVIL_APP_TOKEN_HASH / MOVIL_STATION_TOKEN_HASH (o las legadas en claro, por su SHA-256) son
  MOVIL_LLAVE_HASH / MOVIL_LLAVE_ESTACION_HASH del .env; MOVIL_PIN_PEPPER es MOVIL_PIMIENTA.
- `registro_de_llaves_es_cargar_el_env`: un registrarLlaves/registrarEstacion que el oráculo acepta equivale a que
  Manuel cargue esa huella en el .env: el corredor la aplica tras el paso (Django responde REGISTRO_CERRADO,
  diferencia declarada).
- `enlace_sin_llave`: sin KAPTUS_SERVIDOR_TOKEN el enlace está apagado: en Django, CONFIG KAPTUS_ENLACE_ACTIVO vale
  TRUE solo si el escenario lo enciende Y tiene esa propiedad.
- `secretos_no_son_propiedades`: en `final.propiedades` solo se comparan las propiedades de datos
  (esquema.propiedad_se_traslada); llaves, pimientas, Pulse y el registro de llaves no.
- `pin_en_credencial`: sal/hashPin de MOVIL_USUARIOS se comparan como «tiene PIN y cuál de los del escenario»: en
  Django salen de movil.Credencial.
- `login_con_sesion`: un login correcto de Django trae además `sesion` y `vence`: se quitan antes de comparar.
- `error_interno_sin_detalle`: el `detalle` de ERROR_INTERNO del oráculo no se compara (Django no lo devuelve).
- `editor_sin_equivalente`: mov_abrirRegistroLlaves no existe en Django (el registro está cerrado): el paso responde
  igual que el oráculo y no hace nada.
- `hoja_movil_ausente`: una hoja MOVIL_* que el escenario no crea (sinHojasMovil) existe siempre en Django: no se
  compara su volcado.
- `ids_al_azar`: uuid y uid de Django salen de un generador IDSIMnnnnZ y se enmascaran como «id», igual que el
  oráculo.
- `config_sembrada`: la hoja CONFIG real trae las filas que siembra Diego (_sembrar): KAPTUS_NOMBRES_CELULAR y
  KAPTUS_RUT_CELULAR en TRUE salvo que el escenario las cambie. El simulador no las tiene y usa el mismo TRUE por
  defecto; Django sin la fila las da por apagadas (decisión 5).
- `json_ralo_del_simulador`: en las hojas del RCE, una columna *_JSON se compara leída y sin sus valores vacíos: el
  simulador de Diego guarda las filas ralas (solo las claves escritas) y la planilla real y Django tienen todas las
  columnas (p. ej. la foto de la cama en DESEGRESO_JSON).
- `primer_pin_libre`: el oráculo deja definir el primer PIN a quien tenga la llave de la app: la corrida usa
  MOVIL_PRIMER_PIN=libre (en Django el valor por defecto es `temporal`, revisión G2).
- `limite_de_peticiones`: el oráculo no limita peticiones por origen: la corrida sube MOVIL_LIMITE_PETICIONES_ORIGEN a
  un millón por minuto (revisión M3).
- `reloj_fijo`: dentro de un paso la hora es fija (tens.reloj.ahora devuelve la hora del escenario), como el SIM.
- `admin_de_0b22283`: las grabaciones de 499358a no traen la columna «admin» de la dotación (llegó el 9-dic-2026):
  si la grabación no la trae, Django tiene que dar ahí exactamente falso (dotación) o vacío (MOVIL_USUARIOS) y se
  quita antes de comparar; cualquier otro valor se ve.
- `residente_y_reasignados_de_0b22283`: solo afecta a la grabación del turno de meta7 (499358a), que no trae
  `residente` en el censo ni `reasignados` en la descarga: si faltan, Django tiene que dar ahí exactamente "" y [] y se
  quitan antes de comparar; las 22 grabaciones de `paridad/movil` (0b22283) los traen y se comparan.
- `lineas_con_autor_y_paciente`: Django anota lo del celular con su autor, cama y paciente (diferencia 40): antes de
  comparar se quita lo agregado, exigiendo que esté el autor, y las líneas que Diego no tiene. El contenido lo fijan
  `test_bitacora_autor.py` (en `movil/pruebas` y en `rce/api/pruebas`).
- `pase_al_azar`: el pase del login es azar en los dos lados («id»«id» en el oráculo, 64 hex en Django): si los dos
  lo traen se compara solo que exista; `paseVence` sí se compara. Los pasos que lo usan lo piden con el marcador
  "@pase:<correo>" (el último pase que recibió ese correo en la corrida).

### Comportamientos de Diego portados tal cual (para que él decida)
Parecen defectos, pero se portaron igual (decisión 8 del plan). La lista larga, con su escenario, está en
`paridad/movil/LEEME.md` («Sorpresas del código de Diego»).
- `guardarHistoria`, `fichaEquipo`, `misCamas` y `ubicarEquipos` no frenan al médico.
- La historia tiene tope de 1000 caracteres en el celular y de 20000 en el RCE.
- El celular acepta camas 1 a 40; el RCE, 1 a `NUM_CAMAS` + 2.
- `historias` descarta campos que el RCE manda: `diagnostico` (salvo con sesión de Supervisión), `ingreso`, `dias`, `turnoPlan`, `tqtTipo`, `metas`.
- El reenvío de un `EGRESO` vuelve a procesarse y se rechaza con `PACIENTE_YA_NO_ESTA` (no se guarda como evento).
- `TRASLADO` sin `pid`: la cama se mueve, pero el evento queda en la cama de origen y se rechaza `CAMA_VACIA`.
- `avisosEquipos` no llega al teléfono; dos VM a una cama rechazan el lote de equipos en silencio.
- Los ítems rechazados por el RCE no se reintentan; `rce_sin_candado` deja en la cola ítems ya entregados.
- `desde` compara texto contra el `registradoEn` que manda el teléfono.
- `purgarReferencia` puede borrar la fila `_verificacion`.
- `ingresoRce`: un RUT igual vale aunque la hora no calce (ya no sobre el `pid`: diferencia 30); un RUT con dígito malo pasa el celular y lo frena el RCE.
- Los interruptores `KAPTUS_NOMBRES_CELULAR` y `KAPTUS_RUT_CELULAR` están encendidos con todo valor que no sea
  `FALSE` (también `0`, `NO` o `APAGADO`). Sin la fila, apagados (también en `config.POR_DEFECTO`, revisión m4).

### Pase, pautas y auditoría (tanda 2)
Porte de RCE-KINE 0b22283 (`v2/svc_pautas.gs`, `v2/svc_movil_auditoria.gs`, `mov_login` y `mov_leerDotacion` de
`v2/svc_movil.gs`). Código: `movil/pases.py`, `movil/pautas.py`, `movil/auditoria_admin.py`; pruebas:
`movil/pruebas/test_pase.py`, `test_pautas.py`, `test_auditoria_admin.py` y el escenario de paridad
`19_pase_pautas_auditoria` (grabado contra 0b22283).
- **Dotación con `admin`** (`mov_leerDotacion`, l. 387-401; `mov_esSi_`, l. 381-385): cada entrada de
  `GET ?recurso=dotacion` trae `admin` (columna I de MOVIL_USUARIOS: `true`, TRUE, SI, SÍ o 1). La app solo la usa
  para mostrar el botón de la auditoría; el servidor la vuelve a mirar en cada `auditoriaLeer`.
- **Pase** (`mov_login` l. 412-417; `pau_crearPase` l. 66-83; `pau_sesion` l. 97-108; `mau_sesion` l. 27-36): con el
  PIN correcto, quien tiene rol SUPERV…/COORD… o la marca admin recibe `pase` (64 hex) y `paseVence` (ISO, 90 × 24 h
  exactas). Solo se guarda su huella SHA-256 en `movil.Pase` (base default; migración `movil/0004_pase`). Las pautas
  exigen pase vigente y rol SUPERV…/COORD… vigente en la dotación (si no, `SESION_PAUTAS`); la auditoría, pase vigente
  y admin vigente (si no, `NO_AUTORIZADO`). No usa secreto nuevo: el pase es azar (`secrets`) y se compara por huella,
  como la sesión.
- **Sesión y pase conviven así**: la sesión de turno (`MOVIL_EXIGIR_SESION`) dice quién manda el pedido y vence en el
  corte de turno; el pase dice que esa persona puede ver pautas o auditoría y dura 90 días (la app lo guarda para
  entrar con la huella). Sin la sesión exigida (hoy), basta el pase, como en Diego. Con la sesión exigida, las cuatro
  acciones con pase piden además una sesión vigente Y que el pase sea de esa misma persona (`SESION_INVALIDA`).
  Ninguna reemplaza a la otra. Cambiar el PIN o emitir un PIN temporal borra los pases del correo.
- **Pautas** (`pau_guardar` l. 160-211, `pau_listar` l. 214-260, `pau_anular` l. 263-287) sobre la tabla
  `PAUTAS_APLICADAS` que ya trae el traslado (sin migración de datos). Mismas validaciones y códigos en el mismo orden
  (`PAUTA_DESCONOCIDA`, `ID_INVALIDO`, `RESPUESTAS_INCOMPLETAS`, `RESPUESTA_INVALIDA`, `FECHA_INVALIDA`,
  `FALTA_SUPERVISADO`, `FALTA_PRODUCTO`, `FALTA_CAMA`), mismo id repetido (`repetida`), mismo veredicto `cumple`, la
  persona que aplicó sale del pase y de la dotación (nunca del pedido), nunca se guarda el RUT (cama y episodio de hoy).
  Anular: quien la aplicó antes de 24 h; Coordinación, siempre (`NO_PUEDE_ANULAR`, `NO_EXISTE`).
- **auditoriaLeer** (`mau_leer` l. 104-174): las mismas listas, ventana de 7 días, topes (6000 filas por hoja, 3000 de
  KAPTUS_EVENTOS, 1500 del registro) y columnas que Diego, salvo `detalle` de AUDIT_LOG (diferencia 28).
- **Solo lectura**: `pautaListar` y `auditoriaLeer` son lecturas (solo escriben MOVIL_AUDITORIA y el registro de
  accesos, como en `_MOV_ACCIONES_LECTURA` de Diego); `pautaGuardar` y `pautaAnular` escriben y se cortan.
- **Deriva desde 891edfa** (tanda 1): en `svc_movil.gs`, `svc_pautas.gs` y `svc_movil_auditoria.gs` solo cambió
  8e73e64 (interruptor de solo lectura). La regla de Supervisión y `entradaHuella` no cambiaron; `errorCelular` quedó
  fuera de las lecturas de Diego y aquí se alineó (diferencia 24).
- Fuera de esta tanda (no se tocaron): SOLO_MEDICO, AJUSTE_RCE, pid/ANTES_DEL_INGRESO, INTUBACION, bloquear
  `guardarHistoria` a Supervisión, saneado de RUT en `errorCelular`, `reasignados` y `residente` (los hace la tanda 3,
  salvo `guardarHistoria`).

### Cierre de la paridad del celular con 0b22283 (tanda 3)
Las 19 grabaciones de antes se regrabaron contra RCE-KINE 0b22283 (se borró `paridad/movil/diferencias_0b22283.json`
y `CAMPOS_DE_VERSION_PENDIENTES` quedó vacío) y se agregaron `20_perfil_medico`, `21_ajuste_rce` y `22_pid_intubacion`.
- **Qué sube cada perfil** (`mov_rechazoPorPerfil_` l. 597-636; `mov_sincronizar` l. 652-660) en
  `movil/dotacion.py::rechazo_por_perfil`: Supervisión no sube nada clínico; el médico sube solo `HISTORIA_MEDICA` y
  `EVALUACION_PUNTUAL` de APACHE_II, SOFA o CHARLSON (y en paraRce solo `EVALUACION`); cualquier otra cosa suya,
  SOLO_LECTURA con la tabla, el tipo o «paraRce <evento>» como detalle. Esas cuatro cosas firmadas por otro perfil (o
  sin autor) y con `registradoEn` ≥ 2026-12-07T00:00:00.000Z (texto) → SOLO_MEDICO y auditoría `rechazo_solo_medico`.
  El rol sale de MOVIL_USUARIOS; el autor es el del pedido salvo con `MOVIL_EXIGIR_SESION`, que lo ata a la sesión.
- **AJUSTE_RCE** (`mov_traerCorreccionesRce_` l. 1367-1398; `kaptusCorreccionesEventos` l. 613-615): las marcas de
  Coordinación con `objeto: control`, `restaura` o `valores` bajan como `AJUSTE_RCE` (ANULA, RESTAURA o VALORES) con
  `registradoEn` = hora del RCE + j ms; el episodio de un control sale de MOVIL_CONTROLES. Valores ilegibles o que no
  son objeto no bajan.
- **pid y ANTES_DEL_INGRESO** (`kaptusDesdeServidor` l. 442-448) en `rce/logica/kaptus_lote.py::_uno`: si el pid del
  ítem es el PATIENT_ID que el servidor tiene en la cama (después de seguir al episodio a su cama de hoy, l. 434-439),
  no se aplica ANTES_DEL_INGRESO. El pid no se cree: si no está ocupando una cama, PACIENTE_YA_NO_ESTA.
- **INTUBACION** (d0b7613): ya era un código válido; llega como «Intubación», cambia la vía aérea y no cuenta como
  reintubación ni fracaso en `rce/logica/indicadores_celular.py` (prueba `rce/pruebas/test_intubacion_celular.py`).
  El REM (`rce/logica/rem.py`) no cambió.
- **rce_rechazo** (l. 811-820; `mau_conContexto_`): no anota el relleno rechazado por PACIENTE_YA_NO_ESTA,
  ANTES_DEL_INGRESO o CAMA_VACIA, y anota cama, tipo, evento, hora y firma de cada rechazo (tope 45000).
- **`residente`** del censo y **`reasignados`** de la descarga, con la reasignación al llegar de lo que sube un
  celular atrasado (`movilReasignar_`, svc_movil_unir.gs l. 46-56).
- **errorCelular** enmascara además todo RUT con puntos o guion (diferencia 29).
- **`examenes`** (`mov_examenesDesdeRce` + `kaptusExamenes`): gases y laboratorio de un episodio para la pestaña
  «Exámenes», por `pid` y nunca por cama, sin nombre ni RUT (por eso no deja registro de accesos). Un gas de
  madrugada sale con el día del calendario (Diego lo ponía en el día en que empezó la Noche). Es una lectura: sigue
  en el corte. Distinto de Diego: solo existe con la sesión exigida (sin ella, ACCION_DESCONOCIDA), y si una hoja no se
  puede leer responde error en vez de una lista a medias.
- **La MRC-SS y la FSS-ICU del celular llegan a la tarjeta** (parte de `_kaptusEscalaACama`). Aquí es una sola regla,
  `kaptus_lote.refrescar_escalas`: la tarjeta muestra la última medición vigente del episodio, del celular (eventos) o del
  PC (EVALUACIONES), con su fecha y firma, dentro de la hospitalización. No escribe en EVALUACIONES y el REM da lo mismo
  (lo cuenta del evento). Solo actúa en las escalas que el celular midió en ese episodio. Distinto de Google:
  - **Lo anulado no sigue a la vista** (decisión de Diego, 17-dic-2026): al anular, restaurar o corregir la hora, desde el
    celular o Coordinación, la tarjeta pasa a la última vigente o queda vacía. Tampoco vuelve al deshacer un egreso.
  - **Se ordena por turno y hora**, no solo por día: una que llega atrasada no pisa a la más nueva, y guardar en el PC una
    evolución o medición vieja tampoco.
  - **Dos del celular con la misma hora** (va al minuto): vale la que llegó después.
  - **Corregir la evolución al valor que ya midió el celular** anula lo que esa evolución había registrado antes en
    EVALUACIONES (como cualquier corrección del mismo turno; también la CPAx); en Google esa fila sigue vigente.
  - **Dos pacientes en la misma cama y turno** comparten ID_EVOLUCION: al guardar la del segundo solo se miran y se anulan las
    mediciones de ese paciente. En Google, si los dos miden lo mismo, la del segundo no se registra.
  - **Guardar de nuevo una evolución que trae el valor anulado** no lo registra ni lo muestra, y avisa (`avisoIngreso`). Si se
    midió de nuevo y dio lo mismo, se registra otra vez en el celular. La evolución conserva lo escrito: al alta, `MRC_SS_EGRESO`
    sale de la última evolución (igual que en Google), así que ahí hay que borrarlo a mano.
    Lo mismo si la medición se cambió de día. Solo se recuerdan su primera y su última fecha: tras dos cambios, guardar una
    evolución del día intermedio sí la registra.
  - Un valor de la tarjeta que no es de ninguna medición conocida no se borra, y solo lo reemplaza una de ese día o después. Si
    no tiene fecha, lo reemplaza cualquiera y no vuelve.
  - El relleno no toca la tarjeta al llegar; después cuenta como una medición más.
- La **Pimáx** del celular NO llega a la tarjeta (igual que en Google, aunque su comentario la nombra); por decisión de
  Diego queda solo en las evaluaciones por ahora. El teléfono la manda como `FUERZA_RESPIRATORIA` y en valor absoluto; el PC la llama `PIM` y la anota en negativo.
- Pruebas de las dos: `movil/pruebas/test_examenes_y_escala.py`.

### Qué no cubre el oráculo
No se alcanzan sin tocar el código de Diego; los cubren pruebas propias o quedan sin cubrir:
- `rce.estado: "error"` (excepción en el reenvío) y `RCE_SIN_RESPUESTA`: pruebas propias en `movil/pruebas/`.
- `DEMASIADOS` de `desdeKaptus` (el celular topa en 200) y `OCUPADO` de las acciones sueltas del RCE.
- `NO_SE_INGRESO`, `NO_SE_EGRESO`, `NO_SE_GUARDO`, `NO_SE_CREO`, `SIN_INVENTARIO` (fallas internas del RCE).
- La coerción de tipos de Sheets, la concurrencia real y las cuotas de Apps Script.
- La puerta Pulse (bloque 3) y las funciones de editor de limpieza por paciente, antiguos y migración.
- Los escenarios corren siempre con los interruptores encendidos (regla `config_sembrada`) y sin exigir sesión:
  los casos apagados y con sesión están en las pruebas propias.

### Pendientes menores de la revisión
Hallazgos menores de la revisión independiente del bloque 1 que no se arreglaron (los arreglados: m2, m3, m4, m6):
- m1: con la sesión exigida, los GET llevan `?sesion=…` en la URL y queda en los logs del hosting (pide cambiar la app).
- m7: la nota del paso 4 de `09_efectos_egreso.json` dice «confirmado sin efecto», pero se graba `PACIENTE_YA_NO_ESTA`
  (corregirla obliga a regrabar con el clon de RCE-KINE).
- m8: el alta del lote (`kaptus_lote._alta`) mira `PATIENT_ID` y egresa en pasos sin un candado común (igual que Diego).
- `login_bloqueado` escribe una fila de auditoría por cada intento durante el bloqueo: una ráfaga la llena.

### Qué depende de datos reales o de Diego
- De datos reales: los valores vivos de CONFIG (`KAPTUS_NOMBRES_CELULAR`, `KAPTUS_RUT_CELULAR`, `NUM_CAMAS`,
  `KAPTUS_ENLACE_ACTIVO`), la dotación real, la prueba de la meta 7 con un teléfono real y la medición del hosting.
- De Diego: el visto bueno del diseño (etapa 0), D1 a D5, si Pulse sigue en uso, qué defectos de la lista de arriba
  se arreglan, el congelamiento de su versión (6.9) y el interruptor de solo lectura del Apps Script.

## Pantalla del RCE: `POST /rce/api` (bloque 2 de la etapa 4)

`rce/api/`: el despachador `api(accion, datos, token)` de `v2/api.gs` (commit de Diego 499358a), `autorizar`, la
auditoría `AUDIT_LOG` (`_auditar`, con `<ACCION>_RECHAZADO`) y un **registro por familias** (`rce/api/registro.py`):
las 99 acciones de `api.gs` quedan declaradas en 2a…2j (95 desde que Diego retiró 4 de gases en la 7.29: `RETIRADAS`); una familia se porta creando su módulo en
`rce/api/acciones/` con `@accion("NOMBRE", auditada=…, identidad=…)`, sin tocar el despachador. Una acción declarada
sin función responde `{ok:false, codigo:'INTERNO', error:'La acción "X" todavía no está en este servidor (familia
2c de la mudanza).'}`. Paridad: `servidor/paridad/rce/LEEME.md` (`node scripts/rce-oraculo.cjs …`).

Familia 2a portada: GET_LOGIN_INFO, WHOAMI, GET_BOOT, GET_CONFIG_UI, GET_CATALOGO, GET_FECHA_HOY, SET_BANNER,
AGREGAR_FASE, GET_DOCUMENTOS, GET_HISTORICOS. Para GET_BOOT se portaron también las lecturas que agrega
(`rce/logica/`: `camas.obtener_todas_las_camas`, `evoluciones.obtener_evos_del_dia` y `plantillas_listar`,
`notificaciones` (buzón, versión vista y la campana `alertas_unidad`), `dispositivos`, `cierre`, `catalogos`,
`kinesiologos`); las familias 2c, 2d y 2f las reutilizan para GET_TODAS_CAMAS, GET_EVOS_DEL_DIA, GET_PLANTILLAS,
GET_ALERTAS y GET_NOTIFICACIONES.

### Decisiones tomadas sin preguntar (bloque 2a)

1. **El `token` es una sesión de persona** (correo + PIN, la tabla `movil.Sesion`: diseño 6.5, dotación unificada),
   no un ID token de Google: se guarda solo su huella y vence en el corte de turno. La firma sale de KINESIOLOGOS
   (correo ACTIVO). El ingreso con PIN en la pantalla llega con el bloque 4; mientras, la sesión la abre el login del
   celular. Los mensajes de error son los de Diego (la pantalla reabre el ingreso con «Sesión no válida»).
2. **CONFIG AUTH_DEV_MODE no abre la puerta** (la puerta abierta de la marcha blanca no se porta, diseño 6.5).
3. La firma se lee en cada petición, sin el caché de 5 minutos de Diego: dar de baja a alguien rige al instante.
4. GET_DOCUMENTOS responde NO_ENCONTRADO («siguen en Drive»): el reemplazo de la carpeta de Drive queda para decidir.
5. Una excepción responde `Error en <ACCION>: <tipo>` (INTERNO), sin el mensaje (puede traer datos); al log, solo
   el tipo.
6. GET_BOOT deja UNA fila en el registro de accesos (6.3) con los episodios cuyas camas traen NOMBRE o RUT y cuyas
   evoluciones del día traen PAC_NOMBRE (acción `rce:GET_BOOT`).
7. Un número que no es finito (NaN de JS, p. ej. días con una fecha imposible) sale como `null`, como JSON.stringify.
8. Transporte: solo POST, HTTP 200 siempre, cuerpo leído como texto; JSON ilegible → `Petición inválida.`
   (VALIDACION); sin la base clínica → SIN_BASE_CLINICA. Sin CORS (la pantalla se servirá desde el mismo Django,
   bloque 4). Límite por origen y tope de cuerpo: ver «Revisión de seguridad del PR #44».
9. NOVEDADES (los textos de «Novedades de la versión») se copió tal cual a `rce/logica/novedades.json`.
10. La versión vista sigue sin candado, como en Diego. SET_BANNER y AGREGAR_FASE lo toman desde el 13-dic-2026, como
    toda escritura (ver «Cada cambio junto con su línea de bitácora»).

### Revisión de seguridad del PR #44 (arreglos sobre 2a)

- **Registro de acceso sin PATIENT_ID:** una cama con NOMBRE o RUT, o una evolución con PAC_NOMBRE, sin PATIENT_ID
  deja en la fila de GET_BOOT el marcador `sin-pid:cama:<ID_CAMA>` o `sin-pid:evo:<ID_CAMA>`.
- **Límite por origen:** toda petición a `/rce/api` cuenta con la clave propia `rce:o:<origen>` y
  `RCE_LIMITE_PETICIONES_ORIGEN` (1200 por minuto, el mismo umbral que `/movil/exec`, contador aparte para que
  pantallas y teléfonos detrás de la IP del hospital no se coman el cupo). Pasado: `{ok:false,
  codigo:'OCUPADO_REINTENTAR'}`. Va antes de leer el cuerpo y de autenticar; con la base ocupada no corta.
- **Tope de cuerpo:** `RCE_API_MAX_BYTES` = 3 000 000 bytes, revisado por `Content-Length` ANTES de leer el cuerpo
  (`La petición es demasiado grande.`, VALIDACION). La petición más grande de la pantalla es REGISTRAR_FALLA_VM con
  la foto reducida a 1280 px en JPEG 0,8 (≈1,4 MB en base64 en el peor caso); los textos largos no llegan a 100 KB.
  Consecuencia para 2g: el rechazo de Diego «foto demasiado grande» (más de 6 000 000 de caracteres) ya no se
  alcanza; esas peticiones se cortan antes con este mensaje.
- **Topes de largo:** SET_BANNER `valor` ≤ 2000 y AGREGAR_FASE `nombre` (recortado) ≤ 80 unidades UTF-16; más
  largo es VALIDACION (y se audita `_RECHAZADO`). El sello `datos.version` de GET_BOOT, además del tope de 60 de
  Diego, solo admite letras, dígitos, «.», «-» y «_» (como «7.18-ctaf-sin-vol-min»); otro texto no llega al buzón.
  Ningún escenario de paridad cambia.
- **AUDIT_LOG que falla:** log de nivel ERROR con la marca `AUDIT_LOG_FALLO` (la acción y el tipo de error, sin datos),
  para poder alertar sobre él. Hasta el 13-dic-2026 la operación seguía, como en Diego; desde entonces no se guarda (ver
  la sección siguiente).

### Cada cambio junto con su línea de bitácora (13-dic-2026)

Decisión de Manuel: «guardar cada cambio junto con su anotación, o ninguno». **Diferencia deliberada con Diego**, cuya
auditoría nunca rompe la operación (`auditar`, infra_log.gs). Código: `rce/logica/indivisible.py`. Pruebas:
`rce/api/pruebas/test_bitacora_junto_al_cambio.py` (recorre el catálogo entero con la bitácora rota),
`movil/pruebas/test_bitacora_junto_al_cambio.py` y `rce/pruebas/test_indivisible_mariadb.py` (concurrencia real: solo con
MariaDB). La paridad no cambia salvo una línea (`paridad/movil/diferencias.json`, escenario 11): el oráculo no simula una
bitácora caída.

- **Qué va junto:** el cambio, su registro de accesos, su tarea del espejo y su línea, en una transacción de la base
  clínica. Rige para toda acción que no esté declarada lectura (`despachador.modo_de`, y en el celular
  `solo_lectura.MOVIL_LECTURAS`), así una acción nueva entra sola. Una respuesta `ok:false` deshace todo lo que la acción
  hubiera escrito; la línea `_RECHAZADO` se anota después, aparte.
- **Qué ve la persona si falla:** en la pantalla, «No se pudo dejar registro de este cambio. No se guardó nada: vuelve a
  intentarlo…» (INTERNO); en el celular, OCUPADO_REINTENTAR. Desde el 14-dic-2026 eso pasa solo si tampoco se puede
  escribir la bitácora de repuesto (sección siguiente): **sin ninguna de las dos, nadie puede guardar**. `/salud` lo
  muestra (`bitacora: "falla"`, `ok: false`, 503) y vuelve sola a «ok» (`rce/logica/bitacora_estado.py`); en el log,
  `AUDIT_LOG_FALLO`, `MOVIL_AUDITORIA_FALLO` y `BITACORA_FALLA`. Qué hacer: GUION, «Si `/salud` dice `bitacora: falla`».
- **Candado:** la escritura toma `movil` al empezar (10 s; 20 s en el celular) y lo suelta al confirmar; los de adentro no
  lo vuelven a pedir. GENERAR_REM lo toma recién al escribir, después de calcular.
- **Interbloqueo (MariaDB 1213):** se repite la acción completa hasta 3 veces; después, LOCK_TIMEOUT u
  OCUPADO_REINTENTAR. Se detecta aunque el código portado se haya tragado el error.
- **sincronizar:** son dos transacciones. La primera guarda las hojas MOVIL_* y deja lo que va al RCE en la cola del
  servidor; la segunda aplica el lote entero en el RCE con su línea KAPTUS_ENLACE. Si la segunda falla, el celular recibe
  ok (lo suyo quedó) con `rce.estado` «en_espera» y el servidor lo reenvía; todo se reconoce por id. Un egreso
  aplicado queda en `rce_x_egreso_aplicado` (id y hora) y va siempre después de lo que espera de su paciente. Si
  Coordinación lo deshizo, un reenvío (o un egreso con hora de ese minuto o anterior) se rechaza `EGRESO_DESHECHO`: el
  paciente sigue en su cama y el rechazo queda a la vista. Un ítem que hace fallar el lote se aparta (`ERROR_INTERNO`)
  solo si lo demás entra; si no entra nada, todo espera.
- **REGISTRAR_FALLA_VM:** si la transacción no se confirma, la foto se borra; si no se puede saber (un corte justo al
  confirmar), se conserva. Límite: si el proceso muere entre escribir la foto y confirmar, queda una foto sin fila.
- **Claves y PIN** (COORD_CAMBIAR_CLAVE, COORD_RESTABLECER, COORD_PIN_RESTABLECER, definirPin y `movil_pin_temporal`): la
  clave vive en la base `default` y no hay transacción común. La línea se confirma primero y la clave después. Límite: si
  `default` cae justo entre las dos, queda una línea de un cambio que no ocurrió; nunca un cambio sin línea.
- **Siguen aunque la línea falle** (no hay cambio que deshacer): entrar y salir, intentos fallidos, rechazos, y las
  lecturas historias, inventario y auditoriaLeer. Toda lectura que entrega nombre o RUT sigue exigiendo su fila en el
  registro de accesos: sin ella no sale nada.
- **definirConCodigo** (apagado): como las demás claves, confirma su línea primero; sin ella el código sigue sirviendo.

### Bitácora de repuesto (14-dic-2026)

Decisión de Manuel (opción «C»): si la bitácora falla, el equipo sigue guardando y la anotación va a un cuaderno de
repuesto. **La regla no cambia:** ningún cambio sin su anotación, en la misma transacción. Código: `rce/logica/repuesto.py`;
tabla `rce_x_bitacora_repuesto` (migración `rce.0010`, solo la crea vacía). Pruebas: `rce/pruebas/test_repuesto.py` (también
con las tablas quitadas de verdad) y `rce/api/pruebas/test_repuesto_catalogo.py` (el catálogo entero de la pantalla y del
celular termina igual con la bitácora sana que con la rota, el repuesto y el traspaso).

1. Se intenta la normal (`AUDIT_LOG`, `MOVIL_AUDITORIA` o el registro de accesos), en su punto de guardado.
2. Si está dañada, la línea completa (autor, hora, paciente, acción) va al repuesto, cifrada entera.
3. Si tampoco se puede, no se guarda nada y se avisa a la persona, como antes.
4. `/salud` dice `bitacora: "repuesto"` con `ok: true`: se puede guardar. Si la normal ya anda y quedan líneas por devolver,
   dice `"por_traspasar"`: una línea que espera no tapa una bitácora rota. El vigía manda un correo en cada cambio de estado.
5. Al repararse la normal, las líneas vuelven solas: `kaptus_minuto` lo intenta cada minuto. A mano, `rce_bitacora_repuesto`.

Decisiones de Claude, a la vista:
- **Un candado ocupado (1205) o un interbloqueo (1213) no usan el repuesto:** siguen los reintentos de siempre.
- **Automático y no un comando:** el cron del minuto ya está instalado; nadie tiene que acordarse. Copia en orden, en
  lotes de 50 bajo el candado `movil`, con la marca (`traspasada_a`) en la misma transacción; después, en otra, relee lo
  copiado y borra del repuesto solo lo que está igual. Cortarlo o repetirlo no duplica. Una línea que no entra no frena a
  las demás: pasa al final de la fila (`intentos`), así que tampoco tapan a las nuevas si son muchas. Si la bitácora entera
  sigue rota, esperan todas.
- **El texto se limpia antes de anotar**, en la normal o en el repuesto: la app puede cortar un emoji por la mitad, la base
  no lo acepta y esa línea quedaría atrapada en el repuesto. La mitad suelta queda como `�`. Un número que la base no admite
  (`1e400`, uno de 400 cifras) o una lista en vez de un identificador se anotan como texto.
- **Se cifra entera** (la normal cifra solo RESUMEN): en el repuesto nadie busca por columnas. Va en el volcado del
  respaldo; su huella solo informa el conteo, porque las líneas entran y salen solas.
- **También las líneas que no frenan nada** (entradas, rechazos, lecturas) usan el repuesto.
- **Tres reglas leen o escribían la bitácora directo** y ahora cuentan el repuesto: el egreso deshecho
  (`kaptus_lote._ultimo_desegreso`), los errores de código por correo y la copia de una evaluación anulada. Una prueba vigila
  que no aparezca otra.
- **`/salud` agrega `"sin_repuesto"`** (`ok: true`): hoy se guarda, pero el repuesto no está disponible. Mientras tanto
  **los egresos del celular esperan en la cola**, sin perderse: para aceptarlos hay que saber si se deshicieron, y eso
  también se lee del repuesto. Una línea del repuesto que no se puede descifrar los frena igual.
- **Los códigos por correo salen aunque la bitácora no se pueda leer:** anotar los códigos errados quedó aislado
  (`CODIGO_AUDITORIA` en el log) y se reintenta cada minuto, hasta por 24 horas: los intentos
  más viejos se borran, y si en ese plazo no se repara, esos códigos errados quedan sin anotar (los cambios no: son otra cosa).

Límites: es la misma base. No cubre una base caída, llena o en solo lectura, ni la falta de `RCE_LLAVE_IDENTIDAD`. Las
líneas traspasadas quedan después de las que entraron por la normal entre medio, con su hora original. Mientras esperan,
la pantalla de auditoría no las muestra. Si lo dañado es la lectura de `AUDIT_LOG`, los egresos del celular
esperan en la cola (no se puede saber si se deshicieron).

### Quién y de qué paciente (13-dic-2026)

Decisión de Manuel: que la bitácora diga quién hizo cada cambio y en qué paciente, también lo que llega del celular.
**Diferencia deliberada con Diego** en el contenido de las líneas; las columnas de AUDIT_LOG y MOVIL_AUDITORIA son las
mismas. Código: `rce/logica/autoria.py` y `movil/rastro.py`. Pruebas: `rce/api/pruebas/test_bitacora_autor.py` (recorre
todas las acciones que escriben y exige el PATIENT_ID de cada fila que tocaron) y `movil/pruebas/test_bitacora_autor.py`.

- **Quién:** el correo, si lo respalda la sesión; `declarado:<correo>` si solo lo dice el teléfono; `no declarado` si
  nadie. Si quien sube no es quien firma, la línea nombra a los dos. La cola del servidor guarda quién subió cada ítem
  (`PendienteRce.subio`, `con_sesion`): puede entregarlo al RCE la petición de otra persona.
- **Qué no lleva:** nombre, RUT ni texto clínico. Lo que escribe el teléfono se copia solo si tiene la forma que le da
  la app: id (los de `autoria._FORMAS_DE_ID`; si la app estrena otra forma hay que agregarla ahí o saldrá «(id no
  válido)»), correo, cama, hora o evento del catálogo. Ningún id que traiga un RUT, ni el nombre de un equipo que no está
  en el inventario. `rce_perdido` guarda lo que ubica cada registro, no el registro (que sigue en las hojas MOVIL_*).
- **Cuántas líneas:** una por paciente y autor en cada lote, con tipos, conteos e ids. Si todo es de un paciente y un
  autor va en la misma KAPTUS_ENLACE; si no, KAPTUS_ENLACE lleva el total y cada grupo una KAPTUS_REGISTROS. Tope: 30 por
  lote (`autoria.MAX_LINEAS`); lo que pase va resumido en la última, que nombra a todos sus pacientes. Un reenvío que no cambia nada no agrega líneas.
- **Pantalla de administración del celular:** las líneas de rutina tienen su propio tope y ocupan solo el espacio que dejan
  las demás: no sacan de la vista un rechazo ni un cambio de Coordinación.
- **En la pantalla del RCE:** COORD_AVISO deja línea (sin el texto del aviso); INTERCAMBIAR_CAMAS, una por paciente (también si se rechaza);
  LIMPIAR_CAMA dice el paciente, y LIMPIAR_CAMA_ARCHIVA quién la hizo, sin el nombre; las correcciones de Coordinación,
  metas, identificación, historia, dispositivos, filtros y laboratorio pegado dicen cama y paciente.
- **Límites:** sin MOVIL_EXIGIR_SESION ni MOVIL_SIN_LLAVE el autor es lo que declara el teléfono. Las líneas anteriores no
  se completan. Las lecturas (KAPTUS_HISTORIAS, KAPTUS_INVENTARIO) dicen la persona como las escrituras, y «pulse» si no
  viene nadie (diferencia 48); quién vio un nombre está además en el registro de accesos.

### Diferencias deliberadas con `api.gs` (bloque 2a)

- AUTH_DEV_MODE=TRUE: Apps Script deja entrar a cualquiera como `dev@local`; Django responde NO_AUTORIZADO sin
  sesión y da la identidad real con sesión (escenario 2a/02_modo_prueba).
- GET_DOCUMENTOS: NO_ENCONTRADO con mensaje claro (escenario 2a/08_documentos).
- La baja de un kinesiólogo rige al instante (Apps Script: hasta 5 minutos por el caché de la firma).
- La sesión de Coordinación vale solo para la persona que la abrió; en Diego, `coordExigirSesion` no mira quién pide. Con
  otra persona, la respuesta es la de una sesión vencida («Pantalla 691eb09»; migración `coordinacion/0004`).
- Excepciones sin el mensaje; registro de accesos en GET_BOOT; acciones pendientes con su familia.

### Comportamientos de Diego portados tal cual (bloque 2a, para que él decida)

- `firmaDeEmail` busca el correo en minúsculas contra la celda EMAIL tal cual: un correo escrito con mayúsculas en
  KINESIOLOGOS no entra nunca.
- GET_HISTORICOS: con dos filas `HISTORICO_<año>` gana la última (el resto de CONFIG da la primera).
- La campana dice «Sonda de aspiración vencido» y su mapa de nombres tiene `tc` («Trach Care») que nunca se usa
  (el dispositivo se llama `sonda`).
- La alerta de cierre de año busca `texto`/`mensaje` en el aviso, que `avisoCierreAnio` nunca trae: siempre sale el
  texto genérico.
- Dos AGREGAR_FASE iguales al mismo tiempo pueden duplicar la fase (sin candado); dos arranques a la vez con una
  versión nueva pueden duplicar el aviso del buzón.

### Familia 2b: Coordinación (12 acciones, más las 7 de 0b22283 y las 2 de entrar confirmando en el teléfono)

`rce/api/acciones/coordinacion.py` (registro) y `rce/logica/coordinacion.py` (porte de svc_coordinacion.gs,
`coordCorregirEventoKaptus` de svc_kaptus.gs y `coordPinRestablecer` de svc_pulse.gs). Como en Diego, ninguna pasa
por `_auditar` (se auditan solas con la firma de quien entró al modo) y la sesión de coordinación (`datos.token`)
se exige dentro de cada acción, después de `autorizar`. Paridad: `servidor/paridad/rce/2b/` (5 escenarios, 80 pasos).

Decisiones tomadas sin preguntar (2b):

1. **Las cuentas son las de `coordinacion/`** (plan, bloque 2; diseño 6.5): `usuario` es el nombre de una cuenta de
   Django activa con `tens.administrar`; la clave es su contraseña y COORD_ENTRAR pide además `codigo` (el TOTP de
   su segundo factor confirmado; la pantalla lo agrega en el bloque 4). La firma sale de KINESIOLOGOS por el correo
   de la cuenta (fila ACTIVA); sin firma, «Usuario o clave incorrectos.». Un código errado cuenta como fallo y se
   audita `COORD_INTENTO_FALLIDO` («código del segundo factor incorrecto»). No hay `coord1/2/3` fijos.
2. **Sesión e intentos fuera de Propiedades:** `coordinacion.SesionRce` (solo la huella sha256 del token, vence a
   los 30 min sin uso y cada uso la renueva; cae si la cuenta se desactiva o pierde el permiso; desde la pantalla 7.32 vale
   solo para la persona que la abrió, ver «Pantalla 691eb09») y
   los intentos (ver «Revisión de seguridad del PR #46»; `coordinacion.FallosCoordRce.temporal` es
   `coord_temp_*`). Los fallos del RCE no suman al límite de `/coordinacion/` (claves `c:…`) ni al revés.
3. COORD_CAMBIAR_CLAVE exige además las reglas de contraseña de Django (12 caracteres, no común ni solo números):
   son cuentas con permiso de administrar. COORD_RESTABLECER deja una clave temporal (hay que cambiarla al entrar,
   como Diego) y cierra las sesiones del RCE de esa cuenta.
4. **Sin correos:** COORD_PEDIR_CODIGO y COORD_RECUPERAR responden siempre «desactivada» y COORD_ESTADO dice
   `recuperaCorreo:false`, aunque CONFIG COORD_RECUPERA_CORREO esté en TRUE (escenario 2b/02_claves).
5. **COORD_PIN_RESTABLECER restablece el PIN del celular** (`movil.ingreso.emitir_pin_temporal`, dotación unificada,
   6.5): el EMAIL de la firma tiene que estar en MOVIL_USUARIOS; no se escriben las columnas PIN_* de KINESIOLOGOS
   (escenario 2b/05_pin). El PIN temporal que devuelve es de 8 dígitos (en Diego, 6).
6. Registro de accesos (6.3): COORD_FICHA y COORD_CORREGIR dejan el episodio (o `sin-pid:cama:<n>`);
   COORD_SUPERVISIONES, los episodios cuyas filas salen con RUT.
7. Candado: COORD_CORREGIR y COORD_CORREGIR_EVENTO corren bajo el candado de escritura del RCE (`conLock` de
   Diego; ocupado → LOCK_TIMEOUT); el PIN, en la transacción de `emitir_pin_temporal`; el contador de fallos, con
   `select_for_update` y `F()`. Las demás, sin candado, como en Diego.
8. **Entrar confirmando en el teléfono (decisión de Manuel, 17-dic-2026; SOLO con huella o Face ID desde el 18-dic,
   tras la revisión independiente; en Diego no existe).** Dos acciones nuevas, COORD_SOLICITAR y COORD_SOLICITUD
   (`rce/logica/coordinacion_telefono.py`; LECTURAS como COORD_ENTRAR), y cuatro del celular, coordPendiente,
   coordOpcionesHuella, coordAprobar y coordRechazar (`movil/coord_telefono.py`; MOVIL_LECTURAS). En la pestaña 🔐,
   «📱 Confirmar en mi teléfono» (punto 9 del adaptador) pide entrar sin usuario ni clave.
   - **Sin MOVIL_HUELLA** COORD_SOLICITAR responde de inmediato «Confirmar en el teléfono no está disponible: entra con tu
     clave y el código…», sin mirar ninguna cuenta ni crear nada (es un ajuste de la instalación: no dice nada de la persona).
   - **Con MOVIL_HUELLA** la respuesta es siempre la misma (un secreto, un número de dos cifras y 120 s; de
     `coordinacion.SolicitudTelefono` queda solo la huella sha256 del secreto), califique o no la persona. Califica la
     cuenta de Coordinación cuyo correo es el de la sesión de la pantalla con las condiciones de COORD_ENTRAR: activa,
     `tens.administrar`, firma en KINESIOLOGOS y un TOTP confirmado (una invitación a medias no entra; revisión I1). Lo que
     no califica queda sin cuenta, el teléfono no lo ve y vence a los 120 s. Si califica pero la persona no tiene
     ninguna llave viva, el teléfono dice que entre en el PC con clave + código (`aviso: SIN_HUELLA`). Así la pantalla no
     revela si la cuenta existe ni si tiene huella.
   - **Aprobar es SOLO con huella (revisión B1):** decide el servidor, nunca lo que declara el teléfono. Se exige siempre
     una firma WebAuthn válida de una llave viva de la MISMA persona (`huella._vigentes`; la llave se busca por el id que
     viene dentro de la firma) sobre un desafío de tipo «coord» atado a esa solicitud (5 min, un uso, su flujo guardado en
     la fila). No hay camino por PIN: una sesión del celular abierta con correo + PIN y sin llave no aprueba.
   - Un número equivocado (se mira antes de la firma) o «No fui yo» dejan la solicitud rechazada y suman un fallo al
     mismo contador de COORD_ENTRAR (persona + cuenta, 3 → 15 min, y el tope de la cuenta); con esa espera, pedir
     responde «Demasiados intentos». Además, a lo más 5 solicitudes por persona cada 15 minutos, se respondan o venzan
     (revisión I2: que no se gane por cansancio).
   - La sesión de Coordinación (la misma de COORD_ENTRAR, de esa persona) se abre cuando la pantalla consulta la
     aprobada, una sola vez (si entretanto la cuenta dejó de calificar, «vencida»), y se audita COORD_ENTRADA «entró al
     modo coordinación confirmando en el teléfono (huella)». Una solicitud nueva anula la anterior; a otra persona
     COORD_SOLICITUD le responde «vencida» y otro teléfono no la ve. La pantalla consulta cada 2 s y no consulta con la
     pestaña oculta.
   - Pendiente (revisión I3): con RCE_API_TOKEN_CUERPO encendido (apagado por defecto) la sesión del celular vale en el
     cuerpo de /rce/api y un mismo teléfono podría pedir y aprobar; la huella sigue siendo obligatoria.
   La entrada con clave y código queda igual, como respaldo. Pruebas: `rce/api/pruebas/test_coordinacion_telefono.py`
   (incluye el ataque de la revisión y la huella apagada) y `e2e/rce-coord-telefono.cjs` (con la copia de Diego).

Comportamientos de Diego portados tal cual (2b, para que él decida):

- COORD_CORREGIR escribe en AUDIT_LOG el valor anterior y el nuevo de NOMBRE y RUT (`«antes» → «después»`).
- COORD_CORREGIR acepta fechas que V8 corre (el 30 de febrero, el 31 de abril) y las guarda tal como vinieron.
- COORD_SUPERVISIONES no exige la sesión de coordinación (Diego, 1-dic-2026) y entrega el RUT de cada episodio.
- COORD_CORREGIR_EVENTO anula solo con `anular === true` (un `"true"` texto cae en «Escribe la fecha y la hora»),
  y la marca de corrección se llama `anul|corr` + `Date.now()` + `Math.random()` en base 36 (sin garantía de único).
- COORD_RESTABLECER devuelve la clave temporal en la respuesta.
- No probado: corregir FECHA_INICIO_SOPORTE/VA de un egresado escribe TS_* que ARCHIVO_PACIENTES no tiene (en
  Django `repo.actualizar` ignora la columna).

### Revisión de seguridad del PR #46 (arreglos sobre 2b)

Pruebas: `rce/api/pruebas/test_coordinacion_revision.py` (una o más por punto).

1. **COORD_ENTRAR sin revelar cuentas ni dejar afuera a nadie:** los fallos se cuentan en
   `coordinacion.IntentosCoordRce` (solo huellas sha256, nunca el texto) con dos contadores por el **usuario
   tecleado, exista o no la cuenta**: (a) persona + usuario (el correo de la sesión de persona, no el token: abrir otra
   sesión no reinicia la cuenta) → 3 fallos = 15 min, como Diego; (b) tope global holgado del usuario → 30 fallos de
   cualquier persona en una ventana de 60 min = 15 min para todos (hace falta que al menos 3 personas distintas se
   pongan de acuerdo; contra el ataque repartido). Sin cuenta se calcula igual un hash (`check_password` contra una
   huella simulada) y se cuenta el fallo: mismo mensaje, misma espera, mismo costo. Entrar bien borra el contador de
   esa persona; el tope global sigue su ventana. El conteo no tiene carrera: `get_or_create` + `select_for_update`
   en una transacción y el incremento es un `UPDATE … n = n + 1` (`F()`); el paso a espera es un UPDATE condicional
   (una sola petición lo gana y lo audita). Sin cuenta no se audita (no hay firma, y lo tecleado puede ser cualquier
   cosa); con cuenta, cada fallo y cada paso a espera (`COORD_BLOQUEO`, nuevo).
2. **La auditoría dice qué kine actuó:** todas las COORD_* (también los intentos fallidos y los bloqueos) escriben en
   USUARIO_EMAIL el correo de la sesión de persona (`ctx["email"]`), no `coordinacion`/`pulse`; la cuenta de
   coordinación sigue en FIRMA (y en ID_ENTIDAD en las de sesión y clave).
3. **Topes en COORD_CORREGIR:** NOMBRE 150, SEXO 20, DIAGNOSTICO y DIAG_REM 500, MOTIVO_EGRESO y DESTINO_EGRESO 200
   unidades UTF-16; más largo → `«Etiqueta»: máximo N caracteres.` (VALIDACION, sin escribir). **COORD_CORREGIR_EVENTO**
   exige una fecha de calendario real: «Esa fecha no existe.» (VALIDACION; en Diego, el 30 de febrero pasa la
   expresión regular y `turnoLogico` se cae). COORD_CORREGIR sigue aceptando las fechas que V8 corre, como Diego.
4. **COORD_CAMBIAR_CLAVE** cierra las otras sesiones de la cuenta (la que cambia sigue viva) y la clave actual errada
   cuenta en el mismo contador persona + cuenta de COORD_ENTRAR (`COORD_INTENTO_FALLIDO` «clave actual incorrecta al
   cambiarla»; tres → espera, también para entrar). **Clave temporal:** una sesión abierta con clave temporal solo
   puede COORD_CAMBIAR_CLAVE (y COORD_ESTADO/COORD_SALIR); el resto responde NO_AUTORIZADO «Tu clave es temporal:
   cámbiala…» (Diego lo exige solo en la pantalla). **Tope de sesiones:** 5 vivas por cuenta; abrir la sexta cierra la
   más vieja (no se rechaza, para que nadie pueda dejar afuera a la dueña abriendo sesiones).

Diferencias de paridad que esto declara (`paridad/rce/2b/diferencias.json`, paso `final`, `hojas.AUDIT_LOG` en los
5 escenarios): USUARIO_EMAIL con el correo del kine; 01_sesion suma la fila COORD_BLOQUEO del tercer fallo;
02_claves suma el COORD_INTENTO_FALLIDO de la clave actual errada (paso 4). Ninguna respuesta de paso cambia.
`FallosCoordRce` queda solo con `temporal` (migración `coordinacion/0003`; nada estaba desplegado).

### Familia 2c: Camas y pacientes (15 acciones)

`rce/api/acciones/pacientes.py` (registro) sobre `rce/logica/camas.py` (lo ya portado en el bloque 1 y en 2a:
lecturas de cama, ingreso, alta, traslado a cama vacía, identificación e historia de entrega) y
`rce/logica/pacientes.py` (lo nuevo: `desegresarPaciente`, `intercambiarCamas`, `limpiarCama`, `obtenerArchivados`,
`buscarPacientes`, `episodiosPorRut` de svc_camas.gs; `guardarMetasCama` de svc_kaptus.gs; `confirmarDispositivos`
de svc_eventos.gs). Las escrituras pasan por `_auditar`, como en Diego. Paridad: `servidor/paridad/rce/2c/`
(5 escenarios, 90 pasos). Pruebas propias: `rce/api/pruebas/test_pacientes.py` y `test_pacientes_revision.py`.

Decisiones tomadas sin preguntar (2c):

1. **Registro de accesos (6.3):** GET_TODAS_CAMAS, GET_CAMA, GET_ARCHIVADOS, GET_BUSCAR_PACIENTE, GET_RUT_PREVIO,
   INGRESAR_PACIENTE y GUARDAR_IDENTIFICACION van con `identidad`: dejan los episodios cuyas filas salen con nombre,
   RUT o código del paciente (el código lleva iniciales y apellido); sin PATIENT_ID, `sin-pid:<cama|archivo|busqueda|
   rut>:<cama>`. GET_RUT_PREVIO anota el episodio aunque la respuesta solo traiga la cama y el nombre.
2. **Topes de largo:** todo texto de primer nivel de `datos` tiene tope (2000 unidades UTF-16 si no tiene uno propio;
   `nombre` 150, `rut` 20, `q` 200, `diagnostico` y `motivo` 500, `motivoEgreso`/`destinoEgreso` 300, `texto` de la
   historia 25 000, identificadores de cama 20, de archivo y episodio 80). Más largo: «El campo «x» pasa de N
   caracteres.» (VALIDACION, antes de leer o escribir; las escrituras lo auditan `_RECHAZADO` sin el texto). Diego
   no tiene topes (GUARDAR_IDENTIFICACION recorta en silencio nombre a 80 y diagnóstico a 200: eso se conserva
   debajo del tope). Ningún escenario de paridad cambia.
3. **Candado:** las escrituras que en Diego usan `conLock` (INGRESAR_PACIENTE, DAR_ALTA, DESEGRESAR,
   INTERCAMBIAR_CAMAS, MOVER_A_CAMA_VACIA, LIMPIAR_CAMA, GUARDAR_IDENTIFICACION, GUARDAR_HISTORIA_ENTREGA,
   CONFIRMAR_DISPOSITIVOS) corren bajo el candado de escritura del RCE (transacción; ocupado → LOCK_TIMEOUT sin
   escribir nada). GUARDAR_METAS también, aunque Diego no lo usa (ver «Revisión de seguridad del PR #48»).
4. **Auditoría con el kine:** la fila de `_auditar` lleva el correo y la firma de la sesión de persona (`ctx`), como
   Diego; DESEGRESO_RESPALDO y DESEGRESO también.
5. Oráculo: `scripts/rce-oraculo.cjs` expone `COL` (los derivados de esquema.gs que el simulador no carga y que
   `desegresarPaciente` usa) y acepta `«dato:N:campo»` en los datos de un paso (`data[campo]` del paso N: el
   idArchivo de un DAR_ALTA). Los escenarios siembran completas (todas las columnas, vacías) las filas que una
   acción copia o fotografía (camas de 02 y 03, hitos), porque el simulador solo guarda las celdas escritas y en Apps
   Script `repoBuscarPorId` devuelve la fila entera.

Diferencias deliberadas (2c): una sola, de la regla `filas_ralas_del_simulador`: el respaldo DESEGRESO_RESPALDO del
escenario 02 trae en Django la columna CORRECCIONES_JSON vacía, como en Apps Script (el simulador la omite).

Comportamientos de Diego portados tal cual (2c, para que él decida):

- LIMPIAR_CAMA audita `LIMPIAR_CAMA_ARCHIVA` sin correo ni firma y con el **nombre del paciente** en el resumen
  (desde el PR #48 el resumen se guarda cifrado); y responde ok con una cama que no existe.
- INTERCAMBIAR_CAMAS no revisa que las camas estén ocupadas: con una libre mueve al paciente y deja la otra
  desocupada con STATUS_CAMA vacío (no «Libre»), y el hito de esa cama queda sin PATIENT_ID (escenario 03, paso 12).
- GUARDAR_IDENTIFICACION borra el RUT y el diagnóstico si no vienen en `datos` (escenario 04, paso 6).
- GUARDAR_HISTORIA_ENTREGA cambia por «Paciente» cualquier palabra igual a una parte del nombre de 3 letras o más
  («rosa en la cara» → «Paciente en la cara»).
- CONFIRMAR_DISPOSITIVOS dice «(instalados 8/12/2026)» aunque esa fecha no se aplicó (no es AAAA-MM-DD).
- GET_CAMA sin `idCama` responde `Cama "undefined" no encontrada.`; GET_ARCHIVADOS busca `q` sin quitar acentos (el
  buscador global sí los quita).
- DESEGRESO_RESPALDO guarda en AUDIT_LOG la fila de archivo sin nombre ni RUT, pero con COD_PACIENTE (iniciales y
  apellido), diagnóstico y observaciones (desde el PR #48, cifrado).
- INGRESAR_PACIENTE guardaba `fechaIngreso` tal cual aunque no fuera una fecha (Diego lo sigue haciendo); desde la
  revisión 2 del PR #72 (M2-a) Django la rechaza (ver «Hora exacta del ingreso»); una `horaIngreso` inválida se ignora y vale la hora actual (escenario 05, paso 10; no se valida, para no cambiar
  qué acepta la pantalla).
- El orden de GET_ARCHIVADOS, GET_BUSCAR_PACIENTE y GET_RUT_PREVIO usa `localeCompare`; Django lo aproxima (signos <
  dígitos < letras, sin acentos ni mayúsculas). Con fechas AAAA-MM-DD da lo mismo; con identificadores raros podría
  diferir en el desempate.

### Revisión de seguridad del PR #48 (arreglos sobre 2c)

Pruebas: `rce/api/pruebas/test_pacientes_revision.py` (una o más por punto); escenario de paridad
`paridad/rce/2c/escenarios/05_revision.json` (12 pasos, grabado con el código de Diego).

1. **Identidad cifrada en reposo al auditar y archivar:** `AUDIT_LOG.RESUMEN` y `ARCHIVO_PACIENTES.DESEGRESO_JSON`
   entran a `rce.esquema.IDENTIDAD` y se cifran enteras (Fernet, como NOMBRE y RUT): cubre el nombre de
   LIMPIAR_CAMA_ARCHIVA, COD_PACIENTE/diagnóstico/observaciones de DESEGRESO_RESPALDO, nombre y RUT de
   COORD_CORRIGE_FICHA y el COD_HOSPITAL de la foto de desegreso. `repo` las descifra al leer: ninguna respuesta ni
   paso de paridad cambia. Migración `rce/0005`: DESEGRESO_JSON pasa de JSON a texto y lo que ya estaba en claro se
   cifra (repetible). Las firmas de esas dos hojas cambian, así el próximo traslado reescribe sus filas cifradas;
   `rce_ensayo_traslado --inventados` sigue LIMPIO (9 comprobaciones). Costo: nadie busca ni cuenta por esas
   columnas; GET_AUDITORIA (2i) tendrá que descifrar lo que muestre (filtrar por ACCION, fecha o PATIENT_ID en la
   base, que siguen en claro).
2. **GUARDAR_METAS bajo `con_candado`** (diferencia deliberada con Diego, que no lo usa): `repo.actualizar` reescribe
   la fila entera de la cama y sin candado podía pisar un alta o un traslado simultáneo. Con el candado ocupado
   responde LOCK_TIMEOUT; un error interno sale como `guardarMetasCama: <tipo>`.
3. **Topes y tipos** (`rce/api/topes.py`, común a las familias): los topes valen también para los alias (`NOMBRE`,
   `PAC_NOMBRE`, `RUT`, `ID_CAMA`, `DIAGNOSTICO`, `FIRMA_KINE`…) y para todo texto anidado (`metas`: tope de su clave
   o el del campo; profundidad máxima 20). Los campos de texto (nombre, RUT, diagnósticos, motivos, firma, fechas,
   `q`…) que llegan como número, booleano, objeto o lista son VALIDACION «El campo «x» debe ser texto.»; los ids de
   cama aceptan texto o número. Diego aceptaría todo eso con `String()`. `horaIngreso` NO se valida como hora
   (inválida = hora actual, como Diego); `fechaIngreso` sí, desde la revisión 2 del PR #72 (diferencia declarada en 05).
4. **GET_ARCHIVADOS sin cargar la tabla entera:** la base filtra por FECHA_EGRESO cuando `desde`/`hasta` empiezan con
   una fecha real (superconjunto exacto: luego se aplica la comparación de textos de Diego); el orden y `limite` se
   deciden con ID_ARCHIVO y FECHA_EGRESO (sin descifrar); `q` descifra solo nombre, código y diagnósticos de lo que está
   en rango; las filas enteras se bajan solo para lo que se responde. Costo anotado: **sin `limite`** Diego responde
   todo el archivo, así que se bajan y descifran todas las filas en rango (contrato sin cambios).

Decisiones de Manuel/Diego que se dejan tal cual (solo se listan): LIMPIAR_CAMA, DESEGRESAR, INTERCAMBIAR_CAMAS y
MOVER_A_CAMA_VACIA no exigen sesión de coordinación; la firma de GUARDAR_HISTORIA_ENTREGA se toma del cliente;
INGRESAR_PACIENTE no revisa si el RUT ya está activo en otra cama.

### Familia 2d, parte 1: lecturas de evoluciones y plantillas (9 de 11 acciones)

`rce/api/acciones/evoluciones_lectura.py` (registro) sobre `rce/logica/evoluciones_lectura.py` (lo nuevo:
`_ubicarEvolucionDeTurno`, `obtenerEvolucion`, `obtenerEvolucionPrevia`, `obtenerEvoTurno`,
`obtenerEvolucionesRecientes`, `_pronoAbiertoTS`, `contarReintubaciones` de svc_evoluciones.gs),
`rce/logica/plantillas.py` (`plantillaGuardar`, `plantillaDesactivar`, `_plantComodinesMalos` de svc_plantillas.gs) y
`rce/logica/evoluciones.py` (GET_EVOS_DEL_DIA y GET_PLANTILLAS, portados en 2a para GET_BOOT). Acciones: GET_EVOLUCION,
GET_EVO_TURNO, GET_EVOLUCION_PREVIA, GET_EVOLUCIONES_RECIENTES, GET_EVOS_DEL_DIA, GET_REINTUB_N, GET_PLANTILLAS,
PLANTILLA_GUARDAR, PLANTILLA_RETIRAR. GUARDAR_EVOLUCION y ANULAR_EVENTO son la parte 2 (otro PR); la parte 2 puede
reutilizar `obtener_evolucion_previa`, `prono_abierto_ts` y `ubicar_evolucion_de_turno`. Paridad:
`servidor/paridad/rce/2d/` escenarios `1_*` (3 escenarios, 62 pasos; base `_comun_1.json`). Pruebas propias:
`rce/api/pruebas/test_evoluciones_lectura.py`.

Decisiones tomadas sin preguntar (2d-1):

1. **Registro de accesos (6.3):** GET_EVOLUCION, GET_EVO_TURNO, GET_EVOLUCION_PREVIA, GET_EVOLUCIONES_RECIENTES y
   GET_EVOS_DEL_DIA van con `identidad`: entregan evoluciones con PAC_NOMBRE y COD_PACIENTE (también la `_PREVIA_DIA`
   anidada). Sin PATIENT_ID, `sin-pid:evo:<cama>`. GET_REINTUB_N (solo cuentas por PATIENT_ID) y las plantillas, no.
2. **Topes y tipos** (`rce/api/topes.py`): `turnoKey` 30, `patientId` 80, `fecha` 30, `limite` 20, `dueno` 100,
   `caso` 100, `nombre` 200, `cuerpo` 10 000 (los topes de Diego, 15/40/4000 después de recortar, siguen debajo con sus
   mensajes), `token` 200; textos que llegan con otro tipo son VALIDACION; `idCama`, `id` y `limite` aceptan texto o
   número. `pids` tiene que ser una lista (o faltar / null) de textos o números, a lo más 1000 (Diego: un texto cae en
   «pids.map is not a function», INTERNO). Ningún escenario de paridad cambia.
3. **Candado:** PLANTILLA_GUARDAR y PLANTILLA_RETIRAR bajo el candado de escritura del RCE (Diego usa `conLock`);
   ocupado → LOCK_TIMEOUT sin escribir ni auditar. Las lecturas no lo toman, como Diego.
4. **Filtro en la base:** Diego baja una columna (o la hoja entera en `_ubicarEvolucionDeTurno`) y filtra en memoria;
   aquí la base adelanta un superconjunto exacto (la celda contiene el valor buscado, o la columna quedó vacía porque
   la celda vive en `x_crudo`/`x_desborde`, p. ej. un ID_CAMA numérico) y luego se aplica la comparación de Diego
   (`String(celda).trim() === valor`); solo se bajan enteras las filas que calzan. Los controles y eventos del celular
   de GET_EVO_TURNO se leen así (una sola vez: Diego lee los controles dos veces sin escrituras de por medio) en vez de
   con `kaptus_lote.controles_de_episodio`, que baja la hoja entera. GET_REINTUB_N filtra por PATIENT_ID en la base de
   a 500. El orden `localeCompare` de TURNO_KEY (recientes, pronación) se aproxima con el orden de textos: con claves
   AAAA-MM-DD-Dia|Noche da lo mismo. Pendiente que no es de esta parte: GET_EVOS_DEL_DIA (2a) sigue bajando la
   columna TURNO_KEY entera y PROCEDIMIENTOS entera.
5. Paridad: la única diferencia declarada (`paridad/rce/2d/diferencias.json`) es la de 2b: la fila COORD_ENTRADA del
   paso 0 de `1_plantillas` lleva el correo del kine en USUARIO_EMAIL. El oráculo no necesitó cambios.

Comportamientos de Diego portados tal cual (2d-1, para que él decida):

- PLANTILLA_GUARDAR y PLANTILLA_RETIRAR toman la firma dueña del cliente (`dueno`), no de la sesión: cualquier kine
  con sesión puede crear, editar o retirar plantillas a nombre de otra firma (Diego: «la firma es la misma confianza
  con la que se firma la evolución»). Retirar una de la UNIDAD guarda ACTUALIZADO_POR = `dueno` o «coordinacion»,
  no la firma de la sesión de coordinación.
- `{}` cuenta como comodín desconocido («Comodín desconocido: {}»); `{ plan }` y `{Dia}` valen (se recortan y pasan a
  minúsculas).
- GET_EVOLUCION_PREVIA sin `turnoKey` compara contra el texto «undefined» y devuelve la última evolución de la cama;
  GET_EVOLUCIONES_RECIENTES con `limite` 0 vale 14 (`|| 14`), con `"abc"` devuelve `[]` y con -1 todas menos la
  última (`slice`).
- GET_EVO_TURNO sin `patientId` toma la primera fila del turno aunque sea de otro episodio (cama rotada) y entonces no
  trae lo del celular; la previa y la pronación se leen por cama, no por episodio (decisión de Diego del 6-ago-2026).

### Familia 2d, parte 2: GUARDAR_EVOLUCION y ANULAR_EVENTO (2 de 11 acciones; con la parte 1, 2d entera)

Módulo `rce/api/acciones/evoluciones_escritura.py`; lógica en `rce/logica/evolucion_escritura.py` (guardar, anular,
`_ubicarFilaGuardado`, prono), `evolucion_comun.py` (validación, cálculos respiratorios, fechas del turno, dispositivos y
`_syncCamaDesdeEvolucion`), `evolucion_efectos.py` (procedimientos, timeline del guardado, evaluaciones a la serie,
cultivo, reintubación) y `texto_clinico.py` (`generarTextoEvolucion`, idéntico carácter a carácter). Reutiliza de la
parte 1 `obtener_evolucion_previa`, `prono_abierto_ts` y `ubicar_evolucion_de_turno`.

Paridad: `servidor/paridad/rce/2d/escenarios/2_*.json` (base `_comun_2.json`), 5 escenarios, 34 pasos: texto de la
pantalla y re-guardado; texto del servidor con VM invasiva, sedación, hemodinamia, cálculos, auscultación, KTR/KTM,
evaluaciones (MRC, FSS, CPAx, PIM, dinamometría, deglución) y cultivo pendiente → resultado, nota del turno (hito y
notificación), BDT y test de apnea, prono → supino; VNI, CNAF, oxigenoterapia, válvula de fonación, desvinculación, RCP,
IMT, EMS, UPOT, transición de vía aérea sin evento (rechazo y hito); extubación + reintubación (REINTUBACIONES con
tiempo extubado), intubación, traqueostomía, decanulación; ANULAR_EVENTO pve_ext (+reintub), cambio_tot, decan y sus
rechazos; ingreso desde la evolución, KTM callada/declarada, controles de Kaptus, cama que rotó sin alta.

Decisiones tomadas sin preguntar:
- **Todo o nada.** Evolución, cama, procedimientos, timeline, evaluaciones, reintubación y notificación se escriben bajo
  `con_candado` en una transacción. Desde la revisión del PR #51 también evaluaciones y reintubación: los `try/catch`
  de Diego que siguen de largo (`_evalDesdeEvolucion`, `_registrarReintubacion`) ya no tragan el error (si fallan, se
  revierte todo y responde INTERNO). En Apps Script lo escrito antes de un error quedaba.
- **A EVOLUCIONES solo van columnas de la hoja** (como `esquemaObjetoAFila`): las llaves del payload que no son
  columnas (`PAC_FECHA_INGRESO`, `TRANS_MOTIVO`, `_VFON_HORAS`…) no se guardan en `x_extras`.
- **Topes de entrada** que no rechazan lo que manda la pantalla (~400 llaves sin `maxlength`): 5.000 unidades por
  texto; 50.000 (una celda de Sheets) para el texto clínico, sus bloques, plan, nota y toda llave `*_JSON`; cama y turno
  solo texto o número (40); firma, texto clínico, `tipo` y `patientId` solo texto. Diego los pasaría por `String()`
  (p. ej. una cama `{…}` crea la evolución `CAMA_[object Object]_…`): diferencia deliberada, probada en
  `test_evoluciones_escritura.py` y no en la paridad.
- **Firma:** como Diego, `PLAN_FIRMA_KINE` es obligatoria y `autorizar` exige que sea la del kine de la sesión; la
  auditoría registra el correo y la firma de `ctx`.
- **Errores internos** responden `guardarEvolucion: <tipo>` / `anularEvento: <tipo>` sin el mensaje (Diego: el mensaje
  de JS; en ANULAR_EVENTO, `Error en ANULAR_EVENTO: …` del despachador).
- **Arreglo fuera de la familia:** `js.numero` escribía 0.9 como «9» (todo número entre 0 y 1); afectaba a lo ya
  portado que escribe decimales menores que 1 (p. ej. VENT_TI en el cuerpo de las pruebas). Prueba en
  `test_evoluciones_escritura.py`.

Diferencias de la paridad (en `2d/diferencias.json`): `CAMAS_ESTADO.VA_PREV_DIAS` vale 0 y no '' tras un re-guardado o
una anulación (regla `filas_ralas_del_simulador`: Apps Script lee la fila entera, VA_EXTERNO incluida); desde la
revisión del PR #51, las 3 filas `ANULAR_EVENTO_COPIA` de AUDIT_LOG en `2_04_eventos_anular` y ACTUALIZADO_POR de la
plantilla de la UNIDAD retirada en `1_plantillas` (ver abajo).

Defectos de Diego portados tal cual (para que él decida):
- `AISLAMIENTO` de la cama se reescribe en cada guardado con `PAC_AISLAMIENTO` del payload (si no viene, queda en falso).
- `val(a, b)` usa `b || ''`: un 0 o un falso de la cama se pierde si el payload no trae el campo.
- La KTM declarada de noche no se rechaza (`validarKTM` existe pero `validarPayloadEvolucion` no la llama).
- El servidor genera el texto solo si la pantalla no lo manda; la pantalla siempre lo manda (vista previa), así que
  el generador del servidor corre de verdad en ANULAR_EVENTO y en llamadas sin navegador.

Qué no cubre: los JSON del payload con formas raras (un `null` dentro de EX_RUIDOS_JSON lanza como en JS, pero el
mensaje difiere); `METAS_JSON` o `WEAN_PVE_JSON` de la cama que no sean objetos; el reloj `VM_POR_HORAS=FALSE`.

### Revisión de seguridad del PR #51 (arreglos sobre 2d)

Pruebas: `rce/api/pruebas/test_evoluciones_revision_pr51.py` (una por hallazgo, con los escenarios del comentario).
Antes de cambiar nada se miró qué manda la pantalla de Diego (`v2/index.html` de RCE-KINE 499358a): GUARDAR_EVOLUCION
**nunca manda PATIENT_ID** (lo toma el servidor de la cama); el ingreso es el botón «+ Ingresar Paciente» de una cama
libre (`abrirPanel(id, true)` → `ES_INGRESO: true` con nombre); la vista retrospectiva («✏️ Ver / editar» un día pasado,
`sabEditar`) permite re-guardar turnos pasados; ANULAR_EVENTO manda solo `{idCama, turnoKey, tipo}`; las plantillas
mandan como dueño `_plantFirma()` (la firma del formulario) o UNIDAD. Los escenarios de paridad «ingreso» y «cama que
rotó sin alta» (`2_05`) siguen idénticos a Diego.

Diferencias deliberadas con Diego (todas rechazan con VALIDACION **antes de escribir nada**, salvo donde se dice):
- **GUARDAR_EVOLUCION, la cama:** no existe → rechazo (Diego guardaba la evolución huérfana). Un `PATIENT_ID` del
  cliente (solo texto) distinto del de la cama → rechazo (Diego pisaba la identidad del paciente nuevo). Cama libre
  (`OCUPADA` falso) → rechazo, **salvo el ingreso** (`ES_INGRESO` verdadero, con nombre, sin PATIENT_ID): es el único
  camino legítimo de la pantalla, y entonces un PATIENT_ID que hubiera quedado en la fila no se hereda. Un turno de
  más de un día antes de `FECHA_INGRESO` del paciente actual → rechazo (la vista retrospectiva sobre una cama que ese
  día tenía otro paciente). En un turno pasado, si la fila de ese turno es de otro paciente → rechazo (Diego creaba
  una fila «ajena» con el paciente de hoy).
- **TURNO_KEY** tiene que ser `AAAA-MM-DD-Dia|Noche` con una fecha que existe (Diego armaba `undefined-…`).
- **Turno anterior al `ULTIMO_TURNO_KEY` de la cama** (Diego deja corregir turnos pasados y la cama retrocedía a ese
  estado): la evolución, los procedimientos y el timeline se guardan; la cama no se toca salvo `TIMELINE_JSON`.
- **Ningún `repo.actualizar` se ignora:** si no encuentra su fila lanza `EscrituraFallida` y se revierte todo (INTERNO).
- **Efectos:** reintubación y evaluaciones en la misma transacción, sin tragar el error. Re-guardar con `EXT_REINTUB`
  desmarcado (falso en el payload; si calla, se hereda) borra la fila `<ID_EVOLUCION>_REINTUB` de REINTUBACIONES. Una
  evaluación corregida en el mismo turno (otra cifra de la misma escala en la misma evolución) deja la anterior ANULADA
  (no se borra), saca su hito del timeline y registra la nueva (Diego sumaba una segunda). Ningún escenario de paridad
  re-guarda con estos cambios, así que la paridad no se mueve.
- **Hito de ingreso sin diagnóstico:** «Ingreso UCI. Dx: Sin especificar», nunca el nombre (TIMELINE.TEXTO y
  CAMAS_ESTADO.TIMELINE_JSON van en claro). No se cifraron esas columnas: el timeline se lee y se filtra en muchos
  lugares (lecturas, sábana, entrega, coordinación) y el texto neutro cierra la fuga con menos superficie.
- **ANULAR_EVENTO:** todas las lecturas y validaciones dentro del candado (desde 0b22283 Diego también); exige la
  evolución **viva** (en EVOLUCIONES: una archivada se rechaza y no se revive ni reocupa la cama, Diego la recreaba en
  EVOLUCIONES) y la cama existente y ocupada; deja en AUDIT_LOG una fila `ANULAR_EVENTO_COPIA` (antes de la fila
  ANULAR_EVENTO) con la copia de lo borrado en RESUMEN, que se guarda cifrado, y desde 0b22283 el `motivo` (Diego lo
  exige pero no lo guarda en ninguna parte); va en la misma transacción: sin copia no hay anulación. Paridad: `2_04_eventos_anular`, ruta `hojas.AUDIT_LOG` declarada con lo que da Django.
- **Plantillas (PR #50):** una plantilla personal solo se guarda o retira si `dueno` es la firma de la sesión
  (NO_AUTORIZADO, después de los rechazos de Diego, que conservan su mensaje); ACTUALIZADO_POR sale de la sesión (la de
  coordinación al retirar una de la UNIDAD: Diego escribía «coordinacion»; declarado en `1_plantillas`). No hay caso
  legítimo de la pantalla con otro dueño: el selector ofrece solo la firma propia o UNIDAD.
- **Entrada:** un número no finito (Infinity, 1e400) en cualquier campo de cualquier acción del RCE (`topes`); en
  GUARDAR_EVOLUCION y ANULAR_EVENTO además un número de más de 1e15 en valor absoluto o con dígitos no ASCII en un
  campo numérico, y un JSON en texto (`*_JSON`, TEXTO_BLOQUES) de más de 20 niveles → VALIDACION (antes: INTERNO por
  RecursionError, OverflowError o el desborde de una columna BIGINT). `parseFloat`/`parseInt` (`camas.flotante`,
  `js.entero`) y `ToNumber` ya solo leen dígitos ASCII, como JS (`float('٣')` de Python da 3).

Decisiones de Manuel y Diego que **no** se cambiaron (quedan listadas en el PR): un kine puede re-guardar la evolución
de otro (sin control de versión); ANULAR_EVENTO no pide coordinación (el motivo sí, desde 0b22283); la nota del turno va a
NOTIFICACIONES.DETALLE en claro. El pendiente del timeline al anular quedó resuelto en los residuos (abajo).

### Residuos de la segunda revisión del PR #51

Pruebas: `rce/api/pruebas/test_evoluciones_residuos_pr51.py`. Antes de cambiar se miró la pantalla de Diego
(`v2/index.html`): `ES_INGRESO` sale de `cIng`, que solo vale `'true'` al abrir con «+ Ingresar Paciente» (cama libre);
«✏️ Ver / editar» abre con `abrirPanel(id, false)`, así el re-guardado del turno de ingreso manda `ES_INGRESO: false`
(el servidor hereda la marca de la evolución previa) y el campo de fecha de ingreso va oculto. Diferencias deliberadas:
- **ES_INGRESO solo vale con la cama libre.** Sobre una cama ocupada se ignora como ingreso: corre el chequeo de fecha
  normal (Diego se lo saltaba), no reescribe `FECHA_INGRESO`/`TS_INGRESO` y la evolución nueva no queda marcada como
  ingreso ni deja hito de ingreso. El re-guardado del turno de ingreso sigue andando y conserva la marca heredada; la
  fecha de ingreso solo se mueve por COORD_CORREGIR. (Se porta tal cual de Diego: cualquier guardado con
  `PAC_HORA_INGRESO` distinta ajusta la HORA de `TS_INGRESO`, nunca la fecha.)
- **Un solo criterio de verdad para ES_INGRESO** (`esVerdadero`): Diego validaba con `=== true || 'true'` y procesaba
  con `esVerdadero`, así un `"SI"` o un `1` se saltaba la validación del ingreso (nombre obligatorio) y aun así ocupaba
  la cama. Se normaliza al entrar.
- **Tope de futuro para TURNO_KEY:** el turno vigente (`turno_logico` de la hora del servidor) más **un turno** de
  margen (la pantalla puede abrir el turno siguiente justo antes del cambio). Más adelante → VALIDACION sin escribir
  (un `2099-…` adelantaba `ULTIMO_TURNO_KEY` y los guardados reales dejaban de sincronizar la cama).
- **ANULAR_EVENTO, evolución sin PATIENT_ID** (legada): se rechaza; el cruce de paciente no puede hacerse. Solo
  pasaría si la cama tampoco tuviera PATIENT_ID, y una cama así ya se rechaza como libre.
- **ANULAR_EVENTO saca del timeline los hitos del evento anulado** (Diego los dejaba): los hitos de TIMELINE de la
  misma cama, paciente (igual, nunca vacío), fecha y turno, de tipo automático y con el TEXTO exacto de `PROC_TO_HITO`
  de los procedimientos que la anulación quitó de PROC_JSON. Si para un procedimiento hay más hitos que veces que
  figuraba (otro origen escribió uno igual) no se sabe cuál es: esos se dejan. Después rehace
  `CAMAS_ESTADO.TIMELINE_JSON` sin tragar el error (si falla, se revierte la anulación) y anota los textos quitados en
  la copia cifrada de AUDIT_LOG (`hitosQuitados`). Paridad: `2_04_eventos_anular` declara `hojas.TIMELINE`,
  `CAMAS_ESTADO[0|1].TIMELINE_JSON` y el nuevo RESUMEN de AUDIT_LOG.
- **GUARDAR_EVOLUCION: el PATIENT_ID se escribe SIEMPRE desde la cama** leída bajo candado (o se genera un uuid en un
  ingreso sobre cama libre); el del cliente solo se compara, recortado, y se rechaza si difiere. Diego usa
  `datos.PATIENT_ID || cama.PATIENT_ID`: un `"  "`, `"\t"` o `" pid-… "` pasaba la comparación y quedaba escrito en la
  evolución, en CAMAS_ESTADO y en TIMELINE, desligando al paciente real de su cama (revisión del PR #53). La pantalla
  de Diego no manda PATIENT_ID, así que ninguna grabación cambia (paridad igual, sin entrada en `diferencias.json`).
  En `evolucion_efectos.py` no queda escritura con el pid del cliente: los hitos se arman en el servidor sin
  `patientId` y el cultivo, la reintubación y la evaluación leen el de la cama o el de la evolución ya corregida.

### Diego 0b22283 (7.17-7.31): paridad de las 4 fallas y camas (PR A)

El port era contra 499358a; Diego publicó hasta 0b22283. Este PR trae lo que toca a camas, evoluciones y escalas y
regraba 2c, 2d y 2e contra 0b22283 (salvo `2d/2_02_vm_texto`, que cambia por el texto con dosis numéricas de 7.23 y
queda en 499358a hasta el PR C). Clasificación completa del diff: nota de la sesión (diego-731-clasificacion.md).

Portado (con la paridad del oráculo de 0b22283):
- **Restos del episodio** (`_CAMA_RESTOS_EPISODIO`, `camas.CAMA_RESTOS_EPISODIO`): ULT_PS, ULT_PIM*, firmas de
  MRC/FSS/PIM, AET_*, UPOT_*, VA_PREV_DIAS, TS_DATOS_VA, DISP_CONFIRMADO y APACHE2 se vacían en el alta y en
  LIMPIAR_CAMA (`limpiar_cama_interno`, con CORRECCIONES_JSON) y el ingreso los barre de una cama libre sucia.
  Escenario `2c/06_restos_episodio`.
- **Hora exacta del ingreso:** con `fechaIngreso` AAAA-MM-DD y `horaIngreso` válida, TS_INGRESO/TS_INICIO_VA/
  TS_INICIO_SOPORTE son esa fecha y hora (antes la hora iba a «hoy o ayer»). **Diferencia deliberada** (revisión
  del PR #72, M2): Diego mira la fecha solo por forma («1900-01-01», «2099-01-01» y «2026-99-99» le pasan e inflan o
  anulan los días de VM y VA); aquí una `fechaIngreso` AAAA-MM-DD que no existe, es posterior a hoy, con hora pasa de
  ahora + 10 min, o queda a más de `camas.INGRESO_DIAS_ATRAS` = 60 días atrás se **rechaza sin escribir**
  (`camas.fecha_ingreso_invalida`, VALIDACION «… No se ingresó al paciente»). No se cae en «ahora»: eso dejaría una
  hora falsa, y en el celular con la marca CELULAR, que manda sobre la evolución. Vale para el celular (`ts` con la
  forma de RE_TS fuera de rango → `NO_SE_INGRESO` con el motivo en `detalle`). No se usa «hoy o ayer» porque la
  pantalla de Diego invita a corregir la fecha si el paciente llegó antes; 60 días es el tope que sugirió la revisión
  (Diego no tiene tope). Revisión 2 (M2-a): una `fechaIngreso` no vacía que no sea exactamente AAAA-MM-DD
  («1900-01-01x», «1900-1-1», «no-es-fecha») también se rechaza, y los FECHA_* salen solo de la fecha validada (vacía =
  hoy); Diego la guarda cruda (diferencia declarada en `2c/05_revision`). Un paciente con más de 60 días en UCI se
  ingresa con una fecha dentro del tope y coordinación corrige la real (COORD_CORREGIR). La misma regla vale para el
  ingreso desde el formulario de evolución (GUARDAR_EVOLUCION con ES_INGRESO en cama libre y
  `PAC_FECHA_INGRESO`/`PAC_HORA_INGRESO`: rechazo sin escribir); sin `PAC_FECHA_INGRESO` la fecha del ingreso es la
  del turno, y también pasa por el tope hacia atrás (revisión 2, M2-b: un TURNO_KEY «2020-01-01-Dia» ya no deja 2020
  en FECHA_INGRESO; hacia adelante la acota `tope_turno_key`). En una cama ocupada sin TS_INGRESO (filas antiguas)
  esa fecha se ignora y se usa la hora del turno, para no trabar las evoluciones de una estadía larga. Las otras vías
  que fijan TS_INICIO_VA/TS_INICIO_SOPORTE salen de TS_INGRESO, de «hoy o ayer» (`ts_desde_hora`) o del celular
  (`kaptus_lote`, que ya exige no futura y no anterior a TS_INGRESO); ahí una hora de toma con un día que no existe
  («2026-06-31», que `new Date` corre al 1 de julio) es ahora `HORA_INVALIDA` (diferencia deliberada).
  COORD_CORREGIR (cuenta de coordinación con segundo factor) no se acotó: corrige fechas de estadías largas. El
  ingreso del celular (`kaptus_acciones`, con `ts`) deja además la marca CORRECCIONES_JSON
  `[{c:'FECHA_INGRESO', f:'CELULAR', …}]`. **Diferencia deliberada:** por /rce/api el `origen` del cliente se ignora
  (Diego lo toma de `datos.origen`; su pantalla nunca lo manda): la marca congela FECHA_INGRESO frente a la evolución,
  así que solo la pone el enlace (`camas.ingresar_paciente(…, origen_celular=True)`).
- **Identidad cruzada** (`_identidadDeOtraCama`, 7.24): GUARDAR_EVOLUCION rechaza un PAC_NOMBRE (sin tildes,
  mayúsculas ni espacios de más) o PAC_RUT que no son los de la cama y sí los de otra cama ocupada; no aplica a un
  ingreso real (cama libre: homónimos). Va antes del chequeo de PATIENT_ID, como Diego. **Diferencia deliberada**
  (revisión del PR #72, M1): Diego tampoco frena si el cliente manda `ES_INGRESO`, aunque la cama esté OCUPADA; así un
  formulario mezclado con `ES_INGRESO: true` guarda en la cama 3 el nombre del paciente de la cama 4 (escenario
  `2d/2_06_diego_731` paso 6, declarado en `2d/diferencias.json`). Django no confía en ese flag (con la cama ocupada
  ES_INGRESO no cuenta) y rechaza sin escribir. **Pregunta para Diego:** ¿lo arreglas primero en Apps Script (quitar
  `|| esVerdadero(datos.ES_INGRESO)` de `_identidadDeOtraCama`)? Si sí, la diferencia se borra al regrabar.
- **Pestaña vieja en GUARDAR_EVOLUCION** (falla 1): Django ya rechazaba; ahora con el mensaje de Diego.
- **ANULAR_EVENTO exige motivo** (7.26): «Elige el motivo de la anulación.» si `motivo` recortado tiene menos de 4
  unidades UTF-16; se revisa, como en Diego, antes que el tipo y fuera del candado. El servidor de Diego solo mira el
  largo: la lista (Error de digitación, Paciente equivocado, Duplicado, No ocurrió, Otro: …) vive en su pantalla
  (`ED_MOTIVOS`); no se inventó una lista en el servidor. Aquí el motivo (a lo más 200) queda en la copia cifrada.
  **Diferencia deliberada** (revisión del PR #72, m1): el motivo tiene que ser texto; `true`, números, listas u
  objetos (que Diego convierte con `String(x)`) reciben el mismo rechazo, sin escribir.
- **`_evalYaDelCelular`** (7.31, `evolucion_efectos.eval_ya_del_celular`): al guardar la evolución, una escala con el
  mismo valor que un evento EVALUACION vigente del celular de ese día y episodio no se repite en EVALUACIONES.
  Escenario `2d/2_06_diego_731` (con la identidad cruzada).
- **GET_TIMELINE/GET_PROCEDIMIENTOS sin id** y los mensajes de EVAL_REGISTRAR: ver 2e, puntos 1, 4 y 5.

Diferencias declaradas que se quitaron (Diego ya hace lo mismo): `2e/05_revision` pasos 2-6 (patientId de pestaña
vieja y los cuatro `anulaId` que no calzan: Diego ahora rechaza con el mismo mensaje y la misma fila `_RECHAZADO`; la
entrada final de AUDIT_LOG se rehízo con esos mensajes); `2d/2_04_eventos_anular` CAMAS_ESTADO[0].VA_PREV_DIAS (ya no
difería: Django y el oráculo dan ''). ANULAR_EVENTO «dentro del candado» deja de ser diferencia (texto arriba). Nuevas:
`2c/06_restos_episodio` (la misma regla filas_ralas de `02_ingreso_alta`) y `2d/2_06_diego_731` (ES_INGRESO sobre cama
ocupada: desde la revisión del PR #72 (M1) el paso 6 se rechaza; y filas ralas). Limpieza de esa revisión (m5): el
RUT con DV válido de `2c/02_ingreso_alta` pasó a 12.345.678-5 (regrabado contra 0b22283) y el de la siembra
`e2e/guardias-siembra/nota_synapse_cumple.json` y `scripts/guardias-django-gancho.prueba.cjs`, a 11.111.111-1. La copia de ANULAR_EVENTO trae el motivo.

Escenarios tocados: `2d/2_04_eventos_anular` (los pasos que anulan traen motivo; 4 pasos nuevos sin motivo o corto) y
`2d/2_05_ingreso_rotacion` (los dos controles de Kaptus tienen hora distinta: 0b22283 cuenta una vez las copias
idénticas del toque doble, que es del PR C; con horas distintas el escenario sigue probando «dos controles = 2 KTR»).

Grabaciones del celular (`paridad/movil`, de 499358a): `08`, `09` y `14` ven en lo final del RCE los AET_ACTIVA/
UPOT_ACTIVO en falso y la marca del celular; se declaran con valor exacto en `paridad/movil/diferencias_0b22283.json`
(lo leen `movil/pruebas/test_paridad.py` y `rce/pruebas/test_logica_kaptus_lote_paridad.py`) y el archivo se borra al
regrabar el celular contra 0b22283 (PR D).

Pendiente (no hecho, no se toca sin Manuel): **limpiar las camas libres sucias al migrar.** En la planilla real puede
haber camas libres con restos del paciente anterior (y marcas en CORRECCIONES_JSON) de antes del 10-dic; Diego dejó
`limpiarRestosCamasLibres()` para correr una vez desde el editor. El traslado a Django las copiaría tal cual. Opciones:
que Diego corra su función antes del corte, o un paso de `rce/traslado` que vacíe CAMA_RESTOS_EPISODIO y
CORRECCIONES_JSON solo en camas con OCUPADA falso (con ensayo sobre una copia del respaldo). El ingreso las barre igual.

No portado aquí (otros PR): texto con dosis numéricas y KAP_OTRAS_DETALLE, deduplicación de controles (PR C), REM e
indicadores, retiro de gases (PR B), COORD_* nuevas (PR C), celular y pantalla (PR D).

### Familia 2e: Timeline, procedimientos, eventos y escalas (11 acciones)

`rce/api/acciones/timeline_eventos.py` (registro) sobre `rce/logica/timeline.py` (`obtenerTimeline`, `agregarHito`,
`obtenerProcedimientos`, `obtenerHistorialPaciente`, `obtenerHistorialUnidad`, `gsaDeEpisodio`, `_hitoAnexoPrefijo`,
`_procClaveHito`), `rce/logica/eventos.py` (`cambiosEstaNoche`, `anexarEventoRapido`, `anularAnexo` y lo que llaman:
`_fechaEfectivaTurno`, `refTurno`, `_tsEventoTurno`, `_procNombreCiclo`, `_pronoSellarCiclo`) y
`rce/logica/evaluaciones.py` (`evalRegistrar`, `_evalRegistrarInterno`, `obtenerEvaluaciones`, `episodioEscala`).
`camas.agregar_hito_interno` se partió en `agregar_hito_sin_sync` + sincronizar (`_agregarHitoInternoSinSync` de
Diego). Acciones: GET_TIMELINE, GET_HISTORIAL_PACIENTE, GET_HISTORIAL_UNIDAD, GET_PROCEDIMIENTOS, AGREGAR_HITO,
ANEXAR_EVENTO, ANULAR_ANEXO, GET_CAMBIOS_NOCHE, GET_EVALUACIONES, EVAL_REGISTRAR, EPISODIO_ESCALA. Las escrituras pasan
por `_auditar`, como Diego. Paridad: `servidor/paridad/rce/2e/` (6 escenarios, 120 pasos). Pruebas propias:
`rce/api/pruebas/test_timeline_eventos.py`, `test_timeline_eventos_revision.py` (revisión del PR #52) y
`test_timeline_eventos_revision_2.py` (2ª revisión). Para la parte 2 de 2d (GUARDAR_EVOLUCION) quedan expuestas
`evaluaciones.eval_registrar_interno`, `eventos.prono_sellar_ciclo`, `eventos.ts_evento_turno`,
`eventos.fecha_efectiva_turno`, `timeline.proc_clave_hito` y `timeline.hito_anexo_prefijo`; `_timelineDelGuardado`,
`PROC_TO_HITO`, `_procLabelGenerico` y `_evalDesdeEvolucion` no se portaron aquí (solo los usa el guardado).

Decisiones tomadas sin preguntar (2e):

1. **Registro de accesos (6.3):** GET_HISTORIAL_PACIENTE y GET_HISTORIAL_UNIDAD (evoluciones con PAC_NOMBRE y
   COD_PACIENTE; sin PATIENT_ID, `sin-pid:evo:<cama>`) y GET_CAMBIOS_NOCHE (el NOMBRE de cada cama con cambios; sin
   PATIENT_ID, `sin-pid:cama:<cama>`) van con `identidad`. GET_TIMELINE también (revisión del PR #52): entrega los
   hitos de todos los ocupantes de la cama, así que deja fila con cada PATIENT_ID (sin él, `sin-pid:hito:<cama>`).
   GET_PROCEDIMIENTOS y GET_EVALUACIONES también (2ª revisión del PR #52): leen la historia de un `patientId` o un
   `idEvolucion` cualquiera; dejan el PATIENT_ID de lo entregado (procedimiento sin él, `sin-pid:proc:<cama>`) y,
   como GET_TIMELINE, nada si no entregaron nada.
2. **Topes y tipos** (`rce/api/topes.py`): ids de cama 20; `patientId`, `idEvolucion`, `idProc`, `anulaId` 80;
   `turnoKey`, `fecha` 30; `turno`, `hora` 10; `tipo`, `escala`, `origen`, `total`, `valor` 30; `proc`, `cultTipo` 200;
   `detalle`, `cultHallazgo` 2000; `firma`, `autor` 60 (Diego recorta después a 15 o 60, se conserva); `texto` del hito
   5000; `coordToken` y `autorEmail` 200; anidados (`items`, `datos`) 2000 por texto. Ids, `total` y `valor` aceptan
   texto o número; los demás campos de texto, solo texto. Ningún escenario de paridad cambia.
3. **Candado:** ANEXAR_EVENTO, ANULAR_ANEXO, EVAL_REGISTRAR, EPISODIO_ESCALA y AGREGAR_HITO bajo el candado de
   escritura del RCE (en Diego, `conLock` en las cinco). Ocupado → LOCK_TIMEOUT sin escribir ni auditar. Un error
   interno deshace todo (Diego deja lo que alcanzó a escribir: PROC_JSON sin su fila, o la fila sin su hito) y el
   mensaje lleva solo el tipo. EPISODIO_ESCALA valida antes del candado, como Diego.
4. **Filtro en la base:** Diego baja TIMELINE y PROCEDIMIENTOS enteras (ANULAR_ANEXO) o una columna entera
   (`repoLeerTodos` con filtro); aquí la base adelanta el superconjunto exacto y después se aplica la comparación de
   Diego (con o sin recortar, según la suya). GET_HISTORIAL_UNIDAD filtra por los PATIENT_ID de las camas ocupadas.
   CAMAS_ESTADO (una fila por cama) y CONFIG se leen enteras, como Diego.
5. **Un filtro que no vino** (GET_TIMELINE sin `idCama`, GET_PROCEDIMIENTOS sin `idEvolucion`): desde 0b22283 (falla 5)
   Diego responde VALIDACION «Falta la cama.» / «Falta la evolución.» (antes el `repoLeerTodos` de producción devolvía
   la hoja ENTERA y el simulador `[]`); Django igual, en paridad (`2e/01_lecturas`). Ya no es diferencia.
6. **Fechas como V8:** `_fechaEfectivaTurno`/`refTurno` corren los días que no existen (2026-02-30 → 2 de marzo) y con
   mes 13 o día 32 lanzan (INTERNO), como `new Date(...).toISOString()`.
7. Oráculo: `scripts/rce-oraculo.cjs` carga además `gsaDeEpisodio` de svc_gsa.gs (sin ella el simulador respondería
   el historial sin gases). Ninguna grabación anterior cambió (`comprobar`: 21 escenarios iguales).
8. Paridad: diferencias declaradas (`paridad/rce/2e/diferencias.json`): la de 2b (la fila COORD_ENTRADA lleva el
   correo del kine en USUARIO_EMAIL, 02_anexar paso 6 y 03_anular paso 8) y las de la revisión del PR #52 (abajo):
   ID_ENTIDAD/PATIENT_ID de AUDIT_LOG en 04_escalas_hitos y los 19 rechazos de 05_revision; y las de la 2ª revisión:
   los 10 rechazos de 06_revision_2 (abajo).

**Revisión de seguridad del PR #52 (diferencias deliberadas con Diego).** Comprobado antes de endurecer: la pantalla
de Diego (499358a, `v2/index.html`) llama EVAL_REGISTRAR solo desde `_evalAplicarTarjeta` con
`{idCama, escala, total, items, firma, origen:'tarjeta'}` (sin `patientId`, `fecha` ni `anulaId`) y EPISODIO_ESCALA solo
desde `escalaDesdeTarjeta` con `{idCama, escala, valor, items, firma}`, ambas solo si la cama tiene paciente
(`_epRetro`); la `firma` es la de `_pedirFirma` (formulario, la última del navegador o se pregunta). AGREGAR_HITO y
GET_TIMELINE no las llama la pantalla. Ningún flujo legítimo mide a un paciente que no está en la cama, así que se
eligió el rechazo (no la variante «guardar sin espejo»).

1. **EVAL_REGISTRAR (grave):** el paciente sale de la cama, bajo el candado; cama inexistente o vacía (sin PATIENT_ID
   o no OCUPADA) es rechazo, y un `patientId`/`PATIENT_ID` distinto del de la cama (pestaña vieja con P1 tras el alta de
   P1 y el ingreso de P2) es rechazo sin escribir nada: ni medición, ni hito, ni espejo `ULT_*`. Límite: la pantalla no
   manda `patientId`, así que una pestaña vieja que no lo mande mide al paciente que está hoy en la cama (para cerrarlo,
   la pantalla del bloque 4 debe mandar el `patientId` que tiene a la vista). Desde 0b22283 (falla 3) Diego también
   rechaza el `patientId` ajeno, con su mensaje («Esa medición es de un paciente que ya no está en la cama…»), que
   Django usa: ya no es diferencia. Sigue siéndolo la cama sin episodio u OCUPADA falsa con un `patientId` del cliente
   (Diego mide a ese paciente; aquí, rechazo).
2. **AGREGAR_HITO:** `idCama` obligatoria, de una cama ocupada con PATIENT_ID; paciente de la cama (otro `patientId`
   es rechazo); AUTOR y AUTOR_EMAIL siempre de la sesión (Diego deja que el cliente los pise); `tipo` solo `general` (el
   de Diego si no viene) o `nota` (los tipos «de persona» que pinta la línea de tiempo; `anexo`, `evaluacion`,
   `via_aerea`, `procedimiento`, `kine`… los genera el sistema); `fecha` validada como en el punto 5.
3. **Firma de la sesión** en EVAL_REGISTRAR y EPISODIO_ESCALA: vacía → la de la sesión; otra (también `FIRMA` o una de
   más de 15 caracteres) → rechazo «No puedes firmar como X: tu firma es Y.» (Diego guarda la que mande el cliente).
   Puede rechazar la firma que `_pedirFirma` recuerde de otro kine en un computador compartido: es lo buscado.
4. **`anulaId`:** solo anula una medición del mismo paciente y la misma escala, vigente; si no existe, no calza o ya
   estaba anulada, rechazo sin escribir. Desde 0b22283 (falla 3) Diego hace lo mismo, con un solo mensaje para los
   cuatro casos, que Django usa: ya no es diferencia (se quitaron los pasos 2-6 de `2e/05_revision` de
   `2e/diferencias.json`).
5. **`fecha` de EVAL_REGISTRAR** (y de AGREGAR_HITO): AAAA-MM-DD (`re.ASCII`, `\Z`), que exista, y a lo más un día
   después de hoy (`timeline.MARGEN_FUTURO_DIAS`: el turno Noche fecha el día en que empezó, el margen cubre un reloj
   corrido); hacia atrás no hay límite (correcciones retroactivas). Desde el 15-dic-2026 una evaluación de quien sigue
   ingresado tampoco puede ser de mañana: la frena el techo del rango (diferencia 43), no este margen, que sigue para
   AGREGAR_HITO. Diego guarda cualquier texto y lo espeja en
   `ULT_*_FECHA` (una fecha futura quedaría como «última» para siempre).
6. **AUDIT_LOG con cama y paciente** en EVAL_REGISTRAR, EPISODIO_ESCALA y AGREGAR_HITO. La respuesta a la pantalla no
   cambia: la acción pasa `{idCama, patientId}` aparte (`_auditoria`) y el despachador lo saca antes de responder.
7. **Menores:** regex de fechas con `re.ASCII` y `\Z` (`eventos._TURNO_KEY`, `_ISO`, `_TS`); ANULAR_ANEXO vacía la
   tarjeta si el episodio vigente se quedó sin hitos aunque queden de ocupantes anteriores (Diego solo si la cama se
   queda sin ninguno); `_sincronizar_timeline_cama` corre en su propio punto de guardado (su error se traga sin dejar
   la transacción a medias; el insert del hito no se protege, así que AGREGAR_HITO nunca responde ok sin hito); un
   `repo.actualizar` que no encuentra su fila (espejo `ULT_*`, anulación, escala del episodio, tarjeta vacía) lanza y
   el candado deshace todo (INTERNO).

En paridad, 04_escalas_hitos quedó solo con flujos legítimos (pasos 8, 10, 12 y 27 ya no mandan firma ajena,
`patientId` ajeno ni hito sin cama) y los casos hostiles, grabados con el código de Diego, están en 05_revision.
El paso 9 corregía un MRC con fecha 01-12, anterior al ingreso (05-12): por la diferencia 43 ahora se rechaza, así que esa
fecha pasó a 05-12 en el escenario. La grabación coincide con la del oráculo de 0b22283 (`rce-oraculo.cjs comprobar 2e`). El
rechazo se prueba en `rce/pruebas/test_rango_hospitalizacion.py`.
La paridad del RCE corre con el respaldo de ULT_DINAMO, ULT_COOP y ULT_PS apagado (`rango.SIN_FECHA`): los escenarios los
siembran a mano, sin la evolución de donde salen.

**2ª revisión de seguridad del PR #52 (diferencias deliberadas con Diego).** Escenario `06_revision_2` (12 pasos,
grabado con el código de Diego, que en cada caso escribe); de 02_anexar salieron los tres pasos que ahora se rechazan
(HEPA y procedimiento sobre la evolución archivada, fecha 2026-02-30) y se volvió a grabar: queda en paridad exacta.

1. **Nada sobre el archivo (grave):** ANEXAR_EVENTO y ANULAR_ANEXO rechazan, aun con clave de coordinación, si la
   evolución del turno está en EVOLUCIONES_ARCHIVO (`ubicar_evolucion_de_turno` → `vivo` falso), como ANULAR_EVENTO.
   Diego reescribe PROC_JSON del egresado, inserta en PROCEDIMIENTOS y TIMELINE, o borra su hito y su procedimiento.
2. **Sin paciente no hay evento:** ANEXAR_EVENTO en una cama libre sin evolución (con clave) es rechazo; Diego deja un
   hito con PATIENT_ID vacío que `_sincronizarTimelineCama` le muestra al próximo ocupante. Sigue entrando (como Diego)
   el de una evolución sin PATIENT_ID en una cama con paciente (ver «portados tal cual»).
3. **EVAL_REGISTRAR sin `try/except`:** si el hito de la medición falla, sube, el candado deshace la medición, la
   anulación y el espejo `ULT_*`, y responde INTERNO (Diego: `console.warn` y ok sin hito). El cache de la tarjeta se
   sigue tragando en su propio punto de guardado.
4. **Registro de accesos** en GET_EVALUACIONES y GET_PROCEDIMIENTOS (decisión 1 de arriba).
5. **Menores:** ANEXAR_EVENTO sin evolución con un `patientId` distinto del de la cama (pestaña vieja) y
   EPISODIO_ESCALA con un `patientId` ajeno son rechazo (Diego anota en el paciente de la cama); la firma del hito de
   ANEXAR_EVENTO sale solo de la sesión (nunca de `datos.firma`); el reloj de dispositivos (`DISP_*_FECHA`) usa
   `exigir_escrito`; la fecha de `turnoKey` se valida como la de EVAL_REGISTRAR (que exista, a lo más un día adelante;
   antes V8 corría 2026-02-30 al 2 de marzo) y el `turno` de AGREGAR_HITO solo puede ser `Dia` o `Noche`.

Comportamientos de Diego portados tal cual (2e, para que él decida):

- GET_TIMELINE lee por cama, no por episodio: entrega los hitos de los ocupantes anteriores de la cama (escenario
  01, paso 0). GET_HISTORIAL_PACIENTE sí filtra por episodio.
- Un hito de ANEXAR_EVENTO sobre una evolución sin PATIENT_ID toma el PATIENT_ID del ocupante actual de la cama
  (`_agregarHitoInternoSinSync`).
- EPISODIO_ESCALA fecha su hito hoy y en turno «Dia» aunque sea de noche; EVAL_REGISTRAR acepta valores negativos
  en escalas sin máximo (PIM −35, escenario 04 paso 10) y texto crudo en las que no tienen rango (decisión de
  Manuel/Diego en la revisión del PR #52: no se cambia).
- Las lecturas (timeline, historiales, evaluaciones) no tienen tope ni paginación (revisión del PR #52: no se cambia).
- ANEXAR_EVENTO y ANULAR_ANEXO escriben el `detalle` libre en el RESUMEN de AUDIT_LOG (desde el PR #48, cifrado).
- ANULAR_ANEXO sin clave de coordinación anula un anexo AJENO (de otro kine) del turno de hoy y del paciente en la cama:
  no mira el autor (2ª revisión del PR #52, decisión pendiente de Manuel/Diego).

### Familia 2j: Gases (2 acciones; 4 retiradas por Diego en la 7.29)

`rce/api/acciones/gases.py` (GET_GSA_DIA y GSA_PEGAR) y `rce/logica/gases.py` (porte de `svc_gsa.gs`, commit de Diego
0b22283). Paridad: `servidor/paridad/rce/2j/` (3 escenarios, 31 pasos, grabados contra 0b22283).

**Retiro de la importación por PDF (Diego 7.29, 10-dic-2026).** Diego sacó de `api.gs` GSA_IMPORTAR, GET_GSA_PENDIENTES,
GSA_ASIGNAR y GSA_DESCARTAR (la bandeja «sin emparejar»), el disparador de las 06:30 y su importador chico para Django,
y dijo que `POST /rce/gases` podía salir. Aquí salió todo: la puerta `POST /rce/gases` (`rce/api/importador.py`), su
llave `RCE_GASES_LLAVE_HASH` (settings y `.env.example`; si queda en un `.env` se ignora), el lector del texto del
informe y el emparejamiento por RUT. Las cuatro acciones están en `registro.RETIRADAS` (fuera de `FAMILIAS`, de
`solo_lectura` y de `pid_pantalla`). Las filas que ya se importaron siguen en GSA_IMPORTADAS y GET_GSA_DIA las lee
igual (escenario 2j/01).

**Diferencia declarada (2j/02).** La pantalla congelada en 499358a llamaba a las cuatro (botón 🧪, bandeja); la
0b22283 (PR D1) ya no las tiene y el adaptador dejó de envolver `gsaBandejaAsignar`. El mensaje propio sigue para
quien las llame igual (pantalla vieja en caché, un cliente cualquiera); volver a «Acción desconocida» es del PR C. Diego responde
«Acción desconocida: "…"» (VALIDACION); Django responde el mismo VALIDACION, después de autorizar y sin escribir nada
(ni la fila `_RECHAZADO` de AUDIT_LOG), con un mensaje que dice qué hacer: «La importación de gases por PDF se retiró
(RCE 7.29): … Pega el informe del laboratorio desde la tarjeta de la cama. No se guardó nada.». Con
`RCE_SOLO_LECTURA` se cortan como cualquier acción sin clasificar.

**Endurecimientos (también en el PR):**
1. GSA_PEGAR: la cama y su paciente se leen bajo el candado; si la pantalla manda `patientId` y no es el de la cama,
   rechazo VALIDACION sin escribir (desde la pantalla el `patientId` es obligatorio: `pid_pantalla`, PR #68). Fecha
   imposible («2026-02-30») u hora imposible («25:10») son VALIDACION (Diego solo miraba la forma). Un valor booleano,
   lista u objeto es VALIDACION (en Diego `Number(true)` es 1 y `Number([7])` es 7).
2. Topes (`rce.api.topes`): `idCama` ≤ 20, `patientId` ≤ 80, `fecha` ≤ 30, `hora` ≤ 10, cada valor pegado ≤ 40;
   `patientId`, `fecha` y `hora` solo texto. GET_GSA_DIA: `pids` tiene que ser lista (de a lo más 200, sin objetos ni
   booleanos): en Diego otra cosa era INTERNO.
3. GET_GSA_DIA entrega valores de laboratorio por paciente: deja los episodios en el registro de accesos (6.3).
   GET_GSA_PENDIENTES no (sus filas no están unidas a ningún paciente).
8. El lector no se cuelga con un informe malicioso (revisión de seguridad del PR #59). Dos formas de las expresiones
   de Diego tardaban tiempo cuadrático en Python: `^\s*X` con bandera m (desde cada inicio de renglón se recorrían
   todos los saltos siguientes: 50 000 saltos tardaban 48 s, y bajo el candado) y `\s*:?\s*` tras «RUT», «Petición» y
   las fechas (dos `\s*` seguidos se reparten el mismo blanco: 50 000 espacios tras «Petición», 12 s). Se escriben
   `^[blancos sin salto]*X` y `\s*(?::\s*)?`, que encuentran exactamente lo mismo (prueba que compara las viejas con
   las nuevas en 20 000 textos al azar —200 000 en una corrida a mano—: mismo final y mismos grupos; la paridad 2j
   sigue limpia). Medido con un
   informe patológico del tope: 10 ms; prueba `test_un_informe_patologico_del_tope_se_lee_en_menos_de_medio_segundo`.

**Comportamientos de Diego portados tal cual (para que él decida):**
- Un reintento cuyo informe trae una petición que ya quedó «ok» por otro camino cuenta como repetido y va a «copiados»,
  pero su fila vieja «sin_emparejar» se queda en la bandeja.
- GSA_ASIGNAR guarda `ID_CAMA` tal como lo manda la pantalla; GSA_PEGAR no valida rangos clínicos (un pH de 70 entra).
- El nombre del archivo PDF se guarda en ARCHIVO (Diego los nombra por cama, «gsa7.pdf»); si el laboratorio los nombrara
  con el nombre del paciente, quedaría ahí.
- Las expresiones del lector usan `\s` y `\b` de JavaScript (definidos a mano en Python); dos diferencias que no se
  portaron por ínfimas: `^` con bandera m de JS también parte tras U+2028/U+2029, y la ventana de 60 caracteres tras una
  fecha se cuenta en puntos de código (la de 160 tras una etiqueta sí va en unidades UTF-16, como JS).

**Qué no se verificó:** el Apps Script chico (no existe todavía) ni el texto real que devuelve Drive con un PDF real
del laboratorio (los informes de la paridad son inventados, armados con los formatos que describen los comentarios de
Diego); MariaDB local (corre en CI).

### Familia 2h: Entrega de turno y asignación (5 acciones)

`rce/api/acciones/entrega.py` (registro) sobre `rce/logica/entrega.py` (nuevo: `obtenerEntregaTurno` con `_entFicha`,
`_turnoCandidatoPve`, `_weaningClase`, `_entParams`, `_entMec` y `_hitoMotorEpisodio`; `guardarEntregaTurno`,
`obtenerEntregasTurno`, de svc_entrega.gs) y `rce/logica/turnos.py` (`guardarAsignacionTurno` de svc_turnos.gs; la
lectura y la poda ya estaban del bloque 1). Acciones: GET_ENTREGA_TURNO, GET_ENTREGAS_TURNO, GUARDAR_ENTREGA_TURNO,
GET_ASIGNACION_TURNO, SET_ASIGNACION_TURNO. Paridad: `servidor/paridad/rce/2h/` (4 escenarios, 46 pasos; las
diferencias declaradas son todas del escenario `04_endurecimientos`). Pruebas propias:
`rce/api/pruebas/test_entrega.py`; las guardias de Diego de la entrega (entrega_no_ajena, entrega_datos,
entrega_ancha, disp_fecha y la sección 5 de dispositivos_reglas, parte de servidor) en
`rce/pruebas/test_logica_entrega.py`. Los textos de la ficha (eventos, evaluaciones, alertas, parámetros) salen
idénticos carácter a carácter a los de Diego; svc_entrega.gs no llama a `generarTextoEvolucion`, así que
`texto_clinico.py` no se tocó.

Decisiones tomadas sin preguntar (2h):

1. **Registro de accesos (6.3):** GET_ENTREGA_TURNO va con `identidad` (entrega nombre, edad, diagnóstico y la
   historia del episodio de varias camas). Por ficha se anota el PATIENT_ID de la cama y, si la ficha se armó con
   una evolución de otro PATIENT_ID (cama sin paciente anotado), también ese; una ficha con datos y sin ningún
   PATIENT_ID deja `sin-pid:cama:<id>`. Una ficha vacía (cama libre sin evolución, cama inexistente) no se anota.
   GET_ENTREGAS_TURNO también va con `identidad` (revisión del PR #58): devuelve NOTAS, texto libre del kine que
   puede traer cualquier cosa de los pacientes, y CAMAS_IDS; anota `entrega:<ID>` por cada fila devuelta (nunca
   devuelve SNAPSHOT_JSON). GET_ASIGNACION_TURNO no entrega identidad.
2. **El paciente sale de la cama:** del cliente solo se toman las camas, la fecha y el turno (como Diego); un
   `patientId` en `datos` no cambia nada.
3. **Topes y tipos** (`rce/api/topes.py`): `idCamas` lista de a lo más 100 ids (texto o número de 20); fecha
   `aaaa-mm-dd` válida y turno `Dia`/`Noche` (Diego: con turno inventado arma una entrega con esa clave y con la
   fecha vacía en Noche lanza «Invalid time value», INTERNO); `key` 30; `data` texto de a lo más 10 000 y 3 niveles;
   `snapshotJson` texto de a lo más 50 000 (y se corta a 45 000, como Diego); `notas` 50 000; `kineRecibe` 40;
   `resumen` objeto con `ocupadas`/`enVM` enteros entre 0 y 10 000; `limite` texto o número. GUARDAR_ENTREGA_TURNO
   exige además FECHA texto `aaaa-mm-dd` que exista (ni 2026-02-30 ni con hora) y TURNO `Dia`/`Noche`, dentro del
   candado y antes de escribir; si no, VALIDACION y `GUARDAR_ENTREGA_TURNO_RECHAZADO` en la auditoría (revisión del
   PR #58; Diego guarda lo que llegue, o vacío). Paridad: pasos 8 a 12 de `04_endurecimientos`; el paso 1 de
   `03_historial` (snapshot cortado) ahora manda fecha y turno.
4. **Asignación revisada** (`turnos.asignacion_limpia`): tiene que ser un objeto; `team` una lista de a lo más 50
   firmas (texto o número de 20), cortada a 6 como Diego; `assign` un objeto de a lo más 100 camas (clave de 20) con
   firma (texto o número de 20) o null. Diego guarda una lista en `assign` y «[object Object]» en `team`, y con
   `null` lanza (INTERNO). Las claves extra se descartan, como Diego. Vive en `PropiedadScript` (`ASIG_TURNO_` ya
   estaba admitido: sin migración) y la comparte el celular (`kaptus_acciones.mis_camas`).
5. **Firma de la sesión:** KINE_ENTREGA y AUTOR_EMAIL de ENTREGAS_TURNO salen de la sesión; `kineEntrega` del cliente
   no se usa (Diego lo prefiere a la firma de la sesión).
6. **Candado:** GUARDAR_ENTREGA_TURNO y SET_ASIGNACION_TURNO bajo `con_candado`, con la revisión de la asignación
   dentro; ocupado → LOCK_TIMEOUT sin escribir ni auditar; una falla al escribir deshace la transacción y responde
   `<función>: <tipo de error>` (INTERNO). Las lecturas no lo toman, como Diego.
7. **Lectura acotada:** de EVOLUCIONES se baja la columna ID_CAMA y después solo las filas de las camas elegidas; de
   PROCEDIMIENTOS, cuatro columnas (Diego baja la hoja entera); de ENTREGAS_TURNO, las cabeceras sin el snapshot.
8. **Cifrado (revisión del PR #58, 6.3):** ENTREGAS_TURNO.SNAPSHOT_JSON y NOTAS están en `rce.esquema.IDENTIDAD`:
   se guardan cifradas y `repo` las descifra al leer, así ninguna respuesta cambia. SNAPSHOT_JSON deja de ser un
   JSONField y queda texto (cifrado): un snapshot cortado a 45 000 ya no es un JSON inválido en la base. Migración
   `rce/0006_2h_cifrar_entregas_turno` (AlterField + cifrado de las filas que estuvieran en claro, repetible).

Comportamientos de Diego portados tal cual (2h, para que él decida):

- SNAPSHOT_JSON guarda la entrega completa que arma la pantalla, **con los nombres** de los pacientes (fichas con
  nombre, edad, diagnóstico): es el historial del documento tal como se emitió. Vive en ENTREGAS_TURNO (base clínica,
  no en las tablas vetadas), cifrado (decisión 8), y ninguna acción lo devuelve; no se cruza con las camas. Si se
  prefiere sin nombres, hay que decidir el criterio (anonimizar como GUARDAR_HISTORIA_ENTREGA o no guardarlo).
- Una cama libre muestra la evolución del turno del paciente que se fue (sin PATIENT_ID en la cama no hay filtro de
  «ajena»): sale su nombre y queda en el registro de accesos. Una cama que no existe sale como ficha vacía.
- El ID es `ENT_<milisegundos>`: dos guardados en el mismo milisegundo chocarían. KINE_RECIBE, NOTAS, fecha, turno e
  `idCamas` del guardado se toman del cliente sin cruzarlos con las camas (fecha y turno, ya validados).
- GET_ENTREGAS_TURNO lee el historial entero y corta con la semántica de `slice` («abc» → nada, -1 → todas menos la
  última, 0 → 30).

### Familia 2i, parte 1: GET_STATS, GET_PIVOT y GET_INDICADORES (3 de 5 acciones)

`rce/api/acciones/estadisticas.py` (registro) sobre `rce/logica/estadisticas.py` (`obtenerStats`, `datosPivot`,
`_ktmMotivo`, `_pveMotivo`, `_ktmFundNorm` de svc_stats.gs y `calcularIndicadores` de svc_indicadores.gs). GENERAR_REM
y GET_AUDITORIA son la parte 2 (otro módulo); de aquí puede reutilizar `ktm_motivo`, `pve_motivo`, `fund_norm` y
`ms_fecha` (y `camas.stat_iso`, que es `_statISO`). Paridad: `servidor/paridad/rce/2i/` (8 escenarios, 44 pasos, sin
diferencias declaradas; grabada contra 0b22283): un mes inventado de la unidad, los fixtures de las guardias de Diego
`indicadores.js`, `ktm_otro_fundamento.js`, `pve_otra_motivo.js` y `pivot.js` con ids inventados, y
`08_indicadores_celular` (diciembre con KAPTUS_* inventados en PARALELO, CELULAR y los bordes del interruptor). Pruebas propias:
`rce/api/pruebas/test_estadisticas.py` (las cifras escritas a mano en esas guardias, lista blanca, tope, accesos,
topes de entrada y la fecha de JS).

Decisiones tomadas sin preguntar (2i-1):

1. **Las cifras son las de Diego**, también donde la skill `rce-kine` (references/indicadores.md) dice otra cosa
   (manda la paridad). Diferencias skill ↔ Diego, para que Manuel corrija la skill o Diego el código:
   `sin_condiciones` (skill: extubación programada y fuera de protocolo, motivo «≤24 h de VM»; Diego: NO es
   extubación y se ignora); fuera de protocolo (skill: `sin_protocolo` + `sin_condiciones`; Diego: solo
   `sin_protocolo`); día con VM (skill: solo `VENT_SOPORTE`; Diego: `VENT_SOPORTE` o `VENT_SOPORTE_FINAL`, decisión
   del 8-ago-2026); PVE (skill: `PVE_VAL='si'` y `PVE_RESULTADO` no vacío; Diego: solo `PVE_VAL='si'`, y
   `PVE_RESULTADO` ni se lee); mortalidad (skill: «Fallecimiento»; Diego: `/fallec/i`); reingresos (skill: personas
   con más de un `PATIENT_ID`; Diego: personas con más de un episodio —filas de ARCHIVO_PACIENTES más camas
   ocupadas— por RUT normalizado, sin mirar si el PATIENT_ID se repite).
2. **Solo se leen las columnas que cada cálculo usa** (`repo.leer_columnas`): nombre y RUT de las evoluciones no se
   bajan ni se descifran; el RUT de ARCHIVO_PACIENTES y CAMAS_ESTADO se descifra solo para contar reingresos y no
   sale. Lo que Diego no declara en `_CAMPOS_INDICADORES` tampoco se lee aquí.
3. **GET_PIVOT deja registro de accesos (6.3)** aunque no trae nombre ni RUT: es una fila por turno con cama, fecha,
   edad, sexo y diagnóstico (historia clínica reidentificable). Anota el PATIENT_ID de cada fila entregada (sin él,
   `sin-pid:pivot:<cama>`); el PATIENT_ID no viaja en la respuesta. GET_STATS entrega solo agregados y no deja fila;
   GET_INDICADORES tampoco, salvo en PARALELO/CELULAR (ver «Al día con 0b22283»).
4. **Entrada** (`rce/api/topes.py`): `desde` y `hasta` solo texto (o null), de a lo más 30 caracteres; Diego los
   pasaba por `String()` (un número o una lista eran fechas raras). Los demás campos, con el tope general.
5. **Fecha de JS** (`ms_fecha`, para `diasRango` y las horas entre extubación y reintubación): se imita
   `new Date('AAAA[-MM[-DD]]')` de V8 (medianoche UTC; día 1..31 en cualquier mes, que se corre: 2026-02-30 es el 2 de
   marzo). Cualquier otra forma da NaN; V8 probaría su lector heredado en hora local (no se imita: las fechas de la
   base son ISO).

Al día con 0b22283 (7.28/7.29, `svc_indicadores_celular.gs`; Diego, 10-dic-2026): GET_INDICADORES suma `fracaso24`
/`fracaso24Pct` (≤ 24 h, el oficial del celular) y `fracaso48`/`fracaso48Pct` (`fracaso`/`fracasoPct` siguen siendo el
de 48 h), `reintubaciones`, `fuente` y `paralelo` = {evolucion, celular, avisos, diferencias}. Mismo interruptor que el
REM (`rem.fuente_rango` = `_indFuente`): un rango que termina antes de `FUENTE_REM_DESDE` sale de la evolución; con
CELULAR las cifras oficiales salen del celular solo si el rango ENTERO cae desde el corte. El cálculo del celular es
`rce/logica/indicadores_celular.py` (`_indicadoresDesdeCelular`, reusa `leer_o_nada`, `datos_json` y `diferencias` de
`rem.py`). Las diferencias traen el NOMBRE del paciente (nunca el RUT): GET_INDICADORES pasa a `identidad=True` y deja
en el registro de accesos el PATIENT_ID de cada fila con nombre. Como en Diego, la pide cualquier kine con sesión (no
exige la sesión de coordinación de GENERAR_REM): **pregunta abierta para Manuel/Diego** (PR de este porte). El oráculo
carga `svc_indicadores_celular.gs` (sin él Diego responde siempre `fuente: "EVOLUCION"`).

Comportamientos de Diego portados tal cual (2i-1, para que él decida):

- GET_PIVOT sin `desde`/`hasta` devuelve TODA la historia (cortada en 2 500 filas, `truncado`), y con `desde` mayor
  que `hasta` devuelve vacío; GET_STATS intercambia las fechas al revés; GET_INDICADORES las rechaza. GET_STATS no
  valida el formato de las fechas (compara textos).
- GET_STATS cuenta `diasPacienteVM` solo con `VENT_SOPORTE='VM'` (la pestaña), mientras GET_INDICADORES usa
  también `VENT_SOPORTE_FINAL`: dos definiciones de «día con VM» en la misma pantalla.
- La DAUCI actual de GET_STATS es una foto de hoy (camas ocupadas), no depende del rango.
- Un motivo escrito igual que una propiedad de `Object.prototype` («constructor», «__proto__») rompe el conteo en
  Apps Script; aquí se cuenta normal (no se imita).

### Familia 2g: Equipos y stock (18 acciones)

`rce/api/acciones/equipos.py` (registro) sobre `rce/logica/equipos.py` (la misma lógica que usa el celular, `movil/`;
lo nuevo de svc_equipos.gs: las 7 lecturas, `moverVentilador`, `bajaVentilador`, `registrarFallaVM`, `equipoEnUso`,
`guardarStockEquipo`, `ajustarStockEquipo` y `asignarStockACama`). Las escrituras pasan por `_auditar` y corren bajo
`con_candado` con las validaciones dentro, como en Diego. Ninguna entrega nombre ni RUT (hablan de camas y equipos):
no dejan registro de accesos. Paridad: `servidor/paridad/rce/2g/` (4 escenarios, 114 pasos; las diferencias
declaradas son solo las del escenario `04_endurecimientos`). Pruebas propias: `rce/api/pruebas/test_equipos.py`
(con guardias de Diego de `build/checks/fallas_vm.js`, `stock.js` y `vm_lote.js`). `_clave_es` (el orden
`localeCompare('es', {numeric})`) pasó de `kaptus_acciones.py` a `equipos.clave_es` (una sola copia).

Diferencias deliberadas con Diego (todas rechazan con VALIDACION antes de escribir nada, salvo donde se dice):

1. **Registros dados de baja no se reviven ni se pisan:** GUARDAR_VENTILADOR de un ventilador dado de baja (Diego lo
   reactivaba con ACTIVO verdadero y ESTADO «De baja»), BAJA_VENTILADOR de uno ya dado de baja (Diego dejaba otro
   movimiento) y REGISTRAR_FALLA_VM a uno dado de baja (Diego cambiaba «De baja» por «Con falla»). AJUSTAR_STOCK y
   ASIGNAR_STOCK de un tipo de stock dado de baja: «Ese equipo de stock está dado de baja.». GUARDAR_STOCK de un tipo
   dado de baja también se rechaza con ese mensaje, venga o no `activo` (revisión del PR #57: Diego lo editaba y lo
   revivía); sin `activo` conserva el ACTIVO de la fila. Dar de baja un tipo de stock (`activo` falso o un ESTADO con
   «baja») que tiene unidades asignadas a camas se rechaza: «Hay N en camas: devuélvelos antes de dar de baja el
   equipo.» (Diego lo dejaba y la grilla escondía esas unidades).
2. **Editar metadatos no borra el estado vivo** (el upsert reescribe la fila entera): GUARDAR_VENTILADOR conserva
   EN_USO y GUARDAR_STOCK conserva ASIGNACION_JSON (Diego los dejaba vacíos: un equipo en uso quedaba «sin uso» y el
   reparto por cama del stock se perdía).
3. **Cama bajo candado:** ASIGNAR_STOCK con delta positivo exige que la cama exista («Cama no encontrada.») y tenga
   paciente («La cama N no tiene paciente: no se le asignan equipos.»); devolver (delta negativo) no lo exige, para
   poder vaciar la cama de un paciente que ya se fue. ASIGNAR_STOCK y EQUIPO_FILTRO_FECHA con un `patientId` del
   cliente distinto del de la cama: «La cama N tiene otro paciente: recarga la lista.» (la pantalla de Diego no lo
   manda; si llega, se revisa). EQUIPO_FILTRO_FECHA ya rechazaba, como Diego, la cama inexistente o libre.
4. **`repo.actualizar` que no encuentra su fila** lanza `EscrituraFallida` y revierte todo (INTERNO), también en
   MOVER_VENTILADORES_LOTE y EQUIPO_FILTRO_FECHA que ya usa el celular.
5. **REGISTRAR_FALLA_VM, la foto:** no va a Drive. Se guarda en `RCE_FALLAS_FOTOS_DIR` (por defecto
   `~/kaptus-data/rce-fallas-fotos`, fuera del código desplegado; carpeta 700, archivo 600, creado exclusivo) con un
   nombre que arma el servidor (`<ID_FALLA>.jpg|png|webp`), y en FALLAS_VM.FOTO_URL queda `foto-falla:<nombre>`.
   Revisión (`topes.py`: `FOTO_B64_MAX`, `FOTO_MAX_BYTES`, `FOTO_MIMES`): además del «empieza con image/» de Diego,
   solo JPEG, PNG o WebP; base64 estricto; a lo más 2,2 MB decodificada; los primeros bytes tienen que ser del tipo
   declarado (un SVG, un GIF o un texto con extensión de foto se rechazan). Todo o nada, como Diego: si la hoja falla
   después de escribir la foto, la foto se borra. `RCE_FALLAS_FOTOS_DIR=NO` apaga las fotos (la falla sin foto se
   registra igual). Revisión del PR #57: el archivo se crea con `os.open(O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW, 0o600)` y,
   si la escritura falla a medias (disco lleno), el parcial se borra y el error original sigue (un `unlink` que también
   falla se registra en el log, no lo tapa); la carpeta se crea en 700 y, si ya existía con permisos más abiertos, se
   corrige a 700 (si es un enlace simbólico, INTERNO sin escribir; las carpetas padre no se tocan); si la transacción
   no confirma (el COMMIT al salir del candado), la foto ya escrita se borra. **Decisión:** `RCE_FALLAS_FOTOS_DIR`
   relativo (tras expandir `~`) desactiva las fotos como «NO» (la foto se rechaza con «Este servidor no tiene dónde
   guardar fotos…»; la falla sin foto se registra), en vez de impedir el arranque de todo el servidor. El mensaje de
   foto grande dice «máx ~2 MB» (el tope real es 2,2 MB; se quitó el chequeo muerto de 6 millones de caracteres, que
   los topes ya impedían). **Pendiente:** nada sirve todavía esas fotos; el enlace «📷 foto» de la pantalla apunta a
   `foto-falla:…`, que el navegador no abre. Servirlas (con sesión, `Content-Type` fijo por la extensión y
   `X-Content-Type-Options: nosniff`) queda para el bloque 4, junto con la pantalla. Las fotos de Drive existentes no
   se trasladan (FOTO_URL de Drive sigue siendo un enlace).
6. **Topes:** todo texto tiene largo máximo (nombre 120, marca/modelo/serie/inventario 80, motivo y detalle 500,
   descripción y obs 2000, la foto `FOTO_B64_MAX`…); `idVm`, `id`, `patientId`, fechas, tipo y los textos son solo
   texto (Diego hacía `String(7)`); cama, cantidades, delta y límites, texto o número; `movimientos` una lista de a lo
   más 200 objetos (Diego respondía INTERNO con un texto o un `null` dentro).
7. La firma de FALLAS_VM, MOVIMIENTOS_VM, MOVIMIENTOS_STOCK y CHECK_EQUIPOS sale siempre de la sesión (Diego caía a
   `firmaKine` del cliente si la sesión no traía firma; en Django la sesión siempre la trae y `autorizar` rechaza una
   `firmaKine` ajena, como Diego).
8. **Revisión de seguridad del PR #57** (además de lo dicho en 1 y 5):
   - GUARDAR_VENTILADOR en EDICIÓN ignora `ubicTipo` y `ubicDetalle` (no rechaza, porque el formulario de Diego los
     manda siempre): mover un equipo es solo MOVER_VENTILADOR o el lote, que revisan «un VM invasivo por cama» y
     dejan fila en MOVIMIENTOS_VM. Diego los aplicaba al editar: era una puerta trasera al flujo auditado.
   - La cama de MOVER_VENTILADOR, del lote y de EQUIPO_CHECK se recorta y tiene que ser una fila de CAMAS_ESTADO
     (MOVER_VENTILADOR y EQUIPO_CHECK: «Cama no encontrada.»; lote: «<equipo>: la cama N no existe.», todo o nada).
     Diego aceptaba «3 Juan» como cama 3 en EQUIPO_CHECK (parseInt) y la guardaba tal cual, y un UBIC_DETALLE «3 »
     esquivaba el choque de VM por cama (el choque ahora compara recortado). El alta de GUARDAR_VENTILADOR recorta
     `ubicDetalle`. Una cama vacía sigue sirviendo de destino y de check.
   - CANTIDAD (GUARDAR_STOCK y el resultado de AJUSTAR_STOCK) y |delta| (AJUSTAR_STOCK, ASIGNAR_STOCK) no pasan de
     10000: «La cantidad no puede pasar de 10000.».
   - `detalle` (EQUIPO_CHECK lo guarda en DETALLE_JSON) a lo más 100 claves y elementos contados a fondo: «El campo
     «detalle» trae demasiados elementos.».
   Paridad: solo cambia el paso 5 de `04_endurecimientos` (GUARDAR_STOCK de STK-3, dado de baja) y el volcado final
   de AUDIT_LOG y STOCK_EQUIPOS; declarados en `2g/diferencias.json`. Lo demás va en `test_equipos.py`.

Comportamientos de Diego portados tal cual (para que él decida):

- GUARDAR_VENTILADOR de un equipo nuevo con `ubicTipo` CAMA no revisa el choque «un VM invasivo por cama» (solo lo
  revisan los movimientos) ni que `ubicTipo` sea un destino válido.
- MOVER_VENTILADOR y el lote admiten una cama sin paciente (el equipo es de la unidad, no del paciente, y se puede
  dejar en una cama vacía para prepararla). EQUIPO_CHECK se admite en camas vacías («aquí no hay VM» también es
  revisar).
- GUARDAR_STOCK puede dejar CANTIDAD por debajo de lo asignado a camas (AJUSTAR_STOCK sí lo impide).
- `fecha` de los movimientos se guarda tal cual (`_statISO`: los 10 primeros caracteres de cualquier texto).
- GET_MOVIMIENTOS_VM sin `idVm` lista los movimientos de todos los equipos; GET_MOVS_STOCK con límite negativo corta
  desde el final (`slice(0, -n)`).
- La pantalla mueve stock de cama a cama en dos llamadas (devolver y asignar): si la segunda se rechaza, la primera
  queda hecha.
- El orden de los nombres usa `localeCompare('es', {numeric: true})`; Django lo aproxima (`equipos.clave_es`).

### Familia 2f: Notificaciones, alertas y sugerencias (6 acciones)

GET_ALERTAS, GET_NOTIFICACIONES, COORD_AVISO, GET_SUGERENCIAS, GUARDAR_SUGERENCIA y SET_SUGERENCIA_ESTADO, en
`rce/api/acciones/notificaciones.py`. La campana (`alertas_unidad`) y el buzón (`notif_listar`) ya estaban portados en
2a para GET_BOOT y se reutilizan sin cambios; lo nuevo es `coord_aviso` (`rce/logica/notificaciones.py`) y
`rce/logica/sugerencias.py`. Paridad: `paridad/rce/2f/` (4 escenarios, 46 pasos); el oráculo no necesitó cambios
(`svc_notificaciones.gs` ya se cargaba y `svc_turnos.gs` viene con el simulador). Pruebas propias:
`rce/api/pruebas/test_notificaciones_sugerencias.py` y `test_notificaciones_revision_pr54.py`. Antes de fijar las reglas se miró qué manda la pantalla de Diego:
GET_ALERTAS `{fecha: gDate || hoy()}` (input type=date), GET_NOTIFICACIONES `{}`, COORD_AVISO `{token, texto}`
(textarea con maxlength 500), GUARDAR_SUGERENCIA `{texto, firma}` (textarea sin límite; la firma sale de un selector
con todo el equipo) y SET_SUGERENCIA_ESTADO `{id, estado}`.

Diferencias deliberadas (reglas de la casa; todas declaradas en `paridad/rce/2f/diferencias.json`):
- **Firma de la sesión:** GUARDAR_SUGERENCIA guarda FIRMA y AUTOR_EMAIL de la sesión; una `firma` distinta es
  NO_AUTORIZADO sin escribir (Diego guardaba la que mandara el cliente; el selector de la pantalla deja elegir
  cualquier firma del equipo, así que con Django solo funciona la propia).
- **Candado y errores:** GUARDAR_SUGERENCIA, SET_SUGERENCIA_ESTADO y COORD_AVISO escriben bajo `con_candado` (Diego no
  toma candado); la búsqueda de la fila de SET_SUGERENCIA_ESTADO va dentro. COORD_AVISO usa `notif_registrar(...,
  estricto=True)`: un fallo de escritura responde INTERNO en vez de tragarse (los demás avisos al buzón siguen como
  Diego: el buzón nunca rompe a quien lo llama).
- **Identidad fuera del buzón y de las sugerencias (endurecido en la revisión del PR #54):** COORD_AVISO, el texto de
  GUARDAR_SUGERENCIA y la `nota` de SET_SUGERENCIA_ESTADO se leen en claro (NOTIFICACIONES.DETALLE, SUGERENCIAS.TEXTO
  y NOTA_COORD; GET_SUGERENCIAS los entrega a cualquiera), así que `rce/logica/identidad_texto.py` los rechaza
  (VALIDACION, sin escribir, leyendo los pacientes bajo el candado) si traen: algo con forma de RUT (7 a 9 dígitos
  seguidos; 1-2 + 3 + 3 dígitos separados por 1 a 4 caracteres de entre espacio, guion, guion bajo, apóstrofo, punto
  medio, punto, coma, «/» y «:»; o, en un barrido, grupos de dígitos unidos solo por 1 a 4 signos —nada de letras ni
  «%»— que suman 7 a 9 dígitos, como «1234 5678», «1 2 3 4 5 6 7 8» o «12 3456 78», tras tapar horas y fechas
  válidas; con o sin DV, también K; tras NFKC, con los dígitos de otras escrituras pasados a ASCII, sin caracteres
  invisibles, todo guion Unicode —categoría Pd, como U+2011 o «–», y el signo menos U+2212— como «-» y todo espacio
  —saltos de línea incluidos— como « »; ampliado en la segunda revisión, `test_identidad_texto_rut.py`, con una
  prueba de tiempo: 50.000 caracteres patológicos en menos de 50 ms, medido ~14 ms el peor); dos palabras del nombre (en cualquier orden, sin acentos ni mayúsculas, sin «de», «la»…) de un paciente
  de una cama ocupada o de un egreso de los últimos 30 días (solo NOMBRE y COD_PACIENTE de esos egresos); o su código
  como palabra entera (antes era subcadena: «PIU-010» ya no choca con «PIU-01»). **Es un filtro de mejor esfuerzo, no
  una garantía:** un nombre mal escrito, un apodo, un nombre o un apellido suelto, un egreso más antiguo o un RUT
  deletreado pasan, y eso sigue dependiendo de quien escribe; tampoco un RUT con letras entre los dígitos, separado
  por 5 o más caracteres, rellenado hasta 10 dígitos o más («00 1234 5678») o cuyos dígitos formen horas o fechas
  válidas («12:34 56:78», «12-11-5678»). Falsos positivos aceptados (lado seguro): 7 a 9 cifras seguidas (un teléfono
  sin espacios, un folio), tres grupos «1-2 + 3 + 3» separados por espacios («5 100 200») y toda lista de números
  unida solo por signos que sume 7 a 9 dígitos («camas 1, 2, 3, 4, 5, 6, 7», «PA 120/80 - 85», «BH 1.250/2.300», un
  celular «9 1234 5678» sin prefijo; con el «+56» delante suma 11 y pasa). Probados por los dos lados: números de
  cama, fechas, horas y listas de horas, dosis, parámetros del ventilador, gases («PaO2/FiO2 230»), electrolitos
  («Na 138 K 4,1») y un teléfono con prefijo siguen pasando (`test_notificaciones_revision_pr54.py`,
  `test_identidad_texto_rut.py`, escenario `04_identidad`).
- **Nota de la sugerencia (no es diferencia: arreglo de paridad del PR #54):** se corta a 500 unidades UTF-16 (`cortar_utf16`), como `slice(0, 500)` de Diego (antes
  se cortaba por caracteres de Python: un emoji contaba 1 y no 2).
- **Registro de accesos:** GET_ALERTAS (estado clínico por cama) anota el PATIENT_ID de cada cama con alerta;
  GET_NOTIFICACIONES anota `sin-pid:notif:<cama>` por cada fila con cama que entrega (el buzón no guarda paciente):
  toda fila con REF_CAMA (hoy la «nota» del turno; cualquier tipo futuro que la lleve también) y la importación de
  gases de Diego («gsa», que nombra las camas en el DETALLE: «camas 3, 5»). «version» y «coord» no traen cama
  (revisión del PR #54; antes solo se anotaba el tipo «nota»).
- **Entradas (`topes`):** `texto` 50.000 (Diego corta la sugerencia a 1000 y el aviso tiene su propio tope de 500),
  `firma` 20, `token` 200, `id` 80, `estado` 20, `nota` 2000, `fecha` 30, `limite` 20; `texto`, `firma`, `estado`,
  `nota`, `fecha` y `token` solo texto (Diego hace String(): un `texto` 12345 se guardaba «12345»); `id` y `limite`
  texto o número. La fecha de GET_ALERTAS, si viene, es `AAAA-MM-DD` ASCII (`re.ASCII`, `\Z`), existe y no pasa de
  un año adelante (Diego cortaba a 10 caracteres y calculaba con lo que saliera).

Comportamientos de Diego portados tal cual (para que él decida):
- SET_SUGERENCIA_ESTADO no pide coordinación: cualquier kinesiólogo con sesión cambia el estado (la pantalla lo
  ofrece solo en Estadísticas, pero el servidor no lo exige). GET_SUGERENCIAS entrega todas, con firma, a cualquiera.
- El ID de la sugerencia es `SUG_<milisegundos>`: dos sugerencias en el mismo milisegundo comparten ID y
  SET_SUGERENCIA_ESTADO cambia la primera.
- Una `nota` null se guarda como «null» (String(null)); una sugerencia de más de 1000 caracteres se corta sin aviso.
- GET_NOTIFICACIONES con `limite` 0 o no numérico usa 60; con más de 200 usa 200.

### Familia 2i, parte 2: GENERAR_REM y GET_AUDITORIA (2 de 5 acciones de 2i)

Código: `rce/api/acciones/rem.py`, `rce/logica/rem.py` (svc_rem.gs) y `rce/logica/auditoria_calidad.py`
(svc_auditoria.gs y `_turnoCandidatoPve` de svc_entrega.gs, portado aquí; no confundir con `rce/logica/auditoria.py`,
que escribe AUDIT_LOG). Pruebas: `rce/api/pruebas/test_rem.py` (incluye la guardia `build/checks/rem.js` de Diego) y
la paridad `paridad/rce/2i-2/` (3 escenarios, 15 pasos).

- **GENERAR_REM**: escritura auditada como en Diego. La lectura de las 5 hojas y el cálculo corren FUERA del candado
  (revisión del PR #56, MEDIO: un REM lento no debe dejar en LOCK_TIMEOUT a un kine que guarda un turno); solo el
  upsert de ESTADISTICAS_REM por MES va bajo `con_candado`, con `anio`/`mes` validados de nuevo dentro (Diego no
  tomaba candado). El REM es una foto: lo que se guarde mientras se calcula entra en el siguiente. Un fallo del
  cálculo responde `generarREM: <tipo>` (INTERNO) sin tomar el candado ni escribir. Idempotente como Diego: el mismo mes
  reescribe su fila (cambia `GENERADO_TS`). `GENERADO_POR` sale de la sesión. Las cifras son las de Diego: la paridad
  compara respuesta, conciliación (`detalle`) y ESTADISTICAS_REM, y `test_rem.py` compara las 801 casillas de la
  hoja REM_28 que escribió el código de Diego en el oráculo con `celdas_rem28(data.rem28)`.
- **Hoja visual REM_28 (diferencia deliberada):** aquí no hay planilla; no se escribe la copia con formato del
  formulario. Sus cifras vuelven en `data.rem28` (secciones A, B.2, B.3, B.4, B.6 y códigos, con el desglose por
  sexo, rango etario y diagnóstico) y `rem.celdas_rem28` las ubica en las filas y columnas de la plantilla (base
  para un XLSX o una vista, pendiente). `data.hoja` vale "" y la última línea de `textoREM` (y de TEXTO_REM) dice
  que la hoja no se genera, en vez de «✅ Hoja «REM_28» actualizada…». El oráculo pone un libro de Sheets de mentira
  solo durante GENERAR_REM y graba esas cifras aparte (`hojaREM28` del paso).
- **Endurecimientos:** `mes` tiene que ser 1..12 (Diego aceptaba 0 y 13..99, titulaba «enero de 2027» y dejaba la
  fila «2026-13»); `anio` tiene que estar entre 2020 y 2100 (`rem.ANIO_MIN`/`ANIO_MAX`; Diego aceptaba 0000..9999 y
  dejaba filas basura como «0000-11»; revisión del PR #56, MENOR), con el mismo rechazo VALIDACION sin escribir; `anio`/`mes` texto o número de hasta 10 caracteres (`topes`). Un fallo al escribir revierte y
  responde `generarREM: <tipo>` sin datos.
- **Identidad:** la conciliación trae el nombre del paciente (nunca el RUT), como Diego, así que GENERAR_REM deja
  registro de acceso con los PATIENT_ID de las filas que salen (las recortadas a 300 no cuentan; «(sin nombre)» no
  es nombre). GET_AUDITORIA trae nombre y código de cada cama con hallazgos: registro de acceso con sus PATIENT_ID.
  Ningún nombre va a AUDIT_LOG, ESTADISTICAS_REM ni a los logs.
- **Portado tal cual (para que Diego decida):** GET_AUDITORIA no se audita y es visible para cualquier kine con
  sesión; la conciliación del REM expone nombres a quien genere el REM. `localeCompare` (orden de TURNO_KEY y de
  fechas en la conciliación) se porta como orden de texto: igual para fechas ISO y `AAAA-MM-DD-Dia|Noche`.
- **Rendimiento (pendiente):** GENERAR_REM lee EVOLUCIONES y EVOLUCIONES_ARCHIVO enteras (como Diego), ya fuera del
  candado; con datos reales conviene medirlo y, si pesa, leer solo las columnas que usa (`repo.leer_columnas`).

## Pantalla del RCE servida por Django (bloque 4a de la etapa 4)

`GET /rce/` sirve el `index.html` **plano** de Diego (commit `691eb09`, versión 7.32, `v2/index.html`, sin «cohete»;
antes `0b22283` y, hasta el PR D1, `499358a`) con un adaptador inyectado justo antes del último `</body>`. El archivo de Diego no se
versiona aquí ni se edita: lo traen `manage.py rce_pantalla_traer [--desde <repo de Diego>]` (desarrollo;
`git show 691eb09:v2/index.html` del repo de `--desde`, o de `RCE_KINE_DIR`, o de `~/Developer/RCE-KINE`) o
`RCE_KINE_DIR=… bash servidor/despliegue/empaquetar.sh <commit>` (despliegue). Se sirve solo si su sha256 es el de
`rce/pantalla/diego/HUELLA` (`8597495c…edf9`); si falta o no calza, responde 503. Para actualizar la pantalla se
cambia HUELLA a la versión nueva y se vuelve a traer.

**Adaptador** (`rce/pantalla/adaptador.js`):
- reemplaza `api()` (`index.html:5816`, google.script.run) por `fetch('/rce/api')` con el mismo sobre
  `{accion, datos, token}` → `{ok, data|error, codigo}`;
- el arranque de Diego (`window.onload`, `index.html:22526`) espera a que haya sesión;
- `mostrarLogin` (`index.html:22606`) abre el ingreso propio;
- envuelve `abrirPanel` (`index.html:7121`), `escalaDesdeTarjeta` y `medirDesdeTarjeta` para recordar el paciente
  que la pantalla tiene a la vista;
- pide el código del segundo factor para entrar a Coordinación (ver «Pantalla 691eb09»).

**Ingreso** (diseño 6.5):
- Correo + PIN en `POST /rce/ingreso`. Usa el PIN, el bloqueo a los 5 fallos y el límite de intentos del celular
  (`movil.ingreso.login`), y además exige firma ACTIVA en KINESIOLOGOS.
- La sesión es una fila de `movil.Sesion` con `pantalla=True` (migración `movil/0003`); en la base solo queda su
  huella. El token viaja solo en la cookie `rce_sesion`: HttpOnly, SameSite=Strict, Secure con HTTPS, ruta `/rce/`,
  vence en el corte de turno.
- Se cierra a los **15 minutos sin uso**. `ultimo_uso` lo mueven `POST /rce/uso` (la pantalla lo manda a lo más una
  vez por minuto mientras alguien toca el equipo) y las peticiones con `X-RCE-Uso: 1`. Las consultas de fondo no
  mantienen viva la sesión.
- Botón «Cambiar de persona» (`POST /rce/salir`). Desde 1251 px de ancho va en la barra de arriba, a la derecha, y la barra ocupa todo
  el ancho (`adaptador.css`; Manuel, 16-dic-2026): con una ventana abierta encima, primero se cierra. Más angosta, flota abajo.
- Si la sesión se cerró por inactividad, un guardado (p. ej. GUARDAR_EVOLUCION) se detiene y se pide el PIN. Se
  reintenta solo si vuelve a entrar la misma persona. Si entra otra, la página se recarga: nada sale firmado por
  quien dejó el equipo.
- Primer PIN o PIN olvidado: con el PIN temporal que emite coordinación (COORD_PIN_RESTABLECER o
  `manage.py movil_pin_temporal`) en `POST /rce/pin`. En la pantalla ese temporal se exige siempre, sea cual sea
  MOVIL_PRIMER_PIN; así se cierra para la pantalla el hueco de la decisión 2 del plan. Con `MOVIL_CODIGO_CORREO` está además
  «Olvidé mi contraseña» (ver «Código por correo»).
- Las POST llevan CSRF (`X-CSRFToken` con el valor que trae la página); `/rce/api` lo exige cuando llega la cookie.

**Cabeceras de la página:**
- CSP `default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self'
  data: blob:; font-src 'self' data:; connect-src 'self'; worker-src 'none'; object-src 'none'; base-uri 'none';
  form-action 'self'; frame-ancestors 'none'`.
- `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`, `Cache-Control: no-store`.
- **El archivo de Diego exige `'unsafe-inline'`** en `script-src`: tiene 3 bloques `<script>` en línea y unos 610
  manejadores `onclick=`/`oninput=`… en el HTML y en las plantillas que arma. También lo exige en `style-src`.
- No usa `eval` ni `new Function`, así que no hace falta `'unsafe-eval'`.
- El login de Google (GIS) queda bloqueado; en esta versión `LOGIN_UI_ACTIVO=false`.

### Pantalla 691eb09 (Diego 7.32)

La pantalla congelada pasó de 0b22283 a 691eb09 (7.32, publicada en Google el 14-dic-2026), sha256 `8597495c…edf9`. El
commit completo está en HUELLA; el repo de `--desde` tiene que tenerlo. En un computador sin `.env`, el comando pide
`DEBUG=true` delante.
- **Qué cambia en la pantalla:** muestra `avisoIngreso` al guardar la evolución; en Coordinación, cambiar SOLO la hora de
  ingreso ya es una corrección; y avisa `fueraDeRango`. Django ya respondía esos campos con esos nombres (PR #139): los fija
  `test_lo_que_lee_la_pantalla_7_32` y los recorre `e2e/rce-pantalla-escrituras.cjs` con las funciones de Diego.
- **Adaptador:** las funciones que envuelve siguen con la misma firma (`__rceSinEnvolver` vacío).
- **Código del segundo factor (cierra lo abierto en el PR D1).** `_coordEntrarCon` de Diego manda solo `{usuario, clave}` y
  COORD_ENTRAR exige además `codigo` (TOTP). El adaptador agrega el campo «Código de 6 dígitos» en las dos puertas, la
  pestaña 🔐 y la llave 🔒 del ➕, y lo suma a esa única petición. Sin 6 dígitos no sale nada, así no se gasta uno de los 3
  intentos. El campo se borra al mandarlo; el código no se guarda ni se registra. Si esa petición encuentra la sesión de la
  pantalla cerrada (15 minutos sin uso, u otra persona en otra pestaña), COORD_ENTRAR no se repite tras el PIN, a diferencia
  de las demás acciones: se borra también la clave y se piden de nuevo las dos cosas. Con una entrada en curso, otra no sale y
  se avisa, sin trabar el botón de la llave. Si el servidor rechaza, se ve su mensaje
  («Usuario o clave incorrectos.», el mismo para la clave y el código). La validación del servidor no cambió.
  El «usuario» es el de la cuenta de coordinación de Django (su correo), aunque el campo de Diego sugiera «coord1, coord2…».
- **Al cambiar la persona del equipo se cierra Coordinación.** Diego guarda el token en `localStorage` para que sobreviva a
  un F5. En un PC compartido, quien entrara después lo heredaría y corregiría con la firma de otra persona. Ahora «Cambiar de
  persona» manda COORD_SALIR (también si la abrió otra pestaña) y lo borra; y todo ingreso con PIN que no sea la misma persona
  retomando su pestaña también lo borra. El F5 con la sesión viva lo conserva. Eso no basta: una pestaña vieja devuelve su
  token al `localStorage` con una sola tecla, y tras un cierre por inactividad nadie manda COORD_SALIR. Por eso lo exige el
  servidor.
- **La sesión de Coordinación es de la persona que la abrió (diferencia deliberada; en Diego el token sirve a cualquiera).**
  `SesionRce.persona` (migración `coordinacion/0004`) guarda el correo de la sesión de la pantalla que hizo COORD_ENTRAR.
  `coordinacion.sesion` es el único lugar que mira el token y exige la persona: para otra, o sin dueña (las abiertas antes de la
  0004), responde como vencida («Tu sesión de coordinación expiró…») y no escribe ni la renueva. Cubre todas las COORD_* que
  piden sesión, COORD_AVISO, las plantillas de la unidad, GENERAR_REM y los anexos del ➕. La misma persona la conserva tras un
  F5 o el PIN. Ante ese «expiró», el adaptador olvida el token y vuelve a pedir clave y código; el toast agrega «No se guardó
  nada». Solo si el token es el que la pestaña tiene: una respuesta atrasada de otro token no cierra la sesión vigente. El
  correo se compara sin mayúsculas ni espacios en los dos lados (`_persona`). Pruebas:
  `rce/api/pruebas/test_coordinacion_persona.py` y `e2e/rce-pantalla-escrituras.cjs` (esta no corre en GitHub: necesita la
  copia de Diego).
- **El anexo del ➕ no se pierde si Coordinación vence o se cierra (N1 de la 2ª revisión de la 7.32).** Un anexo de un turno
  pasado pide la sesión de Coordinación. Si vence mientras se escribe, o «Cambiar de persona» en otra pestaña la cierra, la
  llave de Diego tapa el formulario; al volver a entrar mostraba la lista, y el primer toque en un tipo borraba lo escrito.
  Ahora el adaptador recuerda que el formulario estaba abierto: mientras pide clave y código avisa en rojo que el evento NO se
  guardó, y al entrar devuelve el formulario con lo escrito y el aviso «todavía NO se guardó». Nunca se reenvía solo: guarda
  la persona con 💾 Guardar, y queda con la firma de su sesión. Si en el equipo entra otra persona, la página se recarga y lo
  escrito no sale. Cerrar el ➕, «← Volver» o elegir otro tipo lo descartan. El index.html de Diego no se tocó: el adaptador
  envuelve `_evLlaveRefrescar`, `evCerrar`, `evVolver` y `evTipo`.
  La e2e fija la hora en 2026-12-14 12:00 y la cookie vence con el fin de turno de esa hora: después de las 20:00 (hora real)
  se corre con `E2E_HORA=2026-12-14T23:00:00-03:00`.
- **Acciones:** de las 85 que la pantalla llama, Django tiene todas menos `GET_ULT_CULTIVOS`, que tampoco existe en el
  `api.gs` de Diego.

### Pantalla 0b22283 (PR D1), reemplazada por 691eb09

La pantalla congelada pasó de 499358a a 0b22283 (Diego 7.31). La HUELLA es `0b22283…` con sha256 `db3ac489…9c73`.
Para traerla: `manage.py rce_pantalla_traer --desde <repo de Diego con ese commit>` (o `RCE_KINE_DIR`).
- **Adaptador:** todas las funciones que envuelve siguen en 0b22283 con la misma firma (`__rceSinEnvolver` vacío).
  Se quitó el envoltorio de `gsaBandejaAsignar` (Diego retiró la bandeja de gases por PDF) y `GSA_ASIGNAR` de `DE_CAMA`.
  La prueba `test_el_adaptador_envuelve_funciones_que_existen_en_la_copia_de_diego` ahora fija la lista exacta.
- **ANULAR_EVENTO lleva el paciente a la vista (MEDIO de la revisión del PR #75).** Antes, una pestaña vieja anulaba
  el evento del paciente que la cama tiene ahora. El adaptador manda `patientId`: el del panel abierto o, si no, el de
  la grilla. ANULAR_EVENTO está en `pid_pantalla.CAMPOS`, así que desde la pantalla es obligatorio. El servidor ubica la
  evolución por ese paciente y la cruza con la cama bajo el candado; si no calza, la rechaza sin escribir. La lógica
  ya hacía esa comparación y no se tocó. Pruebas: `test_pestana_vieja.py` (pid ausente, vacío, en blanco, ajeno y de
  la pestaña vieja) y el caso (c) de `e2e/rce-pantalla-escrituras.cjs`.
- **ANULAR_EVENTO y GENERAR_REM ya funcionan desde la pantalla.** No hubo que tocar el adaptador: `anularEvento` manda
  el `motivo` de la lista y `generarREMui` manda `coordToken: COORD_TK`.
- **Lo que faltaba entonces y ya está:** las 7 COORD_* del modo edición y de los duplicados del celular (`COORD_ANULADOS`,
  `COORD_ANULAR_CONTROL`, `COORD_ANULAR_GSA`, `COORD_CORREGIR_VALOR`, `COORD_RESTAURAR_EVENTO`, `COORD_MOVIL_DUPLICADOS`,
  `COORD_MOVIL_UNIR`) se portaron en el PR #76; y el código del segundo factor, en «Pantalla 691eb09».

### Variables nuevas

- `RCE_SOLO_LECTURA` (por defecto apagado): interruptor de solo lectura del corte (7.1, paso 2).
- `RCE_API_TOKEN_CUERPO` (por defecto **apagado**, revisión del PR #64 M1): `/rce/api` acepta solo la cookie de la
  pantalla. Con `true` acepta además el `token` de una sesión del celular en el cuerpo; solo sirve para ensayos y lo
  encienden las pruebas y la paridad (`kaptus/settings_pruebas.py`). Encendido, un token del celular salta la cookie
  HttpOnly, el CSRF y los 15 minutos sin uso. El celular no lo necesita: usa `/movil/exec`. Una sesión de pantalla
  nunca vale en el cuerpo ni en el celular.
- `RCE_PANTALLA_INDEX`: ruta de la copia congelada. Por defecto `servidor/rce/pantalla/diego/index.html`, que git
  ignora.

### Interruptor de solo lectura

Con `RCE_SOLO_LECTURA=1`:
- `/rce/api` responde `{ok:false, codigo:'SOLO_LECTURA'}`, antes de autenticar, a toda acción que no sea lectura.
  La lista de permitidas (`LECTURAS` en `rce/api/solo_lectura.py`) nombra una por una las 43 GET_*, más WHOAMI,
  COORD_ESTADO, COORD_ENTRAR, COORD_SALIR, COORD_FICHA, COORD_SUPERVISIONES y GENERAR_REM. Desde la revisión del
  PR #64 (M2) ya no basta el prefijo `GET_`: una acción nueva, aunque se llame GET_ algo, queda cortada hasta
  declararla, y las 45 que escriben están en `ESCRITURAS` (las 4 de gases que Diego retiró, en ninguna).
- `/movil/exec` también usa lista de permitidas (`MOVIL_LECTURAS`: registrarLlaves, registrarEstacion, login,
  definirPin, historias, inventario, entradaHuella, pautaListar, auditoriaLeer). Toda otra acción, también una nueva,
  responde OCUPADO_REINTENTAR (también errorCelular, como en Diego desde 8e73e64).
- GET_BOOT no anota la «versión vista» del buzón.
- Las lecturas solo escriben el registro de accesos, la bitácora y sesiones. GENERAR_REM no deja la fila de ESTADISTICAS_REM.

Pruebas: `rce/api/pruebas/test_solo_lectura.py` recorre las acciones portadas (95; las 4 retiradas de gases aparte) y comprueba que ninguna cambia la base
clínica; `movil/pruebas/test_solo_lectura.py` hace lo mismo con las del celular. Las dos fallan si una acción de
api.gs o de la puerta del celular no está en exactamente una lista (lectura o escritura), y comprueban que una
acción sin clasificar (`GET_ACCION_NUEVA_DE_DIEGO`, `accionNuevaDelCelular`) se corta.

### Comprobaciones abiertas por las revisiones (respuestas)

**4a. Números donde Django espera texto:** no hay ningún caso confirmado y no se cambió nada.
- Los campos `_SOLO_TEXTO` salen del `.value` de inputs, de `String(…)` o de ids que Django mismo devolvió. Esos ids
  son texto en el esquema (ID_VM, ID_STOCK, ID_ARCHIVO, ID).
- Los números (`limite:40`, `delta`, `cantidad`, `anio`, `total`, `valor`) caen en `_IDS`, que los acepta.
- Los booleanos y números de GUARDAR_EVOLUCION (`index.html:9330` y siguientes) los deja pasar
  `_revisar_numeros_y_json`.

**4b. `patientId` a la vista:**
- ANEXAR_EVENTO ya lo manda (`index.html:14296`, `patientId:_evPid`).
- EPISODIO_ESCALA (`index.html:19821`), EVAL_REGISTRAR (`index.html:19866`) y GUARDAR_EVOLUCION
  (`index.html:9330`) **no** lo mandan.
- El adaptador agrega `patientId` o `PATIENT_ID` con el paciente que la cama tenía cuando se abrió el formulario o
  la escala. Si no se abrió por ahí, usa el que la grilla tiene en `DB`.
- Una pestaña vieja recibe «Este formulario es de un paciente que ya no está en la cama X (una pestaña antigua)…»
  (el mensaje de Diego 0b22283; antes «La cama X tiene ahora otro paciente»).

**4c. XSS almacenado: GRAVE, confirmado en navegador.**
- Sin escapar, con innerHTML:
  - la grilla pinta `NOMBRE` (`index.html:6217`) y `DIAGNOSTICO` (`index.html:6226`);
  - `TEXTO_GENERADO` y `PLAN_FIRMA_KINE` (`index.html:17747-17748`, `11208`, `17513`);
  - `firma` y `estado` de sugerencias (`index.html:10531`, `10547`);
  - `icono` de alertas (`index.html:10310`).
- Un `<img src=x onerror=…>` sembrado en NOMBRE se ejecutó en Chromium (2 veces) aun con la CSP puesta, porque
  `'unsafe-inline'` no frena los manejadores en línea.
- La primera mitigación (commit `709a3ee`) solo cambiaba el `<` que abre etiqueta. La revisión de seguridad del
  PR #64 (GRAVE 1) mostró que no bastaba: un NOMBRE con comilla doble y sin `<` rompe `title="${c.NOMBRE}"`
  (`index.html:6217`, `15961`) y un id con `');` o con la entidad `&#39;` rompe los ~15 `onclick="f('${x.ID_CAMA}')"`
  (el navegador decodifica la entidad antes de correr el JS). `_docsEsc` (`index.html:10208`) no escapa `'`.
- `connect-src 'self'` impide además mandar datos a otro sitio con fetch.
- El arreglo de fondo sigue siendo escapar en la pantalla (para Diego).

### Arreglo de la revisión de seguridad del PR #64

**XSS (GRAVE 1): filtro de ida y vuelta (`rce/pantalla/filtro.js`).** Se inyecta antes que el adaptador. En cada
texto de cada respuesta de `/rce/api`, antes de que Diego lo vea (y lo guarde en IndexedDB o localStorage), cambia
cada carácter que rompe alguno de los cuatro contextos de la pantalla por otro de aspecto parecido:

| Original | Queda | Contexto que cierra |
|---|---|---|
| `<` que abre etiqueta (menos `<b>` y `</b>`) | `‹` U+2039 | texto (innerHTML) |
| `"` | `＂` U+FF02 | atributo `title="…"` |
| `'` | `ʼ` U+02BC | cadena JS en `onclick="f('…')"` |
| `` ` `` | `ˋ` U+02CB | plantillas |
| `\` | `＼` U+FF3C | escaparía la comilla de cierre de una cadena JS |
| `&` que forma entidad (`&#…`, `&nombre;`, `&quot`, `&lt`, `&gt`, `&amp`) | `＆` U+FF06 | entidades en atributos |
| `:` de `javascript:` | `∶` U+2236 | `href="…"` |

- **Por qué así y no con entidades (`&#39;`, `&quot;`):** dentro de `onclick="…"` el navegador decodifica la entidad
  antes de correr el JS, así que `&#39;` vuelve a ser `'` y no protege la cadena. Además Diego pone varios de estos
  valores en `.value` o `textContent`, donde una entidad se vería tal cual (`O&#39;Ryan`).
- **Ida y vuelta:** `restaurar` deshace el cambio en todo lo que la pantalla manda a `/rce/api`. Si alguien abre la
  ficha de identificación de O'Ryan («OʼRyan» en pantalla) y la guarda, en la base queda `O'Ryan`, igual que antes
  (comprobado en el e2e con comillas, `&#39;`, barra invertida y acento grave). Un id de cama vuelve exacto.
- **Lo que ve el usuario:** O'Ryan se ve «OʼRyan» y una comilla doble se ve «＂». «A & B», «R&D», «PaFi <200»,
  «>92%» y «?a=1&b=2» no cambian.
- **Costos conocidos:** si alguien escribe A PROPÓSITO uno de esos siete caracteres de aspecto parecido, se guarda
  como su original (`ʼ` → `'`). Lo que la pantalla imprime o exporta (CSV, PDF) sale con el carácter de aspecto
  parecido. Un texto JSON (columnas `*_JSON`) se filtra por dentro, valores y claves, y se vuelve a serializar solo si
  algo cambió: puede volver a la base sin los espacios que traía (mismo contenido).
- **Defensa en profundidad en el servidor (`rce/api/topes.py`, `ids_seguros`):** antes de toda acción de `/rce/api`,
  los campos de identificador (`idCama`, `ID_CAMA`, `patientId`, `PATIENT_ID`, `id`, `idEvolucion`, `idVm`,
  `TURNO_KEY`, `idArchivo`, `idCamas`, `pids`, `patientIdA`, `patientIdB`… 25 en total) solo aceptan letras con tildes, dígitos, espacio,
  tabulación y `_ . : / # @ + ~ -` (`~` va en ID_EVOLUCION, `CAMA_3_<turno>~<pid>`). Si no, VALIDACION nombrando el campo y nunca el valor. El texto libre (nombre,
  diagnóstico, notas) no se restringe en el servidor: lleva apóstrofos y comillas legítimos, y lo cubre el filtro.
- **Pruebas:**
  - `rce/pantalla/pruebas/filtro_prueba.cjs` (node; también la corre pytest): un catálogo de 24 cargas (comillas
    dobles y simples, acento grave, `&quot;`, `&#39;`, `&#x27;`, `&#39` sin «;», `&apos;`, `javascript:` con
    mayúsculas, tabulación o entidad, `<b onmouseover>`, `<B`, `<b/on…`, `<svg`, `<img`, `</b >`, `<!--`,
    `&lt;img`, `</pre>`) en texto, atributo, URL y cadena JS. La cadena JS se ejecuta en `node:vm`: con el filtro
    no corre ninguna; con el anterior corren las de comillas, entidades y barra invertida. También prueba la ida y
    vuelta y que el JSON sigue siendo JSON.
  - `e2e/rce-pantalla.cjs` en Chromium, con las funciones reales de Diego: NOMBRE (comilla en `title`), DIAGNOSTICO
    (`<b onmouseover>`), VIA_AEREA (`<img onerror>`), ID_CAMA (`&#39;` en `onclick="mover('…')"`), id y firma de una
    sugerencia (`sugCoordRender`) y TEXTO_GENERADO (`arcDetalle`). Con el filtro no se ejecuta ninguna. Con el
    filtro anterior se ejecutan NOMBRE, ID_CAMA y el id de la sugerencia; sin filtro, las siete.
  - `rce/api/pruebas/test_ids_seguros.py`: los ids con código se rechazan y los de siempre pasan.

**M1. `RCE_API_TOKEN_CUERPO` apagado por defecto.** Ver «Variables nuevas». Prueba:
`test_token_del_cuerpo_apagado_por_defecto`, que lee `kaptus/settings.py` en un proceso aparte, sin `.env`.

**M2. Solo lectura con listas de permitidas.** Ver «Interruptor de solo lectura».

**Segunda revisión (sobre `c5d7f5d`), GRAVE 1: claves de objeto.** El filtro no tocaba las claves de primer nivel, y
el servidor usa texto libre como clave: `calcular_indicadores` (`rce/logica/estadisticas.py:643-662`) agrupa por
EXT_MOTIVO en `motivosFuera` (GET_INDICADORES), y `indRender` de Diego (`index.html:21776-21783`) pinta esas claves en
`<span>${mo}</span>` sin escapar. Un EXT_MOTIVO `<img onerror>` corría JS a quien abriera Indicadores. Arreglo:
`neutralizar` y `restaurar` filtran las claves en todos los niveles. Los nombres de columna no cambian; una clave que es
un id se filtra igual que ese id como valor, así que siguen calzando.
- Decisión sin preguntar: el servidor sigue usando el texto como clave, igual que Diego. Cambiar la forma de
  `motivosFuera` rompería la paridad (`scripts/rce-oraculo.cjs`) y la pantalla, que lee `Object.keys`.
- Barrido de respuestas de `/rce/api` donde un texto libre termina como clave (todas quedan cubiertas por el filtro de
  claves):
  - GET_INDICADORES: `motivosFuera` (EXT_MOTIVO).
  - GET_STATS (`calcular_estadisticas`): `pve.motivosNo` (razón de no PVE), `ktm.niveles`, `ktm.motivosNo`,
    `ktm.motivosContra`, `ktm.motivosNoReal` (razones de KTM), `procs` (cada texto de PROC_JSON), `catResp` y
    `catMotor`. Los «otros» de KTM y PVE salen como lista: su clave interna `_var` (fundamento libre) se borra antes de
    responder.
  - GET_STOCK: `asignacion` por cama (`equipos.py:470-510`, pintado en `index.html:18720`). Hoy sus claves son
    idCama validados.
  - Mapas por id (PATIENT_ID, ID_CAMA, ID_VM, mes o fecha): `timeline.py:134`, `camas.py:340-342`, `entrega.py:613-632`,
    `gases.py:354`, `estadisticas.py:280/669-699`. Los ids vienen del servidor o pasan por `ids_seguros`.
  - Fuera de `/rce/api`: `kaptus_lote.py:706/753/848` (lote del celular, no lo lee la pantalla).
- Pruebas:
  - unitaria: claves con `<img onerror>`, comillas y `');` en `motivosFuera` y `asignacion`, con ida y vuelta exacta;
  - e2e:
    - EXT_MOTIVO sembrado y abierto con `indRender`. Corre con el filtro de `c5d7f5d` (y nada más) y con el de
      `709a3ee`; no corre con el arreglo.
    - `href="${x.foto}"` con `javascript:` (`vmFallasCargar`): enlace activo sin el arreglo; con él el `:` queda `∶`
      y el navegador lo toma como ruta relativa.
    - FASE_JSON con `<img>` y comillas: `_tlFaseTxt` de Diego hace JSON.parse y devuelve el texto filtrado. No se
      halló una columna `*_JSON` pintada sin escapar; Diego usa `_tlEscHtml`/`_escSt` en esas.

**Pendientes MENOR de las dos revisiones del PR #64 (no se arreglaron en este bloque):**
- XSS m2: el filtro vive solo en el cliente. Otro consumidor que no pase por el adaptador recibe el dato crudo. El
  servidor solo restringe los identificadores, no el texto libre.
- Ingreso m1: se puede saber qué correos existen. Un correo inexistente no calcula hash (responde más rápido) y
  nunca se bloquea; uno existente responde USUARIO_BLOQUEADO a los 5 fallos. Arreglo: hash de relleno y mensaje de
  bloqueo genérico. **Arreglado el tiempo** (`fix/pantalla-escrituras-ingreso-e2e`): un correo inexistente, sin PIN o
  bloqueado verifica el PIN contra un hash de relleno (`movil/ingreso.py`, `_gastar_hash_de_relleno`). El mensaje y
  el código de USUARIO_BLOQUEADO no se tocaron: el mensaje genérico queda para decisión de Manuel.
- Ingreso m2: el bloqueo por correo sirve para dejar fuera a alguien: 5 intentos cada 15 minutos sacan a un kine
  conocido. Considerar PIN mínimo de 6 dígitos.
- Ingreso m3: dos pestañas en el mismo equipo. La pestaña A (persona X) sigue abierta con la cookie ya reemplazada
  por la de Y. Una escritura sin `PLAN_FIRMA_KINE` sale firmada por Y mientras A muestra X. **Arreglado** con la
  cabecera `X-RCE-Persona` (ver «Escrituras de la pantalla: pestaña vieja, dos pestañas y solo lectura», A4).
- Ingreso m4: `ingreso_rce` abre la sesión como `pantalla=False` y después la marca. Hacerlo en una sola escritura.
  **Arreglado** (`fix/pantalla-escrituras-ingreso-e2e`): `login(pantalla=True, admitir=…)` exige la firma ACTIVA
  antes de abrir la sesión y la crea ya con `pantalla=True` y `ultimo_uso` (un solo INSERT; sin firma no se crea).
- Ingreso m5: el límite de tamaño se mide por Content-Length. Un cuerpo chunked llega a `_leer_cuerpo`; Django ya
  corta a 2,5 MB.
- Ingreso m6: no hay tope de sesiones simultáneas por correo (se purgan al vencer).

### Decisiones tomadas sin preguntar (bloque 4a)

1. La copia de Diego no entra al repo: la traen un comando y un paso opcional de `empaquetar.sh`, con el commit y el
   sha256 anotados.
2. La sesión de pantalla reutiliza `movil.Sesion` (con dos campos nuevos) y `movil.ingreso.login`. Además exige
   firma ACTIVA en KINESIOLOGOS; la dotación del PIN es MOVIL_USUARIOS, como en el celular.
3. El ingreso no distingue «correo desconocido», «PIN errado» y «sin PIN»: los tres dicen «Correo o PIN
   incorrecto. Si nunca definiste tu PIN, pide uno temporal a coordinación.» El bloqueo sí se informa.
4. «Uso» es tocar el equipo (clic, tecla, toque o rueda). Lo mide el navegador y lo avisa al servidor a lo más una
   vez por minuto; quien cierra la sesión es el servidor.
5. Entrar en un equipo cierra la sesión de pantalla de quien estaba en ese navegador. La misma persona puede tener
   sesiones en varios equipos.
6. La cookie no lleva el prefijo `__Host-`, que exigiría la ruta `/`; va con ruta `/rce/`.
7. Diferencia visible con Diego: `<` de etiqueta, `"`, `'`, `` ` ``, `\`, el `&` de una entidad y el `:` de
   `javascript:` se ven con un carácter de aspecto parecido (tabla de arriba). Al volver a guardar, el adaptador los
   restaura: el dato queda igual en la base. (Antes de la revisión del PR #64, `‹` quedaba guardado.)
8. Lo que Diego guarda en el navegador sigue igual: borradores en localStorage, copia de la sábana en IndexedDB y
   copia del arranque. Como el arranque espera al ingreso, esa copia ya no se pinta antes del PIN. Queda para decidir
   con Diego si se borra al cambiar de persona: en un PC compartido la ve cualquiera que entre con su PIN.

### Cómo se prueba

```bash
cd servidor && .venv/bin/python manage.py rce_pantalla_traer
cd servidor && .venv/bin/pytest -q rce/pantalla rce/api/pruebas/test_solo_lectura.py movil/pruebas/test_solo_lectura.py rce/api/pruebas/test_ids_seguros.py
node --test servidor/rce/pantalla/pruebas/filtro_prueba.cjs
NODE_PATH=<carpeta con playwright> node e2e/rce-pantalla.cjs
NODE_PATH=<carpeta con playwright> node e2e/rce-pantalla-escrituras.cjs
```

`e2e/rce-pantalla-escrituras.cjs` (A8 de las escrituras): DAR_ALTA, GUARDAR_IDENTIFICACION, GUARDAR_METAS,
MOVER_A_CAMA_VACIA, INTERCAMBIAR_CAMAS, LIMPIAR_CAMA y GSA_PEGAR desde la página servida, con datos inventados: la
pestaña vieja se rechaza sin escribir, tras 🔄 se guarda con el paciente correcto y los textos con < > " ' ` \ & y
«javascript:» vuelven exactos a la base sin ejecutarse. Con `E2E_CONTROL=sin-filtro` debe fallar (control negativo).

Queda para el bloque 4b: la batería de 102 guardias de navegador contra la página servida por Django.

## La app Kaptus lee `servidor.json` y manda la sesión (bloque 5 de la etapa 4)

Plan: `docs/superpowers/plans/2026-12-10-mudanza-etapa-4-contrato.md` (bloque 5); diseño 6.10 y 7.1. Casi todo vive en
la app (`src/`); en el servidor solo se agregó `manage.py movil_ensayo` (servidor de ensayo para la e2e).

### `servidor.json`
- `public/servidor.json` (vite lo copia tal cual a `dist/`, así que se publica en GitHub Pages junto a la app, con el
  mismo workflow de siempre). Hoy dice `"usar": "enlace"`: cada teléfono sigue con la dirección de su enlace de
  configuración (el Apps Script de hoy). Nada cambia para el turno.
- Forma: `{"formato": "kaptus-servidor/1", "usar": "enlace" | "<nombre>", "direcciones": {"<nombre>": "https://…"}}`.
- La app (`src/datos/servidorJson.ts`, mismo patrón que `src/tens/datos/conexion.ts`) lo lee al arrancar (espera a lo
  sumo 3 s), cada 10 minutos y al volver a la app; pide sin caché, sin cookies y sin seguir redirecciones. El service
  worker no lo guarda (solo precarga js, css, html, png y svg).
- **Para que uno alterado no mande los datos a otro lado:** tope de 4 KB; solo `https:`, sin usuario, puerto, consulta
  ni fragmento; dominio y ruta exactos de una lista fija en el código (`DESTINOS_PERMITIDOS`: hoy solo
  `kaptus.ficli.nexsecure.cl` + `/movil/exec`, tomado de la constante única `HOST_DJANGO`; se cambia cuando el host
  nuevo responda, ver «Cambio de la dirección de la app» en `despliegue/GUION.md`); una sola dirección mala en el archivo lo invalida entero. Si no
  sirve (o no hay red), la app sigue con la última elección buena (guardada en el navegador y revisada otra vez al
  leerla); si nunca hubo una, con la del enlace. El Apps Script no puede venir en el archivo (cualquiera publica uno
  en `script.google.com`): solo se usa el del enlace que entregó coordinación.
- `VITE_SERVIDOR_LOCAL=1` (solo en la e2e) acepta además `http://127.0.0.1|localhost` con la misma ruta. El build
  publicado no lo trae.
- Al cambiar de dirección la app deja de mandar la sesión del servidor anterior.
- **Corte (7.1, paso 4):** un PR que cambia `"usar": "enlace"` por `"usar": "django"`; los teléfonos lo toman en
  ≤10 minutos o al volver a abrir la app. **Vuelta atrás:** revertir ese PR.

### Sesión del teléfono
- `login` de Django devuelve `sesion` y `vence` (bloque 1). La app la guarda en el equipo (IndexedDB, meta
  `sesionServidor`) y la manda en todo pedido con la llave de la app salvo `login` y `definirPin` (en el cuerpo de los
  POST y como parámetro `sesion` en los GET de lectura y dotación); nunca con la llave de estación; vencida, no la manda.
- Con el Apps Script de hoy (su `login` no devuelve sesión) no cambia nada.
- Con un servidor que emite sesiones, la huella y la sesión local guardada ya no bastan después del cambio de turno
  (09:00 / 21:00): se entra una vez con la contraseña por turno. Es lo que pide el diseño (6.5) y solo se nota cuando
  los teléfonos hablen con Django.
- Con la sesión exigida, Django no entrega la dotación sin sesión. Un teléfono nuevo (sin dotación guardada) entra
  con el correo escrito tal cual y pide la dotación ya con la sesión del login.
- `SESION_INVALIDA` en `sincronizar` no descarta nada: queda en la cola, reintenta con espera creciente y la app dice
  «Tu sesión del turno terminó: sal y vuelve a entrar con tu contraseña».

### Cómo y cuándo se enciende `MOVIL_EXIGIR_SESION`
Sigue **apagado** (decisión 1 del plan). Se enciende cuando todos los teléfonos la mandan:
1. Publicada esta versión de la app y hecho el corte, cada teléfono la toma al abrirse (el service worker se actualiza
   solo; `registerType: autoUpdate`).
2. Esperar al menos un turno completo de cada equipo (T1 a T4) usando Django: con la huella vencida en cada cambio de
   turno, toda persona que anota entra al menos una vez con su contraseña y queda con sesión.
3. Comprobar que ya nadie llega sin sesión. Hoy el servidor no lo cuenta: hace falta una medición (por ejemplo, un
   contador de pedidos con llave de la app y sin `sesion` en `MOVIL_AUDITORIA` o en el log, sin datos del pedido).
   Queda pendiente; sin ella, encender es a ciegas.
4. Manuel pone `MOVIL_EXIGIR_SESION=1` en el `.env` y reinicia. Lo que un teléfono sin sesión mande queda en su cola
   (no se pierde) hasta que la persona vuelva a entrar con su contraseña. Volver atrás: quitar la variable y reiniciar.

### Ingreso sin enlace (`MOVIL_SIN_LLAVE`)
Aprobado por Manuel; **apagado** hasta el corte. La app de los teléfonos entra a Django solo con correo y contraseña, sin
el enlace `#config?u=…&a=…`. Contra el Apps Script el enlace sigue siendo obligatorio: su llave nunca va en la app.

**En el servidor** (`movil/llaves.py::atiende_app`, `movil/ingreso.py::sesion_exigida`; pruebas en
`movil/pruebas/test_sin_llave.py`, que recorre `puerta.ACCIONES`):
- Apagado, `/movil/exec` responde igual que antes, `PUERTA_CERRADA` incluido.
- Encendido, una petición sin `token` (ausente, nulo o vacío) se atiende como la app. `login` y `definirPin` van sin
  sesión; todo lo demás, también la dotación y las lecturas, exige una sesión vigente y las reglas de autor y de pase de
  `MOVIL_EXIGIR_SESION`, aunque ese ajuste esté apagado y aunque la petición traiga la llave. Una llave presente pero
  inválida se rechaza. `guardarReferencia`, `purgarReferencia` y `?recurso=referencia` siguen con la llave de estación.
- **No se sabe qué correos existen:** correo inexistente, sin contraseña, contraseña errada, PIN temporal vencido y
  cuenta bloqueada responden lo mismo (`PIN_INCORRECTO` en `login`, `PIN_ACTUAL_INCORRECTO` en `definirPin`), calculan
  los mismos hash y suman igual a los límites. El bloqueo al 5.º fallo sigue, pero ya no se anuncia: la app dice siempre
  «Después de 5 intentos fallidos hay que esperar 15 minutos».
- La contraseña nueva lleva 8 caracteres o más. Una más corta definida antes sigue sirviendo hasta que se cambie.
- `/rce/ingreso` y `/rce/pin` (pantalla del RCE) usan la misma clave y siguen las mismas dos reglas: si aceptaran 4
  caracteres o anunciaran el bloqueo, serían la puerta de atrás.

**En la app** (`src/datos/servicios.ts`, `src/datos/conexionServidor.ts`, `src/celular/Login.tsx`, `PrimeraVez.tsx`):
- Sin enlace guardado, lee `servidor.json` antes de decidir. Django: muestra el ingreso. «enlace», o sin archivo ni
  elección guardada: «Falta conectar este celular a la unidad», como siempre; si el archivo pasa a Django, parte sola.
- Si vuelve a «enlace» y no hay llave: la pantalla de conectar. Nunca la demostración ni una petición sin llave al
  Apps Script. Lo anotado queda en el equipo.
- Un teléfono ya enlazado sigue entrando: a Django le habla primero sin la llave (es la de Google) y solo si la exige, porque
  el modo está apagado, repite con ella. Así el corte no obliga a que `MOVIL_LLAVE_HASH` sea la de hoy ni a repartir enlaces.
- La dotación se pide después de entrar. «Es mi primera vez» pide correo, PIN temporal de Coordinación y la contraseña
  nueva dos veces; «Olvidé mi contraseña» abre la misma pantalla. Con «Código por correo» encendido, la prueba es el código.
- Si el servidor rechaza la sesión en una lectura, el ingreso aparece **encima** de lo abierto: la misma persona entra y
  sigue donde estaba; los borradores y la cola no se tocan. Sin señal no se saca a nadie, y un código PCR en curso no se
  interrumpe.

**Cerrar sesión y reloj** (`src/app/cerrarSesion.ts`, `src/datos/api.ts`), celular y PC, solo contra Django:
- «Cerrar sesión» borra la sesión guardada de esa persona, avisa a las otras pestañas y la cierra en el servidor (`cerrarSesion`:
  solo la que se presenta). Sin red se cierra igual en el equipo; la del servidor vence sola en el cambio de turno. Nunca se le
  manda al Apps Script. Después de cerrar hace falta la contraseña: la huella no abre una sesión nueva.
- Una pestaña rechazada no borra la sesión que otra persona dejó guardada desde otra pestaña.
- Si la sesión venció lo dice el servidor, no el reloj del equipo: uno mal puesto ya no deja a nadie afuera. Al reabrir la app se
  usa la hora corregida con la del servidor (`servidorEn`).

**Riesgo aceptado: un tercero puede bloquear a alguien.** Sin la llave, basta saber el correo de una persona para mandar 5
contraseñas erradas y dejarla 15 minutos fuera, y repetirlo. Antes hacía falta además la llave del enlace (decisión 27).
También puede agotar el tope por correo (10 fallos en 15 min) desde cualquier red. Lo mitigan:
- el tope por origen (300 fallos en 15 min) y el de peticiones (1200 por minuto), que frenan a un solo atacante;
- quien ya entró no se ve afectado: el bloqueo no cierra sesiones, así que solo pega al entrar (una vez por turno);
- `login_fallido`, `login_bloqueado`, `pin_fallido` y `pin_bloqueado` en `MOVIL_AUDITORIA` dejan ver el ataque;
- la vuelta atrás: `servidor.json` a «enlace» y `MOVIL_SIN_LLAVE` apagado.

#### Código por correo (`MOVIL_CODIGO_CORREO`)
Aprobado por Manuel el 13-dic-2026; **apagado**. Un código de 8 números, de un solo uso, que llega al correo de la dotación y
reemplaza al PIN temporal para crear o recuperar la clave. El PIN temporal sigue sirviendo. Código: `movil/codigo.py`,
`movil/correo.py`; tabla `movil.CodigoCorreo` (base default, migración `0005`); pruebas: `movil/pruebas/test_codigo_correo.py`.

- **Pedir** (`pedirCodigo {correo}`): nunca mira la dotación, así que no hay nada que medir. Cuenta los topes, deja un pedido y
  responde `{ok:true}` exista o no. Solo rechaza por la forma (`CORREO_INVALIDO`). Topes: por correo, uno por minuto, tres por
  hora y seis por día (pasado el tope, la misma respuesta y no se encola); por origen, 1000 por hora (`OCUPADO_REINTENTAR`): todo
  el hospital sale por una IP. Se cambian en el `.env` (`MOVIL_CODIGO_TOPE_*`).
- **Enviar** (`kaptus_minuto`, aunque falle el censo): toma cada fila con un `UPDATE` condicional, guarda el hash del código,
  confirma y recién envía. Un correo ajeno a la dotación se borra. Una conexión por tanda, 10 s de espera, 20 correos y
  40 s por minuto, 1000 pedidos atendidos al día (los reintentos no cuentan). Si falla, hasta 3 intentos en 10 minutos, cada uno con
  código nuevo. Si el servidor de correo corta (421), la tanda termina sin gastarle un intento a la persona siguiente.
- **Usar** (`definirConCodigo {correo, codigo, pinNuevo}`): dura 30 minutos, 5 intentos, vale solo el último. El intento se
  descuenta antes de verificar. Todo rechazo es `CODIGO_INCORRECTO` con los mismos hash y consultas. Guarda la clave, borra
  bloqueo, fallos y PIN temporal, y cierra **todas** las sesiones y pases. No abre sesión: la app entra después con `login`.
- Pedir no cambia nada. Errar el código no suma al bloqueo de la clave: tiene su propio tope por origen. Emitir un PIN temporal o
  cambiar la clave anula los códigos vivos y los pedidos en espera.
- **Qué queda escrito:** el código, en ninguna parte (solo su hash con la pimienta). En `cron.log`, conteos y tipos de error. En
  `MOVIL_AUDITORIA`, `codigo_enviado`, `codigo_no_enviado`, `codigo_fallido` (lo escribe el cron, junto: cada
  15 minutos, una fila por persona y una sola, sin dirección, por todos los correos ajenos; también si ya se apagó) y
  `pin_definido` con detalle «codigo». Los pedidos se borran a las 24 h. `kaptus_noche` avisa por stderr si alguno no salió.
- **En la app** (`PrimeraVez.tsx`): al abrir pregunta con `pedirCodigo` sin correo; solo `CORREO_INVALIDO` muestra los pasos
  nuevos. Con otra respuesta, o sin respuesta en 3 s, queda el formulario del PIN. El celular recuerda 30 minutos el correo
  y el paso (nunca el código), porque al ir a mirar el correo el teléfono puede cerrar la app; lo borra al entrar por cualquier
  medio y al vencer. El PC no recuerda nada.
- **En la pantalla del RCE** (`/rce/`, «Olvidé mi contraseña»; Manuel, 20-dic-2026): `POST /rce/codigo {correo}` y
  `POST /rce/clave {correo, codigo, pinNuevo}` (`rce/pantalla/vistas.py`) llaman a las mismas dos acciones, con la misma tabla y
  los mismos contadores: pedir desde el PC gasta el mismo cupo que desde el celular. Llevan CSRF y el tope de peticiones por
  origen de `/rce/`. `clave` no abre sesión: la pantalla entra después por `/rce/ingreso`, que exige firma ACTIVA.
  - Apagado, la página no trae `codigoCorreo` en su configuración, la opción no se crea y las dos rutas responden
    `NO_DISPONIBLE` sin tocar la base (una página abierta desde antes lo explica y manda a pedir el PIN temporal).
  - El PC es de todos: el correo y la hora del pedido viven solo en la página. A los 30 minutos, al reabrirse el ingreso o al
    entrar se borra lo escrito. Igual que en la app, guardar cierra **todas** las sesiones de esa persona, también la del celular.
  - Pruebas: `rce/pantalla/pruebas/test_pantalla.py` (`test_codigo_*`) y `e2e/rce-codigo.cjs` (Chromium, casilla simulada).
- `manage.py movil_correos_revisar` cuenta los correos de la dotación a los que no les llegaría (solo conteos; `--filas`, además
  los números de fila).

- **Nadie queda adentro con la clave anterior** (rige con o sin códigos): `login` verifica el hash y, al abrir la sesión y el pase,
  vuelve a mirar la clave con la fila bloqueada, en la misma transacción. Si en medio cambió (código, PIN temporal o
  `definirPin`) o la cuenta se bloqueó, responde `PIN_INCORRECTO`. Si la base está ocupada (1213, 1205), `OCUPADO_REINTENTAR`:
  nunca «ok» sin la sesión guardada. Pruebas con hilos: `movil/pruebas/test_clave_cambiada_al_entrar.py`
  (cuatro solo corren en MariaDB o SQLite en archivo).
- La pantalla dice siempre que hay un máximo de códigos por hora y por día. No dice cuándo se llegó: el servidor delataría que a
  ese correo ya se le pidieron códigos, y eso solo le pasa a quien es de la unidad.

**Riesgos aceptados.** Quien controla el correo de una persona controla su clave: por eso usar el código cierra todo y queda
auditado. Con el correo de alguien, un tercero puede gastarle los seis pedidos del día o los cinco intentos del código vigente:
queda el PIN temporal. Si el proceso muere justo después de enviar, puede llegar un segundo correo: vale el último.

**Decisiones tomadas sin preguntar:** solo cuentan para el tope por correo los pedidos aceptados (insistir no alarga la espera);
la pregunta inicial de la app no gasta cupo; solo se aceptan correos ASCII (en MariaDB «josé@» calzaría con «jose@»); el asunto
no lleva el código, porque se ve en la pantalla bloqueada; una fila tomada hace más de 3 minutos es de un cron que murió y se retoma.

#### Huella o Face ID verificados por el servidor (`MOVIL_HUELLA`, diferencia 42)
Aprobado por Manuel el 14-dic-2026; **apagado**. Cada persona puede activar la huella o la cara en **su** teléfono y abrir con
ella la misma sesión del turno (hasta las 09:00 o las 21:00). La clave sigue sirviendo siempre. Código: `movil/huella.py`;
tablas `movil.LlaveHuella` y `movil.DesafioHuella` (base default, migración `0006`); librería `fido2`; pruebas:
`movil/pruebas/test_huella.py`, con firmas ES256 reales (`autenticador.py`), y `e2e/huella-django.cjs`.

| Acción | Pide | Entrega | Errores propios |
|---|---|---|---|
| `opcionesRegistroHuella` | `sesion`, `pin` | `flujo`, `opciones` | `PIN_INCORRECTO`, `HUELLA_TOPE` (5 teléfonos) |
| `registrarHuella` | `sesion`, `flujo`, `respuesta`, `equipo` | `llave` | `HUELLA_VENCIDA`, `HUELLA_NO_VALIDA`, `HUELLA_TOPE` |
| `opcionesIngresoHuella` | nada | `flujo`, `opciones` | |
| `ingresarHuella` | `flujo`, `respuesta` | lo mismo que `login` | `HUELLA_NO_RECONOCIDA` |
| `listarHuellas` | `sesion` | `rpId`, `llaves` | |
| `quitarHuella` | `sesion`, `id` | `llaves`, y `pase` si corresponde | `HUELLA_NO_EXISTE` |

- **Qué se guarda:** la llave pública del teléfono. La huella y la cara no salen de él.
- **Activar** pide la sesión y además la clave, con los mismos bloqueos de `login`: un teléfono que quedó abierto no deja a
  otro agregar la suya.
- **Amarrada a la clave:** cada llave guarda la marca de la clave con que se activó. Al cambiarla o recuperarla por cualquier vía
  (`definirPin`, código por correo, PIN temporal), también con esto apagado, deja de abrir sola. Se activa de nuevo al entrar.
- **Entrar** no pide el correo, y toda negativa es la misma. El desafío dura 5 minutos y se gasta antes de verificar. Con la fila
  de la clave tomada se vuelve a mirar todo: clave, llave, contador y dotación. No mira ni levanta el bloqueo por claves erradas.
- **Origen exacto y verificación de la persona obligatoria.** No sirve un subdominio, otro puerto ni la página dentro de otra.
- **Auditoría estricta:** sin su línea no se entra con huella, ni se activa, ni se quita. Si la bitácora normal está dañada, la
  línea va a la de repuesto y todo sigue igual; solo si fallan las dos responde `OCUPADO_REINTENTAR`, y queda la clave.
  Líneas: `login_huella` con detalle «servidor» (vacío es la huella que mira solo el teléfono), `huella_activada`,
  `huella_quitada` y `huella_rechazada` con el motivo (solo si la llave es conocida). Son dos bases: si el proceso muere
  entre una y otra puede quedar la línea sin el cambio, nunca al revés.
- **Quitar** borra la llave, cierra las demás sesiones de esa persona y todos sus pases (duran 90 días). La sesión que lo pide
  se vuelve a mirar con la fila tomada: si la clave cambió mientras tanto, no hace nada (`SESION_INVALIDA`). Lo mismo al activar.
- **Nunca «ok» sin haber guardado:** si al crear el pase la base deshizo todo, se reintenta o responde `OCUPADO_REINTENTAR`.
- **Topes** por origen, aparte de los de la clave: 600 pedidos y 300 fallos en 15 minutos.
- **Cambio de dominio:** las llaves quedan atadas al dominio de `MOVIL_HUELLA_ORIGEN`. Si cambia, las antiguas no valen: cada
  persona entra con su clave y la activa otra vez. No sirve en la página de GitHub.
- **En la app** (`ActivarHuella.tsx`, `huellaServidor.ts`): solo en teléfonos con lector, en ese dominio. Se ofrece tras entrar
  con la clave, con la casilla «Este teléfono es solo mío» («Ahora no» la calla 30 días), y está en «Mi cuenta». Contra el
  Apps Script, y con esto apagado, sigue la huella de siempre (`huella.ts`), que no abre sesión en Django.

**Riesgo aceptado (Manuel, 14-dic-2026).** El teléfono confirma que lo desbloqueó alguien registrado en él (otra huella, o su PIN de
pantalla), no quién. En teléfonos compartidos y en el PC de la unidad se usa solo la clave; la app lo pide con la casilla y no
deja dos personas en un teléfono, pero el servidor no lo puede comprobar. En iPhone la llave se copia por iCloud a los otros
equipos de la misma cuenta: se avisa en «Mi cuenta», y quitarla la invalida en todos.

**Decisiones tomadas sin preguntar:** se invalida por la marca y no borrando filas (rige también apagado y sin migrar); `login`
agrega `huella` solo encendido; sin `MOVIL_SIN_LLAVE` queda inactivo, sin impedir que el sitio arranque; `fido2` se carga recién
al usarla. En los desafíos el correo queda en claro hasta que vencen y se pide otro.

**Con la sesión exigida, quién firma y quién sube** (`movil/ingreso.py::marcar_quien_sube`, `src/datos/sync.ts`):
- Controles, eventos, APK y `paraRce` siguen siendo de quien los firma: uno de otra persona, o sin autor, se rechaza.
- El titular de un episodio no es su autor. Lo sube cualquiera que escriba; el servidor guarda `rutAutor` = quien lo subió y
  no toca `rutTitular`. El perfil que se revisa es el de quien sube: médico y Supervisión no suben episodios.
- La fecha de filtro que la app copia sola del RCE se acepta sin autor solo con `origen: "RCE"`, tipo `CAMBIO_HMEF` o
  `CAMBIO_FILTRO` e id `rce-f-…`, y queda con `subidoPor`.
- Teléfono compartido: la app manda solo lo de quien entró. Lo de otra persona sigue en la cola, con el aviso «Hay N registros
  de otra persona por subir», y sube cuando ella entra. Los borradores también son de quien los escribió.
- La sesión va solo a la dirección que la entregó. Si `servidor.json` cambia a mitad de un ingreso, ese ingreso se descarta.
- Las lecturas van por POST (`leer`, `dotacion`): la sesión no queda en la URL. La app cae al GET solo si el servidor no las
  conoce así (sesión no exigida), donde la sesión en la URL no abre nada que la llave no abriera ya.

**Topes de ingreso:** con el modo encendido el celular tiene 300 fallos por origen en 15 minutos (`MOVIL_LIMITE_FALLOS_ORIGEN`),
porque el hospital sale por una sola IP. Es un contador aparte del de `/rce/ingreso`, que también es de 300
(`RCE_LIMITE_FALLOS_ORIGEN`, Manuel, 17-dic-2026; antes, 20); ninguno gasta el del otro. TENS y Coordinación siguen en 20. El bloqueo al 5.º fallo y los 10 por correo son por cuenta y valen para las dos puertas.

**El PC de estación** (`#estacion`, pantalla «Kaptus · Administración») — **resuelto**, solo en la app (`src/estacion/PuertaEstacion.tsx`,
e2e `estacion-con-sesion.cjs`). Contra Django pide correo y contraseña con el mismo ingreso del celular; con el Apps Script
(enlace o `google.script.run`) es la pantalla de siempre, sin ingreso y con los mismos pedidos.
- Sin sesión no muestra nada de la estación ni recibe ni sube. Al entrar corre un ciclo enseguida y sin esperar reintentos:
  llegan episodios, controles, eventos, APK, borrados, estadías unidas y dotación, sube la cola y se pone al día el respaldo.
- **La sesión vence a las 09:00 y a las 21:00, y desde ahí el PC no recibe APK nuevas hasta que alguien entre.** El respaldo
  depende de que una persona entre en ese PC en cada turno, salvo que tenga el permiso propio (abajo). El ingreso aparece encima y la estación no queda a la vista. Si
  vuelve la misma persona, sigue lo que tenía abierto; si entra otra, la estación parte de nuevo (lo abierto puede mostrar el RUN
  de las hojas). La cola se conserva siempre. Sin señal no se expulsa a nadie.
- «Cerrar sesión o cambiar de persona», arriba: la sesión se borra del PC, de sus otras pestañas y del servidor. Lo que firmó otra
  persona espera en la cola y se avisa. La huella no se ofrece ahí: la del PC no dice quién es.
- Los cambios que hace el propio PC (la constancia `apkArchivada`) suben a nombre de quien tiene la sesión. Con un médico o
  Supervisión en el PC, recibe y guarda las hojas, pero esa constancia espera a un kinesiólogo.
- **La llave de estación sigue haciendo falta**, además de la sesión, para los nombres cifrados y por eso para el respaldo
  (la hoja lleva el RUN). Cada servidor tiene la suya: la de Google queda en `tokenEstacion` y la de Django en `tokenEstacionDjango`,
  y ninguna se manda al otro. El enlace de Django lleva la dirección: `…/app/#estacion?u=<dirección de /movil/exec>&t=<llave>`
  (el que arma «Copiar enlace para otro PC»); cada PC lo abre una vez, antes o después del corte. Una llave sola (`#estacion?t=…`,
  un marcador antiguo) es siempre de Google: se guarda como tal, aunque `servidor.json` no cargue, y nunca pisa la de Django. A Django va por POST
  (`leerReferencia`), no en la URL.
- **Un PC nuevo, sin esa llave:** entra con correo y contraseña, recibe y sube, pero no ve nombres ni guarda las hojas APK, y la
  pantalla lo dice. No puede crear la llave (`registrarLlaves` está cerrado): la trae el enlace de Coordinación o el de otro PC.
- **El PC abierto en la dirección de Apps Script (`script.google.com/…/exec#estacion`) no lee `servidor.json`:** sigue con Google
  después del corte. Hay que cambiarlo a `…/app/#estacion` (`despliegue/GUION.md`, «El PC de estación el día del corte»).

**El permiso propio del PC de respaldo** (`MOVIL_PC_RESPALDO`, diferencia 46; `movil/pc_respaldo.py`, `src/estacion/PanelPermisoPc.tsx`).
Resuelve dos cosas: que las hojas no dependan de que alguien entre en cada turno, y que la de quien ya egresó se complete con su
RUN sin escribirlo a mano.
- Lo da Coordinación o un administrador desde ese PC, con su sesión y su clave («Permiso del PC de respaldo»), y lo quita desde
  cualquiera. A lo más 3 a la vez. Se apaga solo a los 30 días sin uso. En el servidor queda la huella del token; en el PC, el token.
- Sin nadie adentro la estación corre debajo del ingreso, sin mostrarse. Cada 5 minutos baja las fichas y las APK de quienes tienen
  una firmada, con el mismo plazo del RUT; no baja controles, eventos ni a los demás pacientes. La ficha va completa, con su texto
  libre. Lo que firma el propio PC (`apkArchivada`) espera en la cola a que alguien entre.
- El RUT se busca por el episodio del RCE (`PATIENT_ID`), nunca por la cama. Sale si el paciente está en cama o egresó hace a lo más
  `MOVIL_RESPALDO_DIAS_EGRESO` días, y cada entrega queda en el registro de accesos como `pc-respaldo:<número>:<nombre>`. Con dos RUT distintos para el
  mismo episodio, o uno que no identifica, la hoja sigue «FALTA RUN».
- **Riesgo que queda:** quien copie el token de ese PC puede leer desde cualquier red, hasta que se quite, la ficha clínica completa
  (con texto libre), las APK y el RUT de esos pacientes. Es **más** que lo que hay en la carpeta de hojas. Se nota porque la auditoría
  anota el uso una vez al día por cada IP (`pc_respaldo_uso`). Si el PC se pierde, o aparece otra IP: quitar el permiso.
- **Vínculo equivocado:** si un episodio quedó vinculado una sola vez y a otro paciente del RCE, la hoja sale con el RUT de ese otro.
  El servidor no tiene con qué notarlo.
- **Con la pantalla cerrada** el PC mantiene en memoria los nombres y RUN que ya podía ver, para armar las hojas, y borra del
  servidor las referencias cuya hoja ya guardó. No los muestra.

### `OCUPADO_REINTENTAR` (7.1, paso 2): comprobado
`src/datos/sync.ts` no descarta el registro: cualquier error que no sea `SOLO_LECTURA`, `SOLO_MEDICO` o
`PAYLOAD_CON_IDENTIDAD` lo deja pendiente con `intentos + 1` y espera creciente (2 s, 4 s, 8 s… tope 5 min). No hizo
falta arreglar nada. Lo fijan `src/datos/sync.test.ts` (`OCUPADO_REINTENTAR` y `SESION_INVALIDA`, tres respuestas
seguidas y después sube) y la e2e contra Django (el primer `sincronizar` con datos recibe `OCUPADO_REINTENTAR`, el
episodio sigue pendiente en la cola y llega a Django en un reintento).

### e2e de la app contra Django
```bash
npm ci
NODE_PATH=/ruta/a/otro-proyecto/node_modules npm run e2e:django   # o: E2E_SERVIDOR=django node e2e/flujo.cjs
NODE_PATH=/ruta/a/otro-proyecto/node_modules node e2e/paciente-a-la-vista.cjs   # P1 sale y P2 entra con el editor abierto (servidor simulado; diferencia 30)
```
Arma la app en `dist-e2e-django/` con `VITE_SERVIDOR_LOCAL=1`, levanta `servidor/.venv/bin/python manage.py
movil_ensayo` (`DEBUG=1`, bases SQLite temporales, dotación inventada `@ensayo.test`, `MOVIL_EXIGIR_SESION=1` para
probar lo más estricto) y recorre: el enlace apunta a una dirección que no responde y `servidor.json` lleva al
teléfono a Django; entrar sin dotación guardada; la sesión en lecturas y `sincronizar`; un ingreso que llega a Django
pese a un `OCUPADO_REINTENTAR`; un `servidor.json` con otro dominio que se ignora. `movil_ensayo` se niega sin `DEBUG`.

`npm run e2e:django` corre después `e2e/ingreso-sin-enlace.cjs` (`MOVIL_SIN_LLAVE=1`, `MOVIL_EXIGIR_SESION` apagado): conectar
→ ingreso → «Es mi primera vez» con un PIN temporal de verdad → sesión cerrada por el servidor con un ingreso a medio
escribir → vuelta a «enlace» → un teléfono enlazado con una llave que Django no conoce → con otro `movil_ensayo` y
`MOVIL_CODIGO_CORREO=1`, el código por correo (simulado: se imprime, no se envía) en el celular y en el PC. Y al final `e2e/estacion-con-sesion.cjs`:
PC de estación y celular a la vez (ingreso y APK del celular → carpeta del PC → constancia de vuelta en el celular), sesión
cerrada y vencida (SIGUSR1 adelanta el reloj del servidor de ensayo), cambio de persona, dos pestañas, reloj del equipo
adelantado, y un PC conectado a Apps Script que pasa a Django y vuelve.

### Decisiones tomadas sin preguntar (bloque 5)
1. `servidor.json` elige **una** dirección (`usar`); no hay cambio automático a otra si la elegida no responde (dos
   servidores recibiendo a la vez partirían los datos). El Apps Script es «el del enlace», no una dirección del archivo.
2. Si el archivo no sirve, la app no vuelve sola al enlace: sigue con la última elección buena (diseño: «si falla,
   la última dirección buena»).
3. Con un servidor que emite sesiones, la huella pide la contraseña una vez por turno (ver arriba).
4. La sesión iba en la URL de los GET (lectura y dotación). **Cambiado:** con la sesión exigida la app lee por POST.

### Hallazgos para Manuel y Diego
- **La llave de la app y el corte por `servidor.json`.** `servidor.json` solo mueve la dirección; la llave que manda
  el teléfono sigue siendo la de su enlace (la de hoy). El diseño (6.6) dice que Django tiene una llave nueva y que la
  de hoy no se reutiliza. Las dos cosas no caben juntas: o `MOVIL_LLAVE_HASH` es la huella de la llave de hoy durante
  la transición (contra 6.6), o el corte reparte un enlace nuevo a cada teléfono (y `servidor.json` sirve solo para la
  vuelta atrás). Lo deciden Manuel y Diego antes del corte. **Resuelto con «Ingreso sin enlace»** (`MOVIL_SIN_LLAVE`).
- **PIN temporal (decisión 22 del bloque 1): la app de hoy NO lo deja usar.** Al definir el primer PIN manda siempre
  `pinActual: ""` (`src/celular/Login.tsx`, `definir`). Con `MOVIL_PRIMER_PIN=temporal` el primer ingreso responde
  `PIN_ACTUAL_INCORRECTO`. Opciones: el corte usa `libre` durante el enrolamiento, o la app pide el PIN temporal en
  esa pantalla (cambio chico, no hecho aquí). **Resuelto:** «Es mi primera vez» lo pide (solo contra Django).

- **Antes de encender `MOVIL_EXIGIR_SESION`** (revisión de seguridad del PR #62, 10-dic-2026; los tres MEDIO solo
  pesan con la sesión exigida): (1) **resuelto** (van por POST): en los GET la sesión viaja en la URL y el access log del hosting la guarda:
  aceptarla por cabecera o POST también en lecturas, o quitar la consulta del log de `/movil/exec`; (2) «Salir» en
  `src/celular/Celular.tsx` solo hace `setSesion(null)`: debe llamar `api.olvidarSesion()` para que el token de una
  persona no siga en el teléfono compartido (**resuelto**, ver «Cerrar sesión y reloj»); (3) mientras esté apagado, «contraseña una vez por turno» lo hace solo
  el cliente. Menor: el tope de 4 KB de `servidor.json` se aplica después de descargarlo.

## Pulse: retirado (bloque 3 de la etapa 4)

**Retirado por decisión de Manuel, 10-dic-2026** («Pulse está descartado, lo podemos eliminar»; responde la pregunta
abierta 6). No se porta `v2/svc_pulse.gs` (login, definirPin, lectura de 55 campos) ni `kaptusSubirControles`.

- Queda solo `/pulse/exec` (`pulse/vistas.py`): con cualquier método y cuerpo responde HTTP 200
  `{"ok": false, "error": "PUERTA_CERRADA"}` sin leer el cuerpo, sin tocar la base y sin registrar nada.
- **Decisión tomada sin preguntar:** se deja la dirección con PUERTA_CERRADA en vez de quitarla (404), para que un
  cliente viejo de Pulse reciba el mismo error claro que da hoy Apps Script con `PULSE_ACTIVO` en FALSE.
- No hay llave, PIN, sesión, modelo ni migración de Pulse, ni variables `PULSE_*` en settings o `.env.example`. La
  fila `PULSE_ACTIVO` de CONFIG y las columnas PIN_* de KINESIOLOGOS se trasladan o no como ya decía el traslado;
  ningún código las lee.
- Prueba: `cd servidor && .venv/bin/pytest -q pulse`.

## Ensayo general: meta 7 y ensayo del corte (bloque 6 de la etapa 4)

Plan: `docs/superpowers/plans/2026-12-10-mudanza-etapa-4-contrato.md` (bloque 6 y §7); diseño 2 (meta 7) y 7.1. Todo
con datos inventados, en este equipo; nada toca el hosting, la planilla real ni Apps Script en la nube.

### Guion de la meta 7 (`scripts/meta7-guion.cjs`)
```bash
cd ~/Developer/RCE-ALMA
node scripts/meta7-guion.cjs            # (a) Apps Script de Diego en Node = grabación, y (b) Django contra ella
node scripts/meta7-guion.cjs grabar     # regenera servidor/paridad/meta7/grabaciones/turno.json (necesita RCE-KINE)
node scripts/meta7-guion.cjs django     # solo (b): DEBUG=true manage.py meta7_turno (no necesita RCE-KINE)
node scripts/meta7-guion.cjs ver        # la grabación paso a paso
cd servidor && .venv/bin/pytest -q movil/pruebas/test_meta7.py   # lo mismo que (b), en el CI
```
- Un turno de Día en UNA planilla (`servidor/paridad/meta7/escenarios/turno.json`, 18 pasos): Ana entra con su PIN,
  baja la dotación, toma camas, sincroniza controles (3 y 5) y eventos (prono, filtro, metas), ingresa un paciente en
  la 4 desde el teléfono, lo controla, escribe su historia, traslada al de la 5 a la 9 y lo egresa; la pantalla mira
  el censo dos veces, la sábana de la 4 y del de la 9, y el archivo; al final, lo que baja al teléfono.
- (a) son los `.gs` reales de Diego (commit `499358a`) con el cargador de `movil-oraculo.cjs` (que ahora se puede
  cargar como módulo) más los `.gs` de la pantalla que agrega `rce-oraculo.cjs`, sobre las mismas hojas.
- (b) `manage.py meta7_turno` (se niega sin DEBUG; bases SQLite temporales que borra) repite el turno contra
  `/movil/exec` y `POST /rce/api` con los dos corredores de paridad y compara en tres facetas: **lo que baja al
  teléfono** (respuestas de la puerta y bajada final), **lo que muestra el RCE** (respuestas de `/rce/api` y la vista
  de Kaptus por episodio y turno) y **lo guardado** (hojas y propiedades de datos). La pantalla entra como la
  servida por Django (bloque 4a): sesión de pantalla solo en la cookie `rce_sesion` (abierta como la abre el ingreso,
  `abrir_sesion(..., pantalla=True)`), CSRF de verdad, `X-RCE-Persona` con el correo de la pestaña (arreglo A4), sin
  `token` en el cuerpo; la prueba apaga `RCE_API_TOKEN_CUERPO` (como en producción) para que no lo tape.
- Resultado (10-dic-2026, develop `08bc2a1`): **las tres facetas iguales, 0 diferencias declaradas.** Se compara con las reglas de
  equivalencia ya documentadas de los bloques 1 y 2 (`movil/pruebas/paridad.py` y `rce/api/pruebas/paridad.py`:
  llaves en el `.env`, sesión en `login`, PIN en `Credencial`, ids al azar, filas ralas del simulador…; el informe
  las nombra) y una nueva, `config_espejo_del_simulador` (`movil/pruebas/meta7.py`).
- Una diferencia deliberada del turno, si aparece, va en `servidor/paridad/meta7/diferencias.json` con `faceta`,
  `paso`, `ruta`, `motivo`, `leeme` (la sección de este archivo que la documenta) y `esperadoDjango`; el informe la
  lista aparte como «declarada», nunca como falla.

#### Junta con develop `221955a` (#68–#87) y Diego 7.31 (11-dic-2026)
- **Los 8 ERROR de `test_meta7.py`** venían de `rce.pantalla.sesion.marcar_de_pantalla`, que el arreglo Ingreso m4
  (commit `e126831`) quitó: la sesión de pantalla nace ya marcada. El arnés de la meta 7 (`movil/pruebas/meta7.py`, vía
  `rce/api/pruebas/paridad._token(..., pantalla=True)`) y `manage.py ensayo_corte` abren ahora la sesión con
  `ingreso.abrir_sesion(correo, ahora, pantalla=True)`, como el ingreso con correo + PIN. Era también la FALLA 3 del
  ensayo (el traslado no llegaba a correr la pantalla). No es un defecto de Django.
- Los dos arneses mandan `X-RCE-Persona` (arreglo A4), como el adaptador: sin ella, la escritura de la pantalla en V1
  respondía `PERSONA_DISTINTA` antes de llegar al solo lectura (era la FALLA V1). El pedido de pantalla de V1 trae
  además el `patientId` de la cama (`@pidCama:3`), como lo completa el adaptador (arreglo A2).
- **Grabación del turno: sigue en Diego `499358a`** y se regenera igual (comprobado). Re-grabada contra `0b22283`
  (7.31), la faceta del RCE da IGUAL, pero el celular difiere en lo que Django aún no porta de 7.31 (PR D): `admin` en
  la dotación y en MOVIL_USUARIOS, `residente` en `historias` y `reasignados` en `leer`. Eso no es una diferencia
  deliberada, así que no se declara; la grabación queda en 499358a, como `paridad/movil`.
- **Diferencias declaradas nuevas (14), en `paridad/meta7/diferencias_0b22283.json`:** lo que Django ya hace como
  0b22283 y la grabación de 499358a no ve, con el valor exacto que da la grabación de 0b22283: AET_ACTIVA/UPOT_ACTIVO
  en falso en las camas 4, 5 y 9 (restos del episodio) y la marca CORRECCIONES_JSON `{c:FECHA_INGRESO, f:CELULAR}` del
  ingreso del celular en la 4; 7 en lo que muestra el RCE (paso 14, GET_TODAS_CAMAS) y 7 en lo guardado. Las mismas
  que `paridad/movil/diferencias_0b22283.json` (sección «Diego 0b22283 (7.17-7.31)»). El archivo se borra al regrabar
  el turno con el celular portado (PR D). `meta7.diferencias()` lee los dos archivos.
- Cargador del celular (`scripts/movil-oraculo.cjs`): carga `svc_pautas.gs`, `svc_movil_unir.gs` y
  `svc_solo_lectura.gs` solo si existen. Con 499358a no existen y el oráculo del celular no cambia (17/17 igual); con
  0b22283, sin ellos `svc_movil.gs` caía en `pau_esRolPautas`/`movilReasignar_ is not defined` (la FALLA 0 del ensayo:
  pasos 0, 4 y 5).

### Ensayo del corte y de la vuelta atrás (`scripts/ensayo-corte.cjs`)
```bash
cd ~/Developer/RCE-ALMA
npm ci                                   # usa el esbuild de vite para cargar el validador real de servidor.json
node scripts/ensayo-corte.cjs            # código 1 si algún paso FALLA
```
La copia inventada es el turno de la meta 7 hasta la historia de la 4, corrido en el Apps Script de Diego (Node);
Django es `manage.py ensayo_corte <carpeta>` (lo llama el guion; se niega sin DEBUG, bases temporales y llaves de
identidad de un solo uso que borra). La pantalla entra como la servida por Django (bloque 4a): sesión de pantalla solo
en la cookie `rce_sesion`, con CSRF de verdad (cliente con `enforce_csrf_checks`) y `X-RCE-Persona`; no usa
`RCE_API_TOKEN_CUERPO`. Con Diego 7.31 (`RCE_KINE_DIR=~/Developer/rce-kine-0b22283`) el paso 2 usa el interruptor real
de Diego (`svc_solo_lectura.gs`: `soloLecturaEncender()` en la hora H, `soloLecturaApagar()` en V4) y comprueba además
que una escritura de la pantalla responde `SOLO_LECTURA`; con 499358a sigue el sustituto del candado. El paso 4 espera
la dirección del host nuevo, `https://kaptus.kaironda.com/movil/exec`, y que sea la `DIRECCION_DJANGO` de la app (era
`kaptus.ficli.nexsecure.cl`: la FALLA 4).
Cada paso termina en OK, SUSTITUTO, PENDIENTE, FALTA o FALLA (resultado con develop `221955a` y Diego 7.31 `0b22283`,
11-dic-2026: **OK 11 · FALTA 9 · 0 FALLA**; con 499358a: OK 10 · SUSTITUTO 1 · FALTA 10 · 0 FALLA):

| Paso (7.1) | Qué comprueba | Hoy |
|---|---|---|
| 1 respaldo | respaldo de la copia, sha256, releído igual | OK |
| 2 solo lectura del RCE | teléfono recibe OCUPADO_REINTENTAR, la pantalla no escribe (SOLO_LECTURA) y lee, nada se escribe | OK con 7.31 (interruptor de Diego); SUSTITUTO con 499358a (candado tomado) |
| 3 traslado | exporta la copia (`rce-exportacion/1`), trasladar + comprobaciones LIMPIO + segunda carga sin cambios | OK |
| 3c censo | GET_TODAS_CAMAS de Django = el del Apps Script | OK |
| 4 servidor.json | el del corte (`usar: django`) y el de hoy, con el validador real de la app | OK |
| 5 tras el corte | el teléfono vacía su cola en Django, anota, toma camas; la sábana lo muestra | OK |
| V1 Django solo lectura | `RCE_SOLO_LECTURA`: teléfono OCUPADO_REINTENTAR, pantalla SOLO_LECTURA, nada se escribe | OK |
| V3 revertir servidor.json | vuelve a `enlace` | OK |
| V4 apagar solo lectura del RCE | la cola del teléfono llega al Apps Script | OK |
| V6 | la planilla conserva todo lo de antes del corte | OK |

**Lo que exige a Diego, al hosting, a datos reales o una pieza por construir (FALTA; no se simula como hecho):**
1. ~~**Diego:** interruptor de solo lectura en el Apps Script~~: **llegó en 7.31** (`svc_solo_lectura.gs`; el ensayo lo
   usa en el paso 2 con `0b22283`). Queda que la implementación que corre en producción sea 7.31 el día del corte.
2. **Diego:** la versión del Apps Script que redirige los PC a Django (6.10), y la copia de Google de la planilla el día anterior.
3. **Hosting:** respaldo de la base antes del corte (guion de `servidor/despliegue`); las tres corridas de traslado sobre
   copias reales en `ficli_rce_ensayo` (etapa 2).
4. **Espejo hacia la planilla (6.8): construido y APAGADO** (sección «Espejo hacia la planilla»). **Sigue bloqueando el
   corte:** la credencial de edición ya está y el ensayo contra una copia de la planilla real pasó la parte técnica
   (12-dic-2026); falta que Diego abra esa copia con su Apps Script y el resto de la tabla del GUION.
5. **Propiedades del script** (turnos asignados `ASIG_TURNO_*`, claves de coordinación, llaves): no vuelven solas;
   el guion de vuelta atrás tiene que decir quién las repone.
6. **PIN:** no se trasladan; tras el corte `login` responde `PIN_NO_DEFINIDO` y cada persona define el suyo. Ligado al
   hallazgo del bloque 5 (la app no deja usar el PIN temporal): decidir `MOVIL_PRIMER_PIN` para el enrolamiento.
7. **Llave de la app:** el ensayo pone en Django la huella de la llave de hoy (si no, los teléfonos que llegan por
   `servidor.json` no entran). Choca con 6.6 (llave nueva): lo deciden Manuel y Diego (hallazgo del bloque 5).
8. Indicadores y REM de cada mes, Apps Script contra Django, sobre la copia: las comprobaciones del traslado aún no
   los comparan (etapa 2, decisión 2).
9. El día del corte: el PR de `servidor.json`, una evolución real y un teléfono real (meta 7 con la app de hoy),
   avisar al equipo; el ensayo con Diego mirando y la práctica del ingreso con PIN del equipo.

### Decisiones tomadas sin preguntar (bloque 6)
1. El «Apps Script de ensayo» es el oráculo local (los `.gs` de Diego en Node), no una implementación en la nube.
2. Un solo escenario de turno; la grabación del Apps Script queda en el repo para que el CI compare Django sin el
   repo de Diego (como las paridades de los bloques 1 y 2).
3. El solo lectura del Apps Script, que no existe, se sustituye en el ensayo por el candado tomado (el código real de
   Diego responde OCUPADO_REINTENTAR); queda marcado SUSTITUTO y su falta, como FALTA.
4. `scripts/movil-oraculo.cjs` se exporta como módulo (`require.main`); como programa no cambia.
5. El ensayo del corte no está en el CI: necesita el repo de Diego. El CI corre la meta 7 (lado Django) y las
   negativas sin DEBUG de `meta7_turno` y `ensayo_corte`.

## Guardias de Diego contra Django (bloque 4b de la etapa 4)

Las 102 guardias **de navegador** de Diego (las de `build/checks/*.js` que lanzan Chromium; las otras 65 son de Node y
no abren la pantalla) se corren contra la pantalla que sirve Django, **sin editar sus archivos**, con
`scripts/guardias-django.cjs` y su gancho `scripts/guardias-django-gancho.cjs` (`node -r`). Datos inventados
(`e2e/guardias-sembrar.py`). Corrida del 10-dic-2026 sobre el repo de Diego en `499358a` (su `v2/index.html` tiene la
huella de `HUELLA`).

**Cómo funciona el puente:**
- El gancho intercepta `require('playwright-core')` y devuelve el Playwright de `NODE_PATH`; descarta la ruta de
  Chromium del contenedor de Diego (`/opt/pw-browsers/chromium`) si no existe.
- **`http://` en vez de `file://`:** `page.goto('file://…/v2/index.html')` va a `http://127.0.0.1:<puerto>/rce/`, la
  copia congelada con adaptador, filtro y CSP. Cada contexto nace con la sesión de pantalla de una kinesióloga de
  ensayo (cookie `rce_sesion` abierta con `POST /rce/ingreso`). El `api()` de la página va a `/rce/api`; el
  `google.script.run` simulado que instala la guardia ya no se llama.
- **Sembrar la base en vez de `DB`:** cada guardia parte de una copia propia de una base SQLite sembrada con la
  kinesióloga y tantas camas libres como dice su `GET_CONFIG_UI` simulado (`NUM_CAMAS`), con su propio `runserver`.
- **Reloj:** ninguna guardia de navegador fija la hora de la página con `SIM`. `SIM` vive en `build/sim/sim_srv.js`, que
  usan tres guardias (episodio_turno, pve_no_toca_los_dias, vm_por_horas) solo en su mitad de Node. Por eso no hizo falta
  fijar el reloj de Django.
- **Tres vueltas:**
  1. Django tal cual.
  2. Si Django rechazó «No puedes firmar como X», se repite con la sesión de firma X. Ninguna guardia pasó solo con
     eso: también les faltaban datos.
  3. **Espejo**, para lo que sigue sin pasar: la página sigue siendo la de Django (adaptador, filtro, CSP, sesión), pero
     cada `POST /rce/api` lo contesta el servidor simulado de la guardia, con el sobre que armó el adaptador. Si así
     pasa, faltaban los datos o el espía de ese servidor simulado. Si no, la diferencia está en la página servida.
- Línea de base: `--modo file` (como Diego, `file://`, sin Django) da **102 de 102**.

**Arnés con siembra y espía (rama `feature/guardias-arnes-siembra`, 10-dic-2026): 85 pasan, 16 no pasan, 1 no aplica.**
Lo que se agregó, sin tocar las guardias:
- Siembra por guardia con datos inventados: `e2e/guardias-siembra/<guardia>.json`, cuyo formato está en `e2e/guardias-sembrar.py`.
- Espía en paralelo: cada `POST /rce/api` también se anota en el `google.script.run` simulado de la guardia.
- Traza del espía: `--traza` o el campo `espia` del `--json`. Muestra acción, nombres de campos y forma de la respuesta, nunca valores.
- `--servir --guardia G`.

La clasificación vigente, con evidencia, está en `scripts/guardias-django-clasificacion.md`. Hay 1 defecto compartido con Apps Script: `PAC_NOMBRE` queda en la copia del historial que se guarda en el navegador. La tabla de abajo es la de antes del arnés.

**Resultado (modo django, corrida final, antes del arnés):** 60 pasan, 41 no pasan, 1 no aplica. De las 41, 38 pasan en espejo. Las 3 restantes son
el filtro XSS, el `patientId` del adaptador y la sesión de coordinación simulada. **Ningún defecto de la página
servida detectado** (en la vuelta espejo el servidor no participa: el gancho reemplaza `fetch` por el
`google.script.run` simulado; lo que respalda al servidor es `rce-oraculo`, no este puente; revisión del PR #66).
`panel_no_pisa_datos`: la guardia usa ventanas de 140 ms contra un simulado de 5 ms; con la latencia real (Apps Script o
Django) el caso «respuesta tardía que repuebla el formulario» podría darse en la lógica de Diego: avisarle. Un defecto chico de la página servida, ya arreglado: el adaptador envolvía `abrirPanel`, `escalaDesdeTarjeta`
y `medirDesdeTarjeta` con una función sin parámetros, así que `abrirPanel.length` pasaba de 3 a 0 (guardia
ficha_y_antes). Ahora conserva la aridad. Prueba: `e2e/rce-pantalla.cjs`, que falla con el adaptador anterior.

| Resultado | N | Guardias | Causa |
|---|---|---|---|
| pasa | 60 | afinado, anotaciones_turno, arranque, asincronia, auscultacion_ruidos, aviso_error_al_centro, aviso_fin_turno, aviso_fin_turno_altas_fallo, aviso_fin_turno_modal, aviso_fin_turno_privacidad, beforeunload_sin_stack, borrador_local, candado_mas_front, catalogo_procedimientos, cero_clinico, cierre_tres_acciones, confirma_guardado, coordinacion_contraste, coordinacion_ui, dia_cero, dia_de_egresado_ui, disp_fecha, dotacion_hoja, entrega_datos, entrega_impresion, evento_paciente_ui, fallo_guardado_visible, ficha_y_antes, fss_ne, gsa_importada, hemodinamia_se_pide, hepa_fijo_y_orden_texto, hoja_apk, hoja_uci, hojas_dia, interaccion_no_se_arrastra, ktm_contra_observacion, lista_y_filtros, movil, movil_panel, panel_no_pisa_datos, piel, prono, prono_horas_a_la_vista, pve_horas, pve_otra_pantalla, regresion_ui, sello_al_tiro, sesion_cabecera, sin_guardar, sin_minimizar, smartevo_rescates, tabla_soporte, tablero_equipos, texto_bloques, texto_conciso, texto_vivo, transicion_hora_retroactiva, traslado_equipos, vm_por_horas | — |
| no aplica | 1 | desvinculacion | no abre `v2/index.html` (arma su página con setContent): no hay nada que servir desde Django |
| no pasa | 4 | v42, ktm_otro_pantalla, reporte_colega, pve_superada_sin_extubar | limitación del puente (datos): la guardia supone CONFIG vacía; Django (y Apps Script sembrado) trae TEXTO_CONCISO=TRUE. Pasa con `--config TEXTO_CONCISO=FALSE` |
| no pasa | 16 | apache, fio2_venturi, neuro_dve_pic, via_aerea_previo, texto_manual, texto_congelado, ktm_suspension_motivo, panel_ux, transicion_ofrece_evento, vm_lote, fallas_vm, rendimiento, buzon_campana, ayuda, eventos_ui, hoja_registro_dia | limitación del puente (espía): mira lo que viaja a su google.script.run simulado; con Django eso va a /rce/api. Pasa en espejo |
| no pasa | 18 | evolucion_desde_kaptus, evolucion_eventos_mas, evolucion_grilla, evolucion_hemo_resumen, evolucion_neuro_resumen, evolucion_tr_resumen, evolucion_vent_resumen, historial_cache, mover_camas, nota_synapse_cumple, piel_kaironda, pivot, retro_camas, sabana, sabana_media_pantalla, stock, plantillas_evolucion, pve_no_toca_los_dias | limitación del puente (datos): camas, celular, catálogos o historia viven en su servidor simulado y no en la base sembrada. Pasa en espejo |
| no pasa | 1 | docs | filtro XSS (deliberada): el nombre `<borrador>` y las comillas llegan como ‹ y ＂; además GET_DOCUMENTOS responde NO_ENCONTRADO (deliberada, 2a) |
| no pasa | 1 | episodio_turno | diferencia deliberada (4b): el adaptador agrega `patientId` a EPISODIO_ESCALA; la guardia compara el sobre exacto |
| no pasa | 1 | coord_f5 | limitación del puente: la sesión de coordinación TK1 existe solo en el `gs` simulado; tras el F5 Django contesta (bien) que no existe y la pantalla bota el bolsillo como diseñó Diego |

Comprobación de las causas:
- **TEXTO_CONCISO (4):** con `--config TEXTO_CONCISO=FALSE` pasan las cuatro contra Django, sin espejo.
- **Espía y datos (34):** pasan en espejo con la misma página de Django. Lo que miraban era el `google.script.run` de la
  guardia (el sobre que «viaja», qué acción se pidió) o datos que solo existen ahí: camas ocupadas en su `DB` del cliente,
  lo que trae el celular, stock, pivot y plantillas. El servidor de Django lo cubre la paridad (`scripts/rce-oraculo.cjs`),
  no estas guardias.
- En muchas también aparece el rechazo «No puedes firmar como X: tu firma es KIN». Es la regla de la firma de la
  sesión (diferencia deliberada, ver familia 2e punto 3 y `rce/api/autorizacion.py`).
- **panel_no_pisa_datos es intermitente con carga:** pasa sola (3 de 3) y en la corrida final, pero falló en 2 de 3 corridas
  completas con 5 guardias a la vez. Hace 101 POST /rce/api para su cama inventada 17 (que no está en la base). Con la
  máquina cargada, alguna respuesta de Django cae dentro de su ventana de 140 ms y vuelve a llenar el formulario. Con
  la respuesta simulada de 5 ms eso no pasa. Es una carrera de la guardia con la red real, no un dato que la pantalla
  pise.

**Hallazgos para Diego (no son del porte):**
- `index.html:21230` pide `GET_ULT_CULTIVOS`, que no existe en su `api.gs`. Django responde igual que Apps Script
  («Acción desconocida») y la pantalla lo atrapa (`RK_CULT={}`).
- Las mitades de Node de 34 guardias (sus `eval` de `.gs` y `sim/sim_srv.js`) siguen probando el código de Diego: el
  puente no las redirige a Django.

**Cómo se corre** (necesita el repo de Diego y la copia congelada; por eso el CI solo prueba el gancho):

```bash
cd servidor && .venv/bin/python manage.py rce_pantalla_traer
cd .. && NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --json /tmp/guardias.json
NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --modo file          # línea de base, 102/102
NODE_PATH=<carpeta con playwright> node scripts/guardias-django.cjs --solo v42 --config TEXTO_CONCISO=FALSE
node --test scripts/guardias-django-gancho.prueba.cjs                                   # el gancho, también en el CI
```

Tarda unos 6 minutos con `--paralelo 5`. Sale con código 1 mientras haya guardias que no pasan: es un informe, no una
compuerta.

**Decisiones tomadas sin preguntar (bloque 4b):**
1. Una guardia «no aplica» si nunca abre el `v2/index.html` de Diego. Solo desvinculacion, que arma su página con
   `setContent`.
2. Las guardias corren con la CSP puesta, igual que en producción. `--sin-csp` queda solo para diagnóstico; ninguna
   falla por la CSP.
3. Se sembró por guardia solo el número de camas. Traducir cada servidor simulado a filas de Django serían 40
   siembras hechas a mano: lo reemplaza la vuelta espejo, que separa «faltan datos» de «la página se porta distinto».
4. No hay job de CI para el puente entero porque el repo de Diego no está en el CI. Corre solo la prueba del gancho
   (paso en `verificar.yml`).

## Escrituras de la pantalla: pestaña vieja, dos pestañas y solo lectura (arreglos A2, A4 y A5)

Rama `fix/pantalla-escrituras-pid`. Cierra tres hallazgos del inventario de escrituras de la pantalla servida por
Django: acciones de cama sin cruce de paciente (A2), dos pestañas en el mismo equipo (A4, Ingreso m3 de la revisión del
PR #64) y el aviso de solo lectura (A5).

### A2. Pestaña vieja en las acciones de cama

Antes, DAR_ALTA, GUARDAR_IDENTIFICACION, GUARDAR_METAS, CONFIRMAR_DISPOSITIVOS, GUARDAR_HISTORIA_ENTREGA,
DESEGRESAR, LIMPIAR_CAMA, INTERCAMBIAR_CAMAS y MOVER_A_CAMA_VACIA operaban solo por `idCama`. Una pestaña abierta antes
de un alta + ingreso en la misma cama actuaba sobre el paciente NUEVO (p. ej. le daba el alta).

**Regla** (la misma de GUARDAR_EVOLUCION, EVAL_REGISTRAR, EPISODIO_ESCALA, AGREGAR_HITO y ANEXAR_EVENTO): el
paciente sale de la cama leída bajo el candado; si el que manda la pantalla no coincide, VALIDACION «La cama X tiene
ahora otro paciente: recarga la pantalla con 🔄. No se guardó nada.», sin escribir nada y con la fila
`<ACCION>_RECHAZADO` en AUDIT_LOG. La comparación vive en `rce.logica.camas.otro_paciente` y corre dentro del
candado de cada acción. El mensaje no nombra a ningún paciente.

**Qué campo manda la pantalla, por acción:**

| Acción | Campo | Qué paciente es |
|---|---|---|
| DAR_ALTA, GUARDAR_IDENTIFICACION, GUARDAR_METAS, CONFIRMAR_DISPOSITIVOS, GUARDAR_HISTORIA_ENTREGA, LIMPIAR_CAMA, EQUIPO_FILTRO_FECHA | `patientId` | el de `idCama` |
| ANULAR_EVENTO (revisión del PR #75) | `patientId` | el del panel abierto (o el de la grilla); el servidor ubica la evolución por él y la cruza con la cama |
| GSA_PEGAR (revisión del PR #68) | `patientId` | el de `idCama` (la de la tarjeta). GSA_ASIGNAR salió con la bandeja (Diego 7.29) |
| ASIGNAR_STOCK (solo con `delta > 0`) | `patientId` | el de `idCama`. Devolver (`delta < 0`) no lo lleva: sirve para vaciar la cama de un paciente que ya se fue |
| MOVER_A_CAMA_VACIA | `patientId` | el de la cama de **origen**. El destino no lleva paciente: el servidor ya exige, bajo el candado, que siga libre («La cama destino no está libre») |
| INTERCAMBIAR_CAMAS | `patientIdA`, `patientIdB` | el de cada cama; basta uno distinto para rechazar |
| DESEGRESAR | `patientId` | el del **egreso** que se deshace (fila de ARCHIVO_PACIENTES, que Diego ya manda desde Archivados). Distinto: «Ese egreso es de otro paciente». Si la cama ya tiene a otro, sigue el rechazo de Diego |

Fuera de la lista: EQUIPO_CHECK (equipos revisados de la cama en el turno: es de la cama, no del paciente) y
EQUIPO_EN_USO (un ventilador). EQUIPO_FILTRO_FECHA y ASIGNAR_STOCK ya comparaban si venía `patientId` (familia 2g);
ahora la pantalla lo manda.

**Sin `patientId` (decisión tomada sin preguntar):**
- **Desde la pantalla servida por Django** (la petición llega con la cookie de sesión): **se rechaza**, VALIDACION
  «La pantalla no sabe qué paciente tiene esta cama: recarga con 🔄 y vuelve a intentarlo. No se guardó nada.», antes
  de tocar nada (`rce/api/pid_pantalla.py`, llamado desde el despachador con `pantalla=True`). Es lo más conservador:
  si la pantalla no sabe a quién le habla, no se adivina.
- **Por el `token` del cuerpo** (ensayos y paridad, `RCE_API_TOKEN_CUERPO`): opcional, como en Diego. Así
  `scripts/rce-oraculo.cjs comprobar` sigue igual (58 escenarios, 756 pasos, todos «igual»): **ningún escenario de
  la paridad cambió** y no hay diferencia nueva con Diego en lo que la paridad mide.

**El adaptador** (`completar` en `rce/pantalla/adaptador.js`) agrega el campo cuando la pantalla no lo manda. Toma el
paciente que la cama tenía **al abrirse el formulario**: envuelve `egreso` (DAR_ALTA), `identAbrir`, `historiaAbrir`,
`metasAbrir`, `abrirPanel` (CONFIRMAR_DISPOSITIVOS) y `mover` (primer clic = origen, segundo = destino). Si no se abrió
por ahí, usa el de la grilla (`DB`). La grilla de Equipos no trae el paciente, así que EQUIPO_FILTRO_FECHA y
ASIGNAR_STOCK usan `DB`: si está desactualizada, el servidor pide recargar.

**Diferencia con Diego (deliberada):** su pantalla no manda el paciente en estas acciones y su servidor no lo
compara. Para la pantalla de Diego servida por Django no cambia nada visible mientras la grilla esté al día. Un clic en
una pestaña vieja ya no actúa sobre el paciente que llegó después: dice que hay que recargar.

### A4. Dos pestañas en el mismo equipo

La cookie de sesión es una por navegador. Si en la pestaña B entra Y, la pestaña A (que sigue mostrando a X) firmaba
como Y todo lo que guardaba sin `PLAN_FIRMA_KINE`.
- El adaptador manda en cada petición `X-RCE-Persona` con el correo de quien la pestaña cree tener
  (`encodeURIComponent`).
- `rce/api/vistas.py` (`persona_distinta`), con la cookie y la sesión viva, la compara con la de la sesión, sin
  mayúsculas. Distinta → `{ok:false, codigo:'PERSONA_DISTINTA'}` antes de despachar: nada se lee ni se escribe.
- **Sin la cabecera** solo pasan las lecturas (las `LECTURAS` del interruptor de solo lectura); una escritura sin
  ella se rechaza. Las acciones públicas (GET_LOGIN_INFO) no la miran.
- La pantalla, ante PERSONA_DISTINTA, abre el ingreso: «Otra persona entró en este equipo… ingresa tu PIN para seguir
  aquí». Si vuelve a entrar X, la acción se reintenta y sale a su nombre (comprobado en el e2e con la auditoría). Si
  entra otra persona, la página se recarga, como en el cierre por inactividad.
- El mensaje no nombra a ninguna de las dos personas.

### A5. Aviso de solo lectura

Con `RCE_SOLO_LECTURA` encendido, `CFG.soloLectura` llega a la pantalla y el adaptador pone un aviso amarillo fijo
arriba (`#rceSoloLectura`, `role="status"`). Ante el error `SOLO_LECTURA` (también si el interruptor se encendió con la
página ya abierta), muestra el aviso y lanza un mensaje fijo y claro en vez del texto genérico. Diego lo muestra en
su `toast` («⚠️ No se pudieron guardar las metas: El RCE está en modo solo lectura…»). Ambos textos son constantes del
adaptador y van por `textContent`; no llevan datos.

### Pruebas

- `rce/api/pruebas/test_pestana_vieja.py` (50 pruebas), para cada acción: paciente igual → pasa; distinto (cada
  campo por separado) → VALIDACION sin cambiar CAMAS_ESTADO, ARCHIVO_PACIENTES, EVOLUCIONES, EVOLUCIONES_ARCHIVO,
  TIMELINE ni stock, con fila `_RECHAZADO`; sin paciente por el token del cuerpo → pasa como Diego; sin paciente desde
  la pantalla → rechazo sin escribir. Además DESEGRESAR, MOVER_A_CAMA_VACIA con el destino ocupado, devolver stock sin
  paciente, EQUIPO_CHECK sin paciente, y `X-RCE-Persona` (distinta, ausente, mayúsculas y codificada, pública).
- `e2e/rce-pantalla.cjs`, con las funciones reales de Diego:
  - pestaña vieja: `egreso` + `_ejecutarEgreso` y `metasAbrir` + `metasGuardar` después de que la cama 1 cambió de
    paciente; la cama sigue con el paciente nuevo, sin metas y sin egreso;
  - dos pestañas en el mismo contexto: en la B entra otra kine; la A pide el PIN, no escribe y, al volver a entrar,
    reintenta a su nombre;
  - solo lectura: un segundo servidor con `RCE_SOLO_LECTURA=true` sobre las mismas bases muestra el aviso y el
    mensaje, sin escribir; con el interruptor apagado no hay aviso.

### Arreglos de la revisión independiente del PR #68

- **M1 (gases):** GSA_PEGAR (laboratorio pegado en la tarjeta) y GSA_ASIGNAR (bandeja de gases sin emparejar) entran en
  `pid_pantalla.CAMPOS`: desde la pantalla exigen el paciente y `gases._cama_con_paciente` ya lo compara. El adaptador
  lo toma al abrir el pegado (`labPegarAbrir`) o al apretar «Asignar» (`gsaBandejaAsignar`, cama elegida). Antes, una
  pestaña vieja registraba el gas en el paciente nuevo. Pruebas: los dos casos en `test_pestana_vieja.py` y el e2e.
- **M2 (cama ocupada sin PATIENT_ID):** desde la pantalla quedaba inoperable para siempre (recargar no lo arreglaba).
  Salida elegida: el adaptador nombra esa cama con el marcador `sin-pid:<idCama>`. El servidor
  (`camas.pid_coincide`) lo acepta solo si ESA cama sigue ocupada sin PATIENT_ID bajo el candado. No calza con un
  paciente real ni con otra cama, y si la cama recibe un PATIENT_ID entre tanto, se rechaza. Un gas sigue exigiendo un
  paciente real. DESEGRESAR de un egreso sin paciente usa `sin-pid:<cama de origen>` y vale solo si la fila de archivo
  tampoco lo tiene. Las acciones que ya comparaban antes (GUARDAR_EVOLUCION, escalas, anexos) no reciben el marcador.
- **M3 (el paciente que se VIO, no el de DB al enviar):** EQUIPO_FILTRO_FECHA lo toma al abrir `eqFechaMenu`;
  ASIGNAR_STOCK, al abrir `eqElegir` o `stkAbrirCama`. Lo demás, como LIMPIAR_CAMA o el arrastre del tablero, usa la
  foto de la grilla en su último pintado (envuelve `renderGrid` y `_eqRender`); solo sin foto usa `DB`. Si `envolver`
  no encuentra una función de Diego (o `MOVECAMA`), lo anota en `window.__rceSinEnvolver` y avisa con `console.warn`.
  Lo detectan `test_el_adaptador_envuelve_funciones_que_existen_en_la_copia_de_diego` (se salta en el CI, que no tiene
  la copia de Diego) y el e2e. El e2e también cambia `DB` sin volver a pintar entre ver y enviar.
- **M4 (`RCE_API_TOKEN_CUERPO`):** **debe quedar apagado en producción** (es el valor por defecto). Encendido, una
  sesión del celular por el `token` del cuerpo pierde estas guardas: el paciente vuelve a ser opcional y no hay
  `X-RCE-Persona`. No da más permisos que los que ya tiene ese kine. Solo lo encienden las pruebas y la paridad.
- **M5:** Diego sí manda `patientId` en DESEGRESAR desde Archivados (`~/Developer/RCE-KINE/v2/index.html:17694`,
  `patientId:a.patientId`, de GET_ARCHIVADOS). El aviso de solo lectura dejó de ser `fixed`: va en el flujo, como
  primer hijo del `body`, y empuja la barra de Diego en vez de taparla (comprobado en el e2e). Además el botón
  «Cambiar de persona» dice «🔒 Solo lectura».

### Decisiones tomadas sin preguntar

1. Sin paciente desde la pantalla → rechazo (no se adivina con la cama). Por el token del cuerpo sigue opcional para no
   romper la paridad.
2. DESEGRESAR: el paciente es el del egreso, no el de la cama (que está libre).
3. MOVER_A_CAMA_VACIA: solo el paciente de origen; el destino «libre» ya lo comprueba el servidor bajo el candado.
4. EQUIPO_CHECK y EQUIPO_EN_USO no llevan paciente; ASIGNAR_STOCK solo al asignar.
5. `X-RCE-Persona` también corta las lecturas cuando viene y no coincide (la pestaña muestra a otra persona). Sin la
   cabecera solo pasan lecturas: así un cliente viejo sigue leyendo pero no escribe.
6. GUARDAR_EVOLUCION, EVAL_REGISTRAR, EPISODIO_ESCALA y ANEXAR_EVENTO siguen con el paciente opcional (el adaptador ya
   lo manda; GUARDAR_EVOLUCION de un ingreso no lo lleva). Exigirlo desde la pantalla queda para decidir.

## Diferencias deliberadas con Logica.gs
1. **Paciente desconocido:** un registro bien formado cuyo `pid` no está en el censo se acepta con `revisar = true` (Logica.gs lo rechaza con `PACIENTE`). **De quién es un control (R5, Tarea 6 del plan TENS en RCE):** `revisar` lo decide `sincronizar.a_revisar` con las estadías por cama (`censo.ocupante`): si a esa hora la cama era de ese `pid`, queda con él; si era de otro, a revisar (pantalla vieja); si estaba vacía, el `pid` ocupa cama en la unidad y tiene una estadía en **esa** cama que empieza después de la hora y a lo más `sincronizar.VENTANA_TRASLADO` (30 min) después, y la hora no es anterior a su ingreso, queda con él (un traslado anotado en la cama nueva antes de que el censo lo viera, con la cama donde se anotó); una cama que nunca fue suya o la cama vieja después de que salió de ella quedan a revisar (revisión de la Etapa 2, I1); si no, a revisar. **Corregir o anular** (`correccion_de_lo_suyo`, revisión de la Etapa 3): si el original ya estaba confirmado como de ese mismo `pid`, el reemplazo queda con él cuando a la hora que trae el paciente estaba en la unidad, en cualquiera de sus camas. Un egresado anotado después de la última vez que el censo lo vio queda a revisar. La hora es la del teléfono solo si no pasa de `minutosReloj` hacia el futuro ni de `horasAtras` hacia atrás; si no, a revisar. **Frescura (revisión I2):** un control con hora posterior al último refresco exitoso del censo (`CENSO_EN`) más `sincronizar.MARGEN_CENSO` (5 min) queda a revisar: con el cron caído o el censo rechazado nadie respalda quién estaba en la cama. Cuando aparece por primera vez un `pid` cuyo ingreso es anterior a la salida del ocupante previo de esa cama, la estadía del anterior se cierra en ese ingreso (si es posterior a su inicio) y la nueva empieza en el ingreso: el hueco entre el ingreso en el RCE y el refresco que lo vio es del nuevo, como dice el RCE (antes se corría el inicio del nuevo y el hueco quedaba del anterior). Si el ingreso es anterior incluso al inicio del anterior, la nueva empieza cuando el anterior sale. **Censo (revisiones I3 y M3):** con `origenCenso=RCE`, una cama ocupada sin ingreso legible no rechaza el censo: el paciente conserva el ingreso que ya tenía la copia o, si es nuevo, toma `ahora` y queda `censo_ingreso_faltante` con la cama (sin pid ni nombre). `refrescar` rechaza también dos pids en la misma cama (`FORMATO_CENSO`), con cualquier origen. El aviso `censo_rechazado` dice la cama cuando se puede leer (si no, la fila). La foto de CAMAS_ESTADO se lee ya dentro del candado de TENS (revisión M2). Un registro a revisar no suma ni se dibuja en la curva (servidor y teléfono), aunque sigue en la lista; se descarta después de la vigencia, así que una corrección o anulación a revisar igual reemplaza a su original.
2. **Dos horas por registro:** `recibido_en` (primera recepción, viaja en `recibidoEn`) y `cursor_en` (cuándo lo guardó este servidor; ordena la bajada y sale en `hasta`). En esta etapa valen lo mismo.
3. **PIN:** se guarda con `make_password(pin + PIMIENTA)` de Django, no con sha256 y sal.
4. **Archivo:** el registro lleva `archivado_en` en vez de una hoja aparte; un archivado no cuenta en vigencia, sumas ni novedades, y reenviar su `id` responde «aceptado» sin duplicar.
5. **Hora sin zona:** `horaControl` (o `ingreso` del censo) sin `Z` ni desfase se rechaza por formato (`Date.parse` la tomaría como hora local del servidor).
6. **Límite de intentos** (etapa 2, `tens/servicio/limite.py`): con origen (la vista lo pasa siempre; `origen_de` lee `REMOTE_ADDR` o el último valor de `KAPTUS_IP_CABECERA`), toda petición cuenta para `p:o:<origen>` (600 por minuto) y las respuestas `PIN`, `CODIGO` y `SIN_ACTIVAR` de `entrar`/`activar` para `f:o:<origen>` (20 en 15 min) y `f:c:#<sha256 del correo normalizado>` (10 en 15 min; el correo nunca queda en claro en `Intento`). Pasado un límite se responde `OCUPADO_REINTENTAR` sin revisar llave, PIN ni código (no suma a los fallos de la persona) y se audita `limite` (a lo más una vez por minuto por motivo y origen, deduplicado con una fila `a:<motivo>|<origen>` en `Intento`; `quien` solo si el correo es de la dotación). Las filas (`Intento`) viven en la base, se escriben bajo el candado y se borran a las 24 h. `procesar(cuerpo, ahora)` sin origen no cuenta nada (paridad). **El límite es blando:** revisar y contar el fallo van en transacciones distintas, así que con peticiones concurrentes desde el mismo origen o correo se pueden colar unos pocos intentos de más (acotados por los procesos de Passenger), y si la base está ocupada al contar un fallo, ese fallo no se cuenta. La guardia dura sigue siendo el bloqueo de la persona a los 5 PIN errados. Logica.gs no tiene límite.
7. **Salud ampliada** (etapa 2, Tarea 6): `GET /salud` responde `{ok, base, version, censoEn, respaldoEn, respaldo, servidorEn}` y `503` si la base no contesta. No es parte del contrato de la app; lo usa el vigía (Tarea 8). Nunca trae pacientes, conteos ni nombres.
8. **Roles en el servidor** (etapa 2, Tarea 4): `Persona.rol` solo admite `TENS` o `COORDINACION`; ambos anotan desde el teléfono, como hoy. Administrar se hace **solo** en `/coordinacion/`, con una cuenta de Django que tenga el permiso `tens.administrar` y el segundo factor verificado. El menú de la planilla no existe para este servidor.
9. **Semilla TOTP en claro en la base** (etapa 2, Tarea 4; **aceptada por Manuel el 9-dic-2026**): la clave del segundo factor de cada cuenta de coordinación queda en claro en `otp_totp_totpdevice.key`, como la diseña django-otp (la necesita para verificar el código). Se acepta porque la base vive solo en el servidor, con el `.env` en permisos 600, y el respaldo sale cifrado con `age` (Tarea 7). No hay otra copia: el QR y la clave manual se muestran una sola vez (terminal del comando o página de invitación, con `no-store`).
10. **Otra pérdida con detalle (R6, Tarea 8 del plan TENS en RCE; `tens/logica/registro.py`, migración 0008):** una pérdida `OTRA` que no es anulación exige `detalle` (qué fue) y `ml`; sin uno de los dos, o si además trae `noMedida`, `FORMATO` (Logica.gs la acepta sin detalle y con `noMedida`). Por eso una pantalla de `/app/tens/` anterior a la Etapa 3, que no pide el detalle, no puede anotar «Otra» contra este servidor: primero se instala el servidor y enseguida la pantalla; las demás clases (`DIURESIS`, `VOMITO`, `DEPOSICION`, `DRENAJE`, `SNG`) siguen igual. `detalle` se recorta a 40 unidades UTF-16; vacío o de puros espacios cuenta como ausente; con otra clase o en una temperatura, `FORMATO`; si parece un RUT (`pertenencias.parece_rut`, mirado en el texto completo y en el recortado), `FORMATO`. Anular una `OTRA` antigua sin detalle ni `ml` se acepta. El detalle baja a los teléfonos en cada registro (`null` si falta) y no se escribe en la bitácora. El comparador de paridad toma `detalle: null` como clave ausente; un detalle con valor sí sale como diferencia.
11. **Entrada antigua cerrada con el censo real (P02 del PRD TENS en RCE; `tens/servicio/procesar.py`):** con `origenCenso=RCE`, `/` y `/exec` responden `LLAVE` a todos, aunque la llave y la sesión sean buenas: ahí bastaba una llave común para ver camas reales. Los TENS entran por `/app/` (`/movil/exec`, `tensSincronizar`). Con el censo de ensayo sigue igual, para la paridad y las pruebas.

Además, todo cuerpo que no sea un objeto JSON (texto que no es JSON, JSON escalar, arreglo, `null`, vacío, anidado sin fin o de más de 5 000 000 de unidades UTF-16) responde `200 {ok:false, error:"FORMATO"}`. Lo que hacen los otros dos, caso por caso (leído en `Codigo.gs` `doPost` y `scripts/tens-servidor-ensayo.cjs`):

| Cuerpo | `doPost` (Apps Script) | Servidor Node de ensayo | Django |
|---|---|---|---|
| texto que no es JSON | `FORMATO` | `FORMATO` | `FORMATO` |
| vacío | `FORMATO` (`JSON.parse("")` lanza) | `LLAVE` (lo toma por `{}`) | `FORMATO` |
| `null` | `LLAVE` | `FORMATO` | `FORMATO` |
| arreglo | `LLAVE` | `LLAVE` | `FORMATO` |
| JSON escalar (`"x"`, `5`, `true`) | `LLAVE` (`tensLlaveValida` exige objeto) | `FORMATO` (`typeof` no es `"object"`) | `FORMATO` |
| anidado sin fin (`[[[…]]]`, `{"a":{"a":…}}`) | `LLAVE` (se espera: V8 lo lee sin desbordar; no probado en Apps Script) | `LLAVE` (Node 24 lo lee: probado con 2 000 000 de niveles) | `FORMATO` (Python no lo lee: `RecursionError`) |
| más de 5 MB | sin tope: se procesa (objeto sin llave: `LLAVE`) | corta la conexión sin responder | `FORMATO` |


## Discrepancias plan vs Logica.gs
- Tarea 2: `normalizar(b)` mantiene la firma del plan (Logica.gs no le pasa la config). Igual que Logica.gs, **no** pone tope a `ml` ni a `tempC` (eso es «confirmar» en la app) y **recorta** `noMedida`/`obs`/`motivo` a 60/140/140 unidades UTF-16 en vez de rechazarlos.
- Tarea 2: `paciente_desde_fila` devuelve siempre `ocupando: True`, como Logica.gs (el núcleo TS respeta `ocupando: false`).
- Tarea 2 (ronda 1): `leer_iso` acepta solo `YYYY-MM-DDTHH:MM[:SS[.fracción]](Z|±HH:MM)`; recorte y largos replican JS (`recortar_js`, `largo_utf16`). Un par sustituto partido por el recorte a 60/140 unidades se descarta entero (JS dejaría una mitad suelta), así que el texto puede quedar 1 unidad más corto que el tope. Un sustituto que ya venía suelto en la entrada se conserva al recortar (`formato.cortar_utf16`, el único ayudante de corte, también para `equipo` y `rechazados[].id`) y `sincronizar` rechaza ese registro con `FORMATO` sin tocar el resto del lote (revisión final: antes un texto largo con sustituto suelto lanzaba `UnicodeEncodeError` y todo el lote salía `INTERNO`).
- Tarea 2 (ronda 2): un `tempC` que tras `Math.round(x*10)/10` sería Infinity (p. ej. 1e308) Logica.gs lo guardaría como Infinity (JSON lo vuelve null); el servidor lo **rechaza** (`normalizar` -> None). Un entero que `float()` no puede convertir o que da Infinity no cuenta como número (como en JS).
- Tarea 3: `CensoEnsayo` lleva `edad` (como la fuente ficticia `CENSO_ENSAYO` de Logica.gs); `Paciente` no (solo `rango_edad`). Un texto vacío de registro/paciente sale `null` en el JSON, como una celda vacía de la hoja. `config.leer` interpreta los números como `Number()` de JS (decimal, exponente, `0x`/`0o`/`0b`; rechaza `nan`, `inf`, `1_000`) y `escritura` falsa con `false|no|0` sin importar mayúsculas. `poner_prop` guarda `str(valor)` (Python da `True`, JS `true`: hoy solo se guardan textos).
- Tarea 4: los casos del bloque «entrar y activar» que en `logica.test.ts` comprueban la sesión con `sincronizar` aquí usan `acceso.sesion_vigente` (lo primero que hace `tensSincronizar`); la Tarea 6 suma `sincronizar` al despacho de la fixture `pedir`. Diferencias de borde, sin cambio de contrato: un `pin` con un sustituto UTF-16 suelto cuenta como PIN errado (JS lo hashearía con U+FFFD); un correo con NUL o sustituto suelto no encuentra a nadie (→ `PIN`/`CODIGO`); `equipo` se corta a 60 unidades UTF-16 sin dejar medio par y sin NUL. `codigo_activacion` también corre bajo el candado (Codigo.gs no lo toma para el código; sí para desbloquear/desactivar). El hash del PIN (lento a propósito) se calcula fuera del candado y se vuelve a comprobar dentro solo si el hash guardado cambió entre medio. `reloj.fijar` ignora un texto que no es fecha con zona y devuelve `False`, como `POST /_ensayo/reloj` del servidor de ensayo.
- Tarea 5: `refrescar` rechaza todo (`FORMATO_CENSO`, auditando `censo_rechazado` con la cama, o el número de fila si la cama no se lee) si el origen no es lista, trae una fila mala o repite un `pid` o una cama; no toca la copia ni `CENSO_EN`. Un paciente que reaparece vuelve a `ocupando` con `visto_en` nuevo. `archivar` (diferencia 4) marca `archivado_en` solo en registros aún no archivados, con la condición `visto_en < ahora − 7 días` (como `Date.parse(vistoEn) < limite`); `visibles` usa `visto_en >= ahora − 7 días`. Ambos usan el candado de `acceso` (`acceso.bajo_candado`, que traduce base ocupada en `OCUPADO_REINTENTAR`). La auditoría `censo_rechazado` también se escribe bajo el candado (revisión final; como Codigo.gs, que envuelve todo `tensRefrescarCenso` en `tensConCandado`): con la base ocupada el rechazo responde `OCUPADO_REINTENTAR` en vez de caer. La fixture `censo_de_seis` ahora llama a `censo.refrescar` en vez de crear `Paciente` a mano.
- Tarea 6: `sincronizar` sigue a `tensSincronizar` con las diferencias 1, 2, 4 y 5. Diferencias de borde, sin cambio de contrato: (a) un `cama` con valor absoluto ≥ 2**63 o un `ml` mayor que 2**31 − 1 (tope fijo del contrato, `sincronizar.MAX_ML`, el mismo en SQLite y PostgreSQL; revisión final), que Logica.gs aceptaría, se rechazan con `FORMATO`; lo mismo un `id`, `pid`, `corrige`, `detalle`, `noMedida`, `obs` o `motivo` con NUL o un sustituto UTF-16 suelto. (b) `desde` se compara como fecha (`leer_iso`), no como texto; un `desde` que no es texto con zona se trata como vacío, y uno válido sin novedades vuelve tal cual en `hasta`. (c) El orden de novedades `(cursor_en, id)` usa el orden binario de la base para `id` (JS compara unidades UTF-16: difiere solo entre caracteres fuera del plano básico y U+E000–U+FFFF). (d) `rechazados[].id` imita `String(b.id).slice(0, 64)` (null → "null", true → "true", objeto → "[object Object]") sin dejar medio par sustituto. (e) Corregir un registro archivado responde `CORRIGE`, como en Logica.gs (allí el archivado ya no está en REGISTROS). (f) Todo `sincronizar` (también la lectura) corre bajo el candado; en SQLite las transacciones son `IMMEDIATE` (`OPTIONS.transaction_mode`, `timeout` 10 s), porque SQLite ignora `select_for_update` y en modo diferido el candado no serializa (comprobado con dos hilos sobre una base en archivo: sin IMMEDIATE se intercalan). `acceso._bajo_candado` pasó a `acceso.bajo_candado`, `_ms` a `a_ms` y (revisión final) `acceso._cabe_en_la_base` a `formato.cabe_en_la_base`. (g) La auditoría de `corregir`/`anular` usa `en = ahora` (como `recibido` en Logica.gs), no el cursor. (h) Con sincronizar conectado al despacho, el cuerpo de `test_acceso.py` con `accion: "sincronizar"` y `sesion` no texto responde `SESION`, como Logica.gs.
- Tarea 7: `procesar(cuerpo, ahora)` (`tens/servicio/procesar.py`) porta `tensProcesar` y reemplaza el despacho de la fixture `pedir`; un cuerpo que no es dict allí da `LLAVE`, y el `FORMATO` lo decide la vista. **Diferencia con `doPost`/servidor de ensayo:** un cuerpo que es JSON pero no un objeto (arreglo, `null`, texto suelto), vacío, anidado sin fin o de más de 5 000 000 de unidades UTF-16 responde `FORMATO` (Foco 3 del plan); `doPost` y `scripts/tens-servidor-ensayo.cjs` no coinciden entre sí ni con Django: ver la tabla por caso en «Diferencias deliberadas» arriba. La app nunca manda esos cuerpos (siempre un objeto con `llave`), así que no cambia nada para ella. La llave se revisa dentro de `procesar` (bajo el mismo despacho, no antes de tomar el candado: `llave_valida` no toca la base). `DATA_UPLOAD_MAX_MEMORY_SIZE = 20_000_000` en settings (el tope de 2,5 MB de Django habría respondido 400 antes de llegar a la vista). Un método distinto de POST/OPTIONS responde 405 (Apps Script solo atiende `doGet`/`doPost`). Sin `Origin` permitido no se envía `Access-Control-Allow-Origin`; el comodín `["*"]` devuelve `*`. Comandos: `tens_codigo` imprime solo el código; los que fallan lanzan `CommandError` con mensaje fijo, sin el correo.
- Tarea 8: (a) **Defecto hallado por la paridad y corregido:** con dos pacientes en la misma cama (una cama que se libera y se vuelve a ocupar) `visibles` no ordenaba como Logica.gs, que hace un sort estable sobre la hoja CENSO (primero las filas del último origen en su orden, después los que ya no aparecen en su orden anterior). `Paciente` lleva ahora `orden` (migración 0003) y `visibles` ordena por `(cama, orden)`; prueba `test_misma_cama_ordena_como_la_hoja_censo`. (b) Rutas `/_ensayo/*`: el servidor de Node guarda el origen tal cual aunque traiga filas malas; aquí `CensoEnsayo` tiene tipos, así que un origen con forma inesperada responde igual (`FORMATO_CENSO`) pero **no** reemplaza el origen, y una fila con `rangoEdad` sin `edad` se guarda sin edad. (c) `POST /_ensayo/reloj` exige hora con zona (como `reloj.fijar`); Node acepta lo que `Date.parse` lea. (d) `GET /_ensayo/registros` ordena por `(cursor_en, id)`; Node, por orden de llegada (difiere solo dentro de un mismo lote con ids desordenados). (e) El refresco de un minuto ocurre al atender `POST /` o `/exec` si pasaron más de 60 s reales desde el último (Node usa `setInterval`). (f) `KAPTUS_ENSAYO` vale `False` por defecto (también con `DEBUG=true`): las rutas `/_ensayo/*` y los orígenes `"*"` por defecto existen solo con `KAPTUS_ENSAYO=1` (revisión, ronda 1); en pruebas la fixture `ensayo` lo enciende. (g) El comparador compara con las claves en orden alfabético (el orden de claves del JSON no es parte del contrato) y fija el mismo reloj en ambos antes de cada paso (base del escenario + 1 s por paso). Los escenarios no incluyen cuerpos rotos (Django siempre `FORMATO`; Node y `doPost` según el caso, ver la tabla de «Diferencias deliberadas») ni los casos borde de arriba.
- **Pertenencias** (R27–R35; `tens/logica/pertenencias.py`, `tens/servicio/pertenencias.py`, modelo `Pertenencia`, migración 0006). `sincronizar` las recibe solo si el cuerpo trae `pertenencias` como lista (aunque vacía), después de los registros, bajo el mismo candado y en la misma transacción (si la base está ocupada no queda ni el registro ni la pertenencia: `OCUPADO_REINTENTAR`); `SOLO_LECTURA` también si llegan pertenencias con la escritura apagada. Rechazos y su orden, idempotencia por `id`, límites (texto 2000 y recibe 40 en unidades UTF-16, 60 líneas), `autor` (nombre de la persona o su correo), auditoría `pertenencias_version`/`pertenencias_entrega` con detalle `"<pid> v<n>"` y `quien` = correo, como `tensPertenenciasRecibir`. **Privacidad:** el texto libre (lista, `recibe`, `a` de cada ítem) se rechaza con `RUT` exactamente con la regla de `tensPareceRut`, ni más ni menos (no se buscan nombres ni otros datos); la respuesta a los teléfonos (`filas`) nunca lleva `correo`, que sí se guarda (normalizado) en la tabla. Las regex son las de Logica.gs con `\d` = `[0-9]` y `\s` = el conjunto de ECMAScript (`formato._ESPACIOS_JS`; el `\s` de Python incluye U+001C–U+001F y U+0085 y no U+FEFF), comprobadas contra salidas de Logica.gs sacadas con Node (`REFERENCIA_LOGICA_GS` en `test_pertenencias.py`). Diferencias de borde, sin cambio de contrato: (a) `escritoEn` se lee con `leer_iso` (ISO con `Z` o desfase, como la diferencia 5): lo que `Date.parse` aceptaría en otra forma (solo fecha, sin zona, texto tipo RFC 2822, año de 6 cifras o 0000) es `FORMATO`; las cifras bajo el milisegundo se truncan como en V8 y se guarda `toISOString()` (UTC con ms). (b) Un texto, `recibe` o `a` con NUL o un sustituto UTF-16 suelto, que Logica.gs guardaría, es `FORMATO`; se revisa al final, así que solo cambia filas que Logica.gs habría aceptado. El `id` sigue la regla de los registros (diferencia de borde (a) y (d) de la Tarea 6). (c) `autor` se corta a 60 unidades UTF-16 sin dejar medio par. (d) En Logica.gs `ids` y `porPid` son objetos JS: un `id` que coincide con una propiedad de `Object.prototype` (`constructor`, `toString`, `__proto__`…) respondería «aceptado» sin guardarse; aquí son un `set`/`dict` y esa fila se procesa como cualquier otra (la app genera ids que nunca chocan con esos nombres). (e) `filas` se ordena por `pid` con el `<` de JS (unidades UTF-16, no puntos de código) y luego por `version`. (f) La tabla agrega `orden` (posición en la hoja, asignada bajo el candado; ordena `servicio.pertenencias.todas()`, que da las 15 columnas de la hoja con correo para `GET /_ensayo/pertenencias`) y la restricción única `(pid, version)`, que bajo el candado nunca se viola. `previo` vacío se guarda `NULL` (la hoja, celda vacía); sale `null` igual. (g) Solo se leen de la base las filas de los `pid` que vienen en el lote y están en el censo (Logica.gs lee la hoja entera: el resultado es el mismo). (h) Fecha imposible en `escritoEn`: V8 (`Date.parse`, Node 24) acepta `"2026-02-30T10:00:00.000Z"` y la corre al `2026-03-02T10:00:00.000Z` (el 31 de febrero al 3 de marzo, el 31 de abril al 1 de mayo; el día 32 sí es `NaN`), así que Logica.gs la guardaría corrida; aquí `leer_iso` no la lee y es `FORMATO` (prueba en `test_forma_mala_formato`). La app manda `toISOString()` de un `Date` real, que nunca da una fecha así. No está en el escenario de paridad (sería una diferencia declarada más, sin valor para el contrato). **Archivo, limpieza y respaldo:** como Logica.gs, `archivar` y la limpieza no tocan `Pertenencia` (nada se archiva ni se borra; las de pacientes que ya no se ven quedan en la tabla y no salen en `filas`). El respaldo vuelca la base entera y su huella recorre todos los modelos de `tens`, así que `tens_pertenencia` entra sola (con conteo y sha256 de sus pk, que son ids de teléfono, no datos del paciente); `test_respaldo.TABLAS` la suma. En MariaDB la 0006 convierte `tens_pertenencia` a `utf8mb4_nopad_bin` (como la 0005 con `tens_intento`); las pruebas `solo_mariadb` de pertenencias corren en CI.
