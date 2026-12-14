"""MOVIL_AUDITORIA (`mov_registrarAuditoria`): `registradoEn | usuario | accion | detalle`, con la hora como
`toISOString()`. Corre en su propio punto de guardado.

Diferencia deliberada con Diego (13-dic-2026): dentro de una escritura indivisible (`rce.logica.indivisible`), o con
`obligatoria=True`, si la línea no se puede escribir (ni en la bitácora de repuesto, `rce.logica.repuesto`) lanza
`BitacoraFallo` y el cambio no se guarda. Fuera de ellas
(ingresos, rechazos, lecturas) sigue como hoy: el error queda solo en el log, sin datos."""
import logging
from datetime import datetime

from rce.logica import indivisible, repuesto
from tens.formato import iso

registro_log = logging.getLogger("movil")


def _celda(v):
    return v if isinstance(v, (str, int, float, bool)) else ""


def registrar(ahora: datetime, usuario, accion: str, detalle, *, obligatoria: bool = False) -> None:
    try:
        repuesto.anotar("MOVIL_AUDITORIA", {"registradoEn": iso(ahora), "usuario": _celda(usuario), "accion": accion,
                                            "detalle": _celda(detalle)}, ahora)
    except Exception as e:  # noqa: BLE001 — sin el mensaje original: puede traer datos
        registro_log.error("MOVIL_AUDITORIA_FALLO: no se pudo anotar %s (%s)", accion, type(e).__name__)
        if obligatoria or indivisible.abierta():
            fallo = indivisible.BitacoraFallo("MOVIL_AUDITORIA")
            indivisible.marcar_fallo(fallo)
            raise fallo from e
