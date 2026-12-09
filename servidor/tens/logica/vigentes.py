"""Vigencia de registros con correcciones y anulaciones (port de tensIndice … tensCadenaAnulada)."""
from dataclasses import dataclass, field
from functools import reduce

from tens.formato import leer_iso


@dataclass
class Indice:
    por_id: dict = field(default_factory=dict)
    hijos: dict = field(default_factory=dict)
    raices: list = field(default_factory=list)


def mas_nuevo(a: dict, b: dict) -> dict:
    """Entre dos correcciones: recibidoEn mayor (None = más nueva); empate, id mayor."""
    ra, rb = a.get("recibidoEn"), b.get("recibidoEn")
    if ra != rb:
        if ra is None:
            return a
        if rb is None:
            return b
        ta, tb = leer_iso(ra), leer_iso(rb)
        # En JS Date.parse ilegible = NaN: NaN !== x y NaN > x es falso, así que gana b.
        if ta is None or tb is None:
            return b
        if ta != tb:
            return a if ta > tb else b
    return a if a["id"] > b["id"] else b


def indice(regs: list) -> Indice:
    por_id: dict = {}
    orden: list = []
    for r in regs:
        if r["id"] not in por_id:
            orden.append(r["id"])
        por_id[r["id"]] = r
    hijos: dict = {}
    raices: list = []
    for i in orden:
        r = por_id[i]
        c = r.get("corrige")
        if c is not None and c in por_id and c != r["id"]:
            hijos.setdefault(c, []).append(r)
        else:
            raices.append(r)
    return Indice(por_id, hijos, raices)


def resolver(raiz: dict, hijos: dict) -> dict:
    """Último eslabón vigente de la cadena que parte en `raiz` (puede ser una anulación)."""
    actual = raiz
    visto = {actual["id"]}
    while True:
        candidatos = hijos.get(actual["id"])
        if not candidatos:
            break
        ganador = reduce(mas_nuevo, candidatos)
        if ganador["id"] in visto:
            break
        visto.add(ganador["id"])
        actual = ganador
    return actual


def vigentes(regs: list) -> list:
    ix = indice(regs)
    salida = []
    for raiz in ix.raices:
        v = resolver(raiz, ix.hijos)
        if not v.get("anulado"):
            salida.append(v)
    return salida


def cadena_anulada(ix: Indice, id: str) -> bool:
    """¿La cadena a la que pertenece `id` está anulada, o `id` es él mismo una anulación?"""
    r = ix.por_id[id]
    if r.get("anulado"):
        return True
    visto: set = set()
    while r.get("corrige") is not None and r["corrige"] in ix.por_id and r["id"] not in visto:
        visto.add(r["id"])
        r = ix.por_id[r["corrige"]]
    return bool(resolver(r, ix.hijos).get("anulado"))
