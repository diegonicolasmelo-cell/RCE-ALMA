"""Ningún dato clínico fuera de la hospitalización (regla de Manuel, 14-dic-2026): `rce.logica.rango` y todo el que lo usa.
Datos inventados."""
import json
from datetime import datetime
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command

from rce.logica import (auditoria_calidad, camas, coordinacion, entrega, evaluaciones, evolucion_escritura,
                        kaptus_acciones, kaptus_lote, notificaciones, repo)
from rce.pruebas.conftest import con_base

AHORA = datetime(2026, 12, 8, 11, 0, tzinfo=ZoneInfo("America/Santiago"))
PID, CTX = "pid-inventado-rango", {"firma": "APF", "email": "ana.prueba@inventado.test"}
DE_OTRO = {"ULT_PIM": "-40", "ULT_PIM_FECHA": "2026-11-20", "ULT_PIM_FIRMA": "ZZQ",
           "TS_DATOS_VA": "2026-11-20 10:00"}
ESCALAS = {"MRC": "48", "FSS": "20", "PIM": "-30", "DINAMO": "18", "CPAX": "25", "PEM": "40", "FEM": "120", "ECO": "2.1",
           "DEGLUCION": "Apta"}
COLUMNA = {"MRC": "EVAL_T_MRC", "FSS": "EVAL_T_FSS", "PIM": "EVAL_T_PIM", "DINAMO": "EVAL_T_DINAMO", "CPAX": "CPAX_TOTAL",
           "PEM": "EVAL_T_PEM", "FEM": "EVAL_T_FEM", "ECO": "EVAL_T_GROSOR", "DEGLUCION": "EVAL_DEGLUCION"}


def _cama(**celdas):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": True, "PATIENT_ID": PID, "NOMBRE": "Paciente Inventado",
                                   "RUT": "11111111-1", "VIA_AEREA": "TOT", "SOPORTE": "VM", "MODO": "CPAP/PS",
                                   "FECHA_INGRESO": "2026-12-05", "TS_INGRESO": "2026-12-05 02:00", **celdas})


def _fila():
    return camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", "5")


def _medir(**datos):
    return evaluaciones.eval_registrar({"idCama": "5", "escala": "PIM", "total": "-30", **datos}, CTX, ahora=AHORA)


def _hojas():
    return {h: repo.leer(h) for h in ("CAMAS_ESTADO", "EVALUACIONES", "EVOLUCIONES", "TIMELINE", "ARCHIVO_PACIENTES",
                                      "KAPTUS_EVENTOS", "KAPTUS_CONTROLES")}


def _evolucion(turno_key, **datos):
    return evolucion_escritura.guardar_evolucion(
        {"ID_CAMA": "5", "TURNO_KEY": turno_key, "PAC_NOMBRE": "Paciente Inventado", "VENT_VIA_AEREA": "TOT",
         "VENT_SOPORTE": "VM", "PLAN_FIRMA_KINE": "APF", **datos}, CTX, ahora=AHORA)


# --- Registrar una evaluación ------------------------------------------------------------------------------------------

@con_base
@pytest.mark.parametrize("escala", ESCALAS)
def test_tarjeta_por_turno(db, escala):
    """Ingresó a las 02:00 del 5: su primer turno es la Noche del 4."""
    _cama()
    antes = _hojas()
    for fecha, turno in (("2026-12-03", "Noche"), ("2026-12-04", "Dia")):
        r = _medir(escala=escala, total=ESCALAS[escala], fecha=fecha, turno=turno)
        assert not r["ok"] and "anterior al ingreso" in r["error"] and "No se guardó nada" in r["error"]
        assert _hojas() == antes
    for fecha, turno in (("2026-12-04", "Noche"), ("2026-12-05", "Dia"), ("2026-12-08", "Dia")):
        assert _medir(escala=escala, total=ESCALAS[escala], fecha=fecha, turno=turno)["ok"]


@con_base
def test_sin_turno_la_fecha_basta(db):
    _cama()
    assert _medir(fecha="2026-12-04")["ok"]
    assert [e["TURNO"] for e in repo.leer("EVALUACIONES")] == ["Noche"]
    assert not _medir(fecha="2026-12-03")["ok"]


@con_base
def test_solo_fecha_de_ingreso_y_sin_ella(db):
    _cama(TS_INGRESO="")
    assert _medir(fecha="2026-12-04", turno="Noche")["ok"]
    assert not _medir(fecha="2026-12-04", turno="Dia")["ok"]
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"FECHA_INGRESO": ""})
    assert _medir(fecha="2026-11-01", turno="Dia")["ok"]   # sin ingreso escrito no se inventa un piso


@con_base
def test_hora_de_ingreso_puesta_mucho_despues(db):
    """Cama antigua sin hora: el primer guardado le puso la de ese momento. Manda la fecha de ingreso."""
    _cama(TS_INGRESO="2026-12-08 10:00")
    assert _medir(fecha="2026-12-06", turno="Dia")["ok"]


@con_base
def test_corregir_no_saca_del_rango(db):
    _cama()
    id_ = _medir(fecha="2026-12-06", turno="Dia")["data"]["idEval"]
    antes = _hojas()
    assert not _medir(fecha="2026-12-02", turno="Dia", anulaId=id_)["ok"]
    assert _hojas() == antes


# --- El espejo de la cama ------------------------------------------------------------------------------------------------

@con_base
def test_el_espejo_de_otro_paciente_no_se_muestra(db):
    _cama(ULT_COOP="Cooperador", ULT_MRC="50", ULT_MRC_FECHA="2026-11-20", ULT_FSS="22", ULT_FSS_FECHA="2026-12-06",
          ULT_PS="8", FECHA_INICIO_SOPORTE="2026-11-01", **DE_OTRO)
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "evo-inv", "ID_CAMA": "5", "PATIENT_ID": PID, "FECHA": "2026-12-06", "TURNO": "Dia",
                                  "TURNO_KEY": "2026-12-06-Dia", "SED_COOPERACION": "Cooperador", "VENT_PS": "8"})
    antes = _hojas()
    una = camas.obtener_cama("5", ahora=AHORA)["data"]
    todas = camas.obtener_todas_las_camas(ahora=AHORA)["data"][0]
    assert kaptus_acciones.censo([5], AHORA)[0]["tsDatosVa"] in ("", None)
    for c in (una, todas):
        assert c["TS_DATOS_VA"] == ""
        assert (c["ULT_PIM"], c["ULT_PIM_FECHA"], c["ULT_PIM_FIRMA"], c["ULT_MRC"]) == ("", "", "", "")
        assert (c["ULT_FSS"], c["ULT_FSS_FECHA"]) == ("22", "2026-12-06")
    titulos = [a["titulo"] for a in notificaciones.alertas_unidad("2026-12-08", AHORA)]
    assert "MRC-ss pendiente" in titulos and any("pimometría" in t for t in titulos)
    ficha = entrega.obtener_entrega_turno(["5"], "2026-12-08", "Dia", ahora=AHORA)["data"]["fichas"][0]
    assert "MRC-SS" not in json.dumps(ficha["evals"]) and "FSS 22" in json.dumps(ficha["evals"])
    assert "Cooperador sin MRC-SS" in json.dumps(auditoria_calidad.auditoria_calidad(ahora=AHORA, entregados=[]),
                                                 ensure_ascii=False)
    assert _hojas() == antes   # leer no escribe
    assert _medir()["ok"]      # y la propia sí se ve
    assert camas.obtener_cama("5", ahora=AHORA)["data"]["ULT_PIM"] == "-30"


@con_base
def test_una_medicion_mal_fechada_no_bloquea_el_espejo(db):
    _cama(**DE_OTRO)
    repo.insertar("EVALUACIONES", {"ID_EVAL": "vieja", "PATIENT_ID": PID, "ID_CAMA": "5", "ESCALA": "PIM", "TOTAL": "-99",
                                   "FECHA": "2027-12-06", "TURNO": "Dia", "ANULADA": False})
    assert _medir()["ok"]
    assert (_fila()["ULT_PIM"], _fila()["ULT_PIM_FECHA"]) == ("-30", "2026-12-08")


# --- La evolución --------------------------------------------------------------------------------------------------------

@con_base
@pytest.mark.parametrize("escala", ESCALAS)
def test_evolucion_fuera_de_rango_avisa_y_no_escribe(db, escala):
    _cama(TS_INGRESO="2026-12-05 15:00")
    antes = _hojas()
    r = _evolucion("2026-12-04-Noche", **{COLUMNA[escala]: ESCALAS[escala]})
    assert not r["ok"] and "anterior al ingreso" in r["error"] and "evaluaciones" in r["error"]
    assert _hojas() == antes
    assert _evolucion("2026-12-05-Dia", **{COLUMNA[escala]: ESCALAS[escala]})["ok"]
    assert [e["ESCALA"] for e in repo.leer("EVALUACIONES")] == [escala]


@con_base
def test_evolucion_sin_evaluaciones_o_ya_registradas_no_se_traba(db):
    _cama()
    assert _evolucion("2026-12-04-Noche", EVAL_T_PIM="-30")["ok"]
    assert _evolucion("2026-12-04-Dia")["ok"]                              # sin evaluaciones, como hoy
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"TS_INGRESO": "2026-12-05 15:00"})
    assert _evolucion("2026-12-04-Noche", EVAL_T_PIM="-30")["ok"]         # ya estaba: se puede volver a guardar
    assert not _evolucion("2026-12-04-Noche", EVAL_T_PIM="-35")["ok"]     # un valor nuevo no


@con_base
def test_cultivo_de_la_noche_de_ingreso(db):
    _cama()
    muestra = {"MUE_REALIZADAS": True, "MUE_TIPOS_JSON": '["Inventado"]'}
    r = _evolucion("2026-12-04-Dia", **muestra)
    assert not r["ok"] and "Cultivo" in r["error"]
    assert _evolucion("2026-12-04-Noche", **muestra)["ok"]


@con_base
def test_la_evolucion_no_arrastra_el_espejo_de_otro(db):
    _cama(**DE_OTRO)
    assert _evolucion("2026-12-08-Dia")["ok"]
    assert (_fila()["ULT_PIM"], _fila()["ULT_PIM_FECHA"], _fila()["ULT_PIM_FIRMA"]) == ("", "", "")


@con_base
def test_ingreso_por_evolucion_tardio_y_sin_restos(db):
    """El ingreso del turno Día escrito a las 22:00: su evaluación entra. La cama libre traía restos de otro."""
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": False, "ULT_DINAMO": "12", "ULT_PS": "9", **DE_OTRO})
    r = evolucion_escritura.guardar_evolucion(
        {"ID_CAMA": "5", "TURNO_KEY": "2026-12-08-Dia", "ES_INGRESO": True, "PAC_NOMBRE": "Paciente Inventado",
         "PAC_RUT": "11111111-1", "PLAN_FIRMA_KINE": "APF", "EVAL_T_MRC": "48"}, CTX, ahora=AHORA.replace(hour=22))
    assert r["ok"], r
    f = _fila()
    assert (f["ULT_PIM"], f["ULT_DINAMO"], f["ULT_PS"], str(f["ULT_MRC"])) == ("", "", "", "48")
    assert [e["ESCALA"] for e in repo.leer("EVALUACIONES")] == ["MRC"]


@con_base
def test_cambiar_la_hora_de_ingreso_desde_la_evolucion(db):
    _cama()
    assert _medir(fecha="2026-12-04", turno="Noche")["ok"]
    antes = _hojas()
    r = _evolucion("2026-12-08-Dia", PAC_HORA_INGRESO="15:00")
    assert not r["ok"] and "quedarían fuera" in r["error"]
    assert _hojas() == antes
    assert _evolucion("2026-12-08-Dia", PAC_HORA_INGRESO="03:00")["ok"]


# --- Coordinación --------------------------------------------------------------------------------------------------------

@con_base
@pytest.mark.parametrize("egresado", (False, True))
def test_coordinacion_no_deja_evaluaciones_fuera(db, monkeypatch, egresado):
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "COO"})
    _cama()
    assert _medir(fecha="2026-12-06", turno="Dia")["ok"]
    if egresado:
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"OCUPADA": False, "PATIENT_ID": ""})
        repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "arch-inv", "PATIENT_ID": PID, "FECHA_INGRESO": "2026-12-05",
                                            "TS_INGRESO": "2026-12-05 02:00", "FECHA_EGRESO": "2026-12-08"})

    def corregir(**cambios):
        return coordinacion.corregir({"patientId": PID, "cambios": cambios}, AHORA)

    r = corregir(FECHA_INGRESO="2026-12-08")
    assert r["ok"] and r["data"]["fueraDeRango"] == 1   # avisa cuántas, no frena ni borra
    assert len(repo.leer("EVALUACIONES")) == 1
    r = corregir(FECHA_INGRESO="2026-12-03")
    assert r["ok"] and r["data"]["fueraDeRango"] == 0   # siempre la clave, como Diego 7.32
    if egresado:
        assert corregir(FECHA_EGRESO="2026-12-05")["data"]["fueraDeRango"] == 1


@con_base
def test_corregir_la_hora_de_una_evaluacion_del_celular(db, monkeypatch):
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "COO"})
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    assert _lote(_item("ev-inventado-01", "2026-12-06 10:00"))[1] == []
    antes = _hojas()
    r = coordinacion.corregir_evento({"idEvento": "ev-inventado-01", "fecha": "2026-12-03", "hora": "10:00",
                                      "motivo": "prueba"}, AHORA)
    assert not r["ok"] and "anterior al ingreso" in r["error"]
    assert _lote(_item("ev-inventado-02", "2026-12-08 10:00", evento="CORRECCION",
                       datos={"corrige": "ev-inventado-01", "en": "2026-12-03 10:00"}))[1] \
        == [("ev-inventado-02", "ANTES_DEL_INGRESO")]
    assert _hojas() == antes


@con_base
def test_cama_con_fecha_y_sin_hora(db):
    """La hora la pone el propio guardado, a las 22:00: no saca las evaluaciones del turno Día que se escribe."""
    _cama(FECHA_INGRESO="2026-12-08", TS_INGRESO="")
    r = evolucion_escritura.guardar_evolucion({"ID_CAMA": "5", "TURNO_KEY": "2026-12-08-Dia", "PAC_NOMBRE": "Paciente Inventado",
                                               "PLAN_FIRMA_KINE": "APF", "EVAL_T_MRC": "48"}, CTX, ahora=AHORA.replace(hour=22))
    assert r["ok"], r


# --- El celular ------------------------------------------------------------------------------------------------------------

def _item(id_, hora, **x):
    return {"id": id_, "tipo": "EVENTO", "evento": "EVALUACION", "cama": 5, "horaToma": hora, "pid": PID,
            "datos": {"escala": "PIM", "total": "-30"}, **x}


def _lote(*items):
    r = kaptus_lote.entregar(list(items), ahora=AHORA)
    assert r["ok"], r
    return r["recibidos"], [(x["id"], x["motivo"]) for x in r["rechazados"]]


@con_base
def test_evaluacion_del_celular(db):
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    assert _lote(_item("ev-inventado-01", "2026-12-04 20:59"), _item("ev-inventado-02", "2026-12-04 21:30")) \
        == (["ev-inventado-02"], [("ev-inventado-01", "ANTES_DEL_INGRESO")])
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"FECHA_INGRESO": "2026-12-04", "TS_INGRESO": "2026-12-04 15:00"})
    assert _lote(_item("ev-inventado-01", "2026-12-04 20:59")) == (["ev-inventado-01"], [])   # corregido el ingreso, entra


@con_base
@pytest.mark.parametrize("relleno", (False, True))
def test_control_y_evento_con_estadia_apagado_entran_como_hoy(db, relleno):
    """Por defecto (decisión de Diego del 8-dic): solo la evaluación tiene piso."""
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    control = {"id": "ctl-inventado-01", "tipo": "CONTROL", "cama": 5, "horaToma": "2026-12-02 10:00", "pid": PID,
               "datos": {"KAP_FC": 90}, "relleno": relleno}
    pve = _item("ev-inventado-01", "2026-12-02 10:00", evento="PVE", datos={}, relleno=relleno)
    corr = _item("ev-inventado-03", "2026-12-08 10:00", evento="CORRECCION",
                 datos={"corrige": "ev-inventado-01", "en": "2026-12-02 11:00"}, relleno=relleno)
    assert _lote(control, pve, _item("ev-inventado-02", "2026-12-02 10:00", relleno=relleno), corr) \
        == (["ctl-inventado-01", "ev-inventado-01", "ev-inventado-03"], [("ev-inventado-02", "ANTES_DEL_INGRESO")])
    assert repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-inventado-01")["HORA"] == "2026-12-02 11:00"


@con_base
@pytest.mark.parametrize("relleno", (False, True))
def test_control_y_evento_con_estadia_encendido_desde_el_turno_de_ingreso(db, settings, relleno):
    settings.MOVIL_CONTROLES_DESDE_INGRESO = True
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()

    def items(n, hora):
        control = {"id": f"ctl-inventado-{n}", "tipo": "CONTROL", "cama": 5, "horaToma": hora, "pid": PID,
                   "datos": {"KAP_FC": 90}, "relleno": relleno}
        return [control, _item(f"ev-inventado-{n}", hora, evento="PVE", datos={}, relleno=relleno)]

    antes = _hojas()
    recibidos, rechazados = _lote(*items("01", "2026-12-04 20:59"))
    assert recibidos == [] and {m for _, m in rechazados} == {"ANTES_DEL_INGRESO"} and len(rechazados) == 2
    assert _hojas() == antes
    assert len(_lote(*items("02", "2026-12-04 21:00"))[0]) == 2   # antes de las 02:00, pero en su turno
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"TS_INGRESO": "", "FECHA_INGRESO": ""})
    assert len(_lote(*items("01", "2026-12-04 20:59"))[0]) == 2   # reenviado: el rechazo no lo dejó marcado


@con_base
def test_anular_lo_mal_fechado_sigue_pasando(db):
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "ev-inventado-09", "ID_CAMA": "5", "PATIENT_ID": PID, "CODIGO": "PVE",
                                     "HORA": "2026-12-02 10:00", "ESTADO": "vigente", "DATOS_JSON": "{}"})
    assert _lote(_item("ev-inventado-10", "2026-12-02 10:05", evento="ANULACION", datos={"anula": "ev-inventado-09"}))[1] == []
    assert repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-inventado-09")["ESTADO"] == "anulado"


# --- La limpieza ------------------------------------------------------------------------------------------------------------

@con_base
def test_limpiar_espejo(db):
    _cama(ULT_FSS="22", ULT_FSS_FECHA="2026-12-06", **DE_OTRO)
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "6", "OCUPADA": False, **DE_OTRO})

    def correr(*a):
        salida = StringIO()
        call_command("rce_limpiar_espejo", *a, stdout=salida)
        return salida.getvalue()

    antes = _hojas()
    texto = correr()
    assert "Cama 5: ULT_PIM, ULT_PIM_FECHA, ULT_PIM_FIRMA, TS_DATOS_VA" in texto and "Cama 6" not in texto
    assert not any(x in texto for x in ("-40", "2026-11-20", PID, "Inventado"))
    assert _hojas() == antes and repo.leer("AUDIT_LOG") == []
    assert "Vaciado en 1 cama(s)" in correr("--escribir")
    assert (_fila()["ULT_PIM"], _fila()["ULT_FSS"]) == ("", "22")
    linea, = repo.leer("AUDIT_LOG")
    assert (linea["ACCION"], linea["ID_ENTIDAD"], linea["PATIENT_ID"]) == ("LIMPIAR_ESPEJO", "5", PID)
    assert "-40" not in linea["RESUMEN"]
    assert "Nada fuera" in correr()


# --- Casos de la revisión del Apps Script ---------------------------------------------------------------------------------

@con_base
def test_hora_de_ingreso_de_anoche_escrita_de_madrugada(db):
    _cama(FECHA_INGRESO="2026-12-08", TS_INGRESO="2026-12-08 02:00")
    r = evolucion_escritura.guardar_evolucion({"ID_CAMA": "5", "TURNO_KEY": "2026-12-07-Noche", "PAC_NOMBRE": "Paciente Inventado",
                                               "PLAN_FIRMA_KINE": "APF", "PAC_HORA_INGRESO": "23:00", "EVAL_T_MRC": "48"},
                                              CTX, ahora=AHORA.replace(hour=2, minute=30))
    assert r["ok"], r
    assert (_fila()["TS_INGRESO"], _fila()["FECHA_INGRESO"], str(_fila()["ULT_MRC"])) == ("2026-12-07 23:00", "2026-12-07", "48")


@con_base
def test_un_ingreso_futuro_no_es_piso(db):
    _cama(FECHA_INGRESO="2026-12-08", TS_INGRESO="2026-12-08 23:00", ULT_MRC="44", ULT_MRC_FECHA="2026-12-07")
    assert camas.obtener_cama("5", ahora=AHORA)["data"]["ULT_MRC"] == "44"
    assert _medir(fecha="2026-12-08", turno="Dia")["ok"]


@con_base
def test_corregir_el_ingreso_rehace_el_espejo(db, monkeypatch):
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "COO"})
    _cama()
    assert _medir(fecha="2026-12-06", turno="Dia")["ok"]
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"FECHA_INGRESO": "2026-12-08", "TS_INGRESO": "2026-12-08 09:00"})
    assert _evolucion("2026-12-08-Dia")["ok"] and _fila()["ULT_PIM"] == ""
    assert coordinacion.corregir({"patientId": PID, "cambios": {"FECHA_INGRESO": "2026-12-05"}}, AHORA)["ok"]
    assert (_fila()["ULT_PIM"], _fila()["ULT_PIM_FECHA"], _fila()["ULT_PIM_FIRMA"]) == ("-30", "2026-12-06", "APF")


@con_base
def test_sin_fecha_solo_con_respaldo_propio(db):
    _cama(ULT_DINAMO="31", ULT_COOP="Cooperador", ULT_PS="8")

    def ve():
        c = camas.obtener_cama("5", ahora=AHORA)["data"]
        assert c["ULT_DINAMO"] == camas.obtener_todas_las_camas(ahora=AHORA)["data"][0]["ULT_DINAMO"]
        return c["ULT_DINAMO"], c["ULT_COOP"], c["ULT_PS"]

    assert ve() == ("", "", "")
    ajena = {"ID_EVOLUCION": "evo-ajena", "ID_CAMA": "5", "PATIENT_ID": "pid-otro-inventado", "FECHA": "2026-12-06", "TURNO": "Dia",
             "TURNO_KEY": "2026-12-06-Dia", "SED_COOPERACION": "Cooperador", "VENT_PS": "8"}
    repo.insertar("EVOLUCIONES", ajena)
    assert ve() == ("", "", "")
    repo.insertar("EVOLUCIONES", {**ajena, "ID_EVOLUCION": "evo-propia", "PATIENT_ID": PID})
    assert ve() == ("", "Cooperador", "8")
    assert _medir(escala="DINAMO", total="18")["ok"] and ve()[0] == "18"


@con_base
def test_el_turno_de_la_evolucion_de_ingreso_fija_el_piso(db):
    """Turno Día escrito a las 21:15 con esa hora de ingreso."""
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": False})
    tarde = AHORA.replace(hour=21, minute=15)
    assert evolucion_escritura.guardar_evolucion(
        {"ID_CAMA": "5", "TURNO_KEY": "2026-12-08-Dia", "ES_INGRESO": True, "PAC_NOMBRE": "Paciente Inventado",
         "PAC_RUT": "11111111-1", "PLAN_FIRMA_KINE": "APF", "PAC_FECHA_INGRESO": "2026-12-08", "PAC_HORA_INGRESO": "21:15",
         "EVAL_T_MRC": "48"}, CTX, ahora=tarde)["ok"]
    r = evaluaciones.eval_registrar({"idCama": "5", "escala": "FSS", "total": "20", "fecha": "2026-12-08", "turno": "Dia"}, CTX,
                                    ahora=tarde)
    assert r["ok"], r
    assert not evaluaciones.eval_registrar({"idCama": "5", "escala": "FSS", "total": "20", "fecha": "2026-12-07",
                                            "turno": "Dia"}, CTX, ahora=tarde)["ok"]


@con_base
def test_correccion_o_anulacion_que_llega_antes_que_su_evento(db):
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()

    def marca(id_, cod, **datos):
        return _item(id_, "2026-12-08 10:00", evento=cod, datos=datos)

    # mal fechada y corregida mientras esperaba: entra con la última hora
    _lote(marca("ev-inventado-11", "CORRECCION", corrige="ev-inventado-01", en="2026-12-06 09:00"))
    assert _lote(_item("ev-inventado-01", "2026-12-03 10:00"))[1] == []
    assert repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-inventado-01")["HORA"] == "2026-12-06 09:00"
    # bien fechada, pero su corrección la deja antes del ingreso: no entra
    _lote(marca("ev-inventado-12", "CORRECCION", corrige="ev-inventado-02", en="2026-12-03 10:00"))
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "ev-inventado-13", "ID_CAMA": "5", "PATIENT_ID": PID, "CODIGO": "CORRECCION",
                                     "ESTADO": "anulado", "DATOS_JSON": json.dumps({"corrige": "ev-inventado-02",
                                                                                   "en": "2026-12-03 10:00"})})
    assert _lote(_item("ev-inventado-02", "2026-12-06 10:00"))[1] == [("ev-inventado-02", "ANTES_DEL_INGRESO")]
    # anulada mientras esperaba: queda anulada y la cama no cambia
    _lote(marca("ev-inventado-14", "ANULACION", anula="ev-inventado-03"), marca("ev-inventado-15", "ANULACION", anula="ev-inventado-04"))
    antes = _fila()
    assert _lote(_item("ev-inventado-03", "2026-12-06 11:00"),
                 _item("ev-inventado-04", "2026-12-06 11:00", evento="METAS", datos={"fase": "Destete inventado"}))[1] == []
    assert _fila() == antes
    assert repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-inventado-03")["ESTADO"] == "anulado"


# --- Revisión independiente: igualar con la versión final del Apps Script (A4) ---------------------------------------------

def _coordinacion(monkeypatch):
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "COO"})

    def corregir(fecha, hora="", ahora=AHORA):
        return coordinacion.corregir({"patientId": PID, "cambios": {"FECHA_INGRESO": fecha}, "horas": {"FECHA_INGRESO": hora}}, ahora)
    return corregir


@con_base
def test_coordinacion_corrige_solo_la_hora(db, monkeypatch):
    corregir = _coordinacion(monkeypatch)
    _cama(FECHA_INGRESO="2026-12-07", TS_INGRESO="2026-12-07 21:15")
    assert not _medir(fecha="2026-12-07", turno="Dia")["ok"]
    r = corregir("2026-12-07", "16:00")
    assert r["ok"] and r["data"]["corregidos"] == 1
    assert (_fila()["FECHA_INGRESO"], _fila()["TS_INGRESO"]) == ("2026-12-07", "2026-12-07 16:00")
    marca, = coordinacion.correcciones(_fila())
    assert (marca["a"], marca["n"], marca["f"]) == ("2026-12-07 21:15", "2026-12-07 16:00", "COO")
    assert "21:15" in repo.leer("AUDIT_LOG")[-1]["RESUMEN"] and "16:00" in repo.leer("AUDIT_LOG")[-1]["RESUMEN"]
    assert _medir(fecha="2026-12-07", turno="Dia")["ok"]
    assert corregir("2026-12-07", "16:00")["data"]["sinCambios"] and corregir("2026-12-07")["data"]["sinCambios"]
    assert corregir("2026-12-07", "22:00")["data"]["fueraDeRango"] == 1


@con_base
def test_coordinacion_no_deja_el_ingreso_en_el_futuro(db, monkeypatch):
    corregir = _coordinacion(monkeypatch)
    _cama()
    antes = _hojas()
    for fecha, hora in (("2026-12-08", "23:30"), ("2026-12-10", "02:00")):
        r = corregir(fecha, hora)
        assert not r["ok"] and "futuro" in r["error"]
    assert _hojas() == antes


@con_base
def test_coordinacion_avisa_tambien_de_las_del_celular(db, monkeypatch):
    corregir = _coordinacion(monkeypatch)
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    _lote(_item("ev-inventado-01", "2026-12-06 10:00"))
    assert corregir("2026-12-07", "10:00")["data"]["fueraDeRango"] == 1


@con_base
def test_coordinacion_fija_el_ingreso_y_la_evolucion_de_ingreso_ya_no_manda(db, monkeypatch):
    corregir = _coordinacion(monkeypatch)
    _cama(FECHA_INGRESO="2026-12-07", TS_INGRESO="2026-12-07 21:15")
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "evo-ing", "ID_CAMA": "5", "PATIENT_ID": PID, "FECHA": "2026-12-07",
                                  "TURNO": "Dia", "TURNO_KEY": "2026-12-07-Dia", "ES_INGRESO": True})
    assert _medir(fecha="2026-12-07", turno="Dia")["ok"]
    assert corregir("2026-12-07", "21:30")["data"]["fueraDeRango"] == 1
    assert not _medir(fecha="2026-12-07", turno="Dia")["ok"]


@con_base
@pytest.mark.parametrize("cuando, hora", (({"hour": 11}, "14:00"), ({"hour": 2}, "05:00"), ({"hour": 11}, "23:00")))
def test_una_hora_futura_se_rechaza_sin_escribir(db, cuando, hora):
    _cama(FECHA_INGRESO="2026-12-08", TS_INGRESO="2026-12-08 01:00")
    antes = _hojas()
    r = evolucion_escritura.guardar_evolucion(
        {"ID_CAMA": "5", "TURNO_KEY": "2026-12-07-Noche", "PAC_NOMBRE": "Paciente Inventado", "PLAN_FIRMA_KINE": "APF",
         "PAC_HORA_INGRESO": hora}, CTX, ahora=AHORA.replace(**cuando))
    assert not r["ok"] and "futuro" in r["error"] and "No se guardó nada" in r["error"]
    assert _hojas() == antes


@con_base
def test_un_ingreso_futuro_ya_guardado_no_frena_y_de_madrugada_se_endereza(db):
    _cama(FECHA_INGRESO="2026-12-08", TS_INGRESO="2026-12-08 23:00")
    assert _evolucion("2026-12-08-Dia", PAC_HORA_INGRESO="23:00", EVAL_T_MRC="48")["ok"]
    assert _fila()["TS_INGRESO"] == "2026-12-08 23:00"   # de día no se adivina
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"ULTIMO_TURNO_KEY": ""})
    r = evolucion_escritura.guardar_evolucion(
        {"ID_CAMA": "5", "TURNO_KEY": "2026-12-07-Noche", "PAC_NOMBRE": "Paciente Inventado", "PLAN_FIRMA_KINE": "APF"}, CTX,
        ahora=AHORA.replace(hour=3))
    assert r["ok"] and "07-12-2026 a las 23:00" in r["data"]["avisoIngreso"]
    assert (_fila()["FECHA_INGRESO"], _fila()["TS_INGRESO"]) == ("2026-12-07", "2026-12-07 23:00")


NUEVO = {"ID_CAMA": "5", "ES_INGRESO": True, "PAC_NOMBRE": "Paciente Inventado", "PAC_RUT": "11111111-1", "PLAN_FIRMA_KINE": "APF"}


@con_base
def test_ingreso_de_anoche_escrito_con_la_fecha_de_hoy(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": False})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "6", "OCUPADA": False})
    madrugada = AHORA.replace(hour=2, minute=30)
    r = evolucion_escritura.guardar_evolucion({**NUEVO, "TURNO_KEY": "2026-12-07-Noche", "PAC_FECHA_INGRESO": "2026-12-08",
                                               "PAC_HORA_INGRESO": "23:00", "EVAL_T_MRC": "48"}, CTX, ahora=madrugada)
    assert r["ok"] and "07-12-2026 a las 23:00" in r["data"]["avisoIngreso"]
    assert (_fila()["FECHA_INGRESO"], _fila()["TS_INGRESO"]) == ("2026-12-07", "2026-12-07 23:00")
    r = camas.ingresar_paciente({"idCama": "6", "nombre": "Otra Inventada", "codHospital": "CP-INV-6", "firmaKine": "APF",
                                 "fechaIngreso": "2026-12-08", "horaIngreso": "23:00"}, CTX, ahora=madrugada)
    assert r["ok"], r
    c = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", "6")
    assert (c["FECHA_INGRESO"], c["TS_INGRESO"]) == ("2026-12-07", "2026-12-07 23:00")


@con_base
def test_ingreso_sin_fecha_y_con_hora_futura_se_rechaza(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": False})
    antes = _hojas()
    r = evolucion_escritura.guardar_evolucion({**NUEVO, "TURNO_KEY": "2026-12-08-Dia", "PAC_HORA_INGRESO": "14:00"}, CTX, ahora=AHORA)
    assert not r["ok"] and "futuro" in r["error"]
    assert _hojas() == antes


@con_base
def test_evolucion_de_ingreso_de_la_noche_escrita_en_la_manana(db):
    """Noche del 7 escrita a las 09:20 del 8 con la hora sugerida: lo medido en ese turno entra y se ve."""
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": False})
    ahora = AHORA.replace(hour=9, minute=20)
    r = evolucion_escritura.guardar_evolucion({**NUEVO, "TURNO_KEY": "2026-12-07-Noche", "PAC_FECHA_INGRESO": "2026-12-08",
                                               "PAC_HORA_INGRESO": "09:20", "EVAL_T_MRC": "48"}, CTX, ahora=ahora)
    assert r["ok"], r
    assert str(camas.obtener_cama("5", ahora=ahora)["data"]["ULT_MRC"]) == "48"
    assert _medir(escala="FSS", total="20", fecha="2026-12-07", turno="Noche")["ok"]
    assert not _medir(escala="FSS", total="20", fecha="2026-12-07", turno="Dia")["ok"]


@con_base
def test_cama_sin_hora_con_una_medicion_previa_no_frena_el_turno(db):
    _cama(FECHA_INGRESO="2026-12-08", TS_INGRESO="")
    assert _medir(fecha="2026-12-08", turno="Dia")["ok"]
    r = evolucion_escritura.guardar_evolucion({"ID_CAMA": "5", "TURNO_KEY": "2026-12-08-Noche", "PAC_NOMBRE": "Paciente Inventado",
                                               "PLAN_FIRMA_KINE": "APF"}, CTX, ahora=AHORA.replace(hour=22))
    assert r["ok"], r
    assert camas.obtener_cama("5", ahora=AHORA.replace(hour=22))["data"]["ULT_PIM"] == "-30"


@con_base
def test_rehacer_el_espejo_no_retrocede_y_trae_cooperacion_y_ps(db, monkeypatch):
    corregir = _coordinacion(monkeypatch)
    _cama(ULT_PIM="-50", ULT_PIM_FECHA="2026-12-07", ULT_PIM_FIRMA="APF")   # propia, sin fila en EVALUACIONES (dato antiguo)
    base = {"ID_CAMA": "5", "PATIENT_ID": PID, "ESCALA": "PIM", "TOTAL": "-30", "TURNO": "Dia", "ANULADA": False}
    repo.insertar("EVALUACIONES", {**base, "ID_EVAL": "e1", "FECHA": "2026-12-06"})
    for n, (fecha, coop) in enumerate((("2026-12-05", "No cooperador"), ("2026-12-06", "Cooperador"))):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"evo-{n}", "ID_CAMA": "5", "PATIENT_ID": PID, "FECHA": fecha, "TURNO": "Dia",
                                      "TURNO_KEY": fecha + "-Dia", "SED_COOPERACION": coop, "VENT_PS": str(8 + n)})
    assert corregir("2026-12-04", "10:00")["ok"]
    f = _fila()
    assert (f["ULT_PIM"], f["ULT_PIM_FECHA"], f["ULT_COOP"], str(f["ULT_PS"])) == ("-50", "2026-12-07", "Cooperador", "9")


@con_base
def test_la_via_aerea_del_turno_dia_del_anterior_no_viaja(db):
    """TS_DATOS_VA lleva hora: el día del ingreso de madrugada se distingue por turno."""
    _cama(TS_DATOS_VA="2026-12-04 10:00")
    assert camas.obtener_cama("5", ahora=AHORA)["data"]["TS_DATOS_VA"] == ""
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"TS_DATOS_VA": "2026-12-04 22:00"})
    assert camas.obtener_cama("5", ahora=AHORA)["data"]["TS_DATOS_VA"] == "2026-12-04 22:00"


@con_base
def test_evaluacion_anulada_en_espera_entra_anulada(db):
    """Aunque siga antes del ingreso: queda como anulada y deja de esperar; nada se muestra."""
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    _lote(_item("ev-inventado-20", "2026-12-08 10:00", evento="ANULACION", datos={"anula": "ev-inventado-01"}))
    assert _lote(_item("ev-inventado-01", "2026-12-03 10:00"))[1] == []
    assert repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-inventado-01")["ESTADO"] == "anulado"


@con_base
def test_las_consultas_no_crecen_con_las_camas(db, django_assert_max_num_queries):
    for n in range(1, 13):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(n), "OCUPADA": True, "PATIENT_ID": f"pid-inv-{n}", "FECHA_INGRESO": "2026-12-05",
                                       "TS_INGRESO": "2026-12-05 02:00", "ULT_DINAMO": "12", "ULT_COOP": "Cooperador", **DE_OTRO})
    from rce.logica import rango
    filas = camas.leer_todos("CAMAS_ESTADO")
    with django_assert_max_num_queries(6, using="rce"):
        assert all(c["ULT_PIM"] == c["ULT_DINAMO"] == "" for c in rango.espejos_vigentes(filas, AHORA))


# --- Última revisión del PR #139 -------------------------------------------------------------------------------------------

def _turno(turno_key, ahora=AHORA, **datos):
    """Una evolución sin soporte, a la hora que se diga."""
    return evolucion_escritura.guardar_evolucion({"ID_CAMA": "5", "TURNO_KEY": turno_key, "PAC_NOMBRE": "Paciente Inventado",
                                                  "PLAN_FIRMA_KINE": "APF", **datos}, CTX, ahora=ahora)


@con_base
@pytest.mark.parametrize("hora", ("", "10:00"))
def test_cama_sin_ingreso_y_con_mediciones_previas_no_frena_el_turno(db, hora):
    """Sin fecha de ingreso no hay piso: no se rechaza, ni se inventa un ingreso que deje afuera lo propio."""
    _cama(FECHA_INGRESO="", TS_INGRESO="")
    assert _medir(fecha="2026-12-03", turno="Dia")["ok"]
    x = {"PAC_HORA_INGRESO": hora} if hora else {}
    for turno_key, ahora in (("2026-12-08-Dia", AHORA), ("2026-12-08-Dia", AHORA), ("2026-12-08-Noche", AHORA.replace(hour=22))):
        r = _turno(turno_key, ahora, EVAL_T_MRC="48", VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", DIA_ESTADIA="99", **x)
        assert r["ok"], r
        assert "Coordinación" in r["data"]["avisoIngreso"]
        assert (_fila()["FECHA_INGRESO"], _fila()["TS_INGRESO"]) == ("", "")
    ve = camas.obtener_cama("5", ahora=AHORA)["data"]
    assert (ve["ULT_PIM"], ve["ULT_MRC"]) == ("-30", "48")
    assert all(e["DIAS_VM"] not in ("", None) for e in repo.leer("EVOLUCIONES"))   # los contadores no dependen del ingreso
    assert all(e.get("DIA_ESTADIA") in ("", None) for e in repo.leer("EVOLUCIONES"))   # no se sabe: no vale el del formulario


@con_base
def test_coordinacion_borra_el_ingreso_y_el_turno_se_guarda(db, monkeypatch):
    _cama()
    assert _medir(fecha="2026-12-05", turno="Dia")["ok"]
    assert _coordinacion(monkeypatch)("")["ok"]
    assert _turno("2026-12-08-Dia")["ok"]
    assert camas.obtener_cama("5", ahora=AHORA)["data"]["ULT_PIM"] == "-30"


@con_base
def test_cama_sin_ingreso_ni_mediciones_previas_se_ancla_al_turno(db):
    _cama(FECHA_INGRESO="", TS_INGRESO="")
    r = _turno("2026-12-08-Dia")
    assert r["ok"] and r["data"]["avisoIngreso"] == "" and _fila()["FECHA_INGRESO"] == "2026-12-08"


@con_base
def test_un_turno_pasado_se_juzga_con_el_ingreso_guardado(db):
    """La hora del formulario no se guarda al corregir un turno pasado: ni abre ni cierra el rango."""
    _cama(TS_INGRESO="2026-12-05 10:00", ULTIMO_TURNO_KEY="2026-12-07-Dia")
    antes = _hojas()
    for x in ({}, {"PAC_HORA_INGRESO": "02:00"}):
        r = _turno("2026-12-04-Noche", EVAL_T_MRC="48", **x)
        assert not r["ok"] and "anterior al ingreso" in r["error"] and _hojas() == antes
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"TS_INGRESO": "2026-12-05 02:00"})
    assert _medir(fecha="2026-12-04", turno="Noche")["ok"]
    r = _turno("2026-12-06-Dia", PAC_HORA_INGRESO="15:00", EVAL_T_MRC="48")
    assert r["ok"], r
    assert _fila()["TS_INGRESO"] == "2026-12-05 02:00"


@con_base
def test_rehacer_el_espejo_no_toma_una_medicion_futura(db, monkeypatch):
    _cama()
    assert _medir(fecha="2026-12-07", turno="Dia", total="-35")["ok"]
    repo.insertar("EVALUACIONES", {"ID_EVAL": "fut", "PATIENT_ID": PID, "ID_CAMA": "5", "ESCALA": "PIM", "TOTAL": "-99",
                                   "FECHA": "2027-12-06", "TURNO": "Dia", "ANULADA": False})
    assert _coordinacion(monkeypatch)("2026-12-04", "10:00")["ok"]
    assert (_fila()["ULT_PIM"], _fila()["ULT_PIM_FECHA"]) == ("-35", "2026-12-07")


@con_base
def test_hora_de_ingreso_ilegible_no_rompe_el_guardado(db):
    _cama(TS_INGRESO="x")
    for x in ({}, {"PAC_HORA_INGRESO": "10:00"}):
        r = _turno("2026-12-08-Dia", **x)
        assert r["ok"], r


@con_base
def test_control_anulado_no_se_salta_el_ingreso(db, settings):
    """Con la diferencia 45 encendida: una anulación que apunta a un control no lo deja entrar vigente."""
    settings.MOVIL_CONTROLES_DESDE_INGRESO = True
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    _cama()
    _lote(_item("ev-inventado-30", "2026-12-08 10:00", evento="ANULACION", datos={"anula": "ctl-inventado-1"}))
    control = {"id": "ctl-inventado-1", "tipo": "CONTROL", "cama": 5, "pid": PID, "horaToma": "2026-12-01 10:00", "datos": {"fc": 80}}
    assert _lote(control) == ([], [("ctl-inventado-1", "ANTES_DEL_INGRESO")])
    assert repo.leer("KAPTUS_CONTROLES") == []


# --- Lo que adoptó Django de la 7.32 de Diego (Manuel, 15-dic-2026; paridad 2e/05_revision y 2h/02_entrega) ------------

@con_base
@pytest.mark.parametrize("escala", ESCALAS)
def test_techo_ninguna_evaluacion_de_un_turno_posterior_a_hoy(db, escala):
    """Sigue ingresado: el techo es la Noche de hoy (AHORA es el 8 a las 11:00). La Noche de hoy todavía no empieza y vale;
    el Día de mañana no. Antes Django dejaba pasar mañana con el margen de `timeline.fecha_invalida`."""
    _cama()
    antes = _hojas()
    r = _medir(escala=escala, total=ESCALAS[escala], fecha="2026-12-09", turno="Dia")
    assert not r["ok"] and "posterior al día de hoy" in r["error"] and "No se guardó nada" in r["error"]
    r = _medir(escala=escala, total=ESCALAS[escala], fecha="2026-12-09")
    assert not r["ok"] and "posterior al día de hoy" in r["error"]
    assert _hojas() == antes
    assert _medir(escala=escala, total=ESCALAS[escala], fecha="2026-12-08", turno="Noche")["ok"]


@con_base
def test_techo_la_noche_en_curso_despues_de_medianoche(db):
    """Pasada la medianoche, la Noche en curso lleva la fecha del día en que empezó (ayer): no la frena el techo."""
    _cama()
    madrugada = datetime(2026, 12, 9, 2, 30, tzinfo=ZoneInfo("America/Santiago"))
    r = evaluaciones.eval_registrar({"idCama": "5", "escala": "MRC", "total": "48", "fecha": "2026-12-08", "turno": "Noche"},
                                    CTX, ahora=madrugada)
    assert r["ok"]
    assert [(e["FECHA"], e["TURNO"]) for e in repo.leer("EVALUACIONES")] == [("2026-12-08", "Noche")]


@con_base
@pytest.mark.parametrize("escala", ("MRC", "FSS", "DINAMO"))
def test_techo_en_la_evolucion(db, escala):
    """A las 23:00 del 8 la evolución acepta el turno siguiente (Día del 9), pero sus evaluaciones son de mañana: se
    rechaza entera, como en Diego 7.32. A las 09:30 del 9 la misma evolución entra."""
    _cama()
    antes = _hojas()
    datos = {"ID_CAMA": "5", "TURNO_KEY": "2026-12-09-Dia", "PAC_NOMBRE": "Paciente Inventado", "VENT_VIA_AEREA": "TOT",
             "VENT_SOPORTE": "VM", "PLAN_FIRMA_KINE": "APF", COLUMNA[escala]: ESCALAS[escala]}
    noche = datetime(2026, 12, 8, 23, 0, tzinfo=ZoneInfo("America/Santiago"))
    r = evolucion_escritura.guardar_evolucion(datos, CTX, ahora=noche)
    assert not r["ok"] and "posterior al día de hoy" in r["error"]
    assert _hojas() == antes
    dia = datetime(2026, 12, 9, 9, 30, tzinfo=ZoneInfo("America/Santiago"))
    assert evolucion_escritura.guardar_evolucion(datos, CTX, ahora=dia)["ok"]


@con_base
def test_techo_un_egresado_sigue_con_su_egreso(db):
    from rce.logica import rango
    ep = {"FECHA_INGRESO": "2026-11-01", "FECHA_EGRESO": "2026-11-10"}
    assert rango.fuera(ep, "2026-11-11", "Dia", AHORA) == "despues"
    assert rango.fuera(ep, "2026-11-10", "Noche", AHORA) == ""
    assert "posterior al egreso" in rango.motivo_fuera(ep, "La medición", "2026-11-11", "Dia", "despues")
    assert rango.fuera({"FECHA_INGRESO": "2026-11-01"}, "2026-12-09", "Dia", AHORA) == "despues"
    assert rango.fuera({"FECHA_INGRESO": "2026-11-01"}, "2026-12-09", "Dia", None) == ""   # sin hora no se juzga
    assert rango.fuera({}, "2026-12-09", "Dia", AHORA) == "despues"   # sin ingreso no hay piso, pero sí techo (Diego)


@con_base
def test_techo_el_espejo_de_manana_no_se_muestra(db):
    _cama(ULT_MRC="50", ULT_MRC_FECHA="2026-12-09", ULT_MRC_FIRMA="APF")
    c = camas.obtener_cama("5", ahora=AHORA)["data"]
    assert (c["ULT_MRC"], c["ULT_MRC_FECHA"]) == ("", "")


@con_base
@pytest.mark.parametrize("turno_key, se_ve", (("", False), ("basura", False), ("2026-12-09-Dia", False),
                                              ("2026-12-08-Noche", True), ("2026-11-01-Dia", True)))
def test_sin_fecha_de_ingreso_cooperacion_y_ps_segun_el_ultimo_turno(db, turno_key, se_ve):
    """Sin fecha de ingreso no hay piso: ULT_COOP y ULT_PS valen solo si la cama tiene ULTIMO_TURNO_KEY y no es de un turno
    posterior a hoy (Diego 7.32, `_espejoFueraDeRango_`). La dinamometría sin fecha de ingreso no cambia."""
    _cama(FECHA_INGRESO="", TS_INGRESO="", ULT_COOP="no cooperador", ULT_PS="10", ULT_DINAMO="31",
          ULTIMO_TURNO_KEY=turno_key)
    antes = _hojas()
    una = camas.obtener_cama("5", ahora=AHORA)["data"]
    todas = camas.obtener_todas_las_camas(ahora=AHORA)["data"][0]
    esperado = ("no cooperador", "10") if se_ve else ("", "")
    for c in (una, todas):
        assert (c["ULT_COOP"], c["ULT_PS"]) == esperado
        assert c["ULT_DINAMO"] == "31"
    ficha = entrega.obtener_entrega_turno(["5"], "2026-12-08", "Dia", ahora=AHORA)["data"]["fichas"][0]
    assert ficha["cooperacion"] == esperado[0]
    assert _hojas() == antes   # leer no escribe


@con_base
def test_con_fecha_de_ingreso_manda_el_respaldo_por_evolucion(db):
    """Con fecha de ingreso, ULTIMO_TURNO_KEY no basta ni hace falta: sigue el respaldo por evolución propia."""
    _cama(ULT_COOP="Cooperador", ULT_PS="8", ULTIMO_TURNO_KEY="2026-12-07-Dia")
    c = camas.obtener_cama("5", ahora=AHORA)["data"]
    assert (c["ULT_COOP"], c["ULT_PS"]) == ("", "")
