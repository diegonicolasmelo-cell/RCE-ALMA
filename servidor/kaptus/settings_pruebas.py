"""Ajustes para pytest: DEBUG encendido y valores de ensayo NO secretos."""
import os

os.environ["DEBUG"] = "true"

from .settings import *  # noqa: E402,F401,F403

# Solo en pruebas: un hasher rápido para el PIN (en producción rige el PBKDF2 por defecto de Django).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# El modo de ensayo (rutas /_ensayo/*, refresco del censo al atender) se enciende solo donde una prueba lo pide.
KAPTUS_ENSAYO = False
