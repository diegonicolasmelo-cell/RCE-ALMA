"""Entrar a Coordinación confirmando en el teléfono (Manuel, 17-dic-2026; SOLO con huella o Face ID desde el 18-dic):
COORD_SOLICITAR y COORD_SOLICITUD en la pantalla, coordPendiente, coordOpcionesHuella, coordAprobar y coordRechazar en el
celular. Firmas ES256 reales de `autenticador.Telefono`. Con la huella del servidor apagada la puerta no existe. Todo
inventado."""
import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice

from coordinacion.cuentas import permiso_administrar
from coordinacion.models import IntentosCoordRce, SolicitudTelefono
from movil import ingreso, puerta
from movil.pruebas.autenticador import ORIGEN, Telefono
from movil.pruebas.conftest import LLAVE_APP, llaves  # noqa: F401 — fixture
from movil.pruebas.test_huella import activar, crear_clave
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir  # noqa: F401 — fixture
from rce.logica import coordinacion as coord
from rce.logica import coordinacion_telefono as tel
from rce.logica import repo

CLAVE = "clave-inventada-1"
OTRA = "kine.dos@inventado.test"
IP = "203.0.113.9"
VENCIDA = {"ok": False, "error": "SOLICITUD_VENCIDA"}
NO_RECONOCIDA = {"ok": False, "error": "HUELLA_NO_RECONOCIDA"}
SIN_HUELLA = {"ok": False, "error": "SIN_HUELLA"}
SIN_TELEFONO = {"ok": False, "error": tel.SIN_TELEFONO, "codigo": "NO_AUTORIZADO"}


@pytest.fixture
def encendida(settings, llaves):  # noqa: F811
    settings.MOVIL_PRIMER_PIN = "temporal"
    with override_settings(MOVIL_SIN_LLAVE=True, MOVIL_HUELLA=True, MOVIL_HUELLA_ORIGEN=ORIGEN):
        yield


def cel(accion, ahora=AHORA, **cuerpo):
    return puerta.procesar_post({"accion": accion, "token": LLAVE_APP, **cuerpo}, ahora, origen=IP)


@pytest.fixture
def unidad(db, encendida):
    """KINE tiene cuenta de Coordinación (firma KU1, TOTP confirmado), su clave del celular y la huella activada en su
    teléfono; OTRA es de la unidad, sin cuenta, con su propia huella. Las sesiones se abren al final: definir la clave
    cierra las del correo."""
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KU1", "NOMBRE": "Kine Uno Inventada", "EMAIL": KINE, "ACTIVO": True})
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KD2", "NOMBRE": "Kine Dos Inventada", "EMAIL": OTRA, "ACTIVO": True})
    for correo in (KINE, OTRA):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": "Persona Inventada", "rol": "KINE_CLINICO"})
        crear_clave(correo)
    cuenta = get_user_model().objects.create_user(username=KINE, email=KINE, password="clave-coord-inventada")
    cuenta.user_permissions.add(permiso_administrar())
    TOTPDevice.objects.create(user=cuenta, name="principal", confirmed=True)
    telefono, de_otra = Telefono(), Telefono()
    assert activar(telefono, correo=KINE)["ok"] and activar(de_otra, correo=OTRA)["ok"]
    return {"cuenta": cuenta, "telefono": telefono, "de_otra": de_otra, "pc": ingreso.abrir_sesion(KINE, AHORA)[0],
            "cel": ingreso.abrir_sesion(KINE, AHORA)[0]}


def solicitar(pedir, token, ahora=AHORA):  # noqa: F811
    return pedir("COORD_SOLICITAR", {}, token=token, ahora=ahora)


def consultar(pedir, token, secreto, ahora=AHORA):  # noqa: F811
    r = pedir("COORD_SOLICITUD", {"solicitud": secreto}, token=token, ahora=ahora)
    assert r["ok"], r
    return r["data"]


def pedir_ok(pedir, u, ahora=AHORA):  # noqa: F811
    r = solicitar(pedir, u["pc"], ahora)
    assert r["ok"], r
    return r["data"]


def confirmar(u, numero, ahora=AHORA, telefono=None):
    """Lo que hace la app: mira la pendiente, pide el desafío y firma con la llave del teléfono."""
    s, t = u["cel"], telefono or u["telefono"]
    p = cel("coordPendiente", ahora=ahora, sesion=s)
    assert p["ok"] and p["solicitud"], p
    sol = p["solicitud"]
    o = cel("coordOpcionesHuella", ahora=ahora, sesion=s, id=sol["id"])
    assert o["ok"], o
    return cel("coordAprobar", ahora=ahora, sesion=s, id=sol["id"], numero=numero, flujo=o["flujo"],
               respuesta=t.firmar(o["opciones"]))


def otro_numero(numero):
    return f"{(int(numero) - 9) % 90 + 10:02d}"


# --- Flujo feliz -------------------------------------------------------------------------------------------------------

@con_bases
def test_flujo_feliz_con_huella_y_un_solo_uso(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    assert set(d) == {"solicitud", "numero", "segundos"} and d["segundos"] == 120
    assert re.fullmatch(r"[0-9a-f]{64}", d["solicitud"]) and re.fullmatch(r"[1-9][0-9]", d["numero"])
    assert consultar(pedir, unidad["pc"], d["solicitud"]) == {"estado": "pendiente", "segundos": 120}
    sol = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    assert len(sol["numeros"]) == 3 == len(set(sol["numeros"])) and d["numero"] in sol["numeros"]
    assert sol["llaves"] == [unidad["telefono"].credencial]
    o = cel("coordOpcionesHuella", sesion=unidad["cel"], id=sol["id"])
    assert o["opciones"]["allowCredentials"] == [{"type": "public-key", "id": unidad["telefono"].credencial}]
    assert cel("coordAprobar", sesion=unidad["cel"], id=sol["id"], numero=d["numero"], flujo=o["flujo"],
               respuesta=unidad["telefono"].firmar(o["opciones"])) == {"ok": True}
    r = consultar(pedir, unidad["pc"], d["solicitud"], ahora=AHORA + timedelta(seconds=4))
    assert r["estado"] == "aprobada" and r["firma"] == "KU1" and re.fullmatch(r"[0-9a-f]{64}", r["token"])
    assert r["minutos"] == coord.MINUTOS_SESION and r["debeCambiarClave"] is False
    assert pedir("COORD_ESTADO", {"token": r["token"]}, token=unidad["pc"])["data"]["viva"] is True
    assert consultar(pedir, unidad["pc"], d["solicitud"], ahora=AHORA + timedelta(seconds=6)) == {"estado": "vencida"}
    fila = repo.leer("AUDIT_LOG")[-1]
    assert (fila["ACCION"], fila["FIRMA"], fila["USUARIO_EMAIL"]) == ("COORD_ENTRADA", "KU1", KINE)
    assert fila["RESUMEN"] == "entró al modo coordinación confirmando en el teléfono (huella)"
    assert not SolicitudTelefono.objects.filter(huella=d["solicitud"]).exists()
    assert SolicitudTelefono.objects.get().huella == coord._huella(d["solicitud"])


# --- Solo huella (revisión B1) -----------------------------------------------------------------------------------------

@con_bases
def test_sesion_del_celular_sin_llave_no_aprueba_con_pin(pedir, unidad):  # noqa: F811
    """El ataque de la revisión: huella encendida, alguien con el correo y la clave abre otra sesión del celular (sin llave)
    y manda el PIN, sin declarar ninguna llave. No hay camino por PIN: sin firma no aprueba."""
    d = pedir_ok(pedir, unidad)
    otra_sesion = ingreso.abrir_sesion(KINE, AHORA)[0]
    sol = cel("coordPendiente", sesion=otra_sesion)["solicitud"]
    for extra in ({"pin": CLAVE}, {"pin": CLAVE, "credencial": None}, {"pin": CLAVE, "flujo": "f" * 64, "respuesta": {}}):
        assert cel("coordAprobar", sesion=otra_sesion, id=sol["id"], numero=d["numero"], **extra) == NO_RECONOCIDA
    assert consultar(pedir, unidad["pc"], d["solicitud"]) == {"estado": "pendiente", "segundos": 120}


@con_bases
def test_llave_de_otra_persona_no_aprueba(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    assert confirmar(unidad, d["numero"], telefono=unidad["de_otra"]) == NO_RECONOCIDA
    assert consultar(pedir, unidad["pc"], d["solicitud"])["estado"] == "pendiente"


@con_bases
def test_persona_sin_llave_ve_que_debe_entrar_con_clave(pedir, unidad):  # noqa: F811
    from movil.models import LlaveHuella
    LlaveHuella.objects.filter(correo=KINE).delete()
    d = pedir_ok(pedir, unidad)   # la pantalla no sabe si hay llave: responde igual
    assert cel("coordPendiente", sesion=unidad["cel"]) == {"ok": True, "solicitud": None, "aviso": "SIN_HUELLA"}
    sol_id = SolicitudTelefono.objects.get().pk
    assert cel("coordOpcionesHuella", sesion=unidad["cel"], id=sol_id) == SIN_HUELLA
    assert cel("coordAprobar", sesion=unidad["cel"], id=sol_id, numero=d["numero"], pin=CLAVE) == SIN_HUELLA
    assert consultar(pedir, unidad["pc"], d["solicitud"], ahora=AHORA + timedelta(seconds=120)) == {"estado": "vencida"}


@con_bases
def test_huella_apagada_no_hay_puerta(pedir, unidad, settings):  # noqa: F811
    """Sin MOVIL_HUELLA pedir responde SIN_TELEFONO sin crear nada, igual con cuenta (KINE) o sin ella (OTRA)."""
    settings.MOVIL_HUELLA = False
    assert solicitar(pedir, unidad["pc"]) == SIN_TELEFONO
    assert solicitar(pedir, ingreso.abrir_sesion(OTRA, AHORA)[0]) == SIN_TELEFONO
    assert SolicitudTelefono.objects.count() == 0
    # Una que quedó pedida antes de apagarla tampoco se aprueba.
    settings.MOVIL_HUELLA = True
    d = pedir_ok(pedir, unidad)
    sol = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    settings.MOVIL_HUELLA = False
    assert cel("coordAprobar", token=LLAVE_APP, sesion=unidad["cel"], id=sol["id"], numero=d["numero"], pin=CLAVE)["ok"] is False
    assert SolicitudTelefono.objects.get(pk=sol["id"]).estado == "pendiente"


@con_bases
def test_huella_de_otra_solicitud_no_sirve(pedir, unidad):  # noqa: F811
    t = unidad["telefono"]
    pedir_ok(pedir, unidad)
    vieja = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    o = cel("coordOpcionesHuella", sesion=unidad["cel"], id=vieja["id"])
    d = pedir_ok(pedir, unidad)   # una nueva anula la anterior
    nueva = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    r = cel("coordAprobar", sesion=unidad["cel"], id=nueva["id"], numero=d["numero"], flujo=o["flujo"],
            respuesta=t.firmar(o["opciones"]))
    assert r == NO_RECONOCIDA
    assert consultar(pedir, unidad["pc"], d["solicitud"])["estado"] == "pendiente"


# --- Cuenta: mismas condiciones que COORD_ENTRAR (revisión I1) ---------------------------------------------------------

@con_bases
def test_cuenta_sin_totp_confirmado_no_entra(pedir, unidad):  # noqa: F811
    TOTPDevice.objects.filter(user=unidad["cuenta"]).update(confirmed=False)
    d = pedir_ok(pedir, unidad)   # misma respuesta
    assert cel("coordPendiente", sesion=unidad["cel"]) == {"ok": True, "solicitud": None}
    assert consultar(pedir, unidad["pc"], d["solicitud"]) == {"estado": "pendiente", "segundos": 120}
    assert consultar(pedir, unidad["pc"], d["solicitud"], ahora=AHORA + timedelta(seconds=120)) == {"estado": "vencida"}


@con_bases
def test_cuenta_que_pierde_el_totp_tras_aprobar_no_retira(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    assert confirmar(unidad, d["numero"]) == {"ok": True}
    TOTPDevice.objects.filter(user=unidad["cuenta"]).delete()
    assert consultar(pedir, unidad["pc"], d["solicitud"]) == {"estado": "vencida"}


# --- Rechazos, fallos y topes ------------------------------------------------------------------------------------------

@con_bases
def test_numero_equivocado_rechaza_y_cuenta_el_fallo(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    assert confirmar(unidad, otro_numero(d["numero"])) == {"ok": False, "error": "NUMERO_EQUIVOCADO"}
    assert consultar(pedir, unidad["pc"], d["solicitud"]) == {"estado": "rechazada"}
    fila = repo.leer("AUDIT_LOG")[-1]
    assert (fila["ACCION"], fila["RESUMEN"]) == ("COORD_INTENTO_FALLIDO", "número equivocado al confirmar en el teléfono")
    assert d["numero"] not in fila["RESUMEN"]
    assert IntentosCoordRce.objects.count() == 2   # persona + cuenta, como COORD_ENTRAR
    assert cel("coordPendiente", sesion=unidad["cel"])["solicitud"] is None


@con_bases
def test_no_fui_yo_rechaza_y_cuenta_el_fallo(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    sol = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    assert cel("coordRechazar", sesion=unidad["cel"], id=sol["id"]) == {"ok": True}
    assert consultar(pedir, unidad["pc"], d["solicitud"]) == {"estado": "rechazada"}
    assert repo.leer("AUDIT_LOG")[-1]["RESUMEN"] == "«No fui yo» en el teléfono"
    assert cel("coordRechazar", sesion=unidad["cel"], id=sol["id"]) == VENCIDA


@con_bases
def test_espera_vigente_bloquea_solicitar(pedir, unidad):  # noqa: F811
    for _ in range(coord.MAX_INTENTOS):
        d = pedir_ok(pedir, unidad)
        assert confirmar(unidad, otro_numero(d["numero"]))["error"] == "NUMERO_EQUIVOCADO"
    assert repo.leer("AUDIT_LOG")[-1]["ACCION"] == "COORD_BLOQUEO"
    antes = SolicitudTelefono.objects.count()
    r = solicitar(pedir, unidad["pc"])
    assert r == {"ok": False, "error": "Demasiados intentos. Vuelve a probar en 15 minutos.", "codigo": "NO_AUTORIZADO"}
    assert SolicitudTelefono.objects.count() == antes
    assert coord.espera_restante(KINE, KINE, AHORA) == 15
    assert solicitar(pedir, unidad["pc"], ahora=AHORA + timedelta(minutes=16))["ok"] is True


@con_bases
@pytest.mark.parametrize("quien", [KINE, OTRA])
def test_tope_de_solicitudes_por_persona(pedir, unidad, quien):  # noqa: F811
    """Revisión I2: a lo más 5 pedidas en 15 minutos, se respondan o venzan sin respuesta; con cuenta o sin ella."""
    pc = unidad["pc"] if quien == KINE else ingreso.abrir_sesion(OTRA, AHORA)[0]
    for i in range(tel.MAX_PEDIDOS):
        assert solicitar(pedir, pc, ahora=AHORA + timedelta(minutes=i))["ok"] is True   # cada una vence sin respuesta
    r = solicitar(pedir, pc, ahora=AHORA + timedelta(minutes=5))
    assert r == {"ok": False, "error": "Demasiados intentos. Vuelve a probar en 10 minutos.", "codigo": "NO_AUTORIZADO"}
    assert SolicitudTelefono.objects.filter(persona=quien).count() == tel.MAX_PEDIDOS
    assert solicitar(pedir, pc, ahora=AHORA + timedelta(minutes=15, seconds=1))["ok"] is True


@con_bases
def test_vencida_a_los_120_segundos(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    sol = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    tarde = AHORA + timedelta(seconds=120)
    assert consultar(pedir, unidad["pc"], d["solicitud"], ahora=tarde) == {"estado": "vencida"}
    assert cel("coordPendiente", ahora=tarde, sesion=unidad["cel"])["solicitud"] is None
    assert cel("coordAprobar", ahora=tarde, sesion=unidad["cel"], id=sol["id"], numero=d["numero"]) == VENCIDA
    assert cel("coordRechazar", ahora=tarde, sesion=unidad["cel"], id=sol["id"]) == VENCIDA
    assert SolicitudTelefono.objects.get().estado == "pendiente" and IntentosCoordRce.objects.count() == 0


@con_bases
def test_aprobada_y_no_retirada_vence_igual(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    assert confirmar(unidad, d["numero"]) == {"ok": True}
    assert consultar(pedir, unidad["pc"], d["solicitud"], ahora=AHORA + timedelta(seconds=121)) == {"estado": "vencida"}


# --- Personas ----------------------------------------------------------------------------------------------------------

@con_bases
def test_otra_persona_no_puede_consultar_ni_retirar(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    otra_pc = ingreso.abrir_sesion(OTRA, AHORA)[0]
    assert consultar(pedir, otra_pc, d["solicitud"]) == {"estado": "vencida"}
    assert confirmar(unidad, d["numero"]) == {"ok": True}
    assert consultar(pedir, otra_pc, d["solicitud"]) == {"estado": "vencida"}
    assert SolicitudTelefono.objects.get().estado == "aprobada"
    assert consultar(pedir, unidad["pc"], d["solicitud"])["estado"] == "aprobada"


@con_bases
def test_telefono_de_otro_correo_no_ve_ni_aprueba_ni_rechaza(pedir, unidad):  # noqa: F811
    d = pedir_ok(pedir, unidad)
    sol = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    otro = ingreso.abrir_sesion(OTRA, AHORA)[0]
    assert cel("coordPendiente", sesion=otro) == {"ok": True, "solicitud": None}
    o = cel("coordOpcionesHuella", sesion=otro, id=sol["id"])
    assert o == VENCIDA
    assert cel("coordAprobar", sesion=otro, id=sol["id"], numero=d["numero"]) == VENCIDA
    assert cel("coordAprobar", sesion=otro, id=sol["id"], numero=otro_numero(d["numero"])) == VENCIDA
    assert cel("coordRechazar", sesion=otro, id=sol["id"]) == VENCIDA
    assert SolicitudTelefono.objects.get().estado == "pendiente" and IntentosCoordRce.objects.count() == 0
    assert consultar(pedir, unidad["pc"], d["solicitud"])["estado"] == "pendiente"


@con_bases
def test_sin_sesion_del_celular_nada(pedir, unidad):  # noqa: F811
    pedir_ok(pedir, unidad)
    sol_id = SolicitudTelefono.objects.get().pk
    for accion in ("coordPendiente", "coordOpcionesHuella", "coordAprobar", "coordRechazar"):
        assert cel(accion, id=sol_id) == {"ok": False, "error": "SESION_INVALIDA"}
        assert cel(accion, id=sol_id, sesion="f" * 64) == {"ok": False, "error": "SESION_INVALIDA"}
    assert SolicitudTelefono.objects.get().estado == "pendiente"


@con_bases
def test_cuenta_inexistente_responde_igual(pedir, unidad):  # noqa: F811
    con = pedir_ok(pedir, unidad)
    otra_pc = ingreso.abrir_sesion(OTRA, AHORA)[0]   # OTRA no tiene cuenta de Coordinación (sí huella)
    r = solicitar(pedir, otra_pc)
    assert r["ok"] and set(r["data"]) == set(con) and r["data"]["segundos"] == 120
    assert re.fullmatch(r"[0-9a-f]{64}", r["data"]["solicitud"]) and re.fullmatch(r"[1-9][0-9]", r["data"]["numero"])
    assert consultar(pedir, otra_pc, r["data"]["solicitud"]) == {"estado": "pendiente", "segundos": 120}
    assert cel("coordPendiente", sesion=ingreso.abrir_sesion(OTRA, AHORA)[0]) == {"ok": True, "solicitud": None}
    assert consultar(pedir, otra_pc, r["data"]["solicitud"], ahora=AHORA + timedelta(seconds=120)) == {"estado": "vencida"}
    unidad["cuenta"].user_permissions.clear()   # la cuenta que pierde el permiso no aprueba
    assert confirmar(unidad, con["numero"]) == VENCIDA


@con_bases
def test_solicitud_nueva_anula_la_anterior(pedir, unidad):  # noqa: F811
    primera = pedir_ok(pedir, unidad)
    vieja = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    segunda = pedir_ok(pedir, unidad)
    assert consultar(pedir, unidad["pc"], primera["solicitud"]) == {"estado": "vencida"}
    nueva = cel("coordPendiente", sesion=unidad["cel"])["solicitud"]
    assert nueva["id"] != vieja["id"]
    assert cel("coordAprobar", sesion=unidad["cel"], id=vieja["id"], numero=primera["numero"]) == VENCIDA
    assert confirmar(unidad, segunda["numero"]) == {"ok": True}
    assert consultar(pedir, unidad["pc"], segunda["solicitud"])["estado"] == "aprobada"
    assert consultar(pedir, unidad["pc"], primera["solicitud"]) == {"estado": "vencida"}


@con_bases
def test_entrar_con_clave_sigue_igual(pedir, unidad):  # noqa: F811
    """La entrada de siempre (clave + TOTP) queda como respaldo: con un código errado no entra, con el mismo mensaje."""
    r = pedir("COORD_ENTRAR", {"usuario": KINE, "clave": "clave-coord-inventada", "codigo": "000000"}, token=unidad["pc"])
    assert r == {"ok": False, "error": coord.INCORRECTO, "codigo": "NO_AUTORIZADO"}
