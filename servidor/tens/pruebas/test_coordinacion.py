"""Coordinación (tensCodigoActivacion, tensDesbloquear, tensDesactivar) y reloj de ensayo."""
import hashlib
import re
from datetime import datetime, timedelta, timezone

import pytest

from tens import reloj
from tens.models import Auditoria, Persona, Sesion
from tens.pruebas.fabrica import AHORA
from tens.servicio import acceso, coordinacion

PIN = "1234"


def test_codigo_es_de_un_uso_y_8_hex_mayusculas(dotacion, pedir):
    codigo = coordinacion.codigo_activacion(" TENS1@ensayo.cl ", AHORA)
    assert re.fullmatch(r"[0-9A-F]{8}", codigo)
    p = Persona.objects.get(correo="tens1@ensayo.cl")
    assert p.codigo_huella and codigo not in p.codigo_huella and codigo.lower() not in p.codigo_huella
    assert len(p.codigo_huella) == 64
    assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": PIN})["ok"] is True
    assert Persona.objects.get(correo="tens1@ensayo.cl").codigo_huella == ""
    assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": PIN}) == \
        {"ok": False, "error": "CODIGO"}
    a = Auditoria.objects.get(accion="codigo_emitido")
    assert (a.quien, a.detalle, a.en) == ("coordinacion", "tens1@ensayo.cl", AHORA)
    assert codigo not in "".join(Auditoria.objects.values_list("detalle", flat=True))


def test_un_codigo_nuevo_reemplaza_al_anterior(dotacion, pedir):
    viejo = coordinacion.codigo_activacion("tens1@ensayo.cl", AHORA)
    nuevo = coordinacion.codigo_activacion("tens1@ensayo.cl", AHORA)
    if viejo != nuevo:
        assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": viejo, "pin": PIN})["error"] == "CODIGO"
    assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": nuevo, "pin": PIN})["ok"] is True


def test_codigo_para_desconocida_o_desactivada_es_none(dotacion):
    assert coordinacion.codigo_activacion("nadie@ensayo.cl", AHORA) is None
    assert coordinacion.codigo_activacion("", AHORA) is None
    coordinacion.desactivar("tens2@ensayo.cl", AHORA)
    assert coordinacion.codigo_activacion("tens2@ensayo.cl", AHORA) is None
    assert not Auditoria.objects.filter(accion="codigo_emitido").exists()


def test_desbloquear_pone_fallos_en_cero(dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl")
    for _ in range(5):
        pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "0000"})
    p = Persona.objects.get(correo="tens1@ensayo.cl")
    assert (p.bloqueada, p.fallos) == (True, 5)
    assert coordinacion.desbloquear("TENS1@ensayo.cl", AHORA) is True
    p.refresh_from_db()
    assert (p.bloqueada, p.fallos) == (False, 0)
    a = Auditoria.objects.get(accion="desbloquear")
    assert (a.quien, a.detalle) == ("coordinacion", "tens1@ensayo.cl")
    assert coordinacion.desbloquear("nadie@ensayo.cl", AHORA) is False


def test_desactivar_cierra_sesiones_y_no_borra_a_la_persona(dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl")
    s = pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN})["sesion"]
    assert coordinacion.desactivar("tens1@ensayo.cl", AHORA) is True
    assert Persona.objects.get(correo="tens1@ensayo.cl").estado == "DESACTIVADA"
    assert acceso.sesion_vigente(s, AHORA) is None
    assert Sesion.objects.filter(persona__correo="tens1@ensayo.cl", cerrada=None).count() == 0
    assert Sesion.objects.get(huella=hashlib.sha256(s.encode()).hexdigest()).cerrada == AHORA
    a = Auditoria.objects.get(accion="desactivar")
    assert (a.quien, a.detalle) == ("coordinacion", "tens1@ensayo.cl")
    assert coordinacion.desactivar("nadie@ensayo.cl", AHORA) is False


def test_cerrar_sesiones_no_toca_las_ya_cerradas(dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl")
    s = pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN}, AHORA)["sesion"]
    pedir({"accion": "salir", "sesion": s}, AHORA)
    coordinacion.desactivar("tens1@ensayo.cl", AHORA + timedelta(hours=1))
    assert Sesion.objects.get(huella=hashlib.sha256(s.encode()).hexdigest()).cerrada == AHORA


# ---------------------------------------------------------------------------
# Reloj
# ---------------------------------------------------------------------------

@pytest.fixture
def reloj_limpio():
    yield
    reloj.fijar(None)


def test_reloj_es_utc_truncado_a_milisegundos(reloj_limpio):
    t = reloj.ahora()
    assert t.tzinfo is not None and t.utcoffset() == timedelta(0)
    assert t.microsecond % 1000 == 0
    assert abs(t - datetime.now(timezone.utc)) < timedelta(seconds=2)


def test_reloj_fijado_sigue_corriendo_y_se_suelta(reloj_limpio):
    assert reloj.fijar("2026-12-10T12:00:00.000Z") is True
    t = reloj.ahora()
    assert timedelta(0) <= t - datetime(2026, 12, 10, 12, tzinfo=timezone.utc) < timedelta(seconds=2)
    assert reloj.fijar("no es fecha") is False  # se ignora, como el servidor de ensayo
    assert reloj.ahora() - datetime(2026, 12, 10, 12, tzinfo=timezone.utc) < timedelta(seconds=2)
    reloj.fijar(None)
    assert abs(reloj.ahora() - datetime.now(timezone.utc)) < timedelta(seconds=2)
