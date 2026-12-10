"""Lo que hace JavaScript con textos, números y JSON, para portar los `.gs` de Diego sin cambiar resultados.

El código de Diego compara con `String(x)`, decide con la verdad de JS (`x || ""`), lee enteros con `parseInt` y
escribe con `JSON.stringify`. Python hace cada una de esas cosas un poco distinto (`str(True)` es «True», `1.0` se
escribe «1.0», las llaves numéricas no se ordenan primero): aquí están las versiones de JS, en un solo lugar."""
import json
import math
import re

from tens.formato import es_numero

_MAX_SEGURO = 2 ** 53
_INDICE = re.compile(r"^(0|[1-9][0-9]*)$")
_ENTERO = re.compile(r"^[+-]?\d+", re.ASCII)
# Espacios que quita String.prototype.trim y que parseInt salta al principio.
_ESPACIOS_JS = "\t\n\v\f\r              " \
               "    　﻿"


def numero(n) -> str:
    """Number.prototype.toString(): el mismo texto que da JS para un número finito (ECMAScript, Number::toString)."""
    if isinstance(n, int) and not isinstance(n, bool) and abs(n) <= _MAX_SEGURO:
        return str(n)
    x = float(n)
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "0"
    signo = "-" if x < 0 else ""
    mantisa, _, exponente = repr(abs(x)).partition("e")
    entero, _, fraccion = mantisa.partition(".")
    digitos = (entero + fraccion).lstrip("0")
    # n de la especificación: posición del punto decimal respecto de los dígitos significativos.
    pos = len(entero) + (int(exponente) if exponente else 0)
    if entero == "0":   # 0.x: el cero de la izquierda no es una cifra significativa (0.9 → pos 0, no 1)
        pos = (int(exponente) if exponente else 0) - (len(fraccion) - len(fraccion.lstrip("0")))
    digitos = digitos.rstrip("0") or "0"
    k = len(digitos)
    if k <= pos <= 21:
        return signo + digitos + "0" * (pos - k)
    if 0 < pos <= 21:
        return signo + digitos[:pos] + "." + digitos[pos:]
    if -6 < pos <= 0:
        return signo + "0." + "0" * (-pos) + digitos
    e = pos - 1
    exp = ("+" if e >= 0 else "-") + str(abs(e))
    return signo + digitos[0] + ("." + digitos[1:] if k > 1 else "") + "e" + exp


def texto(x) -> str:
    """String(x)."""
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, (int, float)):
        return numero(x)
    if isinstance(x, str):
        return x
    if isinstance(x, (list, tuple)):
        return ",".join("" if v is None else texto(v) for v in x)
    if isinstance(x, dict):
        return "[object Object]"
    return str(x)


def verdad(x) -> bool:
    """La verdad de JS: "", 0, NaN, null, false son falsos; un objeto o lista vacíos son verdaderos."""
    if x is None or x is False:
        return False
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return not (x == 0 or (isinstance(x, float) and math.isnan(x)))
    if isinstance(x, str):
        return x != ""
    return True


def o(*valores):
    """`a || b || …`: el primer valor verdadero, o el último."""
    for v in valores[:-1]:
        if verdad(v):
            return v
    return valores[-1]


def recortar(s: str) -> str:
    """String.prototype.trim()."""
    return s.strip(_ESPACIOS_JS)


def entero(x):
    """parseInt(x, 10), o None donde JS da NaN."""
    if isinstance(x, float) and es_numero(x):
        return int(x)
    s = recortar(texto(x)) if x is not None else ""
    m = _ENTERO.match(s)
    return int(m.group(0)) if m else None


def menor(a: str, b: str) -> bool:
    """`a < b` de JS entre textos: compara unidades UTF-16, no puntos de código."""
    return a.encode("utf-16-be", "surrogatepass") < b.encode("utf-16-be", "surrogatepass")


def claves(objeto: dict) -> list:
    """Orden de las llaves de un objeto de JS: primero los índices enteros de menor a mayor, luego el resto en el
    orden en que se crearon."""
    indices = sorted((k for k in objeto if _INDICE.match(k) and int(k) < 2 ** 32 - 1), key=int)
    vistos = set(indices)
    return indices + [k for k in objeto if k not in vistos]


def _a_json(v):
    if isinstance(v, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + _a_json(v[k]) for k in claves(v)) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_a_json(x) for x in v) + "]"
    if isinstance(v, bool) or v is None:
        return "true" if v is True else ("false" if v is False else "null")
    if isinstance(v, (int, float)):
        return numero(v) if es_numero(v) else "null"
    return json.dumps(v, ensure_ascii=False)


def stringify(v) -> str:
    """JSON.stringify(v) para lo que llega de un JSON (dict, list, texto, número, booleano, null)."""
    return _a_json(v)


def _no_es_json(constante):
    raise ValueError(constante)


def parse(texto_json: str):
    """JSON.parse: lanza ValueError con lo que JS no acepta (NaN, Infinity)."""
    return json.loads(texto_json, parse_constant=_no_es_json)
