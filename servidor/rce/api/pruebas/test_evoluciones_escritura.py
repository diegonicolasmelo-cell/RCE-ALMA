"""GUARDAR_EVOLUCION y ANULAR_EVENTO (familia 2d, parte 2): lo que la paridad no cubre. Todo inventado.

1. Topes de entrada: tipos de los identificadores y de la firma, largo por campo, y lo que la pantalla manda pasa.
2. Todo o nada: si algo falla a mitad del guardado no queda ni la evolución ni la cama a medias.
3. Nombre y RUT del ingreso no quedan en claro en AUDIT_LOG ni en la respuesta.
4. js.numero escribe 0.9 como JS (antes daba «9»)."""
import json

import pytest
from django.db import connections

from rce import esquema
from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import evolucion_escritura, js, repo

NOMBRE, RUT = "Nombre Secreto Inventado", "11.111.111-1"


@pytest.fixture
def unidad(db):
    for i in range(1, 4):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1", "FECHA_INGRESO": "2026-12-01",
        "VIA_AEREA": "Natural", "SOPORTE": "Ambiente"})


def _evo(**extra):
    return {"ID_CAMA": "1", "TURNO_KEY": "2026-12-10-Dia", "PLAN_FIRMA_KINE": "KU1", **extra}


@con_bases
@pytest.mark.parametrize("extra, campo", [
    ({"ID_CAMA": {"x": 1}}, "ID_CAMA"), ({"TURNO_KEY": ["a"]}, "TURNO_KEY"), ({"ID_CAMA": True}, "ID_CAMA"),
    ({"TEXTO_GENERADO": {"t": 1}}, "TEXTO_GENERADO"),
    ({"VENT_MODO": "x" * 5001}, "VENT_MODO"), ({"TEXTO_GENERADO": "x" * 50001}, "TEXTO_GENERADO"),
    ({"FASE_JSON": "x" * 50001}, "FASE_JSON"), ({"ANOTACIONES_JSON": ["x" * 50001]}, "ANOTACIONES_JSON"),
])
def test_topes_rechazan_antes_de_escribir(pedir, sesion, unidad, extra, campo):
    r = pedir("GUARDAR_EVOLUCION", _evo(**extra), token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and campo in r["error"]
    assert repo.leer("EVOLUCIONES") == []


@con_bases
def test_lo_que_manda_la_pantalla_pasa(pedir, sesion, unidad):
    datos = _evo(VENT_FIO2=30, VENT_TI=0.9, KTM_REALIZADA=True, KTM_CANT="2", ES_INGRESO=False, VENT_ADAPTADO=None,
                 TEXTO_GENERADO="t" * 20000, PLAN_PLANES="p" * 9000, ANOTACIONES_JSON=json.dumps([{"t": "a" * 3000}]),
                 PROC_JSON="[]", MUE_TIPOS_JSON="[]")
    r = pedir("GUARDAR_EVOLUCION", datos, token=sesion)
    assert r["ok"] is True, r
    assert repo.leer("EVOLUCIONES")[0]["VENT_TI"] == 0.9


@con_bases
def test_anular_tipos(pedir, sesion, unidad):
    for datos in ({"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": ["pve_ext"]},
                  {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "pve_ext", "patientId": 5},
                  {"idCama": {"a": 1}, "turnoKey": "2026-12-10-Dia", "tipo": "pve_ext"}):
        r = pedir("ANULAR_EVENTO", datos, token=sesion)
        assert r["ok"] is False and r["codigo"] == "VALIDACION", r


@con_bases
def test_todo_o_nada(pedir, sesion, unidad, monkeypatch):
    def revienta(*a, **k):
        raise RuntimeError("falla inventada")
    monkeypatch.setattr(evolucion_escritura, "sync_cama_desde_evolucion", revienta)
    r = pedir("GUARDAR_EVOLUCION", _evo(PLAN_NOTA_TURNO="Nota inventada", PROC_JSON='["PVE"]'), token=sesion)
    assert r == {"ok": False, "error": "guardarEvolucion: RuntimeError", "codigo": "INTERNO"}
    for hoja in ("EVOLUCIONES", "PROCEDIMIENTOS", "TIMELINE", "NOTIFICACIONES"):
        assert repo.leer(hoja) == [], hoja
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1").get("ULTIMO_TURNO_KEY", "") == ""


def _crudo(hoja: str) -> str:
    conexion = connections[ALIAS]
    with conexion.cursor() as c:
        c.execute(f"SELECT * FROM {conexion.ops.quote_name(esquema.hoja(hoja).tabla)}")
        return json.dumps(c.fetchall(), default=str, ensure_ascii=False)


@con_bases
def test_ingreso_sin_nombre_ni_rut_en_claro(pedir, sesion, unidad):
    r = pedir("GUARDAR_EVOLUCION", {"ID_CAMA": "2", "TURNO_KEY": "2026-12-10-Dia", "PLAN_FIRMA_KINE": "KU1",
                                    "ES_INGRESO": True, "PAC_NOMBRE": NOMBRE, "PAC_RUT": RUT, "PAC_EDAD": 50,
                                    "PAC_DIAGNOSTICO": "Dx inventado"}, token=sesion)
    assert r["ok"] is True
    assert NOMBRE not in json.dumps(r, ensure_ascii=False) and RUT not in json.dumps(r)
    for hoja in ("AUDIT_LOG", "CAMAS_ESTADO", "EVOLUCIONES"):
        assert NOMBRE not in _crudo(hoja), hoja
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")["NOMBRE"] == NOMBRE   # se guarda, cifrado


@pytest.mark.parametrize("x, texto", [(0.9, "0.9"), (0.05, "0.05"), (1e-7, "1e-7"), (0.000001, "0.000001"),
                                      (2.7, "2.7"), (450.0, "450"), (-0.25, "-0.25")])
def test_numero_como_js(x, texto):
    assert js.numero(x) == texto
