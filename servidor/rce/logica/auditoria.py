"""AUDIT_LOG del RCE (porte de `auditar`, infra_log.gs).

Una fila por acción: ID `AUD_<ms>_<5 al azar>` (del generador de `rce.logica.ids`), TIMESTAMP `yyyy-MM-dd HH:mm:ss`
en la zona de CONFIG y los campos que pase quien llama.

Diferencia deliberada con Apps Script (13-dic-2026), donde la auditoría nunca rompe la operación: aquí la línea es
obligatoria. Si no se puede escribir, lanza `BitacoraFallo` y la escritura en curso se deshace (`rce.logica.indivisible`).
Con `tolerante=True` (lecturas, rechazos e ingresos: no hay cambio que deshacer) el error solo queda en el log. En los
dos casos el log lleva nivel ERROR y la marca `AUDIT_LOG_FALLO`, para poder alertar; sin datos, solo la acción y el tipo
de error. Corre en su propio punto de guardado."""
import logging
from datetime import datetime

from django.db import transaction

from rce.enrutador import ALIAS
from tens.formato import cortar_utf16

from . import bitacora_estado, fechas, ids, indivisible, repo

registro_log = logging.getLogger("rce")


def auditar(ahora: datetime, *, email="", firma="", accion="", entidad="", id_entidad="", patient_id="",
            resumen="", tolerante: bool = False) -> None:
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
    except Exception as e:  # noqa: BLE001 — sin el mensaje original: puede traer datos
        registro_log.error("AUDIT_LOG_FALLO: no se pudo auditar %s (%s)", cortar_utf16(str(accion or ""), 60),
                           type(e).__name__)
        bitacora_estado.marcar()
        if not tolerante:
            fallo = indivisible.BitacoraFallo("AUDIT_LOG")
            indivisible.marcar_fallo(fallo)
            raise fallo from e
