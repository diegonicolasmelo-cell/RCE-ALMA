"""Formato de horas y números del contrato: como los da JavaScript (toISOString, JSON)."""
import math
from datetime import datetime, timezone


def iso(dt: datetime) -> str:
    """UTC con milisegundos y Z, igual que Date.prototype.toISOString()."""
    if dt.tzinfo is None:
        raise ValueError("la hora debe traer zona")
    u = dt.astimezone(timezone.utc)
    return u.strftime("%Y-%m-%dT%H:%M:%S.") + f"{u.microsecond // 1000:03d}Z"


def leer_iso(texto: object) -> "datetime | None":
    """Texto ISO con Z o desfase → datetime en UTC. None si no es texto, no es fecha o no trae zona."""
    if not isinstance(texto, str):
        return None
    try:
        dt = datetime.fromisoformat(texto.strip())
    except ValueError:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def numero_json(n: "float | int") -> "int | float":
    """Entero si el valor es entero (1.0 → 1), para que el JSON diga 1 y no 1.0."""
    if isinstance(n, float) and math.isfinite(n) and n.is_integer():
        return int(n)
    return n
