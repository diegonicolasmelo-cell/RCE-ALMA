"""Familia 2j (gases): lo que la paridad no cubre. Todo inventado.

Diego retiró en su versión 7.29 (commit 33b41d3; vigente en 0b22283) la importación de gases por PDF: el disparador
de las 06:30, la bandeja «sin emparejar» y sus cuatro acciones. En Django se retiró también `POST /rce/gases` (el
importador con su llave). Quedan GSA_PEGAR y GET_GSA_DIA.

1. Las cuatro acciones retiradas responden un VALIDACION claro, sin escribir nada (ni AUDIT_LOG), por las dos
   puertas (token del cuerpo y pantalla); la puerta del importador ya no existe.
2. Endurecimientos de GSA_PEGAR: paciente desde la cama (patientId distinto), fechas y horas imposibles, valores que
   no son número, topes; `pids` de GET_GSA_DIA tiene que ser lista.
3. GET_GSA_DIA deja el registro de accesos y sigue leyendo los gases que se importaron antes del retiro."""
import json

import pytest
from django.db import connections

from rce import esquema
from rce.api import registro
from rce.api.pruebas.test_despachador import AHORA, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import repo
from rce.models import RegistroAcceso

NOMBRE, RUT = "NOMBRE SECRETO INVENTADO", "11.111.111-1"
RETIRADAS = ("GSA_IMPORTAR", "GET_GSA_PENDIENTES", "GSA_ASIGNAR", "GSA_DESCARTAR")
# Lo que cada retirada habría necesitado para escribir antes del retiro.
DATOS_RETIRADAS = {
    "GSA_IMPORTAR": {},
    "GET_GSA_PENDIENTES": {},
    "GSA_ASIGNAR": {"idGsa": "gsa_inventado_1", "idCama": "1", "patientId": "pid-inventado-1"},
    "GSA_DESCARTAR": {"idGsa": "gsa_inventado_1", "motivo": "no es de la unidad"},
}


@pytest.fixture
def unidad(db):
    for i in range(1, 4):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    fila = repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1")
    repo.escribir_fila("CAMAS_ESTADO", fila, {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1",
                                              "NOMBRE": NOMBRE, "RUT": RUT, "FECHA_INGRESO": "2026-12-01"})


def _importadas_antes_del_retiro():
    """Lo que dejó el importador de Diego antes de la 7.29: un gas emparejado y uno en la bandeja."""
    repo.insertar("GSA_IMPORTADAS", {"ID_GSA": "gsa_inventado_0", "PATIENT_ID": "pid-inventado-1", "ID_CAMA": "1",
                                     "FECHA": "2026-12-10", "HORA": "05:00", "TURNO_KEY": "2026-12-09-Noche",
                                     "PH": 7.35, "ARCHIVO": "gsa0.pdf", "ARCHIVO_ID": "d0", "ESTADO": "ok"})
    repo.insertar("GSA_IMPORTADAS", {"ID_GSA": "gsa_inventado_1", "FECHA": "2026-12-10", "HORA": "04:00",
                                     "PH": 7.3, "ARCHIVO": "gsa1.pdf", "ARCHIVO_ID": "d1",
                                     "ESTADO": "sin_emparejar"})


def _crudo(hoja: str) -> str:
    conexion = connections[ALIAS]
    with conexion.cursor() as c:
        c.execute(f"SELECT * FROM {conexion.ops.quote_name(esquema.hoja(hoja).tabla)}")
        return json.dumps(c.fetchall(), default=str, ensure_ascii=False)


# --- 1. Lo retirado --------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("accion", RETIRADAS)
def test_las_retiradas_responden_validacion_sin_escribir(pedir, sesion, unidad, accion):
    _importadas_antes_del_retiro()
    antes = {h: _crudo(h) for h in ("GSA_IMPORTADAS", "NOTIFICACIONES", "AUDIT_LOG")}
    r = pedir(accion, DATOS_RETIRADAS[accion], token=sesion)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": registro.RETIRADAS[accion]}, r
    assert "se retiró" in r["error"] and "Pega el informe" in r["error"] and "No se guardó nada" in r["error"]
    assert {h: _crudo(h) for h in antes} == antes, f"{accion} escribió"


@con_bases
@pytest.mark.parametrize("accion", RETIRADAS)
def test_las_retiradas_sin_sesion_piden_sesion_como_diego(pedir, unidad, accion):
    """Como el `default` de api.gs: primero autorizar, después «acción desconocida»."""
    assert pedir(accion, DATOS_RETIRADAS[accion])["codigo"] == "NO_AUTORIZADO"


def test_las_retiradas_salen_de_las_familias_y_no_se_pueden_registrar():
    assert set(registro.RETIRADAS) == set(RETIRADAS)
    assert registro.FAMILIAS["2j"][1] == ("GET_GSA_DIA", "GSA_PEGAR")
    for accion in RETIRADAS:
        assert registro.familia_de(accion) is None and registro.buscar(accion) is None
        with pytest.raises(ValueError):
            registro.accion(accion)(lambda d, c, a: None)


@con_bases
def test_la_puerta_del_importador_ya_no_existe(client, unidad, settings):
    cuerpo = {"llave": "llave-gases-inventada", "informes": [{"archivoId": "a1", "texto": "pH 7.40"}]}
    assert client.post("/rce/gases", data=json.dumps(cuerpo), content_type="text/plain").status_code == 404
    assert client.get("/rce/gases").status_code == 404
    assert repo.leer("GSA_IMPORTADAS") == []
    assert not hasattr(settings, "RCE_GASES_LLAVE_HASH")


def test_el_importador_no_queda_en_el_codigo():
    import importlib.util

    from rce.logica import gases
    assert importlib.util.find_spec("rce.api.importador") is None
    for nombre in ("importar", "pendientes", "asignar", "descartar", "parsear", "episodio_por_rut"):
        assert not hasattr(gases, nombre), nombre


# --- 2. Endurecimientos de GSA_PEGAR ---------------------------------------------------------------------------------

@con_bases
def test_pegar_con_otro_paciente_se_rechaza_sin_escribir(pedir, sesion, unidad):
    r = pedir("GSA_PEGAR", {"idCama": "1", "patientId": "pid-inventado-otro", "valores": {"PH": 7.3}}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and "cambió de paciente" in r["error"]
    assert repo.leer("GSA_IMPORTADAS") == []
    r = pedir("GSA_PEGAR", {"idCama": "1", "patientId": "pid-inventado-1", "valores": {"PH": 7.3}}, token=sesion)
    assert r["ok"] is True and repo.leer("GSA_IMPORTADAS")[0]["PATIENT_ID"] == "pid-inventado-1"


@con_bases
@pytest.mark.parametrize("datos, trozo", [
    ({"fecha": "2026-02-30"}, "fecha"), ({"hora": "25:10"}, "hora"), ({"valores": {"PH": True}}, "PH"),
    ({"valores": {"PH": [7.3]}}, "PH"), ({"valores": {"PH": {"v": 7}}}, "PH"),
    ({"valores": {"PH": "7" * 41}}, "valores"), ({"idCama": {"a": 1}}, "idCama"), ({"patientId": 5}, "patientId"),
])
def test_pegar_rechaza_lo_imposible(pedir, sesion, unidad, datos, trozo):
    r = pedir("GSA_PEGAR", {"idCama": "1", "valores": {"PH": 7.3}, **datos}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and trozo in r["error"], r
    assert repo.leer("GSA_IMPORTADAS") == []


@con_bases
@pytest.mark.parametrize("pids", ["pid-inventado-1", {"a": 1}, [{"a": 1}], ["p"] * 201, [True]])
def test_gsa_dia_pids_tiene_que_ser_lista(pedir, sesion, unidad, pids):
    r = pedir("GET_GSA_DIA", {"fecha": "2026-12-10", "pids": pids}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r


# --- 3. Registro de accesos y lo importado antes ---------------------------------------------------------------------

@con_bases
def test_gsa_dia_deja_el_registro_de_accesos(pedir, sesion, unidad):
    assert pedir("GSA_PEGAR", {"idCama": "1", "valores": {"PH": 7.3}}, token=sesion)["ok"] is True
    r = pedir("GET_GSA_DIA", {"fecha": "2026-12-10"}, token=sesion)
    assert list(r["data"]) == ["pid-inventado-1"]
    filas = list(RegistroAcceso.objects.using(ALIAS).values_list("accion", "episodios"))
    assert filas == [("rce:GET_GSA_DIA", ["pid-inventado-1"])]


@con_bases
def test_gsa_dia_sigue_leyendo_lo_importado_antes_del_retiro(pedir, sesion, unidad):
    _importadas_antes_del_retiro()
    r = pedir("GET_GSA_DIA", {"fecha": "2026-12-10"}, token=sesion)
    assert r["ok"] is True and [g["ID_GSA"] for g in r["data"]["pid-inventado-1"]] == ["gsa_inventado_0"]
