"""Turnos y día de balance en hora local (port de tensALas, tensTurno y tensDiaBalance)."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

CONFIG_POR_DEFECTO = {
    "horaDia": 8, "horaNoche": 20, "tempMin": 34, "tempMax": 41,
    "mlMax": 2000, "minutosDoble": 30, "minutosReloj": 5, "horasAtras": 24,
}


def _a_las(f: datetime, h: int, dias_antes: int, zona: str) -> datetime:
    """Las `h` horas locales del día de `f` menos `dias_antes` días (negativo = después)."""
    z = ZoneInfo(zona)
    local = f.astimezone(z)
    dia: date = local.date() - timedelta(days=dias_antes)
    return datetime.combine(dia, time(h, 0), tzinfo=z)


def turno(f: datetime, c: dict, zona: str) -> dict:
    inicio_dia = _a_las(f, c["horaDia"], 0, zona)
    inicio_noche = _a_las(f, c["horaNoche"], 0, zona)
    if inicio_dia <= f < inicio_noche:
        return {"tipo": "DIA", "inicio": inicio_dia, "fin": inicio_noche}
    inicio = _a_las(f, c["horaNoche"], 1, zona) if f < inicio_dia else inicio_noche
    return {"tipo": "NOCHE", "inicio": inicio, "fin": _a_las(inicio, c["horaDia"], -1, zona)}


def dia_balance(f: datetime, c: dict, zona: str) -> dict:
    inicio_hoy = _a_las(f, c["horaDia"], 0, zona)
    inicio = _a_las(f, c["horaDia"], 1, zona) if f < inicio_hoy else inicio_hoy
    return {"inicio": inicio, "fin": _a_las(inicio, c["horaDia"], -1, zona)}
