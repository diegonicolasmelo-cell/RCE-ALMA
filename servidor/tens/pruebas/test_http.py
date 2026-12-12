import json
import logging

import pytest

from tens.pruebas.fabrica import AHORA


def _post(client, cuerpo, ruta="/exec", **extra):
    texto = cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)
    return client.post(ruta, data=texto, content_type="text/plain;charset=utf-8", **extra)


@pytest.mark.parametrize("cuerpo", ["no soy json", "[1,2]", "null", '"texto"', "5", "true", ""])
def test_cuerpo_roto_es_formato_con_200(client, cuerpo):  # Foco 3
    r = client.post("/exec", data=cuerpo, content_type="text/plain;charset=utf-8")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "FORMATO"}


def test_cuerpo_de_mas_de_5_mb_es_formato(client):  # Foco 3
    cuerpo = '{"llave": "' + "a" * 5_000_001 + '"}'
    r = client.post("/", data=cuerpo, content_type="text/plain")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "FORMATO"}


def test_cuerpo_justo_bajo_el_tope_llega_a_la_llave(client, llave, db):
    cuerpo = '{"llave": "' + "a" * 4_000_000 + '"}'
    r = client.post("/", data=cuerpo, content_type="text/plain")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "LLAVE"}


def test_error_interno_no_filtra_detalle(client, llave, db, monkeypatch, caplog):  # Foco 3
    from tens.servicio import sincronizar

    def falla(cuerpo, ahora):
        raise RuntimeError("secreto")

    monkeypatch.setattr(sincronizar, "sincronizar", falla)
    with caplog.at_level(logging.ERROR, logger="tens"):
        r = _post(client, {"llave": llave, "accion": "sincronizar", "sesion": "x", "registros": []})
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "INTERNO"}
    assert b"secreto" not in r.content and b"Traceback" not in r.content
    assert "secreto" in caplog.text  # la traza sí queda en el log del servidor


def test_llave_equivocada_accion_inexistente_y_sesion_inventada(client, llave, db):
    """Los 3 pasos de scripts/tens-probar-servicio.cjs."""
    r = _post(client, {"llave": "no-es-la-llave", "accion": "sincronizar", "sesion": "x", "registros": [], "desde": None})
    assert r.json() == {"ok": False, "error": "LLAVE"}
    r = _post(client, {"llave": llave, "accion": "no-existe"})
    assert r.json() == {"ok": False, "error": "ACCION"}
    r = _post(client, {"llave": llave, "accion": "sincronizar", "sesion": "sesion-inventada", "registros": [], "desde": None})
    assert r.json() == {"ok": False, "error": "SESION"}


def test_sin_llave_o_con_accion_que_no_es_texto(client, llave, db):
    assert _post(client, {"accion": "entrar"}).json() == {"ok": False, "error": "LLAVE"}
    assert _post(client, {"llave": llave, "accion": ["entrar"]}).json() == {"ok": False, "error": "ACCION"}


def test_la_raiz_y_exec_son_la_misma_vista(client, llave, db):
    for ruta in ("/", "/exec"):
        assert _post(client, {"llave": llave}, ruta=ruta).json() == {"ok": False, "error": "ACCION"}


def test_post_sin_token_csrf_funciona(llave, db):
    from django.test import Client

    c = Client(enforce_csrf_checks=True)
    assert _post(c, {"llave": llave, "accion": "x"}).json() == {"ok": False, "error": "ACCION"}


def test_get_a_la_raiz_no_es_un_post(client):
    assert client.get("/exec").status_code == 405


def test_origen_no_permitido_no_recibe_cabecera(client, settings):
    settings.KAPTUS_ORIGENES = ["https://tens.ejemplo.cl"]
    r = _post(client, "x", HTTP_ORIGIN="https://malo.cl")
    assert "Access-Control-Allow-Origin" not in r.headers
    r = _post(client, "x", HTTP_ORIGIN="https://tens.ejemplo.cl")
    assert r.headers["Access-Control-Allow-Origin"] == "https://tens.ejemplo.cl"


def test_lista_vacia_de_origenes_no_da_cabecera(client, settings):
    settings.KAPTUS_ORIGENES = []
    r = _post(client, "x", HTTP_ORIGIN="https://tens.ejemplo.cl")
    assert "Access-Control-Allow-Origin" not in r.headers


def test_mismo_origen_fuera_de_la_lista_se_atiende_igual(client, llave, db, settings):
    """La app servida en https://kaptus.kaironda.com/app/ pide a su propio origen: el servidor no rechaza por Origin,
    solo omite la cabecera CORS (el navegador no la exige en mismo origen). No hace falta tocar KAPTUS_ORIGENES."""
    settings.KAPTUS_ORIGENES = ["https://tens.ejemplo.cl"]
    cuerpo = {"llave": llave, "accion": "no-existe"}
    sin_origen = _post(client, cuerpo)
    mismo = _post(client, cuerpo, HTTP_ORIGIN="https://kaptus.kaironda.com")
    assert mismo.status_code == sin_origen.status_code == 200
    assert mismo.json() == sin_origen.json() == {"ok": False, "error": "ACCION"}
    assert "Access-Control-Allow-Origin" not in mismo.headers


def test_comodin_devuelve_asterisco(client, settings):
    settings.KAPTUS_ORIGENES = ["*"]
    r = _post(client, "x", HTTP_ORIGIN="https://cualquiera.cl")
    assert r.headers["Access-Control-Allow-Origin"] == "*"


def test_options_responde_204_con_los_permisos(client, settings):
    settings.KAPTUS_ORIGENES = ["https://tens.ejemplo.cl"]
    r = client.options("/exec", HTTP_ORIGIN="https://tens.ejemplo.cl")
    assert r.status_code == 204 and r.content == b""
    assert r.headers["Access-Control-Allow-Origin"] == "https://tens.ejemplo.cl"
    assert "POST" in r.headers["Access-Control-Allow-Methods"]
    assert "Content-Type" in r.headers["Access-Control-Allow-Headers"]
    r = client.options("/exec", HTTP_ORIGIN="https://malo.cl")
    assert r.status_code == 204 and "Access-Control-Allow-Origin" not in r.headers


def test_base_ocupada_responde_ocupado_reintentar(client, llave, db, monkeypatch):
    from django.db import OperationalError

    from tens.servicio import acceso

    monkeypatch.setattr(acceso, "candado", lambda: (_ for _ in ()).throw(OperationalError("database is locked")))
    r = _post(client, {"llave": llave, "accion": "salir", "sesion": "x"})
    assert r.json() == {"ok": False, "error": "OCUPADO_REINTENTAR"}


def test_flujo_completo_por_http(client, llave, persona_activa, censo_de_seis, registro, monkeypatch):
    from tens import reloj

    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    persona_activa("tens1@ensayo.cl")
    r = _post(client, {"llave": llave, "accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "1234"}).json()
    assert r["ok"] is True
    sesion = r["sesion"]
    reg = registro()
    r = _post(client, {"llave": llave, "accion": "sincronizar", "sesion": sesion, "registros": [reg], "desde": ""}).json()
    assert r["ok"] is True and r["aceptados"] == [reg["id"]] and r["rechazados"] == []
    assert _post(client, {"llave": llave, "accion": "salir", "sesion": sesion}).json() == {"ok": True}
    r = _post(client, {"llave": llave, "accion": "sincronizar", "sesion": sesion, "registros": [], "desde": ""}).json()
    assert r == {"ok": False, "error": "SESION"}


@pytest.mark.parametrize("cuerpo", ["[" * 200_000 + "]" * 200_000, '{"a":' * 100_000])
def test_json_muy_anidado_es_formato_con_200(client, cuerpo):  # Foco 3
    r = client.post("/exec", data=cuerpo, content_type="text/plain")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "FORMATO"}


def test_excepcion_al_leer_el_cuerpo_es_interno(client, monkeypatch):
    from tens import vistas

    def rompe(request):
        raise RuntimeError("secreto")

    monkeypatch.setattr(vistas, "_leer_cuerpo", rompe)
    r = client.post("/exec", data="{}", content_type="text/plain")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "INTERNO"}
    assert b"secreto" not in r.content


def test_tope_se_mide_en_unidades_utf16(client, llave, db):
    envoltura = 11 + 2  # '{"llave": "' + '"}'
    # Justo 5 000 000 unidades (los emojis valen 2): pasa a la llave.
    relleno = "😀" * 2_499_993 + "a"
    r = client.post("/", data='{"llave": "' + relleno + '"}', content_type="text/plain")
    assert 11 + 2 * 2_499_993 + 1 + 2 == 5_000_000
    assert r.json() == {"ok": False, "error": "LLAVE"}
    # Una unidad más: FORMATO, aunque en caracteres Python quede muy por debajo de 5 000 000.
    r = client.post("/", data='{"llave": "' + relleno + 'a"}', content_type="text/plain")
    assert r.json() == {"ok": False, "error": "FORMATO"}
