"""Alta de usuarios de Kaptus desde Coordinación: reglas y escritura. Todo inventado."""
from datetime import timedelta

import pytest
from django.db import InterfaceError, OperationalError, connections

from coordinacion import usuarios
from movil import dotacion
from movil.models import CodigoCorreo, Credencial, LlaveHuella, Pase, Sesion
from movil.pruebas.conftest import AHORA, con_bases, filas
from rce.logica import candado, indivisible, repo
from rce.logica.kinesiologos import firma_de_email

pytestmark = con_bases
QUIEN = "coordinadora@e.test"


def crear(correo="ana@e.test", nombre="Ana Inventada Prueba", rol="MEDICO", turno="24 HRS"):
    return usuarios.crear(correo, nombre, rol, turno, QUIEN, AHORA)


def test_medico_queda_en_la_dotacion_y_sin_firma_del_pc():
    r = crear(" Ana@E.test ", "Dra. Ana Inventada Prueba")
    assert r == usuarios.Alta("ana@e.test", "Ana Inventada Prueba", "MEDICO", "24 HRS", "AIP")
    u = dotacion.usuario_de("ana@e.test")
    assert (u["rol"], u["turno"], u["admin"], u["museo"], u["tester"]) == ("MEDICO", "24 HRS", False, False, False)
    assert firma_de_email("ana@e.test") is None and repo.leer("KINESIOLOGOS") == []


def test_kinesiologo_recibe_firma_activa():
    assert crear(rol="KINE_CLINICO", turno="T1").firma == "AIP"
    assert firma_de_email("ana@e.test") == "AIP"


@pytest.mark.parametrize("cambio, error", [
    ({"correo": "sin-arroba"}, "CORREO"), ({"correo": "ñandú@e.test"}, "CORREO"),
    ({"nombre": "Dra. "}, "NOMBRE"), ({"nombre": "Ana"}, "NOMBRE"), ({"nombre": "Ana " + "x" * 120}, "NOMBRE"),
    ({"nombre": "=Ana Prueba"}, "NOMBRE"), ({"rol": "ADMIN"}, "ROL"), ({"turno": "T9"}, "TURNO"),
])
def test_rechazos_no_guardan(cambio, error):
    assert crear(**cambio) == error
    assert repo.leer(dotacion.HOJA) == []


def test_correo_repetido_en_cualquiera_de_las_dos_hojas():
    crear()
    assert crear("ANA@e.test", "Otra Persona Distinta") == "CORREO_REPETIDO"
    repo.insertar("KINESIOLOGOS", {"FIRMA": "ZZZ", "NOMBRE": "Zoe", "EMAIL": "zoe@e.test", "ACTIVO": False})
    assert crear("zoe@e.test", "Zoe Otra Inventada") == "CORREO_REPETIDO"


@pytest.mark.parametrize("activo", [True, False])
def test_nadie_toma_las_iniciales_de_un_kinesiologo(activo):
    repo.insertar("KINESIOLOGOS", {"FIRMA": "aip", "NOMBRE": "Aldo", "EMAIL": "aldo@e.test", "ACTIVO": activo})
    assert crear() == "FIRMA_USADA"


def test_tampoco_las_de_otro_de_la_dotacion():
    crear()
    assert crear("alba@e.test", "Alba Isla Pino") == "FIRMA_USADA"


def test_no_hereda_accesos_viejos_del_correo():
    c, vence = "ana@e.test", AHORA + timedelta(days=1)
    Credencial.objects.create(correo=c, pin_hash="vieja")
    Sesion.objects.create(huella="a" * 64, correo=c, creada=AHORA, vence=vence)
    crear()
    for modelo in (Credencial, Sesion, Pase, LlaveHuella):
        assert not modelo.objects.filter(correo=c).exists()


def test_audita_a_quien_crea():
    crear()
    f = filas("MOVIL_AUDITORIA")[-1]
    assert (f["usuario"], f["accion"], f["detalle"]) == (QUIEN, "alta_usuario", "ana@e.test; MEDICO; 24 HRS")


def test_si_falla_la_auditoria_no_queda_nada(monkeypatch):
    def falla(*a, **k):
        raise indivisible.BitacoraFallo("MOVIL_AUDITORIA")
    monkeypatch.setattr(usuarios.auditoria, "registrar", falla)
    assert crear(rol="KINE_CLINICO") == "NO_GUARDADO"
    assert repo.leer(dotacion.HOJA) == [] and repo.leer("KINESIOLOGOS") == []


def test_base_ocupada(monkeypatch):
    def ocupado(*a, **k):
        raise candado.Ocupado("movil")
    monkeypatch.setattr(usuarios.candado, "bajo_candado", ocupado)
    assert crear() == "OCUPADO"


def test_revisar_no_escribe():
    assert usuarios.revisar("ana@e.test", "Ana Inventada Prueba", "MEDICO", "").firma == "AIP"
    assert repo.leer(dotacion.HOJA) == []


def test_no_hereda_pase_codigo_ni_huella():
    c, vence = "ana@e.test", AHORA + timedelta(days=1)
    Pase.objects.create(huella="b" * 64, correo=c, creado=AHORA, vence=vence)
    CodigoCorreo.objects.create(correo=c, pedido_en=AHORA)
    LlaveHuella.objects.create(correo=c, credencial_sha="c" * 64, credencial_id="x", publica=b"x", rp_id="e.test",
                               equipo="x", clave_marca="d" * 64, creada=AHORA)
    assert isinstance(crear(), usuarios.Alta)
    for modelo in (Pase, CodigoCorreo, LlaveHuella):
        assert not modelo.objects.filter(correo=c).exists()


def test_un_rechazo_no_borra_el_acceso_de_nadie():
    crear()
    Credencial.objects.create(correo="ana@e.test", pin_hash="vigente")
    assert crear() == "CORREO_REPETIDO"
    Credencial.objects.create(correo="alba@e.test", pin_hash="otra")
    assert crear("alba@e.test", "Alba Isla Pino") == "FIRMA_USADA"
    assert Credencial.objects.count() == 2


def test_si_falla_al_guardar_el_acceso_viejo_sigue(monkeypatch):
    def falla(*a, **k):
        raise indivisible.BitacoraFallo("MOVIL_AUDITORIA")
    Credencial.objects.create(correo="ana@e.test", pin_hash="vieja")
    monkeypatch.setattr(usuarios.auditoria, "registrar", falla)
    assert crear() == "NO_GUARDADO"
    assert Credencial.objects.filter(correo="ana@e.test").exists()


@pytest.mark.parametrize("escrito", ["Dr. Ana Inventada Prueba", "KLGA Ana  Inventada Prueba", "dra ana inventada prueba"])
def test_el_titulo_no_entra_en_la_firma(escrito):
    assert usuarios.revisar("ana@e.test", escrito, "MEDICO", "").firma == "AIP"


def test_listar_ordena_y_muestra_la_firma_del_rce():
    repo.insertar(dotacion.HOJA, {"correo": "zoe@e.test", "nombre": "Zoe Inventada Uno", "rol": "KINE_CLINICO", "turno": "T1"})
    repo.insertar("KINESIOLOGOS", {"FIRMA": "ZZ", "NOMBRE": "Zoe", "EMAIL": "Zoe@e.test", "ACTIVO": True})
    crear()
    assert [(u["nombre"], u["firma"], u["rol"]) for u in usuarios.listar()] == [
        ("Ana Inventada Prueba", "AIP", "Médico"), ("Zoe Inventada Uno", "ZZ", "Kinesiólogo")]


@pytest.mark.parametrize("alias", ["default", "rce"])
def test_si_no_confirma_una_base_se_puede_reintentar(monkeypatch, alias, transactional_db):
    """Revisión: si falla el commit de una base, nunca queda el usuario creado con la clave vieja viva."""
    Credencial.objects.create(correo="ana@e.test", pin_hash="vieja")
    conexion = connections[alias]
    original = conexion.commit

    def falla():
        raise OperationalError("se cayó al confirmar")
    monkeypatch.setattr(conexion, "commit", falla)
    assert crear(rol="KINE_CLINICO") == "NO_GUARDADO"
    monkeypatch.setattr(conexion, "commit", original)
    assert repo.leer(dotacion.HOJA) == [] and repo.leer("KINESIOLOGOS") == [] and filas("MOVIL_AUDITORIA") == []
    assert isinstance(crear(rol="KINE_CLINICO"), usuarios.Alta)
    assert not Credencial.objects.filter(correo="ana@e.test").exists()


def test_lo_aprobado_al_revisar_es_lo_que_se_guarda():
    r = usuarios.revisar("ana@e.test", "Dr. Dra. Ana Soto Pino", "MEDICO", "")
    assert (r.nombre, r.firma) == ("Ana Soto Pino", "ASP")
    assert usuarios.revisar(r.correo, r.nombre, r.rol, r.turno) == r


@pytest.mark.parametrize("correo", ['"a"@e.test', "a@localhost", "a@[127.0.0.1]"])
def test_solo_correos_que_pueden_pedir_su_codigo(correo):
    assert crear(correo) == "CORREO"


@pytest.mark.parametrize("nombre", ["Аna Inventada Prueba", "ßeta Inventada Prueba", "ºna Inventada Prueba"])
def test_la_firma_solo_lleva_letras_latinas(nombre):
    assert crear(nombre=nombre) == "NOMBRE"


def test_la_enie_y_las_tildes_si_valen():
    assert crear(nombre="Ángela Ñúñez Órdenes").firma == "ANO"


def test_conexion_cortada_no_es_un_500(monkeypatch):
    def corta(*a, **k):
        raise InterfaceError("cortada")
    monkeypatch.setattr(usuarios.repo, "insertar", corta)
    assert crear() == "NO_GUARDADO"
