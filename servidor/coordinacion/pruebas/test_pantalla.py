"""Pantalla de coordinación (Tarea 5, etapa 2): dotación, persona, código, configuración, censo y auditoría."""
import re

import pytest
from django.test import Client

from coordinacion.pruebas.conftest import CORREO_COORD
from tens.models import Auditoria, Paciente, Persona
from tens.pruebas.fabrica import AHORA
from tens.servicio import coordinacion

RUTAS_GET = ["/coordinacion/", "/coordinacion/persona/1", "/coordinacion/configuracion",
             "/coordinacion/censo-ensayo", "/coordinacion/auditoria"]
RUTAS_POST = ["/coordinacion/persona/1/codigo", "/coordinacion/persona/1/desbloquear",
              "/coordinacion/persona/1/desactivar"]


@pytest.fixture
def persona(db):
    return Persona.objects.create(correo="tens1@ensayo.cl", nombre="TENS Uno", turno="T1", rol="TENS")


def test_dotacion_lista_sin_mostrar_huellas(cliente_coord, persona_activa):
    p = persona_activa("tens1@ensayo.cl")
    coordinacion.codigo_activacion(p.correo, AHORA)
    p.refresh_from_db()
    assert p.pin and p.codigo_huella
    r = cliente_coord.get("/coordinacion/")
    html = r.content.decode()
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    assert p.correo in html and "Dar de alta" in html
    assert p.pin not in html and p.codigo_huella not in html


def test_alta_por_la_pantalla_audita_el_correo_de_la_cuenta(cliente_coord, db):
    r = cliente_coord.post("/coordinacion/", {"correo": "Nueva@E.test", "nombre": "Nueva", "turno": "T2",
                                               "rol": "TENS"})
    p = Persona.objects.get(correo="nueva@e.test")
    assert r.status_code == 302 and r["Location"] == f"/coordinacion/persona/{p.pk}"
    assert Auditoria.objects.get(accion="alta_persona").quien == CORREO_COORD


def test_alta_con_rol_invalido_no_crea(cliente_coord, db):
    r = cliente_coord.post("/coordinacion/", {"correo": "a@e.test", "nombre": "A", "turno": "T1", "rol": "JEFA"})
    assert r.status_code == 200 and not Persona.objects.exists()
    assert "Revisa" in r.content.decode()


def test_persona_se_edita(cliente_coord, persona):
    r = cliente_coord.get(f"/coordinacion/persona/{persona.pk}")
    assert r.status_code == 200 and "Emitir código de activación" in r.content.decode()
    r = cliente_coord.post(f"/coordinacion/persona/{persona.pk}", {"nombre": "Otro", "turno": "T4", "rol": "COORDINACION"})
    assert r.status_code == 302
    persona.refresh_from_db()
    assert (persona.nombre, persona.turno, persona.rol) == ("Otro", "T4", "COORDINACION")
    assert cliente_coord.get("/coordinacion/persona/9999").status_code == 404


def test_codigo_se_muestra_una_vez_y_no_se_guarda_en_cache(cliente_coord, persona):
    r = cliente_coord.post(f"/coordinacion/persona/{persona.pk}/codigo")
    assert r.status_code == 200 and "no-store" in r["Cache-Control"]
    codigo = re.search(r'class="codigo">([0-9A-F]{8})<', r.content.decode()).group(1)
    persona.refresh_from_db()
    assert persona.codigo_huella and codigo not in persona.codigo_huella
    a = Auditoria.objects.get(accion="codigo_emitido")
    assert a.quien == CORREO_COORD and codigo not in a.detalle
    # no queda en la sesión ni en los mensajes, y un GET posterior no lo repite
    for ruta in RUTAS_GET:
        h = cliente_coord.get(ruta.replace("/persona/1", f"/persona/{persona.pk}")).content.decode()
        assert codigo not in h
    assert cliente_coord.get(f"/coordinacion/persona/{persona.pk}/codigo").status_code == 405
    assert codigo not in str(dict(cliente_coord.session))


def test_codigo_para_desactivada_no_lo_emite(cliente_coord, persona):
    coordinacion.desactivar(persona.correo, AHORA)
    r = cliente_coord.post(f"/coordinacion/persona/{persona.pk}/codigo", follow=True)
    assert "desactivada" in r.content.decode() and r.redirect_chain


def test_desbloquear_reinicia_fallos(cliente_coord, persona):
    persona.bloqueada, persona.fallos = True, 5
    persona.save()
    r = cliente_coord.post(f"/coordinacion/persona/{persona.pk}/desbloquear")
    assert r.status_code == 302
    persona.refresh_from_db()
    assert (persona.bloqueada, persona.fallos) == (False, 0)
    assert Auditoria.objects.get(accion="desbloquear").quien == CORREO_COORD


def test_desactivar(cliente_coord, persona):
    assert cliente_coord.post(f"/coordinacion/persona/{persona.pk}/desactivar").status_code == 302
    persona.refresh_from_db()
    assert persona.estado == "DESACTIVADA"
    assert Auditoria.objects.get(accion="desactivar").quien == CORREO_COORD


def test_configuracion_interruptor_y_puente_deshabilitado(cliente_coord, db):
    r = cliente_coord.get("/coordinacion/configuracion")
    html = r.content.decode()
    assert "Disponible en la etapa 5" in html and "Solo lectura" in html
    assert re.search(r'value="PUENTE"[^>]*disabled', html)
    assert cliente_coord.post("/coordinacion/configuracion", {"escritura": "no"}).status_code == 302
    from tens.servicio import config
    assert config.leer()["escritura"] is False
    assert "Activar escritura" in cliente_coord.get("/coordinacion/configuracion").content.decode()
    cliente_coord.post("/coordinacion/configuracion", {"escritura": "si"})
    assert config.leer()["escritura"] is True
    cliente_coord.post("/coordinacion/configuracion", {"escritura": "talvez"})
    assert config.leer()["escritura"] is True


def test_censo_ensayo_guarda_y_no_devuelve_edades(cliente_coord, db):
    html = cliente_coord.get("/coordinacion/censo-ensayo").content.decode()
    assert "ensayo" in html and "Guardar censo de ensayo" in html and "no se cargan datos reales" in html.lower()
    texto = "pid-90;1;2026-12-05T10:00:00-03:00;F;67\npid-91;2;2026-12-06T10:00:00-03:00;;\n"
    r = cliente_coord.post("/coordinacion/censo-ensayo", {"filas": texto}, follow=True)
    html = r.content.decode()
    assert sorted(Paciente.objects.values_list("pid", flat=True)) == ["pid-90", "pid-91"]
    tabla = re.search(r"<table>.*?</table>", html, re.S).group(0)  # el token CSRF de la página puede traer «67»
    assert "pid-90" in tabla and "65–69" in tabla and "67" not in tabla.replace("pid-90", "")
    assert Auditoria.objects.get(accion="censo_ensayo").quien == CORREO_COORD


@pytest.mark.parametrize("texto", ["", "pid-90;1;2026-12-05T10:00:00-03:00;F", "pid-90;uno;2026-12-05T10:00:00-03:00;F;67",
                                   "pid-90;1;2026-12-05T10:00:00;F;67", "a;1;2026-12-05T10:00:00-03:00;F;67\na;2;2026-12-05T10:00:00-03:00;F;67"])
def test_censo_ensayo_con_formato_malo_no_guarda_nada(cliente_coord, db, texto):
    cliente_coord.post("/coordinacion/censo-ensayo", {"filas": "base;1;2026-12-05T10:00:00-03:00;M;50"})
    r = cliente_coord.post("/coordinacion/censo-ensayo", {"filas": texto}, follow=True)
    assert "No se guardó nada" in r.content.decode()
    assert list(Paciente.objects.values_list("pid", flat=True)) == ["base"]


def test_censo_ensayo_con_texto_demasiado_largo_se_rechaza_sin_truncar(cliente_coord, db):
    cliente_coord.post("/coordinacion/censo-ensayo", {"filas": "base;1;2026-12-05T10:00:00-03:00;M;50"})
    largo = "base2;2;2026-12-05T10:00:00-03:00;M;50\n" + " " * 100_001
    r = cliente_coord.post("/coordinacion/censo-ensayo", {"filas": largo}, follow=True)
    assert "supera los 100.000 caracteres" in r.content.decode()
    assert list(Paciente.objects.values_list("pid", flat=True)) == ["base"]


def test_auditoria_muestra_accion_quien_hora_y_oculta_detalles_sensibles(cliente_coord, db):
    Auditoria.objects.create(en=AHORA, quien="x@e.test", accion="desbloquear", detalle="p@e.test")
    Auditoria.objects.create(en=AHORA, quien="sistema", accion="limite", detalle="origen SECRETO-ORIGEN")
    Auditoria.objects.create(en=AHORA, quien="a@e.test", accion="fallo", detalle="PIN incorrecto")
    html = cliente_coord.get("/coordinacion/auditoria").content.decode()
    assert "desbloquear" in html and "x@e.test" in html and "p@e.test" in html and "2026-12-08" in html
    assert "limite" in html and "SECRETO-ORIGEN" not in html and "PIN incorrecto" not in html


@pytest.mark.parametrize("ruta", RUTAS_GET + RUTAS_POST)
def test_cada_ruta_sin_sesion_redirige_a_entrar(client, ruta, db):
    r = client.get(ruta)
    assert r.status_code == 302 and r["Location"] == "/coordinacion/entrar"


@pytest.mark.parametrize("ruta", RUTAS_GET + RUTAS_POST)
def test_cada_ruta_sin_segundo_factor_redirige(usuario_sin_otp, ruta):
    r = usuario_sin_otp.get(ruta)
    assert r.status_code == 302 and r["Location"] == "/coordinacion/segundo-factor"
    r = usuario_sin_otp.post(ruta)
    assert r.status_code == 302 and r["Location"] == "/coordinacion/segundo-factor"


@pytest.mark.parametrize("ruta", RUTAS_POST)
def test_get_a_una_ruta_de_cambio_da_405(cliente_coord, persona, ruta):
    assert cliente_coord.get(ruta).status_code == 405


@pytest.mark.parametrize("ruta", RUTAS_POST + ["/coordinacion/configuracion", "/coordinacion/censo-ensayo",
                                               "/coordinacion/", "/coordinacion/persona/1"])
def test_post_sin_csrf_da_403(cliente_coord_csrf_estricto, persona, ruta):
    assert cliente_coord_csrf_estricto.post(ruta).status_code == 403
    assert Persona.objects.get(pk=persona.pk).estado == "ACTIVA"


def test_sin_permiso_administrar_da_403(db):
    from coordinacion.pruebas.conftest import _crear_usuario, _entrar_completo
    u, d = _crear_usuario("sinperm@e.test", permiso=False)
    c = Client()
    c.post("/coordinacion/entrar", {"correo": "sinperm@e.test", "contrasena": "clave-de-prueba-larga-1"})
    from django_otp.oath import totp
    codigo = f"{totp(d.bin_key, d.step, d.t0, d.digits, d.drift):06d}"
    c.post("/coordinacion/segundo-factor", {"codigo": codigo})
    for ruta in RUTAS_GET:
        assert c.get(ruta).status_code == 403


def test_todas_las_paginas_con_sesion_van_sin_cache_y_sin_javascript(cliente_coord, persona):
    for ruta in RUTAS_GET:
        r = cliente_coord.get(ruta.replace("/persona/1", f"/persona/{persona.pk}"))
        assert r.status_code == 200 and r["Cache-Control"] == "no-store"
        assert "<script" not in r.content.decode().lower()
