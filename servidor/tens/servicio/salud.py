"""Estado del servidor para GET /salud. Nunca incluye pacientes, conteos, nombres ni datos de la dotación."""
from datetime import datetime, timedelta
from pathlib import Path

from django.db import Error as ErrorDeBase, connection

from tens.formato import iso
from tens.servicio import config, respaldo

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


# El respaldo corre cada 24 h (03:45) y toma minutos: pasadas 26 h, el de anoche no salió.
RESPALDO_VIEJO = timedelta(hours=26)


def _respaldo(ahora: datetime) -> "tuple[str | None, str]":
    """(hora, estado) del respaldo MÁS VIEJO entre las bases que deben tenerlo (la clínica solo si está configurada).
    Si a una le falta, la hora es None y el estado «falta»: el de una nunca tapa el de la otra."""
    horas = []
    for base in respaldo.bases():
        texto = config.prop(base.propiedad) or ""
        try:
            hora = datetime.fromisoformat(texto)
        except ValueError:
            hora = None
        if hora is None or hora.tzinfo is None:  # vacía, ilegible o sin zona
            return None, "falta"
        horas.append((hora, texto))
    en, texto = min(horas)
    return texto, "viejo" if ahora - en > RESPALDO_VIEJO else "ok"


def estado(ahora: datetime) -> dict:
    """{ok, base, version, censoEn, respaldoEn, respaldo, servidorEn, bitacora}; con la base caída, ok False y lo que sale
    de la base en None. Un respaldo que falta o está viejo se ve en `respaldo`, nunca en `ok`: el vigía toma `ok` falso
    como una caída del servidor. `bitacora: "falla"` sí cuenta: nadie puede guardar. Con «repuesto», «por_traspasar» o «sin_repuesto»
    se puede guardar: `ok` sigue en True y el vigía lo avisa aparte."""
    base_ok = _base_responde()
    censo_en = respaldo_en = respaldo_estado = bitacora = None
    if base_ok:
        try:
            from rce.logica import bitacora_estado
            bitacora = bitacora_estado.estado(ahora)
            censo_en = config.prop("CENSO_EN") or None
            respaldo_en, respaldo_estado = _respaldo(ahora)
        except ErrorDeBase:
            base_ok = False
            censo_en = respaldo_en = respaldo_estado = None
    return {"ok": base_ok and bitacora != "falla", "bitacora": bitacora, "base": "ok" if base_ok else "falla",
            "version": _version(), "censoEn": censo_en, "respaldoEn": respaldo_en, "respaldo": respaldo_estado,
            "servidorEn": iso(ahora)}
