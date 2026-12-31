"""Código de un solo uso por correo para crear o recuperar la clave (MOVIL_CODIGO_CORREO). Apagado, las acciones no
existen; encendido, nada delata qué correos son de la unidad y el código no queda en claro en ninguna parte. Todo
inventado: ningún correo sale de aquí."""
import io
import json
import re
import smtplib
import socketserver
import threading
from datetime import timedelta

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.db import connection, connections
from django.test.utils import CaptureQueriesContext

from movil import codigo, correo, dotacion as dot, ingreso, pases
from movil.models import CodigoCorreo, Credencial, Pase, Sesion
from movil.pruebas.conftest import AHORA, KINE, KINE2, LLAVE_APP, LLAVE_ESTACION, auditoria, con_bases
from rce.enrutador import ALIAS
from rce.logica import repo
from tens.formato import iso
from tens.models import Candado as CandadoTens, Intento
from tens.pruebas.conftest import settings_produccion  # noqa: F401 — fixture

OK = {"ok": True}
NO = {"ok": False, "error": "CODIGO_INCORRECTO"}
NO_EXISTE = {"ok": False, "error": "ACCION_DESCONOCIDA"}
OCUPADO = {"ok": False, "error": "OCUPADO_REINTENTAR"}
CORTO = {"ok": False, "error": "PIN_DEMASIADO_CORTO"}
CLAVE = "clave-inventada-1"
NUEVA = "clave-inventada-2"
NADIE = "nadie@inventado.test"
ENTORNO = {"MOVIL_CODIGO_CORREO": "1", "MOVIL_SMTP_HOST": "smtp.inventado.test", "MOVIL_SMTP_PUERTO": "587",
           "MOVIL_SMTP_USUARIO": "casilla@inventado.test", "MOVIL_SMTP_CLAVE": "clave-smtp-inventada",
           "MOVIL_CORREO_REMITENTE": "casilla@inventado.test"}


class Buzon:
    """Hace de servidor de correo: guarda lo enviado, o falla con `error` (una excepción, o una por destinatario)."""

    def __init__(self):
        self.enviados, self.error, self.al_enviar = [], None, None
        self.conexiones = self.cerradas = 0
        self.sana = True

    def abrir(self):
        self.conexiones += 1
        if self.error is not None and not isinstance(self.error, dict):
            raise self.error
        return self

    def enviar(self, para, clave):
        if self.al_enviar:
            self.al_enviar(para, clave)
        if isinstance(self.error, dict) and para in self.error:
            raise self.error[para]
        self.enviados.append((para, clave))

    def viva(self):
        return self.sana

    def cerrar(self):
        self.cerradas += 1

    def ultimo(self, para=KINE):
        return [c for p, c in self.enviados if p == para][-1]


@pytest.fixture
def buzon(monkeypatch):
    b = Buzon()
    monkeypatch.setattr(correo, "Conexion", b.abrir)
    return b


@pytest.fixture
def encendido(settings, llaves, buzon):
    settings.MOVIL_SIN_LLAVE = True
    settings.MOVIL_PRIMER_PIN = "temporal"
    settings.MOVIL_CODIGO_CORREO = True
    return buzon


def _pedir(pedir, para=KINE, token=None, **kw):
    return pedir({"accion": "pedirCodigo", "correo": para}, token=token, **kw)


def _usar(pedir, clave, para=KINE, nueva=NUEVA, token=None, **kw):
    return pedir({"accion": "definirConCodigo", "correo": para, "codigo": clave, "pinNuevo": nueva}, token=token, **kw)


def _login(pedir, para=KINE, pin=CLAVE, **kw):
    return pedir({"accion": "login", "correo": para, "pin": pin}, token=None, **kw)


def _enrolar(pedir, para=KINE, clave=CLAVE):
    assert pedir({"accion": "definirPin", "correo": para, "pinActual": ingreso.emitir_pin_temporal(para, AHORA),
                  "pinNuevo": clave}, token=None) == OK


def _recibir(pedir, buzon, para=KINE, ahora=AHORA):
    """Pide un código, corre la tanda del minuto y devuelve el código que llegó."""
    assert _pedir(pedir, para=para, ahora=ahora) == OK
    codigo.despachar(ahora)
    return buzon.ultimo(para)


def _otro(clave):
    return "11111111" if clave == "00000000" else "00000000"


# --- Apagado -------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("sin_llave,interruptor", [(False, False), (True, False), (False, True)])
def test_apagado_las_acciones_no_existen(pedir, dotacion, settings, buzon, sin_llave, interruptor):
    settings.MOVIL_SIN_LLAVE, settings.MOVIL_CODIGO_CORREO = sin_llave, interruptor
    assert _pedir(pedir, token=LLAVE_APP) == NO_EXISTE
    assert _pedir(pedir, para="", token=LLAVE_APP) == NO_EXISTE
    assert _usar(pedir, "12345678", token=LLAVE_APP) == NO_EXISTE
    assert pedir({"accion": "pedirCodigo"}, token=LLAVE_ESTACION) == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert not CodigoCorreo.objects.exists()


@con_bases
def test_apagado_el_cron_no_envia_y_casi_no_cuesta(dotacion, llaves, buzon):
    CodigoCorreo.objects.create(correo=KINE, pedido_en=AHORA)
    with CaptureQueriesContext(connection) as consultas:
        assert codigo.despachar(AHORA) is None
    assert len(consultas) == 1 and buzon.conexiones == 0   # solo si quedó algún error por auditar
    assert CodigoCorreo.objects.get().estado == CodigoCorreo.PENDIENTE


def test_ajustes_apagado_por_defecto(settings_produccion, monkeypatch):  # noqa: F811
    for nombre in ENTORNO:
        monkeypatch.delenv(nombre, raising=False)
    assert settings_produccion.recargar().MOVIL_CODIGO_CORREO is False


@pytest.mark.parametrize("debug", ["", "1"])
@pytest.mark.parametrize("nombre,malo", [(n, "") for n in ENTORNO if n != "MOVIL_CODIGO_CORREO"]
                         + [("MOVIL_SMTP_PUERTO", "abc"), ("MOVIL_SMTP_PUERTO", "0"), ("MOVIL_CORREO_REMITENTE", "kaptus")])
def test_ajustes_encendido_sin_smtp_completo_no_arranca(settings_produccion, monkeypatch, nombre, malo, debug):  # noqa: F811
    for n, v in {**ENTORNO, nombre: malo, "DEBUG": debug}.items():
        monkeypatch.setenv(n, v)
    with pytest.raises(ImproperlyConfigured, match=nombre) as e:
        settings_produccion.recargar()
    assert ENTORNO["MOVIL_SMTP_CLAVE"] not in str(e.value)


def test_ajustes_encendido_sin_el_ingreso_sin_enlace_arranca_inactivo(settings_produccion, monkeypatch, settings):  # noqa: F811
    for n, v in {**ENTORNO, "MOVIL_SIN_LLAVE": ""}.items():
        monkeypatch.setenv(n, v)
    modulo = settings_produccion.recargar()
    assert modulo.MOVIL_CODIGO_CORREO is True and modulo.MOVIL_SMTP_PUERTO == 587
    settings.MOVIL_CODIGO_CORREO, settings.MOVIL_SIN_LLAVE = True, False
    assert codigo.activo() is False


# --- Pedir ---------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("malo", ["", None, " ", "kine", "kine@", "a b@inventado.test", "kine@inventado", 7, [], {},
                                  "x@inventado.test\r\nBcc: otro@inventado.test", "k\x00@inventado.test",
                                  "\ud800@inventado.test", "a@b@inventado.test", "a,b@inventado.test",
                                  "a" * 250 + "@inventado.test"])
def test_un_correo_mal_escrito_se_rechaza_solo_por_su_forma(pedir, dotacion, encendido, malo):
    assert _pedir(pedir, para=malo) == {"ok": False, "error": "CORREO_INVALIDO"}
    assert not CodigoCorreo.objects.exists()


@con_bases
def test_pedir_responde_y_consulta_lo_mismo_exista_o_no(pedir, dotacion, encendido, monkeypatch):
    """Ni siquiera mira la dotación: no hay nada que medir."""
    for nombre in ("fila_usuario", "leer_dotacion", "correos"):
        monkeypatch.setattr(dot, nombre, lambda *a, **k: pytest.fail("pedir no consulta la dotación"))
    # La fila del candado, que otra prueba pudo vaciar: crearla sumaría consultas solo al primer correo.
    CandadoTens.objects.get_or_create(pk=1)
    vistos = {}
    for para in (KINE, NADIE, KINE2):
        vistos[para] = []
        for minuto in (0, 0, 2, 4, 6, 61, 130, 200, 300):
            with CaptureQueriesContext(connection) as a, CaptureQueriesContext(connections[ALIAS]) as b:
                r = _pedir(pedir, para=para, ahora=AHORA + timedelta(days=1, minutes=minuto))
            vistos[para].append((r, len(a), len(b)))
    assert vistos[KINE] == vistos[NADIE] == vistos[KINE2]
    assert all(r == OK for r, _, _ in vistos[KINE])
    assert auditoria() == []   # ni una huella de quién pidió


@con_bases
def test_topes_por_correo_cuentan_igual_exista_o_no(pedir, dotacion, encendido):
    for para in (KINE, NADIE):
        def van(minutos):
            assert _pedir(pedir, para=f" {para.upper()} ", ahora=AHORA + timedelta(minutes=minutos)) == OK
            return CodigoCorreo.objects.filter(correo=para).count()
        assert [van(m) for m in (0, 0.5, 2, 4, 6, 59)] == [1, 1, 2, 3, 3, 3]   # 1 por minuto, 3 por hora
        assert [van(m) for m in (70, 80, 90, 140, 600)] == [4, 5, 6, 6, 6]     # 6 por día
        assert van(24 * 60 + 1) == 7


@con_bases
def test_tope_por_origen_y_pasado_no_encola(pedir, dotacion, encendido, settings):
    assert settings.MOVIL_CODIGO_LIMITE_ORIGEN == (1000, timedelta(hours=1))
    settings.MOVIL_CODIGO_LIMITE_ORIGEN = (3, timedelta(hours=1))
    for i in range(3):
        assert _pedir(pedir, para=f"x{i}@inventado.test") == OK
    assert _pedir(pedir) == _pedir(pedir, para=NADIE) == OCUPADO
    assert CodigoCorreo.objects.count() == 3
    assert _pedir(pedir, para="") == {"ok": False, "error": "CORREO_INVALIDO"}   # la pregunta de la app no gasta cupo
    assert _pedir(pedir, ahora=AHORA + timedelta(minutes=61)) == OK


@con_bases
def test_pedir_y_recibir_no_cambian_clave_ni_sesiones(pedir, dotacion, encendido):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    antes = Credencial.objects.values().get(correo=KINE)
    _recibir(pedir, encendido)
    assert Credencial.objects.values().get(correo=KINE) == antes
    assert pedir({"accion": "inventario", "sesion": sesion}, token=None)["ok"] is True
    assert _login(pedir)["ok"] is True


# --- Enviar --------------------------------------------------------------------------------------------------------

@con_bases
def test_llega_un_codigo_de_ocho_y_sirve_para_crear_la_clave(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido, para=KINE2)
    assert re.fullmatch(r"[0-9]{8}", clave)
    fila = CodigoCorreo.objects.get()
    assert (fila.estado, fila.vence, fila.envios) == (CodigoCorreo.ENVIADO, AHORA + timedelta(minutes=30), 1)
    assert _usar(pedir, f" {clave[:4]} {clave[4:]} ", para=" Kine.Dos@Inventado.test ") == OK
    assert _login(pedir, para=KINE2, pin=NUEVA)["ok"] is True
    assert encendido.conexiones == encendido.cerradas == 1
    assert [a for a in auditoria() if a[1] != "login"] == [(KINE2, "codigo_enviado", ""), (KINE2, "pin_definido", "codigo")]


@con_bases
def test_un_correo_ajeno_se_borra_sin_abrir_conexion_ni_dejar_rastro(pedir, dotacion, encendido):
    _pedir(pedir, para=NADIE)
    codigo.despachar(AHORA)
    assert not CodigoCorreo.objects.exists()
    assert encendido.conexiones == 0 and auditoria() == []


@con_bases
def test_una_sola_conexion_y_veinte_por_tanda(pedir, dotacion, encendido):
    for i in range(23):
        repo.insertar("MOVIL_USUARIOS", {"correo": f"k{i}@inventado.test", "nombre": f"K{i}"})
        CodigoCorreo.objects.create(correo=f"k{i}@inventado.test", pedido_en=AHORA)
        CodigoCorreo.objects.create(correo=f"ajeno{i}@inventado.test", pedido_en=AHORA)
    codigo.despachar(AHORA)
    assert len(encendido.enviados) == 20 and encendido.conexiones == 1
    codigo.despachar(AHORA + timedelta(minutes=1))
    assert len(encendido.enviados) == 23 and encendido.conexiones == 2


@con_bases
def test_a_los_cuarenta_segundos_deja_el_resto_para_el_otro_minuto(pedir, dotacion, encendido, monkeypatch):
    segundos = iter([0, 0, 41, 41, 41])
    monkeypatch.setattr(codigo, "_monotono", lambda: next(segundos))
    for para in (KINE, KINE2):
        _pedir(pedir, para=para)
    codigo.despachar(AHORA)
    assert [p for p, _ in encendido.enviados] == [KINE]
    assert CodigoCorreo.objects.get(correo=KINE2).estado == CodigoCorreo.PENDIENTE


@con_bases
def test_total_diario(pedir, dotacion, encendido, settings):
    assert settings.MOVIL_CODIGO_LIMITE_TOTAL == (1000, timedelta(hours=24))
    settings.MOVIL_CODIGO_LIMITE_TOTAL = (1, timedelta(hours=24))
    for para in (KINE, KINE2):
        assert _pedir(pedir, para=para) == OK
    codigo.despachar(AHORA)
    assert [p for p, _ in encendido.enviados] == [KINE]
    assert CodigoCorreo.objects.get(correo=KINE2).estado == CodigoCorreo.FALLIDO
    assert (KINE2, "codigo_no_enviado", "tope diario") in auditoria()


@con_bases
def test_smtp_caido_tres_intentos_y_cada_uno_con_codigo_nuevo(pedir, dotacion, encendido):
    vistos = []
    encendido.al_enviar = lambda para, clave: vistos.append(clave)
    encendido.error = {KINE: smtplib.SMTPServerDisconnected(f"se cayó con {KINE}")}
    _pedir(pedir)
    for minuto in range(5):
        codigo.despachar(AHORA + timedelta(minutes=minuto))
    assert len(vistos) == 3
    fila = CodigoCorreo.objects.get()
    assert (fila.estado, fila.envios, fila.codigo_hash) == (CodigoCorreo.FALLIDO, 3, "")
    assert all(_usar(pedir, c) == NO for c in vistos)
    assert [a for a in auditoria() if a[1] == "codigo_no_enviado"] == [(KINE, "codigo_no_enviado", "SMTPServerDisconnected")]


@con_bases
def test_si_vuelve_el_correo_sirve_el_ultimo_codigo(pedir, dotacion, encendido):
    primero = []
    encendido.al_enviar = lambda para, clave: primero.append(clave)
    encendido.error = {KINE: TimeoutError("sin respuesta")}   # quizá sí llegó: igual ya no vale
    _pedir(pedir)
    codigo.despachar(AHORA)
    encendido.error = None
    codigo.despachar(AHORA + timedelta(minutes=1))
    segundo = encendido.ultimo()
    if segundo != primero[0]:
        assert _usar(pedir, primero[0], ahora=AHORA + timedelta(minutes=1)) == NO
    assert _usar(pedir, segundo, ahora=AHORA + timedelta(minutes=1)) == OK


@con_bases
def test_sin_conexion_no_se_insiste_con_los_demas_y_a_los_diez_minutos_se_rinde(pedir, dotacion, encendido):
    encendido.error = smtplib.SMTPAuthenticationError(535, b"clave mala")
    for para in (KINE, KINE2):
        _pedir(pedir, para=para)
    codigo.despachar(AHORA)
    assert encendido.conexiones == 1
    codigo.despachar(AHORA + timedelta(minutes=11))
    assert encendido.conexiones == 1
    assert set(CodigoCorreo.objects.values_list("estado", flat=True)) == {CodigoCorreo.FALLIDO}


@con_bases
def test_un_destinatario_rechazado_no_frena_a_los_demas(pedir, dotacion, encendido):
    encendido.error = {KINE: smtplib.SMTPRecipientsRefused({KINE: (550, b"no existe")})}
    for para in (KINE, KINE2):
        _pedir(pedir, para=para)
    codigo.despachar(AHORA)
    assert [p for p, _ in encendido.enviados] == [KINE2] and encendido.conexiones == 1


@con_bases
def test_dos_cron_a_la_vez_mandan_uno_solo(pedir, dotacion, encendido):
    """El segundo corre mientras el primero está enviando: la fila ya está tomada."""
    _pedir(pedir)
    encendido.al_enviar = lambda para, clave: len(encendido.enviados) == 0 and (
        setattr(encendido, "al_enviar", None), codigo.despachar(AHORA))
    codigo.despachar(AHORA)
    assert len(encendido.enviados) == 1
    assert _usar(pedir, encendido.ultimo()) == OK


@con_bases
def test_un_cron_que_murio_a_medias_se_retoma_con_codigo_nuevo(pedir, dotacion, encendido):
    CodigoCorreo.objects.create(correo=KINE, pedido_en=AHORA, estado=CodigoCorreo.TOMADO, tomado_en=AHORA, envios=1)
    codigo.despachar(AHORA + timedelta(minutes=1))
    assert encendido.enviados == []
    codigo.despachar(AHORA + timedelta(minutes=4))
    assert len(encendido.enviados) == 1


@con_bases
def test_si_se_usa_antes_de_anotar_el_envio_queda_usado(pedir, dotacion, encendido):
    _pedir(pedir)
    encendido.al_enviar = lambda para, clave: _usar(pedir, clave) == OK or pytest.fail("debía servir")
    codigo.despachar(AHORA)
    assert CodigoCorreo.objects.get().estado == CodigoCorreo.USADO


@con_bases
def test_si_coordinacion_emite_un_temporal_el_pedido_en_espera_no_sale(pedir, dotacion, encendido):
    _pedir(pedir)
    ingreso.emitir_pin_temporal(KINE, AHORA)
    codigo.despachar(AHORA)
    assert encendido.enviados == [] and CodigoCorreo.objects.get().estado == CodigoCorreo.ANULADO


@pytest.mark.django_db(databases=["default", ALIAS], transaction=True)
def test_se_envia_sin_transaccion_abierta_y_con_el_codigo_ya_guardado(dotacion, encendido):
    visto = []

    def al_enviar(para, clave):
        visto.append((connection.in_atomic_block, connections[ALIAS].in_atomic_block,
                      CodigoCorreo.objects.get().codigo_hash != ""))

    encendido.al_enviar = al_enviar
    CodigoCorreo.objects.create(correo=KINE, pedido_en=AHORA)
    codigo.despachar(AHORA)
    assert visto == [(False, False, True)]


# --- Usar ----------------------------------------------------------------------------------------------------------

@con_bases
def test_cinco_intentos_y_el_bueno_ya_no_sirve(pedir, dotacion, encendido):
    _enrolar(pedir)
    clave = _recibir(pedir, encendido)
    for _ in range(5):
        assert _usar(pedir, _otro(clave)) == NO
    assert _usar(pedir, clave) == NO
    assert _login(pedir)["ok"] is True   # errar el código no bloquea la clave


@con_bases
def test_el_quinto_intento_todavia_vale(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido)
    for _ in range(4):
        assert _usar(pedir, _otro(clave)) == NO
    assert _usar(pedir, clave) == OK


@con_bases
def test_vencido_reusado_y_reemitido_no_sirven(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido)
    assert _usar(pedir, clave, ahora=AHORA + timedelta(minutes=30)) == NO
    nuevo = _recibir(pedir, encendido, ahora=AHORA + timedelta(minutes=2))
    if nuevo != clave:
        assert _usar(pedir, clave, ahora=AHORA + timedelta(minutes=3)) == NO
    assert _usar(pedir, nuevo, ahora=AHORA + timedelta(minutes=3)) == OK
    assert _usar(pedir, nuevo, ahora=AHORA + timedelta(minutes=3), nueva="clave-inventada-3") == NO
    assert _login(pedir, pin=NUEVA, ahora=AHORA + timedelta(minutes=3))["ok"] is True


@con_bases
def test_si_el_segundo_no_sale_el_primero_tampoco_revive(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido)
    encendido.error = {KINE: smtplib.SMTPServerDisconnected("se cayó")}
    _pedir(pedir, ahora=AHORA + timedelta(minutes=2))
    for minuto in (2, 3, 4):
        codigo.despachar(AHORA + timedelta(minutes=minuto))
    assert _usar(pedir, clave, ahora=AHORA + timedelta(minutes=5)) == NO


@con_bases
def test_el_codigo_es_de_una_persona(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido)
    assert _usar(pedir, clave, para=KINE2) == NO
    assert _usar(pedir, clave, para=NADIE) == NO
    assert _login(pedir, pin=clave)["ok"] is False   # ni sirve para entrar
    assert _usar(pedir, clave) == OK


@con_bases
def test_quien_ya_no_esta_en_la_dotacion_no_lo_puede_usar(pedir, dotacion, encendido, monkeypatch):
    clave = _recibir(pedir, encendido)
    monkeypatch.setattr(dot, "fila_usuario", lambda c: None)
    assert _usar(pedir, clave) == NO
    assert not Credencial.objects.filter(correo=KINE).exclude(pin_hash="").exists()


@con_bases
def test_usar_responde_y_cuesta_lo_mismo_exista_o_no(pedir, dotacion, encendido, monkeypatch):
    """Con código vivo, agotado, vencido, usado, sin pedir y con un correo que no existe: los mismos hash y consultas."""
    for i, para in enumerate(("vencida@inventado.test", "usada@inventado.test")):
        repo.insertar("MOVIL_USUARIOS", {"correo": para, "nombre": "Inventada"})
        estado = (CodigoCorreo.ENVIADO, CodigoCorreo.USADO)[i]
        CodigoCorreo.objects.create(correo=para, pedido_en=AHORA, estado=estado, codigo_hash="x",
                                    vence=AHORA - timedelta(minutes=1) if i == 0 else AHORA + timedelta(minutes=9))
    clave = _recibir(pedir, encendido)
    cuenta = []
    for modulo in (ingreso, codigo):
        for nombre in ("check_password", "make_password"):
            if hasattr(modulo, nombre):
                original = getattr(modulo, nombre)
                monkeypatch.setattr(modulo, nombre, lambda *a, _o=original, _n=nombre, **k: cuenta.append(
                    _n == "make_password" or a[1].startswith("md5$")) or _o(*a, **k))   # verifica un hash de verdad
    vistos = {}
    for para in (KINE, KINE2, NADIE, "vencida@inventado.test", "usada@inventado.test"):
        vistos[para] = []
        for _ in range(7):
            del cuenta[:]
            with CaptureQueriesContext(connection) as a, CaptureQueriesContext(connections[ALIAS]) as b:
                r = _usar(pedir, _otro(clave), para=para)
            vistos[para].append((r, sum(cuenta), len(a), len(b)))
    assert vistos[KINE][0][:2] == (NO, 2)
    assert all(v == vistos[KINE] for v in vistos.values()), vistos


@con_bases
def test_clave_corta_o_ilegible_no_gasta_intentos_ni_delata(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido)
    for mala in ("1234567", "", None, {"a": 1}, ["12345678"], "\ud800" * 9):
        assert _usar(pedir, clave, nueva=mala) == _usar(pedir, clave, para=NADIE, nueva=mala) == CORTO
    assert CodigoCorreo.objects.get().fallos == 0
    for raro in (None, "", [], {}, True, "\ud800", "9" * 500):
        assert _usar(pedir, raro, para=KINE2) == NO


@con_bases
def test_tope_de_errores_por_origen(pedir, dotacion, encendido, settings):
    settings.MOVIL_LIMITE_FALLOS_ORIGEN = (3, timedelta(minutes=15))
    clave = _recibir(pedir, encendido)
    for para in (KINE, NADIE, KINE2):
        assert _usar(pedir, _otro(clave), para=para) == NO
    assert _usar(pedir, clave) == _usar(pedir, clave, para=NADIE) == OCUPADO
    assert _login(pedir, pin="x") == {"ok": False, "error": "PIN_INCORRECTO"}   # el cupo del ingreso es otro


@con_bases
def test_usarlo_cierra_todo_y_borra_el_bloqueo(pedir, dotacion, encendido):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    ingreso.abrir_sesion(KINE, AHORA, pantalla=True)
    Pase.objects.create(huella="f" * 64, correo=KINE, creado=AHORA, vence=AHORA + timedelta(days=9))
    for _ in range(9):
        _login(pedir, pin="errada-inventada")
    assert Credencial.objects.get(correo=KINE).bloqueado_hasta is not None
    otra = CodigoCorreo.objects.create(correo=KINE, pedido_en=AHORA - timedelta(minutes=3))
    clave = _recibir(pedir, encendido)
    assert _usar(pedir, clave) == OK
    cred = Credencial.objects.get(correo=KINE)
    assert (cred.fallos, cred.bloqueado_hasta, cred.temporal, cred.temporal_vence) == (0, None, False, None)
    assert not Sesion.objects.filter(correo=KINE).exists() and not Pase.objects.filter(correo=KINE).exists()
    assert pedir({"accion": "inventario", "sesion": sesion}, token=None)["error"] == "SESION_INVALIDA"
    otra.refresh_from_db()
    assert otra.estado == CodigoCorreo.ANULADO
    assert _login(pedir)["ok"] is False
    assert _login(pedir, pin=NUEVA)["ok"] is True   # entra enseguida, también por el tope por correo
    assert pases.correo_de("x", AHORA) is None


@con_bases
def test_cruce_con_el_pin_temporal_y_con_definir_pin(pedir, dotacion, encendido):
    clave = _recibir(pedir, encendido)
    pin = ingreso.emitir_pin_temporal(KINE, AHORA)
    assert _usar(pedir, clave) == NO                       # emitir un temporal anula el código
    nuevo = _recibir(pedir, encendido, ahora=AHORA + timedelta(minutes=2))
    assert _usar(pedir, nuevo, ahora=AHORA + timedelta(minutes=2)) == OK
    assert pedir({"accion": "definirPin", "correo": KINE, "pinActual": pin, "pinNuevo": CLAVE},
                 token=None)["error"] == "PIN_ACTUAL_INCORRECTO"   # y usar el código anula el temporal
    tercero = _recibir(pedir, encendido, ahora=AHORA + timedelta(minutes=4))
    assert pedir({"accion": "definirPin", "correo": KINE, "pinActual": NUEVA, "pinNuevo": CLAVE}, token=None) == OK
    assert _usar(pedir, tercero, ahora=AHORA + timedelta(minutes=4)) == NO


@con_bases
def test_dos_a_la_vez_con_el_mismo_codigo_gana_uno(pedir, dotacion, encendido, monkeypatch):
    """El segundo entra entero entre que el primero da el código por bueno y lo gasta."""
    clave = _recibir(pedir, encendido)
    original, segundo = codigo._codigo_correcto, []

    def con_otro_en_medio(*a):
        bueno = original(*a)
        if not segundo:
            segundo.append(None)
            segundo[0] = codigo.definir_con_codigo({"correo": KINE, "codigo": clave, "pinNuevo": NUEVA}, AHORA, "ip")
        return bueno

    monkeypatch.setattr(codigo, "_codigo_correcto", con_otro_en_medio)
    assert _usar(pedir, clave, nueva="clave-inventada-3") == NO
    assert segundo == [OK]
    assert _login(pedir, pin=NUEVA)["ok"] is True


@con_bases
def test_la_base_ocupada_se_reintenta(pedir, dotacion, encendido, monkeypatch):
    from rce.logica.candado import Ocupado
    clave = _recibir(pedir, encendido)

    def ocupado(*a):
        raise Ocupado("movil")
    with monkeypatch.context() as m:
        m.setattr(codigo, "bajo_candado", ocupado)
        assert _usar(pedir, clave) == OCUPADO
    assert _usar(pedir, clave) == OK


@con_bases
def test_durante_el_corte_sigue(pedir, dotacion, encendido, settings):
    settings.RCE_SOLO_LECTURA = True   # como login y definirPin: no toca nada clínico
    assert _usar(pedir, _recibir(pedir, encendido)) == OK


# --- Antes de encenderlo (revisión del PR #125) ------------------------------------------------------------------

TOPES = {"MOVIL_CODIGO_TOPE_ORIGEN_HORA": 1000, "MOVIL_CODIGO_TOPE_CORREO_HORA": 3, "MOVIL_CODIGO_TOPE_CORREO_DIA": 6,
         "MOVIL_CODIGO_TOPE_TOTAL_DIA": 1000}


def _topes(m):
    (_, (hora, _), (dia, _)) = m.MOVIL_CODIGO_LIMITES_CORREO
    return [m.MOVIL_CODIGO_LIMITE_ORIGEN[0], hora, dia, m.MOVIL_CODIGO_LIMITE_TOTAL[0]]


def test_topes_en_el_env(settings_produccion, monkeypatch):  # noqa: F811
    for nombre in TOPES:
        monkeypatch.setenv(nombre, "")
    assert _topes(settings_produccion.recargar()) == list(TOPES.values())
    for i, nombre in enumerate(TOPES):
        monkeypatch.setenv(nombre, str(i + 20))
    assert _topes(settings_produccion.recargar()) == [20, 21, 22, 23]
    for malo in ("0", "-1", "muchos", "1.5"):
        monkeypatch.setenv("MOVIL_CODIGO_TOPE_TOTAL_DIA", malo)
        with pytest.raises(ImproperlyConfigured, match="MOVIL_CODIGO_TOPE_TOTAL_DIA"):
            settings_produccion.recargar()


@con_bases
def test_ochenta_personas_en_una_hora_con_reintentos_y_pedidos_falsos(pedir, dotacion, encendido):
    """Todo el hospital sale por una IP: 300 pedidos falsos y 80 personas que piden tres veces cada una."""
    gente = [f"k{i}@inventado.test" for i in range(80)]
    for para in gente:
        repo.insertar("MOVIL_USUARIOS", {"correo": para, "nombre": "Inventada"})
    for i in range(300):
        assert _pedir(pedir, para=f"falso{i}@inventado.test") == OK
    for minuto in range(0, 45):
        ahora = AHORA + timedelta(minutes=minuto)
        if minuto in (0, 15, 30):
            assert all(_pedir(pedir, para=para, ahora=ahora) == OK for para in gente)
        codigo.despachar(ahora)
    assert all(sum(p == para for p, _ in encendido.enviados) == 3 for para in gente)


@con_bases
def test_los_reintentos_no_gastan_el_total_del_dia(pedir, dotacion, encendido, settings):
    settings.MOVIL_CODIGO_LIMITE_TOTAL = (2, timedelta(hours=24))
    encendido.error = {KINE: smtplib.SMTPDataError(451, b"despues")}
    _pedir(pedir)
    for minuto in range(3):
        codigo.despachar(AHORA + timedelta(minutes=minuto))
    _pedir(pedir, para=KINE2, ahora=AHORA + timedelta(minutes=3))
    codigo.despachar(AHORA + timedelta(minutes=3))
    assert [p for p, _ in encendido.enviados] == [KINE2]


@con_bases
def test_los_errores_se_auditan_juntos_cada_quince_minutos(pedir, dotacion, encendido):
    for i in range(40):
        _usar(pedir, "12345678", para=f"falso{i}@inventado.test")
    for _ in range(3):
        _usar(pedir, "12345678", ahora=AHORA + timedelta(minutes=2))
    assert auditoria() == []   # en la petición, nada distinto entre un correo de la unidad y uno ajeno
    codigo.despachar(AHORA + timedelta(minutes=14))
    assert auditoria() == []
    codigo.despachar(AHORA + timedelta(minutes=16))
    esperado = [("", "codigo_fallido", "40 intentos, correos ajenos a la unidad"), (KINE, "codigo_fallido", "3 intentos")]
    assert sorted(auditoria()) == esperado
    codigo.despachar(AHORA + timedelta(minutes=40))
    assert sorted(auditoria()) == esperado
    # Juntarlos no borra el tope por origen.
    assert Intento.objects.filter(clave__startswith="mk:o:").count() == 43


@con_bases
def test_con_la_bitacora_en_el_repuesto_no_se_vuelven_a_anotar_cada_minuto(pedir, dotacion, encendido):
    """Los errores se borran cuando su línea ya está escrita: la del repuesto también cuenta."""
    from rce.api.pruebas.test_bitacora_junto_al_cambio import bitacora_rota
    from rce.logica import repuesto
    _usar(pedir, "12345678")
    with bitacora_rota(con_repuesto=True):
        for minuto in (16, 17, 18):
            codigo.despachar(AHORA + timedelta(minutes=minuto))
        assert len(repuesto.lineas("MOVIL_AUDITORIA")) == 1
    repuesto.traspasar(AHORA)
    codigo.despachar(AHORA + timedelta(minutes=19))
    assert auditoria() == [(KINE, "codigo_fallido", "1 intentos")]


@con_bases
def test_otra_anotacion_en_el_repuesto_no_se_toma_por_la_de_los_errores(pedir, dotacion, encendido):
    from rce.logica import repuesto
    cuando = iso(AHORA)
    repuesto.guardar("MOVIL_AUDITORIA", {"registradoEn": cuando, "usuario": KINE, "accion": "otra", "detalle": "1 intentos"}, AHORA)
    assert codigo._errores_auditados(AHORA - timedelta(hours=1)) == set()
    repuesto.guardar("MOVIL_AUDITORIA", {"registradoEn": cuando, "usuario": KINE, "accion": "codigo_fallido",
                                         "detalle": "1 intentos"}, AHORA)
    assert codigo._errores_auditados(AHORA - timedelta(hours=1)) == {(cuando, KINE, "1 intentos")}


@con_bases
@pytest.mark.parametrize("rota", ["rce_x_bitacora_repuesto", "rce_movil_auditoria"])
def test_sin_poder_auditar_los_errores_los_codigos_salen_igual(pedir, dotacion, encendido, caplog, rota):
    from django.db import OperationalError, connections

    def sin_tabla(execute, sql, params, many, context):
        if rota in sql:
            raise OperationalError(1146, f"Table doesn't exist ({KINE})")
        return execute(sql, params, many, context)

    _usar(pedir, "12345678")
    _pedir(pedir, ahora=AHORA + timedelta(minutes=16))
    with connections["rce"].execute_wrapper(sin_tabla):
        r = codigo.despachar(AHORA + timedelta(minutes=16))
    assert r["enviados"] == 1 and len(encendido.enviados) == 1
    assert "CODIGO_AUDITORIA" in caplog.text and "OperationalError" in caplog.text and KINE not in caplog.text
    codigo.despachar(AHORA + timedelta(minutes=17))   # no se perdieron: entran al volver la tabla
    assert (KINE, "codigo_fallido", "1 intentos") in auditoria()


@con_bases
def test_apagarlo_no_pierde_los_errores_por_auditar(pedir, dotacion, encendido, settings):
    """Justo lo que se hace ante un ataque."""
    _usar(pedir, "12345678")
    settings.MOVIL_CODIGO_CORREO = False
    assert codigo.despachar(AHORA + timedelta(minutes=16)) is None
    assert auditoria() == [(KINE, "codigo_fallido", "1 intentos")]


@con_bases
@pytest.mark.parametrize("escribe", [False, True])
def test_si_el_cron_muere_a_medias_no_pierde_ni_repite(pedir, dotacion, encendido, monkeypatch, escribe):
    for para in (KINE, KINE2, NADIE):
        _usar(pedir, "12345678", para=para)
    original, veces = codigo.auditoria.registrar, []

    def morir(*a):
        veces.append(1)
        if len(veces) < 2:
            return original(*a)
        if escribe:
            original(*a)
        raise SystemExit(1)

    with monkeypatch.context() as m:
        m.setattr(codigo.auditoria, "registrar", morir)
        with pytest.raises(SystemExit):
            codigo.despachar(AHORA + timedelta(minutes=16))
    _usar(pedir, "12345678", ahora=AHORA + timedelta(minutes=17))   # uno nuevo no cambia el grupo que quedó a medias
    codigo.despachar(AHORA + timedelta(minutes=18))
    ajeno = ("", "codigo_fallido", "1 intentos, correos ajenos a la unidad")
    antes = sorted([ajeno, (KINE, "codigo_fallido", "1 intentos"), (KINE2, "codigo_fallido", "1 intentos")])
    assert sorted(auditoria()) == antes
    codigo.despachar(AHORA + timedelta(minutes=31))
    assert sorted(auditoria()) == sorted(antes + [(KINE, "codigo_fallido", "1 intentos")])


@con_bases
def test_si_la_auditoria_no_se_pudo_escribir_se_reintenta(pedir, dotacion, encendido, monkeypatch):
    _usar(pedir, "12345678")
    with monkeypatch.context() as m:
        m.setattr(codigo.auditoria, "registrar", lambda *a: None)   # se traga su error, como la de verdad
        codigo.despachar(AHORA + timedelta(minutes=16))
    codigo.despachar(AHORA + timedelta(minutes=17))
    codigo.despachar(AHORA + timedelta(minutes=18))
    assert auditoria() == [(KINE, "codigo_fallido", "1 intentos")]


@con_bases
def test_si_la_conexion_se_corto_no_se_toma_a_la_persona_siguiente(pedir, dotacion, encendido):
    def cortar(para, clave):
        encendido.sana = False
        raise smtplib.SMTPRecipientsRefused({para: (421, b"muchos correos")})
    encendido.al_enviar = cortar
    for para in (KINE, KINE2):
        _pedir(pedir, para=para)
    codigo.despachar(AHORA)
    assert CodigoCorreo.objects.get(correo=KINE).envios == 1
    segunda = CodigoCorreo.objects.get(correo=KINE2)
    assert (segunda.estado, segunda.envios) == (CodigoCorreo.PENDIENTE, 0)
    encendido.al_enviar, encendido.sana = None, True
    codigo.despachar(AHORA + timedelta(minutes=1))
    assert sorted(p for p, _ in encendido.enviados) == [KINE2, KINE]


class _Smtp421(socketserver.StreamRequestHandler):
    """Servidor de correo local: en la primera conexión despide con 421 en `server.donde`; después atiende bien."""

    def handle(self):
        self.server.conexiones += 1
        self.wfile.write(b"220 inventado\r\n")
        while linea := self.rfile.readline():
            orden = linea[:4].upper().strip()
            if orden == self.server.donde and self.server.conexiones == 1:
                self.wfile.write(b"421 hasta luego\r\n")
                return
            if orden == b"DATA":
                self.wfile.write(b"354 dale\r\n")
                while self.rfile.readline() != b".\r\n":
                    pass
                self.server.recibidos += 1
            self.wfile.write(b"250 ok\r\n")


@con_bases
@pytest.mark.parametrize("donde", [b"MAIL", b"RCPT", b"DATA", b"NOOP"])
def test_un_421_de_un_servidor_de_verdad_no_gasta_el_intento_ajeno(pedir, dotacion, settings, llaves, monkeypatch, donde):
    from django.core.mail.backends.smtp import EmailBackend
    _ajustes_smtp(settings, 587)
    settings.MOVIL_SIN_LLAVE = settings.MOVIL_CODIGO_CORREO = True
    servidor = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Smtp421)
    servidor.daemon_threads, servidor.donde, servidor.conexiones, servidor.recibidos = True, donde, 0, 0
    monkeypatch.setattr(correo, "preparar", lambda: EmailBackend(
        host="127.0.0.1", port=servidor.server_address[1], username="", password="", use_tls=False, timeout=5))
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        for para in (KINE, KINE2):
            _pedir(pedir, para=para)
        codigo.despachar(AHORA)
        assert CodigoCorreo.objects.get(correo=KINE2).envios == 0
        codigo.despachar(AHORA + timedelta(minutes=1))
        assert servidor.recibidos == 2 and servidor.conexiones == 2
        assert CodigoCorreo.objects.get(correo=KINE2).envios == 1
    finally:
        servidor.shutdown()
        servidor.server_close()


# --- El código no queda en ninguna parte ---------------------------------------------------------------------------

@con_bases
def test_ni_el_codigo_ni_el_correo_quedan_en_claro(pedir, dotacion, encendido, caplog, capsys, monkeypatch):
    from tens import reloj
    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    caplog.set_level(0)
    vistos = []
    encendido.al_enviar = lambda para, clave: vistos.append(clave)
    encendido.error = {KINE2: smtplib.SMTPRecipientsRefused({KINE2: (550, b"no")})}
    for para in (KINE, KINE2, NADIE):
        _pedir(pedir, para=para)
    salida = io.StringIO()
    call_command("kaptus_minuto", stdout=salida, stderr=salida)
    _usar(pedir, _otro(vistos[0]))
    texto = salida.getvalue() + "".join(capsys.readouterr()) + caplog.text
    assert "1 enviados" in texto and "SMTPRecipientsRefused" in texto
    base = json.dumps(list(CodigoCorreo.objects.values()) + list(Intento.objects.values())
                      + list(Credencial.objects.values()), default=str) + str(auditoria())
    for clave in vistos:
        assert clave not in texto and clave not in base
    assert "@" not in texto
    assert NADIE not in base
    assert all("@" not in i.clave for i in Intento.objects.all())


# --- Cron ----------------------------------------------------------------------------------------------------------

@con_bases
def test_el_minuto_envia_aunque_falle_el_censo(pedir, dotacion, encendido, monkeypatch):
    from tens import reloj
    from tens.servicio import censo
    _pedir(pedir)
    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    monkeypatch.setattr(censo, "filas_de_ensayo", lambda: "no es lista")
    with pytest.raises(CommandError, match="censo"):
        call_command("kaptus_minuto", stdout=io.StringIO())
    assert len(encendido.enviados) == 1


@con_bases
def test_un_error_del_despacho_no_tapa_el_del_censo_ni_muestra_datos(dotacion, encendido, monkeypatch):
    def romper(*a):
        raise RuntimeError(f"falló con {KINE}")
    from tens.servicio import censo
    monkeypatch.setattr(codigo, "despachar", romper)
    monkeypatch.setattr(censo, "filas_de_ensayo", lambda: "no es lista")
    salida = io.StringIO()
    with pytest.raises(CommandError, match="censo"):
        call_command("kaptus_minuto", stdout=salida, stderr=salida)
    assert "RuntimeError" in salida.getvalue() and KINE not in salida.getvalue()


@con_bases
def test_la_noche_avisa_los_fallos_y_purga_a_las_24_horas(dotacion, encendido, monkeypatch):
    from tens import reloj
    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    CodigoCorreo.objects.create(correo=KINE, pedido_en=AHORA - timedelta(hours=5), estado=CodigoCorreo.FALLIDO)
    CodigoCorreo.objects.create(correo=KINE, pedido_en=AHORA - timedelta(hours=25), estado=CodigoCorreo.FALLIDO)
    errores = io.StringIO()
    call_command("kaptus_noche", stdout=io.StringIO(), stderr=errores)
    assert "1 " in errores.getvalue() and "código" in errores.getvalue() and KINE not in errores.getvalue()
    assert CodigoCorreo.objects.count() == 1
    CodigoCorreo.objects.all().delete()
    errores = io.StringIO()
    call_command("kaptus_noche", stdout=io.StringIO(), stderr=errores)
    assert errores.getvalue() == ""


# --- El correo -----------------------------------------------------------------------------------------------------

def _ajustes_smtp(settings, puerto):
    settings.MOVIL_SMTP_HOST, settings.MOVIL_SMTP_PUERTO = "smtp.inventado.test", puerto
    settings.MOVIL_SMTP_USUARIO, settings.MOVIL_SMTP_CLAVE = "casilla@inventado.test", "clave-smtp-inventada"
    settings.MOVIL_CORREO_REMITENTE = "casilla@inventado.test"


@pytest.mark.parametrize("puerto,ssl,tls", [(465, True, False), (587, False, True), (25, False, True)])
def test_la_conexion_va_siempre_cifrada_y_con_diez_segundos(settings, puerto, ssl, tls):
    _ajustes_smtp(settings, puerto)
    c = correo.preparar()
    assert (c.host, c.port, c.use_ssl, c.use_tls, c.timeout, c.fail_silently) == (
        "smtp.inventado.test", puerto, ssl, tls, 10, False)
    assert (c.username, c.password) == ("casilla@inventado.test", "clave-smtp-inventada")


def test_el_texto_del_correo(settings):
    _ajustes_smtp(settings, 587)
    m = correo.mensaje(KINE, "01234567", conexion=None)
    assert m.to == [KINE] and "casilla@inventado.test" in m.from_email
    assert "01234567" in m.body and "30 minutos" in m.body and "http" not in m.body
    assert "01234567" not in m.subject   # el asunto se ve en la pantalla bloqueada
    assert m.extra_headers["Auto-Submitted"] == "auto-generated"


# --- Revisar los correos de la dotación ----------------------------------------------------------------------------

@con_bases
def test_revisar_correos_da_solo_conteos_y_filas(dotacion):
    for f in ({"correo": "", "nombre": "Sin Correo"}, {"correo": "KINE.UNO@inventado.test", "nombre": "Repetida"},
              {"correo": "alguien@gmial.com", "nombre": "Dominio Malo"}, {"correo": "otra@gmail.com", "nombre": "Bien"}):
        repo.insertar("MOVIL_USUARIOS", f)
    salida = io.StringIO()
    call_command("movil_correos_revisar", stdout=salida)
    texto = salida.getvalue()
    assert dict(l.split("=") for l in texto.split()) == {"total": "9", "vacios": "1", "mal_escritos": "1",
                                                         "repetidos": "1", "sin_nombre": "1", "dominio_sospechoso": "1"}
    salida = io.StringIO()
    call_command("movil_correos_revisar", "--filas", stdout=salida)
    assert "@" not in texto + salida.getvalue() and "Dominio" not in salida.getvalue()
    filas = dict(l.split(": ") for l in salida.getvalue().splitlines() if ": " in l)
    numeros = [f for f, _ in repo.columna("MOVIL_USUARIOS", "correo")]
    assert filas == {"vacios": str(numeros[5]), "mal_escritos": str(numeros[4]), "repetidos": str(numeros[6]),
                     "sin_nombre": str(numeros[3]), "dominio_sospechoso": str(numeros[7])}
