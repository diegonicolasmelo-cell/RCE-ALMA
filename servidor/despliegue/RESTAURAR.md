# Restaurar un respaldo de Kaptus TENS (ensayo en el Mac de Manuel)

Un respaldo vale solo si se pudo restaurar. Este ensayo se hace **en el Mac**, una vez al mes y después de
cualquier cambio en el respaldo: baja el último respaldo, lo descifra, lo carga en una base de prueba y comprueba
que la huella calce exactamente.

Reglas:

- La **llave privada de age vive solo en el Mac** (y en su copia fuera de línea). Nunca sube al servidor, a Drive
  ni al repo. El servidor tiene solo la pública (`~/kaptus-respaldo/llave-publica.txt`).
- No se escribe ninguna contraseña en un comando que quede en el historial ni en este archivo.
- Al terminar se borran la base de prueba y el archivo descifrado (paso 6). Se restaura **sobre una base de
  prueba**, nunca sobre la base viva: eso es un cambio de datos en producción y necesita el OK explícito de Manuel
  y antes este mismo ensayo.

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

`age-keygen` muestra la llave pública (`age1…`). Esa línea, y solo esa, va al servidor en
`~/kaptus-respaldo/llave-publica.txt`. Guarda una copia de la privada fuera de línea (gestor de contraseñas):
sin ella ningún respaldo se puede abrir.

Configura en el Mac el mismo remoto `drive-kaptus` que usa el servidor (`rclone config`, interactivo; lo hace
Manuel con su cuenta). En el servidor, Manuel carga `~/.my.cnf` con permisos 600 (sección `[client]` con
`user` y `password` de la base) y `KAPTUS_RESPALDO_REMOTO=drive-kaptus:kaptus-respaldos` en
`~/kaptus-app/.env`.

## 1. Bajar el último respaldo

```bash
mkdir -p ~/kaptus-ensayo && chmod 700 ~/kaptus-ensayo
```

```bash
rclone lsf drive-kaptus:kaptus-respaldos/diarios | sort | tail -2
```

Con la fecha que salió (por ejemplo `2026-12-09`):

```bash
rclone copy drive-kaptus:kaptus-respaldos/diarios ~/kaptus-ensayo --include "2026-12-09.*"
```

## 2. Descifrar

```bash
age -d -i ~/kaptus-llave-privada.txt -o ~/kaptus-ensayo/respaldo.sql.gz ~/kaptus-ensayo/2026-12-09.sql.gz.age
```

```bash
gunzip ~/kaptus-ensayo/respaldo.sql.gz
```

```bash
tail -1 ~/kaptus-ensayo/respaldo.sql
```

Debe decir `-- Dump completed on …`. Si `age` dice `no identity matched any of the recipients`, el servidor
está cifrando con otra llave pública: revisa `~/kaptus-respaldo/llave-publica.txt` **antes** de que se roten
los respaldos buenos.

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

**B: base vacía `ficli_kaptus_ensayo` creada por Manuel en el panel.** El archivo descifrado no se copia al
servidor: se manda por la tubería de ssh y entra directo a la base (el usuario y la contraseña de esa base van
en un archivo de opciones 600 en el servidor, igual que `~/.my.cnf`):

```bash
ssh <usuario>@<servidor> "mariadb --defaults-extra-file=~/.my.cnf ficli_kaptus_ensayo" < ~/kaptus-ensayo/respaldo.sql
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

Con la opción B, en el servidor y sin dejar la URL en el historial (`read -rs` no la muestra ni la guarda):

```bash
cd ~/kaptus-app && read -rs DATABASE_URL && export DATABASE_URL && ~/virtualenv/kaptus-app/3.12/bin/python manage.py migrate --check && ~/virtualenv/kaptus-app/3.12/bin/python manage.py kaptus_huella > ~/kaptus-data/tmp/huella-restaurada.json; unset DATABASE_URL
```

(se escribe `mysql://<usuario>:<clave>@localhost/ficli_kaptus_ensayo` y Enter; después se baja ese archivo al
Mac con `scp`).

## 5. Comparar

```bash
diff ~/kaptus-ensayo/huella-restaurada.json ~/kaptus-ensayo/2026-12-09.huella.json && echo "HUELLA IGUAL"
```

Debe imprimir solo `HUELLA IGUAL`. Cualquier línea distinta es un respaldo que no restaura lo que se volcó: se
avisa y no se da por bueno.

## 6. Limpiar

```bash
mariadb -e "DROP DATABASE ficli_kaptus_ensayo"
```

```bash
rm -f ~/kaptus-ensayo/respaldo.sql ~/kaptus-ensayo/2026-12-09.sql.gz.age ~/kaptus-ensayo/*.json && rmdir ~/kaptus-ensayo
```

Con la opción B, además: Manuel borra `ficli_kaptus_ensayo` en el panel y en el servidor
`rm -f ~/kaptus-data/tmp/huella-restaurada.json`.

## Respaldo previo a un despliegue

`manage.py kaptus_respaldo --solo-local` hace el mismo volcado comprobado y cifrado, pero lo deja en
`~/kaptus-data/predeploy/AAAA-MM-DD_HHMMSS.sql.gz.age` (con su `.huella.json`) y no sube ni rota nada. Se abre
igual que arriba, desde el paso 2, después de bajarlo con `scp`.
