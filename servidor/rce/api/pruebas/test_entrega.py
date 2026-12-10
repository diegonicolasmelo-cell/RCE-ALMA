"""Pruebas propias de la familia 2h (entrega de turno y asignación) que la paridad no cubre: registro de accesos,
el paciente sale de la cama, topes y tipos, candado, firma de la sesión, el snapshot que no se devuelve y la
asignación compartida con el celular. Todo inventado (@inventado.test)."""
import json
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest

from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import candado, config, kaptus_acciones, repo, turnos
from rce.models import RegistroAcceso

P1 = "pid-inventado-1"
TK = "2026-12-10-Dia"


@pytest.fixture
def unidad(db):
    for i in range(1, 6):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"OCUPADA": True, "PATIENT_ID": P1, "NOMBRE": "Paciente Uno Inventado",
                                                     "SOPORTE": "VM"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "e1", "ID_CAMA": "1", "PATIENT_ID": P1, "TURNO_KEY": TK,
                                  "FECHA": "2026-12-10", "PAC_NOMBRE": "Paciente Uno Inventado", "PLAN_PLANES": "Plan"})
    # La evolución de otro paciente en la misma cama y turno (cama rotada): nunca sale en la ficha.
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "e2", "ID_CAMA": "1", "PATIENT_ID": "pid-anterior-1", "TURNO_KEY": TK,
                                  "PAC_NOMBRE": "Paciente Anterior Inventado", "PLAN_PLANES": "Plan ajeno"})
    # Cama 3 libre, con la evolución del turno del que se fue (como Diego).
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "e3", "ID_CAMA": "3", "PATIENT_ID": "pid-egresado-3", "TURNO_KEY": TK,
                                  "PAC_NOMBRE": "Paciente Egresado Inventado"})


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))


# --- Registro por familias -----------------------------------------------------------------------------------------

def test_familia_2h_registrada():
    from rce.api import registro
    p = registro.portadas()
    assert p["GET_ENTREGA_TURNO"].identidad and not p["GET_ENTREGA_TURNO"].auditada
    for n in ("GET_ENTREGAS_TURNO", "GET_ASIGNACION_TURNO"):
        assert not p[n].identidad and not p[n].auditada
    for n in ("GUARDAR_ENTREGA_TURNO", "SET_ASIGNACION_TURNO"):
        assert p[n].auditada and not p[n].identidad
    assert "2h" not in registro.pendientes()


# --- GET_ENTREGA_TURNO ---------------------------------------------------------------------------------------------

@con_bases
def test_entrega_deja_registro_de_acceso_por_ficha(pedir, sesion, unidad):
    r = pedir("GET_ENTREGA_TURNO", {"idCamas": ["1", "2", "3", "99"], "fecha": "2026-12-10", "turno": "Dia"},
              token=sesion)
    assert r["ok"]
    fichas = {f["idCama"]: f for f in r["data"]["fichas"]}
    assert fichas["1"]["nombre"] == "Paciente Uno Inventado" and fichas["1"]["plan"] == "Plan"
    assert fichas["2"]["nombre"] == "" and fichas["99"]["nombre"] == ""
    assert _accesos() == [(KINE, "rce:GET_ENTREGA_TURNO", [P1, "pid-egresado-3"])]


@con_bases
def test_entrega_el_paciente_sale_de_la_cama_no_del_cliente(pedir, sesion, unidad):
    """El cliente no elige paciente: un patientId en datos no cambia nada."""
    r = pedir("GET_ENTREGA_TURNO", {"idCamas": ["1"], "fecha": "2026-12-10", "turno": "Dia",
                                    "patientId": "pid-anterior-1"}, token=sesion)
    f = r["data"]["fichas"][0]
    assert f["nombre"] == "Paciente Uno Inventado" and f["plan"] == "Plan"
    assert "Plan ajeno" not in json.dumps(r, ensure_ascii=False)


@con_bases
def test_entrega_sin_fichas_con_datos_no_deja_registro(pedir, sesion, unidad):
    assert pedir("GET_ENTREGA_TURNO", {"idCamas": ["2"], "fecha": "2026-12-10", "turno": "Dia"}, token=sesion)["ok"]
    assert _accesos() == []
    assert pedir("GET_ENTREGA_TURNO", {"idCamas": [], "fecha": "2026-12-10", "turno": "Dia"}, token=sesion)[
        "codigo"] == "VALIDACION"
    assert _accesos() == []


@pytest.mark.parametrize("datos, motivo", [
    ({"idCamas": "1", "fecha": "2026-12-10", "turno": "Dia"}, "debe ser una lista"),
    ({"idCamas": [str(i) for i in range(101)], "fecha": "2026-12-10", "turno": "Dia"}, "más de 100"),
    ({"idCamas": [{"x": 1}], "fecha": "2026-12-10", "turno": "Dia"}, "solo admite"),
    ({"idCamas": [True], "fecha": "2026-12-10", "turno": "Dia"}, "solo admite"),
    ({"idCamas": ["1" * 21], "fecha": "2026-12-10", "turno": "Dia"}, "demasiado largo"),
    ({"idCamas": ["1"], "fecha": "2026-02-30", "turno": "Dia"}, "Fecha inválida"),
    ({"idCamas": ["1"], "fecha": 20261210, "turno": "Dia"}, "debe ser texto"),
    ({"idCamas": ["1"], "fecha": "2026-12-10", "turno": "dia"}, "Turno inválido"),
])
@con_bases
def test_entrega_topes_y_tipos(pedir, sesion, unidad, datos, motivo):
    r = pedir("GET_ENTREGA_TURNO", datos, token=sesion)
    assert r["codigo"] == "VALIDACION" and motivo in r["error"], r
    assert _accesos() == []


# --- GUARDAR_ENTREGA_TURNO / GET_ENTREGAS_TURNO --------------------------------------------------------------------

@con_bases
def test_guardar_entrega_firma_de_la_sesion_y_snapshot_que_no_vuelve(pedir, sesion, unidad):
    snap = json.dumps({"fichas": [{"idCama": "1", "nombre": "Paciente Uno Inventado"}]})
    r = pedir("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10", "turno": "Dia", "kineEntrega": "OTRA",
                                        "kineRecibe": "KD2", "idCamas": ["1"], "resumen": {"ocupadas": 1, "enVM": 1},
                                        "notas": "{}", "snapshotJson": snap}, token=sesion)
    assert r == {"ok": True, "data": {"id": "ENT_" + str(int(AHORA.timestamp()) * 1000), "entidad": "ENTREGAS_TURNO"}}
    fila = repo.leer("ENTREGAS_TURNO")[0]
    assert fila["KINE_ENTREGA"] == "KU1" and fila["AUTOR_EMAIL"] == KINE and fila["KINE_RECIBE"] == "KD2"
    assert fila["SNAPSHOT_JSON"] == snap
    audit = repo.leer("AUDIT_LOG")[-1]
    assert audit["ACCION"] == "GUARDAR_ENTREGA_TURNO" and audit["ID_ENTIDAD"] == r["data"]["id"]
    assert "Paciente" not in json.dumps(audit, ensure_ascii=False)
    lista = pedir("GET_ENTREGAS_TURNO", {}, token=sesion)
    assert lista["ok"] and len(lista["data"]) == 1
    assert "snapshot" not in json.dumps(lista, ensure_ascii=False).lower()
    assert "Paciente" not in json.dumps(lista, ensure_ascii=False)
    assert _accesos() == []


@con_bases
def test_guardar_entrega_corta_el_snapshot_y_acota(pedir, sesion, unidad):
    largo = "x" * 46000
    assert pedir("GUARDAR_ENTREGA_TURNO", {"snapshotJson": largo}, token=sesion)["ok"]
    assert len(repo.leer("ENTREGAS_TURNO")[0]["SNAPSHOT_JSON"]) == 45000
    for datos in ({"snapshotJson": "x" * 50001}, {"notas": "x" * 50001}, {"idCamas": "1"}, {"resumen": [1]},
                  {"resumen": {"ocupadas": "3"}}, {"resumen": {"enVM": -1}}, {"kineRecibe": {"a": 1}},
                  {"snapshotJson": {"a": 1}}):
        r = pedir("GUARDAR_ENTREGA_TURNO", datos, token=sesion)
        assert r["codigo"] == "VALIDACION", datos
    assert len(repo.leer("ENTREGAS_TURNO")) == 1
    assert sum(1 for a in repo.leer("AUDIT_LOG") if a["ACCION"] == "GUARDAR_ENTREGA_TURNO_RECHAZADO") == 8


@pytest.mark.parametrize("accion, datos", [
    ("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10", "turno": "Dia"}),
    ("SET_ASIGNACION_TURNO", {"key": TK, "data": "{\"team\":[\"KU1\"],\"assign\":{\"1\":\"KU1\"}}"}),
])
@con_bases
def test_escrituras_con_candado_ocupado_no_escriben(pedir, sesion, unidad, monkeypatch, accion, datos):
    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    assert pedir(accion, datos, token=sesion)["codigo"] == "LOCK_TIMEOUT"
    assert repo.leer("ENTREGAS_TURNO") == [] and config.propiedad(turnos.ASIG_PREFIX + TK) is None
    assert repo.leer("AUDIT_LOG") == []


@con_bases
def test_guardar_entrega_que_falla_al_escribir_no_deja_nada(pedir, sesion, unidad, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("disco lleno inventado")

    monkeypatch.setattr(repo, "insertar", falla)
    r = pedir("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10"}, token=sesion)
    assert r == {"ok": False, "error": "guardarEntregaTurno: RuntimeError", "codigo": "INTERNO"}
    monkeypatch.undo()
    assert repo.leer("ENTREGAS_TURNO") == []


# --- Asignación ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("data, motivo", [
    ("null", "debe ser un objeto"),
    ("[1]", "debe ser un objeto"),
    ("{\"team\":\"KU1\"}", "«team»"),
    ("{\"team\":[true]}", "«team»"),
    ("{\"team\":[\"" + "A" * 21 + "\"]}", "«team»"),
    ("{\"assign\":[\"1\"]}", "«assign»"),
    ("{\"assign\":{\"1\":{\"f\":\"KU1\"}}}", "«assign»"),
    ("{\"assign\":{\"" + "1" * 21 + "\":\"KU1\"}}", "«assign»"),
    (json.dumps({"assign": {str(i): "KU1" for i in range(101)}}), "«assign»"),
])
@con_bases
def test_asignacion_revisada(pedir, sesion, unidad, data, motivo):
    r = pedir("SET_ASIGNACION_TURNO", {"key": TK, "data": data}, token=sesion)
    assert r["codigo"] == "VALIDACION" and motivo in r["error"], r
    assert config.propiedad(turnos.ASIG_PREFIX + TK) is None


@con_bases
def test_asignacion_topes_del_texto(pedir, sesion, unidad):
    hondo = "{\"assign\":{\"1\":" + "[" * 5 + "]" * 5 + "}}"
    assert "anidado" in pedir("SET_ASIGNACION_TURNO", {"key": TK, "data": hondo}, token=sesion)["error"]
    assert pedir("SET_ASIGNACION_TURNO", {"key": TK, "data": "x" * 10001}, token=sesion)["codigo"] == "VALIDACION"
    assert pedir("SET_ASIGNACION_TURNO", {"key": TK, "data": {"team": []}}, token=sesion)["codigo"] == "VALIDACION"
    assert pedir("GET_ASIGNACION_TURNO", {"key": "x" * 31}, token=sesion)["codigo"] == "VALIDACION"


@con_bases
def test_asignacion_compartida_con_el_celular(pedir, sesion, unidad):
    """Lo que guarda la pantalla lo lee y lo completa el celular (kaptus mis_camas), y al revés."""
    ahora = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
    assert pedir("SET_ASIGNACION_TURNO", {"key": TK, "data": json.dumps({"team": ["KU1"], "assign": {"1": "KU1"}})},
                 token=sesion)["ok"]
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KD2", "NOMBRE": "Kine Dos Inventado", "EMAIL": "kine.dos@inventado.test",
                                   "ACTIVO": True})
    r = kaptus_acciones.mis_camas({"autor": "kine.dos@inventado.test", "camas": [2, 3]}, ahora=ahora)
    assert r["ok"], r
    data = pedir("GET_ASIGNACION_TURNO", {"key": TK}, token=sesion)["data"]
    assert data == {"team": ["KU1", "KD2"], "assign": {"1": "KU1", "2": "KD2", "3": "KD2"}}
