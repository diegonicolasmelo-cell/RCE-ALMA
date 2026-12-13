"""MOVIL_AUDITORIA (`mov_registrarAuditoria`): `registradoEn | usuario | accion | detalle`, con la hora como
`toISOString()`. Corre en su propio punto de guardado.

Diferencia deliberada con Diego (13-dic-2026): dentro de una escritura indivisible (`rce.logica.indivisible`), o con
`obligatoria=True`, si la línea no se puede escribir lanza `BitacoraFallo` y el cambio no se guarda. Fuera de ellas
(ingresos, rechazos, lecturas) sigue como hoy: el error queda solo en el log, sin datos."""
import logging
from datetime import datetime

from django.db import transaction

from rce.enrutador import ALIAS
from rce.logica import bitacora_estado, indivisible, repo
from tens.formato import iso

registro_log = logging.getLogger("movil")


def _celda(v):
    return v if isinstance(v, (str, int, float, bool)) else ""


def registrar(ahora: datetime, usuario, accion: str, detalle, *, obligatoria: bool = False) -> None:
    try:
        with transaction.atomic(using=ALIAS):
            repo.insertar("MOVIL_AUDITORIA", {"registradoEn": iso(ahora), "usuario": _celda(usuario),
                                              "accion": accion, "detalle": _celda(detalle)})
    except Exception as e:  # noqa: BLE001 — sin el mensaje original: puede traer datos
        registro_log.error("MOVIL_AUDITORIA_FALLO: no se pudo anotar %s (%s)", accion, type(e).__name__)
        bitacora_estado.marcar()
        if obligatoria or indivisible.abierta():
            fallo = indivisible.BitacoraFallo("MOVIL_AUDITORIA")
            indivisible.marcar_fallo(fallo)
            raise fallo from e
