"""Estado del servidor para GET /salud. Nunca incluye pacientes, conteos, nombres ni datos de la dotación."""
from datetime import datetime
from pathlib import Path

from django.db import Error as ErrorDeBase, connection

from tens.formato import iso
from tens.servicio import config

# Lo escribe empaquetar.sh (commit corto); no se versiona.
RUTA_VERSION = Path(__file__).resolve().parents[2] / "VERSION"


def _version() -> str:
    try:
        texto = RUTA_VERSION.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):  # ValueError cubre UnicodeDecodeError
        return "desconocida"
    return texto or "desconocida"


def _base_responde() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True
    except ErrorDeBase:
        return False


def estado(ahora: datetime) -> dict:
    """{ok, base, version, censoEn, respaldoEn, servidorEn, bitacora}; con la base caída, ok False y las horas de la base en None."""
    base_ok = _base_responde()
    censo_en = respaldo_en = None
    bitacora = None   # la del RCE; si no se puede escribir nadie puede guardar: cuenta como caída
    if base_ok:
        try:
            from rce.logica import bitacora_estado
            bitacora = bitacora_estado.estado(ahora)
            censo_en = config.prop("CENSO_EN") or None
            respaldo_en = config.prop("RESPALDO_EN") or None
        except ErrorDeBase:
            base_ok = False
            censo_en = respaldo_en = None
    return {"ok": base_ok and bitacora != "falla", "bitacora": bitacora, "base": "ok" if base_ok else "falla", "version": _version(),
            "censoEn": censo_en, "respaldoEn": respaldo_en, "servidorEn": iso(ahora)}
