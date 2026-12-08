import pytest
from django.core.exceptions import ImproperlyConfigured


def test_salud_responde_ok(client):
    r = client.get("/salud")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_sin_secretos_y_sin_debug_no_arranca(settings_sin_secretos):
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    assert "SECRET_KEY" in str(e.value) or "KAPTUS_PIMIENTA" in str(e.value)


def test_pimienta_vacia_sin_debug_nombra_la_variable(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "ensayo")
    monkeypatch.setenv("KAPTUS_LLAVE_HASH", "ensayo")
    monkeypatch.setenv("KAPTUS_PIMIENTA", "")
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    assert "KAPTUS_PIMIENTA" in str(e.value)
