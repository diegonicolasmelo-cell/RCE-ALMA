"""Lo común de los comandos `rce_*` que trabajan sobre la base clínica."""
from django.conf import settings
from django.core.management.base import CommandError
from django.db import OperationalError

from rce.enrutador import ALIAS
from tens.servicio.acceso import base_ocupada


def alias_clinico() -> str:
    if ALIAS not in settings.DATABASES:
        raise CommandError("No hay base clínica configurada: falta DATABASE_RCE_URL.")
    return ALIAS


def error_de_la_base(que: str, error: Exception, duda: str = "") -> str:
    """Un error de la base contado sin su mensaje, que puede traer datos: el tipo, el código y qué hacer. `duda` reemplaza a
    `que` si no se sabe si alcanzó a confirmarse (p. ej. la conexión se cortó durante el COMMIT)."""
    codigo = error.args[0] if error.args and isinstance(error.args[0], int) else "sin código"
    if isinstance(error, OperationalError) and base_ocupada(error):
        consejo = "Otra persona estaba usando la base en ese momento. Repítelo."
    elif codigo == 1146 or "no such table" in str(error):
        consejo = "Falta una tabla: corre antes migrate --database rce."
    else:
        consejo = "Busca la causa antes de repetirlo."
        que = duda or que
    return f"La base no dejó terminar, {que} ({type(error).__name__}, {codigo}). {consejo}"
