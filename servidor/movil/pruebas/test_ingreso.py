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


@con_bases
def test_sesion_exigida_obliga_a_firmar_como_la_sesion(pedir, dotacion, settings):
    """Revisión M1: con la sesión exigida, cada ítem de paraRce y cada registro llevan autor y es el de la sesión;
    las acciones con `correo` lo exigen igual al de la sesión; la `firma` del cliente se descarta. Nada se escribe
    si algo no calza."""
    from movil import enlace
    from rce.logica import repo
    _definir(pedir)
    settings.MOVIL_EXIGIR_SESION = True
    sesion = _login(pedir)["sesion"]
    item = {"id": "ctl-imp-0001", "tipo": "CONTROL", "cama": 3, "horaToma": "2026-12-10 11:50",
            "datos": {"KAP_FC": 80}}
    malos = [
        {"paraRce": [item]},                                           # ítem sin autor
        {"paraRce": [{**item, "autor": KINE2}]},                      # ítem de otro
        {"controles": [{"id": "c1"}]},                                # registro sin autor
        {"controles": [{"id": "c1", "rutAutor": KINE}, {"id": "c2", "rutAutor": KINE2}]},
    ]
    for lote in malos:
        assert pedir({"accion": "sincronizar", "sesion": sesion, **lote}) == {"ok": False, "error": "SESION_INVALIDA"}
    assert repo.leer("MOVIL_CONTROLES") == []
    for accion in ({"accion": "guardarHistoria", "cama": 3, "texto": "x"},
                   {"accion": "misCamas", "camas": [1]}, {"accion": "egresoRce", "cama": 3, "pid": "pid-inventado-1"}):
        assert pedir({**accion, "sesion": sesion}) == {"ok": False, "error": "SESION_INVALIDA"}, accion
    enviados = []
    monkey = enlace.reenviar_al_rce
    try:
        enlace.reenviar_al_rce = lambda para_rce, ahora: enviados.extend(para_rce) or {"estado": "apagado"}
        r = pedir({"accion": "sincronizar", "sesion": sesion, "paraRce": [{**item, "autor": KINE, "firma": "OTR"}]})
    finally:
        enlace.reenviar_al_rce = monkey
    assert r["ok"] is True and enviados and "firma" not in enviados[0]


@con_bases
def test_sin_sesion_exigida_la_firma_del_cliente_pasa_como_hoy(pedir, dotacion):
    from movil import enlace
    enviados = []
    monkey = enlace.reenviar_al_rce
    try:
        enlace.reenviar_al_rce = lambda para_rce, ahora: enviados.extend(para_rce) or {"estado": "apagado"}
        pedir({"accion": "sincronizar", "paraRce": [{"id": "x1", "firma": "OTR"}]})
    finally:
        enlace.reenviar_al_rce = monkey
    assert enviados[0]["firma"] == "OTR"


@con_bases
def test_quitar_a_alguien_de_la_dotacion_corta_su_sesion(pedir, dotacion, settings):
    """Revisión m2: la sesión vale mientras el correo siga en MOVIL_USUARIOS."""
    from rce.logica import repo
    _definir(pedir)
    settings.MOVIL_EXIGIR_SESION = True
    sesion = _login(pedir)["sesion"]
    assert pedir({"accion": "inventario", "sesion": sesion})["ok"] is True
    repo.borrar("MOVIL_USUARIOS", "correo", KINE)
    assert pedir({"accion": "inventario", "sesion": sesion}) == {"ok": False, "error": "SESION_INVALIDA"}


# --- Ingreso m1 (revisión del PR #64): el tiempo no delata qué correos existen -------------------------------------

def _contar_hash(monkeypatch):
    """Cuenta las verificaciones de hash (check_password) que hace `login`."""
    from movil import ingreso
    llamadas = []
    original = ingreso.check_password

    def contado(*a, **k):
        llamadas.append(1)
        return original(*a, **k)

    monkeypatch.setattr(ingreso, "check_password", contado)
    return llamadas


@con_bases
def test_correo_inexistente_calcula_un_hash_de_relleno(pedir, dotacion, monkeypatch):
    """Sin el relleno, un correo inexistente respondía sin calcular hash (más rápido) que uno existente con PIN errado.
    El texto y el código de cada respuesta no cambian (USUARIO_NO_ENCONTRADO, PIN_NO_DEFINIDO)."""
    assert _definir(pedir) == {"ok": True}
    llamadas = _contar_hash(monkeypatch)
    assert _login(pedir, pin="0000") == {"ok": False, "error": "PIN_INCORRECTO"}
    assert len(llamadas) == 1   # control: el correo existente con PIN errado calcula un hash
    assert _login(pedir, correo="nadie@inventado.test") == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert len(llamadas) == 2   # el inexistente también
    assert _login(pedir, correo=KINE2) == {"ok": False, "error": "PIN_NO_DEFINIDO"}
    assert len(llamadas) == 3   # y el que no tiene PIN
    assert not Sesion.objects.exists()


@con_bases
def test_correo_bloqueado_tambien_calcula_el_relleno_sin_cambiar_su_respuesta(pedir, dotacion, monkeypatch):
    assert _definir(pedir) == {"ok": True}
    for _ in range(5):
        _login(pedir, pin="0000")
    llamadas = _contar_hash(monkeypatch)
    # USUARIO_BLOQUEADO y su texto quedan iguales: el mensaje genérico es decisión de Manuel.
    assert _login(pedir) == {"ok": False, "error": "USUARIO_BLOQUEADO", "minutos": 15}
    assert len(llamadas) == 1
