"""Común a todas las pruebas. Los ids inventados («ctl-aut-0001», «ep-a#1») no tienen la forma de los que genera la app, que
son los únicos que la bitácora copia: aquí se admiten además. La regla de verdad, con `@pytest.mark.solo_ids_de_la_app`."""
import re

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "solo_ids_de_la_app: sin admitir los ids inventados de las pruebas")


@pytest.fixture(autouse=True)
def _ids_inventados(request, monkeypatch):
    if request.node.get_closest_marker("solo_ids_de_la_app"):
        return
    from rce.logica import autoria
    if hasattr(autoria, "_FORMAS_DE_ID"):
        inventado = re.compile(r"[A-Za-z]{1,10}([_-][A-Za-z0-9]{1,14}){0,7}(#[0-9]{1,5})?")
        monkeypatch.setattr(autoria, "_FORMAS_DE_ID", (*autoria._FORMAS_DE_ID, inventado))
        monkeypatch.setattr(autoria, "_PID", inventado)
