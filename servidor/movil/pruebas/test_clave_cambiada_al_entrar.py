"""Nadie queda adentro con una clave que ya se cambió: `login` verifica el hash (lento) y, al abrir la sesión, vuelve a
mirar la clave con la fila bloqueada (revisión del PR #125). Todo inventado."""
import threading
from datetime import timedelta

import pytest
from django.db import OperationalError, connection, connections

from movil import ingreso
from movil.models import CodigoCorreo, Credencial, Pase, Sesion
from movil.pruebas.conftest import AHORA
from rce.enrutador import ALIAS
from rce.logica import repo

CLAVE, NUEVA = "clave-inventada-1", "clave-inventada-2"
COORD = "coord@inventado.test"   # recibe además el pase
con_hilos = pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
# La base de pruebas en memoria de SQLite no espera candados entre hilos: estas corren en MariaDB (o SQLite en archivo).
con_candados = pytest.mark.skipif(connection.vendor == "sqlite" and not connection.settings_dict["TEST"].get("NAME"),
                                  reason="solo con KAPTUS_PRUEBAS_DB=mysql://… (o SQLite en archivo)")


@pytest.fixture
def persona(settings, llaves):
    settings.MOVIL_SIN_LLAVE = settings.MOVIL_CODIGO_CORREO = True
    settings.MOVIL_PRIMER_PIN = "temporal"
    repo.insertar("MOVIL_USUARIOS", {"correo": COORD, "nombre": "Coord Inventada", "rol": "COORDINACION"})
    _definir(ingreso.emitir_pin_temporal(COORD, AHORA), CLAVE)


def _definir(actual, nueva):
    r = ingreso.definir_pin({"correo": COORD, "pinActual": actual, "pinNuevo": nueva}, AHORA)
    assert r == {"ok": True}, r


def _con_codigo(nueva=NUEVA):
    from django.contrib.auth.hashers import make_password

    from movil import codigo
    CodigoCorreo.objects.create(correo=COORD, pedido_en=AHORA, estado=CodigoCorreo.ENVIADO,
                                codigo_hash=make_password(codigo._con_pimienta("12345678")),
                                vence=AHORA + timedelta(minutes=9))
    assert codigo.definir_con_codigo({"correo": COORD, "codigo": "12345678", "pinNuevo": nueva}, AHORA) == {"ok": True}


CAMBIOS = {"definirPin": lambda: _definir(CLAVE, NUEVA), "temporal": lambda: ingreso.emitir_pin_temporal(COORD, AHORA),
           "codigo": _con_codigo}


def _en_hilo(hacer):
    salida = []

    def correr():
        try:
            salida.append(hacer())
        except Exception as e:  # noqa: BLE001 — lo mira la prueba
            salida.append(e)
        finally:
            connections.close_all()
    h = threading.Thread(target=correr)
    h.start()
    return h, salida


def _login(pantalla=False):
    return ingreso.login({"correo": COORD, "pin": CLAVE}, AHORA, pantalla=pantalla)


def _nadie_adentro():
    assert not Sesion.objects.exists() and not Pase.objects.exists()


@con_hilos
@pytest.mark.parametrize("pantalla", [False, True])
@pytest.mark.parametrize("cambio", list(CAMBIOS))
def test_la_clave_cambia_entre_verificar_y_abrir(persona, monkeypatch, cambio, pantalla):
    verificado, seguir = threading.Event(), threading.Event()
    original = ingreso._pin_correcto
    quien = []

    def pausa(*a):
        r = original(*a)
        if threading.current_thread() in quien:
            verificado.set()
            seguir.wait(20)
        return r

    monkeypatch.setattr(ingreso, "_pin_correcto", pausa)
    arranca = threading.Event()

    def entrar():
        arranca.wait(20)
        return _login(pantalla)

    h, salida = _en_hilo(entrar)
    quien.append(h)
    arranca.set()
    assert verificado.wait(20)
    CAMBIOS[cambio]()
    seguir.set()
    h.join(30)
    assert salida == [{"ok": False, "error": "PIN_INCORRECTO"}]
    _nadie_adentro()
    assert Credencial.objects.get(correo=COORD).fallos == 0


@con_hilos
def test_si_se_bloqueo_mientras_verificaba_no_entra(persona, monkeypatch):
    original = ingreso._pin_correcto

    def bloquear(*a):
        r = original(*a)
        Credencial.objects.filter(correo=COORD).update(bloqueado_hasta=AHORA + timedelta(minutes=15))
        return r

    monkeypatch.setattr(ingreso, "_pin_correcto", bloquear)
    assert _login() == {"ok": False, "error": "PIN_INCORRECTO"}
    _nadie_adentro()
    assert Credencial.objects.get(correo=COORD).bloqueado_hasta is not None


@con_candados
@con_hilos
@pytest.mark.parametrize("cambio", list(CAMBIOS))
def test_el_cambio_espera_al_que_esta_entrando_y_lo_cierra(persona, monkeypatch, cambio):
    """El ingreso llegó primero a la fila: el cambio de clave espera, y al seguir cierra la sesión y el pase recién abiertos."""
    abierta, seguir = threading.Event(), threading.Event()
    original = ingreso.abrir_sesion

    def lenta(*a, **k):
        r = original(*a, **k)
        abierta.set()
        seguir.wait(3)
        return r

    monkeypatch.setattr(ingreso, "abrir_sesion", lenta)
    h, salida = _en_hilo(_login)
    assert abierta.wait(20)
    h2, cambiado = _en_hilo(CAMBIOS[cambio])
    h2.join(0.5)
    assert h2.is_alive()   # espera el candado
    seguir.set()
    h.join(30)
    h2.join(30)
    assert salida[0]["ok"] is True and not isinstance(cambiado[0], Exception), (salida, cambiado)
    _nadie_adentro()


@con_candados
@con_hilos
def test_muchos_entrando_mientras_cambia(persona):
    clave = CLAVE
    for vuelta in range(10):
        barrera = threading.Barrier(4)
        Credencial.objects.update(fallos=0, bloqueado_hasta=None)   # los errores de la vuelta anterior no son el tema

        def entrar(c=clave):
            barrera.wait(20)
            return ingreso.login({"correo": COORD, "pin": c}, AHORA)

        hilos = [_en_hilo(entrar) for _ in range(3)]
        nueva = f"clave-inventada-v{vuelta}"
        barrera.wait(20)
        _definir(clave, nueva)
        for h, salida in hilos:
            h.join(30)
            assert isinstance(salida[0], dict), salida
        _nadie_adentro()
        clave = nueva


# --- Nunca «ok» sin sesión guardada ---------------------------------------------------------------------------------

INTERBLOQUEO = OperationalError(1213, "Deadlock found")
ESPERA = OperationalError(1205, "Lock wait timeout exceeded")


def _pase_que_falla(monkeypatch, error, veces, deshace=False):
    """`deshace`: como MariaDB en un 1213, que deja sin efecto la transacción entera y con ella el punto de guardado."""
    from movil import pases
    original, llamadas = pases.crear, []

    def crear(*a):
        llamadas.append(1)
        if len(llamadas) <= veces:
            raise error
        return original(*a)

    def sin_punto(*a):
        raise OperationalError(1305, "SAVEPOINT does not exist")

    monkeypatch.setattr(pases, "crear", crear)
    if deshace:
        monkeypatch.setattr(connection, "savepoint_rollback", sin_punto)
    return llamadas


@con_hilos
def test_un_interbloqueo_al_crear_el_pase_se_reintenta(persona, monkeypatch):
    llamadas = _pase_que_falla(monkeypatch, INTERBLOQUEO, 1)
    r = _login()
    assert r["ok"] is True and r["pase"] and len(llamadas) == 2
    assert Sesion.objects.count() == Pase.objects.count() == 1
    assert ingreso.sesion_vigente(r["sesion"], AHORA) == COORD


@con_hilos
@pytest.mark.parametrize("error,intentos", [(INTERBLOQUEO, 3), (ESPERA, 1)])
def test_si_sigue_ocupada_responde_ocupado(persona, monkeypatch, error, intentos):
    llamadas = _pase_que_falla(monkeypatch, error, 99)
    assert _login() == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert len(llamadas) == intentos
    _nadie_adentro()


@con_hilos
def test_otro_error_que_deshizo_la_transaccion_tampoco_es_ok(persona, monkeypatch):
    _pase_que_falla(monkeypatch, ValueError("inventado"), 99, deshace=True)
    assert _login() == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    _nadie_adentro()


@con_hilos
def test_un_error_propio_del_pase_no_impide_entrar(persona, monkeypatch):
    _pase_que_falla(monkeypatch, ValueError("inventado"), 99)
    r = _login()
    assert r["ok"] is True and "pase" not in r and Sesion.objects.count() == 1
