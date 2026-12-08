"""Rangos de edad y paciente desde una fila del censo (port de tensRangoEdad y tensPacienteDesdeFila)."""
import math

from tens.formato import iso, leer_iso, numero_json

RANGOS_EDAD = ["0–4", "5–9", "10–14", "15–19", "20–24", "25–29", "30–34", "35–39", "40–44",
               "45–49", "50–54", "55–59", "60–64", "65–69", "70–74", "75–79", "80 y más"]


def _numero(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def rango_edad(edad: object) -> str:
    if not _numero(edad) or not math.isfinite(edad) or edad < 0:
        return ""
    return RANGOS_EDAD[min(len(RANGOS_EDAD) - 1, math.floor(edad / 5))]


def paciente_desde_fila(f: object, visto_en: str) -> "dict | None":
    """Fila del origen → paciente sin nombre, RUT, edad exacta ni diagnóstico; None si la forma no calza."""
    if not isinstance(f, dict):
        return None
    pid = f.get("pid")
    if not isinstance(pid, str) or not pid.strip():
        return None
    cama = f.get("cama")
    if not _numero(cama) or not math.isfinite(cama) or math.floor(cama) != cama or cama <= 0:
        return None
    ingreso = leer_iso(f.get("ingreso"))
    if ingreso is None:
        return None
    sexo = f.get("sexo")
    if sexo not in ("M", "F", None, ""):
        return None
    rango = ""
    if _numero(f.get("edad")):
        rango = rango_edad(f["edad"])
    elif isinstance(f.get("rangoEdad"), str) and f["rangoEdad"] in RANGOS_EDAD:
        rango = f["rangoEdad"]
    return {"pid": pid.strip(), "cama": numero_json(cama), "ingreso": iso(ingreso),
            "sexo": sexo if sexo in ("M", "F") else None, "rangoEdad": rango,
            "ocupando": True, "vistoEn": visto_en}
