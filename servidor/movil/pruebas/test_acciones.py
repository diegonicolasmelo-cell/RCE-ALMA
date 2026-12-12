"""Acciones que pasan al RCE (lado svc_movil): enlace apagado, validación previa y filtro de lo que vuelve."""
import pytest

from movil import dotacion as dot
from movil import enlace
from movil.pruebas.conftest import KINE, MEDICO, con_bases
from rce.logica import repo

APAGADO = {"ok": False, "error": "RCE_ENLACE_APAGADO"}
ESCRITURAS = [
    {"accion": "ubicarEquipos", "correo": KINE, "movimientos": [{"equipo": "VM 1", "tipo": "bodega"}]},
    {"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 3}},
    {"accion": "egresoRce", "correo": KINE, "cama": 3, "pid": "pid-inventado-1"},
    {"accion": "altaEquipo", "correo": KINE, "nombre": "VM 9", "categoria": "VM"},
    {"accion": "fichaEquipo", "correo": KINE, "equipo": "VM 1"},
    {"accion": "misCamas", "correo": KINE, "camas": [1, 2]},
    {"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Historia inventada", "pid": "pid-inventado-1"},
]


@pytest.fixture
def encendido(db):
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": "TRUE"})


@con_bases
def test_con_el_enlace_apagado(pedir, dotacion):
    assert pedir({"accion": "historias", "camas": [1]}) == {"ok": True, "historias": [], "estado": "apagado"}
    assert pedir({"accion": "inventario"}) == {"ok": True, "equipos": [], "estado": "apagado"}
    for cuerpo in ESCRITURAS + [{"accion": "ingresoRce", "datos": {"cama": 99}}]:
        assert pedir(cuerpo) == APAGADO, cuerpo["accion"]


@con_bases
def test_validacion_previa_con_el_enlace_encendido(pedir, dotacion, encendido):
    casos = [
        ({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 41}}, "CAMA_INVALIDA"),
        ({"accion": "ingresoRce", "correo": KINE}, "CAMA_INVALIDA"),
        ({"accion": "ingresoRce", "correo": MEDICO, "datos": {"cama": 3}}, "SOLO_LECTURA"),
        ({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": "3", "rut": "12-3"}}, "RUT_INVALIDO"),
        ({"accion": "egresoRce", "correo": MEDICO, "cama": 99}, "SOLO_LECTURA"),
        ({"accion": "egresoRce", "correo": KINE, "cama": 3, "pid": "corto"}, "SIN_VINCULO"),
        ({"accion": "egresoRce", "correo": KINE, "cama": 0, "pid": "pid-inventado-1"}, "SIN_VINCULO"),
        ({"accion": "altaEquipo", "correo": MEDICO, "nombre": "VM 9"}, "SOLO_LECTURA"),
        ({"accion": "fichaEquipo", "correo": KINE, "equipo": ""}, "FALTA_EQUIPO"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 41, "texto": "x"}, "CAMA_INVALIDA"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": " 12.345.678-9 "}, "HISTORIA_VACIA"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "a" * 1001}, "HISTORIA_LARGA"),
        # Sin el paciente a la vista (o con algo que no es un pid) no se sabe de quién es la historia: no se guarda.
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Tos"}, "SIN_VINCULO"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Tos", "pid": ""}, "SIN_VINCULO"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Tos", "pid": "  "}, "SIN_VINCULO"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Tos", "pid": "corto"}, "SIN_VINCULO"),
        ({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Tos", "pid": "pid con espacios"},
         "SIN_VINCULO"),
    ]
    for cuerpo, error in casos:
        assert pedir(cuerpo) == {"ok": False, "error": error}, cuerpo
    # Pasada la validación, la acción llega al RCE (rce.logica.kaptus_acciones): nunca «enlace apagado».
    for cuerpo in ESCRITURAS:
        assert pedir(cuerpo) != APAGADO, cuerpo["accion"]
    assert pedir({"accion": "ubicarEquipos", "correo": KINE, "movimientos": [{"equipo": "VM 1"}]}) == {
        "ok": True, "movidos": 0, "avisos": []}
    assert pedir({"accion": "historias", "camas": [0, 41, "x"]}) == {"ok": True, "historias": []}
    assert pedir({"accion": "historias", "camas": [1]})["ok"] is True
    assert [e["nombre"] for e in pedir({"accion": "inventario"})["equipos"]] == ["VM 9"]  # el alta de arriba


@con_bases
def test_lo_que_se_manda_al_rce(pedir, dotacion, encendido, monkeypatch):
    enviados = {}

    def responder(nombre, respuesta):
        def f(cuerpo, ahora):
            enviados[nombre] = cuerpo
            return respuesta
        monkeypatch.setattr(enlace, nombre, f)

    responder("ingreso_kaptus", {"ok": True, "estado": "ingresado", "pid": "pid-inventado-1",
                                 "paciente": {"nombre": "Paciente Inventado", "edad": "70", "rut": "99.990.001-K"}})
    r = pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": "3", "talla": "170", "residente": "R2",
                                                                 "pid": "x", "ts": "2026-12-10 10:00"}})
    assert r == {"ok": True, "estado": "ingresado", "pid": "pid-inventado-1",
                 "paciente": {"cama": 3, "nombre": "Paciente Inventado", "edad": 70, "rut": "99.990.001-K"},
                 "avisos": []}
    assert enviados["ingreso_kaptus"]["firma"] == "KUI" and enviados["ingreso_kaptus"]["talla"] == 170
    assert enviados["ingreso_kaptus"]["pid"] == "" and enviados["ingreso_kaptus"]["residente"] == "R2"
    for visto, llega in (("libre", "libre"), ("pid-inventado-1", "pid-inventado-1"), ("corto", ""), (None, ""),
                         ({"x": 1}, "")):
        pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 3, "pidVisto": visto}})
        assert enviados["ingreso_kaptus"]["pidVisto"] == llega, visto
    responder("guardar_historia", {"ok": False, "error": "CAMA_VACIA"})
    assert pedir({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "texto": "Tos 12.345.678-9 ok",
                  "pid": "pid-inventado-1"}) == {"ok": False, "error": "RCE_CAMA_VACIA"}
    assert enviados["guardar_historia"]["texto"] == "Tos  ok"
    assert enviados["guardar_historia"]["pid"] == "pid-inventado-1"
    responder("mis_camas", None)
    assert pedir({"accion": "misCamas", "correo": KINE, "camas": [3, "3", 50, 2]}) == {"ok": False,
                                                                                        "error": "RCE_SIN_RESPUESTA"}
    assert enviados["mis_camas"]["camas"] == [3, 2]


@con_bases
def test_historias_filtra_rut_y_campos(pedir, dotacion, encendido, monkeypatch):
    monkeypatch.setattr(enlace, "historias_entrega", lambda camas, ahora: {
        "ok": True,
        "historias": [{"cama": 1, "texto": "con rut 12.345.678-9", "pendientes": ["ok", "rut 1234567-8"], "plan": "p",
                       "firma": "KIU", "fecha": "2026-12-10", "turnoPlan": "x"},
                      {"cama": 2, "texto": "", "pendientes": [], "plan": ""}],
        "pacientes": [{"cama": 1, "nombre": "Paciente Inventado", "edad": 130, "rut": "99.990.001-K",
                       "diagnostico": "no viaja"}, {"cama": 2, "nombre": "", "rut": "malo"}],
        "censo": [{"cama": 1, "ocupada": True, "pid": "pid-inventado-1", "ingreso": "2026-12-09 10:00", "sexo": "X",
                   "talla": 170, "edad": 70, "filtros": {"hme": "2026-12-09", "tc": "ayer"}, "metas": "no viaja",
                   "residente": "R3"},
                  {"cama": 2, "ocupada": False}, {"cama": 3, "ocupada": True, "pid": "corto"}],
        "enlaces": {"synapse": "https://synapse.inventado.test/x", "lis": "javascript:alert(1)"},
    })
    assert pedir({"accion": "historias", "camas": [1, 2, 3]}) == {
        "ok": True,
        "historias": [{"cama": 1, "texto": "", "firma": "KIU", "fecha": "2026-12-10", "pendientes": ["ok"],
                       "plan": "p"}],
        "pacientes": [{"cama": 1, "nombre": "Paciente Inventado", "edad": None, "rut": "99.990.001-K"}],
        "censo": [{"cama": 1, "ocupada": True, "pid": "pid-inventado-1", "ingreso": "2026-12-09 10:00", "va": "",
                   "calibre": "", "cm": "", "vaDesde": "", "sexo": "", "talla": 170, "edad": 70,
                   "filtros": {"hme": "2026-12-09", "tc": "", "hepa": ""}, "residente": "R3"},
                  {"cama": 2, "ocupada": False}],
        "enlaces": {"synapse": "https://synapse.inventado.test/x", "lis": ""},
    }


@con_bases
def test_inventario_filtra(pedir, dotacion, encendido, monkeypatch):
    monkeypatch.setattr(enlace, "inventario_equipos", lambda ahora: {"ok": True, "equipos": [
        {"nombre": "VM 1", "cama": "3", "enUso": True, "serie": "S" * 50}, {"nombre": ""}]})
    assert pedir({"accion": "inventario"}) == {"ok": True, "equipos": [
        {"nombre": "VM 1", "categoria": "VM", "ubicacion": "BODEGA", "cama": 3, "enUso": True, "estado": "",
         "detalle": "", "serie": "S" * 40, "marca": "", "modelo": ""}]}


@pytest.mark.parametrize("nombre, iniciales", [
    ("Kine Uno Inventada", "KUI"), ("Ána Pérez", "AP"), ("Diego Melo Villagrán Otro", "DVO"), ("", ""),
])
def test_iniciales_rce(nombre, iniciales):
    assert dot.iniciales_rce(nombre) == iniciales
