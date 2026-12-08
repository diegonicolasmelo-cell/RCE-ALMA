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


def test_sqlite_con_ruta_absoluta_conserva_la_barra(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:////var/kaptus/db.sqlite3")
    m = settings_sin_secretos()
    assert str(m.DATABASES["default"]["NAME"]) == "/var/kaptus/db.sqlite3"


def test_sqlite_con_ruta_relativa(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///datos/db.sqlite3")
    m = settings_sin_secretos()
    assert str(m.DATABASES["default"]["NAME"]) == "datos/db.sqlite3"


def test_sin_allowed_hosts_y_sin_debug_no_arranca(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "ensayo")
    monkeypatch.setenv("KAPTUS_LLAVE_HASH", "ensayo")
    monkeypatch.setenv("KAPTUS_PIMIENTA", "ensayo")
    monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    assert "ALLOWED_HOSTS" in str(e.value)
