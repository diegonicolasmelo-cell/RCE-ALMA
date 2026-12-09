import os
import stat

import pytest
from django.core.exceptions import ImproperlyConfigured

from kaptus.entorno import cargar_env


def test_cargar_env_no_pisa_lo_existente(tmp_path, monkeypatch):
    monkeypatch.setenv("A", "ya")
    monkeypatch.delenv("B", raising=False)
    f = tmp_path / ".env"
    f.write_text("A=otro\nB=2\n# c\n\n")
    f.chmod(0o600)
    assert cargar_env(f) == {"B": "2"} and os.environ["A"] == "ya"
    assert os.environ["B"] == "2"
    monkeypatch.delenv("B")


def test_env_legible_por_otros_se_rechaza_sin_debug(tmp_path, settings):
    f = tmp_path / ".env"
    f.write_text("A=1\n")
    f.chmod(0o644)
    with pytest.raises(ImproperlyConfigured) as e:
        cargar_env(f, debug=False)
    assert "600" in str(e.value)


def test_env_permisivo_se_tolera_con_debug(tmp_path, monkeypatch):
    monkeypatch.delenv("Z_ENSAYO", raising=False)
    f = tmp_path / ".env"
    f.write_text("Z_ENSAYO=1\n")
    f.chmod(0o644)
    assert cargar_env(f, debug=True) == {"Z_ENSAYO": "1"}
    monkeypatch.delenv("Z_ENSAYO")


def test_env_ausente_se_tolera(tmp_path):
    assert cargar_env(tmp_path / "no-existe.env", debug=False) == {}


def test_debug_se_deduce_del_entorno_o_del_archivo(tmp_path, monkeypatch):
    monkeypatch.delenv("DEBUG", raising=False)
    f = tmp_path / ".env"
    f.write_text("DEBUG=true\n")
    f.chmod(0o644)
    try:
        assert cargar_env(f) == {"DEBUG": "true"}  # DEBUG del propio archivo
    finally:
        os.environ.pop("DEBUG", None)
    f.write_text("OTRA=1\n")
    f.chmod(0o644)
    with pytest.raises(ImproperlyConfigured):
        cargar_env(f)


def test_error_de_permisos_no_muestra_valores(tmp_path):
    f = tmp_path / ".env"
    f.write_text("SECRETO=valor-muy-secreto\n")
    f.chmod(0o640)
    with pytest.raises(ImproperlyConfigured) as e:
        cargar_env(f, debug=False)
    assert "valor-muy-secreto" not in str(e.value) and stat.filemode(0o640) not in str(e.value)


def test_sin_debug_cookies_seguras_y_hsts(settings_produccion):
    assert settings_produccion.SESSION_COOKIE_SECURE and settings_produccion.CSRF_COOKIE_SECURE
    assert settings_produccion.SESSION_COOKIE_HTTPONLY and settings_produccion.CSRF_COOKIE_HTTPONLY
    assert settings_produccion.SECURE_HSTS_SECONDS == 31536000
    assert settings_produccion.SECURE_HSTS_PRELOAD is False
    assert settings_produccion.SESSION_COOKIE_SAMESITE == "Strict"
    assert settings_produccion.CSRF_COOKIE_SAMESITE == "Strict"
    assert settings_produccion.SECURE_SSL_REDIRECT is True
    assert settings_produccion.X_FRAME_OPTIONS == "DENY"
    assert settings_produccion.SECURE_CONTENT_TYPE_NOSNIFF is True
    assert settings_produccion.SECURE_REFERRER_POLICY == "same-origin"
    assert "django.middleware.security.SecurityMiddleware" in settings_produccion.MIDDLEWARE


def test_con_debug_no_hay_redireccion_ni_hsts(settings):
    assert settings.SECURE_SSL_REDIRECT is False
    assert not settings.SECURE_SSL_REDIRECT and not settings.SECURE_HSTS_SECONDS


def test_cabecera_https_vacia_no_define_proxy(settings_produccion):
    assert settings_produccion.SECURE_PROXY_SSL_HEADER is None
    assert settings_produccion.KAPTUS_IP_CABECERA == ""


def test_cabecera_https_define_proxy(settings_produccion, monkeypatch):
    monkeypatch.setenv("KAPTUS_HTTPS_CABECERA", "HTTP_X_FORWARDED_PROTO=https")
    monkeypatch.setenv("KAPTUS_IP_CABECERA", "X-Forwarded-For")
    m = settings_produccion.recargar()
    assert m.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
    assert m.KAPTUS_IP_CABECERA == "X-Forwarded-For"


@pytest.mark.parametrize("malo", ["SOLONOMBRE", "=https", "NOMBRE=", " = "])
def test_cabecera_https_mal_formada(settings_produccion, monkeypatch, malo):
    monkeypatch.setenv("KAPTUS_HTTPS_CABECERA", malo)
    with pytest.raises(ImproperlyConfigured) as e:
        settings_produccion.recargar()
    assert "KAPTUS_HTTPS_CABECERA" in str(e.value)
