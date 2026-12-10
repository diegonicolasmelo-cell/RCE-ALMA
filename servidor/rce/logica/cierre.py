"""Aviso de cierre de año para el arranque: porte de `avisoCierreAnio` y `_cierreDatosAnio` (v2/mantenimiento.gs,
commit de Diego 499358a). Solo avisa; el cierre en sí (mover evoluciones a la planilla histórica) no se porta aquí."""
from . import config, fechas, js
from .camas import leer_todos, stat_iso


def cierre_datos_anio(anio) -> dict:
    a = js.texto(anio)
    egresados = [x for x in leer_todos("ARCHIVO_PACIENTES") if js.texto(stat_iso(x.get("FECHA_EGRESO")))[:4] == a]
    pids = {js.texto(x["PATIENT_ID"]) for x in egresados if js.verdad(x.get("PATIENT_ID"))}
    evos = [e for e in leer_todos("EVOLUCIONES_ARCHIVO") if js.texto(e.get("PATIENT_ID")) in pids]
    en_unidad = [c for c in leer_todos("CAMAS_ESTADO") if config.es_verdadero(c.get("OCUPADA"))]
    return {"anio": a, "egresados": egresados, "evos": evos, "enUnidad": en_unidad}


def aviso_cierre_anio(ahora) -> "dict | None":
    """Del 26 de diciembre a febrero, si el año a cerrar no tiene CIERRE_<año> y le quedan evoluciones archivadas."""
    try:
        hoy = fechas.hoy(ahora)
        anio_act, mes, dia = int(hoy[:4]), int(hoy[5:7]), int(hoy[8:10])
        if not ((mes == 12 and dia >= 26) or mes <= 2):
            return None
        anio = anio_act if mes == 12 else anio_act - 1
        if config.valor(f"CIERRE_{anio}", ""):
            return None
        d = cierre_datos_anio(anio)
        if not d["evos"]:
            return None
        return {"anio": anio, "evoluciones": len(d["evos"]), "egresados": len(d["egresados"]),
                "hospitalizados": len(d["enUnidad"])}
    except Exception:  # noqa: BLE001 — como Diego: el aviso nunca rompe el arranque
        return None
