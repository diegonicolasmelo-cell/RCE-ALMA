"""Fábricas para las pruebas de las reglas puras: horas en America/Santiago y registros como dict."""
from datetime import datetime
from zoneinfo import ZoneInfo

from tens.formato import iso as a_iso

ZONA = "America/Santiago"


def f(d: int, h: int, minuto: int = 0, mes: int = 12, anio: int = 2026) -> datetime:
    """Hora local de Chile (en diciembre rige UTC-3)."""
    return datetime(anio, mes, d, h, minuto, tzinfo=ZoneInfo(ZONA))


def iso(d: int, h: int, minuto: int = 0) -> str:
    return a_iso(f(d, h, minuto))


def reg(**p) -> dict:
    base = {
        "pid": "pid-01", "cama": 7, "tipo": "PERDIDA", "horaControl": iso(8, 9), "tempC": None,
        "clase": "DIURESIS", "ml": 100, "detalle": None, "noMedida": None, "obs": None, "autor": "tens1@ensayo.cl",
        "corrige": None, "anulado": False, "motivo": None, "recibidoEn": None, "revisar": False,
    }
    base.update(p)
    return base


PACIENTE = {"pid": "pid-01", "cama": 1, "ingreso": iso(6, 14), "sexo": "F", "rangoEdad": "60–64",
            "ocupando": True, "vistoEn": iso(8, 10)}

# 8-dic-2026 a las 10:00, hora local (turno día): el AHORA de logica.test.ts.
AHORA = f(8, 10)
