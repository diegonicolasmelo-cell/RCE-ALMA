"""login, definirPin, bloqueo, límite por origen y sesión (exigida o no)."""
import re
from datetime import timedelta

from movil.models import Credencial, Sesion
from movil.pruebas.conftest import AHORA, KINE, KINE2, LLAVE_APP, LLAVE_ESTACION, auditoria, con_bases


def _definir(pedir, correo=KINE, nuevo="1234", actual=None, **kw):
    cuerpo = {"accion": "definirPin", "correo": correo, "pinNuevo": nuevo}
    if actual is not None:
        cuerpo["pinActual"] = actual
    return pedir(cuerpo, **kw)


def _login(pedir, correo=KINE, pin="1234", **kw):
    return pedir({"accion": "login", "correo": correo, "pin": pin}, **kw)


@con_bases
def test_login_usuario_no_encontrado_y_pin_no_definido(pedir, dotacion):
    assert _login(pedir, correo="nadie@inventado.test") == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert _login(pedir, correo="") == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert _login(pedir) == {"ok": False, "error": "PIN_NO_DEFINIDO"}


@con_bases
def test_primer_pin_login_y_auditoria(pedir, dotacion):
    assert _definir(pedir) == {"ok": True}
    assert "1234" not in Credencial.objects.get(correo=KINE).pin_hash
    r = _login(pedir, correo=" KINE.UNO@inventado.test ")
    assert r["ok"] is True and r["correo"] == KINE
    assert re.fullmatch(r"[0-9a-f]{64}", r["sesion"])
    assert r["vence"] == "2026-12-11T00:00:00.000Z"  # 21:00 de Santiago: el corte del turno Día
    assert Sesion.objects.get().huella != r["sesion"]
    assert _login(pedir, pin="9999") == {"ok": False, "error": "PIN_INCORRECTO"}
    assert auditoria() == [(KINE, "pin_definido", ""), (KINE, "login", ""), (KINE, "login_fallido", "")]


@con_bases
def test_correo_legado_por_rut(pedir, dotacion):
    assert pedir({"accion": "definirPin", "rut": KINE2, "pinNuevo": "4321"}) == {"ok": True}
    assert pedir({"accion": "login", "rut": KINE2, "pin": 4321})["ok"] is True  # el PIN numérico se lee como texto


@con_bases
def test_bloqueo_al_quinto_fallo_seguido(pedir, dotacion):
    _definir(pedir)
    for _ in range(4):
        assert _login(pedir, pin="0000") == {"ok": False, "error": "PIN_INCORRECTO"}
    assert _login(pedir, pin="0000") == {"ok": False, "error": "USUARIO_BLOQUEADO", "minutos": 15}
    assert _login(pedir) == {"ok": False, "error": "USUARIO_BLOQUEADO", "minutos": 15}
    assert _login(pedir, ahora=AHORA + timedelta(minutes=10)) == {"ok": False, "error": "USUARIO_BLOQUEADO",
                                                                  "minutos": 5}
    assert _definir(pedir, nuevo="5555", actual="1234", ahora=AHORA + timedelta(minutes=10))["error"] == \
        "USUARIO_BLOQUEADO"
    assert _login(pedir, ahora=AHORA + timedelta(minutes=15))["ok"] is True
    assert Credencial.objects.get(correo=KINE).fallos == 0


@con_bases
def test_un_acierto_reinicia_los_fallos(pedir, dotacion):
    _definir(pedir)
    for _ in range(4):
        _login(pedir, pin="0000")
    assert _login(pedir)["ok"] is True
    assert _login(pedir, pin="0000") == {"ok": False, "error": "PIN_INCORRECTO"}


@con_bases
def test_definir_pin_reglas(pedir, dotacion):
    assert _definir(pedir, nuevo="123") == {"ok": False, "error": "PIN_DEMASIADO_CORTO"}
    assert _definir(pedir, nuevo="") == {"ok": False, "error": "PIN_DEMASIADO_CORTO"}
    assert _definir(pedir, correo="nadie@inventado.test") == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert _definir(pedir) == {"ok": True}
    assert _definir(pedir, nuevo="5678") == {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    assert _definir(pedir, nuevo="5678", actual="0000") == {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    assert Credencial.objects.get(correo=KINE).fallos == 2  # un PIN actual errado cuenta como fallo
    sesion = _login(pedir)["sesion"]
    assert Sesion.objects.count() == 1
    assert _definir(pedir, nuevo="5678", actual="1234") == {"ok": True}
    assert Sesion.objects.count() == 0, sesion  # el PIN nuevo cierra las sesiones de ese correo
    assert _login(pedir, pin="5678")["ok"] is True


@con_bases
def test_limite_de_fallos_por_origen(pedir, dotacion, settings):
    settings.KAPTUS_LIMITE_FALLOS_ORIGEN = (3, timedelta(minutes=15))
    _definir(pedir)
    _login(pedir, pin="0000")
    _login(pedir, correo="nadie@inventado.test")
    _login(pedir, correo=KINE2)  # PIN_NO_DEFINIDO no cuenta
    assert _login(pedir, pin="0000") == {"ok": False, "error": "PIN_INCORRECTO"}
    assert _login(pedir) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert _definir(pedir, correo=KINE2) == {"ok": False, "error": "OCUPADO_REINTENTAR"}


@con_bases
def test_sin_exigir_sesion_se_comporta_como_hoy(pedir, leer, dotacion):
    assert pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": KINE}]})["ok"] is True
    assert leer(token=LLAVE_APP, recurso="dotacion")["ok"] is True


@con_bases
def test_sesion_exigida(pedir, leer, dotacion, settings):
    _definir(pedir)
    settings.MOVIL_EXIGIR_SESION = True
    sesion = _login(pedir)["sesion"]  # login y definirPin no la exigen
    sincronizar = {"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": KINE}]}
    assert pedir(sincronizar) == {"ok": False, "error": "SESION_INVALIDA"}
    assert pedir({**sincronizar, "sesion": "f" * 64}) == {"ok": False, "error": "SESION_INVALIDA"}
    assert pedir({**sincronizar, "sesion": sesion})["ok"] is True
    ajeno = {"accion": "sincronizar", "sesion": sesion, "paraRce": [{"id": "x1", "autor": KINE2}]}
    assert pedir(ajeno) == {"ok": False, "error": "SESION_INVALIDA"}
    assert pedir({"accion": "ingresoRce", "correo": KINE2, "sesion": sesion}) == {"ok": False,
                                                                                  "error": "SESION_INVALIDA"}
    assert pedir({"accion": "inventario", "sesion": sesion})["ok"] is True
    assert leer(token=LLAVE_APP, recurso="dotacion") == {"ok": False, "error": "SESION_INVALIDA"}
    assert leer(token=LLAVE_APP, recurso="dotacion", sesion=sesion)["ok"] is True
    assert leer(token=LLAVE_ESTACION, recurso="referencia")["ok"] is True  # la estación no la exige
    assert pedir({**sincronizar, "sesion": sesion}, ahora=AHORA + timedelta(hours=9)) == {
        "ok": False, "error": "SESION_INVALIDA"}  # venció a las 21:00
