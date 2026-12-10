"""Ajustes de la puerta del celular: producción sin las variables nuevas no cambia; con llave exige pimienta."""
import pytest
from django.core.exceptions import ImproperlyConfigured

from tens.pruebas.conftest import settings_produccion  # noqa: F401 — fixture


def test_produccion_sin_variables_de_movil_arranca_cerrada(settings_produccion, monkeypatch):  # noqa: F811
    for nombre in ("MOVIL_LLAVE_HASH", "MOVIL_LLAVE_ESTACION_HASH", "MOVIL_PIMIENTA", "MOVIL_EXIGIR_SESION"):
        monkeypatch.delenv(nombre, raising=False)
    modulo = settings_produccion.recargar()
    assert modulo.MOVIL_LLAVE_HASH == "" and modulo.MOVIL_PIMIENTA == "" and modulo.MOVIL_EXIGIR_SESION is False
    assert "rce" not in modulo.DATABASES  # sin DATABASE_RCE_URL: /movil/exec responde SIN_BASE_CLINICA


def test_con_llave_exige_pimienta(settings_produccion, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MOVIL_LLAVE_HASH", "a" * 64)
    monkeypatch.delenv("MOVIL_PIMIENTA", raising=False)
    with pytest.raises(ImproperlyConfigured):
        settings_produccion.recargar()
    monkeypatch.setenv("MOVIL_PIMIENTA", "pimienta-inventada")
    monkeypatch.setenv("MOVIL_EXIGIR_SESION", "1")
    modulo = settings_produccion.recargar()
    assert modulo.MOVIL_LLAVE_HASH == "a" * 64 and modulo.MOVIL_EXIGIR_SESION is True
