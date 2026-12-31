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


def cortar_utf16(s: str, maximo: int) -> str:
    """s.slice(0, maximo) de JS, en unidades UTF-16. Nunca lanza: un sustituto suelto que ya venía en `s` se
    conserva (quien guarda decide con cabe_en_la_base); un par partido justo en el corte se descarta entero."""
    if len(s) <= maximo // 2:  # caso rápido: ni con pares sustitutos pasa del tope
        return s
    b = s.encode("utf-16-le", "surrogatepass")
    if len(b) <= maximo * 2:
        return s
    corto = b[: maximo * 2]
    ultima = int.from_bytes(corto[-2:], "little") if corto else 0
    siguiente = int.from_bytes(b[maximo * 2: maximo * 2 + 2], "little")
    if 0xD800 <= ultima <= 0xDBFF and 0xDC00 <= siguiente <= 0xDFFF:
        corto = corto[:-2]
    return corto.decode("utf-16-le", "surrogatepass")


def cabe_en_la_base(texto: str) -> bool:
    """Un texto con NUL o con un sustituto suelto no puede ir en una consulta (PostgreSQL / UTF-8)."""
    if "\x00" in texto:
        return False
    try:
        texto.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


_SUSTITUTO = re.compile("[\ud800-\udfff]")


def sin_sustitutos(x):
    """`x` (lo que llegó de un JSON) con todo sustituto UTF-16 suelto cambiado por U+FFFD, también en las llaves. La app
    corta textos con `slice` y puede partir un emoji; la base no acepta esa mitad y el lote entero fallaría."""
    if isinstance(x, str):
        return _SUSTITUTO.sub("\ufffd", x)
    if isinstance(x, list):
        return [sin_sustitutos(v) for v in x]
    if isinstance(x, dict):
        return {sin_sustitutos(k): sin_sustitutos(v) for k, v in x.items()}
    return x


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


def _texto_o_none(v: "str | None") -> "str | None":
    """Una celda de texto vacía sale null, como en la hoja."""
    return v if v else None


def registro_a_json(r) -> dict:
    """Las 16 claves de tensColumnas().REGISTROS, en ese orden, más `detalle` (R6, no existe en Logica.gs) después de
    `ml`; los números, como los da JSON de JS."""
    return {
        "id": r.id,
        "pid": r.pid,
        "cama": numero_json(r.cama),
        "tipo": r.tipo,
        "horaControl": iso(r.hora_control),
        "tempC": None if r.temp_c is None else numero_json(r.temp_c),
        "clase": _texto_o_none(r.clase),
        "ml": None if r.ml is None else numero_json(r.ml),
        "detalle": _texto_o_none(r.detalle),
        "noMedida": _texto_o_none(r.no_medida),
        "obs": _texto_o_none(r.obs),
        "autor": _texto_o_none(r.autor),
        "corrige": _texto_o_none(r.corrige),
        "anulado": bool(r.anulado),
        "motivo": _texto_o_none(r.motivo),
        "recibidoEn": iso(r.recibido_en),
        "revisar": bool(r.revisar),
    }


def paciente_a_json(p) -> dict:
    """tensPacienteVisible: solo las 7 claves visibles."""
    return {
        "pid": p.pid,
        "cama": numero_json(p.cama),
        "ingreso": iso(p.ingreso),
        "sexo": p.sexo if p.sexo in ("M", "F") else None,
        "rangoEdad": p.rango_edad or "",
        "ocupando": bool(p.ocupando),
        "vistoEn": iso(p.visto_en),
    }
