"""La pestaña «Exámenes» del celular y la escala del celular en la tarjeta del PC. Datos inventados."""
from datetime import datetime, timedelta, timezone

import pytest

from movil import enlace
from movil.pruebas.conftest import AHORA, con_bases
from movil.pruebas.test_revision import ANA, RCE_AHORA, rce  # noqa: F401 — fixture
from movil.pruebas.test_sin_llave import _enrolar, _login, sin_llave  # noqa: F401 — fixture
from rce.logica import camas, rem, repo

PID, OTRO = "pid-examenes-inventado", "pid-ajeno-inventado"


# --- Exámenes --------------------------------------------------------------------------------------------------------

@pytest.fixture
def examenes(rce):  # noqa: F811
    gsa = {"ID_CAMA": "3", "ESTADO": "ok"}
    for fila in ({"ID_GSA": "lab-1", "PATIENT_ID": PID, "FECHA": "2026-06-29", "HORA": "08:15", "PH": "7,35", "K": 4, "HB": 0},
                 {"ID_GSA": "pegado-2", "PATIENT_ID": PID, "FECHA": "2026-06-28", "HORA": "07:00", "PCR": 120.5},
                 {"ID_GSA": "lab-3", "PATIENT_ID": PID, "FECHA": "2026-06-30", "PH": 7.1, "ESTADO": "anulado"},
                 {"ID_GSA": "lab-4", "PATIENT_ID": PID, "FECHA": "2026-06-30", "PH": "sin dato"},
                 {"ID_GSA": "lab-5", "PATIENT_ID": OTRO, "FECHA": "2026-06-30", "PH": 6.9}):   # misma cama, otro paciente
        repo.insertar("GSA_IMPORTADAS", {**gsa, **fila})
    for i, tomada in enumerate((True, False)):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"evo-{i}", "ID_CAMA": "3", "PATIENT_ID": PID,
                                      "TURNO_KEY": "2026-06-30-Dia", "GSA_TOMADA": tomada, "GSA_HORA": "10:30",
                                      "GSA_PH": "7.40", "PAC_NOMBRE": "Paciente Inventado", "PAC_RUT": "11111111-1"})


def _sesion(pedir):
    _enrolar(pedir)
    return _login(pedir)["sesion"]


@con_bases
def test_examenes_del_episodio_en_orden_y_sin_identidad(pedir, dotacion, sin_llave, examenes):  # noqa: F811
    r = pedir({"accion": "examenes", "pid": PID, "sesion": _sesion(pedir)}, token=None)
    assert r == {"ok": True, "tomas": [
        {"fecha": "2026-06-28", "hora": "07:00", "origen": "pegado", "v": {"pcr": 120.5}},
        {"fecha": "2026-06-29", "hora": "08:15", "origen": "lab", "v": {"ph": 7.35, "hb": 0, "k": 4}},
        {"fecha": "2026-06-30", "hora": "10:30", "origen": "evolucion", "v": {"ph": 7.4}}]}


@con_bases
def test_examenes_exige_sesion(pedir, dotacion, sin_llave, examenes):  # noqa: F811
    for sesion in ({}, {"sesion": "f" * 64}):
        assert pedir({"accion": "examenes", "pid": PID, **sesion}, token=None) == {"ok": False, "error": "SESION_INVALIDA"}


@con_bases
def test_examenes_no_existe_con_la_pura_llave(pedir, dotacion, examenes):
    assert pedir({"accion": "examenes", "pid": PID}) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


@con_bases
@pytest.mark.parametrize("pid", [None, "", "3", "x" * 65, "pid con espacio", {"a": 1}, ["pid-examenes-inventado"]])
def test_examenes_sin_un_episodio_valido(pedir, dotacion, sin_llave, examenes, pid):  # noqa: F811
    r = pedir({"accion": "examenes", "pid": pid, "sesion": _sesion(pedir)}, token=None)
    assert r == {"ok": False, "error": "SIN_VINCULO"} or (isinstance(pid, list) and len(r["tomas"]) == 3)   # String(['x']) === 'x'


@con_bases
def test_examenes_con_el_enlace_apagado(pedir, dotacion, sin_llave, examenes):  # noqa: F811
    repo.actualizar("CONFIG", "CLAVE", "KAPTUS_ENLACE_ACTIVO", {"VALOR": "FALSE"})
    assert pedir({"accion": "examenes", "pid": PID, "sesion": _sesion(pedir)}, token=None) == {
        "ok": True, "tomas": [], "estado": "apagado"}


@con_bases
def test_examenes_tope_las_mas_nuevas(rce):  # noqa: F811
    from rce.logica import kaptus_acciones
    for i in range(205):
        repo.insertar("GSA_IMPORTADAS", {"ID_GSA": f"lab-{i}", "PATIENT_ID": PID, "ESTADO": "ok", "K": i,
                                         "FECHA": (datetime(2026, 1, 1) + timedelta(days=i)).date().isoformat()})
    tomas = kaptus_acciones.examenes({"pid": PID}, ahora=AHORA)["tomas"]
    assert len(tomas) == 200 and tomas[0]["v"]["k"] == 5 and tomas[-1]["v"]["k"] == 204


# --- La escala del celular en la tarjeta --------------------------------------------------------------------------------

@pytest.fixture
def cama(rce):  # noqa: F811
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {
        "OCUPADA": True, "PATIENT_ID": PID, "FECHA_INGRESO": "2026-06-20", "TS_INGRESO": "2026-06-20 09:30",
        "ULT_MRC": "30", "ULT_MRC_FECHA": "2026-06-29", "ULT_MRC_FIRMA": "ZZ"})


def _item(id_="ev-escala-0001", **x):
    datos = {"escala": x.pop("escala", "MRC_SS"), "total": x.pop("total", 48)}
    return {"id": id_, "tipo": "EVENTO", "evento": "EVALUACION", "cama": 3, "pid": PID, "horaToma": "2026-07-01 09:50",
            "autor": ANA, "datos": datos, **x}


def _mandar(*items):
    return enlace.reenviar_al_rce(list(items), RCE_AHORA)


def _tarjeta(escala="MRC", id_cama="3"):
    c = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama)
    return str(c[f"ULT_{escala}"]), c[f"ULT_{escala}_FECHA"]


def _todo():
    return camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", "3")


@con_bases
def test_la_escala_llega_a_la_tarjeta_y_no_toca_nada_mas(cama):
    antes = _todo()
    _mandar(_item(), _item("ev-escala-0002", escala="FSS_ICU", total=20))
    assert _tarjeta() == ("48", "2026-07-01") and _tarjeta("FSS") == ("20", "2026-07-01")
    despues = _todo()
    assert despues["ULT_MRC_FIRMA"] != "ZZ"
    assert {k for k in antes if antes[k] != despues[k]} <= {
        f"ULT_{e}{c}" for e in ("MRC", "FSS") for c in ("", "_FECHA", "_FIRMA")}
    assert repo.leer("EVALUACIONES") == []   # el registro es el evento: no se duplica


@con_bases
@pytest.mark.parametrize("cambio", [
    {"total": 61}, {"total": -1}, {"total": ""}, {"total": "sin dato"}, {"total": None}, {"escala": "VISAGE", "total": 3},
    {"escala": None}, {"horaToma": "2026-06-28 10:00"}, {"relleno": True}])
def test_lo_que_no_llega_a_la_tarjeta(cama, cambio):
    antes = _todo()
    _mandar(_item(**cambio))
    assert _todo() == antes
    assert [e["ID_EVENTO"] for e in repo.leer("KAPTUS_EVENTOS")] == ["ev-escala-0001"]   # el registro entra igual


@con_bases
def test_de_otro_episodio_no_llega(cama):
    antes = _todo()
    _mandar(_item(pid=OTRO))
    assert _todo() == antes


@con_bases
def test_un_resto_del_paciente_anterior_no_bloquea(cama):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"ULT_MRC": "12", "ULT_MRC_FECHA": "2026-12-01"})
    _mandar(_item())
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_anulada_o_corregida_antes_de_llegar(cama):
    antes = _todo()
    marca = {"tipo": "EVENTO", "cama": 3, "pid": PID, "horaToma": "2026-07-01 09:55", "autor": ANA}
    _mandar({**marca, "id": "ev-marca-0001", "evento": "ANULACION", "datos": {"anula": "ev-escala-0001"}}, _item())
    assert _todo() == antes
    _mandar({**marca, "id": "ev-marca-0002", "evento": "CORRECCION",
             "datos": {"corrige": "ev-escala-0002", "en": "2026-06-30 10:00"}}, _item("ev-escala-0002"))
    assert _tarjeta() == ("48", "2026-06-30")


@con_bases
def test_el_rem_da_lo_mismo_con_y_sin_el_valor_en_la_tarjeta(cama):
    for clave, valor in (("FUENTE_REM", "CELULAR"), ("FUENTE_REM_DESDE", "2026-06")):
        repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor})

    def informe():
        r = rem.generar_rem(2026, 7, email="x@inventado.test", ahora=datetime(2026, 7, 2, 12, tzinfo=timezone.utc),
                            entregados=[], guardar=False)
        assert r["ok"], r
        return r

    vacio = informe()
    _mandar(_item(), _item("ev-escala-0002", escala="FSS_ICU", total=20))
    con = informe()
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {f"ULT_{e}{c}": "" for e in ("MRC", "FSS") for c in ("", "_FECHA", "_FIRMA")})
    sin = informe()
    assert con == sin
    assert con != vacio   # la evaluación sí se cuenta: sale del evento, no de la tarjeta


# --- Anular, corregir y restaurar (Diego, 17-dic-2026: lo anulado no sigue en la tarjeta) ----------------------------------

def _marca(id_, evento, **datos):
    return {"id": id_, "tipo": "EVENTO", "evento": evento, "cama": 3, "pid": PID, "horaToma": "2026-07-01 09:55",
            "autor": ANA, "datos": datos}


def _del_pc(fecha, total, escala="MRC", **x):
    repo.insertar("EVALUACIONES", {"ID_EVAL": f"eval-{fecha}-{total}", "ID_CAMA": "3", "PATIENT_ID": PID, "ESCALA": escala,
                                   "FECHA": fecha, "TURNO": "Dia", "TIMESTAMP": f"{fecha} 10:00:00", "TOTAL": total,
                                   "FIRMA": "ZZ", **x})


@pytest.fixture
def coord(monkeypatch):
    """Coordinación con la sesión dada por buena: aquí se prueba la tarjeta, no el ingreso."""
    from rce.logica import coordinacion, coordinacion_edicion
    for m in (coordinacion, coordinacion_edicion):
        monkeypatch.setattr(m, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "CO"})

    def hacer(que, id_="ev-escala-0001", **x):
        f = {"corregir": coordinacion.corregir_evento, "restaurar": coordinacion_edicion.restaurar_evento}[que]
        r = f({"idEvento": id_, "motivo": "motivo inventado", **x}, RCE_AHORA, "x@inventado.test")
        assert r["ok"], r
    return hacer


@con_bases
def test_anular_en_el_celular_deja_la_tarjeta_vacia(cama):
    _mandar(_item(), _item("ev-escala-0002", escala="FSS_ICU", total=20))
    _mandar(_marca("ev-marca-0001", "ANULACION", anula="ev-escala-0001"))
    assert _tarjeta() == ("", "") and _todo()["ULT_MRC_FIRMA"] == ""
    assert _tarjeta("FSS") == ("20", "2026-07-01")   # la otra escala no se toca


@con_bases
def test_anular_vuelve_a_la_anterior_del_pc_o_del_celular(cama):
    _del_pc("2026-06-29", 30)
    _del_pc("2026-06-30", 55, ANULADA=True)
    _del_pc("2026-06-10", 11)                       # antes del ingreso: de otra hospitalización
    _mandar(_item("ev-escala-0000", total=36, horaToma="2026-06-30 10:00"), _item())
    _mandar(_marca("ev-marca-0001", "ANULACION", anula="ev-escala-0001"))
    assert _tarjeta() == ("36", "2026-06-30")
    _mandar(_marca("ev-marca-0002", "ANULACION", anula="ev-escala-0000"))
    assert _tarjeta() == ("30", "2026-06-29") and _todo()["ULT_MRC_FIRMA"] == "ZZ"


@con_bases
def test_anular_una_que_no_esta_en_la_tarjeta_no_la_cambia(cama):
    _mandar(_item("ev-escala-0000", total=36, horaToma="2026-06-30 10:00"), _item())
    antes = _todo()
    _mandar(_marca("ev-marca-0001", "ANULACION", anula="ev-escala-0000"))
    assert _todo() == antes


@con_bases
def test_si_el_paciente_se_traslado_se_limpia_su_cama_nueva(cama):
    _mandar(_item())
    valores = {k: v for k, v in _todo().items() if k != "ID_CAMA" and (k.startswith("ULT_MRC") or k in (
        "OCUPADA", "PATIENT_ID", "FECHA_INGRESO", "TS_INGRESO"))}
    repo.upsert("CAMAS_ESTADO", "ID_CAMA", {"ID_CAMA": "5", **valores})
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"PATIENT_ID": OTRO})   # la 3 la ocupa otro, con el mismo valor y fecha
    from rce.logica import kaptus_lote
    fila = camas.buscar_completa("KAPTUS_EVENTOS", "ID_EVENTO", "ev-escala-0001")
    repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-escala-0001", {"ESTADO": "anulado"})
    kaptus_lote.refrescar_escalas(PID, ahora=RCE_AHORA, antes=fila)
    assert _tarjeta(id_cama="5") == ("", "") and _tarjeta(id_cama="3") == ("48", "2026-07-01")


@con_bases
def test_coordinacion_anula_y_restaura(cama, coord):
    _del_pc("2026-06-29", 30)
    _mandar(_item())
    coord("corregir", anular=True)
    assert _tarjeta() == ("30", "2026-06-29")
    coord("restaurar")
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_restaurar_una_vieja_no_pisa_la_nueva(cama, coord):
    _mandar(_item("ev-escala-0000", total=36, horaToma="2026-06-30 10:00"), _item())
    coord("corregir", "ev-escala-0000", anular=True)
    coord("restaurar", "ev-escala-0000")
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_corregir_la_hora_mueve_la_fecha_y_despues_se_puede_anular(cama, coord):
    _mandar(_item())
    coord("corregir", fecha="2026-06-30", hora="10:00")
    assert _tarjeta() == ("48", "2026-06-30")
    _mandar(_marca("ev-marca-0001", "CORRECCION", corrige="ev-escala-0001", en="2026-06-28 11:00"))
    assert _tarjeta() == ("48", "2026-06-28")
    coord("corregir", anular=True)
    assert _tarjeta() == ("", "")


@con_bases
def test_corregida_en_google_y_anulada_aqui(cama, coord):
    """Google no movía la fecha de la tarjeta al corregir: lo migrado puede venir así y también se limpia."""
    _mandar(_item())
    coord("corregir", fecha="2026-06-30", hora="10:00")
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"ULT_MRC_FECHA": "2026-07-01"})
    coord("corregir", anular=True)
    assert _tarjeta() == ("", "")


@con_bases
def test_anular_otro_evento_o_la_pimax_no_toca_la_tarjeta(cama, coord):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"ULT_PIM": "-30", "ULT_PIM_FECHA": "2026-06-30"})
    _mandar(_item(escala="FUERZA_RESPIRATORIA", total=30))
    antes = _todo()
    assert antes["ULT_PIM_FECHA"] == "2026-06-30"   # por ahora la Pimáx queda solo en las evaluaciones (Diego)
    assert len(repo.leer("KAPTUS_EVENTOS")) == 1
    coord("corregir", anular=True)
    assert _todo() == antes


# --- Una sola regla: la última medición vigente, del celular o del PC (revisión independiente del 17-dic-2026) -----------

CTX = {"firma": "APF", "email": "ana.prueba@inventado.test"}


def _evolucion(turno_key, ahora=RCE_AHORA, **datos):
    from rce.logica import evolucion_escritura
    r = evolucion_escritura.guardar_evolucion(
        {"ID_CAMA": "3", "TURNO_KEY": turno_key, "PAC_NOMBRE": "Paciente Inventado", "VENT_VIA_AEREA": "TOT",
         "VENT_SOPORTE": "VM", "PLAN_FIRMA_KINE": "APF", **datos}, CTX, ahora=ahora)
    assert r["ok"], r
    return r["data"]


@con_bases
def test_el_cero_es_un_puntaje(cama, coord):
    _mandar(_item("ev-escala-0000", total=0, horaToma="2026-06-30 10:00"), _item("ev-escala-0002", escala="FSS_ICU", total=0))
    assert _tarjeta() == ("0", "2026-06-30") and _tarjeta("FSS") == ("0", "2026-07-01")
    _mandar(_item())
    coord("corregir", anular=True)
    assert _tarjeta() == ("0", "2026-06-30")          # no se salta el 0
    coord("corregir", "ev-escala-0000", anular=True)
    assert _tarjeta() == ("", "")


@con_bases
@pytest.mark.parametrize("primero,despues", [
    (("2026-07-01 09:40", 50), ("2026-07-01 09:10", 36)),      # la atrasada es del mismo turno
    (("2026-06-30 22:00", 50), ("2026-06-30 10:00", 36)),      # del Día, y ya estaba la Noche
    (("2026-07-01 02:00", 50), ("2026-06-30 22:00", 36)),      # misma Noche, después de medianoche
])
def test_una_atrasada_no_pisa_a_la_nueva(cama, primero, despues):
    a, b = (_item(f"ev-escala-000{i}", total=t, horaToma=h) for i, (h, t) in enumerate((primero, despues)))
    _mandar(a)
    _mandar(b)
    assert _tarjeta()[0] == "50"
    _mandar(_marca("ev-marca-0001", "ANULACION", anula="ev-escala-0000"))
    assert _tarjeta()[0] == "36"


@con_bases
def test_la_de_madrugada_del_pc_va_antes_que_las_del_dia(cama, coord):
    _del_pc("2026-07-01", 33, TURNO="Noche", TIMESTAMP="2026-07-01 02:00:00", ORIGEN="tarjeta")
    _mandar(_item("ev-escala-0000", total=44, horaToma="2026-07-01 09:10"), _item())
    coord("corregir", anular=True)
    assert _tarjeta()[0] == "44"
    coord("corregir", "ev-escala-0000", anular=True)
    assert _tarjeta() == ("33", "2026-07-01")


@con_bases
def test_una_vieja_del_pc_no_pisa_la_nueva_del_celular(cama):
    from rce.logica import evaluaciones
    _mandar(_item())
    r = evaluaciones.eval_registrar({"idCama": "3", "escala": "MRC", "total": "22", "fecha": "2026-06-29"}, CTX, ahora=RCE_AHORA)
    assert r["ok"] and _tarjeta() == ("48", "2026-07-01")
    r = evaluaciones.eval_registrar({"idCama": "3", "escala": "MRC", "total": "52"}, CTX, ahora=RCE_AHORA)
    assert r["ok"] and _tarjeta() == ("52", "2026-07-01")   # medida después, en el PC: manda


@con_bases
def test_guardar_una_evolucion_vieja_no_pisa_la_nueva_del_celular(cama):
    _evolucion("2026-06-30-Dia", EVAL_T_MRC="20")
    assert _tarjeta() == ("20", "2026-06-30")
    _mandar(_item())
    _evolucion("2026-06-30-Dia", EVAL_T_MRC="20")
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_volver_a_guardar_la_evolucion_no_revive_la_anulada(cama, coord):
    _mandar(_item())
    assert _evolucion("2026-07-01-Dia", EVAL_T_MRC="48")["avisoIngreso"] == ""
    assert _tarjeta() == ("48", "2026-07-01") and repo.leer("EVALUACIONES") == []
    coord("corregir", anular=True)
    assert _tarjeta() == ("", "")
    aviso = _evolucion("2026-07-01-Dia", EVAL_T_MRC="48")["avisoIngreso"]
    assert "MRC-ss 48 (se anuló)" in aviso
    assert _tarjeta() == ("", "") and repo.leer("EVALUACIONES") == []
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="40")             # otro valor sí es una medición nueva
    assert _tarjeta() == ("40", "2026-07-01") and len(repo.leer("EVALUACIONES")) == 1


@con_bases
def test_medirla_de_nuevo_desde_la_tarjeta_con_el_mismo_valor_si_vale(cama, coord):
    from rce.logica import evaluaciones
    _mandar(_item())
    coord("corregir", anular=True)
    assert evaluaciones.eval_registrar({"idCama": "3", "escala": "MRC", "total": "48"}, CTX, ahora=RCE_AHORA)["ok"]
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_corregida_de_dia_no_se_duplica_al_guardar_la_evolucion(cama, coord):
    _mandar(_item())
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="48")
    coord("corregir", fecha="2026-06-30", hora="10:00")
    assert "MRC-ss 48 (se cambió a otra fecha)" in _evolucion("2026-07-01-Dia", EVAL_T_MRC="48")["avisoIngreso"]
    assert _tarjeta() == ("48", "2026-06-30") and repo.leer("EVALUACIONES") == []


@con_bases
def test_deshacer_un_egreso_no_trae_la_anulada(cama, coord):
    from rce.logica import pacientes
    _evolucion("2026-07-01-Dia")
    _mandar(_item())
    r = camas.dar_alta_paciente({"idCama": "3", "patientId": PID, "firmaKine": "APF"}, CTX, ahora=RCE_AHORA)
    assert r["ok"], r
    coord("corregir", anular=True)
    d = pacientes.desegresar_paciente({"idArchivo": r["data"]["idArchivo"], "idCama": "3", "patientId": PID,
                                       "motivo": "egreso por error"}, CTX, ahora=RCE_AHORA)
    assert d["ok"], d
    assert _todo()["PATIENT_ID"] == PID and _tarjeta() == ("", "")


@con_bases
def test_fuera_de_la_hospitalizacion_no_vuelve(cama, coord):
    """Lo único que queda es de antes del ingreso: la tarjeta queda vacía."""
    _del_pc("2026-06-10", 11)
    _mandar(_item())
    coord("corregir", anular=True)
    assert _tarjeta() == ("", "")


@con_bases
def test_un_valor_de_origen_desconocido_no_se_borra(cama, coord):
    _mandar(_item())
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"ULT_MRC": "41"})   # misma fecha, otro valor: no es la del celular
    coord("corregir", anular=True)
    assert _tarjeta() == ("41", "2026-07-01")


@con_bases
def test_correccion_a_una_fecha_que_no_existe(cama):
    _mandar(_item("ev-escala-0000", total=36, horaToma="2026-06-30 10:00"), _item())
    _mandar(_marca("ev-marca-0001", "CORRECCION", corrige="ev-escala-0001", en="2026-99-99 10:00"))
    assert _tarjeta() == ("36", "2026-06-30")


@con_bases
def test_gas_de_madrugada_con_su_dia(rce):  # noqa: F811
    from rce.logica import kaptus_acciones
    for i, hora in enumerate(("02:00", "22:00")):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"evo-n{i}", "ID_CAMA": "3", "PATIENT_ID": PID, "GSA_TOMADA": True,
                                      "TURNO_KEY": "2026-06-30-Noche", "GSA_HORA": hora, "GSA_PH": "7.4"})
    r = kaptus_acciones.examenes({"pid": PID}, ahora=AHORA)
    assert [(t["fecha"], t["hora"]) for t in r["tomas"]] == [("2026-06-30", "22:00"), ("2026-07-01", "02:00")]


@con_bases
@pytest.mark.parametrize("vieja,nueva", [("2026-07-01 09:10", "2026-07-01 09:40"), ("2026-06-30 10:00", "2026-06-30 22:00"),
                                         ("2026-06-30 22:00", "2026-07-01 02:00")])
def test_la_mas_nueva_gana_tambien_si_se_guardo_despues(cama, vieja, nueva):
    """El mismo día, en el orden normal: no basta con quedarse con la primera fila."""
    _mandar(_item("ev-escala-0000", total=36, horaToma=vieja))
    _mandar(_item(total=50, horaToma=nueva))
    assert _tarjeta()[0] == "50"


# --- Segunda revisión independiente (17-dic-2026) --------------------------------------------------------------------

def _anular_desde_la_evolucion(turno_key):
    from rce.logica import evolucion_escritura
    r = evolucion_escritura.anular_evento({"idCama": "3", "turnoKey": turno_key, "tipo": "pve_ext", "patientId": PID,
                                           "motivo": "motivo inventado"}, CTX, ahora=RCE_AHORA)
    assert r["ok"], r


@con_bases
def test_anular_un_evento_de_la_evolucion_no_revive_la_anulada(cama, coord):
    _mandar(_item())
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="48")
    coord("corregir", anular=True)
    _anular_desde_la_evolucion("2026-07-01-Dia")
    assert _tarjeta() == ("", "")


@con_bases
def test_anular_un_evento_de_una_evolucion_vieja_no_pisa_la_nueva(cama):
    _evolucion("2026-06-30-Dia", EVAL_T_MRC="20")
    _mandar(_item())
    _anular_desde_la_evolucion("2026-06-30-Dia")
    assert _tarjeta() == ("48", "2026-07-01")


@con_bases
def test_sin_mediciones_del_celular_la_regla_no_toca_nada(cama):
    """Ni con una del PC más nueva que la tarjeta, ni con otra escala medida en el celular."""
    from rce.logica import kaptus_lote
    _del_pc("2026-07-01", 55)
    antes = _todo()
    kaptus_lote.refrescar_escalas(PID, ahora=RCE_AHORA)
    assert _todo() == antes
    _mandar(_item(escala="FSS_ICU", total=20))
    assert _tarjeta() == ("30", "2026-06-29") and _tarjeta("FSS") == ("20", "2026-07-01")


@con_bases
def test_corregir_el_ingreso_tambien_mira_las_del_celular(cama, coord, monkeypatch):
    from rce.logica import coordinacion
    _mandar(_item("ev-escala-0000", total=36, horaToma="2026-06-30 10:00"))
    r = coordinacion.corregir({"tipo": "activo", "idCama": "3", "patientId": PID, "motivo": "motivo inventado",
                               "cambios": {"FECHA_INGRESO": "2026-07-01"},
                               "horas": {"FECHA_INGRESO": "08:00"}}, RCE_AHORA, "x@inventado.test")
    assert r["ok"], r
    assert _tarjeta() == ("", "")   # esa medición quedó antes del ingreso


@con_bases
def test_solo_se_retira_el_mismo_valor_de_la_misma_escala_y_del_mismo_dia(cama, coord):
    from rce.logica.evolucion_efectos import _retirada_del_celular as retirada
    _mandar(_item())
    coord("corregir", anular=True)
    assert retirada(PID, "MRC", "48", "2026-07-01") == "anulada"
    for escala, total, fecha in (("FSS", "48", "2026-07-01"), ("PIM", "48", "2026-07-01"), ("MRC", "47", "2026-07-01"),
                                 ("MRC", "48", "2026-06-30")):
        assert retirada(PID, escala, total, fecha) == ""


@con_bases
def test_un_lote_grande_no_lee_la_configuracion_por_cada_medicion(cama):
    from django.db import connections
    from django.test.utils import CaptureQueriesContext

    from rce.logica.repo import ALIAS
    with CaptureQueriesContext(connections[ALIAS]) as consultas:
        _mandar(*(_item(f"ev-escala-{n:04d}", total=n, horaToma=f"2026-07-01 09:{n:02d}") for n in range(10, 50)))
    assert _tarjeta() == ("49", "2026-07-01")
    assert len(consultas) < 40 * 40


# --- Revisión independiente del 17-dic-2026 ----------------------------------------------------------------------------

@con_bases
def test_dos_con_la_misma_hora_vale_la_que_llego_despues(cama):
    _mandar(_item("ev-escala-0001", datos={"escala": "MRC_SS", "total": 36}))
    _mandar(_item("ev-escala-0002", datos={"escala": "MRC_SS", "total": 48}))
    assert _tarjeta()[0] == "48"
    _mandar(_item("ev-escala-0001", datos={"escala": "MRC_SS", "total": 36}))   # un reintento de la primera no la trae de vuelta
    assert _tarjeta()[0] == "48"


@con_bases
def test_dos_con_la_misma_hora_en_un_solo_envio(cama):
    _mandar(_item("ev-escala-0001", datos={"escala": "MRC_SS", "total": 36}), _item("ev-escala-0002", datos={"escala": "MRC_SS", "total": 48}))
    assert _tarjeta()[0] == "48"


@con_bases
def test_corregir_la_evolucion_al_valor_del_celular_anula_lo_anterior(cama):
    _mandar(_item(datos={"escala": "MRC_SS", "total": 48}))
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="36")
    _evolucion("2026-07-01-Dia", ahora=RCE_AHORA + timedelta(minutes=5), EVAL_T_MRC="48")
    assert _tarjeta()[0] == "48"
    assert [(str(e["TOTAL"]), bool(e["ANULADA"])) for e in repo.leer("EVALUACIONES")] == [("36", True)]
    hitos = [h for h in repo.leer("TIMELINE") if h["TIPO"] == "evaluacion" and '"36"' in str(h["DATOS_JSON"])]
    assert hitos == []


@con_bases
def test_corregir_la_evolucion_a_un_valor_anulado_no_deja_el_que_se_borro(cama):
    _mandar(_item(datos={"escala": "MRC_SS", "total": 48}))
    _mandar(_marca("ev-marca-0001", "ANULACION", anula="ev-escala-0001"))
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="36")
    r = _evolucion("2026-07-01-Dia", ahora=RCE_AHORA + timedelta(minutes=5), EVAL_T_MRC="48")
    assert "en el celular" in str(r) and _tarjeta()[0] == ""


@con_bases
@pytest.mark.parametrize("total", ["48 Nombre Inventado", "48<b>", "４８"])
def test_un_puntaje_con_texto_no_llega_a_la_tarjeta(cama, total):
    _mandar(_item(datos={"escala": "MRC_SS", "total": total}))
    assert _tarjeta()[0] == "30"   # la que ya estaba


@con_bases
@pytest.mark.parametrize("con_celular,valor", [(True, "48"), (False, "48"), (False, "36")])
def test_la_evolucion_del_que_ingresa_no_toca_la_medicion_del_que_se_fue(cama, con_celular, valor):
    """Alta e ingreso en la misma cama y turno: las dos evoluciones llevan el mismo ID_EVOLUCION."""
    from rce.logica import evolucion_escritura
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="36")
    assert camas.dar_alta_paciente({"idCama": "3", "patientId": PID, "firmaKine": "APF"}, CTX, ahora=RCE_AHORA + timedelta(minutes=5))["ok"]
    luego = RCE_AHORA + timedelta(minutes=30)
    r = evolucion_escritura.guardar_evolucion({
        "ID_CAMA": "3", "TURNO_KEY": "2026-07-01-Dia", "ES_INGRESO": True, "PAC_NOMBRE": "Otra Inventada", "PAC_RUT": "11.111.111-1",
        "PAC_EDAD": 50, "PAC_SEXO": "F", "PAC_DIAGNOSTICO": "Inventado", "PAC_FECHA_INGRESO": "2026-07-01", "PAC_HORA_INGRESO": "10:10",
        "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "PLAN_FIRMA_KINE": "APF"}, CTX, ahora=luego)
    assert r["ok"], r
    nuevo = r["data"]["patientId"]
    if con_celular:
        enlace.reenviar_al_rce([_item("ev-nuevo-0001", pid=nuevo, horaToma="2026-07-01 10:35")], luego + timedelta(minutes=10))
    _evolucion("2026-07-01-Dia", ahora=luego + timedelta(minutes=15), EVAL_T_MRC=valor)
    filas = [(e["PATIENT_ID"], str(e["TOTAL"]), bool(e["ANULADA"])) for e in repo.leer("EVALUACIONES")]
    assert (PID, "36", False) in filas
    assert con_celular or (nuevo, valor, False) in filas
    assert _tarjeta()[0] == valor


@con_bases
def test_el_mismo_puntaje_escrito_con_coma_no_anula(cama):
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="48")
    _mandar(_item())
    _evolucion("2026-07-01-Dia", EVAL_T_MRC="48,0")
    assert [bool(e["ANULADA"]) for e in repo.leer("EVALUACIONES")] == [False]
