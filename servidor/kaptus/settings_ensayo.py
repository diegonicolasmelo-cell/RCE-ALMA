"""Ajustes para `python manage.py tens_ensayo` (manage.py los elige solo para ese comando).

Solo permiten importar los ajustes sin las variables de producción: valores de relleno, no secretos. La llave
«ensayo», la pimienta de ensayo, la base temporal, KAPTUS_ENSAYO y los orígenes "*" los pone el propio comando."""
import os

for _nombre in ("SECRET_KEY", "KAPTUS_LLAVE_HASH", "KAPTUS_PIMIENTA"):
    os.environ[_nombre] = "ensayo-no-secreto-" + _nombre.lower()
os.environ["DEBUG"] = "false"
os.environ["ALLOWED_HOSTS"] = "127.0.0.1,localhost,[::1]"
os.environ["DATABASE_URL"] = ""  # nunca la base real: el comando abre una temporal

from .settings import *  # noqa: E402,F401,F403

# El servidor de ensayo es local y en http: sin redirección a HTTPS, HSTS ni cookies «solo HTTPS»
# (en producción rigen las de settings.py con DEBUG apagado).
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
