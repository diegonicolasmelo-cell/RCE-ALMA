"""Rendimiento de dos lecturas del RCE: las consultas de GET_EVOS_DEL_DIA no crecen con las evoluciones del día y el
pivot calcula la clave de orden una vez por turno. Y que ninguna de las dos cambie lo que entrega."""
import pytest
from django.db import connections
from django.test.utils import CaptureQueriesContext

from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import estadisticas, evoluciones, js, repo
from rce.logica.camas import completa, leer_donde
from rce.logica.pacientes import _clave_locale

DIA = "2026-12-10"


def _evo(i, hoja="EVOLUCIONES", turno=f"{DIA}-Dia"):
    return repo.insertar(hoja, {"ID_EVOLUCION": f"inv-{hoja}-{i}", "ID_CAMA": str(i), "PATIENT_ID": f"pid-inventado-{i}",
                                "TURNO_KEY": turno, "FECHA": turno[:10], "PAC_NOMBRE": f"Inventado {i}",
                                "VENT_SOPORTE": "VMI" if i % 2 else ""})


def _consultas(pedir, sesion):
    with CaptureQueriesContext(connections[ALIAS]) as q:
        r = pedir("GET_EVOS_DEL_DIA", {"fecha": DIA}, token=sesion)
    assert r["ok"]
    return len(q), r["data"]


@con_bases
def test_las_consultas_del_dia_no_crecen_con_las_evoluciones(pedir, sesion):
    for i in range(1, 3):
        _evo(i)
        _evo(i + 50, "EVOLUCIONES_ARCHIVO")
    pocas, datos = _consultas(pedir, sesion)
    assert len(datos) == 4
    for i in range(3, 33):
        _evo(i)
        _evo(i + 50, "EVOLUCIONES_ARCHIVO")
    muchas, datos = _consultas(pedir, sesion)
    assert len(datos) == 64
    assert muchas == pocas


@con_bases
def test_del_dia_entrega_lo_mismo_y_en_el_mismo_orden(db):
    for i in (9, 2, 30, 1):
        _evo(i)
    _evo(5, turno="2026-12-09-Noche")
    _evo(7, turno=f"{DIA}-Noche")
    filas = [f for f, c in repo.columna("EVOLUCIONES", "TURNO_KEY") if js.texto(c).startswith(DIA)]
    esperado = [completa("EVOLUCIONES", repo.leer_fila("EVOLUCIONES", f)) for f in filas]
    assert evoluciones._del_dia("EVOLUCIONES", DIA) == esperado
    assert [e["ID_CAMA"] for e in esperado] == ["9", "2", "30", "1", "7"]
    assert evoluciones._del_dia("EVOLUCIONES", "2020-01-01") == []


@con_bases
def test_una_fila_borrada_entre_las_dos_lecturas_queda_vacia_como_antes(db, monkeypatch):
    borrada, sigue = _evo(1), _evo(2)
    de_verdad = repo.leer_filas
    monkeypatch.setattr(repo, "leer_filas",
                        lambda hoja, filas: {f: c for f, c in de_verdad(hoja, filas).items() if f != borrada})
    assert evoluciones._del_dia("EVOLUCIONES", DIA) == [
        completa("EVOLUCIONES", None), completa("EVOLUCIONES", repo.leer_fila("EVOLUCIONES", sigue))]


@con_bases
def test_el_pivot_ordena_igual_y_calcula_una_clave_por_turno(db, monkeypatch):
    turnos = [f"{DIA}-Noche", "2026-12-09-Dia", f"{DIA}-Dia", "2026-12-09-dia", "2026-12-09-Día", f"{DIA}-Noche",
              "2026-12-09-Dia", f"{DIA}-Dia", "2026-12-08-Noche", f"{DIA}-Noche"]
    for i, t in enumerate(turnos, start=1):
        _evo(i, turno=t)
    esperado = [str(i + 1) for i in sorted(range(len(turnos)), key=lambda i: _clave_locale(turnos[i]))]
    vistos = []
    monkeypatch.setattr(estadisticas, "_clave_locale", lambda t: vistos.append(t) or _clave_locale(t))
    r = estadisticas.datos_pivot("", "")
    filas = r["data"]["filas"] if "data" in r else r["filas"]
    assert [f["CAMA"] for f in filas] == esperado   # incluye los empates: el orden es estable
    assert sorted(vistos) == sorted(set(turnos))


@con_bases
def test_leer_donde_no_consulta_por_fila_y_entrega_lo_mismo(db):
    """El alta, el historial y las estadísticas leen así todas las evoluciones de un paciente."""
    def de_uno():
        return repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"inv-{len(filas)}", "ID_CAMA": str(50 - len(filas)),
                                             "PATIENT_ID": " pid-uno " if len(filas) % 2 else "pid-uno", "TURNO_KEY": f"{DIA}-Dia"})

    def contar():
        with CaptureQueriesContext(connections[ALIAS]) as q:
            r = leer_donde("EVOLUCIONES", "PATIENT_ID", "pid-uno")
        return len(q), r

    filas = []
    _evo(900)   # de otro paciente: no entra
    for _ in range(2):
        filas.append(de_uno())
    pocas, _r = contar()
    for _ in range(30):
        filas.append(de_uno())
    muchas, r = contar()
    assert r == [completa("EVOLUCIONES", repo.leer_fila("EVOLUCIONES", f)) for f in filas] and len(r) == 32
    assert muchas == pocas
    assert leer_donde("EVOLUCIONES", "PATIENT_ID", "pid-nadie") == []
