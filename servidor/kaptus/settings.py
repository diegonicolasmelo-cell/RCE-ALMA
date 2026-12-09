import os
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

INSTALLED_APPS = ["tens"]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]
# El cuerpo puede llegar a 5 000 000 de caracteres (hasta 20 MB en UTF-8); la vista aplica el tope y responde FORMATO.
DATA_UPLOAD_MAX_MEMORY_SIZE = 20_000_000
ROOT_URLCONF = "kaptus.urls"
WSGI_APPLICATION = "kaptus.wsgi.application"


# SQLite ignora select_for_update y por defecto abre las transacciones en modo diferido: con IMMEDIATE cada
# transacción toma el candado de escritura al empezar, así el candado del servicio serializa de verdad (un
# segundo escritor espera hasta `timeout` segundos y luego recibe «database is locked» → OCUPADO_REINTENTAR).
_SQLITE_OPCIONES = {"transaction_mode": "IMMEDIATE", "timeout": 10}


def _base_de_datos():
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                "OPTIONS": dict(_SQLITE_OPCIONES)}
    from urllib.parse import urlparse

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
    return {
        "ENGINE": motores[u.scheme],
        "NAME": u.path.lstrip("/"),
        "USER": u.username or "",
        "PASSWORD": u.password or "",
        "HOST": u.hostname or "",
        "PORT": u.port or "",
    }


DATABASES = {"default": _base_de_datos()}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "es"
