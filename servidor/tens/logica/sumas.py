"""Totales de turno, día de balance e ingreso (port de tensSumaVacia, tensAcumular y tensTotales)."""
import math
from datetime import datetime

from tens.formato import leer_iso
from tens.logica.tiempo import CONFIG_POR_DEFECTO, dia_balance, turno
from tens.logica.vigentes import vigentes

CLASES = ["DIURESIS", "VOMITO", "DEPOSICION", "DRENAJE", "SNG", "OTRA"]


def suma_vacia() -> dict:
    return {"ml": 0, "porClase": {c: 0 for c in CLASES}, "sinMedir": {c: 0 for c in CLASES}}


def _es_numero(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def acumular(s: dict, r: dict) -> None:
    clase = r.get("clase")
    if clase not in CLASES:
        return
    no_medida = r.get("noMedida")
    if no_medida is not None and str(no_medida).strip() != "":
        s["sinMedir"][clase] += 1
        return
    ml = r.get("ml")
    if _es_numero(ml) and math.floor(ml) == ml and ml > 0:
        s["ml"] += int(ml)
        s["porClase"][clase] += int(ml)


def totales(registros: list, paciente: dict, ahora: datetime, config: dict, zona: str) -> dict:
    c = dict(CONFIG_POR_DEFECTO)
    for k, v in (config or {}).items():
        if k in c:
            c[k] = v
    t = {"turno": suma_vacia(), "dia": suma_vacia(), "ingreso": suma_vacia()}
    tu = turno(ahora, c, zona)
    di = dia_balance(ahora, c, zona)
    desde_ingreso = leer_iso(paciente.get("ingreso"))
    if desde_ingreso is None:
        return t  # en JS, Date.parse ilegible = NaN y nada cumple h >= NaN
    for r in vigentes(registros):
        if r.get("pid") != paciente.get("pid") or r.get("tipo") != "PERDIDA":
            continue
        h = leer_iso(r.get("horaControl"))
        if h is None or h < desde_ingreso:
            continue
        acumular(t["ingreso"], r)
        if di["inicio"] <= h < di["fin"]:
            acumular(t["dia"], r)
        if tu["inicio"] <= h < tu["fin"]:
            acumular(t["turno"], r)
    return t
