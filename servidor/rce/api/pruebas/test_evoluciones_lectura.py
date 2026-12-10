"""Pruebas propias de la familia 2d, parte 1 (lecturas de evoluciones y plantillas) que la paridad no cubre: registro
de accesos, topes y tipos, candado, auditoría con el kine de la sesión, filtro en la base y el registro por familias.
Todo inventado (@inventado.test)."""
from contextlib import contextmanager

import pytest

from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import candado, evoluciones_lectura, repo
from rce.models import RegistroAcceso

P1 = "pid-inventado-1"


@pytest.fixture
def unidad(db):
    for i in range(1, 6):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-09-Dia", "ID_CAMA": "1", "PATIENT_ID": P1,
                                  "TURNO_KEY": "2026-12-09-Dia", "PAC_NOMBRE": "Paciente Inventado Uno"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-10-Dia", "ID_CAMA": "1", "PATIENT_ID": P1,
                                  "TURNO_KEY": "2026-12-10-Dia", "PAC_NOMBRE": "Paciente Inventado Uno"})
    # Cama 2: celda numérica (vive en x_crudo) y otra con espacios: las dos calzan con «2» como en Diego.
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_2_2026-12-09-Dia", "ID_CAMA": 2,
                                  "TURNO_KEY": "2026-12-09-Dia", "PAC_NOMBRE": "Sin Pid Inventado"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_2_2026-12-08-Dia", "ID_CAMA": " 2 ",
                                  "TURNO_KEY": "2026-12-08-Dia"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_12_2026-12-09-Dia", "ID_CAMA": "12",
                                  "TURNO_KEY": "2026-12-09-Dia"})
    repo.insertar("PLANTILLAS_EVOLUCION", {"ID": "pl_ku1", "DUENO": "KU1", "CASO": "general", "NOMBRE": "Mía",
                                           "CUERPO": "{dia}", "ACTIVO": True, "ORDEN": 1})


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))


# --- Registro por familias -------------------------------------------------------------------------------------------

def test_parte_1_de_2d_registrada_sin_guardar_ni_anular():
    from rce.api import registro
    portadas = registro.portadas()
    for nombre in ("GET_EVOLUCION", "GET_EVO_TURNO", "GET_EVOLUCION_PREVIA", "GET_EVOLUCIONES_RECIENTES",
                   "GET_EVOS_DEL_DIA", "GET_REINTUB_N", "GET_PLANTILLAS"):
        assert nombre in portadas and portadas[nombre].auditada is False
    assert portadas["PLANTILLA_GUARDAR"].auditada and portadas["PLANTILLA_RETIRAR"].auditada
    for nombre in ("GET_EVOLUCION", "GET_EVO_TURNO", "GET_EVOLUCION_PREVIA", "GET_EVOLUCIONES_RECIENTES",
                   "GET_EVOS_DEL_DIA"):
        assert portadas[nombre].identidad, nombre
    for nombre in ("GET_REINTUB_N", "GET_PLANTILLAS", "PLANTILLA_GUARDAR", "PLANTILLA_RETIRAR"):
        assert not portadas[nombre].identidad, nombre


# --- Registro de accesos ---------------------------------------------------------------------------------------------

@con_bases
def test_lecturas_con_nombre_dejan_registro_de_acceso(pedir, sesion, unidad):
    assert pedir("GET_EVOLUCION", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "patientId": P1}, token=sesion)["ok"]
    assert pedir("GET_EVO_TURNO", {"idCama": "1", "turnoKey": "2026-12-10-Dia"}, token=sesion)["ok"]
    assert pedir("GET_EVOLUCION_PREVIA", {"idCama": "1", "turnoKey": "2026-12-10-Dia"}, token=sesion)["ok"]
    assert pedir("GET_EVOLUCIONES_RECIENTES", {"idCama": "2"}, token=sesion)["ok"]
    assert pedir("GET_EVOS_DEL_DIA", {"fecha": "2026-12-09"}, token=sesion)["ok"]
    assert pedir("GET_EVOLUCION", {"idCama": "4", "turnoKey": "2026-12-10-Dia"}, token=sesion)["data"] is None
    assert _accesos() == [
        (KINE, "rce:GET_EVOLUCION", [P1]),
        (KINE, "rce:GET_EVO_TURNO", [P1]),            # actual y previa, sin repetir
        (KINE, "rce:GET_EVOLUCION_PREVIA", [P1]),
        (KINE, "rce:GET_EVOLUCIONES_RECIENTES", ["sin-pid:evo:2"]),
        (KINE, "rce:GET_EVOS_DEL_DIA", [P1, "sin-pid:evo:2"]),
    ]                                                  # sin evolución entregada, sin fila


# --- Filtro en la base -----------------------------------------------------------------------------------------------

@con_bases
def test_evos_de_cama_filtra_como_diego(unidad):
    ids = [e["ID_EVOLUCION"] for e in evoluciones_lectura.evos_de_cama("2")]
    assert ids == ["CAMA_2_2026-12-09-Dia", "CAMA_2_2026-12-08-Dia"]        # numérica y con espacios, no la 12
    assert [e["ID_EVOLUCION"] for e in evoluciones_lectura.evos_de_cama(1)] == [
        "CAMA_1_2026-12-09-Dia", "CAMA_1_2026-12-10-Dia"]
    assert evoluciones_lectura.evos_de_cama("3") == []


@con_bases
def test_reintubaciones_cuenta_solo_los_pedidos(pedir, sesion, unidad):
    for pid in (P1, P1, "pid-inventado-2", ""):
        repo.insertar("REINTUBACIONES", {"ID_REINTUB": "R" + pid, "PATIENT_ID": pid})
    assert pedir("GET_REINTUB_N", {"pids": [P1, "pid-inventado-nadie", 7]}, token=sesion)["data"] == {P1: 2}


# --- Topes y tipos ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos, error", [
    ("GET_REINTUB_N", {"pids": "pid-inventado-1"}, "El campo «pids» debe ser una lista."),
    ("GET_REINTUB_N", {"pids": [{"a": 1}]}, "El campo «pids» solo admite textos o números."),
    ("GET_REINTUB_N", {"pids": [True]}, "El campo «pids» solo admite textos o números."),
    ("GET_REINTUB_N", {"pids": ["x"] * 1001}, "El campo «pids» trae más de 1000 elementos."),
    ("GET_REINTUB_N", {"pids": ["x" * 81]}, "El campo «pids» trae un texto demasiado largo."),
    ("GET_EVOLUCION", {"idCama": "1", "turnoKey": 20261210}, "El campo «turnoKey» debe ser texto."),
    ("GET_EVOLUCION", {"idCama": {"x": 1}}, "El campo «idCama» debe ser texto o número."),
    ("GET_EVOLUCIONES_RECIENTES", {"idCama": "1", "limite": [5]}, "El campo «limite» debe ser texto o número."),
    ("GET_EVO_TURNO", {"idCama": "1", "patientId": "p" * 81}, "El campo «patientId» pasa de 80 caracteres."),
])
@con_bases
def test_lecturas_rechazan_entradas_fuera_de_tipo(pedir, sesion, unidad, accion, datos, error):
    assert pedir(accion, datos, token=sesion) == {"ok": False, "codigo": "VALIDACION", "error": error}
    assert _accesos() == []


@con_bases
def test_plantilla_con_textos_fuera_de_tipo_se_rechaza_y_audita(pedir, sesion, unidad):
    r = pedir("PLANTILLA_GUARDAR", {"dueno": "KU1", "nombre": 5, "cuerpo": "{dia}"}, token=sesion)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": "El campo «nombre» debe ser texto."}
    r = pedir("PLANTILLA_GUARDAR", {"dueno": "KU1", "nombre": "x", "cuerpo": "{dia}" * 2001}, token=sesion)
    assert r["error"] == "El campo «cuerpo» pasa de 10000 caracteres."
    acciones = [(f["ACCION"], f["USUARIO_EMAIL"]) for f in repo.leer("AUDIT_LOG")]
    assert acciones == [("PLANTILLA_GUARDAR_RECHAZADO", KINE)] * 2
    assert len(repo.leer("PLANTILLAS_EVOLUCION")) == 1


# --- Candado y auditoría ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos", [
    ("PLANTILLA_GUARDAR", {"dueno": "KU1", "nombre": "Nueva", "cuerpo": "{dia}"}),
    ("PLANTILLA_RETIRAR", {"id": "pl_ku1", "dueno": "KU1"}),
])
@con_bases
def test_escrituras_de_plantillas_con_candado_ocupado_no_escriben(pedir, sesion, unidad, monkeypatch, accion, datos):
    antes = repo.leer("PLANTILLAS_EVOLUCION")

    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    assert pedir(accion, datos, token=sesion)["codigo"] == "LOCK_TIMEOUT"
    assert repo.leer("PLANTILLAS_EVOLUCION") == antes
    assert repo.leer("AUDIT_LOG") == []      # LOCK_TIMEOUT no se audita (como Diego)


@con_bases
def test_auditoria_de_plantillas_con_el_kine(pedir, sesion, unidad):
    r = pedir("PLANTILLA_GUARDAR", {"dueno": "KU1", "nombre": "Nueva", "cuerpo": "{dia}"}, token=sesion)
    assert r["ok"] and r["data"]["plantilla"]["por"] == "KU1"
    assert pedir("PLANTILLA_RETIRAR", {"id": "pl_ku1", "dueno": "KU1"}, token=sesion)["ok"]
    filas = [(f["ACCION"], f["USUARIO_EMAIL"], f["FIRMA"], f["ID_ENTIDAD"], f["RESUMEN"]) for f in repo.leer("AUDIT_LOG")]
    assert filas == [("PLANTILLA_GUARDAR", KINE, "KU1", r["data"]["id"], "plantilla_creada"),
                     ("PLANTILLA_RETIRAR", KINE, "KU1", "pl_ku1", "plantilla_retirada")]
    assert repo.buscar("PLANTILLAS_EVOLUCION", "ID", r["data"]["id"])["ORDEN"] == 2


@con_bases
def test_error_interno_sale_sin_datos(pedir, sesion, unidad, monkeypatch):
    def explota(*a, **k):
        raise RuntimeError("Paciente Inventado Uno")

    monkeypatch.setattr(evoluciones_lectura, "evos_de_cama", explota)
    r = pedir("GET_EVO_TURNO", {"idCama": "1", "turnoKey": "2026-12-10-Dia"}, token=sesion)
    assert r == {"ok": False, "codigo": "INTERNO", "error": "obtenerEvoTurno: RuntimeError"}
