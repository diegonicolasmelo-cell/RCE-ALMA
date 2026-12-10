"""Pulse retirado: /pulse/exec responde siempre PUERTA_CERRADA, sin leer el cuerpo ni tocar la base."""
import pytest
from django.http import HttpRequest

from pulse import vistas

CERRADA = {"ok": False, "error": "PUERTA_CERRADA"}


@pytest.mark.parametrize("metodo", ["get", "post", "put", "options", "delete"])
def test_toda_peticion_responde_puerta_cerrada(client, metodo):
    r = getattr(client, metodo)("/pulse/exec")
    assert r.status_code == 200 and r.json() == CERRADA


@pytest.mark.parametrize("cuerpo", [
    '{"token":"llave-pulse-inventada","accion":"login","usuario":"KUNO","pin":"1234"}',
    '{"accion":"lectura","sesion":"KUNO.inventada"}',
    '{"accion":"subirControles","controles":[{"id":"ctl-000001"}]}',
    "no es json", "",
])
def test_cualquier_cuerpo_responde_puerta_cerrada(client, cuerpo):
    r = client.post("/pulse/exec", data=cuerpo, content_type="text/plain;charset=utf-8")
    assert r.status_code == 200 and r.json() == CERRADA


def test_no_lee_el_cuerpo_ni_toca_la_base():
    """Sin la marca django_db, cualquier consulta a la base lanzaría: la vista no toca ninguna."""
    class SinCuerpo(HttpRequest):
        @property
        def body(self):
            raise AssertionError("no se lee el cuerpo")

    pedido = SinCuerpo()
    pedido.method = "POST"
    r = vistas.exec_(pedido)
    assert r.status_code == 200 and r.content == b'{"ok": false, "error": "PUERTA_CERRADA"}'


def test_sin_ajustes_de_pulse():
    from django.conf import settings
    assert not any(k.startswith("PULSE_") for k in dir(settings))
