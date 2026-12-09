"""Fixtures compartidas con las pruebas de `tens` (la llave de ensayo y los ajustes de producción)."""
from tens.pruebas.conftest import llave, persona_activa, settings_produccion  # noqa: F401

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

CLAVE_COORD = "clave-de-prueba-larga-1"  # contraseña de prueba, no real
CORREO_COORD = "coordinadora@e.test"


def _crear_usuario(correo, permiso=True, con_totp=True):
    u = get_user_model().objects.create_user(username=correo, email=correo, password=CLAVE_COORD)
    if permiso:
        u.user_permissions.add(Permission.objects.get(content_type__app_label="tens", codename="administrar"))
    d = TOTPDevice.objects.create(user=u, name="principal", confirmed=True) if con_totp else None
    return u, d


def _entrar_completo(client, correo, d):
    """Contraseña y segundo factor, por la pantalla real."""
    r = client.post("/coordinacion/entrar", {"correo": correo, "contrasena": CLAVE_COORD})
    assert r.status_code == 302, r.status_code
    codigo = f"{totp(d.bin_key, d.step, d.t0, d.digits, d.drift):06d}"
    r = client.post("/coordinacion/segundo-factor", {"codigo": codigo})
    assert r.status_code == 302 and r["Location"] == "/coordinacion/", r.status_code
    return client


@pytest.fixture
def cliente_coord(db):
    """Cliente con sesión de coordinación completa (contraseña + TOTP). Su correo es CORREO_COORD."""
    u, d = _crear_usuario(CORREO_COORD)
    return _entrar_completo(Client(), CORREO_COORD, d)


@pytest.fixture
def cliente_coord_csrf_estricto(db):
    u, d = _crear_usuario(CORREO_COORD)
    c = Client(enforce_csrf_checks=True)
    # El inicio de sesión exige CSRF; se hace con un cliente normal y se pasa la sesión.
    normal = _entrar_completo(Client(), CORREO_COORD, d)
    c.cookies = normal.cookies
    return c


@pytest.fixture
def usuario_sin_otp(db):
    """Cuenta con permiso y TOTP configurado pero que solo puso la contraseña (sin segundo factor verificado)."""
    u, d = _crear_usuario("sinotp@e.test")
    c = Client()
    r = c.post("/coordinacion/entrar", {"correo": "sinotp@e.test", "contrasena": CLAVE_COORD})
    assert r.status_code == 302
    return c
