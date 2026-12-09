# Restaurar un respaldo de Kaptus TENS (ensayo en el Mac de Manuel)

Un respaldo vale solo si se pudo restaurar. Este ensayo se hace **en el Mac**: una vez al mes, después de
cualquier cambio en el respaldo y, sí o sí, **justo después del primer respaldo real** (Tarea 9, Paso 9), antes
de dar el respaldo por bueno. Consiste en bajar el último respaldo, descifrarlo, cargarlo en una base de prueba y
comprobar que la huella calce exactamente.

Reglas:

- La **llave privada de age vive solo en el Mac** (y en su copia fuera de línea). Nunca sube al servidor, a Drive
  ni al repo. El servidor tiene solo la pública (`~/kaptus-respaldo/llave-publica.txt`), y el repo la fija en
  `servidor/despliegue/kaptus-respaldo.age.pub`.
- No se escribe ninguna contraseña en un comando que quede en el historial ni en este archivo.
- Se restaura **sobre una base de prueba**, nunca sobre la base viva: eso es un cambio de datos en producción y
  necesita el OK explícito de Manuel y, antes, este mismo ensayo.
- Al terminar se borran la base de prueba, el archivo descifrado y el archivo de opciones de ensayo (paso 6).

## Qué hay en el remoto

`drive-kaptus:kaptus-respaldos` (ajuste `KAPTUS_RESPALDO_REMOTO`):

```text
diarios/AAAA-MM-DD.sql.gz.age      # volcado de MariaDB, gzip y cifrado con age; se conservan los 30 más nuevos
diarios/AAAA-MM-DD.huella.json     # huella de la base volcada, sin cifrar: solo conteos y sha256 de los pk
mensuales/AAAA-MM.sql.gz.age       # el del día 1 (o el primero que salió bien en el mes); se conservan 12
mensuales/AAAA-MM.huella.json
```

La huella nunca trae valores de registros: por tabla de `tens`, el número de filas y el sha256 de sus pk
ordenados. `tens_paciente` va solo con su conteo (su pk puede ser un dato personal) y `tens_intento` no va
(cambia con cada petición y se borra a las 24 h).

## Preparación (una sola vez)

En el Mac:

```bash
brew install age rclone mariadb pkg-config
```

```bash
age-keygen -o ~/kaptus-llave-privada.txt
```

```bash
chmod 600 ~/kaptus-llave-privada.txt
```

```bash
age-keygen -y ~/kaptus-llave-privada.txt > ~/kaptus-llave-publica.txt
```

Guarda una copia de la privada fuera de línea (gestor de contraseñas): sin ella ningún respaldo se puede abrir.

**La pública en el repo.** Manuel copia `~/kaptus-llave-publica.txt` a
`servidor/despliegue/kaptus-respaldo.age.pub` y la sube con un PR (una llave pública de age no es secreta).
Mientras ese archivo no exista en el código desplegado, `kaptus_respaldo` falla sin respaldar nada.

**La pública en el servidor** (debe tener exactamente las mismas líneas `age1…` que la del repo):

```bash
ssh <usuario>@<servidor> "mkdir -p ~/kaptus-respaldo && chmod 700 ~/kaptus-respaldo"
```

```bash
scp ~/kaptus-llave-publica.txt <usuario>@<servidor>:kaptus-respaldo/llave-publica.txt
```

**El resto en el servidor** lo carga Manuel: `~/.my.cnf` (sección `[client]` con `user` y `password` de la base
viva) y, en `~/kaptus-app/.env`, `KAPTUS_RESPALDO_REMOTO=drive-kaptus:kaptus-respaldos`,
`KAPTUS_RESPALDO_AGE=~/gestor-offsite/bin/age`, `KAPTUS_RESPALDO_RCLONE=~/gestor-offsite/bin/rclone` y
`KAPTUS_RESPALDO_RCLONE_CONF=~/kaptus-respaldo/rclone.conf`. Después, en el servidor:

```bash
chmod 600 ~/.my.cnf ~/kaptus-respaldo/rclone.conf
```

En la sección `[drive-kaptus]` de `rclone.conf` va `use_trash = false`: así los respaldos rotados se borran de
verdad y no quedan ocupando cuota en la papelera de Drive.

Configura en el Mac el mismo remoto `drive-kaptus` (`rclone config`, interactivo; lo hace Manuel con su cuenta).

## 1. Bajar el último respaldo

```bash
mkdir -p ~/kaptus-ensayo && chmod 700 ~/kaptus-ensayo
```

```bash
rclone lsf drive-kaptus:kaptus-respaldos/diarios | sort | tail -2
```

Guarda la fecha que salió en una variable (vale para toda la sesión de la terminal; los pasos que siguen la usan):

```bash
F=2026-12-09
```

```bash
rclone copy drive-kaptus:kaptus-respaldos/diarios ~/kaptus-ensayo --include "$F.*"
```

## 2. Descifrar

```bash
age -d -i ~/kaptus-llave-privada.txt -o ~/kaptus-ensayo/respaldo.sql.gz ~/kaptus-ensayo/$F.sql.gz.age
```

```bash
gunzip ~/kaptus-ensayo/respaldo.sql.gz
```

```bash
tail -1 ~/kaptus-ensayo/respaldo.sql
```

Debe decir `-- Dump completed on …`. Si `age` dice `no identity matched any of the recipients`, el respaldo se
cifró con otra llave: se avisa **antes** de que se roten los respaldos buenos.

## 3. Cargar en una base de prueba

**A (recomendada): MariaDB local con Homebrew.**

```bash
brew services start mariadb
```

```bash
mariadb -e "CREATE DATABASE ficli_kaptus_ensayo CHARACTER SET utf8mb4"
```

```bash
mariadb ficli_kaptus_ensayo < ~/kaptus-ensayo/respaldo.sql
```

El volcado no trae `CREATE DATABASE` ni `USE`, así que entra en la base que se le indique.

**B: base vacía `ficli_kaptus_ensayo` en el servidor.**

> ⚠️ **Nunca con `~/.my.cnf`.** Ese archivo trae el usuario de la base viva, y el volcado empieza cada tabla con
> `DROP TABLE IF EXISTS`. Con esa credencial, equivocarse en una letra del nombre de la base (`ficli_kaptus` en
> vez de `ficli_kaptus_ensayo`) sería restaurar sobre producción sin el OK de los portones.

Manuel crea en el panel la base `ficli_kaptus_ensayo` y un usuario **que solo tenga permisos sobre esa base**, y
en el servidor deja sus datos en `~/.my-ensayo.cnf`: sección `[client]` con `user`, `password` y
`database=ficli_kaptus_ensayo`. Luego:

```bash
ssh <usuario>@<servidor> "chmod 600 ~/.my-ensayo.cnf"
```

Antes de cargar nada, comprueba a qué base y con qué usuario apunta ese archivo. Debe mostrar
`ficli_kaptus_ensayo` y el usuario de ensayo; si muestra otra cosa, no sigas:

```bash
ssh <usuario>@<servidor> "mariadb --defaults-extra-file=~/.my-ensayo.cnf -e 'SELECT DATABASE(), CURRENT_USER()'"
```

El archivo descifrado no se copia al servidor: se manda por la tubería de ssh y entra directo a la base.

```bash
ssh <usuario>@<servidor> "mariadb --defaults-extra-file=~/.my-ensayo.cnf ficli_kaptus_ensayo" < ~/kaptus-ensayo/respaldo.sql
```

## 4. Migraciones y huella contra la base de prueba

Con la opción A, desde el repo en el Mac (la primera vez, `.venv/bin/pip install -r requirements.txt`; con
`mariadb` y `pkg-config` de Homebrew, `mysqlclient` compila):

```bash
cd ~/Developer/RCE-ALMA/servidor && DEBUG=true DATABASE_URL="mysql://$(whoami)@localhost/ficli_kaptus_ensayo" .venv/bin/python manage.py migrate --check
```

```bash
cd ~/Developer/RCE-ALMA/servidor && DEBUG=true DATABASE_URL="mysql://$(whoami)@localhost/ficli_kaptus_ensayo" .venv/bin/python manage.py kaptus_huella > ~/kaptus-ensayo/huella-restaurada.json
```

`migrate --check` no debe listar migraciones pendientes (si el respaldo es de antes de una migración nueva,
lista esa sola: anótalo). `DEBUG=true` aquí solo pone valores de ensayo a los secretos de Django; la base de
Homebrew entra con el usuario del Mac, sin contraseña.

Con la opción B, en el servidor y sin dejar la URL en el historial (`read -rs` no la muestra ni la guarda). Se
escribe `mysql://<usuario de ensayo>:<clave>@localhost/ficli_kaptus_ensayo` y Enter:

```bash
cd ~/kaptus-app && read -rs DATABASE_URL && export DATABASE_URL && ~/virtualenv/kaptus-app/3.12/bin/python manage.py migrate --check && ~/virtualenv/kaptus-app/3.12/bin/python manage.py kaptus_huella > ~/kaptus-data/tmp/huella-restaurada.json; unset DATABASE_URL
```

Y se baja al Mac:

```bash
scp <usuario>@<servidor>:kaptus-data/tmp/huella-restaurada.json ~/kaptus-ensayo/huella-restaurada.json
```

## 5. Comparar

```bash
diff ~/kaptus-ensayo/huella-restaurada.json ~/kaptus-ensayo/$F.huella.json && echo "HUELLA IGUAL"
```

Debe imprimir solo `HUELLA IGUAL`. Cualquier línea distinta es un respaldo que no restaura lo que se volcó: se
avisa y no se da por bueno.

## 6. Limpiar

Opción A:

```bash
mariadb -e "DROP DATABASE ficli_kaptus_ensayo"
```

```bash
brew services stop mariadb
```

Opción B: Manuel borra en el panel la base `ficli_kaptus_ensayo` y su usuario, y en el servidor:

```bash
ssh <usuario>@<servidor> "rm -f ~/.my-ensayo.cnf ~/kaptus-data/tmp/huella-restaurada.json"
```

En los dos casos, en el Mac:

```bash
rm -f ~/kaptus-ensayo/respaldo.sql ~/kaptus-ensayo/$F.sql.gz.age ~/kaptus-ensayo/*.json && rmdir ~/kaptus-ensayo
```

## Respaldo previo a un despliegue

`manage.py kaptus_respaldo --solo-local` hace el mismo volcado comprobado y cifrado, pero lo deja en
`~/kaptus-data/predeploy/AAAA-MM-DD_HHMMSS.sql.gz.age` (con su `.huella.json`) y no sube ni rota nada. Se abre
igual que arriba, desde el paso 2, después de bajarlo con `scp`.
