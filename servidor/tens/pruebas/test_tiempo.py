from tens.logica.tiempo import CONFIG_POR_DEFECTO as C
from tens.logica.tiempo import dia_balance, turno

from .fabrica import ZONA, f


def test_config_por_defecto():
    assert C == {"horaDia": 8, "horaNoche": 20, "tempMin": 34, "tempMax": 41, "mlMax": 2000,
                 "minutosDoble": 30, "minutosReloj": 5, "horasAtras": 24}


def test_turno_en_hora_de_chile():
    # 10-dic-2026 07:59 Chile (10:59Z) → NOCHE desde 9-dic 20:00 hasta 10-dic 08:00 local
    t = turno(f(10, 7, 59), C, ZONA)
    assert t["tipo"] == "NOCHE" and t["inicio"] == f(9, 20) and t["fin"] == f(10, 8)
    # 10-dic-2026 08:00 Chile (11:00Z) → DIA hasta 20:00 local
    t = turno(f(10, 8, 0), C, ZONA)
    assert t["tipo"] == "DIA" and t["inicio"] == f(10, 8) and t["fin"] == f(10, 20)


def test_turno_noche_a_las_0750_del_dia_8():
    t = turno(f(8, 7, 50), C, ZONA)
    assert (t["tipo"], t["inicio"], t["fin"]) == ("NOCHE", f(7, 20), f(8, 8))


def test_turno_limites():
    assert turno(f(8, 19, 59), C, ZONA)["tipo"] == "DIA"
    t = turno(f(8, 20, 0), C, ZONA)
    assert t["tipo"] == "NOCHE" and t["fin"] == f(9, 8)
    t = turno(f(8, 3, 0), C, ZONA)
    assert t["tipo"] == "NOCHE" and t["inicio"] == f(7, 20)


def test_turno_con_otras_horas_de_turno():
    t = turno(f(8, 8, 30), {**C, "horaDia": 9, "horaNoche": 21}, ZONA)
    assert (t["tipo"], t["inicio"], t["fin"]) == ("NOCHE", f(7, 21), f(8, 9))


def test_turno_cruza_el_cambio_de_mes():
    t = turno(f(1, 2, 0, mes=1, anio=2027), C, ZONA)
    assert t["tipo"] == "NOCHE" and t["inicio"] == f(31, 20)


def test_dia_balance():
    d = dia_balance(f(8, 2, 10), C, ZONA)
    assert (d["inicio"], d["fin"]) == (f(7, 8), f(8, 8))
    d = dia_balance(f(8, 8, 0), C, ZONA)
    assert (d["inicio"], d["fin"]) == (f(8, 8), f(9, 8))
    assert dia_balance(f(8, 21, 0), C, ZONA)["inicio"] == f(8, 8)


def test_la_zona_manda_no_el_utc():
    # 8-dic 10:59Z son las 07:59 en Chile (UTC-3): todavía NOCHE. En UTC sería día.
    from datetime import datetime, timezone
    t = turno(datetime(2026, 12, 8, 10, 59, tzinfo=timezone.utc), C, ZONA)
    assert t["tipo"] == "NOCHE"
