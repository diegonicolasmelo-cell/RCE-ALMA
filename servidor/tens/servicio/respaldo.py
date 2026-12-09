"""Respaldo diario cifrado fuera del servidor (Tarea 7): volcado → comprobación → gzip → `age -R` → `rclone copyto`
→ verificación → rotación (30 diarios, 12 mensuales) → propiedad RESPALDO_EN.

Foco 4 del plan: un respaldo vacío, cortado o mal cifrado falla en voz alta (FallaRespaldo → CommandError, salida
≠ 0, stderr al correo del cron) y nunca sube ni rota. Las credenciales de la base van solo en el archivo de
opciones (`--defaults-extra-file`, permisos 600): nunca en la línea de comandos ni en el entorno de los programas.
Junto a cada respaldo sube `<fecha>.huella.json` sin cifrar: solo conteos y sha256 de los pk, nunca valores."""
import fcntl
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import zlib
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from django.apps import apps
from django.conf import settings
from django.db import connection, transaction

from tens.formato import iso
from tens.servicio import config

DIARIOS = 30
MENSUALES = 12
INTENTOS_VOLCADO = 3
ESPERA_PROGRAMA = 30 * 60  # segundos; un volcado o una subida colgada no deja el cron pegado para siempre
CABECERA_AGE = b"age-encryption.org/v1\n"
CANDADO = ".candado"
MARCA_FIN_MARIADB = "-- Dump completed"
MARCA_FIN_SQLITE = "COMMIT;"

# Tablas fuera de la huella: Intento cambia con cada petición (límite de intentos) y se borra a las 24 h, así que
# no sirve para comparar una restauración. Tablas con solo el conteo: su pk puede ser un dato personal (pid viene
# del censo real en la etapa 5), y un sha256 sin sal de pocos valores se puede adivinar.
TABLAS_FUERA_DE_LA_HUELLA = {"tens_intento"}
TABLAS_SOLO_CONTEO = {"tens_paciente"}

# Programas: solo este entorno mínimo pasa a mariadb-dump, age y rclone (nada de DATABASE_URL, MYSQL_PWD ni secretos).
_ENTORNO_PERMITIDO = {"PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR",
                      "XDG_CONFIG_HOME", "XDG_CACHE_HOME"}

_NOMBRE = re.compile(r"(?:(diarios)/(\d{4}-\d{2}-\d{2})|(mensuales)/(\d{4}-\d{2}))\.(?:sql\.gz\.age|huella\.json)")


class FallaRespaldo(Exception):
    """Falla del respaldo con un mensaje para el correo del cron (sin secretos)."""


# --------------------------------------------------------------------------------------------- rotación (pura)

def _clave(nombre: str) -> "tuple[str, str] | None":
    """("diarios", "AAAA-MM-DD") o ("mensuales", "AAAA-MM") si el nombre calza con el formato y la fecha existe."""
    m = _NOMBRE.fullmatch(nombre)
    if not m:
        return None
    carpeta, fecha = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    try:
        date.fromisoformat(fecha if carpeta == "diarios" else fecha + "-01")
    except ValueError:
        return None
    return carpeta, fecha


def que_borrar(nombres: "list[str]", hoy: date, diarios: int = DIARIOS, mensuales: int = MENSUALES) -> "list[str]":
    """Nombres a borrar: de `diarios/AAAA-MM-DD.*` se quedan las `diarios` fechas más nuevas y de
    `mensuales/AAAA-MM.*` los `mensuales` meses más nuevos (el respaldo y su huella van juntos). Nunca devuelve
    el de hoy, el del mes en curso ni un nombre que no calce con el formato."""
    por_carpeta: "dict[str, dict[str, list[str]]]" = {"diarios": {}, "mensuales": {}}
    for nombre in nombres:
        clave = _clave(nombre)
        if clave:
            por_carpeta[clave[0]].setdefault(clave[1], []).append(nombre)
    protegidas = {"diarios": hoy.isoformat(), "mensuales": hoy.isoformat()[:7]}
    borrar = []
    for carpeta, cuantos in (("diarios", diarios), ("mensuales", mensuales)):
        fechas = sorted(por_carpeta[carpeta], reverse=True)
        quedan = set(fechas[:cuantos]) | {protegidas[carpeta]}
        for fecha in fechas:
            if fecha not in quedan:
                borrar.extend(por_carpeta[carpeta][fecha])
    return sorted(borrar)


# --------------------------------------------------------------------------------------------- huella

def huella() -> dict:
    """Por tabla de `tens`: número de filas y sha256 de sus pk ordenados (uno por línea). Nunca valores de un
    registro ni pk sueltos; las tablas de TABLAS_SOLO_CONTEO van solo con su conteo."""
    tablas = {}
    for modelo in apps.get_app_config("tens").get_models():
        tabla = modelo._meta.db_table
        if tabla in TABLAS_FUERA_DE_LA_HUELLA:
            continue
        pks = sorted(modelo.objects.values_list("pk", flat=True))
        entrada = {"filas": len(pks)}
        if tabla not in TABLAS_SOLO_CONTEO:
            entrada["sha256"] = hashlib.sha256("\n".join(str(pk) for pk in pks).encode("utf-8")).hexdigest()
        tablas[tabla] = entrada
    return {"version": 1, "tablas": tablas}


def huella_json(h: dict) -> str:
    """Texto canónico de la huella (el mismo de `manage.py kaptus_huella`), para comparar con diff."""
    return json.dumps(h, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


# --------------------------------------------------------------------------------------------- programas

def _ruta(ajuste: str) -> Path:
    return Path(os.path.expanduser(str(getattr(settings, ajuste))))


def _programa(ajuste: str) -> str:
    return os.path.expanduser(str(getattr(settings, ajuste)))


def _entorno() -> dict:
    return {k: v for k, v in os.environ.items() if k in _ENTORNO_PERMITIDO or k.startswith("RCLONE_")}


def _sin_secretos(texto: str) -> str:
    clave = str(settings.DATABASES["default"].get("PASSWORD") or "")
    if clave:
        texto = texto.replace(clave, "***")
    return texto.strip()[-400:]


def _ejecutar(args: "list[str]", que: str, stdout=None) -> str:
    """Corre un programa sin shell, con el entorno mínimo. Código ≠ 0, programa ausente o colgado → FallaRespaldo."""
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=stdout if stdout is not None else subprocess.PIPE,
                           stderr=subprocess.PIPE, env=_entorno(), timeout=ESPERA_PROGRAMA)
    except FileNotFoundError:
        raise FallaRespaldo(f"{que}: no se encontró el programa {args[0]}.") from None
    except subprocess.TimeoutExpired:
        raise FallaRespaldo(f"{que}: no terminó en {ESPERA_PROGRAMA // 60} minutos.") from None
    error = _sin_secretos(r.stderr.decode("utf-8", "replace"))
    if r.returncode != 0:
        raise FallaRespaldo(f"{que} falló (código {r.returncode}): {error or 'sin mensaje'}")
    return r.stdout.decode("utf-8", "replace") if stdout is None else ""


# --------------------------------------------------------------------------------------------- volcado

def _motor() -> str:
    if connection.vendor in ("mysql", "sqlite"):
        return connection.vendor
    raise FallaRespaldo(f"El respaldo no sabe volcar una base {connection.vendor}.")


def _revisar_mycnf() -> Path:
    mycnf = _ruta("KAPTUS_RESPALDO_MYCNF")
    try:
        modo = mycnf.stat().st_mode
    except OSError:
        raise FallaRespaldo(f"Falta el archivo de opciones de MariaDB {mycnf} (KAPTUS_RESPALDO_MYCNF).") from None
    if not stat.S_ISREG(modo):
        raise FallaRespaldo(f"{mycnf} (KAPTUS_RESPALDO_MYCNF) no es un archivo.")
    if stat.S_IMODE(modo) & 0o077:
        raise FallaRespaldo(f"{mycnf} (KAPTUS_RESPALDO_MYCNF) debe tener permisos 600: otros pueden leerlo.")
    return mycnf


def _volcar_mysql(destino: Path) -> None:
    mycnf = _revisar_mycnf()
    nombre = str(settings.DATABASES["default"]["NAME"])
    args = [_programa("KAPTUS_RESPALDO_VOLCADO"), f"--defaults-extra-file={mycnf}", "--single-transaction",
            "--routines", "--default-character-set=utf8mb4", nombre]
    with open(destino, "wb") as salida:
        _ejecutar(args, "El volcado (mariadb-dump)", stdout=salida)


def _volcar_sqlite(destino: Path) -> None:
    """Alternativa B: vuelca la base como SQL (iterdump) dentro de una transacción, para leer una foto consistente."""
    try:
        with transaction.atomic():
            connection.ensure_connection()
            with open(destino, "w", encoding="utf-8") as salida:
                for linea in connection.connection.iterdump():
                    salida.write(linea + "\n")
    except (sqlite3.Error, OSError) as e:
        raise FallaRespaldo(f"El volcado de SQLite falló: {e}") from None


def _ultima_linea(ruta: Path) -> str:
    with open(ruta, "rb") as f:
        f.seek(max(0, ruta.stat().st_size - 4096))
        lineas = [l for l in f.read().decode("utf-8", "replace").splitlines() if l.strip()]
    return lineas[-1] if lineas else ""


def _comprobar_volcado(ruta: Path, motor: str) -> None:
    if ruta.stat().st_size == 0:
        raise FallaRespaldo("El volcado salió vacío: no se sube ni se rota nada.")
    marca = MARCA_FIN_MARIADB if motor == "mysql" else MARCA_FIN_SQLITE
    ultima = _ultima_linea(ruta)
    if not ultima.startswith(marca):
        raise FallaRespaldo(f"El volcado no termina con «{marca}» (quedó cortado): no se sube ni se rota nada.")


def _comprobar_tablas(ruta: Path, h: dict) -> None:
    """Cada tabla de la huella debe tener su CREATE TABLE en el volcado (un `.my.cnf` que apunta a otra base o a
    una vacía también termina con la marca de fin)."""
    creadas = set()
    patron = re.compile(r'CREATE TABLE (?:IF NOT EXISTS )?[`"]?([^`"\s(]+)')
    with open(ruta, encoding="utf-8", errors="replace") as f:
        for linea in f:
            if linea.startswith("CREATE TABLE"):
                m = patron.match(linea)
                if m:
                    creadas.add(m.group(1))
    faltan = sorted(set(h.get("tablas", {})) - creadas)
    if faltan:
        raise FallaRespaldo(f"El volcado no trae CREATE TABLE de {', '.join(faltan)}: ¿el .my.cnf apunta a otra base? "
                            "No se sube ni se rota nada.")


def _volcar_consistente(destino: Path) -> dict:
    """Vuelca y devuelve la huella de la base, que debe ser la misma antes y después del volcado; si la base
    cambió entre medio (alguien sincronizó), reintenta hasta INTENTOS_VOLCADO veces."""
    motor = _motor()
    for _ in range(INTENTOS_VOLCADO):
        antes = huella()
        if motor == "mysql":
            _volcar_mysql(destino)
        else:
            _volcar_sqlite(destino)
        _comprobar_volcado(destino, motor)
        if huella() == antes:
            _comprobar_tablas(destino, antes)
            return antes
    raise FallaRespaldo(f"La base cambió durante el volcado en {INTENTOS_VOLCADO} intentos seguidos: la huella "
                        "no calzaría con el respaldo. Reintenta más tarde.")


# --------------------------------------------------------------------------------------------- gzip y age

def _comprimir(origen: Path, destino: Path) -> None:
    try:
        with open(origen, "rb") as entrada, open(destino, "wb") as crudo, \
                gzip.GzipFile(filename="", mode="wb", fileobj=crudo, mtime=0) as salida:
            shutil.copyfileobj(entrada, salida, 1024 * 1024)
        # Se relee entero: comprueba el CRC y que el largo calce con el volcado.
        largo = 0
        with gzip.open(destino, "rb") as g:
            while bloque := g.read(1024 * 1024):
                largo += len(bloque)
    except (OSError, EOFError, zlib.error) as e:
        raise FallaRespaldo(f"gzip falló: {e}") from None
    if largo != origen.stat().st_size:
        raise FallaRespaldo("gzip falló: el comprimido no tiene el largo del volcado.")


def _llaves(ruta: Path, ajuste: str) -> "list[str]":
    """Líneas de llave de un archivo de destinatarios de age: solo públicas (age1… o ssh-…), al menos una."""
    try:
        texto = ruta.read_text(encoding="utf-8")
    except (OSError, ValueError):
        raise FallaRespaldo(f"No se pudo leer la llave pública {ruta} ({ajuste}).") from None
    if "AGE-SECRET-KEY" in texto.upper():
        raise FallaRespaldo(f"{ruta} trae una llave privada de age: la privada nunca va en el servidor ni en el repo. "
                            "Bórrala y deja solo la pública (age1…).")
    llaves = [l.strip() for l in texto.splitlines() if l.strip() and not l.strip().startswith("#")]
    if not llaves or not all(l.startswith(("age1", "ssh-ed25519 ", "ssh-rsa ")) for l in llaves):
        raise FallaRespaldo(f"{ruta} ({ajuste}) no trae una llave pública de age (age1…).")
    return llaves


def _revisar_destinatario() -> Path:
    """El destinatario del servidor debe traer exactamente las mismas llaves que la pública fijada en el repo
    (KAPTUS_RESPALDO_DESTINATARIO_FIJADO): así un respaldo cifrado con otra llave falla antes de existir."""
    fijado = _ruta("KAPTUS_RESPALDO_DESTINATARIO_FIJADO")
    if not fijado.is_file():
        raise FallaRespaldo(f"Falta la llave pública fijada en el repo {fijado} (KAPTUS_RESPALDO_DESTINATARIO_FIJADO): "
                            "Manuel la agrega con un PR. Sin ella no se respalda.")
    esperadas = _llaves(fijado, "KAPTUS_RESPALDO_DESTINATARIO_FIJADO")
    ruta = _ruta("KAPTUS_RESPALDO_DESTINATARIO")
    if sorted(_llaves(ruta, "KAPTUS_RESPALDO_DESTINATARIO")) != sorted(esperadas):
        raise FallaRespaldo(f"La llave pública del servidor {ruta} no es la fijada en el repo ({fijado.name}): "
                            "el respaldo quedaría cifrado con otra llave. No se respalda nada.")
    return ruta


def _cifrar(origen: Path, destino: Path, destinatario: Path) -> None:
    _ejecutar([_programa("KAPTUS_RESPALDO_AGE"), "-R", str(destinatario), "-o", str(destino), str(origen)],
              "El cifrado (age)")
    try:
        os.chmod(destino, 0o600)
        with open(destino, "rb") as f:
            cabecera = f.read(len(CABECERA_AGE))
        tamano = destino.stat().st_size
    except OSError:
        raise FallaRespaldo("El cifrado (age) no dejó el archivo de salida.") from None
    if cabecera != CABECERA_AGE or tamano <= len(CABECERA_AGE):
        raise FallaRespaldo("El cifrado (age) no produjo un archivo cifrado con age: no se sube nada.")


# --------------------------------------------------------------------------------------------- rclone

def _raiz_remota() -> str:
    base = str(settings.KAPTUS_RESPALDO_REMOTO).strip()
    return base if base.endswith(":") else base.rstrip("/")


def _remoto(nombre: str) -> str:
    base = _raiz_remota()
    return base + nombre if base.endswith(":") else f"{base}/{nombre}"


def _rclone(*args: str, que: str) -> str:
    conf = str(getattr(settings, "KAPTUS_RESPALDO_RCLONE_CONF", "") or "").strip()
    extra = ["--config", os.path.expanduser(conf)] if conf else []
    return _ejecutar([_programa("KAPTUS_RESPALDO_RCLONE"), *extra, *args], que)


def _tamano_remoto(nombre: str) -> int:
    texto = _rclone("lsf", "--format", "s", _remoto(nombre), que=f"La verificación de {nombre} (rclone lsf)").strip()
    try:
        return int(texto)
    except ValueError:
        raise FallaRespaldo(f"La verificación de {nombre} no encontró el archivo en el remoto.") from None


def _subir(local: Path, nombre: str) -> None:
    _rclone("copyto", str(local), _remoto(nombre), que=f"La subida de {nombre} (rclone copyto)")
    if _tamano_remoto(nombre) != local.stat().st_size:
        raise FallaRespaldo(f"La subida de {nombre} no calza en tamaño con el archivo local: no se rota nada.")


def _listar() -> "list[str]":
    texto = _rclone("lsf", "-R", "--files-only", _raiz_remota(), que="El listado del remoto (rclone lsf)")
    return [l.strip() for l in texto.splitlines() if l.strip()]


# --------------------------------------------------------------------------------------------- respaldar

def _escribir_privado(ruta: Path, texto: str) -> None:
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    os.chmod(ruta, 0o600)


def _carpeta_privada(ruta: Path) -> Path:
    ruta.mkdir(mode=0o700, parents=True, exist_ok=True)
    return ruta


def respaldar(ahora: datetime, solo_local: bool = False) -> dict:
    """Respaldo completo (o solo local, para antes de un despliegue). Devuelve un resumen sin datos; cualquier
    falla levanta FallaRespaldo antes de subir o rotar lo que no corresponde."""
    local = ahora.astimezone(ZoneInfo(settings.KAPTUS_ZONA))
    hoy = local.date()
    if not solo_local and not str(settings.KAPTUS_RESPALDO_REMOTO).strip():
        raise FallaRespaldo("Falta KAPTUS_RESPALDO_REMOTO (p. ej. drive-kaptus:kaptus-respaldos) en el .env.")
    destinatario = _revisar_destinatario()
    if _motor() == "mysql":
        _revisar_mycnf()

    carpeta_tmp = _carpeta_privada(_ruta("KAPTUS_RESPALDO_TMP"))
    candado = os.open(carpeta_tmp / CANDADO, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise FallaRespaldo("Hay otro respaldo en curso (candado tomado): no se corre otro a la vez.") from None
        _borrar_restos(carpeta_tmp)
        return _respaldar_con_candado(ahora, local, hoy, solo_local, destinatario, carpeta_tmp)
    finally:
        os.close(candado)  # cierra y suelta el candado


def _borrar_restos(carpeta: Path) -> None:
    """Borra lo que dejó una corrida que murió sin llegar a su finally (SIGKILL, OOM, límite del hosting): puede
    ser un volcado en claro. Se llama con el candado tomado, así que no hay otra corrida usándolo."""
    for resto in list(carpeta.glob("respaldo-*")) + list(carpeta.glob("volcado*")):
        if resto.is_dir() and not resto.is_symlink():
            shutil.rmtree(resto, ignore_errors=True)
        else:
            resto.unlink(missing_ok=True)


def _respaldar_con_candado(ahora, local, hoy, solo_local, destinatario, carpeta_tmp) -> dict:
    trabajo = Path(tempfile.mkdtemp(prefix="respaldo-", dir=carpeta_tmp))
    try:
        sql, comprimido, cifrado, archivo_huella = (trabajo / n for n in
                                                    ("volcado.sql", "volcado.sql.gz", "volcado.sql.gz.age", "huella.json"))
        os.close(os.open(sql, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        h = _volcar_consistente(sql)
        os.close(os.open(comprimido, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        _comprimir(sql, comprimido)
        _cifrar(comprimido, cifrado, destinatario)
        _escribir_privado(archivo_huella, huella_json(h))
        bytes_cifrados = cifrado.stat().st_size

        if solo_local:
            carpeta = _carpeta_privada(_ruta("KAPTUS_RESPALDO_PREDEPLOY"))
            sello = local.strftime("%Y-%m-%d_%H%M%S")
            destino = carpeta / f"{sello}.sql.gz.age"
            shutil.move(str(cifrado), destino)
            os.chmod(destino, 0o600)
            shutil.move(str(archivo_huella), carpeta / f"{sello}.huella.json")
            return {"archivo": str(destino), "bytes": bytes_cifrados}

        diario = f"diarios/{hoy.isoformat()}"
        _subir(cifrado, diario + ".sql.gz.age")
        _subir(archivo_huella, diario + ".huella.json")
        subidos = [diario + ".sql.gz.age", diario + ".huella.json"]
        nombres = _listar()
        mensual = f"mensuales/{hoy.isoformat()[:7]}"
        sube_mensual = hoy.day == 1 or mensual + ".sql.gz.age" not in nombres
        if sube_mensual:
            _subir(cifrado, mensual + ".sql.gz.age")
            _subir(archivo_huella, mensual + ".huella.json")
            subidos += [mensual + ".sql.gz.age", mensual + ".huella.json"]
        borrar = que_borrar(sorted(set(nombres) | set(subidos)), hoy)
        for nombre in borrar:
            _rclone("deletefile", _remoto(nombre), que=f"La rotación de {nombre} (rclone deletefile)")
        config.poner_prop("RESPALDO_EN", iso(ahora))
        return {"archivo": diario + ".sql.gz.age", "bytes": bytes_cifrados, "mensual": sube_mensual,
                "borrados": len(borrar)}
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)
