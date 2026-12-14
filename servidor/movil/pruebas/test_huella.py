"""Ingreso con huella o Face ID verificado por el servidor (`movil/huella.py`, MOVIL_HUELLA). Firmas ES256 reales hechas por
`autenticador.Telefono`. Todo inventado."""
import json
import logging
import os
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest
from django.db import OperationalError, connection
from django.test.utils import CaptureQueriesContext

from movil import huella, ingreso, pases, puerta
from movil.models import CodigoCorreo, Credencial, DesafioHuella, LlaveHuella, Pase, Sesion
from movil.pruebas.autenticador import BE, BS, ORIGEN, RP, UP, UV, Telefono
from movil.pruebas.conftest import AHORA, KINE, KINE2, auditoria, con_bases
from movil.pruebas.test_clave_cambiada_al_entrar import _en_hilo, _pase_que_falla, con_candados, con_hilos
from rce.api.pruebas.test_bitacora_junto_al_cambio import bitacora_rota
from rce.logica import repo, repuesto
from tens.models import Intento

CLAVE, NUEVA = "clave-inventada-1", "clave-inventada-2"
COORD = "coord@inventado.test"
ACCIONES = ("opcionesRegistroHuella", "registrarHuella", "opcionesIngresoHuella", "ingresarHuella", "listarHuellas",
            "quitarHuella")
NO_RECONOCIDA = {"ok": False, "error": "HUELLA_NO_RECONOCIDA"}
OCUPADO = {"ok": False, "error": "OCUPADO_REINTENTAR"}
IP = "203.0.113.7"


def llamar(accion, ahora=AHORA, origen=IP, **cuerpo):
    return puerta.procesar_post({"accion": accion, **cuerpo}, ahora, origen=origen)


def crear_clave(correo, clave=CLAVE, ahora=AHORA):
    temporal = ingreso.emitir_pin_temporal(correo, ahora)
    assert ingreso.definir_pin({"correo": correo, "pinActual": temporal, "pinNuevo": clave}, ahora) == {"ok": True}


def entrar(correo=KINE, clave=CLAVE, ahora=AHORA):
    r = llamar("login", correo=correo, pin=clave, ahora=ahora)
    assert r["ok"], r
    return r


def activar(telefono, correo=KINE, sesion=None, ahora=AHORA, equipo="iPhone"):
    sesion = sesion or entrar(correo, ahora=ahora)["sesion"]
    o = llamar("opcionesRegistroHuella", sesion=sesion, pin=CLAVE, ahora=ahora)
    assert o["ok"], o
    r = llamar("registrarHuella", sesion=sesion, flujo=o["flujo"], respuesta=telefono.crear(o["opciones"]), equipo=equipo,
               ahora=ahora)
    return r


def con_huella(telefono, ahora=AHORA, **extra):
    o = llamar("opcionesIngresoHuella", ahora=ahora)
    assert o["ok"], o
    return llamar("ingresarHuella", flujo=o["flujo"], respuesta=telefono.firmar(o["opciones"], **extra), ahora=ahora)


@pytest.fixture
def encendida(settings, llaves):
    settings.MOVIL_SIN_LLAVE = settings.MOVIL_HUELLA = True
    settings.MOVIL_HUELLA_ORIGEN = ORIGEN
    settings.MOVIL_PRIMER_PIN = "temporal"
    for correo, rol in ((KINE, "KINE_CLINICO"), (KINE2, "KINE_CLINICO"), (COORD, "COORDINACION")):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": f"Persona Inventada {rol}", "rol": rol})
        crear_clave(correo)


@pytest.fixture
def telefono(encendida):
    t = Telefono()
    assert activar(t)["ok"]
    Sesion.objects.all().delete()
    return t


# --- Apagado ---------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("sin_llave,huella_", [(True, False), (False, True)])
def test_apagada_ninguna_accion_existe_y_login_es_el_de_siempre(encendida, settings, sin_llave, huella_):
    settings.MOVIL_SIN_LLAVE, settings.MOVIL_HUELLA = sin_llave, huella_
    from movil.pruebas.conftest import LLAVE_APP
    for accion in ACCIONES:
        assert llamar(accion, token=LLAVE_APP) == {"ok": False, "error": "ACCION_DESCONOCIDA"}
    assert set(llamar("login", token=LLAVE_APP, correo=KINE, pin=CLAVE)) == {"ok", "correo", "sesion", "vence"}


@con_bases
def test_apagada_no_consulta_sus_tablas(encendida, settings):
    """El código se puede desplegar sin migrar: entrar y cambiar la clave no miran las tablas de la huella."""
    settings.MOVIL_HUELLA = False
    with CaptureQueriesContext(connection) as consultas:
        entrar()
        crear_clave(KINE, NUEVA)
    sql = " ".join(q["sql"] for q in consultas)
    assert "movil_credencial" in sql and "movil_llavehuella" not in sql and "movil_desafiohuella" not in sql


def test_la_app_arranca_sin_la_libreria():
    """`fido2` se carga recién al usarla: el código se puede desplegar antes de instalarla."""
    codigo = ("import sys; sys.modules['fido2']=None; import django; django.setup(); import movil.puerta, movil.huella; "
              "print('bien')")
    r = _proceso(codigo, {})
    assert r.returncode == 0 and "bien" in r.stdout, r.stderr[-800:]


def _proceso(codigo, variables):
    raiz = Path(__file__).resolve().parents[2]
    limpio = {k: v for k, v in os.environ.items() if not k.startswith(("MOVIL_", "KAPTUS_", "RCE_"))}
    return subprocess.run([sys.executable, "-c", codigo], cwd=raiz, capture_output=True, text=True,
                          env={**limpio, "DJANGO_SETTINGS_MODULE": "kaptus.settings", "DEBUG": "true", **variables})


@pytest.mark.parametrize("origen,debug,bien", [
    ("https://kaptus.inventado.test", "true", True), ("https://kaptus.inventado.test:8443", "true", True),
    ("http://localhost:4177", "true", True), ("", "true", False), ("http://kaptus.inventado.test", "true", False),
    ("https://kaptus.inventado.test/app/", "true", False), ("https://Kaptus.inventado.test", "true", False),
    ("https://127.0.0.1", "true", False), ("https://a.test,https://b.test", "true", False),
    ("http://localhost:4177", "", False),
])
def test_el_origen_es_configurable_y_se_revisa_al_arrancar(origen, debug, bien):
    r = _proceso("import django; django.setup(); from django.conf import settings as s; print(s.MOVIL_HUELLA_ORIGEN)",
                 {"MOVIL_HUELLA": "1", "MOVIL_HUELLA_ORIGEN": origen, "DEBUG": debug, "SECRET_KEY": "x" * 60,
                  "ALLOWED_HOSTS": "localhost", "KAPTUS_PIMIENTA": "inventada", "KAPTUS_LLAVE_HASH": "a" * 64})
    if bien:
        assert r.returncode == 0 and origen in r.stdout, r.stderr[-800:]
    else:
        assert r.returncode != 0 and "MOVIL_HUELLA_ORIGEN" in r.stderr, r.stderr[-800:]


# --- Activar ---------------------------------------------------------------------------------------------------------

@con_bases
def test_activar_y_entrar(encendida):
    t = Telefono()
    r = activar(t)
    assert r["ok"] and r["llave"]["credencial"] == t.credencial and r["llave"]["equipo"] == "iPhone"
    assert set(r["llave"]) == {"id", "credencial", "equipo", "copiable", "creada", "ultimoUso"}
    Sesion.objects.all().delete()
    r = con_huella(t)
    assert r["ok"] and r["correo"] == KINE and "pase" not in r
    normal = entrar()
    assert r["vence"] == normal["vence"]                  # hasta el fin del turno, igual que con la clave
    assert llamar("listarHuellas", sesion=r["sesion"])["llaves"][0]["ultimoUso"]
    assert (KINE, "huella_activada", "iPhone") in auditoria() and (KINE, "login_huella", "servidor") in auditoria()
    assert normal["huella"]["rpId"] == RP and len(normal["huella"]["llaves"]) == 1


@con_bases
def test_opciones_de_activar(encendida, telefono):
    s = entrar()["sesion"]
    o = llamar("opcionesRegistroHuella", sesion=s, pin=CLAVE)["opciones"]
    assert o["rp"]["id"] == RP and o["attestation"] == "none"
    assert o["authenticatorSelection"] == {"authenticatorAttachment": "platform", "userVerification": "required",
                                           "residentKey": "discouraged"}
    assert [c["id"] for c in o["excludeCredentials"]] == [telefono.credencial]
    assert o["user"]["id"] == telefono.usuario and KINE not in json.dumps(o["user"]["id"])


@con_bases
def test_activar_exige_sesion_y_la_clave(encendida):
    assert llamar("opcionesRegistroHuella", pin=CLAVE)["error"] == "SESION_INVALIDA"
    s = entrar()["sesion"]
    for _ in range(5):
        assert llamar("opcionesRegistroHuella", sesion=s, pin="errada")["error"] == "PIN_INCORRECTO"
    # Quinto fallo: la cuenta queda bloqueada igual que en el ingreso, también con la clave buena.
    assert llamar("opcionesRegistroHuella", sesion=s, pin=CLAVE)["error"] == "PIN_INCORRECTO"
    assert llamar("login", correo=KINE, pin=CLAVE)["error"] == "PIN_INCORRECTO"
    assert not DesafioHuella.objects.exists()


@con_bases
def test_tope_de_llaves(encendida):
    s = entrar()["sesion"]
    for _ in range(huella.MAX_LLAVES):
        assert activar(Telefono(), sesion=s)["ok"]
    assert llamar("opcionesRegistroHuella", sesion=s, pin=CLAVE)["error"] == "HUELLA_TOPE"


@con_bases
def test_dos_activaciones_abiertas_no_pasan_el_tope(encendida):
    s = entrar()["sesion"]
    abiertas = [llamar("opcionesRegistroHuella", sesion=s, pin=CLAVE) for _ in range(huella.MAX_LLAVES + 1)]
    r = [llamar("registrarHuella", sesion=s, flujo=o["flujo"], respuesta=Telefono().crear(o["opciones"])) for o in abiertas]
    assert [x["ok"] for x in r] == [True] * huella.MAX_LLAVES + [False] and r[-1]["error"] == "HUELLA_TOPE"


@con_bases
@pytest.mark.parametrize("malo", [
    dict(origen="https://kaptus.inventado.test.malo.test"), dict(origen="https://otro.kaptus.inventado.test"),
    dict(origen="http://kaptus.inventado.test"), dict(origen=ORIGEN + ":444"), dict(rp="otro.test"),
    dict(banderas=UP), dict(banderas=UV), dict(cruzado=True),
])
def test_no_se_activa_desde_otro_sitio_ni_sin_verificar(encendida, malo):
    assert activar(Telefono(**malo)) == {"ok": False, "error": "HUELLA_NO_VALIDA"}
    assert not LlaveHuella.objects.exists()


@con_bases
def test_el_flujo_de_activar_es_de_quien_lo_pidio_y_de_un_uso(encendida):
    uno, dos = entrar(KINE)["sesion"], entrar(KINE2)["sesion"]
    o = llamar("opcionesRegistroHuella", sesion=uno, pin=CLAVE)
    t = Telefono()
    respuesta = t.crear(o["opciones"])
    assert llamar("registrarHuella", sesion=dos, flujo=o["flujo"], respuesta=respuesta)["error"] == "HUELLA_VENCIDA"
    assert llamar("registrarHuella", sesion=uno, flujo=o["flujo"], respuesta=respuesta)["ok"]
    assert llamar("registrarHuella", sesion=uno, flujo=o["flujo"], respuesta=respuesta)["error"] == "HUELLA_VENCIDA"
    # Un flujo de activar tampoco sirve para entrar.
    o = llamar("opcionesRegistroHuella", sesion=uno, pin=CLAVE)
    assert llamar("ingresarHuella", flujo=o["flujo"], respuesta=t.firmar(o["opciones"])) == NO_RECONOCIDA


@con_bases
def test_la_llave_de_otra_persona_no_se_puede_tomar(encendida, telefono):
    """Con atestación «none» cualquiera puede decir el id de una llave ajena: no se registra ni cambia de dueño."""
    falso = Telefono()
    falso.id = telefono.id
    assert activar(falso, KINE2) == {"ok": False, "error": "HUELLA_NO_VALIDA"}
    assert LlaveHuella.objects.get().correo == KINE
    assert con_huella(telefono)["correo"] == KINE and con_huella(falso) == NO_RECONOCIDA


@con_bases
def test_el_equipo_no_guarda_lo_que_mande_el_telefono(encendida):
    assert activar(Telefono(), equipo="<b>12.345.678-9</b>")["llave"]["equipo"] == "Teléfono"


# --- Entrar ----------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("cambio", [
    dict(origen="https://malo.test"), dict(origen="https://sub.kaptus.inventado.test"), dict(rp="malo.test"),
    dict(banderas=UP), dict(banderas=0), dict(cruzado=True),
])
def test_no_entra_desde_otro_sitio_ni_sin_verificar(telefono, cambio):
    for campo, valor in cambio.items():
        setattr(telefono, campo, valor)
    assert con_huella(telefono) == NO_RECONOCIDA
    assert not Sesion.objects.exists()
    assert (KINE, "huella_rechazada", "firma") in auditoria()


@con_bases
def test_el_desafio_sirve_una_vez_y_cinco_minutos(telefono):
    o = llamar("opcionesIngresoHuella")
    firma = telefono.firmar(o["opciones"])
    assert llamar("ingresarHuella", flujo=o["flujo"], respuesta=firma)["ok"]
    assert llamar("ingresarHuella", flujo=o["flujo"], respuesta=firma) == NO_RECONOCIDA
    o = llamar("opcionesIngresoHuella")
    tarde = AHORA + timedelta(minutes=huella.MINUTOS_DESAFIO)
    assert llamar("ingresarHuella", flujo=o["flujo"], respuesta=telefono.firmar(o["opciones"]), ahora=tarde) == NO_RECONOCIDA


@con_bases
def test_un_intento_errado_tambien_gasta_el_desafio(telefono):
    o = llamar("opcionesIngresoHuella")
    assert llamar("ingresarHuella", flujo=o["flujo"], respuesta={}) == NO_RECONOCIDA
    assert llamar("ingresarHuella", flujo=o["flujo"], respuesta=telefono.firmar(o["opciones"])) == NO_RECONOCIDA


@con_bases
def test_firma_de_otro_desafio_o_de_otra_llave(telefono):
    uno, dos = llamar("opcionesIngresoHuella"), llamar("opcionesIngresoHuella")
    assert llamar("ingresarHuella", flujo=uno["flujo"], respuesta=telefono.firmar(dos["opciones"])) == NO_RECONOCIDA
    intruso = Telefono()
    intruso.id = telefono.id
    assert con_huella(intruso) == NO_RECONOCIDA
    assert con_huella(telefono, usuario="b3RyYS1wZXJzb25h") == NO_RECONOCIDA   # userHandle de otra persona
    assert con_huella(telefono, usuario=telefono.usuario)["ok"]


@con_bases
@pytest.mark.parametrize("respuesta", [None, "", 7, [], {}, {"id": 5, "rawId": 5}, {"id": "a", "rawId": "b"},
                                       {"id": "AA", "rawId": "AA", "type": "public-key", "response": {}},
                                       {"id": "A" * 5000, "rawId": "A" * 5000, "response": None}, {"id": "ñ", "rawId": "ñ"}])
@pytest.mark.parametrize("flujo", [None, "", 5, {}, "x" * 9000, "\ud800", "bueno"])
def test_basura_responde_siempre_lo_mismo(telefono, respuesta, flujo):
    if flujo == "bueno":
        flujo = llamar("opcionesIngresoHuella")["flujo"]
    assert llamar("ingresarHuella", flujo=flujo, respuesta=respuesta) == NO_RECONOCIDA


@con_bases
def test_no_dice_si_un_correo_existe(telefono):
    """Pedir opciones no acepta correo (lo ignora), y toda negativa es la misma, exista o no la llave."""
    def forma(r):
        return {k: sorted(v) if isinstance(v, dict) else type(v) for k, v in r.items()}
    respuestas = [llamar("opcionesIngresoHuella", correo=c) for c in (KINE, "nadie@inventado.test", None)]
    assert forma(respuestas[0]) == forma(respuestas[1]) == forma(respuestas[2])
    assert "allowCredentials" not in respuestas[0]["opciones"]
    telefono.banderas = UP
    assert con_huella(telefono) == con_huella(Telefono()) == NO_RECONOCIDA


@con_bases
def test_contador_que_no_sube(encendida):
    t = Telefono(contador=10)
    assert activar(t)["ok"] and con_huella(t)["ok"] and con_huella(t)["ok"]
    t.contador -= 1   # una copia de la llave
    assert con_huella(t) == NO_RECONOCIDA
    assert (KINE, "huella_rechazada", "contador") in auditoria()
    t.contador = None   # de subir a 0
    assert con_huella(t) == NO_RECONOCIDA


@con_bases
def test_llave_copiable_se_avisa(encendida):
    assert activar(Telefono(banderas=UP | UV | BE | BS))["llave"]["copiable"] is True
    assert activar(Telefono())["llave"]["copiable"] is False


@con_bases
def test_persona_retirada_no_entra_y_si_vuelve_entra(telefono):
    fila = next(n for n, c in repo.columna("MOVIL_USUARIOS", "correo") if c == KINE)
    repo.escribir_fila("MOVIL_USUARIOS", fila, {"correo": "otra@inventado.test", "nombre": "Otra Inventada"})
    assert con_huella(telefono) == NO_RECONOCIDA and not Sesion.objects.exists()
    repo.escribir_fila("MOVIL_USUARIOS", fila, {"correo": KINE, "nombre": "Kine Uno Inventada", "rol": "KINE_CLINICO"})
    assert con_huella(telefono)["ok"]


def _con_codigo(correo, settings):
    from django.contrib.auth.hashers import make_password

    from movil import codigo
    settings.MOVIL_CODIGO_CORREO = True
    CodigoCorreo.objects.create(correo=correo, pedido_en=AHORA, estado=CodigoCorreo.ENVIADO,
                                codigo_hash=make_password(codigo._con_pimienta("12345678")),
                                vence=AHORA + timedelta(minutes=9))
    assert codigo.definir_con_codigo({"correo": correo, "codigo": "12345678", "pinNuevo": NUEVA}, AHORA) == {"ok": True}


CAMBIOS = {
    "definirPin": lambda s: ingreso.definir_pin({"correo": KINE, "pinActual": CLAVE, "pinNuevo": NUEVA}, AHORA),
    "misma clave": lambda s: ingreso.definir_pin({"correo": KINE, "pinActual": CLAVE, "pinNuevo": CLAVE}, AHORA),
    "temporal": lambda s: ingreso.emitir_pin_temporal(KINE, AHORA),
    "codigo": lambda s: _con_codigo(KINE, s),
}


@con_bases
@pytest.mark.parametrize("apagada", [False, True])
@pytest.mark.parametrize("cambio", list(CAMBIOS))
def test_cambiar_o_recuperar_la_clave_invalida_las_huellas(telefono, settings, cambio, apagada):
    """También si la clave se cambió mientras la función estaba apagada, y por cualquier vía: la llave va amarrada a la clave."""
    settings.MOVIL_HUELLA = not apagada
    CAMBIOS[cambio](settings)
    settings.MOVIL_HUELLA = True
    assert con_huella(telefono) == NO_RECONOCIDA and not Sesion.objects.exists()


@con_bases
def test_tras_cambiar_la_clave_se_activa_de_nuevo(telefono):
    CAMBIOS["misma clave"](None)
    r = entrar()
    assert r["huella"]["llaves"] == []
    assert activar(telefono, sesion=r["sesion"])["ok"]     # el mismo teléfono, con la misma llave
    assert LlaveHuella.objects.count() == 1 and con_huella(telefono)["ok"]


@con_bases
def test_la_clave_cambia_entre_pedir_opciones_y_registrar(encendida):
    s = entrar()["sesion"]
    o = llamar("opcionesRegistroHuella", sesion=s, pin=CLAVE)
    CAMBIOS["definirPin"](None)
    nueva = entrar(clave=NUEVA)["sesion"]
    for sesion, error in ((s, "SESION_INVALIDA"), (nueva, "HUELLA_VENCIDA")):
        r = llamar("registrarHuella", sesion=sesion, flujo=o["flujo"], respuesta=Telefono().crear(o["opciones"]))
        assert r == {"ok": False, "error": error}
    assert not LlaveHuella.objects.exists()


@con_bases
def test_errar_la_clave_de_otro_no_le_quita_la_huella(telefono):
    for _ in range(6):
        llamar("login", correo=KINE, pin="errada")
    assert con_huella(telefono)["ok"]
    assert Credencial.objects.get(correo=KINE).bloqueado_hasta is not None   # entrar con huella no levanta ese bloqueo


@con_bases
def test_coordinacion_recibe_el_pase(encendida):
    t = Telefono()
    assert activar(t, COORD)["ok"]
    r = con_huella(t)
    assert pases.sesion_pautas(r["pase"], AHORA)["correo"] == COORD and r["paseVence"]


@con_bases
def test_otro_dominio_deja_las_llaves_fuera(telefono, settings):
    settings.MOVIL_HUELLA_ORIGEN = "https://otro.test"
    assert con_huella(telefono) == NO_RECONOCIDA
    assert entrar()["huella"] == {"rpId": "otro.test", "llaves": []}


@con_bases
def test_rechazos_no_llenan_la_clave_de_nadie(telefono, settings):
    settings.MOVIL_HUELLA_LIMITE_FALLOS = (3, timedelta(minutes=15))
    for _ in range(3):
        assert con_huella(Telefono()) == NO_RECONOCIDA
    assert con_huella(telefono) == OCUPADO
    assert llamar("login", correo=KINE, pin=CLAVE)["ok"]
    assert con_huella(telefono, ahora=AHORA + timedelta(minutes=16))["ok"]


@con_bases
def test_tope_de_opciones_por_origen(encendida, settings):
    settings.MOVIL_HUELLA_LIMITE_OPCIONES = (2, timedelta(minutes=15))
    assert [llamar("opcionesIngresoHuella")["ok"] for _ in range(3)] == [True, True, False]
    assert llamar("opcionesIngresoHuella", origen="198.51.100.4")["ok"]
    assert llamar("login", correo=KINE, pin=CLAVE)["ok"]


@con_bases
def test_los_desafios_vencidos_se_borran(encendida):
    llamar("opcionesIngresoHuella")
    llamar("opcionesIngresoHuella", ahora=AHORA + timedelta(hours=1))
    assert DesafioHuella.objects.count() == 1


# --- Auditoría -------------------------------------------------------------------------------------------------------

def _en_repuesto():
    return [(d["usuario"], d["accion"], d["detalle"]) for d in repuesto.lineas("MOVIL_AUDITORIA")]


@con_bases
def test_con_la_bitacora_danada_la_huella_abre_y_su_linea_queda_en_el_repuesto(telefono):
    antes = auditoria()
    with bitacora_rota(con_repuesto=True):
        r = con_huella(telefono)
        assert r["ok"] and ingreso.sesion_vigente(r["sesion"], AHORA) == KINE
        assert activar(Telefono(), sesion=r["sesion"])["ok"]
        perdida = LlaveHuella.objects.order_by("id").first().pk
        assert llamar("quitarHuella", sesion=r["sesion"], id=perdida)["ok"]
        assert con_huella(telefono) == NO_RECONOCIDA
    assert auditoria() == antes
    assert _en_repuesto() == [(KINE, "login_huella", "servidor"), (KINE, "huella_activada", "iPhone"),
                              (KINE, "huella_quitada", "iPhone")]


@con_bases
def test_sin_bitacora_ni_repuesto_la_huella_no_abre_y_la_clave_si(telefono):
    with bitacora_rota():
        assert con_huella(telefono) == OCUPADO
        assert not Sesion.objects.exists() and LlaveHuella.objects.get().ultimo_uso is None
        s = entrar()["sesion"]
        assert activar(Telefono(), sesion=s) == OCUPADO and LlaveHuella.objects.count() == 1
        assert llamar("quitarHuella", sesion=s, id=LlaveHuella.objects.get().pk) == OCUPADO
        assert LlaveHuella.objects.count() == 1 and Sesion.objects.count() == 1
    assert _en_repuesto() == []


@con_bases
def test_nada_secreto_queda_escrito(encendida, caplog):
    caplog.set_level(logging.DEBUG)
    t = Telefono()
    o = llamar("opcionesRegistroHuella", sesion=entrar()["sesion"], pin=CLAVE)
    activar(t)
    con_huella(t)
    escrito = caplog.text + json.dumps(auditoria())
    for secreto in (t.id.hex(), t.credencial, o["flujo"], CLAVE, o["opciones"]["challenge"]):
        assert secreto not in escrito
    assert not DesafioHuella.objects.filter(flujo_sha=o["flujo"]).exists()   # solo su huella


# --- Listar y quitar -------------------------------------------------------------------------------------------------

@con_bases
def test_quitar_corta_lo_demas_y_solo_lo_propio(encendida):
    t, otro = Telefono(), Telefono()
    activar(t, COORD)
    activar(otro, KINE2)
    ajena, mia = LlaveHuella.objects.get(correo=KINE2), LlaveHuella.objects.get(correo=COORD)
    perdido = con_huella(t)
    s = entrar(COORD)["sesion"]
    for pk in (ajena.pk, 999999, None, "x", True, {}, 10 ** 30):
        assert llamar("quitarHuella", sesion=s, id=pk) == {"ok": False, "error": "HUELLA_NO_EXISTE"}
    r = llamar("quitarHuella", sesion=s, id=mia.pk)
    assert r["ok"] and r["llaves"] == []
    assert con_huella(t) == NO_RECONOCIDA and con_huella(otro)["ok"]
    assert ingreso.sesion_vigente(perdido["sesion"], AHORA) is None and ingreso.sesion_vigente(s, AHORA) == COORD
    assert pases.correo_de(perdido["pase"], AHORA) is None and pases.correo_de(r["pase"], AHORA) == COORD
    assert Pase.objects.count() == 1
    assert (COORD, "huella_quitada", "iPhone") in auditoria()


def _coordinacion_con_huella():
    t = Telefono()
    assert activar(t, COORD)["ok"]
    Sesion.objects.all().delete()
    return t


@con_hilos
def test_si_el_pase_deshizo_todo_la_huella_no_dice_ok(encendida, monkeypatch):
    """Solo quien recibe pase: si la conexión se corta en ese INSERT, la base deshace la sesión sin avisar."""
    t = _coordinacion_con_huella()
    antes = auditoria()
    _pase_que_falla(monkeypatch, ValueError("inventado"), 99, deshace=True)
    assert con_huella(t) == OCUPADO
    assert not Sesion.objects.exists() and LlaveHuella.objects.get().ultimo_uso is None and auditoria() == antes


@con_hilos
def test_si_el_pase_deshizo_todo_quitar_no_dice_ok(encendida, monkeypatch):
    t = _coordinacion_con_huella()
    perdido, s = con_huella(t)["sesion"], entrar(COORD)["sesion"]
    antes = auditoria()
    _pase_que_falla(monkeypatch, ValueError("inventado"), 99, deshace=True)
    assert llamar("quitarHuella", sesion=s, id=LlaveHuella.objects.get().pk) == OCUPADO
    assert LlaveHuella.objects.count() == 1 and ingreso.sesion_vigente(perdido, AHORA) == COORD and auditoria() == antes


@con_bases
def test_quitar_vuelve_a_mirar_la_sesion_con_la_fila_tomada(encendida, monkeypatch):
    """El teléfono perdido pide «Quitar» y, justo antes de tomar la fila, la dueña cambia la clave y entra de nuevo: no
    recibe un pase nuevo ni le cierra la sesión."""
    _coordinacion_con_huella()
    vieja, pk = entrar(COORD)["sesion"], LlaveHuella.objects.get().pk
    original, nueva = huella._bloquear, []

    def bloquear(correo):
        if not nueva:
            assert ingreso.definir_pin({"correo": COORD, "pinActual": CLAVE, "pinNuevo": NUEVA}, AHORA) == {"ok": True}
            nueva.append(entrar(COORD, NUEVA))
        return original(correo)

    monkeypatch.setattr(huella, "_bloquear", bloquear)
    assert llamar("quitarHuella", sesion=vieja, id=pk) == {"ok": False, "error": "SESION_INVALIDA"}
    assert ingreso.sesion_vigente(nueva[0]["sesion"], AHORA) == COORD
    assert pases.correo_de(nueva[0]["pase"], AHORA) == COORD
    assert LlaveHuella.objects.count() == 1 and "huella_quitada" not in [x[1] for x in auditoria()]


@con_bases
def test_activar_vuelve_a_mirar_la_sesion_con_la_fila_tomada(encendida, monkeypatch):
    """El teléfono perdido está activando la suya y, justo antes de tomar la fila, la dueña lo corta con «Quitar» desde otro."""
    _coordinacion_con_huella()
    pk = LlaveHuella.objects.get().pk
    perdido, mia = entrar(COORD)["sesion"], entrar(COORD)["sesion"]
    original, quitada = huella._bloquear, []

    def bloquear(correo):
        if not quitada:
            quitada.append(1)
            assert llamar("quitarHuella", sesion=mia, id=pk)["ok"]
        return original(correo)

    monkeypatch.setattr(huella, "_bloquear", bloquear)
    assert activar(Telefono(), COORD, sesion=perdido) == {"ok": False, "error": "SESION_INVALIDA"}
    assert quitada and not LlaveHuella.objects.exists()


@con_bases
def test_listar_y_quitar_exigen_sesion(telefono):
    for accion in ("listarHuellas", "quitarHuella", "registrarHuella"):
        assert llamar(accion, id=1)["error"] == "SESION_INVALIDA"


@con_bases
def test_sigue_con_solo_lectura(telefono, settings):
    settings.RCE_SOLO_LECTURA = True
    assert con_huella(telefono)["ok"]


# --- A la vez --------------------------------------------------------------------------------------------------------

@con_hilos
@con_candados
def test_el_mismo_desafio_desde_dos_telefonos_a_la_vez(telefono, monkeypatch):
    o = llamar("opcionesIngresoHuella")
    firma = telefono.firmar(o["opciones"])
    salida = threading.Barrier(2)

    def uno():
        salida.wait(20)
        return llamar("ingresarHuella", flujo=o["flujo"], respuesta=firma)
    hilos = [_en_hilo(uno) for _ in range(2)]
    for h, _ in hilos:
        h.join(40)
    r = [s[0] for _, s in hilos]
    assert sorted(x["ok"] for x in r) == [False, True], r
    assert Sesion.objects.count() == 1


@con_hilos
@con_candados
@pytest.mark.parametrize("cambio", ["definirPin", "temporal", "codigo"])
def test_la_clave_cambia_mientras_se_verifica_la_huella(telefono, settings, monkeypatch, cambio):
    verificada, seguir = threading.Event(), threading.Event()
    original = huella._verificar_ingreso

    def pausa(*a):
        r = original(*a)
        verificada.set()
        seguir.wait(20)
        return r
    monkeypatch.setattr(huella, "_verificar_ingreso", pausa)
    h, salida = _en_hilo(lambda: con_huella(telefono))
    assert verificada.wait(20)
    CAMBIOS[cambio](settings)
    seguir.set()
    h.join(40)
    assert salida == [NO_RECONOCIDA] and not Sesion.objects.exists()


@con_hilos
@con_candados
def test_el_contador_no_sirve_dos_veces_a_la_vez(encendida):
    """Dos firmas con el mismo contador (la llave y su copia), cada una con su desafío: entra una sola."""
    t = Telefono(contador=5)
    assert activar(t)["ok"]
    Sesion.objects.all().delete()
    abiertas = [llamar("opcionesIngresoHuella") for _ in range(2)]
    firmas = []
    for o in abiertas:
        t.contador = 50
        firmas.append(t.firmar(o["opciones"]))
    salida = threading.Barrier(2)

    def uno(i):
        salida.wait(20)
        return llamar("ingresarHuella", flujo=abiertas[i]["flujo"], respuesta=firmas[i])
    hilos = [_en_hilo(lambda i=i: uno(i)) for i in range(2)]
    for h, _ in hilos:
        h.join(40)
    assert sorted(s[0]["ok"] for _, s in hilos) == [False, True] and Sesion.objects.count() == 1


@con_bases
@pytest.mark.parametrize("codigo,veces,bien", [(1213, 1, True), (1213, 9, False), (1205, 1, False)])
def test_base_ocupada(telefono, monkeypatch, codigo, veces, bien):
    original, faltan = ingreso.abrir_sesion, [veces]

    def abrir(*a, **k):
        if faltan[0]:
            faltan[0] -= 1
            raise OperationalError(codigo, "inventado")
        return original(*a, **k)
    monkeypatch.setattr(ingreso, "abrir_sesion", abrir)
    r = con_huella(telefono)
    assert r["ok"] is bien and Sesion.objects.count() == int(bien)
    if not bien:
        assert r == OCUPADO
    assert not Intento.objects.filter(clave__startswith=huella.FALLOS).exists()   # no es un fallo de la persona
