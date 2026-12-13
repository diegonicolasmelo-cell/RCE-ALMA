"""¿Se puede escribir la bitácora? Lo muestra GET /salud: si no se puede, nadie puede guardar (`rce.logica.indivisible`).

Se prueba de verdad: una línea en cada tabla (AUDIT_LOG, MOVIL_AUDITORIA y el registro de accesos) que se deshace siempre.
Así se ve también un disco lleno o una base en solo lectura, sin que nadie haya intentado guardar. La prueba corre a lo
más una vez por SEGUNDOS_ENTRE_PRUEBAS en cada proceso, por muchas consultas que lleguen (/salud es pública): entre
medio se repite el último resultado. Un choque de candado no es una falla: se conserva el resultado anterior, salvo que
dure SEGUNDOS_OCUPADA. Límite: como se deshace, no ve un error que aparezca recién al confirmar."""
import logging
import time
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import OperationalError, connections, transaction

from rce.enrutador import ALIAS
from tens.servicio.acceso import base_ocupada

registro_log = logging.getLogger("rce")

SEGUNDOS_ENTRE_PRUEBAS = 60
SEGUNDOS_OCUPADA = 150
ESPERA_FILA_S = 1     # una consulta de salud no puede quedarse los 10 s de una escritura
_ULTIMO = "rce:bitacora_estado"
_reloj = time.monotonic


def hay_base() -> bool:
    return ALIAS in settings.DATABASES


def _escribir_y_deshacer(ahora: datetime) -> None:
    from rce.models import RegistroAcceso
    from tens.formato import iso

    from . import fechas, ids, repo
    with transaction.atomic(using=ALIAS):
        repo.insertar("AUDIT_LOG", {"ID": ids.nuevo_uid("AUD", ahora), "TIMESTAMP": fechas.ahora_ts(ahora),
                                    "ACCION": "PRUEBA_SALUD", "RESUMEN": "prueba"})
        repo.insertar("MOVIL_AUDITORIA", {"registradoEn": iso(ahora), "accion": "prueba_salud"})
        RegistroAcceso.objects.using(ALIAS).create(en=ahora, quien="", accion="prueba_salud", episodios=["prueba"])
        transaction.set_rollback(True, using=ALIAS)


def _probar(ahora: datetime) -> str:
    """«ok», «falla» u «ocupada»."""
    try:
        if connections[ALIAS].vendor != "mysql":
            _escribir_y_deshacer(ahora)
            return "ok"
        with connections[ALIAS].cursor() as c:
            c.execute("SELECT @@SESSION.innodb_lock_wait_timeout")
            anterior = c.fetchone()[0]
            c.execute("SET SESSION innodb_lock_wait_timeout = %s", [ESPERA_FILA_S])
        try:
            _escribir_y_deshacer(ahora)
        finally:
            with connections[ALIAS].cursor() as c:
                c.execute("SET SESSION innodb_lock_wait_timeout = %s", [anterior])
        return "ok"
    except Exception as e:  # noqa: BLE001 — sin el mensaje: basta el tipo
        if isinstance(e, OperationalError) and base_ocupada(e):
            return "ocupada"
        registro_log.error("BITACORA_FALLA: no se puede escribir (%s)", type(e).__name__)
        return "falla"


def estado(ahora: datetime) -> "str | None":
    """«ok», «falla», o None sin base clínica."""
    if not hay_base():
        return None
    antes, t = cache.get(_ULTIMO) or {}, _reloj()
    if antes and 0 <= t - antes["t"] < SEGUNDOS_ENTRE_PRUEBAS:
        return antes["r"]
    r, ocupada_desde = _probar(ahora), None
    if r == "ocupada":
        ocupada_desde = antes.get("ocupada_desde") or t
        r = "falla" if t - ocupada_desde >= SEGUNDOS_OCUPADA else antes.get("r", "ok")
    cache.set(_ULTIMO, {"t": t, "r": r, "ocupada_desde": ocupada_desde}, None)
    return r
