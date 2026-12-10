"""Las guardias de Diego de la entrega de turno (build/checks, commit 499358a), parte de servidor, como pruebas de
`rce.logica.entrega`: entrega_no_ajena.js, entrega_datos.js (parte 1), entrega_ancha.js (parte 1), disp_fecha.js
(parte 1) y la sección 5 de dispositivos_reglas.js. Las partes de cliente (index.html, Playwright) no se portan.
Datos inventados."""
from datetime import date, timedelta

from rce.logica import config, entrega, repo
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_camas import AHORA


def _sembrar(camas=(), evos=(), procs=(), vents=()):
    for c in camas:
        repo.insertar("CAMAS_ESTADO", c)
    for e in evos:
        repo.insertar("EVOLUCIONES", e)
    for p in procs:
        repo.insertar("PROCEDIMIENTOS", p)
    for v in vents:
        repo.insertar("VENTILADORES", v)


def _fichas(ids, fecha, turno):
    r = entrega.obtener_entrega_turno(ids, fecha, turno, ahora=AHORA)
    assert r["ok"], r
    return {f["idCama"]: f for f in r["data"]["fichas"]}


@con_base
def test_entrega_no_ajena():
    """entrega_no_ajena.js: la ficha de una cama que rotó no habla por el paciente anterior."""
    _sembrar(camas=[
        {"ID_CAMA": "5", "OCUPADA": "TRUE", "PATIENT_ID": "pNUEVO", "NOMBRE": "Ocupante Inventado", "EDAD": 40,
         "FECHA_INGRESO": "2026-08-06", "VIA_AEREA": "TOT", "SOPORTE": "VM"},
        {"ID_CAMA": "7", "OCUPADA": "TRUE", "PATIENT_ID": "pSOLO", "NOMBRE": "Estable Inventado", "EDAD": 55,
         "FECHA_INGRESO": "2026-08-01", "VIA_AEREA": "TOT", "SOPORTE": "VM"},
    ], evos=[
        {"ID_CAMA": "5", "PATIENT_ID": "pNUEVO", "TURNO_KEY": "2026-08-06-Noche", "FECHA": "2026-08-06",
         "SED_TIPO": "Sin sedación", "VENT_MODO": "PSV", "PLAN_FIRMA_KINE": "Klgo. Del Nuevo"},
        {"ID_CAMA": "5", "PATIENT_ID": "pVIEJO", "TURNO_KEY": "2026-08-06-Noche", "FECHA": "2026-08-06",
         "SED_TIPO": "Escalón 3", "VENT_MODO": "ACVC", "PLAN_FIRMA_KINE": "Klgo. Del Viejo"},
        {"ID_CAMA": "7", "PATIENT_ID": "pSOLO", "TURNO_KEY": "2026-08-06-Noche", "FECHA": "2026-08-06",
         "SED_TIPO": "Escalón 2", "VENT_MODO": "ACVC", "PLAN_FIRMA_KINE": "Klga. Estable"},
    ], procs=[
        {"ID_CAMA": "5", "PATIENT_ID": "pVIEJO", "NOMBRE_PROC": "CULTIVO ASPIRADO TRAQUEAL", "FECHA": "2026-08-05"},
        {"ID_CAMA": "7", "PATIENT_ID": "pSOLO", "NOMBRE_PROC": "CULTIVO ASPIRADO TRAQUEAL", "FECHA": "2026-08-05"},
    ])
    f = _fichas(["5", "7"], "2026-08-06", "Noche")
    assert (f["5"]["modo"], f["5"]["sedTipo"], f["5"]["firma"]) == ("PSV", "Sin sedación", "Klgo. Del Nuevo")
    assert "Del Viejo" not in str(f["5"]) and f["5"]["ultimoCultivo"] is None
    assert (f["7"]["modo"], f["7"]["sedTipo"], f["7"]["firma"]) == ("ACVC", "Escalón 2", "Klga. Estable")
    assert "ASPIRADO" in f["7"]["ultimoCultivo"]["nombre"] and f["7"]["tieneEvo"]


@con_base
def test_entrega_datos():
    """entrega_datos.js, parte 1: hito motor, suspensión de sedación y BNM, GCS, PIC/PPC, mecánica, tubo, fases."""
    _sembrar(camas=[{"ID_CAMA": "4", "OCUPADA": "TRUE", "PATIENT_ID": "p4", "NOMBRE": "Ejemplo Inventado", "EDAD": 62,
                     "FECHA_INGRESO": "2026-08-01", "VIA_AEREA": "TOT", "TOT_NUMERO": "8.0", "TOT_CM_LABIO": "22",
                     "SOPORTE": "VM", "FECHA_INICIO_SOPORTE": "2026-08-01"}],
             evos=[
                 {"ID_CAMA": "4", "PATIENT_ID": "p4", "TURNO_KEY": "2026-08-01-Dia", "FECHA": "2026-08-01",
                  "KTM_REALIZADA": "TRUE", "KTM_NIVEL_KTR": "2", "SED_TIPO": "Escalón 3", "SED_BNM": "TRUE"},
                 {"ID_CAMA": "4", "PATIENT_ID": "p4", "TURNO_KEY": "2026-08-02-Dia", "FECHA": "2026-08-02",
                  "KTM_REALIZADA": "TRUE", "KTM_NIVEL_KTR": "3", "SED_TIPO": "Escalón 2"},
                 {"ID_CAMA": "4", "PATIENT_ID": "p4", "TURNO_KEY": "2026-08-03-Dia", "FECHA": "2026-08-03",
                  "KTM_REALIZADA": "TRUE", "KTM_NIVEL_KTR": "2", "SED_TIPO": "Sin sedación",
                  "FASE_JSON": "[\"Weaning\"]", "SED_GCS_TOT": "8T", "SED_GCS_O": 2, "SED_GCS_V": "1T",
                  "SED_GCS_M": 5, "HEMO_PIC": 14, "HEMO_PPC": 68, "VENT_VIA_AEREA": "TOT", "VENT_TOT_NUM": "8.0",
                  "VENT_TOT_CM": "22", "VENT_SOPORTE": "VM", "VENT_MODO": "ACVC", "VENT_FIO2": 45, "VENT_PEEP": 8,
                  "VENT_VT": 420, "VENT_FR": 18, "VENT_SPO2": 96, "VENT_PMAX": 24, "VENT_PPL": 19, "CALC_DP": "11",
                  "CALC_CESR": "38", "VENT_PAFI": 213, "DIAS_VM": 2, "DIA_ESTADIA": 2,
                  "PLAN_FIRMA_KINE": "Klga. Ejemplo"},
             ])
    f = _fichas(["4"], "2026-08-03", "Dia")["4"]
    assert f["hitoMotor"] == {"nivel": "SBC", "fecha": "02-08", "ims": ""}
    assert (f["sedSusp"], f["bnmSusp"]) == ("03-08", "02-08")
    assert f"{f['gcs']}|{f['gcsOVM']}" == "8T|O2·V1T·M5" and (f["pic"], f["ppc"]) == (14, 68)
    assert f["mec"] == "Pmax 24 · Ppl 19 · DP 11 · Cest 38 · PaFi 213" and "Pmax" not in f["params"]
    assert (f["totN"], f["totCm"]) == ("8.0", "22") and f["fases"] == ["Weaning"]
    repo.insertar("EVOLUCIONES", {"ID_CAMA": "4", "PATIENT_ID": "p4", "TURNO_KEY": "2026-08-05-Dia",
                                  "FECHA": "2026-08-05", "KTM_REALIZADA": "TRUE", "KTM_NIVEL_KTR": "3",
                                  "SED_TIPO": "Sin sedación"})
    f = _fichas(["4"], "2026-08-05", "Dia")["4"]
    assert f["hitoMotor"]["fecha"] == "05-08" and f["sedSusp"] == "03-08"
    repo.insertar("EVOLUCIONES", {"ID_CAMA": "4", "PATIENT_ID": "p4", "TURNO_KEY": "2026-08-06-Dia",
                                  "FECHA": "2026-08-06", "KTM_REALIZADA": "TRUE", "KTM_NIVEL_KTR": "3",
                                  "EVAL_IMS": "4", "SED_TIPO": "Escalón 1"})
    f = _fichas(["4"], "2026-08-06", "Dia")["4"]
    assert (f["hitoMotor"]["nivel"], f["hitoMotor"]["ims"], f["sedSusp"]) == ("bípedo", "4", "")


@con_base
def test_entrega_ancha_ficha_heredada():
    """entrega_ancha.js, parte 1: la cama sin evolución del turno trae la del anterior y lo avisa."""
    _sembrar(camas=[
        {"ID_CAMA": "4", "OCUPADA": "TRUE", "PATIENT_ID": "p4", "NOMBRE": "Cuatro Inventado", "SOPORTE": "VM",
         "FECHA_INGRESO": "2026-07-25"},
        {"ID_CAMA": "11", "OCUPADA": "TRUE", "PATIENT_ID": "p11", "NOMBRE": "Once Inventado", "SOPORTE": "CNAF",
         "FECHA_INGRESO": "2026-08-02"},
    ], evos=[
        {"ID_CAMA": "4", "PATIENT_ID": "p4", "TURNO_KEY": "2026-08-03-Dia", "FECHA": "2026-08-03", "SED_SAS": 3,
         "SED_TIPO": "Propofol", "HEMO_DVA": "dosis bajas", "VENT_SOPORTE": "VM", "VENT_MODO": "ACVC", "DIAS_VM": 9,
         "DIA_ESTADIA": 9, "PLAN_PLANES": "Plan de hoy", "PLAN_FIRMA_KINE": "Klga. Hoy", "RESP_SECR_QTY": "abundantes"},
        {"ID_CAMA": "11", "PATIENT_ID": "p11", "TURNO_KEY": "2026-08-02-Noche", "FECHA": "2026-08-02", "SED_SAS": 4,
         "SED_TIPO": "Sin sedación", "SED_COOPERACION": "Cooperador", "VENT_SOPORTE": "CNAF", "DIA_ESTADIA": 1,
         "PLAN_PLANES": "Continuar CNAF", "PLAN_FIRMA_KINE": "Klga. Anoche", "RESP_SECR_QTY": "escasas"},
    ])
    f = _fichas(["4", "11"], "2026-08-03", "Dia")
    assert f["4"]["heredadoDe"] == "" and f["4"]["sas"] == 3
    f11 = f["11"]
    assert (f11["sas"], f11["plan"], f11["firma"], f11["secr"]) == (4, "Continuar CNAF", "Klga. Anoche", "escasas")
    assert f11["heredadoDe"] == "2026-08-02-Noche" and f11["tieneEvo"] is False
    assert "Sin evolución de este turno" in f11["alertas"]


@con_base
def test_disp_fecha():
    """disp_fecha.js, parte 1: el HME etiquetado avisa «cambiar» la noche de la víspera y entre cambios pasan 2 días."""
    _sembrar(camas=[{"ID_CAMA": "1", "OCUPADA": "TRUE", "PATIENT_ID": "p1", "NOMBRE": "Prueba Inventada",
                     "SOPORTE": "VM", "VIA_AEREA": "TOT", "FECHA_INGRESO": "2026-07-31",
                     "DISP_HME_FECHA": "2026-08-01", "DISP_HEPA_FECHA": "2026-08-01", "DISP_TC_FECHA": "2026-08-01"}],
             vents=[{"ID_VM": "vm-1", "NOMBRE": "Vela 9", "ACTIVO": "TRUE", "UBIC_TIPO": "CAMA", "UBIC_DETALLE": "1",
                     "CATEGORIA": "VM"}])

    def disp(fecha, turno, n):
        return next(d for d in _fichas(["1"], fecha, turno)["1"]["dispositivos"] if d["n"] == n)

    assert disp("2026-08-01", "Dia", "HME")["dia"] == 1
    assert (disp("2026-08-01", "Noche", "HME")["estado"], disp("2026-08-01", "Noche", "HME")["cambio"]) == ("ok", "03-08")
    hepa = disp("2026-08-01", "Noche", "HEPA")
    assert (hepa["estado"], hepa["cambio"]) == ("ok", "04-08")
    assert disp("2026-08-02", "Noche", "HME")["estado"] == "cambiar"
    assert disp("2026-08-02", "Noche", "HEPA")["estado"] == "ok"
    assert disp("2026-08-03", "Noche", "HME")["estado"] == "vencido"
    assert disp("2026-08-03", "Noche", "HEPA")["estado"] == "cambiar"

    def noche_de_aviso(etiqueta: date) -> date:
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"DISP_HME_FECHA": etiqueta.isoformat()})
        for k in range(6):
            d = etiqueta + timedelta(days=k)
            if disp(d.isoformat(), "Noche", "HME")["estado"] == "cambiar":
                return d
        raise AssertionError("nunca avisó")

    et1 = date(2026, 8, 1)
    et2 = noche_de_aviso(et1) + timedelta(days=1)
    et3 = noche_de_aviso(et2) + timedelta(days=1)
    assert (et2 - et1).days == 2 and (et3 - et2).days == 2


@con_base
def test_dispositivos_por_lo_que_les_da_sentido():
    """dispositivos_reglas.js, sección 5: HEPA fijo del PB fuera; TQT sin VM con HME y T.Care."""
    fechas_disp = {"DISP_HME_FECHA": "2026-08-13", "DISP_HEPA_FECHA": "2026-08-12", "DISP_TC_FECHA": "2026-08-13"}
    _sembrar(camas=[
        {"ID_CAMA": "1", "OCUPADA": "TRUE", "PATIENT_ID": "p1", "NOMBRE": "Con PB", "FECHA_INGRESO": "2026-08-10",
         "SOPORTE": "VM", "VIA_AEREA": "TOT", **fechas_disp},
        {"ID_CAMA": "3", "OCUPADA": "TRUE", "PATIENT_ID": "p3", "NOMBRE": "Con Vela", "FECHA_INGRESO": "2026-08-10",
         "SOPORTE": "VM", "VIA_AEREA": "TOT", **fechas_disp},
        {"ID_CAMA": "5", "OCUPADA": "TRUE", "PATIENT_ID": "p5", "NOMBRE": "TQT decanulando",
         "FECHA_INGRESO": "2026-08-10", "SOPORTE": "Oxigenoterapia/OAF", "MODO": "HME", "VIA_AEREA": "TQT",
         "DISP_HME_FECHA": "2026-08-13", "DISP_TC_FECHA": "2026-08-13"},
    ], vents=[
        {"ID_VM": "vm-1", "NOMBRE": "PB 1", "ACTIVO": True, "UBIC_TIPO": "CAMA", "UBIC_DETALLE": "1"},
        {"ID_VM": "vm-3", "NOMBRE": "Vela 3", "ACTIVO": True, "UBIC_TIPO": "CAMA", "UBIC_DETALLE": "3"},
    ])
    f = _fichas(["1", "3", "5"], "2026-08-14", "Dia")
    nombres = {k: ",".join(sorted(d["n"] for d in v["dispositivos"])) for k, v in f.items()}
    assert nombres == {"1": "HME,T.Care", "3": "HEPA,HME,T.Care", "5": "HME,T.Care"}
    config.escribir("HEPA_FIJO_EQUIPOS", "Vela")
    assert ",".join(sorted(d["n"] for d in _fichas(["3"], "2026-08-14", "Dia")["3"]["dispositivos"])) == "HME,T.Care"
