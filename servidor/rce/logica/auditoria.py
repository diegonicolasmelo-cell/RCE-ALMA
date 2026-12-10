"""AUDIT_LOG del RCE (porte de `auditar`, infra_log.gs).

Una fila por acción: ID `AUD_<ms>_<5 al azar>` (del generador de `rce.logica.ids`), TIMESTAMP `yyyy-MM-dd HH:mm:ss`
en la zona de CONFIG y los campos que pase quien llama. Como en Apps Script, la auditoría nunca rompe la operación
principal: un error se anota en el log (sin datos) y se sigue; corre en su propio punto de guardado para no
deshacer la transacción de quien llama."""
import logging
from datetime import datetime

from django.db import transaction

from rce.enrutador import ALIAS

from . import fechas, ids, repo

registro_log = logging.getLogger("rce")


def auditar(ahora: datetime, *, email="", firma="", accion="", entidad="", id_entidad="", patient_id="",
            resumen="") -> None:
    try:
        with transaction.atomic(using=ALIAS):
            repo.insertar("AUDIT_LOG", {
                "ID": ids.nuevo_uid("AUD", ahora),
                "TIMESTAMP": fechas.ahora_ts(ahora),
                "USUARIO_EMAIL": email or "",
                "FIRMA": firma or "",
                "ACCION": accion or "",
                "ENTIDAD": entidad or "",
                "ID_ENTIDAD": id_entidad or "",
                "PATIENT_ID": patient_id or "",
                "RESUMEN": resumen or "",
            })
    except Exception as e:  # noqa: BLE001 — la auditoría nunca debe romper la operación principal
        registro_log.warning("auditar: no se pudo escribir AUDIT_LOG (%s)", type(e).__name__)
