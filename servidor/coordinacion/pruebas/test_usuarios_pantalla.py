"""Pantalla «Usuarios de Kaptus» de Coordinación. Todo inventado."""
import pytest
from django.db import DatabaseError, InterfaceError
from django.test import Client

from coordinacion import usuarios as servicio
from coordinacion.pruebas.conftest import CORREO_COORD
from movil import codigo, dotacion
from movil.pruebas.conftest import con_bases, filas
from rce.logica import repo

pytestmark = con_bases
RUTA = "/coordinacion/usuarios"
DATOS = {"correo": "ana@e.test", "nombre": "Ana Inventada Prueba", "rol": "MEDICO", "turno": "24 HRS"}


def enviar(cliente, paso, **cambios):
    return cliente.post(RUTA, {**DATOS, "paso": paso, **cambios})


def test_exige_sesion_y_segundo_factor(usuario_sin_otp):
    assert Client().get(RUTA)["Location"] == "/coordinacion/entrar"
    assert enviar(usuario_sin_otp, "crear")["Location"] == "/coordinacion/segundo-factor"
    assert repo.leer(dotacion.HOJA) == []


def test_exige_csrf(cliente_coord_csrf_estricto):
    assert enviar(cliente_coord_csrf_estricto, "crear").status_code == 403


def test_revisar_muestra_la_firma_y_no_guarda(cliente_coord):
    r = enviar(cliente_coord, "revisar")
    html = r.content.decode()
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    assert "AIP" in html and "Crear usuario" in html
    assert repo.leer(dotacion.HOJA) == []


def test_crear_guarda_audita_y_muestra_el_mensaje(cliente_coord, monkeypatch, settings):
    settings.KAPTUS_URL_PUBLICA = "https://kaptus.example"
    monkeypatch.setattr(codigo, "activo", lambda: True)
    html = enviar(cliente_coord, "crear", admin="SI", museo="SI", tester="SI").content.decode()
    assert "https://kaptus.example/app/" in html and "https://kaptus.example/rce/" not in html
    u = dotacion.usuario_de("ana@e.test")
    assert (u["admin"], u["museo"], u["tester"]) == (False, False, False)
    assert filas("MOVIL_AUDITORIA")[-1]["usuario"] == CORREO_COORD


def test_al_kinesiologo_le_da_tambien_el_pc(cliente_coord, monkeypatch, settings):
    settings.KAPTUS_URL_PUBLICA = "https://kaptus.example"
    monkeypatch.setattr(codigo, "activo", lambda: True)
    assert "https://kaptus.example/rce/" in enviar(cliente_coord, "crear", rol="KINE_CLINICO").content.decode()


def test_sin_codigo_por_correo_lo_dice(cliente_coord, monkeypatch):
    monkeypatch.setattr(codigo, "activo", lambda: False)
    assert "clave temporal" in enviar(cliente_coord, "crear").content.decode()


def test_crear_revalida_aunque_se_haya_revisado(cliente_coord):
    enviar(cliente_coord, "revisar")
    r = enviar(cliente_coord, "crear", rol="ADMIN")
    assert "Elige un rol de la lista." in r.content.decode() and repo.leer(dotacion.HOJA) == []


@pytest.mark.parametrize("error, texto", [("OCUPADO", "está ocupado"), ("NO_GUARDADO", "No se guardó nada")])
def test_fallas_con_aviso_y_sin_500(cliente_coord, monkeypatch, error, texto):
    monkeypatch.setattr(servicio, "crear", lambda *a, **k: error)
    r = enviar(cliente_coord, "crear")
    assert r.status_code == 200 and texto in r.content.decode() and DATOS["correo"] in r.content.decode()


def test_el_nombre_se_escapa(cliente_coord):
    assert "<script>" not in enviar(cliente_coord, "revisar", nombre="<script> x").content.decode()


def test_la_lista_antigua_avisa(cliente_coord):
    html = cliente_coord.get("/coordinacion/").content.decode()
    assert "Lista antigua de TENS" in html and "no da acceso a Kaptus" in html and RUTA in html


def test_corregir_devuelve_los_datos_sin_guardar(cliente_coord):
    html = enviar(cliente_coord, "corregir").content.decode()
    assert 'value="ana@e.test"' in html and "Revisar</button>" in html and repo.leer(dotacion.HOJA) == []


@pytest.mark.parametrize("tipo", [DatabaseError, InterfaceError])
def test_si_la_base_clinica_no_responde_avisa_sin_500(cliente_coord, monkeypatch, tipo):
    def caida(*a, **k):
        raise tipo("caída")
    monkeypatch.setattr(servicio.repo, "leer", caida)
    for r in (cliente_coord.get(RUTA), enviar(cliente_coord, "revisar")):
        assert r.status_code == 200 and "está ocupado" in r.content.decode()
    assert "No se guardó nada" in enviar(cliente_coord, "crear").content.decode()


def test_un_nombre_larguisimo_se_rechaza(cliente_coord):
    assert "Escribe nombre y apellido" in enviar(cliente_coord, "crear", nombre="Ana " + "x" * 5000).content.decode()


def test_en_el_celular_cada_dato_lleva_su_rotulo(cliente_coord):
    enviar(cliente_coord, "crear", turno="")
    html = cliente_coord.get(RUTA).content.decode()
    assert '<td role="cell">Ana Inventada Prueba</td>' in html and 'data-dato="Rol">Médico</td>' in html
    assert 'data-dato="Turno"></td>' in html   # vacía de verdad: el celular la esconde con td:empty
