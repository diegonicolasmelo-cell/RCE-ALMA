"""El alta dada sin señal llega por la cola del celular (`sincronizar` con un EGRESO en paraRce), como la manda
`src/datos/sync.ts`: con el paciente que se tenía a la vista. Datos inventados."""
import pytest

from movil.pruebas.conftest import con_bases
from movil.pruebas.test_revision import ANA, RCE_AHORA, _sinc, rce  # noqa: F401 — `rce` es la fixture
from rce.logica import repo

PID3 = "pid-inventado-0003"


def _egreso(pid=PID3, cama=3):
    return {"id": "alta-ep-3", "tipo": "EVENTO", "cama": cama, "horaToma": "2026-07-01 09:50", "autor": ANA,
            "evento": "EGRESO", "datos": {"motivo": "ALTA", "destino": "Medicina"}, "pid": pid}


def _ocupante(cama):
    f = repo.buscar("CAMAS_ESTADO", "ID_CAMA", str(cama))
    return f["PATIENT_ID"] if str(f["OCUPADA"]).upper() == "TRUE" else ""


@con_bases
def test_el_alta_de_la_cola_egresa_una_sola_vez(pedir, rce):  # noqa: F811
    assert _ocupante(3) == PID3
    r = _sinc(pedir, paraRce=[_egreso()])
    assert r["ok"] is True and r["rce"]["estado"] == "entregado"
    assert _ocupante(3) == ""
    assert [f["PATIENT_ID"] for f in repo.leer("ARCHIVO_PACIENTES")] == [PID3]
    assert _sinc(pedir, paraRce=[_egreso()])["rce"]["estado"] == "entregado"   # reenvío de una subida cortada
    assert len(repo.leer("ARCHIVO_PACIENTES")) == 1


@con_bases
def test_si_el_alta_directa_ya_llego_la_de_la_cola_no_archiva_otra_vez(pedir, rce):  # noqa: F811
    directa = {"accion": "egresoRce", "correo": ANA, "cama": 3, "pid": PID3, "destino": "Medicina"}
    assert pedir(directa, ahora=RCE_AHORA) == {"ok": True, "estado": "egresado"}
    _sinc(pedir, paraRce=[_egreso()])
    assert len(repo.leer("ARCHIVO_PACIENTES")) == 1


@con_bases
def test_un_alta_atrasada_no_egresa_a_quien_ocupa_hoy_la_cama(pedir, rce):  # noqa: F811
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"PATIENT_ID": "pid-inventado-nuevo"})
    _sinc(pedir, paraRce=[_egreso()])
    assert _ocupante(3) == "pid-inventado-nuevo" and repo.leer("ARCHIVO_PACIENTES") == []
