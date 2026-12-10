"""Pruebas propias de la familia 2g (equipos y stock) que la paridad no cubre: la foto de una falla en el disco del
servidor (tipo, tamaño, bytes, permisos, todo o nada), la firma de la sesión, el candado, los topes, `_exigir` que
revierte, la cama bajo candado de ASIGNAR_STOCK y EQUIPO_FILTRO_FECHA, y guardias de Diego portadas
(build/checks/fallas_vm.js, stock.js, vm_lote.js). Todo inventado."""
import base64
import os
import stat
from contextlib import contextmanager

import pytest

from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import candado, repo
from rce.models import RegistroAcceso

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def b64(x: bytes) -> str:
    return base64.b64encode(x).decode()


@pytest.fixture
def unidad(db):
    for i in range(1, 6):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "3"), {
        "ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3", "SOPORTE": "VM", "VIA_AEREA": "TOT"})
    for f in ({"ID_VM": "VM-1", "NOMBRE": "Servo 1", "CATEGORIA": "VM", "UBIC_TIPO": "CAMA", "UBIC_DETALLE": "3",
               "ACTIVO": True, "ESTADO": "Operativo", "EN_USO": True},
              {"ID_VM": "VM-2", "NOMBRE": "Servo 2", "CATEGORIA": "VM", "UBIC_TIPO": "BODEGA", "ACTIVO": True},
              {"ID_VM": "VM-9", "NOMBRE": "Viejo 9", "CATEGORIA": "VM", "UBIC_TIPO": "BODEGA", "ACTIVO": False,
               "ESTADO": "De baja"}):
        repo.insertar("VENTILADORES", f)
    repo.insertar("STOCK_EQUIPOS", {"ID_STOCK": "STK-1", "NOMBRE": "Aerogen", "CANTIDAD": 10, "ACTIVO": True,
                                    "ASIGNACION_JSON": "{}"})


@pytest.fixture
def fotos(tmp_path, settings):
    settings.RCE_FALLAS_FOTOS_DIR = str(tmp_path / "fotos")
    return tmp_path / "fotos"


def _falla(pedir, sesion, **extra):
    return pedir("REGISTRAR_FALLA_VM", {"idVm": "VM-1", "descripcion": "Fuga inventada", **extra}, token=sesion)


# --- Foto de la falla -----------------------------------------------------------------------------------------------

@con_bases
def test_foto_se_guarda_en_disco_privado_con_nombre_del_servidor(pedir, sesion, unidad, fotos):
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert r["ok"], r
    url = r["data"]["fotoUrl"]
    assert url.startswith("foto-falla:FALLA_") and url.endswith(".jpg") and "/" not in url
    archivo = fotos / url.split(":", 1)[1]
    assert archivo.read_bytes() == JPEG
    assert stat.S_IMODE(os.stat(archivo).st_mode) == 0o600 and stat.S_IMODE(os.stat(fotos).st_mode) == 0o700
    fila = repo.leer("FALLAS_VM")[-1]
    assert fila["FOTO_URL"] == url and repo.buscar("VENTILADORES", "ID_VM", "VM-1")["ESTADO"] == "Con falla"
    falla = pedir("GET_FALLAS_VM", {"idVm": "VM-1"}, token=sesion)["data"]["fallas"][0]
    assert falla["foto"] == url   # la lectura no entrega bytes ni rutas del disco


@pytest.mark.parametrize("extra, mensaje", [
    ({"fotoB64": b64(JPEG), "fotoMime": "application/pdf"}, "El archivo debe ser una imagen."),
    ({"fotoB64": b64(JPEG), "fotoMime": "image/gif"}, "La foto debe ser JPEG, PNG o WebP."),
    ({"fotoB64": b64(JPEG), "fotoMime": "image/svg+xml"}, "La foto debe ser JPEG, PNG o WebP."),
    ({"fotoB64": b64(b"<script>alert(1)</script>"), "fotoMime": "image/jpeg"}, "El archivo debe ser una imagen."),
    ({"fotoB64": b64(PNG), "fotoMime": "image/jpeg"}, "El archivo debe ser una imagen."),
    ({"fotoB64": "no es base64 ¡", "fotoMime": "image/jpeg"}, "La foto no se pudo leer (base64 inválido)."),
    ({"fotoB64": b64(b"\xff\xd8\xff" + b"\x00" * 2_200_000), "fotoMime": "image/jpeg"},
     "La foto es demasiado grande incluso comprimida (máx ~2 MB)."),
])
@con_bases
def test_foto_rechazada_sin_escribir_nada(pedir, sesion, unidad, fotos, extra, mensaje):
    r = _falla(pedir, sesion, **extra)
    assert (r["ok"], r["codigo"], r["error"]) == (False, "VALIDACION", mensaje)
    assert repo.leer("FALLAS_VM") == [] and not fotos.exists()
    assert repo.buscar("VENTILADORES", "ID_VM", "VM-1")["ESTADO"] == "Operativo"


@con_bases
def test_sin_carpeta_la_foto_se_rechaza_y_sin_foto_se_registra(pedir, sesion, unidad, settings):
    settings.RCE_FALLAS_FOTOS_DIR = ""
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert r["error"] == "Este servidor no tiene dónde guardar fotos: registra la falla sin foto."
    assert repo.leer("FALLAS_VM") == []
    assert _falla(pedir, sesion)["data"]["fotoUrl"] == ""


@con_bases
def test_falla_todo_o_nada_sin_fila_no_queda_foto(pedir, sesion, unidad, fotos, monkeypatch):
    """fallas_vm.js «Drive caído → error y CERO filas», al revés: si la hoja falla después de escribir la foto, la
    foto se borra y no queda fila ni cambio de estado."""
    real = repo.actualizar
    monkeypatch.setattr(repo, "actualizar", lambda h, *a, **k: False if h == "VENTILADORES" else real(h, *a, **k))
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert (r["ok"], r["codigo"]) == (False, "INTERNO")
    assert repo.leer("FALLAS_VM") == [] and list(fotos.iterdir()) == []


@con_bases
def test_falla_firma_de_la_sesion_no_del_cliente(pedir, sesion, unidad):
    assert _falla(pedir, sesion, firmaKine="OTRO")["codigo"] == "NO_AUTORIZADO"   # autorizar, como Diego
    assert repo.leer("FALLAS_VM") == []
    assert _falla(pedir, sesion)["ok"]
    fila = repo.leer("FALLAS_VM")[-1]
    assert (fila["FIRMA"], fila["AUTOR_EMAIL"], fila["NOMBRE_VM"]) == ("KU1", KINE, "Servo 1")


# --- Guardias de Diego portadas ---------------------------------------------------------------------------------------

@con_bases
def test_guardia_fallas_vm_historial_solo_del_equipo_y_mas_reciente_primero(pedir, sesion, unidad):
    for i, (vm, desc) in enumerate((("VM-1", "antigua"), ("VM-2", "de otro equipo"), ("VM-1", "Sigue apagada"))):
        repo.insertar("FALLAS_VM", {"ID_FALLA": f"F{i}", "ID_VM": vm, "DESCRIPCION": desc,
                                    "TIMESTAMP": f"2026-12-0{i + 1} 10:00:00"})
    fallas = pedir("GET_FALLAS_VM", {"idVm": "VM-1"}, token=sesion)["data"]["fallas"]
    assert [f["desc"] for f in fallas] == ["Sigue apagada", "antigua"]


@con_bases
def test_guardia_stock_reparto_y_bajas(pedir, sesion, unidad):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "4", {"OCUPADA": True, "PATIENT_ID": "pid-inventado-4"})
    a = lambda cama, delta: pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": cama, "delta": delta}, token=sesion)
    assert a("3", 1)["data"] == {"id": "STK-1", "cama": "3", "enCama": 1, "disponible": 9, "entidad": "STOCK_EQUIPOS"}
    assert a("3", 2)["data"]["enCama"] == 3 and a("4", 1)["data"]["enCama"] == 1
    mov = repo.leer("MOVIMIENTOS_STOCK")[-1]
    assert (mov["DESDE"], mov["HACIA"], mov["DELTA"], mov["FIRMA"]) == ("Disponible", "Cama 4", 0, "KU1")
    assert a("3", 7)["ok"] is False and a("4", -2)["ok"] is False and a("", 1)["ok"] is False
    ajuste = lambda delta: pedir("AJUSTAR_STOCK", {"id": "STK-1", "delta": delta, "motivo": "Falla"}, token=sesion)
    assert ajuste(-7)["error"].startswith("Hay 4 en camas")         # no se dan de baja unidades que están en camas
    assert ajuste(-6)["data"]["cantidad"] == 4                     # …pero sí las disponibles


@con_bases
def test_guardia_vm_lote_rechazo_no_mueve_nada(pedir, sesion, unidad):
    antes = repo.leer("VENTILADORES")
    r = pedir("MOVER_VENTILADORES_LOTE", {"movimientos": [{"idVm": "VM-2", "tipo": "CAMA", "detalle": "1"},
                                                           {"idVm": "VM-9", "tipo": "BODEGA"}]}, token=sesion)
    assert r["ok"] is False and "Viejo 9: está dado de baja." in r["error"]
    assert repo.leer("VENTILADORES") == antes and repo.leer("MOVIMIENTOS_VM") == []


# --- Cama bajo candado ------------------------------------------------------------------------------------------------

@con_bases
def test_asignar_stock_cama_libre_inexistente_o_de_otro_paciente(pedir, sesion, unidad):
    d = {"id": "STK-1", "delta": 1}
    assert pedir("ASIGNAR_STOCK", {**d, "idCama": "1"}, token=sesion)["error"] == \
        "La cama 1 no tiene paciente: no se le asignan equipos."
    assert pedir("ASIGNAR_STOCK", {**d, "idCama": "77"}, token=sesion)["error"] == "Cama no encontrada."
    assert pedir("ASIGNAR_STOCK", {**d, "idCama": "3", "patientId": "pid-otro"}, token=sesion)["error"] == \
        "La cama 3 tiene otro paciente: recarga la lista."
    assert repo.buscar("STOCK_EQUIPOS", "ID_STOCK", "STK-1")["ASIGNACION_JSON"] == "{}"
    assert pedir("ASIGNAR_STOCK", {**d, "idCama": "3", "patientId": "pid-inventado-3"}, token=sesion)["ok"]


@con_bases
def test_devolver_stock_de_una_cama_que_quedo_libre(pedir, sesion, unidad):
    """Devolver no exige paciente: si no, las unidades quedarían presas en la cama de un paciente que se fue."""
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": 2}, token=sesion)["ok"]
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"OCUPADA": False, "PATIENT_ID": ""})
    r = pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": -2}, token=sesion)
    assert r["data"]["enCama"] == 0 and r["data"]["disponible"] == 10


@con_bases
def test_filtro_fecha_con_paciente_de_otra_cama_no_escribe(pedir, sesion, unidad):
    r = pedir("EQUIPO_FILTRO_FECHA", {"idCama": "3", "k": "hme", "fecha": "2026-12-10", "patientId": "pid-otro"},
              token=sesion)
    assert r["codigo"] == "VALIDACION" and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3").get("DISP_HME_FECHA", "") == ""


# --- Candado, topes, _exigir, auditoría y accesos -----------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos", [
    ("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "PASILLO"}),
    ("MOVER_VENTILADORES_LOTE", {"movimientos": [{"idVm": "VM-2", "tipo": "PASILLO"}]}),
    ("BAJA_VENTILADOR", {"idVm": "VM-2"}),
    ("EQUIPO_EN_USO", {"idVm": "VM-1", "enUso": False}),
    ("REGISTRAR_FALLA_VM", {"idVm": "VM-1", "descripcion": "x"}),
    ("AJUSTAR_STOCK", {"id": "STK-1", "delta": 1, "motivo": "x"}),
    ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": 1}),
    ("EQUIPO_CHECK", {"idCama": "3"}),
])
@con_bases
def test_escrituras_con_candado_ocupado_no_escriben(pedir, sesion, unidad, monkeypatch, accion, datos):
    antes = {h: repo.leer(h) for h in ("VENTILADORES", "STOCK_EQUIPOS", "FALLAS_VM", "CHECK_EQUIPOS")}

    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    assert pedir(accion, datos, token=sesion)["codigo"] == "LOCK_TIMEOUT"
    assert {h: repo.leer(h) for h in antes} == antes


@con_bases
def test_actualizar_que_no_encuentra_la_fila_revierte(pedir, sesion, unidad, monkeypatch):
    monkeypatch.setattr(repo, "actualizar", lambda *a, **k: False)
    r = pedir("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "PASILLO"}, token=sesion)
    assert (r["codigo"], r["error"]) == ("INTERNO", "moverVentilador: EscrituraFallida")
    assert repo.leer("MOVIMIENTOS_VM") == []


@pytest.mark.parametrize("accion, datos, mensaje", [
    ("GUARDAR_VENTILADOR", {"nombre": "x" * 121}, "El campo «nombre» pasa de 120 caracteres."),
    ("MOVER_VENTILADOR", {"idVm": 2, "tipo": "BODEGA"}, "El campo «idVm» debe ser texto."),
    ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": {"x": 1}, "delta": 1}, "El campo «idCama» debe ser texto o número."),
    ("AJUSTAR_STOCK", {"id": "STK-1", "delta": True, "motivo": "x"}, "El campo «delta» debe ser texto o número."),
    ("MOVER_VENTILADORES_LOTE", {"movimientos": [None]}, "El campo «movimientos» debe ser una lista de movimientos."),
    ("MOVER_VENTILADORES_LOTE", {"movimientos": [{"idVm": "VM-2", "tipo": "BODEGA"}] * 201},
     "El campo «movimientos» pasa de 200 equipos."),
    ("MOVER_VENTILADORES_LOTE", {"movimientos": [{"idVm": 5, "tipo": "BODEGA"}]}, "El campo «idVm» debe ser texto."),
    ("REGISTRAR_FALLA_VM", {"idVm": "VM-1", "descripcion": "d" * 2001}, "El campo «descripcion» pasa de 2000 caracteres."),
])
@con_bases
def test_topes_rechazan_antes_de_escribir_y_se_auditan(pedir, sesion, unidad, accion, datos, mensaje):
    antes = repo.leer("VENTILADORES")
    r = pedir(accion, datos, token=sesion)
    assert (r["codigo"], r["error"]) == ("VALIDACION", mensaje)
    assert repo.leer("VENTILADORES") == antes
    fila = repo.leer("AUDIT_LOG")[-1]
    assert (fila["ACCION"], fila["USUARIO_EMAIL"]) == (accion + "_RECHAZADO", KINE)


@con_bases
def test_lecturas_sin_identidad_no_dejan_registro_de_acceso(pedir, sesion, unidad):
    for accion in ("GET_VENTILADORES", "GET_GRILLA_EQUIPOS", "GET_STOCK", "GET_MOVIMIENTOS_VM"):
        assert pedir(accion, {}, token=sesion)["ok"]
    grilla = pedir("GET_GRILLA_EQUIPOS", {}, token=sesion)["data"]
    assert "NOMBRE" not in str(grilla) and "pid-inventado" not in str(grilla)
    assert RegistroAcceso.objects.using(ALIAS).count() == 0


@con_bases
def test_editar_metadatos_conserva_en_uso_y_reparto(pedir, sesion, unidad):
    assert pedir("GUARDAR_VENTILADOR", {"id": "VM-1", "nombre": "Servo 1", "obs": "nota"}, token=sesion)["ok"]
    assert repo.buscar("VENTILADORES", "ID_VM", "VM-1")["EN_USO"] is True
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": 2}, token=sesion)["ok"]
    assert pedir("GUARDAR_STOCK", {"id": "STK-1", "nombre": "Aerogen", "obs": "nota"}, token=sesion)["ok"]
    assert pedir("GET_STOCK", {}, token=sesion)["data"][0]["asignacion"] == {"3": 2}


# --- Revisión de seguridad del PR #57 -----------------------------------------------------------------------------------

@con_bases
def test_foto_disco_lleno_no_deja_parcial_y_el_error_sigue(pedir, sesion, unidad, fotos, monkeypatch):
    """MEDIO 1: un fallo a mitad de la escritura (disco lleno) borra el archivo parcial y no deja fila."""
    import errno
    from rce.logica import equipos as eq
    real = os.write

    def lleno(fd, datos):
        real(fd, bytes(datos)[:10])
        raise OSError(errno.ENOSPC, "disco lleno")
    monkeypatch.setattr(eq.os, "write", lleno)
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert (r["ok"], r["codigo"], r["error"]) == (False, "INTERNO", "registrarFallaVM: OSError")
    assert repo.leer("FALLAS_VM") == [] and list(fotos.iterdir()) == []


@con_bases
def test_foto_borrar_parcial_que_falla_no_tapa_el_error_original(pedir, sesion, unidad, fotos, monkeypatch):
    from rce.logica import equipos as eq
    real = repo.actualizar
    monkeypatch.setattr(repo, "actualizar", lambda h, *a, **k: False if h == "VENTILADORES" else real(h, *a, **k))

    def unlink_falla(*a, **k):
        raise PermissionError("no")
    monkeypatch.setattr(eq.os, "unlink", unlink_falla)
    monkeypatch.setattr(eq.Path, "unlink", unlink_falla)
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert r["error"] == "registrarFallaVM: EscrituraFallida"


@con_bases
def test_foto_carpeta_existente_abierta_se_corrige_a_700(pedir, sesion, unidad, fotos):
    """MEDIO 2: la carpeta que ya existía con permisos de más queda en 700; el archivo nace 600 aunque el umask sea 0."""
    fotos.mkdir(mode=0o755)
    os.chmod(fotos, 0o755)
    viejo = os.umask(0)
    try:
        r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    finally:
        os.umask(viejo)
    assert r["ok"], r
    archivo = fotos / r["data"]["fotoUrl"].split(":", 1)[1]
    assert stat.S_IMODE(os.stat(fotos).st_mode) == 0o700 and stat.S_IMODE(os.stat(archivo).st_mode) == 0o600


@con_bases
def test_foto_carpeta_que_es_enlace_se_rechaza(pedir, sesion, unidad, fotos, tmp_path):
    otra = tmp_path / "otra"
    otra.mkdir()
    fotos.symlink_to(otra)
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert r["codigo"] == "INTERNO" and list(otra.iterdir()) == [] and repo.leer("FALLAS_VM") == []


@con_bases
def test_foto_carpeta_relativa_desactiva_las_fotos(pedir, sesion, unidad, settings, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings.RCE_FALLAS_FOTOS_DIR = "fotos-relativas"
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert r["error"] == "Este servidor no tiene dónde guardar fotos: registra la falla sin foto."
    assert not (tmp_path / "fotos-relativas").exists()


@con_bases
def test_foto_se_borra_si_la_transaccion_no_confirma(pedir, sesion, unidad, fotos, monkeypatch):
    from django.db import OperationalError
    real = candado.bajo_candado

    @contextmanager
    def commit_falla(nombre, espera_s=30):
        with real(nombre, espera_s):
            yield
        raise OperationalError("el commit no confirmó (inventado)")
    monkeypatch.setattr(candado, "bajo_candado", commit_falla)
    r = _falla(pedir, sesion, fotoB64=b64(JPEG), fotoMime="image/jpeg")
    assert r["codigo"] == "INTERNO" and list(fotos.iterdir()) == []


@con_bases
def test_stock_de_baja_no_se_edita_ni_revive(pedir, sesion, unidad):
    """MEDIO 3."""
    repo.insertar("STOCK_EQUIPOS", {"ID_STOCK": "STK-9", "NOMBRE": "Viejo", "CANTIDAD": 2, "ACTIVO": False,
                                    "ESTADO": "De baja"})
    for d in ({"id": "STK-9", "nombre": "Viejo", "obs": "x"}, {"id": "STK-9", "nombre": "Viejo", "activo": True}):
        r = pedir("GUARDAR_STOCK", d, token=sesion)
        assert (r["ok"], r["error"]) == (False, "Ese equipo de stock está dado de baja.")
    fila = repo.buscar("STOCK_EQUIPOS", "ID_STOCK", "STK-9")
    assert fila["ACTIVO"] is False and fila.get("OBS", "") == ""


@con_bases
def test_stock_con_unidades_en_camas_no_se_da_de_baja(pedir, sesion, unidad):
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": 2}, token=sesion)["ok"]
    antes = repo.buscar("STOCK_EQUIPOS", "ID_STOCK", "STK-1")
    for d in ({"activo": False}, {"estado": "De baja"}):
        r = pedir("GUARDAR_STOCK", {"id": "STK-1", "nombre": "Aerogen", **d}, token=sesion)
        assert (r["ok"], r["error"]) == (False, "Hay 2 en camas: devuélvelos antes de dar de baja el equipo.")
    assert repo.buscar("STOCK_EQUIPOS", "ID_STOCK", "STK-1") == antes
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": -2}, token=sesion)["ok"]
    assert pedir("GUARDAR_STOCK", {"id": "STK-1", "nombre": "Aerogen", "activo": False}, token=sesion)["ok"]


@con_bases
def test_editar_ventilador_no_lo_mueve(pedir, sesion, unidad):
    """MEDIO 4: en edición, ubicTipo/ubicDetalle se ignoran; mover es MOVER_VENTILADOR (deja fila en MOVIMIENTOS_VM)."""
    r = pedir("GUARDAR_VENTILADOR", {"id": "VM-2", "nombre": "Servo 2", "ubicTipo": "CAMA", "ubicDetalle": "3"},
              token=sesion)
    assert r["ok"]
    vm = repo.buscar("VENTILADORES", "ID_VM", "VM-2")
    assert (vm["UBIC_TIPO"], vm.get("UBIC_DETALLE", "")) == ("BODEGA", "")
    assert repo.leer("MOVIMIENTOS_VM") == []


@pytest.mark.parametrize("accion, datos", [
    ("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "CAMA", "detalle": "3 Juan"}),
    ("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "CAMA", "detalle": "77"}),
    ("MOVER_VENTILADORES_LOTE", {"movimientos": [{"idVm": "VM-2", "tipo": "CAMA", "detalle": "3 Juan"}]}),
    ("EQUIPO_CHECK", {"idCama": "3 Juan"}),
])
@con_bases
def test_cama_inexistente_se_rechaza_sin_escribir(pedir, sesion, unidad, accion, datos):
    antes = repo.leer("VENTILADORES")
    r = pedir(accion, datos, token=sesion)
    assert (r["ok"], r["codigo"]) == (False, "VALIDACION")
    assert repo.leer("VENTILADORES") == antes and repo.leer("CHECK_EQUIPOS") == []


@con_bases
def test_cama_con_espacios_se_recorta_y_choca(pedir, sesion, unidad):
    """UBIC_DETALLE sin recortar esquivaba el choque de un VM por cama."""
    r = pedir("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "CAMA", "detalle": " 3 "}, token=sesion)
    assert r["error"] == "La cama 3 ya tiene asignado Servo 1. Muévelo primero."
    r = pedir("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "CAMA", "detalle": " 4 "}, token=sesion)
    assert r["ok"] and repo.buscar("VENTILADORES", "ID_VM", "VM-2")["UBIC_DETALLE"] == "4"
    assert pedir("EQUIPO_CHECK", {"idCama": " 4 "}, token=sesion)["data"]["idCama"] == "4"


@pytest.mark.parametrize("accion, datos, mensaje", [
    ("GUARDAR_STOCK", {"nombre": "Nuevo", "cantidad": 10001}, "La cantidad no puede pasar de 10000."),
    ("AJUSTAR_STOCK", {"id": "STK-1", "delta": 10001, "motivo": "x"}, "La cantidad no puede pasar de 10000."),
    ("AJUSTAR_STOCK", {"id": "STK-1", "delta": 9991, "motivo": "x"}, "La cantidad no puede pasar de 10000."),
    ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "3", "delta": -10001}, "La cantidad no puede pasar de 10000."),
])
@con_bases
def test_cantidad_y_delta_con_tope(pedir, sesion, unidad, accion, datos, mensaje):
    antes = repo.leer("STOCK_EQUIPOS")
    r = pedir(accion, datos, token=sesion)
    assert (r["ok"], r["error"]) == (False, mensaje)
    assert repo.leer("STOCK_EQUIPOS") == antes


@con_bases
def test_detalle_con_demasiadas_claves_se_rechaza(pedir, sesion, unidad):
    r = pedir("EQUIPO_CHECK", {"idCama": "3", "detalle": {f"k{i}": 1 for i in range(101)}}, token=sesion)
    assert (r["codigo"], r["error"]) == ("VALIDACION", "El campo «detalle» trae demasiados elementos.")
    assert pedir("EQUIPO_CHECK", {"idCama": "3", "detalle": {f"k{i}": 1 for i in range(100)}}, token=sesion)["ok"]
