import importlib
import sys

import pytest


@pytest.fixture
def settings_sin_secretos(monkeypatch):
    """Devuelve una función que importa los ajustes con DEBUG apagado y sin secretos."""
    for nombre in ("DEBUG", "SECRET_KEY", "KAPTUS_LLAVE_HASH", "KAPTUS_PIMIENTA"):
        monkeypatch.delenv(nombre, raising=False)

    def importar():
        sys.modules.pop("kaptus.settings", None)
        return importlib.import_module("kaptus.settings")

    yield importar
    monkeypatch.undo()
    sys.modules.pop("kaptus.settings", None)
