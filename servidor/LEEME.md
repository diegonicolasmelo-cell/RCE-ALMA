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

## Respaldo diario (etapa 2, Tarea 7)

`manage.py kaptus_respaldo` (cron 03:45, `despliegue/crontab.txt`) vuelca la base (`mariadb-dump
--defaults-extra-file=~/.my.cnf --single-transaction`; con SQLite, `iterdump`), exige la marca final del volcado,
lo comprime, lo cifra con `age -R` (solo llave pública en el servidor) y lo sube con `rclone` a
`KAPTUS_RESPALDO_REMOTO` como `diarios/AAAA-MM-DD.sql.gz.age` (y a `mensuales/AAAA-MM` el día 1 o si falta el del
mes), con su `.huella.json` sin cifrar (conteos y sha256 de pk). Verifica el tamaño subido, rota (30 diarios, 12
mensuales) y recién ahí escribe `RESPALDO_EN` (lo muestra `/salud`). Cualquier falla sale con código ≠ 0 y stderr
al correo del cron, sin subir ni rotar. `--solo-local` cifra a `~/kaptus-data/predeploy/` (respaldo previo al
despliegue). `manage.py kaptus_huella` imprime la huella de la base en JSON. El ensayo de restauración está en
`despliegue/RESTAURAR.md`.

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

Se publica en `https://kaptus.ficli.nexsecure.cl` (hosting `ficli-hosting`: CloudLinux 9, LiteSpeed y el selector
de Python con Passenger, MariaDB 11.4). El paso a paso, con cada comando y su salida esperada, está en
[`despliegue/GUION.md`](despliegue/GUION.md). Solo se despliega lo mergeado en `main`, con respaldo previo.

| Qué | Dónde |
|---|---|
| Código (raíz de la app del selector) | `~/kaptus-app`; `VERSION` trae el commit corto que muestra `/salud` |
| Secretos y ajustes | `~/kaptus-app/.env` (600, lo carga Manuel; ninguna variable en el panel del selector) |
| Python | virtualenv del selector `~/virtualenv/kaptus-app/3.12` |
| Base | MariaDB `ficli_kaptus` por socket local; credencial del respaldo en `~/.my.cnf` (600) |
| Datos, log del cron y temporales | `~/kaptus-data` (`cron.log`, `tmp/`, `paquetes/`) |
| Respaldos previos al despliegue | `~/kaptus-data/predeploy/` (base cifrada y `codigo-<fecha>.tar.gz`) |
| Llave pública de age y `rclone.conf` | `~/kaptus-respaldo/` |
| Tareas programadas | `despliegue/crontab.txt`, agregado al crontab sin tocar las líneas de Kaironda |
| Vigía de caídas | Apps Script vinculado a una planilla de Manuel (`backend/kaptus-vigia/`) |

```bash
bash servidor/despliegue/empaquetar.sh <commit> [carpeta]   # kaptus-<commit>.tar.gz + .sha256 (en el Mac)
cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.12/bin/python manage.py migrate --noinput   # en el servidor
cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.12/bin/python manage.py check --deploy
touch ~/kaptus-app/tmp/restart.txt                          # reinicia la app de Passenger
curl -sS https://kaptus.ficli.nexsecure.cl/salud            # version = commit desplegado
```

`empaquetar.sh` toma `servidor/` del commit con `git archive` (solo archivos versionados) y agrega
`servidor/VERSION`; falla si el commit no existe o si el paquete trae `.env`, `*.sqlite3`, `.venv` o
`__pycache__`. En el servidor se extrae con `--strip-components=1`. La prueba es `tens/pruebas/test_empaquetar.py`.

**Variables nuevas de la etapa 2** (todas en `.env.example`): `KAPTUS_IP_CABECERA` y `KAPTUS_HTTPS_CABECERA`
(empiezan vacías y se fijan con las comprobaciones de `GUION.md`), `KAPTUS_URL_PUBLICA`
(`https://kaptus.ficli.nexsecure.cl`) y las `KAPTUS_RESPALDO_*` (sección «Respaldo diario»). En producción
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
`servidor/paridad/escenarios/*.json`. Resultado esperado: 5/5 IGUAL y 1 diferencia declarada.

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

### Formato de la exportación (`rce-exportacion/1`)

Una carpeta con `manifiesto.json` (`formato`, `generado_en`, `origen`, `hojas: {HOJA: {archivo, filas}}`), un
`HOJA.json` por hoja (`{"hoja": …, "valores": [[…], …]}`) y, opcional, `PROPIEDADES.json`. `valores` es lo que
entrega la API de Google Sheets (`values.get` con `UNFORMATTED_VALUE`): todas las filas con las de encabezado,
celdas de texto, número o booleano, filas recortadas a la derecha. Las columnas se ubican por el nombre del
encabezado. El lector con la cuenta de servicio de Google llega en la etapa 3.

### Decisiones tomadas sin preguntar (pendientes de Manuel y Diego)

1. D1 a D4 del diseño no están aprobadas: se aplicó «si se rechaza» (copias del nombre cifradas en cada tabla,
   396 columnas reales en evoluciones, viva y archivo en dos tablas, sin restricción de unicidad).
2. Indicadores y REM no se comparan en esta etapa.
3. La conversión es estricta: nada se normaliza al trasladar; lo raro queda en `x_crudo` y se cuenta.
4. `uuid` y `email` se guardan como texto (hay episodios provisorios `rce-<pid>`).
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

- Crear en el panel las bases `ficli_rce` y `ficli_rce_ensayo`, y cargar `DATABASE_RCE_URL`,
  `DATABASE_RCE_ENSAYO_URL`, `RCE_LLAVE_IDENTIDAD` y `RCE_LLAVE_HUELLA_RUT` (las carga Manuel).
- Tres ensayos limpios sobre copias reales, en el servidor, en días distintos.
- Mirar cuántas celdas caen en `x_crudo` y decidir con Diego qué se normaliza; confirmar los formatos reales
  de fecha y hora.
- Revisar `TURNOS`, `IMPORTAR` y las «Histórico <año>»; vaciar `MOVIL_PENDIENTES_RCE`.
- Comparar indicadores y REM contra el simulador de Diego.

## Puerta del celular de kinesiología (`movil/`)

Mudanza etapa 4, bloque 1 (tareas 1.2 y 1.3; las 1.4 y 1.5 la completan). `GET|POST /movil/exec` atiende el contrato
de `v2/svc_movil.gs` + `webapp.gs` de Diego (inventario: `docs/superpowers/specs/2026-12-10-inventario-acciones-rce/A-celular.md`)
sobre la base clínica: `login`, `definirPin`, `sincronizar` (hojas `MOVIL_EPISODIOS/CONTROLES/EVENTOS/APK`),
lectura incremental (`?token&desde`), dotación (`?recurso=dotacion`), canal de identidad con la llave de estación
(`guardarReferencia`, `purgarReferencia`, `?recurso=referencia`) y el lado `svc_movil` de las acciones que pasan al
RCE (`historias`, `inventario`, `ubicarEquipos`, `ingresoRce`, `egresoRce`, `altaEquipo`, `fichaEquipo`, `misCamas`,
`guardarHistoria`). El lado del RCE (`movil/enlace.py`, porte de `svc_kaptus.gs`) todavía responde «enlace apagado».
Sin el alias `rce` (producción de hoy, sin `DATABASE_RCE_URL`) responde `SIN_BASE_CLINICA` y nada más.

- Lógica reutilizable en `rce/logica/`: `repo` (filas en celdas de la planilla, con la conversión del traslado),
  `fechas` (porte de `infra_fechas.gs`), `config` (CONFIG con los valores de `_sembrar`; propiedades protegidas),
  `candado`, `auditoria` (`AUDIT_LOG`), `ids` (azar inyectable) y `js` (`String`, `parseInt`, `JSON.stringify` de JS).
- Variables nuevas: `MOVIL_LLAVE_HASH`, `MOVIL_LLAVE_ESTACION_HASH`, `MOVIL_PIMIENTA`, `MOVIL_EXIGIR_SESION`.
- Pruebas: `movil/pruebas/` y `rce/pruebas/test_logica_*.py`.

### Registro de accesos (diseño 6.3)
Cada petición cuya respuesta entrega nombre o RUT de un paciente deja **una** fila en `rce.RegistroAcceso`
(`rce_x_registro_acceso`, base clínica): `en` (la hora de la petición), `quien` (correo de la sesión; si no hay, el
`correo` del cuerpo; si no, vacío), `desde` (el origen de `tens.vistas.origen_de`, nada más), `accion` y `episodios`
(los `PATIENT_ID` que salieron). Código: `movil/accesos.py` y `puerta._con_registro`. Pruebas: `movil/pruebas/test_accesos.py`.
- Entregan identidad: `historias` (`pacientes[]` con nombre o RUT) e `ingresoRce` (`paciente{nombre, rut}`, también
  con `sin_cambios`). Si el censo del RCE no trae el episodio de una cama, se anota `cama:N`.
- No la entregan: `egresoRce`, `guardarHistoria` (el texto vuelve anonimizado), `inventario`, `ubicarEquipos`,
  `altaEquipo`, `fichaEquipo`, `misCamas`, `sincronizar`, la lectura, la dotación (nombres del personal, no de
  pacientes) y `login`. El nombre provisorio «Sin nombre · cama N» no cuenta como nombre.
- `?recurso=referencia` no se registra: devuelve el bloque cifrado en el PC, no nombre ni RUT en claro.
- Sin nombre ni RUT en la respuesta (interruptores apagados, cama vacía, error) no hay fila.
- Si la fila no se puede escribir, la petición responde `ERROR_INTERNO` y la identidad no sale. Lo que la acción ya
  escribió en el RCE queda (un reintento de `ingresoRce` responde `sin_cambios` y sí queda registrado).
- La paridad no lo ve: el volcado final solo trae hojas del RCE y del celular.

### Decisiones tomadas sin preguntar (puerta del celular)
1. Las propiedades protegidas (6.2) son la tabla `PropiedadScript` que ya llena el traslado (con un campo
   `actualizado` nuevo), no un modelo aparte: otra tabla dejaría sin ver las propiedades trasladadas. Solo admite
   claves de datos (`esquema.propiedad_se_traslada`); una llave o secreto se rechaza.
2. Los candados (`LockService`) son filas de una tabla propia `rce_x_candado` tomadas con `SELECT … FOR UPDATE` dentro
   de la transacción. En SQLite la espera es la de la conexión (10 s), no la pedida.
3. Pimienta propia `MOVIL_PIMIENTA` (no la de TENS): cada cliente con sus secretos (6.6).
4. Con `MOVIL_EXIGIR_SESION` encendido, las acciones con la llave de estación (identidad, desde un PC) no exigen
   sesión; las de la llave de la app, todas salvo `login` y `definirPin`.
5. Bloqueo de 15 min al 5.º fallo seguido también en `definirPin` (un PIN actual errado cuenta como fallo). El límite
   por origen y por correo usa `tens.limite` con claves propias (`mf:o:`, `mf:c:#`) y los mismos topes que TENS.
6. `MOVIL_AUDITORIA` gana tres acciones nuevas: `login_bloqueado`, `pin_bloqueado` y `pin_fallido`.
7. **Desviación declarada del plan (sección 5, punto 3).** El plan dice que dos teléfonos a la vez no duplican filas
   porque «la base lo impide con una restricción». Lo construido no usa una restricción de unicidad: usa el candado
   «movil» (una fila de `rce_x_candado` tomada con `SELECT … FOR UPDATE`) y, bajo él, revisa si el `id` ya está. Las
   tablas espejo de las hojas (`MOVIL_*`, `KAPTUS_*`) no pueden llevar una restricción única: el traslado de los datos
   reales de la planilla, que sí traen duplicados, fallaría. Lo fijan `movil/pruebas/test_revision.py` (candado
   simulado en SQLite y candado real en MariaDB, `solo_mariadb`) y la paridad.

### Diferencias deliberadas con `svc_movil.gs` (lista viva en `movil/puerta.py`, `DIFERENCIAS`)
1. Una excepción responde `ERROR_INTERNO` sin `detalle`; al log va solo el tipo y la acción.
2. POST sin llave válida o con JSON ilegible: `PUERTA_CERRADA` directo (Pulse es el bloque 3).
3. GET sin `token` ni `recurso`: `PUERTA_CERRADA` (Django no sirve aquí la página).
4. `registrarLlaves` y `registrarEstacion`: siempre `REGISTRO_CERRADO` (las llaves van al `.env`).
5. Llaves comparadas por huella en tiempo constante; sin `MOVIL_LLAVE_HASH`, puerta cerrada.
6. `login`: bloqueo, límite de intentos y `sesion`/`vence` en la respuesta; `definirPin` cierra las sesiones.
7. El PIN vive en `movil.Credencial` (hasher de Django + pimienta); el de la planilla no se muda.
8. `sincronizar`, `guardarReferencia` y `purgarReferencia` van en UNA transacción: un lote > 200, un registro sin id
   o un `DATO_NO_CIFRADO` a mitad del lote no dejan nada escrito (hoy queda lo anterior).
9. `purgarReferencia` con un episodio repetido borra una sola fila.
10. Si el reenvío al RCE lanza, `rce` es `{estado:"error"}` sin `detalle`; `RCE_SIN_RESPUESTA` no lleva `http`.
11. Desaparece `KAPTUS_SERVIDOR_TOKEN`: el enlace es interno y lo gobierna solo CONFIG `KAPTUS_ENLACE_ACTIVO`.

### Paridad con el oráculo (`movil/pruebas/test_paridad.py`)
Repite los escenarios de `paridad/movil/` contra Django (ver `paridad/movil/LEEME.md`). Reglas de equivalencia
(`movil/pruebas/paridad.py`, `REGLAS`): `llaves_en_el_env`, `registro_de_llaves_es_cargar_el_env`, `enlace_sin_llave`,
`secretos_no_son_propiedades`, `pin_en_credencial`, `login_con_sesion`, `error_interno_sin_detalle`,
`editor_sin_equivalente`, `hoja_movil_ausente`, `ids_al_azar`, `config_sembrada`, `json_ralo_del_simulador`,
`reloj_fijo`. Diferencias por escenario en `paridad/movil/diferencias.json`; lo que no pueda pasar todavía va en
`PENDIENTES_DEL_ENLACE` (xfail estricto; hoy vacío: los 17 escenarios en paridad, pasos y final, con `vistaRce`).
La cola `MOVIL_PENDIENTES_RCE` es la tabla `rce_x_pendiente_rce` (modelo `rce.PendienteRce`, base clínica, misma
transacción que el resto; no se traslada y debe llegar vacía al corte). La marca de 60 s de las correcciones del RCE
va en la caché de Django (no es dato clínico) y se mide con el reloj del servidor.

## Diferencias deliberadas con Logica.gs
1. **Paciente desconocido:** un registro bien formado cuyo `pid` no está en el censo se acepta con `revisar = true` (Logica.gs lo rechaza con `PACIENTE`).
2. **Dos horas por registro:** `recibido_en` (primera recepción, viaja en `recibidoEn`) y `cursor_en` (cuándo lo guardó este servidor; ordena la bajada y sale en `hasta`). En esta etapa valen lo mismo.
3. **PIN:** se guarda con `make_password(pin + PIMIENTA)` de Django, no con sha256 y sal.
4. **Archivo:** el registro lleva `archivado_en` en vez de una hoja aparte; un archivado no cuenta en vigencia, sumas ni novedades, y reenviar su `id` responde «aceptado» sin duplicar.
5. **Hora sin zona:** `horaControl` (o `ingreso` del censo) sin `Z` ni desfase se rechaza por formato (`Date.parse` la tomaría como hora local del servidor).
6. **Límite de intentos** (etapa 2, `tens/servicio/limite.py`): con origen (la vista lo pasa siempre; `origen_de` lee `REMOTE_ADDR` o el último valor de `KAPTUS_IP_CABECERA`), toda petición cuenta para `p:o:<origen>` (600 por minuto) y las respuestas `PIN`, `CODIGO` y `SIN_ACTIVAR` de `entrar`/`activar` para `f:o:<origen>` (20 en 15 min) y `f:c:#<sha256 del correo normalizado>` (10 en 15 min; el correo nunca queda en claro en `Intento`). Pasado un límite se responde `OCUPADO_REINTENTAR` sin revisar llave, PIN ni código (no suma a los fallos de la persona) y se audita `limite` (a lo más una vez por minuto por motivo y origen, deduplicado con una fila `a:<motivo>|<origen>` en `Intento`; `quien` solo si el correo es de la dotación). Las filas (`Intento`) viven en la base, se escriben bajo el candado y se borran a las 24 h. `procesar(cuerpo, ahora)` sin origen no cuenta nada (paridad). **El límite es blando:** revisar y contar el fallo van en transacciones distintas, así que con peticiones concurrentes desde el mismo origen o correo se pueden colar unos pocos intentos de más (acotados por los procesos de Passenger), y si la base está ocupada al contar un fallo, ese fallo no se cuenta. La guardia dura sigue siendo el bloqueo de la persona a los 5 PIN errados. Logica.gs no tiene límite.
7. **Salud ampliada** (etapa 2, Tarea 6): `GET /salud` responde `{ok, base, version, censoEn, respaldoEn, servidorEn}` y `503` si la base no contesta. No es parte del contrato de la app; lo usa el vigía (Tarea 8). Nunca trae pacientes, conteos ni nombres.
8. **Roles en el servidor** (etapa 2, Tarea 4): `Persona.rol` solo admite `TENS` o `COORDINACION`; ambos anotan desde el teléfono, como hoy. Administrar se hace **solo** en `/coordinacion/`, con una cuenta de Django que tenga el permiso `tens.administrar` y el segundo factor verificado. El menú de la planilla no existe para este servidor.
9. **Semilla TOTP en claro en la base** (etapa 2, Tarea 4; **aceptada por Manuel el 9-dic-2026**): la clave del segundo factor de cada cuenta de coordinación queda en claro en `otp_totp_totpdevice.key`, como la diseña django-otp (la necesita para verificar el código). Se acepta porque la base vive solo en el servidor, con el `.env` en permisos 600, y el respaldo sale cifrado con `age` (Tarea 7). No hay otra copia: el QR y la clave manual se muestran una sola vez (terminal del comando o página de invitación, con `no-store`).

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
- Tarea 5: `refrescar` rechaza todo (`FORMATO_CENSO`, auditando `censo_rechazado` con el número de fila) si el origen no es lista, trae una fila mala o repite un `pid`; no toca la copia ni `CENSO_EN`. Un paciente que reaparece vuelve a `ocupando` con `visto_en` nuevo. `archivar` (diferencia 4) marca `archivado_en` solo en registros aún no archivados, con la condición `visto_en < ahora − 7 días` (como `Date.parse(vistoEn) < limite`); `visibles` usa `visto_en >= ahora − 7 días`. Ambos usan el candado de `acceso` (`acceso.bajo_candado`, que traduce base ocupada en `OCUPADO_REINTENTAR`). La auditoría `censo_rechazado` también se escribe bajo el candado (revisión final; como Codigo.gs, que envuelve todo `tensRefrescarCenso` en `tensConCandado`): con la base ocupada el rechazo responde `OCUPADO_REINTENTAR` en vez de caer. La fixture `censo_de_seis` ahora llama a `censo.refrescar` en vez de crear `Paciente` a mano.
- Tarea 6: `sincronizar` sigue a `tensSincronizar` con las diferencias 1, 2, 4 y 5. Diferencias de borde, sin cambio de contrato: (a) un `cama` con valor absoluto ≥ 2**63 o un `ml` mayor que 2**31 − 1 (tope fijo del contrato, `sincronizar.MAX_ML`, el mismo en SQLite y PostgreSQL; revisión final), que Logica.gs aceptaría, se rechazan con `FORMATO`; lo mismo un `id`, `pid`, `corrige`, `noMedida`, `obs` o `motivo` con NUL o un sustituto UTF-16 suelto. (b) `desde` se compara como fecha (`leer_iso`), no como texto; un `desde` que no es texto con zona se trata como vacío, y uno válido sin novedades vuelve tal cual en `hasta`. (c) El orden de novedades `(cursor_en, id)` usa el orden binario de la base para `id` (JS compara unidades UTF-16: difiere solo entre caracteres fuera del plano básico y U+E000–U+FFFF). (d) `rechazados[].id` imita `String(b.id).slice(0, 64)` (null → "null", true → "true", objeto → "[object Object]") sin dejar medio par sustituto. (e) Corregir un registro archivado responde `CORRIGE`, como en Logica.gs (allí el archivado ya no está en REGISTROS). (f) Todo `sincronizar` (también la lectura) corre bajo el candado; en SQLite las transacciones son `IMMEDIATE` (`OPTIONS.transaction_mode`, `timeout` 10 s), porque SQLite ignora `select_for_update` y en modo diferido el candado no serializa (comprobado con dos hilos sobre una base en archivo: sin IMMEDIATE se intercalan). `acceso._bajo_candado` pasó a `acceso.bajo_candado`, `_ms` a `a_ms` y (revisión final) `acceso._cabe_en_la_base` a `formato.cabe_en_la_base`. (g) La auditoría de `corregir`/`anular` usa `en = ahora` (como `recibido` en Logica.gs), no el cursor. (h) Con sincronizar conectado al despacho, el cuerpo de `test_acceso.py` con `accion: "sincronizar"` y `sesion` no texto responde `SESION`, como Logica.gs.
- Tarea 7: `procesar(cuerpo, ahora)` (`tens/servicio/procesar.py`) porta `tensProcesar` y reemplaza el despacho de la fixture `pedir`; un cuerpo que no es dict allí da `LLAVE`, y el `FORMATO` lo decide la vista. **Diferencia con `doPost`/servidor de ensayo:** un cuerpo que es JSON pero no un objeto (arreglo, `null`, texto suelto), vacío, anidado sin fin o de más de 5 000 000 de unidades UTF-16 responde `FORMATO` (Foco 3 del plan); `doPost` y `scripts/tens-servidor-ensayo.cjs` no coinciden entre sí ni con Django: ver la tabla por caso en «Diferencias deliberadas» arriba. La app nunca manda esos cuerpos (siempre un objeto con `llave`), así que no cambia nada para ella. La llave se revisa dentro de `procesar` (bajo el mismo despacho, no antes de tomar el candado: `llave_valida` no toca la base). `DATA_UPLOAD_MAX_MEMORY_SIZE = 20_000_000` en settings (el tope de 2,5 MB de Django habría respondido 400 antes de llegar a la vista). Un método distinto de POST/OPTIONS responde 405 (Apps Script solo atiende `doGet`/`doPost`). Sin `Origin` permitido no se envía `Access-Control-Allow-Origin`; el comodín `["*"]` devuelve `*`. Comandos: `tens_codigo` imprime solo el código; los que fallan lanzan `CommandError` con mensaje fijo, sin el correo.
- Tarea 8: (a) **Defecto hallado por la paridad y corregido:** con dos pacientes en la misma cama (una cama que se libera y se vuelve a ocupar) `visibles` no ordenaba como Logica.gs, que hace un sort estable sobre la hoja CENSO (primero las filas del último origen en su orden, después los que ya no aparecen en su orden anterior). `Paciente` lleva ahora `orden` (migración 0003) y `visibles` ordena por `(cama, orden)`; prueba `test_misma_cama_ordena_como_la_hoja_censo`. (b) Rutas `/_ensayo/*`: el servidor de Node guarda el origen tal cual aunque traiga filas malas; aquí `CensoEnsayo` tiene tipos, así que un origen con forma inesperada responde igual (`FORMATO_CENSO`) pero **no** reemplaza el origen, y una fila con `rangoEdad` sin `edad` se guarda sin edad. (c) `POST /_ensayo/reloj` exige hora con zona (como `reloj.fijar`); Node acepta lo que `Date.parse` lea. (d) `GET /_ensayo/registros` ordena por `(cursor_en, id)`; Node, por orden de llegada (difiere solo dentro de un mismo lote con ids desordenados). (e) El refresco de un minuto ocurre al atender `POST /` o `/exec` si pasaron más de 60 s reales desde el último (Node usa `setInterval`). (f) `KAPTUS_ENSAYO` vale `False` por defecto (también con `DEBUG=true`): las rutas `/_ensayo/*` y los orígenes `"*"` por defecto existen solo con `KAPTUS_ENSAYO=1` (revisión, ronda 1); en pruebas la fixture `ensayo` lo enciende. (g) El comparador compara con las claves en orden alfabético (el orden de claves del JSON no es parte del contrato) y fija el mismo reloj en ambos antes de cada paso (base del escenario + 1 s por paso). Los escenarios no incluyen cuerpos rotos (Django siempre `FORMATO`; Node y `doPost` según el caso, ver la tabla de «Diferencias deliberadas») ni los casos borde de arriba.
- **Pertenencias** (R27–R35; `tens/logica/pertenencias.py`, `tens/servicio/pertenencias.py`, modelo `Pertenencia`, migración 0006). `sincronizar` las recibe solo si el cuerpo trae `pertenencias` como lista (aunque vacía), después de los registros, bajo el mismo candado y en la misma transacción (si la base está ocupada no queda ni el registro ni la pertenencia: `OCUPADO_REINTENTAR`); `SOLO_LECTURA` también si llegan pertenencias con la escritura apagada. Rechazos y su orden, idempotencia por `id`, límites (texto 2000 y recibe 40 en unidades UTF-16, 60 líneas), `autor` (nombre de la persona o su correo), auditoría `pertenencias_version`/`pertenencias_entrega` con detalle `"<pid> v<n>"` y `quien` = correo, como `tensPertenenciasRecibir`. **Privacidad:** el texto libre (lista, `recibe`, `a` de cada ítem) se rechaza con `RUT` exactamente con la regla de `tensPareceRut`, ni más ni menos (no se buscan nombres ni otros datos); la respuesta a los teléfonos (`filas`) nunca lleva `correo`, que sí se guarda (normalizado) en la tabla. Las regex son las de Logica.gs con `\d` = `[0-9]` y `\s` = el conjunto de ECMAScript (`formato._ESPACIOS_JS`; el `\s` de Python incluye U+001C–U+001F y U+0085 y no U+FEFF), comprobadas contra salidas de Logica.gs sacadas con Node (`REFERENCIA_LOGICA_GS` en `test_pertenencias.py`). Diferencias de borde, sin cambio de contrato: (a) `escritoEn` se lee con `leer_iso` (ISO con `Z` o desfase, como la diferencia 5): lo que `Date.parse` aceptaría en otra forma (solo fecha, sin zona, texto tipo RFC 2822, año de 6 cifras o 0000) es `FORMATO`; las cifras bajo el milisegundo se truncan como en V8 y se guarda `toISOString()` (UTC con ms). (b) Un texto, `recibe` o `a` con NUL o un sustituto UTF-16 suelto, que Logica.gs guardaría, es `FORMATO`; se revisa al final, así que solo cambia filas que Logica.gs habría aceptado. El `id` sigue la regla de los registros (diferencia de borde (a) y (d) de la Tarea 6). (c) `autor` se corta a 60 unidades UTF-16 sin dejar medio par. (d) En Logica.gs `ids` y `porPid` son objetos JS: un `id` que coincide con una propiedad de `Object.prototype` (`constructor`, `toString`, `__proto__`…) respondería «aceptado» sin guardarse; aquí son un `set`/`dict` y esa fila se procesa como cualquier otra (la app genera ids que nunca chocan con esos nombres). (e) `filas` se ordena por `pid` con el `<` de JS (unidades UTF-16, no puntos de código) y luego por `version`. (f) La tabla agrega `orden` (posición en la hoja, asignada bajo el candado; ordena `servicio.pertenencias.todas()`, que da las 15 columnas de la hoja con correo para `GET /_ensayo/pertenencias`) y la restricción única `(pid, version)`, que bajo el candado nunca se viola. `previo` vacío se guarda `NULL` (la hoja, celda vacía); sale `null` igual. (g) Solo se leen de la base las filas de los `pid` que vienen en el lote y están en el censo (Logica.gs lee la hoja entera: el resultado es el mismo). (h) Fecha imposible en `escritoEn`: V8 (`Date.parse`, Node 24) acepta `"2026-02-30T10:00:00.000Z"` y la corre al `2026-03-02T10:00:00.000Z` (el 31 de febrero al 3 de marzo, el 31 de abril al 1 de mayo; el día 32 sí es `NaN`), así que Logica.gs la guardaría corrida; aquí `leer_iso` no la lee y es `FORMATO` (prueba en `test_forma_mala_formato`). La app manda `toISOString()` de un `Date` real, que nunca da una fecha así. No está en el escenario de paridad (sería una diferencia declarada más, sin valor para el contrato). **Archivo, limpieza y respaldo:** como Logica.gs, `archivar` y la limpieza no tocan `Pertenencia` (nada se archiva ni se borra; las de pacientes que ya no se ven quedan en la tabla y no salen en `filas`). El respaldo vuelca la base entera y su huella recorre todos los modelos de `tens`, así que `tens_pertenencia` entra sola (con conteo y sha256 de sus pk, que son ids de teléfono, no datos del paciente); `test_respaldo.TABLAS` la suma. En MariaDB la 0006 convierte `tens_pertenencia` a `utf8mb4_nopad_bin` (como la 0005 con `tens_intento`); las pruebas `solo_mariadb` de pertenencias corren en CI.
