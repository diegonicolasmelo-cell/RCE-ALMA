"""Un registro del celular anterior al ingreso espera a que el ingreso se corrija (diferencia 44). Datos inventados."""
from datetime import timedelta

import pytest

from movil import enlace
from movil.pruebas.conftest import con_bases, filas
from movil.pruebas.test_revision import RCE_AHORA, rce  # noqa: F401 — fixture
from rce.logica import camas, repo
from rce.models import PendienteRce

PID = "pid-espera-inventado"


@pytest.fixture
def cama(rce):  # noqa: F811
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"OCUPADA": True, "PATIENT_ID": PID, "FECHA_INGRESO": "2026-07-01",
                                                     "TS_INGRESO": "2026-07-01 09:30"})


def _item(**x):
    return {"id": "ev-espera-0001", "tipo": "EVENTO", "evento": "EVALUACION", "cama": 3, "pid": PID,
            "horaToma": "2026-06-30 10:00", "autor": "ana.prueba@inventado.test", "datos": {"escala": "PIM", "total": "-30"}, **x}


def _cola():
    return list(PendienteRce.objects.using("rce").values_list("id_item", flat=True))


def _eventos():
    return [(e["ID_EVENTO"], e["PATIENT_ID"]) for e in repo.leer("KAPTUS_EVENTOS") if e["ID_EVENTO"] == "ev-espera-0001"]


def _lineas(accion):
    return [f["detalle"] for f in filas("MOVIL_AUDITORIA") if f["accion"] == accion]


def _mandar(*items, despues=timedelta(0)):
    return enlace.reenviar_al_rce(list(items), RCE_AHORA + despues)


@con_bases
@pytest.mark.parametrize("relleno", (False, True))
def test_se_corrige_el_ingreso_y_entra_solo_una_vez(cama, relleno):
    r = _mandar(_item(relleno=relleno))
    assert (r["rechazados"], r["enEspera"]) == (1, 1) and _cola() == ["ev-espera-0001"]
    _mandar()
    assert _eventos() == [] and len(_lineas("rce_rechazo")) == 1   # reintentar no repite la línea
    assert not enlace.espera_algo_de(PID, 3)                        # ni frena el alta
    antes = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", "3")
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"FECHA_INGRESO": "2026-06-30", "TS_INGRESO": "2026-06-30 09:00"})
    _mandar()
    _mandar()
    assert _eventos() == [("ev-espera-0001", PID)] and _cola() == []
    despues = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", "3")
    assert {k for k in antes if antes[k] != despues[k]} == {"FECHA_INGRESO", "TS_INGRESO"}


@con_bases
def test_nunca_a_otro_paciente(cama):
    _mandar(_item(relleno=True))
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"PATIENT_ID": "pid-otro-inventado", "FECHA_INGRESO": "2026-06-01",
                                                     "TS_INGRESO": ""})
    _mandar()
    assert _eventos() == [] and _cola() == []
    assert "PACIENTE_YA_NO_ESTA" in _lineas("rce_rechazo")[-1]


@con_bases
def test_a_los_siete_dias_se_suelta(cama):
    _mandar(_item())
    _mandar(despues=timedelta(days=6))
    assert _cola() == ["ev-espera-0001"]
    _mandar(despues=timedelta(days=8))
    assert _cola() == [] and "ev-espera-0001" in _lineas("rce_perdido")[0]


@con_bases
def test_sin_estadia_o_con_marca_ajena_como_hoy(cama):
    _mandar(_item(pid="", horaToma="2026-07-01 09:00"))
    assert _cola() == [] and len(_lineas("rce_rechazo")) == 1
    _mandar(_item(**{enlace.ESPERA_INGRESO: True}))   # la marca del teléfono no vale: se anota igual
    assert len(_lineas("rce_rechazo")) == 2
