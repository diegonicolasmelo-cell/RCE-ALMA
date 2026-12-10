"""Pruebas propias de la familia 2h (entrega de turno y asignación) que la paridad no cubre: registro de accesos,
el paciente sale de la cama, topes y tipos, candado, firma de la sesión, el snapshot que no se devuelve y la
asignación compartida con el celular. Todo inventado (@inventado.test)."""
import importlib
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from django.apps import apps as apps_vivas
from django.db import connections

from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce import esquema
from rce.enrutador import ALIAS
from rce.logica import candado, config, kaptus_acciones, repo, turnos
from rce.models import RegistroAcceso, modelo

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
    assert p["GET_ENTREGAS_TURNO"].identidad and not p["GET_ENTREGAS_TURNO"].auditada
    assert not p["GET_ASIGNACION_TURNO"].identidad and not p["GET_ASIGNACION_TURNO"].auditada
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
    assert _accesos() == [(KINE, "rce:GET_ENTREGAS_TURNO", ["entrega:" + r["data"]["id"]])]


@con_bases
def test_guardar_entrega_corta_el_snapshot_y_acota(pedir, sesion, unidad):
    largo = '{"fichas":"' + "x" * 46000 + '"}'
    assert pedir("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10", "turno": "Dia", "snapshotJson": largo},
                 token=sesion)["ok"]
    # Cortado a 45 000 es texto (no un JSON inválido en un JSONField): vuelve tal cual se cortó.
    assert repo.leer("ENTREGAS_TURNO")[0]["SNAPSHOT_JSON"] == largo[:45000]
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
    r = pedir("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10", "turno": "Dia"}, token=sesion)
    assert r == {"ok": False, "error": "guardarEntregaTurno: RuntimeError", "codigo": "INTERNO"}
    monkeypatch.undo()
    assert repo.leer("ENTREGAS_TURNO") == []



# --- Revisión de seguridad del PR #58 ------------------------------------------------------------------------------

def _crudo_entregas() -> str:
    """ENTREGAS_TURNO tal como está en la base (SQL directo, sin descifrar)."""
    conexion = connections[ALIAS]
    with conexion.cursor() as c:
        c.execute(f"SELECT * FROM {conexion.ops.quote_name(esquema.hoja('ENTREGAS_TURNO').tabla)}")
        return json.dumps(c.fetchall(), default=str, ensure_ascii=False)


@con_bases
def test_snapshot_y_notas_quedan_cifrados_y_la_respuesta_no_cambia(pedir, sesion, unidad):
    snap = json.dumps({"fichas": [{"idCama": "1", "nombre": "Paciente Uno Inventado", "dg": "Neumonía inventada"}]})
    notas = json.dumps({"1": "Plan de Paciente Uno Inventado"})
    r = pedir("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10", "turno": "Dia", "idCamas": ["1"], "notas": notas,
                                        "snapshotJson": snap}, token=sesion)
    assert r["ok"]
    crudo = _crudo_entregas()
    for secreto in ("Paciente Uno", "Neumon", "Plan de"):
        assert secreto not in crudo, secreto
    fila = repo.leer("ENTREGAS_TURNO")[0]
    assert fila["SNAPSHOT_JSON"] == snap and fila["NOTAS"] == notas
    lista = pedir("GET_ENTREGAS_TURNO", {}, token=sesion)
    assert lista["ok"] and lista["data"][0]["notas"] == notas and lista["data"][0]["camasIds"] == "1"


@con_bases
def test_entregas_turno_deja_registro_de_acceso_por_fila_devuelta(pedir, sesion, unidad):
    for fecha in ("2026-12-10", "2026-12-11"):
        assert pedir("GUARDAR_ENTREGA_TURNO", {"fecha": fecha, "turno": "Noche", "notas": "{}"}, token=sesion)["ok"]
    repo.actualizar("ENTREGAS_TURNO", "FECHA", "2026-12-10", {"ID": "ENT_1"})
    repo.actualizar("ENTREGAS_TURNO", "FECHA", "2026-12-11", {"ID": "ENT_2"})
    assert pedir("GET_ENTREGAS_TURNO", {"limite": 1}, token=sesion)["ok"]
    assert pedir("GET_ENTREGAS_TURNO", {}, token=sesion)["ok"]
    assert _accesos() == [(KINE, "rce:GET_ENTREGAS_TURNO", ["entrega:ENT_2"]),
                          (KINE, "rce:GET_ENTREGAS_TURNO", ["entrega:ENT_2", "entrega:ENT_1"])]


@pytest.mark.parametrize("datos, motivo", [
    ({}, "Fecha inválida"),
    ({"turno": "Dia"}, "Fecha inválida"),
    ({"fecha": "2026-02-30", "turno": "Dia"}, "Fecha inválida"),
    ({"fecha": "2026-12-10T08:00", "turno": "Dia"}, "Fecha inválida"),
    ({"fecha": "10-12-2026", "turno": "Dia"}, "Fecha inválida"),
    ({"fecha": "2026-12-10"}, "Turno inválido"),
    ({"fecha": "2026-12-10", "turno": "Tarde"}, "Turno inválido"),
    ({"fecha": "2026-12-10", "turno": "dia"}, "Turno inválido"),
])
@con_bases
def test_guardar_entrega_valida_fecha_y_turno_sin_escribir(pedir, sesion, unidad, datos, motivo):
    r = pedir("GUARDAR_ENTREGA_TURNO", {**datos, "snapshotJson": "{}"}, token=sesion)
    assert r["codigo"] == "VALIDACION" and r["error"].startswith(motivo)
    assert repo.leer("ENTREGAS_TURNO") == []
    assert [a["ACCION"] for a in repo.leer("AUDIT_LOG")] == ["GUARDAR_ENTREGA_TURNO_RECHAZADO"]


@con_bases
def test_migracion_2h_cifra_lo_que_estaba_en_claro_y_es_repetible(unidad):
    migracion = importlib.import_module("rce.migrations.0006_2h_cifrar_entregas_turno")
    repo.insertar("ENTREGAS_TURNO", {"ID": "ENT_1", "NOTAS": "x", "SNAPSHOT_JSON": "x"})
    repo.insertar("ENTREGAS_TURNO", {"ID": "ENT_2"})
    # Como quedaban antes de la 0006: NOTAS en claro y SNAPSHOT_JSON como lo escribía un JSONField (con espacios).
    modelo("ENTREGAS_TURNO").objects.using(ALIAS).filter(ID="ENT_1").update(
        NOTAS="Plan de Paciente Uno Inventado", SNAPSHOT_JSON=json.dumps({"nombre": "Paciente Uno Inventado"}))
    editor = SimpleNamespace(connection=connections[ALIAS])
    for _ in range(2):   # repetible: lo ya cifrado no se vuelve a cifrar
        migracion.cifrar(apps_vivas, editor)
        assert "Paciente" not in _crudo_entregas()
        fila = repo.buscar("ENTREGAS_TURNO", "ID", "ENT_1")
        assert fila["NOTAS"] == "Plan de Paciente Uno Inventado"
        assert fila["SNAPSHOT_JSON"] == '{"nombre":"Paciente Uno Inventado"}'
        vacia = repo.buscar("ENTREGAS_TURNO", "ID", "ENT_2")
        assert "NOTAS" not in vacia and "SNAPSHOT_JSON" not in vacia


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
