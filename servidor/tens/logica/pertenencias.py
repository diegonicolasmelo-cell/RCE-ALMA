"""Reglas puras de pertenencias (R27–R35). Portan de Logica.gs: tensLimitesPertenencias, tensPareceRut,
tensItemsDeTexto, tensPertEstado, tensPacienteEnVista y tensPertEntrega (y el limpiado del texto de
tensPertenenciasRecibir).

Las expresiones son las de Logica.gs (iguales a src/tens/core/pertenencias.ts) traducidas a `re` con cuidado:
en JS `\\d` es solo 0-9 y `\\s` es el conjunto de ECMAScript (el de String.prototype.trim), que no es el de Python
(Python incluye U+001C–U+001F y U+0085; JS incluye U+FEFF). Por eso aquí `\\d` es `[0-9]` y `\\s` es `_S`.
`^` sin bandera m es solo el inicio del texto, como en JS sin m.
"""
import json
import re
from datetime import datetime, timedelta

from tens.formato import _ESPACIOS_JS, largo_utf16, recortar_js

TEXTO_MAX = 2000
LINEAS_MAX = 60
RECIBE_MAX = 40
DIAS_EN_VISTA = 7

_S = "[" + re.escape(_ESPACIOS_JS) + "]"
_GUIONES = "\\-\u2010\u2011\u2013"  # [-‐‑–] de Logica.gs: guion, U+2010, U+2011 y U+2013 (no la raya U+2014)
_CUERPO = r"(?:^|[^0-9.])[0-9]{1,2}\.?[0-9]{3}\.?[0-9]{3}"
_RUT_CON_GUION = re.compile(_CUERPO + _S + "*[" + _GUIONES + "]" + _S + "*[0-9kK](?![0-9A-Za-z])")
_RUT_CON_K = re.compile(_CUERPO + "[kK](?![0-9A-Za-z])")
_VINETA = re.compile(r"\A" + _S + "*(?:[-*\u2022\u00b7]" + _S + "*)?")  # /^\s*(?:[-*•·]\s*)?/
_LINEA = re.compile(r"\r?\n")


def limites() -> dict:
    """tensLimitesPertenencias."""
    return {"textoMax": TEXTO_MAX, "lineasMax": LINEAS_MAX, "recibeMax": RECIBE_MAX}


def _texto(t: object) -> str:
    # String(texto ?? ""): aquí solo llegan textos o None.
    return "" if t is None else str(t)


def parece_rut(texto: object) -> bool:
    """tensPareceRut: ¿trae un RUT chileno? (12.345.678-5, 12345678-5, 12345678K)."""
    t = _texto(texto)
    return bool(_RUT_CON_GUION.search(t) or _RUT_CON_K.search(t))


def items_de_texto(texto: object) -> list:
    """tensItemsDeTexto: una cosa por línea, sin viñeta inicial ni líneas vacías."""
    items = []
    for linea in _LINEA.split(_texto(texto)):
        limpia = recortar_js(_VINETA.sub("", linea, count=1))
        if limpia:
            items.append(limpia)
    return items


def limpiar_texto(texto: str) -> str:
    """texto.replace(/\\r\\n/g, "\\n").replace(/\\s+$/, "")."""
    return texto.replace("\r\n", "\n").rstrip(_ESPACIOS_JS)


def lineas(texto: str) -> int:
    """texto.split("\\n").length."""
    return texto.count("\n") + 1


def _numero(v: object) -> float:
    """Number(v) || 0 para lo que guarda la base (entero o None)."""
    if isinstance(v, bool):
        return int(v)
    return v if isinstance(v, (int, float)) and v == v else 0


def estado(filas: "list | None") -> dict:
    """tensPertEstado: última fila (por versión; a igual versión, la que llegó después), versión vigente, si está
    cerrada y el número de versión actual (Number(ultimo.version) || orden.length)."""
    orden = sorted(filas or [], key=lambda f: _numero(f.get("version")))  # estable, como Array.sort de V8
    ultimo = orden[-1] if orden else None
    vigente = None
    cerrada = False
    for f in orden:
        if f.get("tipo") == "VERSION":
            vigente = f
        if f.get("tipo") == "ENTREGA" or f.get("cerrada") is True:
            cerrada = True
    numero = (_numero(ultimo.get("version")) or len(orden)) if ultimo else 0
    return {"ultimo": ultimo, "vigente": vigente, "cerrada": cerrada, "version": numero}


def en_vista(ocupando: bool, visto_en: datetime, ahora: datetime) -> bool:
    """tensPacienteEnVista (con el paciente ya encontrado): ocupando o visto hace 7 días o menos (R19)."""
    return bool(ocupando) or visto_en >= ahora - timedelta(days=DIAS_EN_VISTA)


def _recortado(v: object) -> str:
    return recortar_js(v) if isinstance(v, str) else ""


def entrega(b: dict, texto_vigente: str) -> dict:
    """tensPertEntrega: valida la revisión ítem por ítem contra la lista vigente. Devuelve {"error": motivo} o
    {"recibe": texto, "items": [{item, entregado, a}]}."""
    recibe = _recortado(b.get("recibe"))
    if not recibe or largo_utf16(recibe) > RECIBE_MAX:
        return {"error": "FORMATO"}
    if parece_rut(recibe):
        return {"error": "RUT"}
    esperados = items_de_texto(texto_vigente)
    if not esperados:
        return {"error": "SIN_LISTA"}
    lista = b.get("entrega")
    if not isinstance(lista, list) or len(lista) != len(esperados):
        return {"error": "LISTA_DISTINTA"}
    items = []
    for esperado, x in zip(esperados, lista):
        if not isinstance(x, dict) or x.get("item") != esperado or not isinstance(x.get("entregado"), bool):
            return {"error": "LISTA_DISTINTA"}
        a =_recortado(x.get("a"))
        if largo_utf16(a) > RECIBE_MAX:
            return {"error": "FORMATO"}
        if parece_rut(a):
            return {"error": "RUT"}
        items.append({"item": esperado, "entregado": x["entregado"], "a": (a or recibe) if x["entregado"] else ""})
    return {"recibe": recibe, "items": items}


def entrega_json(items: list) -> str:
    """JSON.stringify(items): sin espacios y sin escapar lo que no es ASCII."""
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))
