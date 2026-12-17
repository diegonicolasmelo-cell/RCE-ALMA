"""La pestaña «Exámenes» del celular y la escala del celular en la tarjeta del PC. Datos inventados."""
from datetime import datetime, timedelta, timezone

import pytest

from movil import enlace
from movil.pruebas.conftest import AHORA, con_bases
from movil.pruebas.test_revision import ANA, RCE_AHORA, rce  # noqa: F401 — fixture
from movil.pruebas.test_sin_llave import _enrolar, _login, sin_llave  # noqa: F401 — fixture
from rce.logica import camas, rem, repo

PID, OTRO = "pid-examenes-inventado", "pid-ajeno-inventado"


# --- Exámenes --------------------------------------------------------------------------------------------------------

@pytest.fixture
def examenes(rce):  # noqa: F811
    gsa = {"ID_CAMA": "3", "ESTADO": "ok"}
    for fila in ({"ID_GSA": "lab-1", "PATIENT_ID": PID, "FECHA": "2026-06-29", "HORA": "08:15", "PH": "7,35", "K": 4, "HB": 0},
                 {"ID_GSA": "pegado-2", "PATIENT_ID": PID, "FECHA": "2026-06-28", "HORA": "07:00", "PCR": 120.5},
                 {"ID_GSA": "lab-3", "PATIENT_ID": PID, "FECHA": "2026-06-30", "PH": 7.1, "ESTADO": "anulado"},
                 {"ID_GSA": "lab-4", "PATIENT_ID": PID, "FECHA": "2026-06-30", "PH": "sin dato"},
                 {"ID_GSA": "lab-5", "PATIENT_ID": OTRO, "FECHA": "2026-06-30", "PH": 6.9}):   # misma cama, otro paciente
        repo.insertar("GSA_IMPORTADAS", {**gsa, **fila})
    for i, tomada in enumerate((True, False)):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"evo-{i}", "ID_CAMA": "3", "PATIENT_ID": PID,
                                      "TURNO_KEY": "2026-06-30-Dia", "GSA_TOMADA": tomada, "GSA_HORA": "10:30",
                                      "GSA_PH": "7.40", "PAC_NOMBRE": "Paciente Inventado", "PAC_RUT": "11111111-1"})


def _sesion(pedir):
    _enrolar(pedir)
    return _login(pedir)["sesion"]


@con_bases
def test_examenes_del_episodio_en_orden_y_sin_identidad(pedir, dotacion, sin_llave, examenes):  # noqa: F811
    r = pedir({"accion": "examenes", "pid": PID, "sesion": _sesion(pedir)}, token=None)
    assert r == {"ok": True, "tomas": [
        {"fecha": "2026-06-28", "hora": "07:00", "origen": "pegado", "v": {"pcr": 120.5}},
        {"fecha": "2026-06-29", "hora": "08:15", "origen": "lab", "v": {"ph": 7.35, "hb": 0, "k": 4}},
        {"fecha": "2026-06-30", "hora": "10:30", "origen": "evolucion", "v": {"ph": 7.4}}]}


@con_bases
def test_examenes_exige_sesion(pedir, dotacion, sin_llave, examenes):  # noqa: F811
    for sesion in ({}, {"sesion": "f" * 64}):
        assert pedir({"accion": "examenes", "pid": PID, **sesion}, token=None) == {"ok": False, "error": "SESION_INVALIDA"}


@con_bases
def test_examenes_no_existe_con_la_pura_llave(pedir, dotacion, examenes):
    assert pedir({"accion": "examenes", "pid": PID}) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


@con_bases
@pytest.mark.parametrize("pid", [None, "", "3", "x" * 65, "pid con espacio", {"a": 1}, ["pid-examenes-inventado"]])
def test_examenes_sin_un_episodio_valido(pedir, dotacion, sin_llave, examenes, pid):  # noqa: F811
    r = pedir({"accion": "examenes", "pid": pid, "sesion": _sesion(pedir)}, token=None)
    assert r == {"ok": False, "error": "SIN_VINCULO"} or (isinstance(pid, list) and len(r["tomas"]) == 3)   # String(['x']) === 'x'


@con_bases
def test_examenes_con_el_enlace_apagado(pedir, dotacion, sin_llave, examenes):  # noqa: F811
    repo.actualizar("CONFIG", "CLAVE", "KAPTUS_ENLACE_ACTIVO", {"VALOR": "FALSE"})
    assert pedir({"accion": "examenes", "pid": PID, "sesion": _sesion(pedir)}, token=None) == {
        "ok": True, "tomas": [], "estado": "apagado"}


@con_bases
def test_examenes_tope_las_mas_nuevas(rce):  # noqa: F811
    from rce.logica import kaptus_acciones
    for i in range(205):
        repo.insertar("GSA_IMPORTADAS", {"ID_GSA": f"lab-{i}", "PATIENT_ID": PID, "ESTADO": "ok", "K": i,
                                         "FECHA": (datetime(2026, 1, 1) + timedelta(days=i)).date().isoformat()})
    tomas = kaptus_acciones.examenes({"pid": PID}, ahora=AHORA)["tomas"]
    assert len(tomas) == 200 and tomas[0]["v"]["k"] == 5 and tomas[-1]["v"]["k"] == 204


# --- La escala del celular en la tarjeta --------------------------------------------------------------------------------

@pytest.fixture
def cama(rce):  # noqa: F811
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {
        "OCUPADA": True, "PATIENT_ID": PID, "FECHA_INGRESO": "2026-06-20", "TS_INGRESO": "2026-06-20 09:30",
        "ULT_MRC": "30", "ULT_MRC_FECHA": "2026-06-29", "ULT_MRC_FIRMA": "ZZ"})


def _item(id_="ev-escala-0001", **x):
    datos = {"escala": x.pop("escala", "MRC_SS"), "total": x.pop("total", 48)}
    return {"id": id_, "tipo": "EVENTO", "evento": "EVALUACION", "cama": 3, "pid": PID, "horaToma": "2026-07-01 09:50",
            "autor": ANA, "datos": datos, **x}


def _mandar(*items):
    return enlace.reenviar_al_rce(list(items), RCE_AHORA)


def _tarjeta(escala="MRC", id_cama="3"):
    c = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama)
    return str(c[f"ULT_{escala}"]), c[f"ULT_{escala}_FECHA"]


def _todo():
    return camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", "3")


@con_bases
def test_la_escala_llega_a_la_tarjeta_y_no_toca_nada_mas(cama):
    antes = _todo()
    _mandar(_item(), _item("ev-escala-0002", escala="FSS_ICU", total=20))
    assert _tarjeta() == ("48", "2026-07-01") and _tarjeta("FSS") == ("20", "2026-07-01")
    despues = _todo()
    assert despues["ULT_MRC_FIRMA"] != "ZZ"
    assert {k for k in antes if antes[k] != despues[k]} <= {
        f"ULT_{e}{c}" for e in ("MRC", "FSS") for c in ("", "_FECHA", "_FIRMA")}
    assert repo.leer("EVALUACIONES") == []   # el registro es el evento: no se duplica


@con_bases
@pytest.mark.parametrize("cambio", [
    {"total": 61}, {"total": -1}, {"total": ""}, {"total": "sin dato"}, {"total": None}, {"escala": "VISAGE", "total": 3},
    {"escala": None}, {"horaToma": "2026-06-28 10:00"}, {"relleno": True}])
def test_lo_que_no_llega_a_la_tarjeta(cama, cambio):
    antes = _todo()
    _mandar(_item(**cambio))
    assert _todo() == antes
    assert [e["ID_EVENTO"] for e in repo.leer("KAPTUS_EVENTOS")] == ["ev-escala-0001"]   # el registro entra igual


@con_bases
def test_de_otro_episodio_no_llega(cama):
    antes = _todo()
    _mandar(_item(pid=OTRO))
    assert _todo() == antes


@con_bases
def test_un_resto_del_paciente_anterior_no_bloquea(cama):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"ULT_MRC": "12", "ULT_MRC_FECHA": "2026-12-01"})
    _mandar(_item())
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_anulada_o_corregida_antes_de_llegar(cama):
    antes = _todo()
    marca = {"tipo": "EVENTO", "cama": 3, "pid": PID, "horaToma": "2026-07-01 09:55", "autor": ANA}
    _mandar({**marca, "id": "ev-marca-0001", "evento": "ANULACION", "datos": {"anula": "ev-escala-0001"}}, _item())
    assert _todo() == antes
    _mandar({**marca, "id": "ev-marca-0002", "evento": "CORRECCION",
             "datos": {"corrige": "ev-escala-0002", "en": "2026-06-30 10:00"}}, _item("ev-escala-0002"))
    assert _tarjeta() == ("48", "2026-06-30")


@con_bases
def test_el_rem_da_lo_mismo_con_y_sin_el_valor_en_la_tarjeta(cama):
    for clave, valor in (("FUENTE_REM", "CELULAR"), ("FUENTE_REM_DESDE", "2026-06")):
        repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor})

    def informe():
        r = rem.generar_rem(2026, 7, email="x@inventado.test", ahora=datetime(2026, 7, 2, 12, tzinfo=timezone.utc),
                            entregados=[], guardar=False)
        assert r["ok"], r
        return r

    vacio = informe()
    _mandar(_item(), _item("ev-escala-0002", escala="FSS_ICU", total=20))
    con = informe()
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {f"ULT_{e}{c}": "" for e in ("MRC", "FSS") for c in ("", "_FECHA", "_FIRMA")})
    sin = informe()
    assert con == sin
    assert con != vacio   # la evaluación sí se cuenta: sale del evento, no de la tarjeta
