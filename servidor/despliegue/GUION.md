# Guion de despliegue de RCE Kaptus (servidor Django)

Este guion sirve para publicar el servidor Django de RCE Kaptus (TENS, celular y RCE) en la cuenta DirectAdmin
**`kaptus`** del servidor `da006.servidoresph.com` (CloudLinux, LiteSpeed y el selector de Python con Passenger),
con la dirección **`kaptus.kaironda.com`** (subdominio prestado de Kaironda: `kaptussystem.com` no estaba registrado
y Manuel renombró el dominio de la cuenta en el panel, decisión del 11-dic-2026). Se entra por el alias SSH **`kaptus-hosting`** (en `~/.ssh/config` del Mac); el
directorio de la cuenta es `/home/kaptus`. Decisión de Manuel del 11-dic-2026: este es el destino de todo el RCE y
de Kaptus. La cuenta vieja del mismo servidor (la de FICLI y Kaironda) **deja de ser destino** de este guion.

**Estado al 11-dic-2026:** primer despliegue hecho con OK de Manuel: `main` 8e783e2 en `~/kaptus-app`, base
`kaptus_kaptus` pasada a `utf8mb4_unicode_520_ci` (0.10), 26 tablas, `check --deploy` con solo W005/W021 y `/salud`
con `"ok": true` (visto con `curl --resolve … -k`, antes del certificado). El registro DNS ya existe, pero **el
certificado todavía no está emitido** (el servidor entrega el suyo, `CN=da006.servidoresph.com`), así que los pasos
que usan `https://$D/…` sin `-k` (Pasos 8 y 9 del despliegue y todo lo posterior) fallan hasta que el 0.2 dé `ssl=0`; ese día se repiten sin
`-k`. Faltan `age`, `rclone` y el crontab (0.6 a 0.8). Lo que sigue sin verse (cómo instalar `age` y `rclone`, la
API del panel, el certificado) va marcado **por comprobar**; no se inventa.

**Reglas que valen para todo el guion**

- Solo se despliega lo que ya está mergeado en `main`, y siempre con un respaldo previo de la base y del código.
- Los comandos van **uno por uno y en orden**, cada uno con su salida a la vista. **Si un paso sale distinto de lo
  esperado, se detiene** y se avisa a Manuel. No se repite a ciegas.
- **Portones** (necesitan el OK de Manuel en el chat para esa acción): crear la base, el subdominio, el
  certificado o la app del selector; cambiar el crontab; detener la app; cualquier cambio de datos en la base viva
  (`UPDATE`, `DELETE`, restauración). Una restauración, además, se ensaya antes sobre una copia.
- **Secretos.** Viven solo en `~/kaptus-app/.env` (600), `~/.my.cnf` (600) y `~/kaptus-respaldo/rclone.conf`
  (600). Los carga Manuel. Nunca van en el repo, en el panel del selector, en un comando que quede en el historial
  ni en una salida que se pegue en el chat o en un PR. Ningún comando de este guion muestra su contenido: las
  comprobaciones miran permisos, nombres de variables o conteos.
- `cloudlinux-selector get --json` imprime las variables (y los secretos) de **todas** las apps de la cuenta (en la
  cuenta vieja, las de `ficli-app` y `ficli-app-staging`). **No se usa**, tampoco en la cuenta nueva. El estado de la
  app se mira con `ls`, `/salud` y `curl`.
- No se tocan `ficli-app`, `ficli-app-staging` ni Kaironda: viven en la cuenta vieja y este guion no entra a ella.
- Nada de editores interactivos en los comandos del agente. Lo que Manuel escribe a mano (secretos) lo pega en su
  propia terminal con `cat >`, que no deja el contenido en el historial.

**Dónde vive cada cosa en el servidor**

| Qué | Dónde |
|---|---|
| Código (raíz de la app del selector) | `~/kaptus-app` (`passenger_wsgi.py`, `manage.py`, `VERSION`) |
| Secretos y ajustes | `~/kaptus-app/.env` (600) |
| Virtualenv del selector | `~/virtualenv/kaptus-app/3.13` (Python 3.13, `/opt/alt/python313/bin/python3`; lo crea el 0.3) |
| Datos, log del cron, temporales | `~/kaptus-data` (700), `~/kaptus-data/cron.log`, `~/kaptus-data/tmp` (700) |
| Respaldos previos a cada despliegue | `~/kaptus-data/predeploy/` (700): base cifrada y `codigo-<fecha>.tar.gz` |
| Paquetes subidos | `~/kaptus-data/paquetes/` |
| Llave pública de age y `rclone.conf` | `~/kaptus-respaldo/` (700) |
| Credencial de MariaDB para el respaldo | `~/.my.cnf` (600); la de la base clínica, si su usuario es otro, `~/kaptus-respaldo/my-rce.cnf` (600, ver 0.5.1) |
| `age` y `rclone` | `~/gestor-offsite/bin/` (fuera del PATH del cron) — **no están** en la cuenta nueva (visto el 11-dic-2026; en la vieja los dejó Kaironda): hay que instalarlos ahí antes del 0.7 (cómo, **por comprobar**) |
| MariaDB 11.4.13 (cliente, visto el 11-dic-2026) | socket `/var/lib/mysql/mysql.sock`; base y usuario `$B` = `kaptus_kaptus` (ver 0.0) |

**Cómo se leen los bloques.** Los comandos se corren desde el Mac, en la carpeta del repo
(`~/Developer/RCE-ALMA`), y llegan al servidor con `ssh kaptus-hosting '…'`. `$C` es el commit corto que se
despliega y `$F` es la fecha del despliegue. Se definen al principio (ver «Antes del Paso 1») en la misma
terminal, o se reemplazan por su valor. `$D`, `$B` y `$P` son los valores del host nuevo que se fijan en el 0.0.

**Valores del host nuevo**

| Qué | Valor | Estado |
|---|---|---|
| Cuenta DirectAdmin | `kaptus` | decidido (11-dic-2026) |
| Servidor | `da006.servidoresph.com` | decidido |
| Alias SSH | `kaptus-hosting` (en `~/.ssh/config` del Mac) | entra (11-dic-2026) |
| Directorio de la cuenta | `/home/kaptus`; el dominio en `~/domains/kaptus.kaironda.com/public_html` (queda también la carpeta vieja `~/domains/kaptussystem.com`, ver la trampa del 0.3) | visto (11-dic-2026) |
| `$D`: dirección de la app | `kaptus.kaironda.com`, dominio de la cuenta tras renombrarlo en el panel | decidido (11-dic-2026) |
| DNS | registro A `kaptus` → `147.124.195.34` en Cloudflare (zona `kaironda.com`), **DNS only** (sin proxy) | visto (11-dic-2026) |
| Certificado | automático por ACME, sin botón en el panel (DirectAdmin Evolution) | **aún no emitido** al 11-dic-2026 |
| `$B`: base y usuario de MariaDB de Kaptus | `kaptus_kaptus` (el panel sí antepone `kaptus_`); nació en `latin1` y se pasó a `utf8mb4_unicode_520_ci` | visto (11-dic-2026) |
| Bases del RCE (etapa 2) | `kaptus_rce` y `kaptus_rce_ensayo` (prefijo `kaptus_` confirmado) | creadas el 12-dic-2026; `kaptus_rce` migrada hasta `rce.0007` (47 tablas, según el HANDOFF del 13-dic-2026) y sin datos |
| Versión de Python del selector | **3.13** (`/opt/alt/python313`, 3.13.18; hay de 3.3 a 3.13, no hay 3.14). El CI de `servidor.yml` corre con 3.13 | visto (11-dic-2026) |
| Raíz de la app y virtualenv de CloudLinux | `kaptus-app` y `~/virtualenv/kaptus-app/3.13` (Python 3.13.18) | visto (11-dic-2026) |
| `$P`: tareas que ya tiene el crontab de la cuenta | `0` (sin crontab, 11-dic-2026) | visto; se vuelve a contar el día del despliegue |
| `cloudlinux-selector` y `mysql_config` | `/usr/sbin/cloudlinux-selector`, `/usr/bin/mysql_config` | visto (11-dic-2026) |

El `.env` se cargó con un script local de Manuel (no con el `cat >` del 0.4); las variables `RCE_*`, `MOVIL_*` y
`DATABASE_RCE_*` quedaron en blanco hasta la etapa 2 (visto por nombre, sin mostrar valores, el 11-dic-2026).

---

## 0. Preparación (una sola vez)

Cada ítem dice quién lo hace. «Agente con OK» significa que el agente lo corre solo después del OK de Manuel en el
chat para esa acción.

### 0.0 Comprobaciones del host nuevo — agente, solo lectura (la llave entra desde el 11-dic-2026)

Ninguna cambia nada. Si una sale distinta de lo esperado, se detiene y se avisa.

```bash
ssh -o BatchMode=yes kaptus-hosting 'whoami; echo $HOME'
```

Salida esperada: `kaptus` y `/home/kaptus`. Si pide contraseña o dice `Permission denied`, la llave todavía no está
autorizada: no se sigue.

```bash
ssh kaptus-hosting 'ls -d /opt/alt/python3*/bin/python3; mariadb --version; ls -l /var/lib/mysql/mysql.sock'
```

Salida esperada: la lista de Pythons del selector (el 11-dic-2026 llegaba hasta `python313`; se usa la 3.13),
la versión de MariaDB (≥ 10.5) y el socket.

```bash
ssh kaptus-hosting 'ls -l ~/gestor-offsite/bin/ 2>&1; (crontab -l 2>/dev/null || true) | grep -cE "^[[:space:]]*([0-9*@])" || true'
```

Salida esperada: si `~/gestor-offsite/bin/` no existe, se instalan `age` y `rclone` ahí antes del 0.7 (cómo, por
comprobar). El número es `$P`, las tareas que ya tiene el crontab (en una cuenta nueva, `0`).

```bash
dig +short kaptus.kaironda.com; dig +short @1.1.1.1 kaptus.kaironda.com
```

Salida esperada: `147.124.195.34`. Mientras no resuelva, no se sigue con lo que dependa de HTTPS. El Mac puede
tardar más que `1.1.1.1` (caché negativa); mientras tanto se prueba sin DNS:

```bash
curl -sS --resolve kaptus.kaironda.com:443:147.124.195.34 -k https://kaptus.kaironda.com/salud
```

`-k` solo mientras el certificado no esté emitido; quitado, `curl` debe pasar sin error.

Con lo visto (y lo que Manuel decida para la dirección y la base), se definen en la terminal del despliegue:

```bash
D=kaptus.kaironda.com; B=kaptus_kaptus; P=<tareas del crontab>; echo "$D $B $P"
```

**Comprobación previa de solo lectura (compilar `mysqlclient`).** `pkg-config` está roto en el servidor; el Paso 5 usa
`mysql_config`. Antes de empezar, confirmar que responde:

```bash
ssh kaptus-hosting "mysql_config --cflags --libs"
```

Salida esperada: líneas con `-I/usr/include/mysql…` y `-L…`/`-lmariadb` (o `-lmysqlclient`). Si falla, se detiene el despliegue.

### 0.1 Base de datos y usuario — Manuel (panel)

Panel de DirectAdmin de la cuenta `kaptus` → menú lateral «Databases» → sección «Create Database» → campo
«Database Name», que trae el prefijo `kaptus_` puesto (visto el 11-dic-2026): se escribe solo `kaptus` → botón
«CREATE». En modo simple el panel crea también el usuario del mismo nombre (`$B`) con una contraseña generada
(Manuel la guarda para el `.env` y el `~/.my.cnf`).

El modo simple **no deja elegir el charset**: en la cuenta vieja la base nació en `latin1` / `latin1_swedish_ci`
(visto en el panel el 9-dic-2026, MariaDB 11.4.13); en la cuenta nueva también (visto el 11-dic-2026). Eso **sí importa**: hay que pasarla a `utf8mb4` antes del primer `migrate`, en el
0.10.

La comprobación se hace después del 0.5, cuando ya existe `~/.my.cnf`. Es de solo lectura y no muestra la
contraseña:

```bash
ssh kaptus-hosting "mariadb --defaults-file=\$HOME/.my.cnf $B -N -e 'SELECT VERSION(), DATABASE(), CURRENT_USER(), @@collation_database'"
```

Salida esperada: una línea con la versión (`11.4.x-MariaDB…` en la cuenta vieja), `$B`, `$B@localhost` y la
colación de la base (antes del 0.10, `latin1_swedish_ci`). Si la versión es menor que 10.5, se detiene (Django 5.2 no la admite).

### 0.2 Dominio, subdominio y certificado — Manuel (panel), o el agente con OK si el panel tiene API (sin verificar)

`$D` (`kaptus.kaironda.com`) es el dominio de la cuenta, así que no hay subdominio que crear en el panel. El DNS
no lo da el hosting: es un registro A `kaptus` → `147.124.195.34` en la zona `kaironda.com` de Cloudflare, en
**DNS only** (sin la nube naranja), que crea Manuel.

Certificado: DirectAdmin (Evolution) lo emite solo, por ACME; no hay botón para pedirlo a mano. **Trampa vista el
11-dic-2026:** la emisión falla mientras el propio servidor tenga en caché el NXDOMAIN de antes de crear el registro
(hasta unos 30 minutos). Se espera y se comprueba con el `curl` de abajo; mientras no dé `ssl=0`, no se sigue con
lo que dependa de HTTPS.

Comprobación (agente):

```bash
curl -sS -o /dev/null -w '%{http_code} ssl=%{ssl_verify_result}\n' https://$D/
```

Salida esperada: `ssl=0`, que significa que el certificado es válido. El código HTTP puede ser cualquiera
mientras no exista la app.

Visto el 9-dic-2026 en la cuenta vieja: recién creado un subdominio, el DNS del Mac puede no resolverlo por un rato
(caché negativa), aunque `dig +short @8.8.8.8 $D` ya dé la IP. Mientras tanto se prueba con
`curl --resolve $D:443:<IP> …`. Si el certificado todavía no incluye el subdominio, el
servidor entrega el suyo (`CN=da006.servidoresph.com`) y `curl` da `ssl=1`: se espera y se vuelve a comprobar.

### 0.3 App del selector de Python — agente con OK, **sin variables en el panel**

Python 3.13, raíz `kaptus-app`, URL `<D>/`, archivo de entrada `passenger_wsgi.py` y punto
de entrada `application`. **No se carga ninguna variable de entorno en el panel**: los ajustes los lee
`passenger_wsgi.py` desde `~/kaptus-app/.env`.

Comando probado en la cuenta vieja de este servidor el 9-dic-2026 y en la cuenta `kaptus` el 11-dic-2026
(`"result": "success"`). **No lleva `--app-mode production`**: con esa opción el selector
responde «option is requires only for interpreter nodejs» y no crea nada (para Python no aplica). Si falla, Manuel
la crea en el panel («Setup Python App» → «CREATE APPLICATION») con los mismos valores. La salida se filtra para
no mostrar nada más que el resultado:

```bash
ssh kaptus-hosting "cloudlinux-selector create --json --interpreter python --version 3.13 --app-root kaptus-app --domain $D --app-uri / --startup-file passenger_wsgi.py --entry-point application 2>&1 | grep -o '\"result\": *\"[a-z]*\"'"
```

Salida esperada: `"result": "success"`.

Comprobación, sin `get --json`:

```bash
ssh kaptus-hosting "ls -a ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python -V"
```

Salida esperada: la carpeta existe (el selector deja un `passenger_wsgi.py` de plantilla y las carpetas `tmp` y,
a veces, `public`) y `Python 3.13.x`.

**Trampa: renombrar el dominio de la cuenta con la app ya creada** (pasó el 11-dic-2026, de `kaptussystem.com` a
`kaptus.kaironda.com`). El selector sigue atado al dominio viejo y `cloudlinux-selector set … --new-domain` responde
«No such domain», porque el origen ya no existe. Se arregló así, con respaldo previo de los dos archivos y OK de
Manuel: (1) copiar el bloque de Passenger del `.htaccess` de `~/domains/<viejo>/public_html` al de
`~/domains/<nuevo>/public_html`, cambiando el dominio en su `RewriteCond`; (2) corregir `"domain"` de la app en
`~/.cl.selector/python-selector.json`. Después, reinicio (Paso 7) y `/salud`. Nada de eso se lee con
`cloudlinux-selector get --json`.

### 0.4 `~/kaptus-app/.env` — Manuel

Manuel lo crea en **su** terminal. Pega el contenido y termina con `Ctrl-D`. `umask 077` deja el archivo en 600
desde que nace, y `cat >` no guarda el contenido en el historial. Lo pegado sí se ve en pantalla: se hace en
una terminal propia (Terminal o iTerm), **no** en el panel Terminal de la app de Claude, que el agente puede leer:

```bash
ssh -t kaptus-hosting 'umask 077 && cat > ~/kaptus-app/.env'
```

Los nombres son los de `servidor/.env.example`. Así se llenan en producción:

| Variable | Valor en producción |
|---|---|
| `DEBUG` | vacío (apagado) |
| `SECRET_KEY` | secreto nuevo, p. ej. la salida de `openssl rand -base64 48` en el Mac |
| `KAPTUS_LLAVE_HASH` | sha256 de la llave de la app (ver abajo) |
| `KAPTUS_PIMIENTA` | secreto nuevo (`openssl rand -base64 48`) |
| `KAPTUS_ZONA` | `America/Santiago` |
| `KAPTUS_ORIGENES` | `https://fuentessmanuel.github.io,https://diegonicolasmelo-cell.github.io`, o uno solo si P10 ya está decidido |
| `KAPTUS_ENSAYO` | **vacío** (en producción `/_ensayo/*` no existe) |
| `ALLOWED_HOSTS` | `<D>` (el valor de `$D`) |
| `DATABASE_URL` | `mysql://<B>:<clave url-encoded>@localhost/<B>` (socket local; `<B>` es el valor de `$B`) |
| `KAPTUS_IP_CABECERA` | vacío al principio; se fija en «Comprobaciones de IP y HTTPS» |
| `KAPTUS_HTTPS_CABECERA` | vacío al principio; se fija en «Comprobaciones de IP y HTTPS» |
| `KAPTUS_URL_PUBLICA` | `https://<D>` (sin barra final) |
| `KAPTUS_RESPALDO_VOLCADO` | vacío (`mariadb-dump` está en `/usr/bin`, dentro del PATH del cron) |
| `KAPTUS_RESPALDO_AGE` | `~/gestor-offsite/bin/age` |
| `KAPTUS_RESPALDO_RCLONE` | `~/gestor-offsite/bin/rclone` |
| `KAPTUS_RESPALDO_RCLONE_CONF` | `~/kaptus-respaldo/rclone.conf` |
| `KAPTUS_RESPALDO_DESTINATARIO` | `~/kaptus-respaldo/llave-publica.txt` |
| `KAPTUS_RESPALDO_DESTINATARIO_FIJADO` | vacío (usa `despliegue/kaptus-respaldo.age.pub` del código) |
| `KAPTUS_RESPALDO_REMOTO` | `drive-kaptus:kaptus-respaldos` |
| `KAPTUS_RESPALDO_MYCNF` | `~/.my.cnf` |
| `KAPTUS_RESPALDO_MYCNF_RCE` | vacío si el usuario de `~/.my.cnf` también lee `kaptus_rce`; si no, `~/kaptus-respaldo/my-rce.cnf` (0.5.1) |
| `KAPTUS_RESPALDO_TMP` | `~/kaptus-data/tmp` |
| `KAPTUS_RESPALDO_PREDEPLOY` | `~/kaptus-data/predeploy` |

El hash de la llave se saca en el Mac. `read -rs` no muestra la llave ni la deja en el historial. Se escribe la
llave y se aprieta Enter:

```bash
read -rs L && printf '%s' "$L" | shasum -a 256 | cut -d' ' -f1; unset L
```

Comprobación (agente). Solo se muestran los **nombres**, nunca los valores:

```bash
ssh kaptus-hosting "grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' ~/kaptus-app/.env | tr -d '=' | sort"
```

Salida esperada: la lista de nombres de arriba, sin repetidos. Se compara con
`grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' servidor/.env.example | tr -d '=' | sort` en el Mac. El filtro toma solo
lo que tiene forma de nombre al inicio de la línea: una línea mal pegada no muestra un pedazo del valor.

### 0.5 `~/.my.cnf` — Manuel

Antes de crearlo, se comprueba que no exista uno de otra app:

```bash
ssh kaptus-hosting 'test -e ~/.my.cnf && echo EXISTE || echo NO_EXISTE'
```

Salida esperada: `NO_EXISTE`. Si dice `EXISTE`, se detiene: no se pisa. En ese caso se usa otro archivo, p. ej.
`~/kaptus-respaldo/my.cnf`, y su ruta va en `KAPTUS_RESPALDO_MYCNF`.

Manuel, en su terminal, pega una sección `[client]` con `user=<B>` y `password=…`, y termina con
`Ctrl-D`:

```bash
ssh -t kaptus-hosting 'umask 077 && cat > ~/.my.cnf'
```

#### 0.5.1 La base clínica (`kaptus_rce`) en el respaldo — comprobar (agente) y, si falta, cargar (Manuel)

`kaptus_respaldo` vuelca también la base clínica en cuanto existe `DATABASE_RCE_URL`. El panel crea un usuario por
base, y el de `~/.my.cnf` **no** alcanza a `kaptus_rce`: ve 0 tablas (comprobado el 13-dic-2026, solo lectura). Hasta
resolverlo con (b) la corrida respalda la de TENS y sale con error, nombrando la clínica. Se hace **antes de desplegar** la
versión que trae este paso.

(a) Comprobación de solo lectura: cuántas tablas de la clínica ve el usuario de siempre.

```bash
ssh kaptus-hosting "mariadb --defaults-file=\$HOME/.my.cnf -N -e \"SELECT CURRENT_USER(), COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='kaptus_rce'\""
```

El 13-dic-2026 dio `0`: toca (b). Si algún día el número es mayor que 0 (la base tiene 47 tablas), ese usuario sirve para las dos:
`KAPTUS_RESPALDO_MYCNF_RCE` queda vacío y se salta a (c). Si es `0`, sigue (b).

(b) **Manuel**, en su terminal, pega una sección `[client]` con `user=` y `password=` del usuario de `kaptus_rce` (los
de `DATABASE_RCE_URL`; ahí la clave va url-encoded y aquí va tal cual, entre comillas dobles si trae `#`) y termina con
`Ctrl-D`:

```bash
ssh -t kaptus-hosting 'umask 077 && cat > ~/kaptus-respaldo/my-rce.cnf'
```

Después agrega el ajuste al `.env` (es una ruta, no un secreto; el comando no hace nada si ya estaba):

```bash
ssh kaptus-hosting "grep -q '^KAPTUS_RESPALDO_MYCNF_RCE=' ~/kaptus-app/.env || printf '\nKAPTUS_RESPALDO_MYCNF_RCE=~/kaptus-respaldo/my-rce.cnf\n' >> ~/kaptus-app/.env"
```

Si el `.env` ya traía la variable vacía (copiada de `.env.example`), la completa Manuel a mano. Comprobación de solo
lectura, sin mostrar la contraseña:

```bash
ssh kaptus-hosting "stat -c '%a %n' ~/kaptus-respaldo/my-rce.cnf; grep '^KAPTUS_RESPALDO_MYCNF_RCE=' ~/kaptus-app/.env; mariadb --defaults-file=\$HOME/kaptus-respaldo/my-rce.cnf kaptus_rce -N -e 'SELECT DATABASE(), CURRENT_USER(), COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()'"
```

Salida esperada: `600 …/my-rce.cnf`, la línea del ajuste con esa ruta, y `kaptus_rce`, su usuario y un número mayor que 0.
Siempre con `--defaults-file`: con `--defaults-extra-file` el programa lee después `~/.my.cnf`, que le pisa el usuario, y
responde `Access denied for user 'kaptus_kaptus'` aunque la credencial esté bien. Comprobado el 13-dic-2026: 47 tablas.

(c) Con la versión nueva ya desplegada, `kaptus_respaldo --solo-local` (Paso 1a) debe imprimir **dos** líneas.

#### 0.5.2 Copia de las llaves de identidad — Manuel

> ⚠️ En la base clínica el nombre, el RUT y el número de ficha van cifrados con `RCE_LLAVE_IDENTIDAD`, y los reingresos
> se buscan con `RCE_LLAVE_HUELLA_RUT`. Las dos viven solo en el `.env`, y **ningún respaldo las incluye** (el 1b deja
> el `.env` fuera a propósito). Si se pierde el servidor y no hay copia, el respaldo se restaura pero **los nombres y
> RUT no se recuperan**. No hay comando para cambiarlas.

Dónde está la copia: según Manuel (12-dic-2026), en su gestor de contraseñas. **HUECO, lo completa Manuel** (sin
escribir aquí ningún valor):

- Gestor y nombre de la entrada: `________`
- Quién más puede abrirla si él no está: **Diego** (decisión de Manuel, 18-dic-2026). Para que valga si se pierde el
  servidor, Diego necesita su propia copia de las dos llaves de identidad **y** de la llave privada de age, y comparar
  las de identidad igual que arriba. Al 18-dic esa entrega no está registrada.
- Fecha en que se abrió la copia y se comparó con el `.env`: **18-dic-2026**, las dos iguales (comienzo del sha256:
  identidad `36f94eb69e5c`, huella del RUT `4958f7ec6d64`). Ese día la del RUT **no** estaba en el gestor (había un
  valor de 20 caracteres) y se cargó desde el servidor sin mostrarla: `ssh … | tr -d '\n' | pbcopy`, pegar y luego
  `pbcopy < /dev/null`. Se repite si alguna vez cambia el `.env`.

Para comparar sin mostrar los valores, cada lado imprime solo el comienzo de su sha256. En el servidor:

```bash
ssh kaptus-hosting "for v in RCE_LLAVE_IDENTIDAD RCE_LLAVE_HUELLA_RUT; do echo \$v \$(sed -n \"s/^\$v=//p\" ~/kaptus-app/.env | tr -d '\n' | sha256sum | cut -c1-12); done"
```

En el Mac, una vez por llave: se pega la copia del gestor y se aprieta Enter (no se ve ni queda en el historial). Debe
dar lo mismo; si en el `.env` el valor va entre comillas, se pega con ellas:

```bash
read -rs L && printf '%s' "$L" | shasum -a 256 | cut -c1-12; unset L
```

### 0.6 Llave pública de age — Manuel

La pareja de llaves se genera en el Mac según `RESTAURAR.md` («Preparación»). La privada **nunca** sale del Mac.
La pública no es secreta y el agente puede verla.

```bash
ssh kaptus-hosting "mkdir -p ~/kaptus-respaldo && chmod 700 ~/kaptus-respaldo"
```

```bash
scp ~/kaptus-llave-publica.txt kaptus-hosting:kaptus-respaldo/llave-publica.txt
```

**El PR de la llave fijada va antes del primer respaldo.** Manuel copia `~/kaptus-llave-publica.txt` a
`servidor/despliegue/kaptus-respaldo.age.pub` y lo sube con un PR (rama `feature/…` desde `develop`, release a
`main`). Mientras ese archivo no esté en el código desplegado, `kaptus_respaldo` falla sin respaldar nada (también
con `--solo-local`).

Comprobación (agente), una vez desplegado el código que trae la llave fijada:

```bash
diff <(ssh kaptus-hosting "grep '^age1' ~/kaptus-respaldo/llave-publica.txt") <(ssh kaptus-hosting "grep '^age1' ~/kaptus-app/despliegue/kaptus-respaldo.age.pub") && echo IGUALES
```

Salida esperada: `IGUALES`.

### 0.7 `~/kaptus-respaldo/rclone.conf` — Manuel

> **Host nuevo (11-dic-2026).** En la cuenta `kaptus` el remoto es `drive-kaptus:kaptus-respaldos-host-nuevo`
> (decisión de Manuel): la carpeta `kaptus-respaldos` la sigue escribiendo cada noche (03:45) el servidor de la
> cuenta vieja, y dos servidores no comparten carpeta. Donde este guion dice `drive-kaptus:kaptus-respaldos`, en
> el host nuevo se usa el valor de `KAPTUS_RESPALDO_REMOTO` del `.env`.
>
> **El alcance `drive.file` de Google va por proyecto, no por credencial.** Una credencial nueva creada en el
> mismo proyecto de Google ve también las carpetas de las otras credenciales de ese proyecto (visto con
> `rclone lsf`). Para separar de verdad los respaldos de otra app hace falta otro proyecto de Google.

Manuel lo crea en el Mac con `rclone config`. Es interactivo y lo hace con su cuenta de Google: remoto
`drive-kaptus`, tipo Google Drive. Se usa un archivo propio para que no viajen otros remotos:

```bash
rclone config --config ~/kaptus-rclone.conf
```

`use_trash = false` hace que lo rotado se borre de verdad y no quede ocupando cuota en la papelera de Drive. Como
el archivo tiene una sola sección, la línea se agrega al final:

```bash
printf 'use_trash = false\n' >> ~/kaptus-rclone.conf && chmod 600 ~/kaptus-rclone.conf
```

```bash
scp ~/kaptus-rclone.conf kaptus-hosting:kaptus-respaldo/rclone.conf
```

```bash
ssh kaptus-hosting "chmod 600 ~/kaptus-respaldo/rclone.conf" && rm ~/kaptus-rclone.conf
```

El remoto del Mac, que sirve para el ensayo de restauración, se configura aparte, como dice `RESTAURAR.md`.

Comprobación (agente). Se muestran los nombres de las secciones y la opción, sin el token:

```bash
ssh kaptus-hosting "grep -E '^\[|^use_trash' ~/kaptus-respaldo/rclone.conf"
```

Salida esperada: `[drive-kaptus]` y `use_trash = false`.

Crear la carpeta del remoto (agente con OK) y confirmar que el servidor llega a Drive:

```bash
ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf mkdir drive-kaptus:kaptus-respaldos && ~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf lsf drive-kaptus:kaptus-respaldos && echo LLEGA"
```

Salida esperada: `LLEGA` (la carpeta está vacía).

### 0.8 Carpetas de datos — agente con OK

```bash
ssh kaptus-hosting "mkdir -p ~/kaptus-data/tmp ~/kaptus-data/predeploy ~/kaptus-data/paquetes && chmod 700 ~/kaptus-data ~/kaptus-data/tmp ~/kaptus-data/predeploy ~/kaptus-data/paquetes && stat -c '%a %n' ~/kaptus-data ~/kaptus-data/tmp ~/kaptus-data/predeploy ~/kaptus-data/paquetes"
```

Salida esperada: cuatro líneas que empiezan con `700`.

### 0.9 Permisos de los secretos — agente (sin ver el contenido)

```bash
ssh kaptus-hosting "stat -c '%a %n' ~/kaptus-app/.env ~/.my.cnf ~/kaptus-respaldo/rclone.conf"
```

Salida esperada:

```text
600 /home/kaptus/kaptus-app/.env
600 /home/kaptus/.my.cnf
600 /home/kaptus/kaptus-respaldo/rclone.conf
```

Si alguno no dice `600`, se detiene y Manuel lo corrige con `chmod 600`.

### 0.10 Charset de la base a `utf8mb4` — agente con OK, antes del primer `migrate`

Por qué: la base nace en `latin1` (0.1). Las migraciones `tens.0004/0005/0006` convierten a `utf8mb4_nopad_bin`
solo las tablas `tens_*`; las de `auth`, `contenttypes`, `sessions`, `otp_totp`, `coordinacion` y
`django_migrations` heredan el charset de la base. Con la conexión en `utf8mb4` y `STRICT_TRANS_TABLES`
(`servidor/kaptus/settings.py`), un carácter fuera de `latin1` en esas tablas haría fallar la escritura. El CI no lo
ve porque su base de pruebas nace en `utf8mb4`.

Por qué `utf8mb4_unicode_520_ci`: es estable, existe también en MySQL y no ata una restauración a MariaDB 11.4. Las
tablas `tens_*` pasan igual a la binaria en sus migraciones.

Si el 0.5 dejó la credencial en `~/kaptus-respaldo/my.cnf` (porque ya existía un `~/.my.cnf`), aquí se usa ese
archivo en `--defaults-file`, igual que deberían usarlo el 0.1 y el 0.9. El archivo lo crea Manuel (600) y
nunca se muestra.

(a) Comprobación de solo lectura, la base no tiene tablas:

```bash
ssh kaptus-hosting "mariadb --defaults-file=\$HOME/.my.cnf $B -N -e 'SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()'"
```

Salida esperada: `0`. Si sale otro número, se detiene: la base ya tiene tablas y el cambio no se hace a ciegas.

(b) Con OK de Manuel, el cambio y su verificación:

```bash
ssh kaptus-hosting "mariadb --defaults-file=\$HOME/.my.cnf $B -e 'ALTER DATABASE $B CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_520_ci'"
```

```bash
ssh kaptus-hosting "mariadb --defaults-file=\$HOME/.my.cnf $B -N -e 'SELECT @@character_set_database, @@collation_database'"
```

Salida esperada: `utf8mb4	utf8mb4_unicode_520_ci`. Si sale otra cosa, se detiene y no se corre el Paso 6.

---

## Despliegue (cada vez)

### Antes del Paso 1: el paquete (en el Mac)

```bash
cd ~/Developer/RCE-ALMA && git fetch origin && git rev-parse --short origin/main
```

Esa salida es `$C`. Se define en la terminal, junto con la fecha del despliegue:

```bash
C=<commit corto de arriba>; F=$(date +%Y-%m-%d_%H%M%S); echo "$C $F"
```

```bash
cd ~/Developer/RCE-ALMA && git merge-base --is-ancestor "$C" origin/main && echo EN_MAIN
```

Salida esperada: `EN_MAIN`. Si no sale, se detiene: solo se despliega lo mergeado en `main`.

**Con la pantalla del RCE (`/rce/`).** El paquete la lleva solo si se indica `RCE_KINE_DIR`: un repo de Diego que tenga
el commit anotado en `servidor/rce/pantalla/diego/HUELLA`. El Paso 4 borra el código anterior, así que un paquete armado
sin `RCE_KINE_DIR` deja `/rce/` en 503, aunque antes funcionara.

```bash
mkdir -p ~/kaptus-paquetes && cd ~/Developer/RCE-ALMA && RCE_KINE_DIR=~/Developer/rce-kine-7-33 bash servidor/despliegue/empaquetar.sh "$C" ~/kaptus-paquetes
```

El guion lee ese commit con `git show` y compara su sha256 con HUELLA; si no calza, no escribe el paquete.

Salida esperada:

```text
Paquete: /Users/<usuario>/kaptus-paquetes/kaptus-<C>.tar.gz
Suma:    /Users/<usuario>/kaptus-paquetes/kaptus-<C>.tar.gz.sha256
Versión: <C>
```

```bash
tar -tzf ~/kaptus-paquetes/kaptus-$C.tar.gz | grep -cE '(^|/)(\.env|[^/]*\.sqlite3|\.venv|__pycache__)(/|$)' || true
```

Salida esperada: `0`. La única coincidencia permitida sería `.env.example`, que este patrón no cuenta.

```bash
tar -tzf ~/kaptus-paquetes/kaptus-$C.tar.gz | grep -c '^servidor/rce/pantalla/diego/index.html$'
```

Salida esperada: `1`. Con `0`, el paquete no lleva la pantalla del RCE.

### Paso 1. Respaldo previo de la base y del código

**1a. Base** (`kaptus_respaldo --solo-local`: el volcado se comprueba y se cifra con la llave pública, y queda
en `~/kaptus-data/predeploy/`, sin subir ni rotar nada):

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py kaptus_respaldo --solo-local"
```

Salida esperada, una línea por base: `Respaldo local: /home/kaptus/kaptus-data/predeploy/AAAA-MM-DD_HHMMSS.sql.gz.age (N
bytes cifrados).` y, con `DATABASE_RCE_URL` cargada, la de la clínica: `…/predeploy/rce-AAAA-MM-DD_HHMMSS.sql.gz.age`.
Si sale con error, se detiene: sin respaldo **de las dos** no se despliega (el error dice cuál falló; la otra queda
igual). Este paso lo corre el código **ya instalado**: si es anterior al respaldo de la clínica, imprime solo la primera
línea, y el de la clínica se toma apenas termine ese despliegue, con el mismo comando.

**En el primer despliegue se salta el 1a.** La base está vacía (sin tablas, no hay nada que respaldar), y
`kaptus_respaldo` fallaría porque todavía no hay código instalado ni tablas. Se dice en el informe que se saltó.
Desde el segundo despliegue, el 1a es obligatorio, y además necesita que la llave fijada (0.6) ya esté en el
código instalado.

**1b. Código** (**sin** `.env`: ningún respaldo deja secretos en claro; el `.env` no se toca al desplegar ni al
volver atrás. Queda en una carpeta 700 y el archivo en 600):

```bash
ssh kaptus-hosting "umask 077 && tar --exclude='kaptus-app/.env' --exclude='kaptus-app/.env.*' -czf ~/kaptus-data/predeploy/codigo-$F.tar.gz -C ~ kaptus-app && ls -l ~/kaptus-data/predeploy/codigo-$F.tar.gz && tar -tzf ~/kaptus-data/predeploy/codigo-$F.tar.gz | grep -c '^kaptus-app/\.env' || true"
```

Salida esperada: el archivo, con permisos `-rw-------` y tamaño mayor que 0, y `0`: no va adentro el `.env` ni
ninguna copia suya (`.env.antes-…`, `.env.con-…`). También queda fuera `.env.example`, que viene en el paquete. El
16-dic-2026 el 1b solo excluía `.env` y metió en claro tres copias que Manuel había dejado en `~/kaptus-app`.
**Se anota la ruta completa que imprime `ls`**: «Volver atrás» la usa tal cual, sin depender de `$F`. En el primer
despliegue respalda solo la plantilla del selector, y también se corre.

Los demás respaldos tampoco llevan secretos en claro: la base va cifrada con age (1a) y el respaldo del crontab
(más abajo) trae solo el correo del `MAILTO`, en una carpeta 700 y con permisos 600.

### Paso 2. Subir el paquete

```bash
scp ~/kaptus-paquetes/kaptus-$C.tar.gz ~/kaptus-paquetes/kaptus-$C.tar.gz.sha256 kaptus-hosting:kaptus-data/paquetes/
```

Salida esperada: dos líneas de avance de `scp` al 100 %, sin errores.

### Paso 3. Comprobar la suma

```bash
ssh kaptus-hosting "cd ~/kaptus-data/paquetes && sha256sum -c kaptus-$C.tar.gz.sha256"
```

Salida esperada: `kaptus-<C>.tar.gz: OK`. Cualquier otra cosa detiene el despliegue.

### Paso 4. Extraer sobre `~/kaptus-app` conservando `.env`

Primero se vacía la raíz de la app, salvo `.env` (y todo `.env*`: `.env.example` lo pisa el paquete), `tmp`,
`public` y los logs de Passenger. Así no quedan módulos
ni migraciones viejas que el commit nuevo ya no trae. El respaldo 1b permite volver atrás.

**4a.0 Copias del `.env` en la app** (no borra nada). Las copias de secretos no viven en `~/kaptus-app`: el 4b y
«Volver atrás» ya no las borran, pero ahí quedan al alcance de cualquier respaldo o paquete.

```bash
ssh kaptus-hosting "find ~/kaptus-app -mindepth 1 -maxdepth 1 -name '.env*' ! -name .env ! -name .env.example -print | grep . && echo DETENER || echo SIN_COPIAS_ENV"
```

Salida esperada: `SIN_COPIAS_ENV`. Si dice `DETENER`, con OK de Manuel se mueven, sin abrirlas, a
`~/kaptus-respaldo/env-anteriores/` (carpeta 700, archivos 600) y se repite. Si el 1b ya se corrió con una versión
anterior de este guion, se rehace y se borra el que las tenga (`tar -tzf … | grep '^kaptus-app/\.env'`).

**4a. Ver qué se va a borrar** (no borra nada):

```bash
ssh kaptus-hosting "find ~/kaptus-app -mindepth 1 -maxdepth 1 ! -name '.env*' ! -name tmp ! -name public ! -name '*.log' -print"
```

Salida esperada: solo código de la versión anterior (`manage.py`, `passenger_wsgi.py`, `conftest.py`, `kaptus`,
`tens`, `coordinacion`, `movil`, `rce`, `pulse`, `despliegue`, `paridad`, `requirements.txt`,
`requirements-dev.txt`, `VERSION`, `LEEME.md`, `pytest.ini`; lista vista el 16-dic-2026). En el primer despliegue, solo el `passenger_wsgi.py` de plantilla. Si aparece algo distinto, se
detiene.

**4b. Borrar y extraer:**

```bash
ssh kaptus-hosting "find ~/kaptus-app -mindepth 1 -maxdepth 1 ! -name '.env*' ! -name tmp ! -name public ! -name '*.log' -exec rm -rf {} + && tar -xzf ~/kaptus-data/paquetes/kaptus-$C.tar.gz -C ~/kaptus-app --strip-components=1 && cat ~/kaptus-app/VERSION && stat -c '%a %n' ~/kaptus-app/.env"
```

Salida esperada: `<C>` y `600 /home/kaptus/kaptus-app/.env`.

### Paso 5. Dependencias en el virtualenv del selector

```bash
ssh kaptus-hosting 'MYSQLCLIENT_CFLAGS="$(mysql_config --cflags)" MYSQLCLIENT_LDFLAGS="-L/usr/lib64 -Wl,-rpath,/usr/lib64 -lmariadb" ~/virtualenv/kaptus-app/3.13/bin/pip install -q -r ~/kaptus-app/requirements.txt && ~/virtualenv/kaptus-app/3.13/bin/pip check'
```

Salida esperada: `No broken requirements found.` La primera vez compila `mysqlclient`, que tarda. Las dos variables
`MYSQLCLIENT_CFLAGS`/`MYSQLCLIENT_LDFLAGS` son obligatorias: el `pkg-config` del servidor está roto (es un envoltorio que
llama a `rpm`, que no existe; comprobado el 9-dic-2026) y `mysqlclient` 2.2 solo se salta `pkg-config` si recibe ambas;
`mysql_config` 11.4.13 y `/usr/include/mysql/mysql.h` sí existen.

**Por qué `-Wl,-rpath,/usr/lib64` y no `$(mysql_config --libs)`** (visto en el primer despliegue, 9-dic-2026): las
cabeceras son de MariaDB Connector/C 3.4.10, pero `/etc/ld.so.conf.d/mysqlclient18-x86_64.conf` (del hosting, no se
toca) pone primero `/usr/lib64/mysqlclient-compat/libmariadb.so.3`, una copia vieja (10.5.5). Compilado sin `rpath`,
`mysqlclient` carga esa y los tipos de columna no calzan: todo llega como DECIMAL y `migrate` cae antes de crear
tablas con `decimal.InvalidOperation: [<class 'decimal.ConversionSyntax'>]`. Con el `rpath`, la ruta queda dentro
del módulo y vale igual para Passenger, el cron y SSH. Comprobación (solo lectura):

```bash
ssh kaptus-hosting 'ldd ~/virtualenv/kaptus-app/3.13/lib64/python3.13/site-packages/MySQLdb/_mysql*.so | grep libmariadb'
```

Salida esperada: `libmariadb.so.3 => /usr/lib64/libmariadb.so.3`. Si dice `mysqlclient-compat`, se detiene y se
recompila solo `mysqlclient` con las mismas variables y
`pip install --force-reinstall --no-cache-dir --no-binary mysqlclient mysqlclient==<versión>`, con la versión que
muestra `pip show mysqlclient`.

### Paso 6. Migraciones y chequeo de despliegue

**Extraer (Paso 4), dependencias y migrar las dos bases van seguidos, sin pausa.** Entre medio, todo proceso que arranque
corre el código nuevo sobre la base vieja: sin la `rce.0009`, todo `sincronizar` del celular responde error y no guarda nada (la app lo deja en su cola y lo
reintenta); sin la `rce.0010`, tampoco entran los egresos del celular y `/salud` dice `"bitacora": "sin_repuesto"`;
sin la `coordinacion.0004`, nadie puede entrar a Coordinación desde `/rce/` ni usarla. Si va a haber una pausa (p. ej. por el ensayo de la migración), antes de extraer se enciende `RCE_SOLO_LECTURA=1` en el `.env`
(Manuel) y se reinicia, y se apaga después del Paso 6: así el celular recibe OCUPADO_REINTENTAR.

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate --noinput"
```

Salida esperada: en el primer despliegue, una lista de `Applying … OK` que termina en
`tens.0006_pertenencia`, o en la última migración que traiga el commit. Las siguientes veces,
`No migrations to apply.` o solo las migraciones nuevas del cambio. En el primer despliegue, antes de esto tiene
que estar hecho el 0.10 (base en `utf8mb4`).

Si falla una de las migraciones con conversión de colación (`0004`, `0005`, `0006`: `RunPython` con
`atomic=False`) después de crear su tabla, no se puede repetir sin arreglo a mano, porque MariaDB no deshace el DDL.
Se detiene, **no se reintenta**, y antes de volver a migrar se deja la base como estaba: desde el segundo despliegue,
restaurándola con el respaldo del Paso 1a; en el primero (que se salta el 1a y la base estaba vacía), o en
cualquiera de los dos si basta con eso, borrando la tabla a medias con OK de Manuel.

**La base clínica se migra aparte:** el comando de arriba no la toca. Primero, solo lectura, qué falta aplicar:

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate rce --database rce --plan"
```

Salida esperada: `No planned migration operations.` (no hay nada que hacer, se sigue), o la lista de las migraciones
`rce.000N_…` que trae el commit. Si lista otra cosa, o una que el commit no trae, se detiene.

Si hay pendientes, valen los mismos portones que para la otra base: el respaldo del Paso 1a **con su línea `rce-…`**, el
ensayo de esa migración antes, sobre una copia restaurada (`RESTAURAR.md`, «La base clínica», con el código nuevo), y el
OK de Manuel. Si el ensayo falla, no toca producción. Recién entonces:

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate rce --database rce --noinput"
```

Salida esperada: un `Applying rce.000N_… OK` por cada una de la lista, y el `--plan` repetido dice `No planned migration
operations.` Si falla a medias, no se reintenta: MariaDB no deshace el DDL. Se detiene y se avisa, igual que arriba.
Mientras falte una tabla, `kaptus_respaldo` sale con error para la clínica y la nombra.

Comprobación de solo lectura después del `migrate`, ninguna tabla fuera de `utf8mb4`:

```bash
ssh kaptus-hosting "n=\$(mariadb --defaults-file=\$HOME/.my.cnf $B -N -e \"SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_COLLATION NOT LIKE 'utf8mb4%'\") && test \"\$n\" = 0 && echo SIN_TABLAS_FUERA_DE_UTF8MB4 || { echo \"DETENER: \$n tablas fuera de utf8mb4\"; mariadb --defaults-file=\$HOME/.my.cnf $B -N -e \"SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_COLLATION NOT LIKE 'utf8mb4%'\"; false; }"
```

Salida esperada: `SIN_TABLAS_FUERA_DE_UTF8MB4`. Si dice `DETENER`, lista las tablas, sale con error y se detiene el
despliegue.

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py check --deploy"
```

Salida esperada: **solo** estos dos avisos, que son deliberados (HSTS sin subdominios ni lista de precarga). Sin
`INCLUDE_SUBDOMAINS`, el HSTS de la app solo ata a `kaptus.kaironda.com`, no a hosts que cuelguen de él; a
`kaironda.com` y a sus otros subdominios nunca los alcanza, porque HSTS no sube al dominio padre. **Riesgo del
préstamo:** `SECURE_HSTS_SECONDS` es un año (`settings.py`); si el subdominio vuelve a Kaironda o su certificado
falla, los navegadores que ya visitaron la app solo aceptan HTTPS en `kaptus.kaironda.com` y no dejan saltar el aviso de
certificado (el sitio queda inaccesible, no solo forzado a HTTPS), durante un año contado desde la última visita
(el plazo se renueva en cada una). Cambiar el
plazo es una decisión de Manuel, no de este guion:

```text
?: (security.W005) You have not set the SECURE_HSTS_INCLUDE_SUBDOMAINS setting to True. …
?: (security.W021) You have not set the SECURE_HSTS_PRELOAD setting to True. …
System check identified 2 issues (0 silenced).
```

Cualquier otro aviso o error (`ImproperlyConfigured`, `security.W0xx` distinto) detiene el despliegue.

### Paso 7. Reiniciar la app

```bash
ssh kaptus-hosting "mkdir -p ~/kaptus-app/tmp && touch ~/kaptus-app/tmp/restart.txt && ls -l ~/kaptus-app/tmp/restart.txt"
```

Salida esperada: el archivo, con la hora de ahora.

### Paso 8. Salud con la versión nueva

```bash
curl -sS https://$D/salud
```

Salida esperada (las horas varían):

```json
{"ok": true, "base": "ok", "version": "<C>", "censoEn": null, "respaldoEn": null, "respaldo": "falta", "servidorEn": "2026-12-…Z", "bitacora": "ok"}
```

`respaldoEn` es la hora del respaldo **más viejo** entre las bases (TENS y clínica), y `null` si a alguna le falta.
`respaldo` dice `ok`, `falta` o `viejo` (más de 26 horas). Recién montada la base clínica dice `falta` hasta el primer
respaldo nocturno. Ninguno de los dos cambia `ok`, y un respaldo atrasado no es una caída. `bitacora` tiene que decir `ok`.

`version` tiene que ser igual a `$C`, y `ok` tiene que ser `true`. Si sale `"version": "desconocida"`, falta
`VERSION`. Si sale `503` o `"base": "falla"`, la base no contesta. En los dos casos se detiene.
Si `/salud` responde `301` hacia sí misma (o `curl` informa un bucle de redirección), también se detiene: es el bucle
de HTTPS descrito en [Comprobaciones de IP y HTTPS](#comprobaciones-de-ip-y-https-kaptus_ip_cabecera-kaptus_https_cabecera).
Manuel ajusta `KAPTUS_HTTPS_CABECERA` en el `.env` (el agente no lo toca), se reinicia (Paso 7) y se repite este paso. Si hay logs de
Passenger, se miran sin mostrar el `.env`: `ssh kaptus-hosting "ls -l ~/kaptus-app/*.log && tail -50 ~/kaptus-app/stderr.log"`.
El nombre del log **no se verificó**.

### Paso 9. Comprobar el efecto prometido

Se mira en producción lo que el cambio prometía: la pantalla, la respuesta o el comando que cambió. Lo que no se
pueda ver se dice como tal en el informe. En el **primer despliegue**, el efecto prometido es este:

```bash
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' https://$D/coordinacion/entrar
```

Salida esperada: `200 ` (sin redirección). Además, se pasan las «Comprobaciones de IP y HTTPS» de más abajo.

**Si el paquete lleva la pantalla del RCE:**

```bash
P=$(curl -sS -w '\n%{http_code}' https://$D/rce/); printf '%s\n' "$P" | tail -n 1; printf '%s\n' "$P" | grep -oE 'name="rce-version" content="[^"]*"|id="rce-adaptador-cfg"|rceCoordCodigo' | sort -u | grep . || printf '%s\n' "$P" | head -n 5 | cut -c1-300
```

Salida esperada: `200`; y tres líneas: la versión de Diego (hoy `7.33-talla-identificacion`), `rce-adaptador-cfg` y
`rceCoordCodigo`. Si la página no es la del RCE, en lugar de esas tres sale lo que respondió el servidor. Un `503` dice ahí el
motivo: «falta la copia congelada» (el paquete se armó sin `RCE_KINE_DIR`),
«la huella no calza» o «sin base clínica». Entrar con correo y PIN, y a Coordinación con el código de 6 dígitos, lo prueba
una persona con su propia cuenta: el agente no escribe claves.

**Al cerrar:**

```bash
ssh kaptus-hosting "rm -f ~/kaptus-data/paquetes/kaptus-$C.tar.gz ~/kaptus-data/paquetes/kaptus-$C.tar.gz.sha256" && rm -f ~/kaptus-paquetes/kaptus-$C.tar.gz ~/kaptus-paquetes/kaptus-$C.tar.gz.sha256
```

Los respaldos de `~/kaptus-data/predeploy/` se conservan (la base va cifrada). El estado se informa con exactitud:
«desplegado en producción» solo cuando el efecto se comprobó.

---

## Volver atrás

Si un paso del despliegue falla después del Paso 4, el agente **se detiene, avisa a Manuel y después vuelve
atrás** (el código; la base y las migraciones, solo con su OK).

**Código.** Se usa el tar del Paso 1b, que trae la versión anterior sin `.env`; el `.env` actual se conserva.
`T` es la **ruta completa** que se anotó en el 1b (no se arma con `$F`, que puede venir vacío o de otra terminal).
Se define y se comprueba en el Mac:

```bash
T=/home/kaptus/kaptus-data/predeploy/codigo-<fecha anotada>.tar.gz; echo "$T"
```

Primero se comprueba el tar, **sin borrar nada**. Si esto no imprime `TAR_OK`, se detiene: sin un tar legible no
se borra el código actual.

```bash
ssh kaptus-hosting "test -s '$T' && tar -tzf '$T' >/dev/null && tar -tzf '$T' | grep -qx 'kaptus-app/manage.py' && echo TAR_OK"
```

Salida esperada: `TAR_OK`. Si falta `kaptus-app/manage.py`, el tar es del **primer despliegue** (solo la plantilla
del selector): no hay versión anterior a la que volver. En ese caso no se borra ni se extrae nada; se avisa a
Manuel y la app queda como está (o, con su OK, se detiene con `cloudlinux-selector stop`) hasta corregir.

Recién con `TAR_OK`, borrar y extraer (la comprobación se repite en la misma línea, por si acaso):

```bash
ssh kaptus-hosting "test -s '$T' && tar -tzf '$T' >/dev/null && find ~/kaptus-app -mindepth 1 -maxdepth 1 ! -name '.env*' ! -name tmp ! -name public ! -name '*.log' -exec rm -rf {} + && tar -xzf '$T' -C ~ --exclude=kaptus-app/.env && cat ~/kaptus-app/VERSION && stat -c '%a %n' ~/kaptus-app/.env"
```

Salida esperada: el commit corto de la versión anterior y `600 /home/kaptus/kaptus-app/.env`.

```bash
ssh kaptus-hosting "~/virtualenv/kaptus-app/3.13/bin/pip install -q -r ~/kaptus-app/requirements.txt && touch ~/kaptus-app/tmp/restart.txt"
```

```bash
curl -sS https://$D/salud
```

Salida esperada: `version` igual a la versión anterior y `ok: true`.

**Migraciones.** Si el despliegue fallido ya aplicó una migración nueva, el código viejo corre sobre el esquema
nuevo. Revertirla (`manage.py migrate tens <anterior>`) cambia datos en la base viva, así que necesita el OK de
Manuel. Si no hay OK, se informa el estado exacto y se espera. En la base clínica es `manage.py migrate rce <anterior>
--database rce`, con el mismo OK, y **antes** de volver al código viejo (que no trae la migración). La `rce.0008` solo
agrega la tabla `rce_x_egreso_aplicado`: el código anterior funciona con ella puesta, así que no hace falta revertirla.
La `rce.0009` agrega dos columnas que admiten vacío a `rce_x_pendiente_rce` (quién subió lo que espera): tampoco.
La `rce.0010` agrega la tabla `rce_x_bitacora_repuesto`: tampoco; pero el código anterior no la lee, así que **antes** de
volver a él se vacía con `manage.py rce_bitacora_repuesto --traspasar` (debe decir `Repuesto vacío`). Si no se vacía porque
la bitácora normal está rota, **no se vuelve al código anterior**: con él nadie podría guardar. Primero se repara la normal.
Si quedan líneas con la normal sana (`por_traspasar`), se puede volver con el OK de Manuel: no se pierden, siguen en la
tabla y entran al regresar al código nuevo; mientras tanto no se ven, y un egreso deshecho que esté ahí no cuenta. En ningún
caso se revierte la `rce.0010` con líneas adentro: borraría la tabla.
La `rce.0011` agrega la tabla `rce_x_equipo_en_django`: tampoco; pero el código anterior **no mira la marca**: con él puesto no se
corre `rce_trasladar`. Revertir la `rce.0011` borra la marca: después del corte no se revierte.
La `coordinacion.0004` (base `default`, la aplica el primer `migrate` del Paso 6) agrega a las sesiones de Coordinación la
columna `persona`, que admite vacío: tampoco hace falta revertirla, pero el código anterior **no mira de quién es la sesión**.
Al instalarla, las sesiones de Coordinación abiertas dejan de valer y hay que volver a entrar con clave y código. Para
revertirla: `manage.py migrate coordinacion 0003`, antes de volver al código viejo; no pierde datos clínicos.

**Base.** Se restaura **solo con el OK explícito de Manuel**, y antes se ensaya sobre una copia siguiendo
`RESTAURAR.md` (opción A en el Mac, u opción B en una base `kaptus_ensayo` con un usuario propio). El
respaldo que se usa es el del Paso 1a (`~/kaptus-data/predeploy/AAAA-MM-DD_HHMMSS.sql.gz.age`, se baja con `scp`
y se descifra en el Mac, donde está la llave privada); el de la base clínica es el mismo nombre con `rce-` adelante y se
restaura aparte («La base clínica» en `RESTAURAR.md`), solo la base que haga falta. Si el ensayo falla, ese respaldo no toca producción. La
carga sobre la base viva se hace después de un nuevo OK, con el comando que se acuerde en el chat. Al terminar se
borran las copias descifradas.

---

## Instalación del crontab (portón: OK de Manuel)

Se agregan las 3 tareas de `despliegue/crontab.txt` (ya están en `~/kaptus-app/despliegue/crontab.txt` después
de desplegar). Las líneas que ya tenga la cuenta (`$P` tareas en el 0.0), `CRON_TZ` y `MAILTO` no se tocan. El crontab nunca se imprime entero en el
chat, porque trae el correo del `MAILTO`.

Los conteos que siguen cuentan **tareas** (líneas que empiezan con un horario o con `@`), no variables ni
comentarios. Se imprimen solo números.

**1. Respaldo del crontab actual y piso de tareas.** El piso es `$P`, las tareas que el 0.0 contó en la cuenta
(en la cuenta vieja eran las 6 de Kaironda; en la cuenta nueva se espera 0). Si el respaldo trae menos de `$P`
tareas (por ejemplo, un `crontab -l` vacío por error), el comando sale con error y **se detiene**: instalar encima
borraría esas tareas. Una cuenta sin crontab hace fallar `crontab -l`; por eso se toma como vacío y manda el piso.

```bash
ssh kaptus-hosting "umask 077 && (crontab -l 2>/dev/null || true) > ~/kaptus-data/crontab-antes-$F.txt && N=\$(grep -cE '^[[:space:]]*([0-9*@])' ~/kaptus-data/crontab-antes-$F.txt || true) && echo tareas_antes=\$N && test \$N -ge $P && echo PISO_OK"
```

Salida esperada: `tareas_antes=<P>` (o el número que tenga hoy, nunca menos de `$P`) y `PISO_OK`. Se anota el número.

**2. Comprobar que Kaptus no está ya:**

```bash
ssh kaptus-hosting "grep -c 'kaptus_' ~/kaptus-data/crontab-antes-$F.txt || true"
```

Salida esperada: `0`. Si da más que `0`, se detiene: ya hay tareas de Kaptus, y agregarlas otra vez las
duplicaría.

**3. Agregar:**

```bash
ssh kaptus-hosting "(cat ~/kaptus-data/crontab-antes-$F.txt; cat ~/kaptus-app/despliegue/crontab.txt) | crontab -"
```

Salida esperada: nada.

**4. Conteos y diff de antes y después.** Las tareas que no son de Kaptus tienen que ser exactamente las de antes,
y cada tarea de Kaptus tiene que estar una sola vez:

```bash
ssh kaptus-hosting "crontab -l > ~/kaptus-data/crontab-despues-$F.txt && chmod 600 ~/kaptus-data/crontab-despues-$F.txt && echo otras_antes=\$(grep -E '^[[:space:]]*([0-9*@])' ~/kaptus-data/crontab-antes-$F.txt | grep -vc 'kaptus_') otras_despues=\$(grep -E '^[[:space:]]*([0-9*@])' ~/kaptus-data/crontab-despues-$F.txt | grep -vc 'kaptus_') && for t in kaptus_minuto kaptus_noche kaptus_respaldo; do echo \$t=\$(grep -E '^[[:space:]]*([0-9*@])' ~/kaptus-data/crontab-despues-$F.txt | grep -c \$t); done"
```

Salida esperada: `otras_antes=N otras_despues=N` con el **mismo** N que `tareas_antes`, y `kaptus_minuto=1`,
`kaptus_noche=1`, `kaptus_respaldo=1`. Cualquier diferencia (menos tareas de otras apps, o una tarea de Kaptus
duplicada) detiene el guion: se avisa a Manuel y después se vuelve atrás con
`crontab ~/kaptus-data/crontab-antes-$F.txt`.

```bash
ssh kaptus-hosting "diff ~/kaptus-data/crontab-antes-$F.txt ~/kaptus-data/crontab-despues-$F.txt"
```

Salida esperada: solo líneas `>` con el contenido de `crontab.txt` (comentarios y las 3 tareas `kaptus_minuto`,
`kaptus_noche` y `kaptus_respaldo`), y ninguna línea `<`. Si aparece una `<`, se avisa a Manuel y después se
vuelve atrás con `crontab ~/kaptus-data/crontab-antes-$F.txt`.

**5. El minuto corre:** a los 2 minutos,

```bash
ssh kaptus-hosting "tail -5 ~/kaptus-data/cron.log; ls -l ~/kaptus-data/cron.log"
```

Salida esperada: el log existe y no trae un `Traceback`. `kaptus_respaldo` corre a las 03:45 y necesita la llave
fijada (0.6) en el código desplegado. Sin ella, falla en voz alta y llega el correo del cron.

---

## Comprobaciones de IP y HTTPS (`KAPTUS_IP_CABECERA`, `KAPTUS_HTTPS_CABECERA`)

Se hacen en el primer despliegue (Paso 5 del brief de la Tarea 9) y cada vez que cambie algo de LiteSpeed. Las
dos variables empiezan vacías en `.env`. Si hay que fijarlas, **lo hace Manuel** en `.env`. Después se reinicia
(Paso 7) y se repite la comprobación.

### HTTPS sin bucle de redirección

```bash
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' https://$D/coordinacion/entrar
```

Salida esperada: `200 `. Si sale `301 https://$D/coordinacion/entrar`, la misma dirección
por HTTPS, es un bucle: Django no ve que la petición llegó cifrada. Manuel pone
`KAPTUS_HTTPS_CABECERA=HTTP_X_FORWARDED_PROTO=https`, se reinicia y se repite.

```bash
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' http://$D/salud
```

Salida esperada: `301 https://$D/salud`. HTTP tiene que mandar a HTTPS.

```bash
curl -sSI https://$D/salud | grep -i '^strict-transport-security'
```

Salida esperada: `strict-transport-security: max-age=31536000`. Django lo manda solo si ve HTTPS.

### IP del cliente (la que anota `limite`)

Toda petición a la API cuenta una fila `p:o:<origen>` en `Intento`, con el mismo origen que anotaría la auditoría
`limite`. Se manda una petición desde el Mac de Manuel (responde `LLAVE`, no cambia nada):

```bash
curl -sS -X POST https://$D/ -H 'Content-Type: text/plain' -d '{}'
```

Salida esperada: `{"ok": false, "error": "LLAVE"}`, o la forma equivalente.

Lectura de solo lectura de los orígenes de los últimos 5 minutos:

```bash
ssh kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py shell -c "from datetime import timedelta; from django.utils import timezone; from tens.models import Intento; print(sorted(set(Intento.objects.filter(clave__startswith=\"p:o:\", en__gte=timezone.now() - timedelta(minutes=5)).values_list(\"clave\", flat=True))))"'
```

Salida esperada: `['p:o:<IP pública del Mac de Manuel>']`, la misma que muestra su router o
`curl -sS https://ifconfig.me`. Si aparece `127.0.0.1`, `::1` o la IP del propio servidor, Django está viendo la
de LiteSpeed. En ese caso Manuel pone `KAPTUS_IP_CABECERA=X-Forwarded-For`, se reinicia y se repite.

**Con la cabecera puesta, prueba de falsificación** (foco 3: nadie debe poder elegir su origen):

```bash
curl -sS -X POST https://$D/ -H 'Content-Type: text/plain' -H 'X-Forwarded-For: 203.0.113.7' -d '{}'
```

Se repite la lectura de arriba. Salida esperada: sigue apareciendo **solo** la IP real del Mac, nunca
`p:o:203.0.113.7`. Si aparece `203.0.113.7`, LiteSpeed no agrega su propio valor al final: se detiene y se avisa,
porque con esa cabecera el límite por origen se puede saltar.

Las filas `p:o:` se borran solas a las 24 h (`kaptus_noche`).

---

## Cuentas de coordinación (Paso 6 del brief)

**Las corre Manuel en su terminal**, nunca el agente: la salida trae la semilla TOTP (QR y clave manual) o el
enlace con el token de invitación, y no debe quedar en un chat, un PR ni un registro. Se usa una terminal propia,
**no** el panel Terminal de la app de Claude (el agente puede leerlo).

Su cuenta (pide la contraseña dos veces y muestra el QR, que escanea con su app de autenticación):

```bash
ssh -t kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py kaptus_coordinacion_crear --correo <el de Manuel>'
```

La de Diego (imprime un enlace de un solo uso que vence en 24 h). Manuel se lo hace llegar a Diego por un canal
privado. Diego pone su contraseña y escanea **su** QR antes de que venza:

```bash
ssh -t kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py kaptus_coordinacion_crear --correo <el de Diego> --invitar'
```

Verificación (agente, solo lectura, solo conteos):

```bash
ssh kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py shell -c "from django.contrib.auth import get_user_model; from django_otp.plugins.otp_totp.models import TOTPDevice; us = [u for u in get_user_model().objects.filter(is_active=True) if u.has_perm(\"tens.administrar\")]; print(\"con_permiso\", len(us)); print(\"con_totp_confirmado\", sum(1 for u in us if TOTPDevice.objects.filter(user=u, confirmed=True).exists()))"'
```

Salida esperada, cuando Diego ya terminó:

```text
con_permiso 2
con_totp_confirmado 2
```

Antes de que Diego use el enlace, el TOTP confirmado da `1`.

---

## Instalación del vigía (Tarea 8) — Manuel

El vigía es un Apps Script en la cuenta de Google de Manuel. Cada 5 minutos pide `/salud`, anota en la hoja
«Sondas» y, si hay dos fallos seguidos, anota una fila en «Caídas» y manda un correo. Cuando el servidor vuelve,
manda otro correo. No guarda datos de pacientes.

1. En Google Drive, crear una **planilla nueva** (p. ej. «Kaptus vigía»).
2. En la planilla: **Extensiones → Apps Script**. El script tiene que quedar **vinculado** a esa planilla, porque
   el permiso es `spreadsheets.currentonly`: un proyecto suelto no puede escribir en ella.
3. En el editor, **Configuración del proyecto** (engranaje) → marcar «Mostrar el archivo de manifiesto
   "appsscript.json" en el editor».
4. Pegar los tres archivos del repo, cada uno en su archivo del mismo nombre, reemplazando todo su contenido:
   - `backend/kaptus-vigia/Logica.gs` (archivo nuevo `Logica`)
   - `backend/kaptus-vigia/Vigia.gs` (en el `Código.gs` inicial, renombrado a `Vigia`, o en uno nuevo; si queda
     `Código.gs` vacío, se borra)
   - `backend/kaptus-vigia/appsscript.json`
   Guardar.
5. **Configuración del proyecto → Propiedades del script → Agregar propiedad**: `URL_SALUD` =
   `https://$D/salud`, **sin barra final** (una redirección cuenta como caída).
6. En el editor, elegir la función `instalarDisparador` → **Ejecutar** → autorizar con la cuenta de Manuel. Pide
   la planilla actual, conexiones externas, enviar correo como él, disparadores y su correo. Se ejecuta una sola
   vez; si se corre de nuevo, no duplica el disparador.
7. Comprobar: en **Activadores** (reloj) aparece `vigiaSondear` cada 5 minutos, y a los 5 a 10 minutos hay una
   fila en la hoja «Sondas».

**Si ya estaba instalado antes del 14-dic-2026**, hay que volver a pegar `Logica.gs` y `Vigia.gs`: la versión anterior no
avisa que se está usando la bitácora de repuesto. La propiedad, el permiso y el disparador no cambian.

**Estado al 14-dic-2026:** todo indica que **no está instalado**: en los registros de visitas de `kaptus.kaironda.com` de
diciembre no hay ninguna consulta a `/salud` hecha por Apps Script (serían 288 al día), y en el Drive de Manuel no apareció una planilla «vigía».
Mientras no se instale, ni la caída ni el repuesto le avisan a nadie. El crontab tampoco tiene `MAILTO`: no se comprobó a dónde llega el correo del cron.

**Comprobar el aviso del repuesto sin romper nada** (manda un correo de prueba a Manuel: con su OK): en el editor, ejecutar una función de una línea,
`function probarAviso() { vigiaAvisarBitacora_({ tipo: "REPUESTO" }, new Date().toISOString()); }`, y borrarla.

---

## Si `/salud` dice `bitacora: repuesto`, `por_traspasar` o `sin_repuesto`

**`repuesto`: el equipo puede seguir guardando.** La bitácora normal no se deja escribir y las anotaciones van a la de
repuesto (LEEME, «Bitácora de repuesto»). `ok` sigue en `true`.

1. Qué hay y desde cuándo (solo lectura):

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_bitacora_repuesto"
```

2. Reparar la normal ese mismo día: la causa se busca como en el paso 1 y 2 de «`bitacora: falla`» (en el log, la marca
   es `BITACORA_REPUESTO` o `BITACORA_PRUEBA`). Si la causa también alcanza al repuesto, nadie podrá guardar.
3. No hay que traspasar a mano: `kaptus_minuto` lo hace cada minuto y deja en `~/kaptus-data/cron.log` cuántas líneas
   volvieron. `/salud` pasa a `por_traspasar` y en dos o tres minutos a `ok`.

**`por_traspasar`: la normal ya anda y quedan anotaciones por devolver.** Se puede guardar y no hay nada roto. Si en una hora
sigue igual, hay líneas que la normal no acepta. Se corre lo del punto 1 con `--traspasar`:
- `sin traspasar`: la normal no acepta esas líneas. El motivo (solo el tipo de error) está en el log, en `una línea de … no
  se pudo traspasar`. Con `ErrorDeIdentidad`, cambió la llave: se repone `RCE_LLAVE_IDENTIDAD` (la carga
  Manuel), y mientras tanto los egresos del celular esperan en la cola. Con otro tipo, se corrige en el código y se
  despliega: las líneas entran solas al minuto siguiente. No frenan a las nuevas ni tapan otra falla.
- `que no calzan`: lo copiado no quedó igual a lo anotado. La línea sigue en el repuesto y no se copia otra vez. Se avisa a Manuel.

**Nunca se borra ni se vacía la tabla del repuesto a mano:** es la única anotación de esos cambios.

**`sin_repuesto`:** la normal anda y la de repuesto no. Se puede guardar, pero sin red. Los egresos hechos en el celular
esperan en la cola, sin perderse, hasta que vuelva; los códigos errados esperan 24 horas y después no quedan anotados. Lo más probable es que falte la migración `rce.0010` (Paso 6).

## Si `/salud` dice `bitacora: falla`

Significa que no se puede escribir la bitácora del RCE (`AUDIT_LOG`, `MOVIL_AUDITORIA` o el registro de accesos) **ni la de
repuesto**. Como cada
cambio se guarda junto con su línea, **nadie puede guardar** en la pantalla ni en el celular. Se puede entrar y mirar, salvo
lo que entrega nombre o RUT si lo que falla es el registro de accesos. `/salud` responde 503 con `ok: false`, y el vigía
manda el correo de caída aunque el servidor conteste. `bitacora: null` es que no hay base clínica configurada, o que un proceso
recién partido encontró la base ocupada y aún no sabe (se repite al minuto).

1. Mirar qué falla (solo lectura; el log trae la acción y el tipo de error, sin datos). El nombre del log no se verificó:

```bash
ssh kaptus-hosting "grep -E 'BITACORA_FALLA|AUDIT_LOG_FALLO|MOVIL_AUDITORIA_FALLO' ~/kaptus-app/stderr.log | tail -20"
```

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate --check --database rce && echo AL_DIA"
```

2. Según el tipo: `OperationalError` suele ser la base (caída, sin espacio, usuario sin permiso de escribir: se mira en el
   panel); `ProgrammingError`, una tabla o columna que falta (si no salió `AL_DIA`, quedó una migración sin correr);
   `DataError`, un valor que no cabe. Nada se repara ni se borra a mano: un cambio de datos necesita el OK de Manuel.
3. Avisar a la unidad que anote en papel. Lo del celular queda en su cola y se reintenta solo; lo de la pantalla no se
   guardó y hay que repetirlo.
4. Se recupera solo: `/salud` prueba a escribir (y lo deshace) a lo más una vez por minuto en cada proceso; corregida la
   causa, en un minuto vuelve a `"bitacora": "ok"`. Un choque de candado pasajero no da `falla`; uno de más de dos minutos
   y medio, sí.

---

## Criterio de la etapa (Pasos 8 a 10 del brief)

### Paso 8. Un control de ensayo, de punta a punta

Manuel, desde `https://$D/coordinacion/` (con su cuenta y su segundo factor), da de alta
su persona de ensayo, emite un código y carga el **censo de ensayo**. No entra ningún dato real.

Después, en un **teléfono real** (ver «Solo en dispositivo real»), configura la app con el enlace al servidor
nuevo, la activa y anota un control.

Comprobación (agente, solo lectura, solo el conteo, sin campos):

```bash
ssh kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py shell -c "from datetime import datetime, time, timedelta; from zoneinfo import ZoneInfo; from django.utils import timezone; from tens.models import Registro; z = ZoneInfo(\"America/Santiago\"); hoy = timezone.now().astimezone(z).date(); d = datetime.combine(hoy, time.min, tzinfo=z); print(\"registros_hoy_sin_revisar\", Registro.objects.filter(revisar=False, recibido_en__gte=d, recibido_en__lt=d + timedelta(days=1)).count())"'
```

Salida esperada: `registros_hoy_sin_revisar 1` o más.

### Paso 9. Respaldo y restauración ensayada

Con la llave fijada (0.6) ya desplegada, el agente corre el respaldo a mano:

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py kaptus_respaldo"
```

Salida esperada: `Respaldo: diarios/AAAA-MM-DD.sql.gz.age (N bytes cifrados), mensual sí, 0 archivos rotados.`
(el primero del mes sube también el mensual), y otra igual para la clínica, `Respaldo:
rce/diarios/rce-AAAA-MM-DD.sql.gz.age …`, con código de salida 0. Si falla una, la otra se sube igual, el código es
distinto de 0 y el error dice cuál falló.

```bash
ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf lsf drive-kaptus:kaptus-respaldos/diarios"
```

Salida esperada: `AAAA-MM-DD.huella.json` y `AAAA-MM-DD.sql.gz.age`. Además, `curl -sS
https://$D/salud` muestra `respaldoEn` con la hora del respaldo.

Manuel hace el ensayo completo de `RESTAURAR.md` en su Mac: la huella restaurada tiene que coincidir
(`HUELLA IGUAL`). Al terminar se borran las copias descifradas (paso 6 de `RESTAURAR.md`). Hasta que el ensayo dé
`HUELLA IGUAL`, el respaldo no se da por bueno. La base clínica tiene su propio ensayo en el mismo archivo.

```bash
ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf lsf \$(sed -n 's/^KAPTUS_RESPALDO_REMOTO=//p' ~/kaptus-app/.env)/rce/diarios"
```

Salida esperada: `rce-AAAA-MM-DD.huella.json` y `rce-AAAA-MM-DD.sql.gz.age`.

### Paso 10. El vigía detecta una caída (portón: OK de Manuel para detener la app)

Con el vigía instalado y una fila en «Sondas», se detiene la app a propósito unos 12 minutos (dos sondas fallidas
seguidas, más margen). La sintaxis **no se verificó** en este servidor (ni en la cuenta vieja ni en la nueva); si falla, Manuel la detiene desde el panel:

```bash
ssh kaptus-hosting "cloudlinux-selector stop --json --interpreter python --app-root kaptus-app 2>&1 | grep -o '\"result\": *\"[a-z]*\"'"
```

Salida esperada: `"result": "success"`, y `curl -sS -o /dev/null -w '%{http_code}\n'
https://$D/salud` deja de dar `200`. A los 12 minutos:

```bash
ssh kaptus-hosting "cloudlinux-selector start --json --interpreter python --app-root kaptus-app 2>&1 | grep -o '\"result\": *\"[a-z]*\"'"
```

```bash
curl -sS https://$D/salud
```

Salida esperada: `ok: true` otra vez. En la planilla tiene que quedar una fila en «Caídas», con inicio, fin y
minutos, y en el correo de Manuel tienen que llegar el aviso de caída y el de vuelta.

---

## Ensayo de traslado con copia real

Lee la planilla real del RCE (datos clínicos con nombre y RUT) **solo para el ensayo**: nada se carga en la base
clínica y la copia se borra al terminar. Portones: la credencial la carga **Manuel**; Diego comparte la planilla
en **solo lectura** con el correo de la cuenta de servicio (`client_email` del JSON; Manuel se lo pasa, el agente
no abre el archivo). Requiere `DATABASE_RCE_ENSAYO_URL` (base vacía creada en el panel) o, sin ella, usa un SQLite
temporal. Ver `servidor/LEEME.md`, «Exportar la planilla real».

1. **Credencial — Manuel.** Sube el JSON a `~/kaptus-respaldo/planilla-lector.json` (fuera de `~/kaptus-app` y de
   `~/domains`), `chmod 600`, y pone en `~/kaptus-app/.env` `RCE_PLANILLA_ID=` y
   `RCE_PLANILLA_CREDENCIAL=~/kaptus-respaldo/planilla-lector.json`. El agente solo comprueba los permisos:

   ```bash
   ssh kaptus-hosting "stat -c '%a %n' ~/kaptus-respaldo/planilla-lector.json"
   ```

   Salida esperada: `600 /home/kaptus/kaptus-respaldo/planilla-lector.json`.

2. **Exportar — agente con OK.** La carpeta debe ser nueva y su padre (`~/kaptus-data/tmp`, del 0.8) debe
   existir: el comando no crea padres. Si el comando se corta (incluso por `SIGKILL`), se salta al paso 4 igual:

   ```bash
   ssh kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_exportar_planilla ~/kaptus-data/tmp/exportacion-$(date +%F) && stat -c "%a %n" ~/kaptus-data/tmp/exportacion-$(date +%F)'
   ```

   Salida esperada: una línea por hoja (`HOJA: N filas`), `Total: …`, el aviso de que `PROPIEDADES.json` no se
   escribe y `700 …/exportacion-<fecha>`. Un `HTTP 403` o `404` es que la planilla no está compartida con la
   cuenta de servicio o el id está mal: se detiene y se avisa.
   Un `HTTP 429` es el cupo de lecturas por minuto de Google: el lector ya espera y reintenta solo (15, 30, 60 y
   60 s), así que la exportación puede tardar un par de minutos. Si igual termina en 429, no quedó carpeta; se
   espera un minuto y se repite, sin tocar nada más.

3. **Ensayo — agente:**

   ```bash
   ssh kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_ensayo_traslado ~/kaptus-data/tmp/exportacion-$(date +%F) --informe ~/kaptus-data/tmp/informe-ensayo-$(date +%F).txt'
   ```

   Salida esperada: `RESULTADO DEL ENSAYO: LIMPIO`, o las diferencias por hoja, fila y columna (nunca valores).

   **Si la planilla trae una hoja que el esquema no conoce**, el ensayo se detiene solo y la nombra. Se repite
   con `--ignorar-hoja <HOJA>` (una vez por hoja) y se anota en el informe a Manuel: si esa hoja se traslada o no
   en el corte lo deciden Manuel y Diego. La única conocida es `RESPALDO_REVERSION`: queda fuera del traslado
   (decisión de Manuel, 13-dic-2026), así que todo ensayo y el corte llevan `--ignorar-hoja RESPALDO_REVERSION`.

   **Si una hoja trae datos en una columna sin encabezado**, el ensayo falla y nombra la hoja. La celda se ubica
   en la copia por su posición (fila y columna, nunca el valor) y se le dice a Manuel: se borra en la planilla
   real, no en la copia. Un ensayo que pasó con la copia retocada no cuenta como limpio.

   **Registro de ensayos reales** (el diseño pide tres limpios en días distintos antes del corte):

   | Fecha | Resultado | Notas |
   |---|---|---|
   | 12-dic-2026 | LIMPIO | 41.513 filas en 38 hojas, 893.583 celdas iguales, segunda carga sin cambios; con `--ignorar-hoja RESPALDO_REVERSION`. Antes, Manuel borró la celda J18 de `MOVIL_USUARIOS` (dato en columna sin encabezado) |
   | 13-dic-2026 | LIMPIO | 42.512 filas en 38 hojas, 903.037 celdas iguales, segunda carga sin cambios; con `--ignorar-hoja RESPALDO_REVERSION`. Exportar 2 min 11 s, ensayo 25 s. Copia e informe borrados |
   | 14-dic-2026 | LIMPIO | 44.885 filas en 38 hojas, 928.720 celdas iguales, segunda carga sin cambios; con --ignorar-hoja RESPALDO_REVERSION, versión 8e47140. Exportar 1 min 12 s, ensayo 27 s. Copia e informe borrados |

   **Aviso esperado en `PAUTAS_APLICADAS`:** `PAGINA`, `RESPUESTAS` y `CUMPLE` salen con un tipo distinto al
   declarado. Es un error de `rce/esquema/esquema_extra.json` (texto, json y bool), no de la planilla: tanto
   `svc_pautas.gs` como `movil/pautas.py` guardan un número, un texto «S,S,NA» y «SI»/«NO». La celda se conserva
   tal cual y se lee igual, por eso el ensayo sale limpio. Corregirlo pide una migración de la base clínica.

4. **Borrar la copia y comprobar que no queda — agente, SIEMPRE**, salga como salga el paso 2 o el 3 (un
   `SIGKILL` o un corte deja la carpeta a medias sin que el comando alcance a borrarla). En el mismo día de la
   exportación:

   ```bash
   ssh kaptus-hosting 'rm -rf ~/kaptus-data/tmp/exportacion-$(date +%F) && ls -d ~/kaptus-data/tmp/exportacion-* 2>/dev/null; echo "quedan: $(ls -d ~/kaptus-data/tmp/exportacion-* 2>/dev/null | wc -l)"'
   ```

   Salida esperada: `quedan: 0`.
   El informe del paso 3 (`informe-ensayo-<fecha>.txt`) se borra también una vez leído.

5. **El informe no trae valores — agente.** El informe se revisa por su forma (hoja, fila, columna, cuentas): no
   debe traer nombres, RUT ni texto clínico. Si trae alguno, se borra y se avisa a Manuel antes de seguir.

## Comparar REM e indicadores con copia real (condición 6)

Comprueba que el REM 28, el tablero de indicadores y las estadísticas de cada mes den lo mismo en el código de Diego
y en Django, sobre la MISMA copia real (`servidor/paridad/rce/LEEME.md`, «Cifras mes a mes»). **Los datos no salen
del servidor:** los dos lados corren allá, en una sola sesión, y al chat se trae solo la tabla de diferencias
(totales por mes y cifra; nunca nombres, RUT ni códigos). La sal de las huellas (`RCE_CIFRAS_SAL`) se genera dentro
de esa sesión y no se guarda ni se muestra. Portones: la credencial de la planilla, como en el ensayo de arriba;
cada corrida con el OK de Manuel; una sola persona a la vez en el servidor. Se corre con poca carga (comparte la
LVE con Passenger) y con `nice`.

0. **Comprobaciones de solo lectura — agente.** Node ≥ 18 en el servidor (CloudLinux lo trae en `/opt/alt`) y que
   `rce_cifras` esté instalado en `~/kaptus-app` (exige que esta rama llegue a `main` y se instale: dos pasos, cada
   uno con OK de Manuel):

   ```bash
   ssh kaptus-hosting 'ls -d /opt/alt/alt-nodejs*/root/usr/bin/node 2>/dev/null; command -v node; for n in /opt/alt/alt-nodejs*/root/usr/bin/node $(command -v node); do [ -x "$n" ] && echo "$n $("$n" --version)"; done; ls ~/kaptus-app/rce/management/commands/rce_cifras.py ~/kaptus-app/rce/cifras/calculo.py'
   ```

   Salida esperada: al menos una línea `…/node v18` o mayor (se anota la ruta con la versión más alta como `N` para
   los pasos 3 a 5) y las dos rutas de `rce_cifras`. **Si no hay Node ≥ 18, se detiene y se avisa a Manuel:** no hay
   plan que saque la copia del servidor. Si falta `rce_cifras`, primero va el release y la instalación.

1. **Subir solo CÓDIGO — agente con OK.** El código de Diego (7.32 = 691eb09: solo `v2/` y `build/sim/`) y del
   repositorio solo lo que usa `rce-cifras.cjs`, empaquetados con `git archive` desde `main` (ya instalado), con su
   sha256 y en `~/kaptus-data/tmp/oraculo-<fecha>/` (700). `COMMIT` lleva el commit de RCE-KINE a la salida (sin
   `.git`). Desde el Mac:

   ```bash
   F=$(date +%F); T=$(mktemp -d) && mkdir $T/kine $T/alma && git -C ~/Developer/rce-kine-7-32 archive 691eb09 v2 build/sim | tar -x -C $T/kine && git -C ~/Developer/rce-kine-7-32 rev-parse 691eb09 > $T/kine/COMMIT && git -C ~/Developer/RCE-ALMA fetch -q && git -C ~/Developer/RCE-ALMA archive origin/main scripts/rce-cifras.cjs scripts/rce-oraculo.cjs servidor/paridad/rce/cifras/claves.json servidor/rce/esquema/esquema_rce.json servidor/rce/esquema/esquema_extra.json | tar -x -C $T/alma && tar -cf $T/oraculo.tar -C $T kine alma && shasum -a 256 $T/oraculo.tar && ssh kaptus-hosting "mkdir -m 700 ~/kaptus-data/tmp/oraculo-$F" && scp -q $T/oraculo.tar kaptus-hosting:kaptus-data/tmp/oraculo-$F/ && ssh kaptus-hosting "cd ~/kaptus-data/tmp/oraculo-$F && sha256sum oraculo.tar && tar -xf oraculo.tar && rm oraculo.tar && cat kine/COMMIT && ls kine/build/sim/sim_srv.js alma/scripts/rce-cifras.cjs"; rm -rf $T
   ```

   Salida esperada: el mismo sha256 en el Mac y en el servidor, `691eb099c56b14a1cfdeb45fed1deb4f9d9881b4` y
   las dos rutas. Si un sha256 no calza, se detiene (paso 6).

2. **Exportar — agente con OK.** Igual que el paso 2 del ensayo, a una carpeta propia:

   ```bash
   ssh kaptus-hosting 'cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_exportar_planilla ~/kaptus-data/tmp/exportacion-cifras-$(date +%F) && stat -c "%a %n" ~/kaptus-data/tmp/exportacion-cifras-$(date +%F)'
   ```

   Salida esperada: la del ensayo y `700 …/exportacion-cifras-<fecha>`. Si se corta, se salta al paso 6.

3 a 5. **Django, Google y comparar — agente con OK, en UNA sesión** (la sal vive solo en la memoria de ese shell;
   si la sesión se corta, la sal se pierde y se repite todo desde el paso 3: las salidas de una sal no se comparan
   con las de otra). `N` es la ruta de Node del paso 0. **Rango sin mirar datos:** `--desde` = primer mes del
   RCE-KINE en uso (si no se sabe, `2026-01`; un mes sin datos da ceros en los dos lados) y `--hasta` = el mes en
   curso. Lo que vuelve al chat es solo la tabla de cada fuente:

   ```bash
   ssh kaptus-hosting 'bash -s' <<'FIN'
   set -u; umask 077
   F=$(date +%F); DESDE=2026-01; HASTA=$(date +%Y-%m)
   N=/opt/alt/alt-nodejs20/root/usr/bin/node          # la del paso 0
   C=~/kaptus-data/tmp/exportacion-cifras-$F; O=~/kaptus-data/tmp/oraculo-$F; S=~/kaptus-data/tmp/cifras-$F
   PY=~/virtualenv/kaptus-app/3.13/bin/python
   trap 'rm -rf "$S"' EXIT HUP TERM INT
   mkdir -m 700 "$S"
   export RCE_CIFRAS_SAL=$($PY -c 'import secrets; print(secrets.token_hex(16))')
   export TMPDIR=~/kaptus-data/tmp
   cd ~/kaptus-app
   for FU in PARALELO CELULAR EVOLUCION; do
     nice -n 10 $PY manage.py rce_cifras "$C" --desde $DESDE --hasta $HASTA --fuente $FU --ignorar-hoja RESPALDO_REVERSION --salida "$S/django-$FU.json" || exit 1
     RCE_KINE_DIR="$O/kine" nice -n 10 "$N" "$O/alma/scripts/rce-cifras.cjs" "$C" --desde $DESDE --hasta $HASTA --fuente $FU --salida "$S/google-$FU.json" || exit 1
     echo "=== $FU"; $PY manage.py rce_cifras_comparar "$S/google-$FU.json" "$S/django-$FU.json"; echo "rc=$?"
   done
   FIN
   ```

   Salida esperada: por fuente, `Escrito … Base temporal borrada: sí`, `Escrito … RCE-KINE 691eb09`, la tabla
   (`mes | bloque | casilla/indicador | Google | Django | clasificación`) y `Sin clasificar: 0` con `rc=0`. Las 119
   casillas fijas de la hoja REM_28 por mes salen como deliberadas. Cada `SIN CLASIFICAR` se anota (mes, bloque,
   cifra y los dos valores) y se clasifica con Manuel: no se corrige nada en la misma corrida. Un `PROBLEMA:` (meta o
   bloque vacío) invalida la corrida. Las salidas JSON se borran solas al cerrar la sesión (`trap`).

6. **Borrar y comprobar que no queda — agente, SIEMPRE**, salga como salga (un `SIGKILL` del límite de memoria no
   deja correr ningún `finally` ni `trap`):

   ```bash
   ssh kaptus-hosting 'cd ~/kaptus-data/tmp && rm -rf exportacion-cifras-* cifras-20* oraculo-* rce-cifras-* && echo "quedan: $(ls -d exportacion-cifras-* cifras-20* oraculo-* rce-cifras-* 2>/dev/null | wc -l)"'
   ```

   Salida esperada: `quedan: 0`.

7. **Registro — agente.** Una fila por corrida (las tres fuentes):

   | Fecha | Versión (Django · RCE-KINE) | Meses | Resultado | Notas |
   |---|---|---|---|---|
   | 2026-12-15 ~19:05 | a995af2 · 691eb09 | 2026-01..2026-12 | PARALELO: 15.683 cifras, 1.428 diferencias, 1.428 deliberadas, 0 sin clasificar (rc=0) | Exportación de 41 hojas. CELULAR se colgó del lado Google (la sesión ssh quedó abierta sin procesos) y EVOLUCION no corrió; borrado con `quedan: 0` |
   | 2026-12-15 22:31–22:35 | a995af2 · 691eb09 | 2026-01..2026-12 | CELULAR: 15.691 cifras, 1.428 diferencias, 1.428 deliberadas, 0 sin clasificar (rc=0). EVOLUCION: 15.531 cifras, 1.428 diferencias, 1.428 deliberadas, 0 sin clasificar (rc=0) | Exportación nueva (41 hojas, 53.305 filas). Una sesión ssh por fuente, cada una con su sal, `timeout 2400` y Node 24 con `--max-old-space-size=1536` (memoria máxima de Node: 774 y 848 MB). Las 1.428 deliberadas son las 119 casillas fijas de REM_28 × 12 meses. Borrado con `quedan: 0` |

## Espejo hacia la planilla (corte y vuelta atrás)

Copia a la planilla de Google cada fila que Django escribe después del corte (`servidor/LEEME.md`, «Espejo hacia la
planilla»). **Está construido y apagado; nunca escribió en la planilla real.** No se enciende sobre ella sin el
ensayo de abajo limpio y completo y el OK de Manuel y Diego. Los comandos del servidor usan:

```bash
E='cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_espejo'
```

### Antes del corte: credencial y ensayo

1. **Credencial de edición y destino — Manuel y Diego.** Diego comparte **una copia** de la planilla (la de Google del
   día anterior, nunca la real) como **Editor** con el correo de la cuenta de servicio. Manuel sube el JSON a
   `~/kaptus-respaldo/planilla-espejo.json`, `chmod 600`, y pone en el `.env` `RCE_ESPEJO_PLANILLA_ID=` (la **copia**) y
   `RCE_ESPEJO_CREDENCIAL=~/kaptus-respaldo/planilla-espejo.json`. `RCE_PLANILLA_ID` queda siempre con la **real**: es
   con lo que el espejo sabe si está en un ensayo. La real se comparte como Editor recién en el corte, y vuelve a
   Lector al cerrar el espejo.
2. **Migración — agente con OK.** La tabla de la cola vive en la base clínica:

   ```bash
   ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate rce --database rce --noinput"
   ```

   Salida esperada: termina en `rce.0007_tarea_espejo... OK`, o `No migrations to apply.`
3. **Ensayo sobre la copia — agente con OK.** La base se carga desde esa misma copia, compartida como Lector con la cuenta del lector y
   nombrada solo para ese comando (`RCE_PLANILLA_ID=<copia> … manage.py rce_exportar_planilla …`, sin tocar el `.env`), y sin nadie usando
   Django. `rce_espejo --comprobar` (igual), encender, anotar, corregir y borrar por la pantalla, correr el espejo y
   `--comprobar` otra vez: debe dar `Base y planilla iguales`. `--estado` sale con **código 3** y dice `NO es la de
   RCE_PLANILLA_ID`: en el ensayo es lo correcto. Después Diego quita de la copia las filas en blanco que liste
   `--comprobar`, la abre con su Apps Script y mira que las camas, la sábana, la línea de tiempo y Archivados digan lo
   mismo. Hasta que esto pase, el espejo **no está probado**. En la copia no se publica la aplicación web (queda abierta
   a cualquiera con el enlace): Diego la mira solo con la implementación de prueba (`/dev`). La copia tiene datos reales:
   Manuel la borra cuando Diego termine.

   **Otra forma, la usada el 12-dic-2026 (no toca la base clínica ni el `.env`):** un proceso aparte con
   `DATABASE_RCE_URL` igual a `DATABASE_RCE_ENSAYO_URL` y las variables `RCE_ESPEJO*` puestas solo en él. Al terminar
   se vacía esa base entera, así que el paso 4 no hace falta.

   | Fecha | Ensayo | Resultado |
   |---|---|---|
   | 12-dic-2026 | Planilla con pacientes inventados, desde el Mac (SQLite) | Pasó: 2.869 filas iguales al final |
   | 12-dic-2026 | Copia de la planilla real, en el hosting (MariaDB, base de ensayo) | Pasó la parte técnica: 42.438 filas iguales al cargar; 40 inventadas agregadas en 5 hojas, 10 corregidas y 10 borradas; 42.468 iguales al final; dos corridas a la vez sin duplicar |
   | 13-dic-2026 | La misma copia, en el hosting: filas que ya existían | Pasó: 10 corregidas (2 en cada una de 5 hojas) y 2 borradas, copiadas en 3 s y sin `FILA_AJENA`; 42.466 iguales al final |
   | 13-dic-2026 | La copia abierta con el Apps Script en `/dev` | Manuel miró las camas 7 y 8 y los archivados del día 9: se ve bien |

   **Falta:** escrituras desde la pantalla (sin montar); el cron y el reinicio de Passenger. La planilla real ya trae filas en blanco al medio (5.787 ese día, 5.748 en
   `AUDIT_LOG`): no son del espejo; falta preguntarle a Diego de dónde salen.
4. **Cerrar el ensayo — agente con OK de Manuel (borra datos: la cola del ensayo).** `RCE_ESPEJO=` vacío, reiniciar, y
   con las 6 últimas letras del id de la copia:

   ```bash
   ssh kaptus-hosting "$E --descartar-ensayo XXXXXX"
   ```

   Salida esperada: `Cola del ensayo descartada: N tarea(s)…`. Si se niega, dice por qué y no borró nada: se detiene y
   se avisa. La base conserva lo anotado en el ensayo, y por eso **el traslado del corte se va a negar** («Django
   escribió después del último traslado»): antes hay que vaciarla, con «Trasladar otra vez cuando ya hay datos de Django».
   Con la otra forma (proceso aparte sobre la base de ensayo) esto no pasa: es la recomendada.

### Encenderlo (en el corte, tras el traslado final y ANTES de publicar `servidor.json`)

1. El Apps Script queda en solo lectura (`soloLecturaEncender()`) **todo el tiempo** que Django reciba escrituras. Aun
   así sigue anotando en `MOVIL_AUDITORIA` y `AUDIT_LOG` los ingresos que reciba, y el respaldo diario toca
   `CONFIG`: si un teléfono o un PC sigue entrando por la dirección vieja, esa línea ocupa un número que Django
   también usa y sale `FILA_AJENA`. Nadie edita la planilla a mano, ordena, filtra con orden ni elimina filas, y nadie
   corre `mantenimiento.gs`.
2. **Cambiar el destino a la planilla REAL — Manuel.** Diego la comparte como Editor con la cuenta de servicio y Manuel
   pone en el `.env` `RCE_ESPEJO_PLANILLA_ID=` con **el mismo valor que `RCE_PLANILLA_ID`**. Sin este paso la cola
   diría que está vacía mientras la planilla real no recibe nada. Comprobar — agente:

   ```bash
   ssh kaptus-hosting "$E --comprobar"
   ```

   Salida esperada: `Planilla: «<título de la real>» …XXXXXX (la misma de RCE_PLANILLA_ID)` y `Base y planilla iguales:
   N fila(s)…`. Manuel y Diego leen el título y lo confirman. Si dice `NO es la de RCE_PLANILLA_ID` o hay diferencias,
   no se enciende.
3. **Encender con las escrituras cerradas.** El `.env` queda con `RCE_SOLO_LECTURA=1` **y** `RCE_ESPEJO=1` — Manuel —
   y se reinicia Passenger — agente: `ssh kaptus-hosting "touch ~/kaptus-app/tmp/restart.txt"`. Un proceso que arrancó
   antes no lee el `.env` nuevo: seguiría **escribiendo sin dejar tarea**, y esa fila no llegaría nunca a la planilla.
   Se abre la pantalla para que nazca un proceso nuevo y se espera a que no quede ninguno anterior al reinicio:

   ```bash
   ssh kaptus-hosting "date; stat -c %y ~/kaptus-app/tmp/restart.txt; ps -u \$USER -o lstart,args | grep -i '[k]aptus-app'"
   ```

   Todos los procesos de la lista deben haber empezado después de `restart.txt` (cómo se llaman en este hosting, **por
   comprobar** en el ensayo). Si queda uno viejo, no se abren las escrituras.
4. Estado — agente: `ssh kaptus-hosting "$E --estado"` debe decir `Espejo: encendido` y `Destino: … (la misma de
   RCE_PLANILLA_ID)`. Puede haber pocas filas pendientes: los ingresos dejan su línea de auditoría. Se corre el espejo
   una vez a mano y `--comprobar` de nuevo: un ingreso entre el paso 2 y el reinicio no dejó tarea y saldría aquí como
   diferencia en `MOVIL_AUDITORIA`; en ese caso se vacía la cola con una
   corrida más, se apaga (con tareas en la cola el traslado se niega), se repite el traslado y se vuelve al paso 2.
5. **Cron — portón: OK de Manuel.** Se agrega esta línea con el mismo procedimiento de «Instalación del crontab»
   (respaldo, conteo, diff). No está en `crontab.txt` a propósito, para que no se instale antes del corte:

   ```text
   * * * * * cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_espejo >> ~/kaptus-data/espejo.log 2>&1
   ```

6. **Poner la marca del corte** (sección «La marca del corte», abajo). Es lo último antes de abrir.
7. Efecto: recién ahora se abren las escrituras (`RCE_SOLO_LECTURA=` vacío y reiniciar), se
   anota un registro y a los 2 minutos `--estado` dice `Cola vacía.` con **código 0** y la fila se ve en la planilla real.

### Vigilar el atraso (todos los días mientras dure)

```bash
ssh kaptus-hosting "$E --estado"; ssh kaptus-hosting "tail -5 ~/kaptus-data/espejo.log"
```

Normal: código 0, o código 1 con la más antigua con menos de 180 s. **Un código 3 es grave**: el espejo no está
escribiendo en la planilla real. Más de 10 minutos, o una fila con error, se avisa a Manuel el
mismo día: mientras haya cola **no se puede volver atrás sin perder eso**. Qué hacer con cada código está en el LEEME.
`--pisar HOJA FILA` escribe sobre lo que haya en esa fila de la planilla: es un cambio de datos, con OK de Manuel para
esa fila. Una vez al día, fuera del cambio de turno, `--comprobar` (lee toda la planilla: usa cupo y tarda). La única
diferencia esperable es `CONFIG` en la fila de `ULTIMO_BACKUP`, que escribe el respaldo del Apps Script.

### Volver atrás (decisión de Diego o Manuel)

1. `RCE_SOLO_LECTURA=1` en el `.env` y reiniciar. **`RCE_ESPEJO` sigue en 1.**
2. Vaciar la cola — agente: `ssh kaptus-hosting "$E --ahora"`, hasta que `ssh kaptus-hosting "$E --estado"` salga con
   `Cola vacía.` y **código 0**. Otro código detiene la vuelta atrás: 1 (quedan filas: las que tienen error se resuelven
   una por una, o Manuel y Diego aceptan por escrito qué se pierde), 2 (espejo apagado) o 3 (no es la planilla real).
3. **La cola vacía no basta: también se exige `--comprobar`.** `ssh kaptus-hosting "$E --comprobar"` debe decir
   `(la misma de RCE_PLANILLA_ID)` y `Base y planilla iguales`. La única diferencia que se acepta es `CONFIG` en la fila
   de `ULTIMO_BACKUP`; cualquier otra (p. ej. algo que un proceso viejo escribió sin dejar tarea) detiene la vuelta
   atrás. **Se guarda la lista de «Filas en blanco al medio»** para el paso 5.
4. Reponer lo que el espejo **no** cubre:

   | Qué | Quién | Cómo |
   |---|---|---|
   | Turnos asignados (`ASIG_TURNO_*`) | Coordinación | reasigna los del día y los siguientes en la pantalla del RCE |
   | Claves de coordinación cambiadas tras el corte | Coordinación | rigen las de antes; se vuelven a cambiar |
   | Episodios borrados, reasignados y época del celular (`MOVIL_EPISODIOS_BORRADOS`, `MOVIL_REASIGNADOS`, `MOVIL_DATOS_EPOCA`) | Diego | los revisa en Propiedades del script contra los de Django |
   | Ítems del celular sin confirmar (`rce_x_pendiente_rce`) | agente y Diego | antes de apagar Django se cuenta que esté en 0; si no, Diego los repasa en la pantalla |
   | PIN del celular | cada persona | rige el de antes del corte; quien se incorporó después define el suyo |
   | Fotos de fallas de ventiladores | agente | se bajan de `RCE_FALLAS_FOTOS_DIR` y se entregan a Diego |

5. **Apagar el espejo y quitar las filas en blanco**, con la cola vacía, Django en solo lectura y el Apps Script todavía
   en solo lectura:
   1. `--estado` otra vez con código 0 (los ingresos en solo lectura dejan auditoría). Se quita la línea del cron,
      `RCE_ESPEJO=` vacío — Manuel — y se reinicia. Desde aquí el espejo **no se vuelve a encender**: al eliminar filas
      los números de Django y los de la planilla dejan de calzar.
   2. Diego hace una copia de la planilla y elimina a mano (clic derecho en el número, «Eliminar fila») las filas de la
      lista del paso 3, hoja por hoja y **de abajo hacia arriba**, como salen listadas; si no, los números se corren.
      Antes de cada una mira que esté en blanco; las que digan `(queda PIN)` o `(queda un apunte)`, las decide él. La
      que sí se nota si queda es `ARCHIVO_PACIENTES`: aparece como un egreso vacío en Archivados.
6. Reponer `servidor.json` y la versión del Apps Script; Diego apaga el solo lectura (`soloLecturaApagar()`) y devuelve
   la planilla a Lector para la cuenta de servicio. Para volver a cortar se repite el traslado completo: como la base ya
   tiene la marca, antes va «Trasladar otra vez cuando ya hay datos de Django».

---

## La marca del corte

`rce_trasladar` deja la base igual a la planilla, incluso borrando. Desde que el equipo trabaja en Django, correrlo
borraría lo que registró. La marca «el equipo ya trabaja aquí» lo impide para siempre, y **va con o sin espejo**:
después del último traslado y de `rce_comprobar` limpio, y **antes** de abrir las escrituras o publicar `servidor.json`.

1. Ver cómo está (solo lectura):

   ```bash
   ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_equipo_en_django"
   ```

   Antes de ponerla dice `Marca del corte: NO está puesta.` (sale con código 1).
2. Ponerla — agente con OK de Manuel (escribe en producción y no hay comando para quitarla):

   ```bash
   ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py rce_equipo_en_django --marcar"
   ```

   Salida esperada: `Base: …` con el nombre de la base clínica del `.env`, `rce_trasladar: SE NIEGA:` con `- el equipo ya
   trabaja en Django desde el …`, y `Marca del corte: PUESTA desde el …`. Sin eso no se abre. Si dice que no hay ningún traslado, es la base equivocada: se detiene.
3. Se comprueba repitiendo el punto 1: código 0. **No se prueba corriendo `rce_trasladar`.**

Aunque nadie la ponga, `rce_trasladar` también se niega si algo cambió en la base después del último traslado (LEEME, «El
traslado se niega si el equipo ya trabaja en Django»). Esa segunda red no reemplaza la marca: no cuenta las entradas,
las lecturas ni los cambios de clave o PIN.

## Trasladar otra vez cuando ya hay datos de Django

Solo en tres casos: limpiar un ensayo hecho en la base clínica antes del corte, repetir el corte después de una vuelta
atrás, o si Manuel y Diego deciden botar lo registrado en Django. **Borra todo lo de la base clínica**, también la bitácora
y la marca. No hay opción para saltarse la negativa: se vacía la base entera, a propósito y a la vista.

1. **Cerrar las escrituras primero:** `RCE_SOLO_LECTURA=1` en el `.env` (Manuel) y reiniciar. Se comprueba que no quede
   ningún proceso con el `.env` anterior, como en el paso 3 de «Encenderlo». Siguen cerradas hasta el paso 8, **por menos
   de 24 horas**: el celular solo vuelve a pedir lo del último día, y un ajuste hecho en el PC antes no le llegaría al abrir.
2. `rce_equipo_en_django` (solo lectura) dice la base y **todas** las razones por las que se niega. Se le muestra a Manuel:
   - Limpiar un ensayo: la marca **no** tiene que estar. Si está, o si la lista trae hojas que el ensayo no tocó, **no se
     sigue**: hay trabajo del equipo adentro.
   - Repetir el corte tras una vuelta atrás, o botar lo registrado: la marca está siempre y es lo esperado. Lo que decide es
     el resto de la lista: cada hoja y cada cola nombrada es trabajo del equipo, y tiene que salir en el paso 3.
3. Que todo lo de Django ya esté en la planilla o se acepte perderlo, por escrito: «Volver atrás», pasos 1 a 4. El repuesto
   vacío (`rce_bitacora_repuesto`) y el espejo apagado y sin cola.
4. Respaldo nuevo de la base clínica (Paso 1 de «Despliegue»), **restaurado en una base de ensayo** y con `HUELLA IGUAL`
   (`RESTAURAR.md`, «La base clínica»). Ese respaldo se guarda: es lo único que queda de lo que se va a borrar.
5. **OK explícito de Manuel para esta acción**, con la base y la fecha del respaldo a la vista. Justo antes de borrar se repiten la
   huella de la base y el paso 2: tienen que dar lo mismo que el respaldo y que la primera vez. La huella puede
   diferir **solo** en `rce_audit_log` y `rce_movil_auditoria`: entrar y mirar deja líneas ahí. Si cambió cualquier otra
   tabla, alguien escribió entre medio: se vuelve al paso 1. Recién entonces:

   ```bash
   ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py flush --database rce --noinput"
   ```

   Vacía las tablas de la base clínica y solo de ella, **también el registro de accesos** (quién vio datos con nombre o RUT): queda
   solo en el respaldo. No toca las cuentas, los PIN ni TENS. En MariaDB usa `TRUNCATE`: necesita el permiso `DROP` y **no
   se deshace**; si se corta a la mitad, quedan tablas vacías y otras no, y se repite el mismo comando. Este comando no se
   corre en ningún otro momento. No se ha corrido en el hosting: antes se ensaya sobre la copia restaurada del paso 4, con
   un usuario que tenga los mismos permisos.
6. `rce_equipo_en_django` dice `rce_trasladar: permitido.` Termina con código 1 y `NO está puesta`: aquí es lo esperado.
7. Se traslada y se comprueba (`rce_comprobar` limpio).
8. Se vuelve a poner la marca y recién entonces se abren las escrituras («Encenderlo», pasos 6 y 7; si va
   con espejo, antes los pasos 1 a 5 completos).

---

## Ingreso sin enlace (corte y vuelta atrás)

Que los teléfonos entren a Django solo con correo y contraseña (`servidor/LEEME.md`, «Ingreso sin enlace»). **Está construido
y apagado.** El orden importa: primero el servidor acepta entrar sin llave, después `servidor.json` manda a los teléfonos.

### Antes del corte

1. PC de estación: **resuelto**, la app le pide ingreso (LEEME, «Ingreso sin enlace»). Antes del corte, saber cuántos PC lo
   usan, cuál guarda las hojas APK y con qué dirección abre cada uno (`script.google.com/…`, GitHub Pages o `/app/`), y tener en
   el `.env` la huella de su llave (abajo, «El PC de estación el día del corte»).
2. La app con «Es mi primera vez» ya publicada (GitHub Pages y `/app/`), con `"usar": "enlace"`, y los teléfonos con esa
   versión: una app vieja sin enlace no sabe entrar.
3. En el `.env`: `MOVIL_PIMIENTA` cargada y `MOVIL_PRIMER_PIN` vacío o `temporal` — Manuel. Con `libre`, o sin pimienta, el
   servidor **no arranca** con el modo encendido.
4. La dotación (`MOVIL_USUARIOS`) al día: solo entra quien está en ella.

### Encenderlo

Después de abrir las escrituras (paso 7 de «Encenderlo» del espejo) y **antes** de publicar `servidor.json`:

1. `MOVIL_SIN_LLAVE=1` en el `.env` — Manuel — y reiniciar — agente: `ssh kaptus-hosting "touch ~/kaptus-app/tmp/restart.txt"`.
2. Comprobar — agente. No manda ningún dato y tiene que decir `SESION_INVALIDA` (con el modo apagado dice `PUERTA_CERRADA`):

   ```bash
   curl -sS "https://$D/movil/exec"
   ```

   Salida esperada: `{"ok": false, "error": "SESION_INVALIDA"}`. Si no responde JSON, la app no arrancó: casi siempre falta
   la pimienta o quedó `MOVIL_PRIMER_PIN=libre`. Se quita `MOVIL_SIN_LLAVE`, se reinicia y se revisa.
3. PIN temporales de 8 dígitos — agente con OK de Manuel, uno por persona, el mismo día (duran 24 horas). Se entregan en persona o por
   un canal privado, nunca en un grupo; se imprimen una sola vez:

   ```bash
   ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py movil_pin_temporal <correo>"
   ```

   Emitir otro para la misma persona anula su contraseña y cierra sus sesiones: solo si lo pide.
4. Recién ahora, el PR que cambia `"usar": "enlace"` por `"usar": "django"` en `public/servidor.json`, publicado en **cada**
   lugar donde vive la app. Los teléfonos lo toman en 10 minutos o al volver a abrirla. Al revés (primero el archivo), un
   teléfono sin enlace vería el ingreso y el servidor le respondería «todavía no deja entrar».
5. Efecto: un teléfono sin enlace muestra «Acceso al sistema» con «Es mi primera vez», alguien crea su contraseña, entra y su
   primer registro se ve en la pantalla del RCE.
6. El primer día, mirar `login_bloqueado`, `login_fallido` y `pin_fallido` en `MOVIL_AUDITORIA`. Todo el hospital sale por una
   IP: 300 errores entre todos en 15 minutos frenan a todos hasta que pase la ventana. A quien quedó bloqueado, un PIN
   temporal nuevo lo desbloquea.

### Código por correo (opcional, cualquier día después de encender el ingreso sin enlace)

Para que cada persona cree o recupere su contraseña sin pedir un PIN, desde la app o desde el PC en `/rce/`
(`servidor/LEEME.md`, «Código por correo»). Un solo ajuste enciende las dos. **Está
construido y apagado.** Mientras no se encienda, sigue el PIN temporal.

**Antes** — Manuel:

1. Una casilla propia en la cuenta `kaptus` de DirectAdmin, solo para esto.
2. El DNS del subdominio de esa casilla: SPF, DKIM y MX. `kaironda.com` tiene DMARC `reject` y alcanza a sus subdominios: sin
   SPF o DKIM alineados, los correos **se rechazan** sin aviso.
3. En el `.env`, sin encender todavía: `MOVIL_SMTP_HOST` (el nombre que figura en el certificado del servidor de correo, no
   `localhost`), `MOVIL_SMTP_PUERTO` (465 o 587), `MOVIL_SMTP_USUARIO`, `MOVIL_SMTP_CLAVE` y `MOVIL_CORREO_REMITENTE` (la misma casilla).
4. Ver en DirectAdmin cuántos correos por día deja enviar el plan. Si son menos de 1000, poner ese número (menos un margen) en
   `MOVIL_CODIGO_TOPE_TOTAL_DIA`. 80 personas pueden gastar hasta 480 en un día.

Comprobar el DNS y los correos de la dotación — agente. El segundo comando muestra solo conteos; lo que no esté en cero se
corrige en la dotación antes de encender (con `--filas` dice en qué filas):

```bash
for t in TXT MX; do dig +short $t <dominio de la casilla>; done; dig +short TXT <selector>._domainkey.<dominio de la casilla>; dig +short TXT _dmarc.kaironda.com
```

```bash
ssh kaptus-hosting "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py movil_correos_revisar"
```

**Encender:**

1. La versión con la migración `movil 0005` ya desplegada y migrada — agente.
2. `MOVIL_CODIGO_CORREO=1` en el `.env` — Manuel — y reiniciar — agente. Si el sitio no arranca, falta una variable: el error dice
   cuál. Se vacía `MOVIL_CODIGO_CORREO`, se reinicia y se revisa.
3. Comprobar — agente. Sin correo no envía nada y tiene que decir `CORREO_INVALIDO` (apagado dice `ACCION_DESCONOCIDA`):

   ```bash
   curl -sS -H 'Content-Type: text/plain' -d '{"accion":"pedirCodigo","correo":""}' "https://$D/movil/exec"
   ```

4. Efecto — Manuel, con **su** correo: «Olvidé mi contraseña» → el código llega en menos de 2 minutos, no cae en correo no
   deseado, y con él entra. Cierra sus otras sesiones. Probarlo con una casilla de Gmail y una de Outlook, si hay.
   Después, en un PC: recargar `https://$D/rce/`, «Olvidé mi contraseña» → «Enviarme el código» → código y contraseña nueva →
   «Guardar contraseña y entrar» → se ven las camas. En el celular hay que volver a entrar con esa contraseña. Entre un
   pedido y otro se esperan 2 minutos; a lo más 3 por hora y 6 por día por persona, sumados celular y PC.
5. Mirar que salió — agente: la línea dice cuántos, nunca a quién.

   ```bash
   ssh kaptus-hosting "grep 'Códigos por correo' ~/kaptus-data/cron.log | tail -5"
   ```

**Apagar:** `MOVIL_CODIGO_CORREO=` vacío — Manuel — y reiniciar. La app vuelve sola al formulario del PIN y `/rce/` deja de
ofrecer «Olvidé mi contraseña» al recargar; las contraseñas ya creadas siguen. La migración se puede dejar; para deshacerla, con el ajuste apagado: `manage.py migrate movil 0004`.

### Huella o Face ID verificados por el servidor (opcional, con el ingreso sin enlace ya encendido)

Para entrar sin escribir la contraseña en el teléfono propio (`servidor/LEEME.md`, «Huella o Face ID verificados por el
servidor»). **Está construido y apagado.** Cada paso necesita el OK de Manuel.

**Desplegar apagado:**

1. ⚠️ El `pip install -r requirements.txt` del despliegue (3.x) **instala `fido2`**. Antes, mirar qué cambiaría, sin instalar — agente. Tiene que
   nombrar solo `fido2` (usa `cryptography`, que ya está):

   ```bash
   ssh kaptus-hosting "~/virtualenv/kaptus-app/3.13/bin/pip install --dry-run 'fido2>=2.3,<3'; ~/virtualenv/kaptus-app/3.13/bin/pip show cryptography | grep Version"
   ```

2. Instalar, `pip check` y probar que carga — agente:

   ```bash
   ssh kaptus-hosting "~/virtualenv/kaptus-app/3.13/bin/pip check && ~/virtualenv/kaptus-app/3.13/bin/python -c 'import fido2.server; print(\"bien\")'"
   ```

3. La migración `movil 0006` (dos tablas nuevas en `default`, ninguna existente cambia), ensayada antes sobre una copia — agente.
   Con esto apagado, el sitio también funciona sin la librería y sin la migración.
4. Comprobar que sigue apagado — agente: tiene que decir `ACCION_DESCONOCIDA` (o `PUERTA_CERRADA` si `MOVIL_SIN_LLAVE` está apagado):

   ```bash
   curl -sS -H 'Content-Type: text/plain' -d '{"accion":"opcionesIngresoHuella"}' "https://$D/movil/exec"
   ```

5. Publicar la versión de la app que la trae en `/app/` («Publicar la app en /app/»).

**Encender (piloto):**

1. Requisitos: `MOVIL_SIN_LLAVE=1` ya encendido, y quienes prueban abren la app en `https://kaptus.kaironda.com/app/` y hablan con
   Django. En la página de GitHub no aparece nunca.
2. En el `.env`, `MOVIL_HUELLA_ORIGEN=https://kaptus.kaironda.com` (sin `/app/`) y `MOVIL_HUELLA=1` — Manuel — y reiniciar — agente.
   Si el sitio no arranca, el error nombra la variable: se vacía `MOVIL_HUELLA` y se reinicia.
3. El `curl` de arriba ahora entrega `flujo` y `opciones` con `"rpId": "kaptus.kaironda.com"` — agente.
4. Efecto — Manuel y otras una o dos personas, cada una en su teléfono: `docs/probar-huella.md`.
5. El interruptor es para todos: no hay lista de personas. Encendido, a cualquiera que entre desde un teléfono con lector se le
   ofrece. Para un piloto de 2 o 3, encenderlo cuando solo ellas usen `/app/`.
6. Mirar `huella_activada`, `login_huella` (detalle «servidor») y `huella_rechazada` en la Auditoría. Si `/salud` dice
   `bitacora: repuesto`, la huella sigue abriendo y esas líneas aparecen cuando vuelvan a su lugar. Si fallan las dos
   bitácoras, la huella responde que el servidor está ocupado y se entra con la contraseña.

**Apagar:** `MOVIL_HUELLA=` vacío — Manuel — y reiniciar. Todos entran con su contraseña, sin perder nada. Si se vuelve a encender,
las huellas siguen, salvo las de quien haya cambiado la clave. La migración se puede dejar; para deshacerla, con el
ajuste apagado: `manage.py migrate movil 0005`.

**Teléfono perdido:** «Olvidé mi contraseña» o un PIN temporal lo cortan todo. También «Quitar» en «Mi cuenta», desde otro teléfono.

**Cambio de dominio:** `MOVIL_HUELLA_ORIGEN` con el nuevo. Las huellas anteriores dejan de valer; cada persona entra con su
contraseña y la activa de nuevo.

### El PC de estación el día del corte

**Antes** (Manuel): la llave de estación de Django es nueva, no la de Google. Se crea en el Mac, se guarda fuera del repo y del
chat, y en el `.env` va solo su huella, `MOVIL_LLAVE_ESTACION_HASH`:

```bash
L=$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '='); printf '%s' "$L" | pbcopy; printf '%s' "$L" | shasum -a 256 | cut -d' ' -f1; unset L
```

Imprime la huella (va en el `.env`) y deja la llave en el portapapeles (va en un gestor de contraseñas). Reiniciar.

**Con el Apps Script todavía abierto a escrituras** (antes de `soloLecturaEncender()` y del traslado final), en cada PC: «Sincronizar ahora»
hasta que diga «0 por subir».

**Después del paso 4**, en cada PC, con Chrome o Edge:

1. Abrir este enlace, con la llave al final (por un canal privado, no por un grupo). La dirección va dentro a propósito: dice de qué
   servidor es la llave. Se puede abrir también antes del corte. La llave desaparece de la barra.

   ```text
   https://kaptus.kaironda.com/app/#estacion?u=https%3A%2F%2Fkaptus.kaironda.com%2Fmovil%2Fexec&t=<llave de estación>
   ```

   Para los demás PC sirve «Copiar enlace para otro PC» del primero. Los marcadores antiguos con `?t=` no sirven para Django.
   **Aunque el PC ya usara otra dirección:** la de `script.google.com` sigue con Google después del corte, y la de
   GitHub Pages sirve igual, pero con la llave nueva en su propio enlace.
2. «Acceso al sistema»: una persona de la dotación entra con su correo y su contraseña.
3. Si la dirección es nueva para ese PC, parte de cero: «Contraseña de la unidad» (la misma de siempre, **sin** marcar «Es el
   primer PC») y, en el PC del respaldo, «Elegir carpeta» con la **misma** carpeta. Si ahí dice que todavía no hay una
   contraseña, la referencia no llegó en el traslado: no crear otra, avisar.
4. Comprobar: «Este equipo» dice «Conectado al servidor de Kaptus» y «Con llave de estación»; «Sincronización», «0 por subir» y sin
   aviso rojo; un registro hecho en un celular llega al minuto.
5. Cambiar el acceso directo del escritorio a `https://kaptus.kaironda.com/app/#estacion` y cerrar la pestaña antigua.

**Todos los días:** la sesión vence a las 09:00 y a las 21:00. En el PC del respaldo alguien entra en cada turno; si nadie entra,
las hojas APK de ese turno no se guardan hasta que entre alguien, y ahí se ponen al día solas. Al irse, «Cerrar sesión o cambiar
de persona».

**Para que no dependa de eso (opcional, `MOVIL_PC_RESPALDO`):** es un cambio de seguridad, con el OK de Manuel. Trae la migración
`movil.0007`.
1. En el `.env`, `MOVIL_PC_RESPALDO=1` — Manuel — y reiniciar. Para completar también las hojas antiguas tras el traslado,
   `MOVIL_RESPALDO_DIAS_EGRESO=90` mientras se ponen al día; después, vacío (30).
2. En el PC de las hojas, con la llave de estación, la contraseña de la unidad y la carpeta ya puestas, entra Coordinación y en
   «Permiso del PC de respaldo» escribe un nombre y su contraseña.
3. Comprobar: «Cerrar sesión», firmar una APK de prueba en un celular con datos inventados y ver la hoja en la carpeta antes de 10 minutos.

El PC y el navegador tienen que quedar abiertos. Si el navegador se reinicia puede pedir confirmar el permiso de la carpeta, y eso sí
necesita a alguien. **Apagar:** «Quitar» en esa misma pantalla, o `MOVIL_PC_RESPALDO=` vacío y reiniciar.
Apagar el ajuste no borra los permisos: al encenderlo de nuevo vuelven a servir. Si el PC se perdió, se cambió o se borró su
configuración, hay que **«Quitar»**. El permiso tampoco se va con quien lo dio: revisar la lista cuando alguien deja la unidad.

**Orden obligatorio:** primero esta versión desplegada en el servidor **y** `MOVIL_SIN_LLAVE` encendida; después `servidor.json`.
Sin eso el PC entra y recibe datos, pero no lee los nombres ni guarda las hojas APK (la acción `leerReferencia` no existe).

**Vuelta atrás:** el PC que tenía enlace de Google vuelve solo, sin ingreso, al revertirse `servidor.json`. Uno que nació con Django
muestra «Falta conectar este celular a la unidad»: se usa la dirección de `script.google.com` con su enlace de antes.

### Volver atrás

En el orden contrario, para no dejar teléfonos golpeando una puerta cerrada:

1. Si hay registros en Django, primero lo de «Volver atrás» del espejo.
2. Revertir el PR de `servidor.json` (`"usar": "enlace"`). Un teléfono con enlace vuelve solo al Apps Script. Uno **sin** enlace
   muestra «Falta conectar este celular a la unidad»: hay que mandarle el enlace para celulares. Lo que no alcanzó a subir
   sigue guardado en él y sube al conectarlo.
3. Pasados los 10 minutos, `MOVIL_SIN_LLAVE=` vacío — Manuel — y reiniciar. El `curl` de arriba vuelve a decir `PUERTA_CERRADA`.

Si el problema es solo de seguridad (un ataque a las cuentas), el paso 3 se puede hacer primero: corta la entrada sin llave
de inmediato, y los teléfonos sin enlace quedan sin servidor hasta el paso 2.

---

## RUT obligatorio: revisar antes del corte

La regla (LEEME, diferencia 41) rige apenas se despliega; no trae migración ni interruptor. Desplegar el servidor y publicar
la app en la misma ventana (los comandos de abajo van con la sesión SSH ya abierta en el hosting): una app anterior que ingrese sin RUT recibe `RCE_FALTA_IDENTIFICACION` y lo muestra como texto
crudo (el paciente queda en el celular y no en el RCE hasta completarlo).

1. **Interruptores del RUT en el celular (solo lectura; cambiarlos es un cambio de datos: OK de Manuel).** Sin la fila en
   CONFIG, `KAPTUS_RUT_CELULAR` vale **apagado** en Django (en el Apps Script, encendido): el celular no muestra los botones
   de exámenes y las hojas APK del PC salen «FALTA RUN» aunque el RCE tenga el RUT. Para que lleguen hacen falta las dos
   cosas: `KAPTUS_RUT_CELULAR` distinto de `FALSE` y al menos una dirección en `SYNAPSE_URL` o `LIS_URL`.
   ```bash
   cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py shell -c "from rce.logica import config; t = config.tabla(); print({k: ('con direccion' if t.get(k) else 'vacia') if 'URL' in k else t.get(k, 'SIN FILA = apagado') for k in ('KAPTUS_RUT_CELULAR', 'KAPTUS_NOMBRES_CELULAR', 'SYNAPSE_URL', 'LIS_URL')})"
   ```
2. **Quién quedó sin RUT, tras el traslado final.** Dice solo números de cama, nunca nombres ni RUT. Esos pacientes se
   siguen atendiendo; sus tarjetas muestran «Falta RUT» hasta completarlo.
   ```bash
   cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py shell -c "from rce.logica import camas, config, repo; print([c['ID_CAMA'] for c in repo.leer('CAMAS_ESTADO') if config.es_verdadero(c.get('OCUPADA')) and not camas.rut_identifica(c.get('RUT'))])"
   ```
3. **Camas de prueba vacías:** nadie entra dos veces; un paciente que quedó en una cama de prueba con su RUT no se podrá
   ingresar en la suya (`RCE_YA_HOSPITALIZADO`).
4. **Después del corte:** ingresar en una cama de prueba a un paciente inventado sin RUT (se rechaza), con un código (entra
   y dice «Falta RUT») y completarle un RUT inventado (el aviso se va).

## Solo en dispositivo real

Estos ítems no los puede correr el agente. Quedan sin marcar en el PR o en el informe hasta que Manuel (o Diego)
los haga:

- [ ] **Paso 6:** escanear el QR de la cuenta de Manuel y, del lado de Diego, abrir el enlace, poner la contraseña
  y escanear su QR. Requiere los teléfonos con la app de autenticación.
- [ ] **Paso 8:** configurar la app de TENS con el enlace al servidor nuevo, activarla con el código y anotar un
  control. Requiere un teléfono real con la app publicada (el conteo del agente lo comprueba después).
- [ ] **Paso 9:** el ensayo de `RESTAURAR.md`. Requiere el Mac de Manuel con la llave privada.
- [ ] **Paso 10:** ver la fila de «Caídas» en la planilla y que lleguen los dos correos. Requiere la cuenta de
  Google de Manuel.

---

## Cambio de la dirección de la app (cuando el host nuevo responda)

Hoy Kaptus TENS publicado sigue hablando con el servidor de la cuenta vieja (`kaptus.ficli.nexsecure.cl`). Esa
dirección **no se cambia** hasta que el host nuevo pase este guion completo (Paso 8 con `ok: true`, Paso 9 y las
«Comprobaciones de IP y HTTPS»): cambiarla antes rompería la app en producción. Ese día, en un PR propio:

1. `src/datos/servidorJson.ts`, línea 40: `export const HOST_DJANGO = "kaptus.ficli.nexsecure.cl";` → el valor de
   `$D`. Es el **único** lugar del código de la app donde vive el host; la lista de destinos permitidos y las
   pruebas lo toman de ahí.
2. `public/servidor.json`, línea 5 (`direcciones.django`): la misma dirección, `https://<D>/movil/exec`. Si no
   coincide con la constante, la app rechaza el archivo entero (ver `servidor/LEEME.md`, «servidor.json»).
3. `src/datos/servidorJson.test.ts`, línea 60: el valor fijado a propósito en la prueba «la dirección de Django no
   cambió». `npm run check` tiene que pasar con los tres cambios juntos.
4. La propiedad `URL_SALUD` del vigía (Apps Script, paso 5 de «Instalación del vigía») pasa a `https://<D>/salud`.

`usar` en `public/servidor.json` es `"django"` desde el corte del 21-dic-2026; volverlo a `"enlace"` es la vuelta atrás.

---

## Publicar la app en /app/

La app del celular (los TENS entran por la misma; `/app/tens/` lleva a `/app/`) se puede servir desde `https://kaptus.kaironda.com/app/`
además de GitHub Pages. LiteSpeed entrega directo lo que está en `~/domains/kaptus.kaironda.com/public_html/`, sin
pasar por Django (comprobado con un archivo suelto); `/app/` está libre (hoy da 404) y la raíz `/` es el POST de
TENS en Django, por eso la app no va en la raíz.

- Es un paquete **aparte** del de Django (`kaptus-app-web-<C>.tar.gz`, de `empaquetar-app.sh`). No toca
  `~/kaptus-app`, la base, el `.env` ni el crontab, y no reinicia nada.
- **No hace falta tocar `KAPTUS_ORIGENES`.** Desde `/app/` la app le pide a su propio origen (`/movil/exec`): el servidor nunca rechaza por `Origin`, solo omite la cabecera CORS, que el navegador no exige en
  mismo origen (pruebas `test_mismo_origen_fuera_de_la_lista_se_atiende_igual` en `movil` y `tens`).
- `src/datos/servidorJson.ts` ya permite `https://kaptus.kaironda.com/movil/exec`. `public/servidor.json` dice
  `"usar": "django"` desde el corte (21-dic-2026). Si el paquete dijera `"enlace"`, los teléfonos volverían al servicio anterior.
- Requisito: el certificado de `kaptus.kaironda.com` emitido (0.2). Sin HTTPS válido el teléfono no instala la app ni
  registra el service worker.
- **Portón:** se publica solo lo mergeado en `main` y con OK de Manuel para esta publicación.

**Antes de que un celular se cambie a la dirección nueva.** `https://kaptus.kaironda.com/app/` es **otro origen**
que `https://…github.io/RCE-ALMA/`: otro almacenamiento (IndexedDB, borradores, sesión, PIN), otro service worker y
otra app instalada. Cada celular **parte de cero** en la dirección nueva. Por eso, en cada teléfono: (1) en la app
vieja, enviar todo lo pendiente y comprobar que no queda nada por enviar; (2) abrir el **enlace de configuración**
con el sitio nuevo (en el panel de la estación, campo del sitio: `https://kaptus.kaironda.com/app/`; el valor por
defecto, `SITIO_PWA` en `src/estacion/PanelLlave.tsx`, sigue en GitHub Pages hasta que se decida cambiarlo en un PR
propio); (3) instalar el ícono nuevo y, cuando la nueva funcione, quitar el viejo. GitHub Pages sigue publicado igual.

### A0. El paquete (en el Mac)

```bash
cd ~/Developer/RCE-ALMA && git fetch origin && git rev-parse --short origin/main
```

```bash
C=<commit corto de arriba>; F=$(date +%Y-%m-%d_%H%M%S); D=kaptus.kaironda.com; echo "$C $F $D"
```

```bash
cd ~/Developer/RCE-ALMA && git merge-base --is-ancestor "$C" origin/main && echo EN_MAIN
```

Salida esperada: `EN_MAIN`. Si no sale, se detiene.

```bash
mkdir -p ~/kaptus-paquetes && cd ~/Developer/RCE-ALMA && bash servidor/despliegue/empaquetar-app.sh "$C" ~/kaptus-paquetes
```

Compila desde el commit (no desde la carpeta de trabajo) con `npm ci`, `VITE_BASE=/app/ VITE_EXIGIR_CONFIG=1 npm
run build` y `VITE_BASE=/app/ npm run build:tens`, como `.github/workflows/desplegar.yml`. Necesita red. El log de npm
y Vite sale por stderr; al final, salida esperada:

```text
Paquete: /Users/<usuario>/kaptus-paquetes/kaptus-app-web-<C>.tar.gz
Suma:    /Users/<usuario>/kaptus-paquetes/kaptus-app-web-<C>.tar.gz.sha256
Versión: <C>
Archivos: <unos 29>
```

Si el build no trae `index.html`, `manifest.webmanifest`, `sw.js`, `servidor.json` (y los de `tens/`), o el
`index.html` no apunta a `/app/assets/`, el script falla sin escribir el paquete.

```bash
tar -xzOf ~/kaptus-paquetes/kaptus-app-web-$C.tar.gz app/VERSION && tar -tzf ~/kaptus-paquetes/kaptus-app-web-$C.tar.gz | grep -vcE '^app(/|$)' || true
```

Salida esperada: `<C>` y `0` (nada fuera de `app/`).

### A1. Respaldo de la app publicada (si existe)

```bash
ssh kaptus-hosting "cd ~/domains/kaptus.kaironda.com/public_html && if [ -d app ]; then umask 077 && tar -czf ~/kaptus-data/predeploy/app-web-$F.tar.gz app && ls -l ~/kaptus-data/predeploy/app-web-$F.tar.gz && cat app/VERSION; else echo SIN_APP_PREVIA; fi"
```

Salida esperada: el archivo (`-rw-------`, tamaño mayor que 0) y la versión que estaba publicada, o
`SIN_APP_PREVIA` la primera vez. Se anota lo que salió.

### A2. Subir el paquete

```bash
scp ~/kaptus-paquetes/kaptus-app-web-$C.tar.gz ~/kaptus-paquetes/kaptus-app-web-$C.tar.gz.sha256 kaptus-hosting:kaptus-data/paquetes/
```

Salida esperada: dos líneas de avance al 100 %, sin errores.

### A3. Comprobar la suma

```bash
ssh kaptus-hosting "cd ~/kaptus-data/paquetes && sha256sum -c kaptus-app-web-$C.tar.gz.sha256"
```

Salida esperada: `kaptus-app-web-<C>.tar.gz: OK`. Cualquier otra cosa detiene la publicación.

### A4. Extraer en una carpeta de preparación (fuera de `public_html`)

```bash
ssh kaptus-hosting "rm -rf ~/kaptus-data/app-nueva && mkdir -p ~/kaptus-data/app-nueva && tar -xzf ~/kaptus-data/paquetes/kaptus-app-web-$C.tar.gz -C ~/kaptus-data/app-nueva && cat ~/kaptus-data/app-nueva/app/VERSION && ls ~/kaptus-data/app-nueva/app"
```

Salida esperada: `<C>` y la lista con `VERSION`, `assets`, `index.html`, `manifest.webmanifest`, `servidor.json`,
`sw.js`, `tens` y los íconos. Si el GNU tar avisa algo, se detiene.

### A5. Poner la versión nueva en `public_html/app` y permisos

La versión anterior **no se borra**: se mueve a `~/kaptus-data/app-anterior-$F` (para «Volver atrás»).

```bash
ssh kaptus-hosting "cd ~/domains/kaptus.kaironda.com/public_html && if [ -d app ]; then mv app ~/kaptus-data/app-anterior-$F; fi && mv ~/kaptus-data/app-nueva/app app && rmdir ~/kaptus-data/app-nueva && find app -type d -exec chmod 755 {} + && find app -type f -exec chmod 644 {} + && cat app/VERSION && stat -c '%a %n' app app/index.html app/sw.js app/tens"
```

Salida esperada: `<C>`, y `755 app`, `644 app/index.html`, `644 app/sw.js`, `755 app/tens`.

### A6. Comprobaciones

Si el certificado todavía no está emitido, cada `curl` lleva `--resolve kaptus.kaironda.com:443:147.124.195.34 -k`
(como en 0.0), y se repiten sin `-k` cuando esté.

```bash
curl -sS -o /dev/null -w '%{http_code} %{content_type}\n' https://$D/app/ && curl -sS https://$D/app/ | grep -c 'src="/app/assets/'
```

Salida esperada: `200 text/html…` y `1`. Si sale `404` con la página de Django (o cualquier HTML que no sea la app),
la petición se fue a Passenger: **se detiene** y se vuelve atrás; no se improvisa un `.htaccess`. (Pasó en la
primera publicación, 12-dic-2026: los archivos salían por su nombre pero `/app/` caía en Django. Desde entonces el
paquete trae `app/.htaccess`, copia de `servidor/despliegue/app.htaccess`, probado ese día en una carpeta
desechable: entrega `index.html` en `/app/`, pone el tipo del manifest y quita la caché de `sw.js`,
`index.html`, `servidor.json`, `VERSION` y el manifest.)

```bash
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' https://$D/app
```

Salida esperada: `301 https://kaptus.kaironda.com/app/` (por comprobar: es lo normal en LiteSpeed; si da otra cosa
se anota, no detiene).

```bash
curl -sS https://$D/app/servidor.json && curl -sS https://$D/app/VERSION
```

Salida esperada: el mismo contenido de `public/servidor.json` del commit (`"usar": "django"`, `direcciones.django`
= `https://kaptus.kaironda.com/movil/exec`) y `<C>`.

```bash
for r in app/manifest.webmanifest app/sw.js; do curl -sS -o /dev/null -w "%{http_code} %{content_type} $r\n" https://$D/$r; done
```

Salida esperada: dos `200`. `sw.js` tiene que venir con un tipo JavaScript (`application/javascript` o
`text/javascript`): con otro tipo el navegador no registra el service worker y se detiene. El tipo del manifest se
anota (con el `.htaccess` del paquete sale `application/manifest+json`; si sale otro, se informa, no detiene).

La entrada antigua de los TENS está cerrada y lleva a la app:

```bash
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' https://$D/app/tens/
```

Salida esperada: `302 https://kaptus.kaironda.com/app/`.

```bash
curl -sSI https://$D/app/sw.js | grep -iE '^(cache-control|expires):' || echo SIN_CABECERAS_DE_CACHE
```

Salida esperada: `cache-control: no-cache` (lo pone el `.htaccess` del paquete). Si `sw.js` o `index.html`
vinieran con caché larga (sin el `.htaccess` eran 7 días), las actualizaciones tardarían en llegar: se detiene.

Django sigue igual:

```bash
curl -sS https://$D/salud && curl -sS -w '\n%{http_code}\n' https://$D/movil/exec
```

Salida esperada: `/salud` con `"ok": true` y la versión de Django que ya estaba (no cambia con esta publicación), y
`/movil/exec` con un JSON `{"ok": false, "error": …}` y `200` (sin llave, la puerta responde que no).

### A7. Efecto prometido

En el navegador del Mac, `https://kaptus.kaironda.com/app/`: carga la app (pantalla de «sin configurar», porque se
compila con `VITE_EXIGIR_CONFIG=1`) y en las herramientas de desarrollo (Application → Service workers) aparece el
service worker con alcance `https://kaptus.kaironda.com/app/`. En
un celular real (instalar, configurar con el enlace y enviar un registro de prueba) va a «Solo en dispositivo real».

**Al cerrar:**

```bash
ssh kaptus-hosting "rm -f ~/kaptus-data/paquetes/kaptus-app-web-$C.tar.gz ~/kaptus-data/paquetes/kaptus-app-web-$C.tar.gz.sha256" && rm -f ~/kaptus-paquetes/kaptus-app-web-$C.tar.gz ~/kaptus-paquetes/kaptus-app-web-$C.tar.gz.sha256
```

`~/kaptus-data/app-anterior-$F` y el respaldo del A1 se conservan hasta la publicación siguiente.

### Volver atrás (app)

La versión fallida se aparta (no se borra) y vuelve la anterior. `A` es la carpeta que dejó el A5
(`/home/kaptus/kaptus-data/app-anterior-<fecha anotada>`):

```bash
A=/home/kaptus/kaptus-data/app-anterior-<fecha anotada>; echo "$A"
```

```bash
ssh kaptus-hosting "test -s '$A/index.html' && cd ~/domains/kaptus.kaironda.com/public_html && mv app ~/kaptus-data/app-fallida-$F && mv '$A' app && cat app/VERSION"
```

Salida esperada: la versión anterior. **Si era la primera publicación** (`SIN_APP_PREVIA` en el A1), no hay anterior:
solo se aparta la fallida y `/app/` vuelve a dar 404:

```bash
ssh kaptus-hosting "cd ~/domains/kaptus.kaironda.com/public_html && mv app ~/kaptus-data/app-fallida-$F && ls"
```

Después se repite el primer `curl` del A6 (esperado: la versión anterior, o `404` si era la primera). Los celulares
que ya cargaron la versión fallida toman la anterior al volver a abrir la app (el service worker se actualiza solo).

### Página de bienvenida del panel (`public_html/index.html`) — portón: OK de Manuel

DirectAdmin deja una página de bienvenida en `public_html/index.html`. Se quita **solo con OK de Manuel** en el
chat, y se aparta (no se borra):

```bash
ssh kaptus-hosting "cd ~/domains/kaptus.kaironda.com/public_html && ls -l index.html && mv index.html ~/kaptus-data/predeploy/bienvenida-$F.html"
```

Después: `curl -sS https://$D/salud` sigue con `"ok": true`, y el POST de TENS en `/` se comprueba como en el Paso 8
del brief (por el agente con el conteo, o en un teléfono).
