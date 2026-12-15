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


BLOQUES_MES = ("rem28", "rem", "estadisticasRem", "indicadores", "stats")
BLOQUES_RANGO = ("indicadores", "stats")


def problemas(google: dict, django: dict) -> list:
    """Lo que hace que la comparación no valga, aunque las cifras calcen: metas que no corresponden o bloques vacíos."""
    out = []
    mg, md = google.get("meta", {}), django.get("meta", {})
    if mg.get("lado") != "google" or md.get("lado") != "django":
        out.append("las salidas no son una de Google y una de Django (meta.lado)")
    for k in ("desde", "hasta", "fuente", "sal", "selloSal"):
        if mg.get(k) != md.get(k):
            out.append(f"meta.{k} distinta en los dos lados")
    if not isinstance(mg.get("commitKine"), str) or len(mg.get("commitKine", "")) != 40:
        out.append("falta meta.commitKine (commit de RCE-KINE) en la salida de Google")
    for lado, doc in (("Google", google), ("Django", django)):
        meses = doc.get("meses", {})
        if not meses:
            out.append(f"{lado}: no trae ningún período")
        for p, bloques in meses.items():
            for b in (BLOQUES_RANGO if ".." in p else BLOQUES_MES):
                if not bloques.get(b):
                    out.append(f"{lado}: {p} sin el bloque {b} (o vacío)")
    return out


def informe(google: dict, django: dict, declaradas: list) -> tuple:
    """(líneas de la tabla, cuántas sin clasificar + problemas, cuántas cifras comparadas)."""
    fuente = google.get("meta", {}).get("fuente", "")
    difs, n = diferencias(google, django)
    malos = problemas(google, django)
    lineas = [f"Cifras comparadas: {n} · diferencias: {len(difs)} · fuente: {fuente}"]
    lineas += [f"PROBLEMA: {x}" for x in malos]
    lineas.append("mes | bloque | casilla/indicador | Google | Django | clasificación")
    sin = len(malos)
    for dif in difs:
        x = clasificar(dif, declaradas, fuente)
        if x is None:
            sin += 1
        clase = f"deliberada: {x['motivo']} ({x['leeme']})" if x else "SIN CLASIFICAR"
        lineas.append(f"{dif[0]} | {dif[1]} | {dif[2]} | {_txt(dif[3])} | {_txt(dif[4])} | {clase}")
    lineas.append(f"Sin clasificar: {sin - len(malos)}" + (f" · problemas: {len(malos)}" if malos else ""))
    return lineas, sin, n
