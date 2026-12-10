"""AUDIT_LOG del RCE (porte de `auditar`, infra_log.gs).

Una fila por acción: ID `AUD_<ms>_<5 al azar>` (del generador de `rce.logica.ids`), TIMESTAMP `yyyy-MM-dd HH:mm:ss`
en la zona de CONFIG y los campos que pase quien llama. Como en Apps Script, la auditoría nunca rompe la operación
principal: un error se anota en el log y se sigue (revisión de seguridad del PR #44: a nivel ERROR y con la marca
`AUDIT_LOG_FALLO`, para poder alertar sobre ella; sin datos, solo la acción y el tipo de error); corre en su propio
punto de guardado para no deshacer la transacción de quien llama."""
import logging
from datetime import datetime

from django.db import transaction

from rce.enrutador import ALIAS
from tens.formato import cortar_utf16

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
        registro_log.error("AUDIT_LOG_FALLO: no se pudo auditar %s (%s)", cortar_utf16(str(accion or ""), 60),
                           type(e).__name__)
