"""Lo común de los comandos `rce_*` que trabajan sobre la base clínica."""
from django.conf import settings
from django.core.management.base import CommandError

from rce.enrutador import ALIAS


def alias_clinico() -> str:
    if ALIAS not in settings.DATABASES:
        raise CommandError("No hay base clínica configurada: falta DATABASE_RCE_URL.")
    return ALIAS
