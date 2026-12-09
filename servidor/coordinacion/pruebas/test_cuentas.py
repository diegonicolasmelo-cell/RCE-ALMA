"""Tarea 4 de la etapa 2: cuentas de coordinación con segundo factor (TOTP) e invitación de un solo uso.

Solo correos de prueba (dominio e.test) y contraseñas de prueba; nada real."""
import getpass
import hashlib
import json
import logging
import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client
from django_otp.oath import TOTP, totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from coordinacion.models import InvitacionCoordinacion
from tens import reloj
from tens.formato import iso
from tens.models import Auditoria, Intento

CLAVE = "clave-de-prueba-larga-1"  # contraseña de prueba, no real
URL = "https://kaptus.e.test"


# ---------------------------------------------------------------------------
# Ayudas y fixtures
# ---------------------------------------------------------------------------

def _usuario(correo, permiso=True, totp_confirmado=False):
    u = get_user_model().objects.create_user(username=correo, email=correo, password=CLAVE)
    if permiso:
        u.user_permissions.add(Permission.objects.get(content_type__app_label="tens", codename="administrar"))
    d = TOTPDevice.objects.create(user=u, name="principal", confirmed=True) if totp_confirmado else None
    return u, d


def _codigo(d, desfase=0):
    return f"{(totp(d.bin_key, d.step, d.t0, d.digits, d.drift) + desfase) % 10 ** d.digits:06d}"


def totp_t(d):
    return TOTP(d.bin_key, d.step, d.t0, d.digits, d.drift).t()


def _entrar(client, correo, clave=CLAVE, **extra):
    return client.post("/coordinacion/entrar", {"correo": correo, "contrasena": clave}, **extra)


def _segundo(client, codigo):
    return client.post("/coordinacion/segundo-factor", {"codigo": codigo})


@pytest.fixture
def reloj_libre():
    """Deja el reloj del servidor como estaba (las pruebas que lo adelantan usan reloj.fijar)."""
    yield reloj
    reloj.fijar(None)


@pytest.fixture
def client_sin_csrf_estricto():
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def coordinadora(db):
    return _usuario("coordinadora@e.test")[0]


@pytest.fixture
def coordinadora_con_totp(db):
    return _usuario("coordinadora@e.test", totp_confirmado=True)


@pytest.fixture
def usuario_verificado_sin_permiso(db):
    return _usuario("sinpermiso@e.test", permiso=False, totp_confirmado=True)


@pytest.fixture
def url_publica(settings):
    settings.KAPTUS_URL_PUBLICA = URL
    return URL


def _invitar(correo, capsys):
    call_command("kaptus_coordinacion_crear", "--correo", correo, "--invitar")
    salida = capsys.readouterr().out
    enlaces = re.findall(r"https://kaptus\.e\.test(/coordinacion/invitacion/([A-Za-z0-9_-]+))", salida)
    assert len(enlaces) == 1, "el enlace se imprime una sola vez"
    return enlaces[0][0], enlaces[0][1], salida


# ---------------------------------------------------------------------------
# Foco 2: la API del teléfono no pide CSRF ni cookie
# ---------------------------------------------------------------------------

def test_api_del_telefono_sigue_sin_csrf_ni_cookie(client_sin_csrf_estricto, llave, db):
    r = client_sin_csrf_estricto.post("/", data=json.dumps({"llave": llave, "accion": "x"}),
                                      content_type="text/plain", HTTP_ORIGIN="https://app.example.test")
    assert r.status_code == 200 and r.json()["error"] == "ACCION"
    assert not r.cookies, "la API del teléfono no deja cookies (ni de sesión ni de CSRF)"
    r = client_sin_csrf_estricto.post("/exec", data=json.dumps({"llave": llave, "accion": "x"}),
                                      content_type="text/plain")
    assert r.status_code == 200 and r.json()["error"] == "ACCION" and not r.cookies


def test_rutas_de_ensayo_siguen_sin_csrf(client_sin_csrf_estricto, settings, db):
    settings.KAPTUS_ENSAYO = True
    try:
        r = client_sin_csrf_estricto.post("/_ensayo/reloj", data=json.dumps({"iso": None}), content_type="text/plain")
        assert r.status_code == 200 and r.json()["ok"] is True
    finally:
        reloj.fijar(None)


def test_la_pantalla_si_exige_csrf(client_sin_csrf_estricto, coordinadora):
    r = _entrar(client_sin_csrf_estricto, "coordinadora@e.test")
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# Inicio de sesión en dos pasos
# ---------------------------------------------------------------------------

def test_sin_sesion_redirige_a_entrar(client, db):
    r = client.get("/coordinacion/")
    assert r.status_code == 302 and r["Location"] == "/coordinacion/entrar"


def test_sin_segundo_factor_no_entra_a_dotacion(client, coordinadora):
    r = _entrar(client, "coordinadora@e.test")
    assert r.status_code == 302 and r["Location"] == "/coordinacion/segundo-factor"
    r = client.get("/coordinacion/")
    assert r.status_code == 302 and r["Location"] == "/coordinacion/segundo-factor"


def test_con_totp_valido_entra(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    _entrar(client, " Coordinadora@E.test ")  # el correo se normaliza
    r = _segundo(client, _codigo(d))
    assert r.status_code == 302 and r["Location"] == "/coordinacion/"
    r = client.get("/coordinacion/")
    assert r.status_code == 200
    assert "no-store" in r["Cache-Control"]


def test_sin_permiso_administrar_da_403(client, usuario_verificado_sin_permiso):
    u, d = usuario_verificado_sin_permiso
    _entrar(client, u.username)
    assert _segundo(client, _codigo(d)).status_code == 302
    assert client.get("/coordinacion/").status_code == 403


def test_codigo_totp_errado_no_verifica(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    _entrar(client, u.username)
    r = _segundo(client, _codigo(d, desfase=500_000))
    assert r.status_code == 200
    assert client.get("/coordinacion/")["Location"] == "/coordinacion/segundo-factor"


def test_codigo_totp_repetido_no_sirve_dos_veces(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    codigo = _codigo(d)
    _entrar(client, u.username)
    assert _segundo(client, codigo).status_code == 302
    t_usado = TOTPDevice.objects.get(pk=d.pk).last_t
    assert t_usado == totp_t(d)  # django-otp anotó el paso de este código
    client.post("/coordinacion/salir")
    assert client.get("/coordinacion/")["Location"] == "/coordinacion/entrar"
    _entrar(client, u.username)
    r = _segundo(client, codigo)
    assert r.status_code == 200
    assert client.get("/coordinacion/")["Location"] == "/coordinacion/segundo-factor"


def test_salir_solo_por_post(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    _entrar(client, u.username)
    _segundo(client, _codigo(d))
    assert client.get("/coordinacion/salir").status_code == 405
    assert client.get("/coordinacion/").status_code == 200


# ---------------------------------------------------------------------------
# Límites y auditoría
# ---------------------------------------------------------------------------

def test_cinco_contraseñas_erradas_cortan_la_cuenta_15_minutos(client, coordinadora, reloj_libre):
    for _ in range(5):
        r = _entrar(client, "coordinadora@e.test", "errada-0000")
        assert r.status_code == 200
    r = _entrar(client, "coordinadora@e.test")  # la correcta tampoco entra mientras dura el corte
    assert r.status_code == 200 and "_auth_user_id" not in client.session
    assert "Demasiados intentos" in r.content.decode()
    reloj_libre.fijar(iso(reloj_libre.ahora() + timedelta(minutes=15, seconds=1)))
    r = _entrar(client, "coordinadora@e.test")
    assert r.status_code == 302 and r["Location"] == "/coordinacion/segundo-factor"


def test_veinte_fallos_por_origen_cortan_el_origen(client, db):
    for i in range(20):
        _entrar(client, f"nadie{i}@e.test", "errada-0000")
    _usuario("otra@e.test")
    r = _entrar(client, "otra@e.test")
    assert r.status_code == 200 and "Demasiados intentos" in r.content.decode()
    otro = Client(REMOTE_ADDR="10.9.9.9")
    assert _entrar(otro, "otra@e.test").status_code == 302


def test_codigos_totp_errados_tambien_cuentan_para_la_cuenta(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    _entrar(client, u.username)
    for _ in range(5):
        TOTPDevice.objects.filter(pk=d.pk).update(throttling_failure_count=0, throttling_failure_timestamp=None)
        _segundo(client, _codigo(d, desfase=500_000))
    TOTPDevice.objects.filter(pk=d.pk).update(throttling_failure_count=0, throttling_failure_timestamp=None)
    r = _segundo(client, _codigo(d))
    assert r.status_code == 200 and "Demasiados intentos" in r.content.decode()


def test_ninguna_clave_de_intento_guarda_el_correo(client, coordinadora):
    _entrar(client, "coordinadora@e.test", "errada-0000")
    claves = list(Intento.objects.values_list("clave", flat=True))
    assert claves and all("@" not in c and "coordinadora" not in c for c in claves)
    assert "c:c:#" + hashlib.sha256(b"coordinadora@e.test").hexdigest() in claves


def test_auditoria_de_entrar_y_fallar_sin_contraseña_ni_codigo(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    _entrar(client, u.username, "errada-0000")
    _entrar(client, "nadie@e.test", "errada-0000")
    _entrar(client, u.username)
    codigo = _codigo(d)
    _segundo(client, codigo)
    fallos = list(Auditoria.objects.filter(accion="coord_fallo"))
    entradas = list(Auditoria.objects.filter(accion="coord_entrar"))
    assert len(fallos) == 2 and len(entradas) == 1
    assert entradas[0].quien == u.username
    assert sorted(f.quien for f in fallos) == ["", u.username]  # un correo sin cuenta no queda anotado
    for a in Auditoria.objects.all():
        texto = a.quien + " " + a.detalle
        assert "errada" not in texto and CLAVE not in texto and codigo not in texto and "nadie" not in texto


# ---------------------------------------------------------------------------
# Comando kaptus_coordinacion_crear
# ---------------------------------------------------------------------------

def test_comando_crear_no_acepta_contraseña_por_argumento(db):
    for opcion in ("--password", "--contrasena", "--contraseña", "--clave"):
        with pytest.raises(CommandError):
            call_command("kaptus_coordinacion_crear", "--correo", "m@e.test", opcion, "x")
    assert not get_user_model().objects.filter(username="m@e.test").exists()


def test_comando_crear_pide_la_contraseña_dos_veces_y_crea_totp_confirmado(db, monkeypatch, capsys, caplog):
    preguntas = []
    monkeypatch.setattr(getpass, "getpass", lambda texto="": preguntas.append(texto) or CLAVE)
    with caplog.at_level(logging.DEBUG):
        call_command("kaptus_coordinacion_crear", "--correo", "Manuel@E.test")
    assert len(preguntas) == 2
    u = get_user_model().objects.get(username="manuel@e.test")
    assert u.check_password(CLAVE) and u.has_perm("tens.administrar")
    d = TOTPDevice.objects.get(user=u)
    assert d.confirmed
    salida = capsys.readouterr().out
    assert CLAVE not in salida and CLAVE not in caplog.text
    assert d.key not in caplog.text
    assert "█" in salida or "▀" in salida  # el QR va a la terminal


def test_comando_crear_con_contraseñas_distintas_no_crea_nada(db, monkeypatch):
    respuestas = iter([CLAVE, CLAVE + "x"])
    monkeypatch.setattr(getpass, "getpass", lambda texto="": next(respuestas))
    with pytest.raises(CommandError):
        call_command("kaptus_coordinacion_crear", "--correo", "m@e.test")
    assert not get_user_model().objects.filter(username="m@e.test").exists()


def test_comando_crear_rechaza_correo_repetido(db, monkeypatch):
    _usuario("m@e.test")
    monkeypatch.setattr(getpass, "getpass", lambda texto="": CLAVE)
    with pytest.raises(CommandError) as e:
        call_command("kaptus_coordinacion_crear", "--correo", "M@e.test")
    assert "m@e.test" not in str(e.value).lower()


def test_invitar_sin_url_publica_falla_con_mensaje_claro(db, settings):
    settings.KAPTUS_URL_PUBLICA = ""
    with pytest.raises(CommandError) as e:
        call_command("kaptus_coordinacion_crear", "--correo", "diego@e.test", "--invitar")
    assert "KAPTUS_URL_PUBLICA" in str(e.value)
    assert not get_user_model().objects.filter(username="diego@e.test").exists()


# ---------------------------------------------------------------------------
# Invitación de un solo uso
# ---------------------------------------------------------------------------

def test_invitacion_crea_dispositivo_propio_y_se_usa_una_vez(client, db, url_publica, capsys):
    ruta, token, _ = _invitar("diego@e.test", capsys)
    u = get_user_model().objects.get(username="diego@e.test")
    assert not u.has_usable_password() and u.has_perm("tens.administrar")
    assert not TOTPDevice.objects.filter(user=u, confirmed=True).exists()

    r = client.get(ruta)
    assert r.status_code == 200 and "no-store" in r["Cache-Control"]
    assert r.get("Referrer-Policy") != "no-referrer"  # rompería el POST por CSRF (Origin: null)
    assert "<svg" in r.content.decode()  # el QR propio, sin JavaScript
    assert "<script" not in r.content.decode()
    d = TOTPDevice.objects.get(user=u, confirmed=False)
    assert client.get(ruta).status_code == 200
    assert TOTPDevice.objects.filter(user=u).count() == 1  # recargar no cambia el QR

    r = client.post(ruta, {"contrasena": CLAVE, "contrasena2": CLAVE, "codigo": _codigo(d)})
    assert r.status_code == 302 and r["Location"] == "/coordinacion/"
    assert client.get("/coordinacion/").status_code == 200
    d.refresh_from_db()
    u.refresh_from_db()
    assert d.confirmed and u.check_password(CLAVE)
    assert InvitacionCoordinacion.objects.get(usuario=u).usada_en is not None
    assert Auditoria.objects.filter(accion="coord_entrar", quien="diego@e.test").exists()

    otro = Client()
    assert otro.get(ruta).status_code == 404
    assert otro.post(ruta, {"contrasena": "otra-clave-larga-2", "contrasena2": "otra-clave-larga-2",
                            "codigo": "000000"}).status_code == 404
    u.refresh_from_db()
    assert u.check_password(CLAVE)


def test_invitacion_vencida_o_con_codigo_errado_no_confirma(client, db, url_publica, capsys, reloj_libre):
    ruta, token, _ = _invitar("diego@e.test", capsys)
    u = get_user_model().objects.get(username="diego@e.test")
    client.get(ruta)
    d = TOTPDevice.objects.get(user=u, confirmed=False)

    r = client.post(ruta, {"contrasena": CLAVE, "contrasena2": CLAVE, "codigo": _codigo(d, desfase=500_000)})
    assert r.status_code == 200
    d.refresh_from_db()
    u.refresh_from_db()
    assert not d.confirmed and not u.has_usable_password()
    assert InvitacionCoordinacion.objects.get(usuario=u).usada_en is None
    assert not TOTPDevice.objects.filter(user=u, confirmed=True).exists()

    inv = InvitacionCoordinacion.objects.get(usuario=u)
    assert inv.vence - timedelta(hours=24) <= reloj_libre.ahora()
    reloj_libre.fijar(iso(inv.vence + timedelta(seconds=1)))
    assert client.get(ruta).status_code == 404
    TOTPDevice.objects.filter(pk=d.pk).update(throttling_failure_count=0, throttling_failure_timestamp=None)
    r = client.post(ruta, {"contrasena": CLAVE, "contrasena2": CLAVE, "codigo": _codigo(d)})
    assert r.status_code == 404
    d.refresh_from_db()
    assert not d.confirmed


def test_invitacion_con_token_desconocido_da_404(client, db):
    assert client.get("/coordinacion/invitacion/" + "a" * 43).status_code == 404
    assert client.get("/coordinacion/invitacion/x").status_code == 404


def test_invitacion_guarda_solo_la_huella_del_token(db, url_publica, capsys, caplog):
    with caplog.at_level(logging.DEBUG):
        ruta, token, salida = _invitar("diego@e.test", capsys)
    inv = InvitacionCoordinacion.objects.get(usuario__username="diego@e.test")
    assert inv.huella == hashlib.sha256(token.encode()).hexdigest()
    assert inv.huella == inv.huella.lower() and len(inv.huella) == 64
    assert token not in caplog.text
    with connection.cursor() as cursor:
        for tabla in connection.introspection.table_names():
            cursor.execute(f"SELECT * FROM {connection.ops.quote_name(tabla)}")
            for fila in cursor.fetchall():
                assert token not in " ".join(str(v) for v in fila), f"el token quedó en {tabla}"


# ---------------------------------------------------------------------------
# Ajustes
# ---------------------------------------------------------------------------

def test_cookie_de_sesion_secure_httponly_strict_sin_debug(settings_produccion):
    s = settings_produccion
    assert s.SESSION_COOKIE_SECURE and s.SESSION_COOKIE_HTTPONLY and s.SESSION_COOKIE_SAMESITE == "Strict"
    assert s.CSRF_COOKIE_SECURE and s.CSRF_COOKIE_SAMESITE == "Strict"
    assert s.SESSION_COOKIE_AGE == 8 * 60 * 60
    for m in ("django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
              "django.contrib.auth.middleware.AuthenticationMiddleware", "django_otp.middleware.OTPMiddleware",
              "django.contrib.messages.middleware.MessageMiddleware",
              "django.middleware.clickjacking.XFrameOptionsMiddleware"):
        assert m in s.MIDDLEWARE
    assert s.MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware") < s.MIDDLEWARE.index(
        "django_otp.middleware.OTPMiddleware")
    assert "django.contrib.admin" not in s.INSTALLED_APPS


def test_la_cookie_que_sale_lleva_las_banderas(client, coordinadora, settings, settings_produccion):
    settings.SESSION_COOKIE_SECURE = settings_produccion.SESSION_COOKIE_SECURE
    settings.SESSION_COOKIE_HTTPONLY = settings_produccion.SESSION_COOKIE_HTTPONLY
    settings.SESSION_COOKIE_SAMESITE = settings_produccion.SESSION_COOKIE_SAMESITE
    r = _entrar(client, "coordinadora@e.test", secure=True)
    galleta = r.cookies["sessionid"]
    assert galleta["secure"] and galleta["httponly"] and galleta["samesite"] == "Strict"
    assert int(galleta["max-age"]) == 8 * 60 * 60


def test_existe_el_permiso_tens_administrar_despues_de_migrar(db):
    p = Permission.objects.get(content_type__app_label="tens", codename="administrar")
    assert p.content_type.model == "persona"


# ---------------------------------------------------------------------------
# Ronda 1 de revisión: CSRF real sobre HTTPS y rotación de la sesión
# ---------------------------------------------------------------------------

SITIO = "kaptus.e.test"
CABECERAS = {"secure": True, "HTTP_HOST": SITIO, "HTTP_ORIGIN": "https://" + SITIO,
             "HTTP_REFERER": "https://" + SITIO + "/coordinacion/entrar"}


def _token_csrf(respuesta):
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', respuesta.content.decode())
    assert m, "el formulario trae el token CSRF"
    return m.group(1)


@pytest.fixture
def navegador(settings):
    """Como un navegador sobre HTTPS: CSRF estricto, host de ensayo y cabeceras Origin/Referer del sitio."""
    settings.ALLOWED_HOSTS = [SITIO]
    return Client(enforce_csrf_checks=True)


def test_entrar_en_dos_pasos_con_csrf_real_sobre_https(navegador, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    r = navegador.get("/coordinacion/entrar", **CABECERAS)
    r = navegador.post("/coordinacion/entrar", {"correo": u.username, "contrasena": CLAVE,
                                                "csrfmiddlewaretoken": _token_csrf(r)}, **CABECERAS)
    assert r.status_code == 302 and r["Location"] == "/coordinacion/segundo-factor"
    r = navegador.get("/coordinacion/segundo-factor", **CABECERAS)
    r = navegador.post("/coordinacion/segundo-factor", {"codigo": _codigo(d), "csrfmiddlewaretoken": _token_csrf(r)},
                       **CABECERAS)
    assert r.status_code == 302 and r["Location"] == "/coordinacion/"
    assert navegador.get("/coordinacion/", **CABECERAS).status_code == 200


def test_invitacion_completa_con_csrf_real_sobre_https(navegador, db, url_publica, capsys):
    ruta, token, _ = _invitar("diego@e.test", capsys)
    r = navegador.get(ruta, **CABECERAS)
    assert r.status_code == 200
    d = TOTPDevice.objects.get(user__username="diego@e.test", confirmed=False)
    datos = {"contrasena": CLAVE, "contrasena2": CLAVE, "codigo": _codigo(d), "csrfmiddlewaretoken": _token_csrf(r)}
    nulo = dict(CABECERAS, HTTP_ORIGIN="null")
    assert navegador.post(ruta, datos, **nulo).status_code == 403  # lo que pasaría con Referrer-Policy no-referrer
    r = navegador.post(ruta, datos, **dict(CABECERAS, HTTP_REFERER="https://" + SITIO + ruta))
    assert r.status_code == 302 and r["Location"] == "/coordinacion/"
    assert navegador.get("/coordinacion/", **CABECERAS).status_code == 200


def test_la_clave_de_sesion_cambia_tras_la_contraseña_y_tras_el_totp(client, coordinadora_con_totp):
    u, d = coordinadora_con_totp
    client.get("/coordinacion/entrar")
    client.session.save()  # una sesión anónima previa (la que intentaría fijar un atacante)
    s = client.session
    s["marca"] = 1
    s.save()
    antes = client.cookies["sessionid"].value
    _entrar(client, u.username)
    tras_contraseña = client.cookies["sessionid"].value
    _segundo(client, _codigo(d))
    tras_totp = client.cookies["sessionid"].value
    assert len({antes, tras_contraseña, tras_totp}) == 3
