"""Las líneas de INTERCAMBIAR_CAMAS (revisión del PR #129). Todo inventado."""
import pytest

from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import repo


@pytest.fixture
def dos(db):
    for n, pid in (("1", "pid-inventado-1"), ("2", "pid-inventado-2"), ("3", "")):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": n, "OCUPADA": bool(pid), "PATIENT_ID": pid})


def _lineas(accion):
    return [(f.get("ID_ENTIDAD", ""), f.get("PATIENT_ID", "")) for f in repo.leer("AUDIT_LOG") if f["ACCION"] == accion]


@con_bases
def test_un_rechazo_dice_las_camas_y_los_pacientes(pedir, sesion, dos):  # noqa: F811
    r = pedir("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "2", "patientIdA": "pid-inventado-1",
                                     "patientIdB": "pid-de-antes"}, token=sesion)
    assert r["codigo"] == "VALIDACION"
    assert _lineas("INTERCAMBIAR_CAMAS_RECHAZADO") == [("1", "pid-inventado-1"), ("2", "pid-inventado-2")]


@con_bases
def test_una_cama_consigo_misma_deja_una_linea(pedir, sesion, dos):  # noqa: F811
    r = pedir("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "1"}, token=sesion)
    assert r["ok"] is True and r["data"] == {"accion": "intercambio", "camaA": "1", "camaB": "1"}   # como Diego
    assert _lineas("INTERCAMBIAR_CAMAS") == [("1", "pid-inventado-1")]
