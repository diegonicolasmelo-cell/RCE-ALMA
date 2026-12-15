"""Compara dos salidas de cifras (Google y Django) casilla a casilla y cifra a cifra.

Cada diferencia es (período, bloque, ruta, Google, Django). Se clasifica con `diferencias.json`: una lista de
diferencias deliberadas `{"bloque", "ruta" (patrón fnmatch o lista), "meses", "fuentes", "google" y "django" (valores
esperados; «—» = ausente; opcionales), "motivo", "leeme"}`
que tienen que estar ya declaradas en servidor/LEEME.md (`leeme` cita dónde). Lo que no calza con ninguna queda SIN
CLASIFICAR. La tabla solo trae totales: ninguna salida de cifras trae nombres, RUT ni códigos de paciente."""
import fnmatch
import json
import math
from pathlib import Path

from . import DIFERENCIAS

FALTA = "—"


def aplanar(v, ruta="") -> dict:
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            out.update(aplanar(x, f"{ruta}.{k}" if ruta else k))
        if not v and ruta:
            out[ruta] = {}
        return out
    return {ruta: v}


def iguales(a, b) -> bool:
    if a is None or b is None or isinstance(a, dict) or isinstance(b, dict):
        return a == b
    return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-9)


def diferencias(google: dict, django: dict) -> tuple:
    """([(periodo, bloque, ruta, g, d)], cifras comparadas)."""
    out, n = [], 0
    periodos = sorted(set(google["meses"]) | set(django["meses"]))
    for p in periodos:
        bg, bd = google["meses"].get(p, {}), django["meses"].get(p, {})
        for bloque in sorted(set(bg) | set(bd)):
            g, d = aplanar(bg.get(bloque, {})), aplanar(bd.get(bloque, {}))
            for ruta in sorted(set(g) | set(d), key=_orden):
                n += 1
                vg, vd = g.get(ruta, FALTA), d.get(ruta, FALTA)
                if vg is FALTA or vd is FALTA or not iguales(vg, vd):
                    out.append((p, bloque, ruta, vg, vd))
    return out, n


def _orden(ruta: str):
    partes = ruta.split(",")
    if len(partes) == 2 and all(x.isdigit() for x in partes):
        return (0, int(partes[0]), int(partes[1]), "")
    return (1, 0, 0, ruta)


def leer_declaradas(ruta=DIFERENCIAS) -> list:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))["diferencias"]


def clasificar(dif: tuple, declaradas: list, fuente: str) -> "dict | None":
    p, bloque, ruta, vg, vd = dif
    for x in declaradas:
        rutas = x["ruta"] if isinstance(x["ruta"], list) else [x["ruta"]]
        if x["bloque"] != bloque or not any(fnmatch.fnmatchcase(ruta, r) for r in rutas):
            continue
        # Si la declaración fija los valores esperados («—» = la cifra no está en ese lado), tienen que calzar.
        if "google" in x and not _calza(x["google"], vg):
            continue
        if "django" in x and not _calza(x["django"], vd):
            continue
        if x.get("meses") and p not in x["meses"]:
            continue
        if x.get("fuentes") and fuente not in x["fuentes"]:
            continue
        return x
    return None


def _calza(esperado, v) -> bool:
    if esperado == FALTA or v is FALTA:
        return esperado == FALTA and v is FALTA
    return iguales(esperado, v)


def _txt(v) -> str:
    if v is FALTA:
        return FALTA
    if v is None:
        return "null"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return json.dumps(v) if isinstance(v, dict) else str(v)


def informe(google: dict, django: dict, declaradas: list) -> tuple:
    """(líneas de la tabla, cuántas sin clasificar, cuántas cifras comparadas)."""
    fuente = google.get("meta", {}).get("fuente", "")
    difs, n = diferencias(google, django)
    lineas = [f"Cifras comparadas: {n} · diferencias: {len(difs)} · fuente: {fuente}",
              "mes | bloque | casilla/indicador | Google | Django | clasificación"]
    sin = 0
    for dif in difs:
        x = clasificar(dif, declaradas, fuente)
        if x is None:
            sin += 1
        clase = f"deliberada: {x['motivo']} ({x['leeme']})" if x else "SIN CLASIFICAR"
        lineas.append(f"{dif[0]} | {dif[1]} | {dif[2]} | {_txt(dif[3])} | {_txt(dif[4])} | {clase}")
    lineas.append(f"Sin clasificar: {sin}")
    return lineas, sin, n
