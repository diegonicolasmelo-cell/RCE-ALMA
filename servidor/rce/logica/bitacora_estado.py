"""¿Se puede escribir la bitácora? Lo muestra GET /salud: si no se puede, nadie puede guardar (`rce.logica.indivisible`).

Quien no pudo anotar deja una MARCA en la base `default` (la clínica puede ser la que falla). Sin marca, /salud solo lee
la última fila de cada tabla. Con marca, prueba a escribir una línea en cada una y la deshace: si puede, borra la marca
y vuelve a «ok» solo; si no, «falla». Mientras falla, la prueba se repite a lo más cada SEGUNDOS_ENTRE_PRUEBAS por
proceso: /salud es pública."""
import logging
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from rce.enrutador import ALIAS

registro_log = logging.getLogger("rce")

MARCA = "BITACORA_FALLA"
SEGUNDOS_ENTRE_PRUEBAS = 30
_RECIEN = "rce:bitacora_falla_reciente"


def hay_base() -> bool:
    return ALIAS in settings.DATABASES


def marcar() -> None:
    """Nunca lanza: quien llama ya está respondiendo por la falla de la bitácora."""
    from tens.servicio import config
    try:
        with transaction.atomic():
            if not config.prop(MARCA):
                config.poner_prop(MARCA, "1")
    except Exception as e:  # noqa: BLE001
        registro_log.error("BITACORA_FALLA sin marcar (%s)", type(e).__name__)


def _se_puede_leer() -> bool:
    from rce.models import RegistroAcceso

    from . import repo
    try:
        for hoja in ("AUDIT_LOG", "MOVIL_AUDITORIA"):
            repo._siguiente_fila(hoja)
        RegistroAcceso.objects.using(ALIAS).order_by("-pk").values_list("pk", flat=True).first()
        return True
    except Exception as e:  # noqa: BLE001
        registro_log.error("BITACORA_FALLA al leer (%s)", type(e).__name__)
        return False


def _se_puede_escribir(ahora: datetime) -> bool:
    from rce.models import RegistroAcceso
    from tens.formato import iso

    from . import fechas, ids, repo
    try:
        with transaction.atomic(using=ALIAS):
            repo.insertar("AUDIT_LOG", {"ID": ids.nuevo_uid("AUD", ahora), "TIMESTAMP": fechas.ahora_ts(ahora),
                                        "ACCION": "PRUEBA_SALUD", "RESUMEN": "prueba"})
            repo.insertar("MOVIL_AUDITORIA", {"registradoEn": iso(ahora), "accion": "prueba_salud"})
            RegistroAcceso.objects.using(ALIAS).create(en=ahora, quien="", accion="prueba_salud", episodios=["prueba"])
            transaction.set_rollback(True, using=ALIAS)
        return True
    except Exception as e:  # noqa: BLE001
        registro_log.error("BITACORA_FALLA al escribir (%s)", type(e).__name__)
        return False


def estado(ahora: datetime) -> "str | None":
    """«ok», «falla», o None sin base clínica. Un error de la base `default` sube: /salud ya lo informa."""
    from tens.servicio import config
    if not hay_base():
        return None
    if config.prop(MARCA):
        if cache.get(_RECIEN):
            return "falla"
        if not _se_puede_escribir(ahora):
            if SEGUNDOS_ENTRE_PRUEBAS:
                cache.set(_RECIEN, 1, SEGUNDOS_ENTRE_PRUEBAS)
            return "falla"
        config.poner_prop(MARCA, "")
        return "ok"
    return "ok" if _se_puede_leer() else "falla"
