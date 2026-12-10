"""MOVIL_AUDITORIA (`mov_registrarAuditoria`): `registradoEn | usuario | accion | detalle`, con la hora como
`toISOString()`. Como hoy, nunca rompe la operación: corre en su propio punto de guardado y un error queda solo en
el log (sin datos)."""
import logging
from datetime import datetime

from django.db import transaction

from rce.enrutador import ALIAS
from rce.logica import repo
from tens.formato import iso

registro_log = logging.getLogger("movil")


def _celda(v):
    return v if isinstance(v, (str, int, float, bool)) else ""


def registrar(ahora: datetime, usuario, accion: str, detalle) -> None:
    try:
        with transaction.atomic(using=ALIAS):
            repo.insertar("MOVIL_AUDITORIA", {"registradoEn": iso(ahora), "usuario": _celda(usuario),
                                              "accion": accion, "detalle": _celda(detalle)})
    except Exception as e:  # noqa: BLE001 — la auditoría no debe bloquear la operación clínica
        registro_log.warning("movil: no se pudo escribir MOVIL_AUDITORIA (%s)", type(e).__name__)
