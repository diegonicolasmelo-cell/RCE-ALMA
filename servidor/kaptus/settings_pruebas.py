"""Ajustes para pytest: DEBUG encendido y valores de ensayo NO secretos."""
import os

os.environ["DEBUG"] = "true"

from .settings import *  # noqa: E402,F401,F403
from .settings import _base_de_datos  # noqa: E402

# KAPTUS_PRUEBAS_DB=mysql://usuario:clave@host:puerto/base corre la batería sobre MariaDB: Django crea y borra
# `test_<base>` (utf8mb4 con la colación por defecto; la 0004 la deja binaria), nunca escribe en `<base>`. Sin ella, SQLite en memoria.
if os.environ.get("KAPTUS_PRUEBAS_DB"):
    DATABASES = {"default": _base_de_datos(os.environ["KAPTUS_PRUEBAS_DB"])}
    # La base clínica de pruebas va en el mismo servidor, en otra base (`test_<base>_rce`).
    DATABASES["rce"] = _base_de_datos(os.environ["KAPTUS_PRUEBAS_DB"])
    DATABASES["rce"]["NAME"] += "_rce"

# Solo en pruebas: un hasher rápido para el PIN (en producción rige el PBKDF2 por defecto de Django).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Las pruebas de /rce/api (y la paridad con Diego) mandan el `token` de una sesión del celular en el cuerpo, como
# api(accion, datos, token) de Diego. En producción va apagado (settings.py; revisión del PR #64, M1).
RCE_API_TOKEN_CUERPO = True

# El modo de ensayo (rutas /_ensayo/*, refresco del censo al atender) se enciende solo donde una prueba lo pide.
KAPTUS_ENSAYO = False
