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
    assert r["ok"] and "fueraDeRango" not in r["data"]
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
def test_control_y_evento_con_estadia_desde_el_turno_de_ingreso(db, relleno):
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
