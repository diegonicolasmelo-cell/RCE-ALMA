# Restaurar un respaldo de RCE Kaptus (ensayo en el Mac de Manuel)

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
rce/diarios/rce-AAAA-MM-DD.*       # lo mismo para la base clínica (30 y 12 propios); ver «La base clínica»
rce/mensuales/rce-AAAA-MM.*
```

En el host nuevo la carpeta es otra (`drive-kaptus:kaptus-respaldos-host-nuevo`, `GUION.md` 0.7): se usa el valor de
`KAPTUS_RESPALDO_REMOTO` del `.env` del servidor en todos los comandos de este archivo.

La huella nunca trae valores de registros: por tabla de `tens`, el número de filas y el sha256 de sus pk
ordenados. `tens_paciente` va solo con su conteo (su pk puede ser un dato personal) y `tens_intento` no va
(cambia con cada petición y se borra a las 24 h).

## Preparación (una sola vez)

En el Mac:

```bash
brew install age rclone mariadb@11.4 pkgconf uv
```

`mariadb@11.4` es la misma serie que usa el servidor. Homebrew no la deja en el `PATH`: estas dos líneas se corren en
**cada terminal nueva** en que se siga este archivo (la segunda la necesita `mysqlclient` para compilar):

```bash
export PATH=/opt/homebrew/opt/mariadb@11.4/bin:$PATH
```

```bash
export PKG_CONFIG_PATH=/opt/homebrew/opt/mariadb@11.4/lib/pkgconfig
```

El entorno de Python, en el clon del repo y con la versión de código que está en producción:

```bash
cd ~/Developer/RCE-ALMA/servidor && uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -r requirements.txt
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

El remoto `drive-kaptus` en el Mac es **opcional** (`rclone config`, interactivo; lo hace Manuel con su cuenta). Al
17-dic-2026 no está configurado: el paso 1 trae las otras dos maneras de bajar el respaldo.

## 1. Bajar el último respaldo

```bash
mkdir -p ~/kaptus-ensayo && chmod 700 ~/kaptus-ensayo
```

La carpeta del remoto y la fecha van en variables: valen para toda la sesión de la terminal y las usan los pasos que
siguen.

```bash
R=drive-kaptus:kaptus-respaldos-host-nuevo
```

```bash
F=2026-12-17
```

**Si el servidor responde** (solo lectura: pasa por su `rclone` y no escribe nada allá). Primero, qué fechas hay:

```bash
ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf lsl $R/diarios" | sort -k4 | tail -4
```

```bash
for a in $F.sql.gz.age $F.huella.json; do ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf cat $R/diarios/$a" > ~/kaptus-ensayo/$a; done
```

Las sumas de los dos lados deben ser iguales:

```bash
ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf hashsum sha256 $R/diarios --include '$F.*'"; shasum -a 256 ~/kaptus-ensayo/$F.*
```

**Si el servidor se perdió:** Manuel entra a drive.google.com con su cuenta, abre `kaptus-respaldos-host-nuevo` →
`diarios` (y `rce` → `diarios` para la clínica), baja los dos archivos de la fecha y los mueve a `~/kaptus-ensayo`.

**Con el remoto configurado en el Mac:**

```bash
rclone copy $R/diarios ~/kaptus-ensayo --include "$F.*"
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

Con su propia carpeta de datos dentro de `~/kaptus-ensayo` y sin red: no toca otra MariaDB del Mac y se borra entera al
terminar.

```bash
mariadb-install-db --no-defaults --basedir=/opt/homebrew/opt/mariadb@11.4 --datadir=$HOME/kaptus-ensayo/mariadb --auth-root-authentication-method=socket --auth-root-socket-user=$(whoami) --skip-test-db > /dev/null
```

```bash
nohup mariadbd --no-defaults --datadir=$HOME/kaptus-ensayo/mariadb --socket=/tmp/mysql.sock --skip-networking > /dev/null 2>&1 &
```

```bash
mariadb-admin ping
```

Debe decir `mysqld is alive` (si no, se repite a los pocos segundos).

```bash
mariadb -e "CREATE DATABASE kaptus_ensayo CHARACTER SET utf8mb4"
```

```bash
mariadb kaptus_ensayo < ~/kaptus-ensayo/respaldo.sql
```

El volcado no trae `CREATE DATABASE` ni `USE`, así que entra en la base que se le indique.

**B: base vacía `kaptus_ensayo` en el servidor.**

> ⚠️ **Nunca con `~/.my.cnf`.** Ese archivo trae el usuario de la base viva, y el volcado empieza cada tabla con
> `DROP TABLE IF EXISTS`. Con esa credencial, equivocarse en una letra del nombre de la base (`kaptus_kaptus` en
> vez de `kaptus_ensayo`) sería restaurar sobre producción sin el OK de los portones.

Manuel crea en el panel la base `kaptus_ensayo` y un usuario **que solo tenga permisos sobre esa base**, y
en el servidor deja sus datos en `~/.my-ensayo.cnf`: sección `[client]` con `user`, `password` y
`database=kaptus_ensayo`. Luego:

```bash
ssh <usuario>@<servidor> "chmod 600 ~/.my-ensayo.cnf"
```

Antes de cargar nada, comprueba a qué base y con qué usuario apunta ese archivo. Debe mostrar
`kaptus_ensayo` y el usuario de ensayo; si muestra otra cosa, no sigas:

```bash
ssh <usuario>@<servidor> "mariadb --defaults-file=\$HOME/.my-ensayo.cnf -e 'SELECT DATABASE(), CURRENT_USER()'"
```

El archivo descifrado no se copia al servidor: se manda por la tubería de ssh y entra directo a la base.

```bash
ssh <usuario>@<servidor> "mariadb --defaults-file=\$HOME/.my-ensayo.cnf kaptus_ensayo" < ~/kaptus-ensayo/respaldo.sql
```

## 4. Migraciones y huella contra la base de prueba

Con la opción A, desde el repo en el Mac (el entorno se crea en «Preparación»):

```bash
cd ~/Developer/RCE-ALMA/servidor && DEBUG=true DATABASE_URL="mysql://$(whoami)@localhost/kaptus_ensayo" .venv/bin/python manage.py migrate --check
```

```bash
cd ~/Developer/RCE-ALMA/servidor && DEBUG=true DATABASE_URL="mysql://$(whoami)@localhost/kaptus_ensayo" .venv/bin/python manage.py kaptus_huella > ~/kaptus-ensayo/huella-restaurada.json
```

`migrate --check` no debe listar migraciones pendientes (si el respaldo es de antes de una migración nueva,
lista esa sola: anótalo). `DEBUG=true` aquí solo pone valores de ensayo a los secretos de Django; la base de
Homebrew entra con el usuario del Mac, sin contraseña.

Con la opción B, en el servidor y sin dejar la URL en el historial (`read -rs` no la muestra ni la guarda). Se
escribe `mysql://<usuario de ensayo>:<clave>@localhost/kaptus_ensayo` y Enter:

```bash
cd ~/kaptus-app && read -rs DATABASE_URL && export DATABASE_URL && ~/virtualenv/kaptus-app/3.13/bin/python manage.py migrate --check && ~/virtualenv/kaptus-app/3.13/bin/python manage.py kaptus_huella > ~/kaptus-data/tmp/huella-restaurada.json; unset DATABASE_URL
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

**Django arranca contra la copia** (opción A). Se abre y se corta con `Ctrl-C`:

```bash
cd ~/Developer/RCE-ALMA/servidor && DEBUG=true DATABASE_URL="mysql://$(whoami)@localhost/kaptus_ensayo" .venv/bin/python manage.py runserver 127.0.0.1:8791 --noreload
```

En otra terminal, `curl -s http://127.0.0.1:8791/salud` debe traer `"ok": true` y `"base": "ok"`. `"respaldo": "viejo"`
es normal en una copia (trae la hora del respaldo anterior), y `/rce/` da 503 porque la pantalla solo viene en el
paquete.

## 6. Limpiar

Si también se restauró la clínica, primero se limpia esa (paso 5 de «La base clínica»).

Opción A:

```bash
mariadb -e "DROP DATABASE kaptus_ensayo"
```

```bash
mariadb-admin shutdown && sleep 3 && rm -rf ~/kaptus-ensayo/mariadb
```

Opción B: Manuel borra en el panel la base `kaptus_ensayo` y su usuario, y en el servidor:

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

## La base clínica

La base clínica (`kaptus_rce`) tiene su propio respaldo y se restaura aparte: nunca se carga un archivo en la base de la
otra. Los archivos llevan `rce-` en el nombre. Valen todas las reglas de arriba y dos más:

- Trae datos clínicos reales. Se restaura solo en el Mac (opción A) y se borra el mismo día (paso 5 de esta sección). La
  base `kaptus_rce_ensayo` del servidor no sirve para esto: es la del ensayo de traslado y tiene que estar vacía.
- El nombre, el RUT y el número de ficha vienen cifrados **dentro** de la base. La llave de age abre el respaldo, pero
  para leerlos hace falta además `RCE_LLAVE_IDENTIDAD`, que no está en ningún respaldo (`GUION.md`, 0.5.2).

**1. Bajar y descifrar** (con `R`, `F` y `~/kaptus-ensayo` como en los pasos 1 y 2; sin servidor, desde la web de Drive):

```bash
for a in rce-$F.sql.gz.age rce-$F.huella.json; do ssh kaptus-hosting "~/gestor-offsite/bin/rclone --config ~/kaptus-respaldo/rclone.conf cat $R/rce/diarios/$a" > ~/kaptus-ensayo/$a; done
```

```bash
age -d -i ~/kaptus-llave-privada.txt ~/kaptus-ensayo/rce-$F.sql.gz.age | gunzip > ~/kaptus-ensayo/rce.sql && tail -1 ~/kaptus-ensayo/rce.sql
```

Debe decir `-- Dump completed on …`.

**2. Cargar en una base de prueba nueva:**

```bash
mariadb -e "CREATE DATABASE kaptus_rce_restaurada CHARACTER SET utf8mb4" && mariadb kaptus_rce_restaurada < ~/kaptus-ensayo/rce.sql
```

**3. Migraciones y huella.** Las llaves `x1` y `x2` son de relleno: la huella no abre ni recalcula ningún dato.

```bash
cd ~/Developer/RCE-ALMA/servidor && export DEBUG=true RCE_LLAVE_IDENTIDAD=x1 RCE_LLAVE_HUELLA_RUT=x2 DATABASE_RCE_URL="mysql://$(whoami)@localhost/kaptus_rce_restaurada" && .venv/bin/python manage.py migrate rce --database rce --check && .venv/bin/python manage.py kaptus_huella --base rce --comparar ~/kaptus-ensayo/rce-$F.huella.json
```

La última línea debe ser `HUELLA IGUAL`; con `HUELLA DISTINTA en: …` el respaldo no se da por bueno. Aquí no se usa
`diff`: antes pueden salir avisos que no son una falla.

- Cada hoja compara sus filas y su **contenido** (la huella con llave guardada en cada fila, `x_huella`, que cambia con
  cualquier celda). Prueba que volvió la misma versión de cada fila; no vuelve a leer celda por celda.
- `su contenido cambió durante el volcado`: alguien corrigió esa hoja en ese momento, y se comparan solo sus filas.
- `rce_x_registro_acceso` y `rce_x_tarea_espejo` crecen mientras se usa la pantalla: se informa su conteo, sin exigirlo.
  Una diferencia de unas pocas filas es normal; muchas de menos, o `0 ahora`, se avisa.
- Las tablas sin `x_huella` (p. ej. `rce_x_propiedad_script`, los turnos asignados) comparan solo sus filas: un valor
  cambiado ahí no se vería.

**4. La llave guardada abre los nombres** (Manuel; con la copia de su gestor, no con la del servidor: es esa copia la que
se está probando). Se pega la llave y Enter; no se ve ni queda en el historial. Imprime solo una cuenta, ningún nombre:

```bash
read -rs RCE_LLAVE_IDENTIDAD && export RCE_LLAVE_IDENTIDAD && .venv/bin/python manage.py shell -v0 -c "from rce.logica import repo; print('nombres que se abren:', sum(1 for h in ('CAMAS_ESTADO', 'ARCHIVO_PACIENTES') for f in repo.leer(h) if f.get('NOMBRE')))"; unset RCE_LLAVE_IDENTIDAD
```

Un número mayor que 0 es lo correcto (0 solo si la base todavía no tiene pacientes). Si termina en `ErrorDeIdentidad`,
la copia guardada **no** es la llave de esa base: se avisa el mismo día, mientras el servidor aún tiene la buena.

**5. Limpiar:**

```bash
mariadb -e "DROP DATABASE kaptus_rce_restaurada"; rm -f ~/kaptus-ensayo/rce.sql ~/kaptus-ensayo/rce-$F.*; unset DEBUG DATABASE_RCE_URL RCE_LLAVE_HUELLA_RUT
```

**Sobre la base viva** (portón: OK explícito de Manuel para esa acción, y antes este ensayo en limpio). En orden:

1. **Que nadie escriba.** Detener la app no basta: el cron sigue entrando a la base cada minuto (`kaptus_minuto`, y
   `rce_espejo` si el espejo está en uso). Se detiene la app (`GUION.md`, Paso 10 del ensayo) y se sacan del crontab las
   líneas de Kaptus, con su copia. La copia no se pisa: si el archivo ya existe, el comando se niega. Salida esperada: `quedan 0`:

   ```bash
   ssh kaptus-hosting "umask 077; C=~/kaptus-data/crontab-restaurar.txt; P='manage.py (kaptus_|rce_)'; if [ -e \$C ]; then echo YA_HAY_UNA_COPIA; elif crontab -l > \$C && grep -qE \"\$P\" \$C; then grep -vE \"\$P\" \$C | crontab -; echo quedan \$(crontab -l | grep -cE \"\$P\"); else rm -f \$C; echo NO_HABIA_TAREAS; fi"
   ```

   `YA_HAY_UNA_COPIA`: se detiene y se mira ese archivo (`grep -cE 'manage.py (kaptus_|rce_)'`) antes de seguir; es la
   única copia de las tareas.

   Después se espera a que termine lo que ya corría: `ssh kaptus-hosting "ps -u \$USER -o lstart,args | grep '[m]anage.py'"`
   no debe mostrar nada.
2. **Respaldo previo** de cómo está ahora: `kaptus_respaldo --solo-local`, con sus dos líneas.
3. **Cargar**, con `--defaults-file=\$HOME/kaptus-respaldo/my-rce.cnf` (no `--defaults-extra-file`: entraría con el usuario de
   TENS) y el nombre de la base escrito. El volcado reemplaza tabla por
   tabla (`DROP TABLE IF EXISTS`); una tabla que no esté en el volcado queda como estaba.
4. **Comprobar** en el servidor: `migrate rce --database rce --plan` y `kaptus_huella --base rce --comparar …`.
5. **Si el espejo está en uso**, antes de volver a encender nada: `rce_espejo --comprobar` (solo lectura). La base volvió a
   la hora del respaldo y la planilla no, y la cola restaurada también es la de esa hora. Si no dice `Base y planilla
   iguales`, el espejo queda detenido y Manuel y Diego deciden qué lado vale: correrlo, o usar `--pisar`, podría borrar
   de la planilla lo único que queda de esas horas.
6. **Reponer** el crontab, arrancar la app y mirar `/salud`:

   ```bash
   ssh kaptus-hosting "C=~/kaptus-data/crontab-restaurar.txt; P='manage.py (kaptus_|rce_)'; N=\$(grep -cE \"\$P\" \$C); if [ \"\$N\" -gt 0 ] && crontab \$C && crontab -l | diff - \$C; then echo CRONTAB_REPUESTO con \$N tareas; mv \$C \$C.usado-\$(date +%F_%H%M%S); else echo NO_REPUESTO; fi"
   ```

   El número debe ser el de tareas que había (3 al 12-dic-2026). Si el paso 5 dejó el espejo detenido, se repone sin su
   línea.

**Las dos copias no son del mismo instante.** Se toman una después de la otra: primero TENS, y la clínica cuando la primera
terminó de subir (segundos o minutos). Restaurar las dos deja ese desfase, y restaurar una sola la deja en otra hora que
la otra: un registro puede estar en una y faltar en la otra. Se dice en el informe y se revisa lo anotado en ese rato.

**Con SQLite** (desarrollo) el volcado no trae `DROP TABLE`: se carga en un archivo nuevo, `sqlite3 nueva.sqlite3 <
rce.sql`, y después se cambia por el viejo.

**Qué se ensayó (13-dic-2026, datos inventados).** En SQLite, con `age` y `rclone` reales y una carpeta local como
remoto: respaldar, borrar las dos bases, restaurar y comparar todas las celdas (TENS, 27 tablas y 390 filas; clínica, 47
tablas y 633 filas; iguales, y `HUELLA IGUAL` en las dos). En MariaDB 11.4 lo repite el CI (`pruebas-mariadb`,
`test_restaurar_las_dos_en_mariadb`) con `mariadb-dump` y `mariadb`.

**Con un respaldo real (17-dic-2026).** El nocturno de las 03:45, bajado de Drive, en el Mac y con la llave privada de
Manuel: `HUELLA IGUAL` en las dos bases (TENS, 30 tablas; clínica, 50), sin migraciones pendientes y Django respondiendo
`/salud` contra la copia. Las dos bases solo tenían datos inventados.

| Paso | Segundos |
|---|---|
| Bajar los 4 archivos de Drive, por el servidor | 21,5 |
| Descifrar y descomprimir las dos | 0,1 |
| Cargar TENS / clínica | 1,7 / 2,5 |
| `migrate --check` de las dos | 3,6 |
| Comparar las dos huellas | 3,5 |
| `check` y arranque de Django hasta `/salud` | 2,6 |
| **Total de máquina** | **35,5** |

La primera vez se suman unos 40 s de instalación (Homebrew, dependencias y MariaDB vacía) y el tiempo de escribir los
comandos. Los archivos eran de 15 y 24 KB: con los datos del traslado, bajar y cargar tardan más y **hay que volver a
medirlo**. No se probó: bajar desde la web de Drive, restaurar sobre la base viva ni el paso 4 de la clínica (la llave de
identidad del gestor), porque esa copia no tenía pacientes con nombre en esas hojas.
