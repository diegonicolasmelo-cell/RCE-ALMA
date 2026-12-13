"""Primer PIN con PIN temporal de coordinación (revisión G2, decisión tomada sin preguntar). Con
MOVIL_PRIMER_PIN=temporal (el valor por defecto), una cuenta sin PIN solo define el primero con un PIN temporal
vigente que emite `manage.py movil_pin_temporal <correo>`. Con `libre`, como hoy. Datos inventados."""
import io
import re
from datetime import timedelta

import pytest
from django.core.management import CommandError, call_command

from movil.models import Credencial
from movil.pruebas.conftest import AHORA, KINE, KINE2, auditoria, con_bases


@pytest.fixture
def temporal(settings, llaves):
    settings.MOVIL_PRIMER_PIN = "temporal"


def _emitir(correo=KINE, ahora=AHORA, monkeypatch=None):
    from tens import reloj
    if monkeypatch:
        monkeypatch.setattr(reloj, "ahora", lambda: ahora)
    salida = io.StringIO()
    call_command("movil_pin_temporal", correo, stdout=salida)
    return salida.getvalue().strip()


def _definir(pedir, actual=None, correo=KINE, nuevo="2468", **kw):
    cuerpo = {"accion": "definirPin", "correo": correo, "pinNuevo": nuevo}
    if actual is not None:
        cuerpo["pinActual"] = actual
    return pedir(cuerpo, **kw)


def test_el_valor_por_defecto_es_temporal():
    from kaptus import settings as ajustes
    assert ajustes.MOVIL_PRIMER_PIN == "temporal"


@con_bases
def test_sin_temporal_no_se_puede_definir_el_primer_pin(pedir, dotacion, temporal):
    assert _definir(pedir) == {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    assert _definir(pedir, actual="123456") == {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    assert not Credencial.objects.filter(correo=KINE).exclude(pin_hash="").exists()


@con_bases
def test_con_temporal_vigente_se_define_y_luego_entra(pedir, dotacion, temporal, monkeypatch):
    pin = _emitir(monkeypatch=monkeypatch)
    assert re.fullmatch(r"[0-9]{8}", pin)
    cred = Credencial.objects.get(correo=KINE)
    assert pin not in cred.pin_hash and cred.temporal is True
    # El temporal no sirve para entrar.
    assert pedir({"accion": "login", "correo": KINE, "pin": pin}) == {"ok": False, "error": "PIN_NO_DEFINIDO"}
    assert _definir(pedir, actual=pin) == {"ok": True}
    assert Credencial.objects.get(correo=KINE).temporal is False
    assert pedir({"accion": "login", "correo": KINE, "pin": "2468"})["ok"] is True
    # La auditoría no lleva el PIN.
    assert auditoria()[0] == (KINE, "pin_temporal", "")
    assert not any(pin in "".join(a) for a in auditoria())


@con_bases
def test_temporal_vencido_no_sirve(pedir, dotacion, temporal, monkeypatch):
    pin = _emitir(monkeypatch=monkeypatch, ahora=AHORA - timedelta(hours=25))
    assert _definir(pedir, actual=pin) == {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}


@con_bases
def test_fallos_contra_el_temporal_bloquean(pedir, dotacion, temporal, monkeypatch):
    pin = _emitir(monkeypatch=monkeypatch)
    for _ in range(4):
        assert _definir(pedir, actual="000000") == {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    assert _definir(pedir, actual="000000")["error"] == "USUARIO_BLOQUEADO"
    assert _definir(pedir, actual=pin)["error"] == "USUARIO_BLOQUEADO"


@con_bases
def test_libre_es_como_hoy(pedir, dotacion):
    assert _definir(pedir, correo=KINE2) == {"ok": True}


@con_bases
def test_comando_rechaza_correo_fuera_de_la_dotacion(dotacion):
    with pytest.raises(CommandError):
        _emitir(correo="nadie@inventado.test")
