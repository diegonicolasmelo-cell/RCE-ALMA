import importlib.util
import os
import re
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(nombre, defecto=False):
    valor = os.environ.get(nombre)
    if valor is None or valor == "":
        return defecto
    return valor.strip().lower() in ("1", "true", "yes", "si", "sí")


DEBUG = _bool("DEBUG")


def _secreto(nombre):
    valor = os.environ.get(nombre, "")
    if not valor and not DEBUG:
        raise ImproperlyConfigured(
            f"Falta la variable de entorno {nombre} (obligatoria con DEBUG apagado)."
        )
    return valor or f"ensayo-no-secreto-{nombre.lower()}"


SECRET_KEY = _secreto("SECRET_KEY")
KAPTUS_LLAVE_HASH = _secreto("KAPTUS_LLAVE_HASH")
KAPTUS_PIMIENTA = _secreto("KAPTUS_PIMIENTA")
KAPTUS_ZONA = os.environ.get("KAPTUS_ZONA") or "America/Santiago"
# Modo de ensayo (rutas /_ensayo/*, orígenes "*"): solo con KAPTUS_ENSAYO=1, nunca por DEBUG solo.
KAPTUS_ENSAYO = _bool("KAPTUS_ENSAYO", False)
_origenes = [o.strip() for o in os.environ.get("KAPTUS_ORIGENES", "").split(",") if o.strip()]
KAPTUS_ORIGENES = _origenes or (["*"] if KAPTUS_ENSAYO else [])

ALLOWED_HOSTS = ["*"] if DEBUG else [
    h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()
]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "Falta la variable de entorno ALLOWED_HOSTS (obligatoria con DEBUG apagado)."
    )

# Sin django.contrib.admin: administrar se hace solo en la pantalla de coordinación (diferencia 8).
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "tens",
    "coordinacion",
    "rce",
    "movil",
]
# SecurityMiddleware aplica la redirección a HTTPS, HSTS, nosniff y la política de referencia (sin él no valen).
# Sesión, CSRF, usuario y segundo factor son para la pantalla de coordinación; la API del teléfono (POST / y
# /exec) y /_ensayo/* llevan @csrf_exempt y no leen la sesión, así que siguen sin cookie (foco 2).
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]
# El cuerpo puede llegar a 5 000 000 de caracteres (hasta 20 MB en UTF-8); la vista aplica el tope y responde FORMATO.
DATA_UPLOAD_MAX_MEMORY_SIZE = 20_000_000
ROOT_URLCONF = "kaptus.urls"
WSGI_APPLICATION = "kaptus.wsgi.application"


# SQLite ignora select_for_update y por defecto abre las transacciones en modo diferido: con IMMEDIATE cada
# transacción toma el candado de escritura al empezar, así el candado del servicio serializa de verdad (un
# segundo escritor espera hasta `timeout` segundos y luego recibe «database is locked» → OCUPADO_REINTENTAR).
_SQLITE_OPCIONES = {"transaction_mode": "IMMEDIATE", "timeout": 10}


# MariaDB/MySQL: utf8mb4 (emoji y todo el plano Unicode), modo estricto (un texto largo falla, no se trunca),
# «read committed» y a lo más 10 s de espera por el candado (como el `timeout` de SQLite; InnoDB trae 50 s).
# La colación binaria sin relleno (utf8mb4_nopad_bin) de las tablas la pone solo la migración 0004.
_MYSQL_OPCIONES = {
    "charset": "utf8mb4",
    "isolation_level": "read committed",
    "connect_timeout": 5,  # un MariaDB colgado no deja ocupado un proceso de Passenger (p. ej. en /salud)
    "init_command": "SET sql_mode='STRICT_TRANS_TABLES', innodb_lock_wait_timeout=10",
}


def _base_de_datos(url=None):
    """Lee DATABASE_URL (o `url`). Usuario, contraseña y nombre van url-encoded (p. ej. `@` como `%40`).
    Los errores nombran la variable, nunca muestran la URL ni la contraseña."""
    if url is None:
        url = os.environ.get("DATABASE_URL", "")
    if not url:
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                "OPTIONS": dict(_SQLITE_OPCIONES)}
    from urllib.parse import unquote, urlparse

    u = urlparse(url)
    if u.scheme in ("sqlite", "sqlite3"):
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": u.path[1:] or BASE_DIR / "db.sqlite3",
                "OPTIONS": dict(_SQLITE_OPCIONES)}
    motores = {
        "postgres": "django.db.backends.postgresql",
        "postgresql": "django.db.backends.postgresql",
        "mysql": "django.db.backends.mysql",
    }
    if u.scheme not in motores:
        raise ImproperlyConfigured("DATABASE_URL con esquema no soportado.")
    try:
        puerto = u.port or ""
    except ValueError:
        raise ImproperlyConfigured("DATABASE_URL con puerto inválido.") from None
    nombre = unquote(u.path.lstrip("/"))
    if not nombre:
        raise ImproperlyConfigured("DATABASE_URL sin nombre de base.")
    base = {
        "ENGINE": motores[u.scheme],
        "NAME": nombre,
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "",
        "PORT": puerto,
    }
    if u.scheme == "mysql":
        base["OPTIONS"] = dict(_MYSQL_OPCIONES)
        base["CONN_MAX_AGE"] = 60
        # Sin COLLATION: la base de pruebas nace con la colación por defecto (como la de producción), así la 0004
        # es la que la deja binaria y las pruebas solo_mariadb la prueban de verdad.
        base["TEST"] = {"CHARSET": "utf8mb4"}
    return base


DATABASES = {"default": _base_de_datos()}

# Base clínica del RCE-KINE, aparte de la de TENS (diseño de la mudanza, 6.1). Sin DATABASE_RCE_URL el alias `rce`
# no existe: `migrate` no crea ninguna tabla clínica y los comandos `rce_*` se niegan. Con DEBUG (desarrollo y
# pruebas, solo datos inventados) cae en un SQLite propio. El enrutador impide que una tabla clínica nazca en la
# base de TENS, y al revés.
if os.environ.get("DATABASE_RCE_URL"):
    DATABASES["rce"] = _base_de_datos(os.environ["DATABASE_RCE_URL"])
elif DEBUG:
    DATABASES["rce"] = {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db_rce.sqlite3",
                        "OPTIONS": dict(_SQLITE_OPCIONES)}
DATABASE_ROUTERS = ["rce.enrutador.EnrutadorRce"]
# Llave de cifrado de nombre y RUT, y llave de las huellas (RUT y filas): distintas entre sí (6.3 y 6.6). Las carga
# Manuel en el .env; si se pierde la de identidad, los nombres no se recuperan. Obligatorias en cuanto hay base clínica.
RCE_LLAVE_IDENTIDAD = os.environ.get("RCE_LLAVE_IDENTIDAD", "")
RCE_LLAVE_HUELLA_RUT = os.environ.get("RCE_LLAVE_HUELLA_RUT", "")
if os.environ.get("DATABASE_RCE_URL"):
    # Con una base clínica de verdad las llaves se exigen siempre, también con DEBUG=true: las de relleno de abajo
    # están en el repo y cifrar con ellas un dato real sería no cifrarlo.
    if not RCE_LLAVE_IDENTIDAD or not RCE_LLAVE_HUELLA_RUT:
        raise ImproperlyConfigured(
            "Con DATABASE_RCE_URL hacen falta RCE_LLAVE_IDENTIDAD y RCE_LLAVE_HUELLA_RUT."
        )
    if RCE_LLAVE_IDENTIDAD == RCE_LLAVE_HUELLA_RUT:
        raise ImproperlyConfigured("RCE_LLAVE_IDENTIDAD y RCE_LLAVE_HUELLA_RUT deben ser distintas.")
elif DEBUG:
    # Solo sin DATABASE_RCE_URL (desarrollo y pruebas con datos inventados, en el SQLite propio).
    RCE_LLAVE_IDENTIDAD = RCE_LLAVE_IDENTIDAD or "ensayo-no-secreto-rce_llave_identidad"
    RCE_LLAVE_HUELLA_RUT = RCE_LLAVE_HUELLA_RUT or "ensayo-no-secreto-rce_llave_huella_rut"

# Puerta del celular de kinesiología (`movil/`, mudanza etapa 4). Huellas SHA-256 (hex) de la llave de la app y de
# la de estación (diseño 6.6); sin ellas la puerta responde PUERTA_CERRADA y nada más. Distintas de la de TENS.
MOVIL_LLAVE_HASH = os.environ.get("MOVIL_LLAVE_HASH", "").strip().lower()
MOVIL_LLAVE_ESTACION_HASH = os.environ.get("MOVIL_LLAVE_ESTACION_HASH", "").strip().lower()
# Pimienta del PIN del celular, propia (no la de TENS): obligatoria en cuanto la puerta tiene llave y DEBUG está apagado.
MOVIL_PIMIENTA = os.environ.get("MOVIL_PIMIENTA", "")
if not MOVIL_PIMIENTA:
    if (MOVIL_LLAVE_HASH or MOVIL_LLAVE_ESTACION_HASH) and not DEBUG:
        raise ImproperlyConfigured("Con MOVIL_LLAVE_HASH hace falta MOVIL_PIMIENTA (obligatoria con DEBUG apagado).")
    MOVIL_PIMIENTA = "ensayo-no-secreto-movil_pimienta" if DEBUG else ""
# Sesión del teléfono: se emite siempre; se EXIGE solo con MOVIL_EXIGIR_SESION=1 (decisión 1 del plan, bloque 5).
MOVIL_EXIGIR_SESION = _bool("MOVIL_EXIGIR_SESION", False)
# Primer PIN del celular (revisión G2): `temporal` (por defecto) exige el PIN temporal que emite coordinación con
# `manage.py movil_pin_temporal <correo>`; `libre` lo deja definir a quien tenga la llave de la app (como hoy).
MOVIL_PRIMER_PIN = "libre" if os.environ.get("MOVIL_PRIMER_PIN", "").strip().lower() == "libre" else "temporal"
# Ingreso sin enlace: 1 = la app entra sin la llave, solo con correo y clave, y todo lo demás exige sesión. APAGADO por
# defecto; se enciende en el corte (despliegue/GUION.md). La clave pasa a ser la única puerta: no arranca con la
# pimienta de relleno (tampoco con DEBUG) ni dejando que cualquiera defina el primer PIN.
MOVIL_SIN_LLAVE = _bool("MOVIL_SIN_LLAVE", False)
if MOVIL_SIN_LLAVE:
    if not os.environ.get("MOVIL_PIMIENTA", "").strip():
        raise ImproperlyConfigured("MOVIL_SIN_LLAVE exige MOVIL_PIMIENTA.")
    if MOVIL_PRIMER_PIN == "libre":
        raise ImproperlyConfigured("MOVIL_SIN_LLAVE no admite MOVIL_PRIMER_PIN=libre: el primer PIN exige el temporal.")
# Código de un solo uso por correo para crear o recuperar la clave (`movil/codigo.py`). APAGADO por defecto. Encendido
# exige la casilla completa; sin MOVIL_SIN_LLAVE queda inactivo. Los errores nombran la variable, nunca su valor.
MOVIL_CODIGO_CORREO = _bool("MOVIL_CODIGO_CORREO", False)
MOVIL_SMTP_HOST = os.environ.get("MOVIL_SMTP_HOST", "").strip()
_smtp_puerto = os.environ.get("MOVIL_SMTP_PUERTO", "").strip()
MOVIL_SMTP_PUERTO = int(_smtp_puerto) if re.fullmatch(r"[0-9]{1,5}", _smtp_puerto) else 0
MOVIL_SMTP_USUARIO = os.environ.get("MOVIL_SMTP_USUARIO", "").strip()
MOVIL_SMTP_CLAVE = os.environ.get("MOVIL_SMTP_CLAVE", "")
MOVIL_CORREO_REMITENTE = os.environ.get("MOVIL_CORREO_REMITENTE", "").strip()
if MOVIL_CODIGO_CORREO:
    for _nombre, _bien in (("MOVIL_SMTP_HOST", MOVIL_SMTP_HOST), ("MOVIL_SMTP_PUERTO", 0 < MOVIL_SMTP_PUERTO < 65536),
                           ("MOVIL_SMTP_USUARIO", MOVIL_SMTP_USUARIO), ("MOVIL_SMTP_CLAVE", MOVIL_SMTP_CLAVE),
                           ("MOVIL_CORREO_REMITENTE", re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",
                                                                   MOVIL_CORREO_REMITENTE))):
        if not _bien:
            raise ImproperlyConfigured(f"MOVIL_CODIGO_CORREO exige {_nombre} (falta o está mal escrita).")
# Con su estadía (`pid`), un control o evento del celular anterior al turno de ingreso: apagado (por defecto) entra, como
# decidió Diego el 8-dic-2026; encendido se rechaza. Encenderlo exige el acuerdo de Manuel y Diego. Las EVALUACIONES
# anteriores al ingreso se rechazan siempre.
MOVIL_CONTROLES_DESDE_INGRESO = _bool("MOVIL_CONTROLES_DESDE_INGRESO", False)
# Entrar con huella o Face ID verificado por el servidor (`movil/huella.py`). APAGADO por defecto; sin MOVIL_SIN_LLAVE queda
# inactivo. El origen es la dirección exacta de la app, sin ruta; su dominio queda grabado en cada llave: si cambia, cada
# persona entra con su clave y la activa de nuevo.
MOVIL_HUELLA = _bool("MOVIL_HUELLA", False)
MOVIL_HUELLA_ORIGEN = os.environ.get("MOVIL_HUELLA_ORIGEN", "").strip()
if MOVIL_HUELLA:
    if not (re.fullmatch(r"https://([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9](:[0-9]{1,5})?", MOVIL_HUELLA_ORIGEN)
            or (DEBUG and re.fullmatch(r"http://localhost(:[0-9]{1,5})?", MOVIL_HUELLA_ORIGEN))):
        raise ImproperlyConfigured("MOVIL_HUELLA exige MOVIL_HUELLA_ORIGEN: https:// y el dominio de la app, en minúsculas "
                                   "y sin ruta.")
    if importlib.util.find_spec("fido2") is None:
        raise ImproperlyConfigured("MOVIL_HUELLA exige la librería fido2 (requirements.txt).")
# Permiso propio del PC que guarda las hojas APK (`movil/pc_respaldo.py`). APAGADO por defecto; sin la sesión exigida queda
# inactivo.
MOVIL_PC_RESPALDO = _bool("MOVIL_PC_RESPALDO", False)
# Bloque 4a (servidor/LEEME.md, «Pantalla del RCE servida por Django»): solo lectura del corte (7.1), `token` de
# persona en el cuerpo de /rce/api (APAGADO por defecto, revisión del PR #64 M1: vale solo la cookie; las pruebas y
# la paridad lo encienden en kaptus/settings_pruebas.py) y la copia
# congelada del index.html de Diego que sirve GET /rce/ (la trae `manage.py rce_pantalla_traer`).
RCE_SOLO_LECTURA = _bool("RCE_SOLO_LECTURA", False)
RCE_API_TOKEN_CUERPO = _bool("RCE_API_TOKEN_CUERPO", False)
RCE_PANTALLA_INDEX = os.environ.get("RCE_PANTALLA_INDEX", "") or str(BASE_DIR / "rce" / "pantalla" / "diego" / "index.html")
# Espejo hacia la planilla (diseño 6.8, `rce/espejo/`): encendido, cada escritura de una hoja deja su tarea en la cola
# que vacía `manage.py rce_espejo`. APAGADO por defecto; se enciende en el corte (despliegue/GUION.md).
RCE_ESPEJO = _bool("RCE_ESPEJO", False)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "es"


# Pantalla de coordinación (Tarea 4): sesión de 8 h, contraseñas de 12 o más caracteres y segundo factor TOTP.
SESSION_COOKIE_AGE = 8 * 60 * 60
LOGIN_URL = "/coordinacion/entrar"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
OTP_TOTP_ISSUER = "RCE Kaptus"   # solo el rótulo de la app de códigos; los códigos ya guardados siguen valiendo
# Dirección pública del servidor (p. ej. https://kaptus.ejemplo.cl), para el enlace de invitación de coordinación.
KAPTUS_URL_PUBLICA = os.environ.get("KAPTUS_URL_PUBLICA", "").strip()
# Respaldo diario cifrado (Tarea 7). Programas y rutas; «~» se expande al usarlas. La contraseña de la base va en
# KAPTUS_RESPALDO_MYCNF (permisos 600, la carga Manuel), nunca en la línea de comandos ni en el entorno.
KAPTUS_RESPALDO_VOLCADO = os.environ.get("KAPTUS_RESPALDO_VOLCADO") or "mariadb-dump"
KAPTUS_RESPALDO_AGE = os.environ.get("KAPTUS_RESPALDO_AGE") or "age"
KAPTUS_RESPALDO_RCLONE = os.environ.get("KAPTUS_RESPALDO_RCLONE") or "rclone"
KAPTUS_RESPALDO_DESTINATARIO = os.environ.get("KAPTUS_RESPALDO_DESTINATARIO") or "~/kaptus-respaldo/llave-publica.txt"
# Llave pública de age fijada en el repo (la agrega Manuel con un PR): el destinatario del servidor debe ser idéntico.
KAPTUS_RESPALDO_DESTINATARIO_FIJADO = (os.environ.get("KAPTUS_RESPALDO_DESTINATARIO_FIJADO")
                                       or str(BASE_DIR / "despliegue" / "kaptus-respaldo.age.pub"))
# Configuración de rclone (se pasa como --config); vacío = la de rclone por defecto.
KAPTUS_RESPALDO_RCLONE_CONF = (os.environ.get("KAPTUS_RESPALDO_RCLONE_CONF") or "").strip()
KAPTUS_RESPALDO_REMOTO = (os.environ.get("KAPTUS_RESPALDO_REMOTO") or "").strip()
KAPTUS_RESPALDO_MYCNF = os.environ.get("KAPTUS_RESPALDO_MYCNF") or "~/.my.cnf"
# Archivo de opciones propio de la base clínica, si su usuario de MariaDB es otro (vacío = el mismo de arriba).
KAPTUS_RESPALDO_MYCNF_RCE = (os.environ.get("KAPTUS_RESPALDO_MYCNF_RCE") or "").strip()
KAPTUS_RESPALDO_TMP = os.environ.get("KAPTUS_RESPALDO_TMP") or "~/kaptus-data/tmp"
KAPTUS_RESPALDO_PREDEPLOY = os.environ.get("KAPTUS_RESPALDO_PREDEPLOY") or "~/kaptus-data/predeploy"
# Límite de la pantalla de coordinación: contraseñas o códigos errados por cuenta y por origen.
KAPTUS_LIMITE_COORD_CUENTA = (5, timedelta(minutes=15))
KAPTUS_LIMITE_COORD_ORIGEN = (20, timedelta(minutes=15))


def _ip_cabecera(texto):
    """Acepta «X-Forwarded-For» o «HTTP_X_FORWARDED_FOR» y devuelve la clave de request.META (vacío = REMOTE_ADDR)."""
    texto = texto.strip()
    if not texto:
        return ""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", texto):
        raise ImproperlyConfigured("KAPTUS_IP_CABECERA solo admite letras, números, «-» y «_».")
    clave = texto.upper().replace("-", "_")
    return clave if clave.startswith("HTTP_") else "HTTP_" + clave


# Origen de la IP del cliente (la lee la Tarea 3): vacío = REMOTE_ADDR; si no, la clave de request.META de la
# cabecera de la que se toma el ÚLTIMO valor (el que añadió el proxy de confianza).
KAPTUS_IP_CABECERA = _ip_cabecera(os.environ.get("KAPTUS_IP_CABECERA", ""))

# Límite de intentos (diferencia deliberada 6): (máximo, ventana). Pasado el máximo, entrar/activar (fallos) o toda
# petición (peticiones) responden OCUPADO_REINTENTAR y se audita «limite».
KAPTUS_LIMITE_FALLOS_ORIGEN = (20, timedelta(minutes=15))
KAPTUS_LIMITE_FALLOS_CORREO = (10, timedelta(minutes=15))
KAPTUS_LIMITE_PETICIONES_ORIGEN = (600, timedelta(minutes=1))
# Fallos de ingreso del celular por origen, solo con MOVIL_SIN_LLAVE: todo el hospital sale por una IP.
# TENS y coordinación siguen con los suyos. Por cuenta siguen el bloqueo al 5.º fallo y los 10 por correo.
MOVIL_LIMITE_FALLOS_ORIGEN = (300, timedelta(minutes=15))
# Lo mismo para el ingreso a la pantalla del RCE (/rce/), con su propio contador (Manuel, 17-dic-2026; antes, 20).
RCE_LIMITE_FALLOS_ORIGEN = (300, timedelta(minutes=15))

# Huella, por origen y aparte de los de la clave: 80 personas en el cambio de turno, varias veces cada una.
MOVIL_HUELLA_LIMITE_OPCIONES = (600, timedelta(minutes=15))
MOVIL_HUELLA_LIMITE_FALLOS = (300, timedelta(minutes=15))


def _tope(nombre, defecto):
    texto = os.environ.get(nombre, "").strip()
    if not texto:
        return defecto
    if not re.fullmatch(r"[0-9]{1,6}", texto) or int(texto) == 0:
        raise ImproperlyConfigured(f"{nombre} tiene que ser un número entero mayor que cero.")
    return int(texto)


# Pedidos de código por correo (exista o no el correo). Por origen es alto porque todo el hospital sale por una IP: 80
# personas que piden tres veces en una hora son 240. El total de envíos del día queda sobre lo que pueden gastar esas 80
# (6 cada una, 480): pedir a nombre de otros no deja a la unidad sin envíos. No debe pasar del tope del hosting.
MOVIL_CODIGO_LIMITE_ORIGEN = (_tope("MOVIL_CODIGO_TOPE_ORIGEN_HORA", 1000), timedelta(hours=1))
MOVIL_CODIGO_LIMITES_CORREO = ((1, timedelta(seconds=59)),
                               (_tope("MOVIL_CODIGO_TOPE_CORREO_HORA", 3), timedelta(hours=1)),
                               (_tope("MOVIL_CODIGO_TOPE_CORREO_DIA", 6), timedelta(hours=24)))
MOVIL_CODIGO_LIMITE_TOTAL = (_tope("MOVIL_CODIGO_TOPE_TOTAL_DIA", 1000), timedelta(hours=24))
# Hasta cuántos días después del egreso el PC de respaldo puede pedir el RUT para terminar la hoja.
MOVIL_RESPALDO_DIAS_EGRESO = _tope("MOVIL_RESPALDO_DIAS_EGRESO", 30)
# Límite de peticiones por origen de /movil/exec (revisión M3), con clave propia `mp:o:`. Los teléfonos del hospital
# salen por la misma IP y sincronizan cada 30 s: 1200 por minuto alcanza para 25 teléfonos con 24 peticiones cada uno.
MOVIL_LIMITE_PETICIONES_ORIGEN = (1200, timedelta(minutes=1))
# Lo mismo para POST /rce/api (revisión de seguridad del PR #44), con su propio contador `rce:o:`: las pantallas
# del RCE salen por la misma IP del hospital que los teléfonos y no deben comerse el cupo de ellos (ni al revés).
RCE_LIMITE_PETICIONES_ORIGEN = (1200, timedelta(minutes=1))
# Tope del cuerpo de POST /rce/api, revisado ANTES de leerlo y de autenticar. La petición más grande de la pantalla
# es REGISTRAR_FALLA_VM con la foto: el cliente la reduce a 1280 px en JPEG 0,8 (≈0,2–1 MB; en base64, ≈1,4 MB a lo
# más); los textos más largos (historia, 20 000 caracteres) no llegan a 100 KB. 3 MB deja holgura a la foto.
RCE_API_MAX_BYTES = 3_000_000
# Carpeta privada de las fotos de fallas de ventiladores (REGISTRAR_FALLA_VM; Diego las guardaba en Drive). Fuera del
# código desplegado (cada despliegue lo reemplaza) y fuera de lo que sirve el sitio; «~» se expande al usarla.
# «NO» apaga las fotos: la falla se registra igual, pero una foto se rechaza.
_fotos = (os.environ.get("RCE_FALLAS_FOTOS_DIR") or "~/kaptus-data/rce-fallas-fotos").strip()
RCE_FALLAS_FOTOS_DIR = "" if _fotos.upper() == "NO" else _fotos


def _cabecera_https(texto):
    """«NOMBRE=valor» -> (NOMBRE, valor) para SECURE_PROXY_SSL_HEADER; vacío -> None (se confía en is_secure())."""
    texto = texto.strip()
    if not texto:
        return None
    nombre, separador, valor = texto.partition("=")
    nombre, valor = nombre.strip(), valor.strip()
    if not separador or not nombre or not valor:
        raise ImproperlyConfigured("KAPTUS_HTTPS_CABECERA debe tener la forma NOMBRE=valor.")
    return (nombre, valor)


SECURE_PROXY_SSL_HEADER = _cabecera_https(os.environ.get("KAPTUS_HTTPS_CABECERA", ""))

# Con DEBUG apagado: solo HTTPS, cookies seguras y cabeceras de endurecimiento. Con DEBUG (pruebas, local) nada
# de esto aplica, para no redirigir el servidor local ni las pruebas.
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    CSRF_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Strict"
    CSRF_COOKIE_SAMESITE = "Strict"
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
    X_FRAME_OPTIONS = "DENY"
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"

# Ensayo de traslado del RCE (`manage.py rce_ensayo_traslado`): una base VACÍA que el comando llena, comprueba y
# vuelve a dejar vacía. Sin la variable usa un SQLite temporal (solo para datos inventados).
RCE_BASE_ENSAYO_URL = os.environ.get("DATABASE_RCE_ENSAYO_URL", "")
