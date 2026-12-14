"""¿Se puede escribir la bitácora? Lo muestra GET /salud:
- «ok»: la normal y la de repuesto se pueden escribir, y no hay nada en el repuesto.
- «repuesto»: la normal está rota; se puede guardar, pero con la de repuesto (`rce.logica.repuesto`).
- «por_traspasar»: las dos andan y quedan líneas en el repuesto. Lo normal es que dure un par de minutos.
- «sin_repuesto»: la normal anda y la de repuesto no: hoy se guarda; si la normal falla, no se podrá.
- «falla»: no se puede escribir ninguna de las dos: nadie puede guardar (`rce.logica.indivisible`).

Se prueba de verdad: una línea en cada tabla (AUDIT_LOG, MOVIL_AUDITORIA, el registro de accesos y el repuesto) que se deshace siempre.
Así se ve también un disco lleno o una base en solo lectura, sin que nadie haya intentado guardar. La prueba corre a lo
más una vez por SEGUNDOS_ENTRE_PRUEBAS en cada proceso, por muchas consultas que lleguen (/salud es pública): entre
medio se repite el último resultado. Un choque de candado no es una falla: se conserva el resultado anterior, salvo que
dure SEGUNDOS_OCUPADA; si todavía no hay ninguno, None (no se sabe). Límite: como se deshace, no ve un error que aparezca recién al confirmar."""
import logging
import time
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import connections

from rce.enrutador import ALIAS

from . import repuesto

registro_log = logging.getLogger("rce")

SEGUNDOS_ENTRE_PRUEBAS = 60
SEGUNDOS_OCUPADA = 150
ESPERA_FILA_S = 1     # una consulta de salud no puede quedarse los 10 s de una escritura
_ULTIMO = "rce:bitacora_estado"
_reloj = time.monotonic


def hay_base() -> bool:
    return ALIAS in settings.DATABASES


def _con_registro(r: str) -> str:
    if r == "falla":
        registro_log.error("BITACORA_FALLA: no se puede escribir ni la bitácora ni su repuesto")
    elif r != "ok":
        registro_log.warning("BITACORA_%s", r.upper())
    return r


def _probar(ahora: datetime) -> str:
    """Lo de `repuesto.probar`, u «ocupada»."""
    try:
        if connections[ALIAS].vendor != "mysql":
            return _con_registro(repuesto.probar(ahora))
        with connections[ALIAS].cursor() as c:
            c.execute("SELECT @@SESSION.innodb_lock_wait_timeout")
            anterior = c.fetchone()[0]
            c.execute("SET SESSION innodb_lock_wait_timeout = %s", [ESPERA_FILA_S])
        try:
            return _con_registro(repuesto.probar(ahora))
        finally:
            with connections[ALIAS].cursor() as c:
                c.execute("SET SESSION innodb_lock_wait_timeout = %s", [anterior])
    except Exception as e:  # noqa: BLE001 — sin el mensaje: basta el tipo
        if repuesto.es_choque(e):
            return "ocupada"
        registro_log.error("BITACORA_FALLA: no se puede escribir (%s)", type(e).__name__)
        return "falla"


def estado(ahora: datetime) -> "str | None":
    """«ok», «repuesto», «por_traspasar», «sin_repuesto», «falla», o None (sin base clínica, o todavía no se sabe)."""
    if not hay_base():
        return None
    antes, t = cache.get(_ULTIMO) or {}, _reloj()
    if antes and 0 <= t - antes["t"] < SEGUNDOS_ENTRE_PRUEBAS:
        return antes["r"]
    r, ocupada_desde = _probar(ahora), None
    if r == "ocupada":
        ocupada_desde = antes.get("ocupada_desde") or t
        r = "falla" if t - ocupada_desde >= SEGUNDOS_OCUPADA else antes.get("r")
    cache.set(_ULTIMO, {"t": t, "r": r, "ocupada_desde": ocupada_desde}, None)
    return r
