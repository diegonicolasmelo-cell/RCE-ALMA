"""Celda de la planilla ⇄ valor de la base, sin pérdida.

Una celda de la exportación es lo que entrega la API de Google Sheets: texto, número, booleano o vacío (`""`).
La conversión es **estricta**: solo entra a la columna tipada lo que es exactamente del tipo declarado. Todo lo
demás (un «SI» en una columna booleana, un número guardado como texto, una fecha en otro formato, un JSON que no
se deja leer) deja la columna vacía y guarda la celda original en `x_crudo`. Así `a_celda(a_base(celda))` devuelve
siempre la celda original, y el informe puede contar qué columnas traen valores fuera de tipo.

Las columnas de identidad se cifran enteras (cualquier tipo de celda) y nunca pasan por `x_crudo`."""
import json
import math
import re
from datetime import date, datetime, timezone

from .. import identidad

VACIO = ""
_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# La forma en que JavaScript escribe una marca de tiempo (`toISOString()`): es la canónica.
_TS_CANONICO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
_ENTERO_MAX = 2 ** 63 - 1


def es_vacia(celda) -> bool:
    return celda is None or celda == ""


def _es_numero(celda) -> bool:
    return isinstance(celda, (int, float)) and not isinstance(celda, bool) and math.isfinite(celda)


def iguales(a, b) -> bool:
    """Igualdad de celdas con tipo: `True` no es `1` ni `"1"` es `1`, pero `5` sí es `5.0` (la planilla no distingue)."""
    if es_vacia(a) and es_vacia(b):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _es_numero(a) and _es_numero(b):
        return a == b
    return type(a) is type(b) and a == b


def canonica(celda):
    """La celda en su forma única: vacío es `""` y un número entero es entero aunque llegue como 5.0."""
    if es_vacia(celda):
        return VACIO
    if _es_numero(celda) and float(celda).is_integer() and abs(celda) <= _ENTERO_MAX:
        return int(celda)
    return celda


def json_canonico(valor) -> str:
    """Como `JSON.stringify` de JavaScript: sin espacios y sin escapar lo que no es ASCII."""
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))


def ts_canonico(momento: datetime) -> str:
    utc = momento.astimezone(timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def _no_es_json(constante):
    """`NaN` e `Infinity` no son JSON (Python los aceptaría y la base no podría guardarlos)."""
    raise ValueError(constante)


def _tipado(tipo: str, celda):
    """(valor para la columna, ¿la celda es canónica?). Si no es canónica, la original va a `x_crudo`."""
    if tipo in ("texto", "uuid", "email"):
        return (celda, True) if isinstance(celda, str) else (VACIO, False)
    if tipo == "entero":
        if _es_numero(celda) and float(celda).is_integer() and abs(celda) <= _ENTERO_MAX:
            return int(celda), True
        return None, False
    if tipo == "decimal":
        if _es_numero(celda) and float(celda) == celda:
            return float(celda), True
        return None, False
    if tipo == "bool":
        return (celda, True) if isinstance(celda, bool) else (None, False)
    if tipo == "fecha":
        if isinstance(celda, str) and _FECHA.match(celda):
            try:
                return date.fromisoformat(celda), True
            except ValueError:
                pass
        return None, False
    if tipo == "ts":
        if isinstance(celda, str):
            try:
                momento = datetime.fromisoformat(celda)
            except ValueError:
                return None, False
            if momento.tzinfo is None:  # sin zona no se sabe qué instante es: no se adivina
                return None, False
            momento = momento.astimezone(timezone.utc)
            return momento, bool(_TS_CANONICO.match(celda)) and ts_canonico(momento) == celda
        return None, False
    if tipo == "json":
        if isinstance(celda, str):
            try:
                valor = json.loads(celda, parse_constant=_no_es_json)
            except ValueError:
                return None, False
            if valor is None or valor == "":  # los textos «null» y «""»: en la base serían indistinguibles de vacío
                return None, False
            try:
                canonico = json_canonico(valor) == celda
            except ValueError:
                canonico = False
            return valor, canonico
        return None, False
    raise ValueError(f"Tipo de columna desconocido: {tipo}")


def _vacio_de(tipo: str):
    return VACIO if tipo in ("texto", "uuid", "email") else None


def a_base(columna, celda):
    """Celda → (valor para la columna, celda original si hay que guardarla en `x_crudo`, o `None`)."""
    if columna.identidad:
        return identidad.cifrar(celda), None
    if es_vacia(celda):
        return _vacio_de(columna.tipo), None
    valor, canonica = _tipado(columna.tipo, celda)
    return valor, (None if canonica else celda)


def a_celda(columna, valor, crudo: dict):
    """Valor de la base → celda, tal como venía en la planilla."""
    if columna.identidad:
        return identidad.descifrar(valor)
    if columna.nombre in crudo:
        return crudo[columna.nombre]
    if valor is None or valor == "":
        return VACIO
    if columna.tipo == "fecha":
        return valor.isoformat()
    if columna.tipo == "ts":
        return ts_canonico(valor)
    if columna.tipo == "json":
        return json_canonico(valor)
    return valor


def huella_de_fila(celdas: dict, firma: str = "") -> str:
    """Huella con llave de una fila ({columna: celda}, sin las vacías): dos filas iguales dan la misma. `firma` es
    la del esquema de la hoja: si cambian sus columnas, sus tipos o qué se cifra, todas las filas se reescriben."""
    presentes = {nombre: canonica(celda) for nombre, celda in celdas.items() if not es_vacia(celda)}
    return identidad.huella(f"fila:{firma}:" + json.dumps(presentes, ensure_ascii=False, sort_keys=True,
                                                          separators=(",", ":")))
