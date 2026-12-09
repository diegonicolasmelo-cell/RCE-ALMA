"""Lectura del `.env` del servidor (sin dependencias). Nunca imprime ni devuelve en un error los valores."""
import os
import stat
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

_VERDADERO = ("1", "true", "yes", "si", "sí")


def _valor(texto):
    texto = texto.strip()
    if len(texto) >= 2 and texto[0] == texto[-1] and texto[0] in "\"'":
        return texto[1:-1]
    return texto


def _leer(ruta):
    """CLAVE=valor por línea; ignora vacías, `#` y líneas sin `=`."""
    pares = {}
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        clave = clave.strip()
        if clave:
            pares[clave] = _valor(valor)
    return pares


def cargar_env(ruta, debug=None):
    """Carga `ruta` en `os.environ` sin pisar lo que ya esté y devuelve solo lo que cargó.

    Un archivo ausente se tolera. Fuera de DEBUG el archivo debe tener permisos 600 (los secretos no los lee
    otro usuario del servidor). `debug=None` lo deduce: el `DEBUG` del entorno, o si no existe, el del archivo.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        return {}
    pares = _leer(ruta)
    if debug is None:
        bruto = os.environ["DEBUG"] if "DEBUG" in os.environ else pares.get("DEBUG", "")
        debug = bruto.strip().lower() in _VERDADERO
    if not debug and stat.S_IMODE(ruta.stat().st_mode) != 0o600:
        raise ImproperlyConfigured(
            f"El archivo {ruta.name} debe tener permisos 600 (chmod 600) cuando DEBUG está apagado."
        )
    cargadas = {}
    for clave, valor in pares.items():
        if valor == "" or clave in os.environ:
            continue
        os.environ[clave] = valor
        cargadas[clave] = valor
    return cargadas


def cargar_env_del_proyecto(raiz):
    """Carga `<raiz>/.env` (lo usan passenger_wsgi.py y manage.py, para que el cron y SSH vean lo mismo)."""
    return cargar_env(Path(raiz) / ".env")
