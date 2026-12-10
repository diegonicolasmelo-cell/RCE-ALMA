"""Enrutamiento, llaves y transporte de /movil/exec (webapp.gs + mov_procesarPost/Get)."""
import hashlib
import json
import logging

from movil import puerta, registros
from movil.pruebas.conftest import LLAVE_APP, LLAVE_ESTACION, LLAVE_TENS, con_bases


@con_bases
def test_sin_base_clinica_no_atiende(client, llaves, settings, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(puerta, "settings", SimpleNamespace(DATABASES={"default": settings.DATABASES["default"]}))
    for r in (client.post("/movil/exec", data="{}", content_type="text/plain"), client.get("/movil/exec?token=x")):
        assert r.status_code == 200 and r.json() == {"ok": False, "error": "SIN_BASE_CLINICA"}


@con_bases
def test_post_sin_llave_valida_o_ilegible_es_puerta_cerrada(pedir):
    assert pedir({"accion": "login"}, token="otra-llave-inventada") == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({"accion": "login"}, token=None) == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({}, crudo="{roto") == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({}, crudo="[1,2]") == {"ok": False, "error": "PUERTA_CERRADA"}


@con_bases
def test_sin_variables_la_puerta_esta_cerrada(pedir, leer, settings):
    settings.MOVIL_LLAVE_HASH = ""
    settings.MOVIL_LLAVE_ESTACION_HASH = ""
    assert pedir({"accion": "login"}) == {"ok": False, "error": "PUERTA_CERRADA"}
    assert leer(token=LLAVE_APP) == {"ok": False, "error": "PUERTA_CERRADA"}


@con_bases
def test_registro_de_llaves_cerrado(pedir):
    assert pedir({"accion": "registrarLlaves", "huellaApp": "a" * 64}, token=None) == {"ok": False,
                                                                                       "error": "REGISTRO_CERRADO"}
    assert pedir({"accion": "registrarEstacion", "huella": "b" * 64}) == {"ok": False, "error": "REGISTRO_CERRADO"}


@con_bases
def test_accion_desconocida(pedir):
    assert pedir({"accion": "borrarTodo"}) == {"ok": False, "error": "ACCION_DESCONOCIDA"}
    assert pedir({}) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


@con_bases
def test_identidad_exige_llave_de_estacion_y_el_resto_la_de_app(pedir):
    assert pedir({"accion": "guardarReferencia", "referencias": []}) == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert pedir({"accion": "purgarReferencia", "episodioIds": []}) == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert pedir({"accion": "guardarReferencia", "referencias": []}, token=LLAVE_ESTACION) == {"ok": True,
                                                                                              "guardadas": 0}
    assert pedir({"accion": "login", "correo": "x"}, token=LLAVE_ESTACION) == {"ok": False, "error": "TOKEN_INVALIDO"}


@con_bases
def test_get_enrutamiento(leer):
    assert leer() == {"ok": False, "error": "PUERTA_CERRADA"}
    assert leer(token="", recurso="") == {"ok": False, "error": "PUERTA_CERRADA"}
    assert leer(token="mala-inventada") == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert leer(recurso="dotacion") == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert leer(token=LLAVE_APP, recurso="referencia") == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert leer(token=LLAVE_ESTACION, recurso="dotacion") == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert leer(token=LLAVE_ESTACION, recurso="referencia") == {"ok": True, "referencias": []}
    assert leer(token=LLAVE_APP, recurso="dotacion") == {"ok": True, "dotacion": []}


@con_bases
def test_la_llave_de_tens_no_abre_el_celular_ni_al_reves(pedir, client):
    assert pedir({"accion": "inventario"}, token=LLAVE_TENS) == {"ok": False, "error": "PUERTA_CERRADA"}
    r = client.post("/exec", data=json.dumps({"accion": "entrar", "llave": LLAVE_APP}), content_type="text/plain")
    assert r.json() == {"ok": False, "error": "LLAVE"}
    assert hashlib.sha256(LLAVE_TENS.encode()).hexdigest() != hashlib.sha256(LLAVE_APP.encode()).hexdigest()


@con_bases
def test_error_interno_sin_detalle_ni_datos_en_el_log(pedir, monkeypatch, caplog):
    def falla(cuerpo, ahora):
        raise ValueError("Paciente Inventado 99.990.001-K")

    monkeypatch.setattr(registros, "sincronizar", falla)
    with caplog.at_level(logging.ERROR, logger="movil"):
        assert pedir({"accion": "sincronizar"}) == {"ok": False, "error": "ERROR_INTERNO"}
    assert "ValueError" in caplog.text and "sincronizar" in caplog.text
    assert "Inventado" not in caplog.text and "99.990" not in caplog.text


@con_bases
def test_cors_y_metodos(client, llaves, settings):
    settings.KAPTUS_ORIGENES = ["https://app.inventado.test"]
    r = client.options("/movil/exec", HTTP_ORIGIN="https://app.inventado.test")
    assert r.status_code == 204
    assert r["Access-Control-Allow-Origin"] == "https://app.inventado.test"
    assert r["Access-Control-Allow-Methods"] == "GET, POST, OPTIONS"
    r = client.get("/movil/exec", HTTP_ORIGIN="https://app.inventado.test")
    assert r.status_code == 200 and r["Access-Control-Allow-Origin"] == "https://app.inventado.test"
    assert client.put("/movil/exec").status_code == 405


def test_diferencias_documentadas():
    assert len(puerta.DIFERENCIAS) >= 10
    assert all(isinstance(d, str) and d for d in puerta.DIFERENCIAS)
