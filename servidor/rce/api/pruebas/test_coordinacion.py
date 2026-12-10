"""Pruebas propias de la familia 2b (modo Coordinación) que la paridad no cubre: segundo factor, permiso y cuenta
activa, la sesión de coordinación apartada de la de persona, el registro de accesos y el candado. Todo inventado."""
from contextlib import contextmanager

import pytest
from django.contrib.auth import get_user_model
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from coordinacion.cuentas import permiso_administrar
from coordinacion.models import SesionRce
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import candado, repo
from rce.models import RegistroAcceso

CLAVE = "clave-inventada-coord"


@pytest.fixture
def cuenta(db):
    repo.insertar("KINESIOLOGOS", {"FIRMA": "MCC", "NOMBRE": "Coordinadora Inventada", "EMAIL": "mcc@inventado.test",
                                   "ACTIVO": True})
    u = get_user_model().objects.create_user(username="mcc@inventado.test", email="mcc@inventado.test", password=CLAVE)
    u.user_permissions.add(permiso_administrar())
    TOTPDevice.objects.create(user=u, name="principal", confirmed=True)
    return u


def codigo(u) -> str:
    d = TOTPDevice.objects.get(user=u)
    d.last_t = -1
    d.throttling_failure_count = 0   # django_otp frena 1 s tras un código errado
    d.save()
    return f"{TOTP(d.bin_key, d.step, d.t0, d.digits, d.drift).token():06d}"


@pytest.fixture
def entrar(pedir, sesion, cuenta):
    def _entrar(clave=CLAVE, cod=None):
        return pedir("COORD_ENTRAR", {"usuario": "MCC@inventado.test ", "clave": clave,
                                      "codigo": codigo(cuenta) if cod is None else cod}, token=sesion)
    return _entrar


@con_bases
def test_sin_segundo_factor_no_entra_y_se_audita(entrar, cuenta):
    assert entrar(cod="000000")["error"] == "Usuario o clave incorrectos."
    fila = repo.leer("AUDIT_LOG")[-1]
    assert (fila["ACCION"], fila["RESUMEN"]) == ("COORD_INTENTO_FALLIDO", "código del segundo factor incorrecto")
    r = entrar()
    assert r["ok"] and r["data"]["firma"] == "MCC" and len(r["data"]["token"]) == 64


@con_bases
def test_sin_permiso_o_inactiva_no_entra_ni_audita(entrar, cuenta):
    cuenta.user_permissions.clear()
    assert entrar()["error"] == "Usuario o clave incorrectos."
    cuenta.user_permissions.add(permiso_administrar())
    cuenta.is_active = False
    cuenta.save()
    assert entrar()["error"] == "Usuario o clave incorrectos."
    assert repo.leer("AUDIT_LOG") == []


@con_bases
def test_solo_la_huella_del_token_y_la_sesion_cae_con_la_cuenta(entrar, pedir, sesion, cuenta):
    token = entrar()["data"]["token"]
    assert not SesionRce.objects.filter(huella=token).exists() and SesionRce.objects.count() == 1
    assert pedir("COORD_ESTADO", {"token": token}, token=sesion)["data"]["viva"] is True
    cuenta.is_active = False
    cuenta.save()
    assert pedir("COORD_ESTADO", {"token": token}, token=sesion)["data"]["viva"] is False


@con_bases
def test_token_de_coordinacion_no_es_sesion_de_persona(entrar, pedir):
    token = entrar()["data"]["token"]
    assert pedir("WHOAMI", token=token)["codigo"] == "NO_AUTORIZADO"


@con_bases
def test_cambiar_clave_pide_las_reglas_de_django(entrar, pedir, sesion):
    token = entrar()["data"]["token"]
    r = pedir("COORD_CAMBIAR_CLAVE", {"token": token, "actual": CLAVE, "nueva": "12345678"}, token=sesion)
    assert r["codigo"] == "VALIDACION"


@con_bases
def test_restablecer_cierra_las_sesiones_del_otro(entrar, pedir, sesion, cuenta):
    otra = get_user_model().objects.create_user(username="dmv@inventado.test", email="dmv@inventado.test", password="x" * 12)
    otra.user_permissions.add(permiso_administrar())
    repo.insertar("KINESIOLOGOS", {"FIRMA": "DMV", "EMAIL": "dmv@inventado.test", "ACTIVO": True})
    SesionRce.objects.create(usuario=otra, huella="f" * 64, firma="DMV", vence=AHORA.replace(year=2027))
    token = entrar()["data"]["token"]
    r = pedir("COORD_RESTABLECER", {"token": token, "usuario": "dmv@inventado.test"}, token=sesion)
    assert r["ok"] and r["data"]["firma"] == "DMV"
    assert not SesionRce.objects.filter(usuario=otra).exists()


@con_bases
def test_ficha_y_supervisiones_dejan_registro_de_acceso(entrar, pedir, sesion):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3",
                                   "NOMBRE": "Paciente Inventado", "RUT": "11.111.111-1"})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "ev-1", "ID_CAMA": "3", "PATIENT_ID": "pid-inventado-3",
                                     "HORA": "2026-12-09 10:00", "CODIGO": "SUPERVISION_SUCCION", "FIRMA": "MCC"})
    token = entrar()["data"]["token"]
    assert pedir("COORD_FICHA", {"token": token, "idCama": "3"}, token=sesion)["ok"]
    assert pedir("COORD_SUPERVISIONES", {"mes": "2026-12"}, token=sesion)["data"]["items"][0]["rut"] == "11.111.111-1"
    assert pedir("COORD_FICHA", {"token": "malo", "idCama": "3"}, token=sesion)["ok"] is False
    filas = list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))
    assert filas == [(KINE, "rce:COORD_FICHA", ["pid-inventado-3"]), (KINE, "rce:COORD_SUPERVISIONES", ["pid-inventado-3"])]


@con_bases
def test_corregir_con_el_candado_ocupado_no_escribe(entrar, pedir, sesion, monkeypatch):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3", "EDAD": 70})
    token = entrar()["data"]["token"]

    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    r = pedir("COORD_CORREGIR", {"token": token, "idCama": "3", "cambios": {"EDAD": "71"}}, token=sesion)
    assert r["codigo"] == "LOCK_TIMEOUT"
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["EDAD"] == 70
