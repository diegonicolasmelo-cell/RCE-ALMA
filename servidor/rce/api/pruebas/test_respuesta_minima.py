"""La API del RCE no deja respuestas en caché y no manda a la pantalla columnas de la cama que la pantalla no lee
(AUTOR_EMAIL, TIMELINE_JSON). Todo inventado."""
import json

import pytest

from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import camas, repo

CORREO_INVENTADO = "autor@inventado.example"
HITOS = [{"ID_HITO": "HITO-INV-1", "TIPO": "ingreso", "TEXTO": "Ingreso (inventado)", "AUTOR": "KU1",
          "AUTOR_EMAIL": CORREO_INVENTADO}]
HITOS_PANTALLA = [{k: x for k, x in h.items() if k != "AUTOR_EMAIL"} for h in HITOS]


@pytest.fixture
def unidad(db):
    for i in range(1, 3):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1", "NOMBRE": "Paciente Inventado Uno",
        "FECHA_INGRESO": "2026-12-01", "AUTOR_EMAIL": CORREO_INVENTADO, "TIMELINE_JSON": json.dumps(HITOS)})


def _sin_columnas_del_servidor(cama):
    assert not set(camas.SOLO_SERVIDOR) & set(cama), cama.keys()
    assert CORREO_INVENTADO not in json.dumps(cama)


@con_bases
def test_todas_las_camas_sin_correo_ni_timeline_en_texto(pedir, sesion, unidad):
    r = pedir("GET_TODAS_CAMAS", token=sesion)
    assert r["ok"]
    for c in r["data"]:
        _sin_columnas_del_servidor(c)
    uno = next(c for c in r["data"] if c["ID_CAMA"] == "1")
    assert uno["TIMELINE"] == HITOS_PANTALLA                   # la línea de tiempo sigue llegando, ya leída
    assert uno["NOMBRE"] == "Paciente Inventado Uno"  # lo que la pantalla muestra no se toca


@con_bases
def test_una_cama_sin_correo_ni_timeline_en_texto(pedir, sesion, unidad):
    r = pedir("GET_CAMA", {"idCama": "1"}, token=sesion)
    assert r["ok"]
    _sin_columnas_del_servidor(r["data"])
    assert r["data"]["TIMELINE"] == HITOS_PANTALLA


@con_bases
def test_arranque_sin_correo_ni_timeline_en_texto(pedir, sesion, unidad):
    r = pedir("GET_BOOT", {"fecha": "2026-12-10"}, token=sesion)
    assert r["ok"]
    assert r["data"]["camas"]
    for c in r["data"]["camas"]:
        _sin_columnas_del_servidor(c)
    assert next(c for c in r["data"]["camas"] if c["ID_CAMA"] == "1")["TIMELINE"] == HITOS_PANTALLA


@con_bases
def test_la_base_conserva_las_columnas(pedir, sesion, unidad):
    pedir("GET_TODAS_CAMAS", token=sesion)
    fila = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    assert fila["AUTOR_EMAIL"] == CORREO_INVENTADO
    assert json.loads(fila["TIMELINE_JSON"]) == HITOS


@con_bases
def test_toda_respuesta_de_la_api_lleva_no_store(client, pedir, sesion, unidad):
    r = client.post("/rce/api", data=json.dumps({"accion": "GET_TODAS_CAMAS", "datos": {}, "token": sesion}),
                    content_type="text/plain;charset=utf-8")
    assert "no-store" in r["Cache-Control"]
    assert "no-store" in client.get("/rce/api")["Cache-Control"]                      # 405
    assert "no-store" in client.post("/rce/api", data="no es json",
                                     content_type="text/plain")["Cache-Control"]      # rechazo


# --- El correo de quien escribió no sale en ninguna respuesta (sin_correo_de_autor) -------------------------------------

PID = "pid-inventado-1"


@pytest.fixture
def con_historia(unidad):
    repo.insertar("TIMELINE", {"ID_HITO": "HITO-INV-2", "ID_CAMA": "1", "PATIENT_ID": PID, "FECHA": "2026-12-01",
                               "TIPO": "ingreso", "TEXTO": "Ingreso (inventado)", "AUTOR": "KU1",
                               "AUTOR_EMAIL": CORREO_INVENTADO, "TIMESTAMP": "2026-12-01 10:00:00"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "EVO-INV-1", "ID_CAMA": "1", "PATIENT_ID": PID,
                                  "FECHA": "2026-12-01", "TURNO": "Dia", "TURNO_KEY": "2026-12-01_D",
                                  "AUTOR_EMAIL": CORREO_INVENTADO, "TEXTO_EVOLUCION": "Evolución inventada"})
    repo.insertar("PROCEDIMIENTOS", {"ID_EVOLUCION": "EVO-INV-1", "ID_CAMA": "1", "PATIENT_ID": PID,
                                     "AUTOR_EMAIL": CORREO_INVENTADO})


def _sin_correo(respuesta):
    assert respuesta["ok"], respuesta
    texto = json.dumps(respuesta, ensure_ascii=False)
    assert CORREO_INVENTADO not in texto
    assert '"AUTOR_EMAIL"' not in texto


@con_bases
@pytest.mark.parametrize("accion,datos", [
    ("GET_TIMELINE", {"idCama": "1"}),
    ("GET_PROCEDIMIENTOS", {"idEvolucion": "EVO-INV-1"}),
    ("GET_HISTORIAL_PACIENTE", {"idCama": "1", "patientId": PID}),
    ("GET_HISTORIAL_UNIDAD", {}),
    ("GET_BOOT", {"fecha": "2026-12-01"}),
])
def test_ninguna_lectura_manda_el_correo_del_autor(pedir, sesion, con_historia, accion, datos):
    _sin_correo(pedir(accion, datos, token=sesion))


@con_bases
def test_lo_demas_de_la_historia_sigue_llegando(pedir, sesion, con_historia):
    hp = pedir("GET_HISTORIAL_PACIENTE", {"idCama": "1", "patientId": PID}, token=sesion)["data"]
    assert [h["AUTOR"] for h in hp["hitos"]] == ["KU1"]
    assert [e["TEXTO_EVOLUCION"] for e in hp["evoluciones"]] == ["Evolución inventada"]
    hu = pedir("GET_HISTORIAL_UNIDAD", token=sesion)["data"]
    filas = hu["porPid"][PID]["evoluciones"]
    assert len(filas) == 1 and len(filas[0]) == len(hu["evoCols"])          # columnas y valores siguen alineados
    evo = dict(zip(hu["evoCols"], filas[0]))
    assert evo["TEXTO_EVOLUCION"] == "Evolución inventada" and evo["ID_EVOLUCION"] == "EVO-INV-1"


@con_bases
def test_la_base_conserva_el_correo_del_autor(pedir, sesion, con_historia):
    pedir("GET_HISTORIAL_UNIDAD", token=sesion)
    assert repo.buscar("TIMELINE", "ID_HITO", "HITO-INV-2")["AUTOR_EMAIL"] == CORREO_INVENTADO
    assert repo.buscar("EVOLUCIONES", "ID_EVOLUCION", "EVO-INV-1")["AUTOR_EMAIL"] == CORREO_INVENTADO


def test_el_correo_propio_de_la_sesion_no_se_toca():
    from rce.api.vistas import sin_correo_de_autor
    r = {"ok": True, "data": {"yo": {"email": "yo@inventado.example", "firma": "KU1"}}}
    assert sin_correo_de_autor(r) == r
