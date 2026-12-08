"""Formato de horas y números del contrato: como los da JavaScript (toISOString, JSON)."""
import math
import re
from datetime import datetime, timezone


def iso(dt: datetime) -> str:
    """UTC con milisegundos y Z, igual que Date.prototype.toISOString()."""
    if dt.tzinfo is None:
        raise ValueError("la hora debe traer zona")
    u = dt.astimezone(timezone.utc)
    return u.strftime("%Y-%m-%dT%H:%M:%S.") + f"{u.microsecond // 1000:03d}Z"


_ISO = re.compile(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:\d{2})")

# Espacios que quita String.prototype.trim de ECMAScript (Python strip() usa otro conjunto).
_ESPACIOS_JS = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" \
               "\u2028\u2029\u202f\u205f\u3000\ufeff"


def recortar_js(s: str) -> str:
    """Como String.prototype.trim()."""
    return s.strip(_ESPACIOS_JS)


def largo_utf16(s: str) -> int:
    """Como String.prototype.length: unidades UTF-16 (un emoji cuenta 2)."""
    return len(s.encode("utf-16-le", errors="surrogatepass")) // 2


def es_numero(v: object) -> bool:
    """typeof v === "number" && isFinite(v): int/float finito, sin bool; un int que no cabe en double no cuenta."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        try:
            return math.isfinite(float(v))  # como en JS: lo que se redondea a Infinity no es finito
        except OverflowError:
            return False
    return isinstance(v, float) and math.isfinite(v)


def leer_iso(texto: object) -> "datetime | None":
    """Texto ISO extendido YYYY-MM-DDTHH:MM[:SS[.fracción]] con Z o ±HH:MM → datetime en UTC.
    None si no es texto, no es esa forma, no es fecha, no trae zona o se sale del rango."""
    if not isinstance(texto, str):
        return None
    m = _ISO.fullmatch(texto)
    if not m:
        return None
    dia, hm, seg, frac, zona = m.groups()
    cuerpo = f"{dia}T{hm}{seg or ':00'}" + ("." + frac[1:7].ljust(6, "0") if frac else "") + ("+00:00" if zona == "Z" else zona)
    try:
        return datetime.fromisoformat(cuerpo).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def numero_json(n: "float | int") -> "int | float":
    """Entero si el valor es entero (1.0 → 1), para que el JSON diga 1 y no 1.0."""
    if isinstance(n, float) and math.isfinite(n) and n.is_integer():
        return int(n)
    return n
