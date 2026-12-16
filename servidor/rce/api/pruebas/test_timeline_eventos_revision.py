"""Revisión de seguridad del PR #52 (familia 2e): un caso por hallazgo. Todo inventado.

1 (grave) EVAL_REGISTRAR toma el paciente de la cama; la pestaña vieja (P1 tras alta e ingreso de P2) se rechaza.
2 AGREGAR_HITO: cama obligatoria y ocupada, paciente de la cama, autor de la sesión, tipos manuales, fecha.
3 Firma de la sesión en EVAL_REGISTRAR y EPISODIO_ESCALA.
4 anulaId solo del mismo paciente y escala, vigente.
5 Fecha de EVAL_REGISTRAR y AUDIT_LOG con paciente y cama.
6 GET_TIMELINE deja registro de acceso.
7 Menores: regex ASCII y \\Z, anular_anexo vacía la tarjeta, punto de guardado del cache, actualizar sin fila."""
import pytest

from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_timeline_eventos import A, B, _accesos, _hojas, unidad  # noqa: F401 — fixture
from rce.logica import camas, eventos, repo, timeline



def _audit():
    return [(f["ACCION"], f.get("ID_ENTIDAD", ""), f.get("PATIENT_ID", ""), f.get("RESUMEN", "")) for f in repo.leer("AUDIT_LOG")]


def _rechazo(r, texto):
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and texto in r["error"], r


# --- 1. Pestaña vieja ------------------------------------------------------------------------------------------------

@con_bases
def test_pestana_vieja_con_p1_tras_alta_e_ingreso_de_p2_no_pisa_a_p2(pedir, sesion, unidad):
    assert pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "firma": "KU1"}, token=sesion)["ok"]
    assert pedir("DAR_ALTA", {"idCama": "1", "motivoEgreso": "Alta"}, token=sesion)["ok"]
    assert pedir("INGRESAR_PACIENTE", {"idCama": "1", "nombre": "Segunda Paciente Inventada", "firmaKine": "KU1",
                                     "codHospital": "CP-INV-2"}, token=sesion)["ok"]
    p2 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["PATIENT_ID"]
    assert p2 and p2 != A
    assert pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 55, "firma": "KU1"}, token=sesion)["ok"]
    antes = _hojas()
    # La pestaña vieja todavía cree que en la cama 1 está P1 (A) y manda su patientId.
    r = pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 12, "patientId": A, "firma": "KU1",
                                 "origen": "tarjeta"}, token=sesion)
    _rechazo(r, "es de un paciente que ya no está en la cama 1")   # mensaje de Diego 0b22283
    assert _hojas() == antes                                    # nada escrito: ni medición, ni hito, ni espejo
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    assert (cama["PATIENT_ID"], js_t(cama["ULT_MRC"])) == (p2, "55")
    assert [e["TOTAL"] for e in repo.leer("EVALUACIONES") if e["PATIENT_ID"] == A] == ["40"]
    assert _audit()[-1][:3] == ("EVAL_REGISTRAR_RECHAZADO", "1", A)
    # Con el paciente correcto (o sin patientId, como manda la pantalla) sí entra, y al de la cama.
    assert pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 56, "patientId": p2},
                 token=sesion)["ok"]
    assert js_t(repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["ULT_MRC"]) == "56"


def js_t(x):
    return "" if x is None else str(x)


@pytest.mark.parametrize("cama, error", [("4", "no tiene episodio"), ("3", "no tiene episodio"),
                                         ("99", "No existe la cama 99.")])
@con_bases
def test_eval_en_cama_vacia_o_inexistente_no_escribe(pedir, sesion, unidad, cama, error):
    antes = _hojas()
    _rechazo(pedir("EVAL_REGISTRAR", {"idCama": cama, "escala": "MRC", "total": 40, "patientId": A},
                   token=sesion), error)
    assert _hojas() == antes


# --- 2. AGREGAR_HITO -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("datos, error", [
    ({"texto": "sin cama"}, "Falta la cama del hito."),
    ({"idCama": "99", "texto": "x"}, "No existe la cama 99."),
    ({"idCama": "4", "texto": "x"}, "no tiene paciente ingresado"),
    ({"idCama": "3", "texto": "x"}, "no tiene paciente ingresado"),          # ocupada pero sin PATIENT_ID
    ({"idCama": "1", "patientId": B, "texto": "x"}, "ya tiene a otro paciente"),
    ({"idCama": "1", "tipo": "anexo", "texto": "🔧 IMT (anexo)"}, 'tipo "anexo"'),
    ({"idCama": "1", "tipo": "evaluacion", "texto": "x"}, 'tipo "evaluacion"'),
    ({"idCama": "1", "tipo": "via_aerea", "texto": "x"}, 'tipo "via_aerea"'),
    ({"idCama": "1", "texto": "x", "fecha": "2026-12-12"}, "está en el futuro"),
    ({"idCama": "1", "texto": "x", "fecha": "2026-02-30"}, "no existe"),
    ({"idCama": "1", "texto": "x", "fecha": "2026-12-10\n"}, "AAAA-MM-DD"),
    ({"idCama": "1", "texto": "x", "fecha": "２０２６-12-10"}, "AAAA-MM-DD"),     # dígitos de ancho completo
])
@con_bases
def test_agregar_hito_rechaza_sin_escribir(pedir, sesion, unidad, datos, error):
    antes = _hojas()
    _rechazo(pedir("AGREGAR_HITO", datos, token=sesion), error)
    assert _hojas() == antes
    assert _audit()[0][0] == "AGREGAR_HITO_RECHAZADO"


@con_bases
def test_agregar_hito_valido_con_paciente_de_la_cama_y_autor_de_la_sesion(pedir, sesion, unidad):
    r = pedir("AGREGAR_HITO", {"idCama": "1", "tipo": "nota", "texto": "Reunión inventada", "fecha": "2026-12-11",
                               "turno": "Noche", "autor": "OTRA", "autorEmail": "otra@inventado.test"}, token=sesion)
    assert r["ok"] and set(r["data"]) == {"accion", "idHito"}            # la respuesta es la de Diego
    h = repo.buscar("TIMELINE", "ID_HITO", r["data"]["idHito"])
    assert (h["PATIENT_ID"], h["AUTOR"], h["AUTOR_EMAIL"], h["TIPO"], h["FECHA"]) == (
        A, "KU1", KINE, "nota", "2026-12-11")
    assert _audit() == [("AGREGAR_HITO", "1", A, "hito_agregado")]
    assert "_auditoria" not in r


# --- 3. Firma de la sesión ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos", [
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "firma": "KU9"}),
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "FIRMA": "OTRA"}),
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "firma": "FIRMA-DEMASIADO-LARGA"}),
    ("EPISODIO_ESCALA", {"idCama": "1", "escala": "ECF", "valor": 4, "firma": "KU9"}),
])
@con_bases
def test_firma_ajena_es_rechazo(pedir, sesion, unidad, accion, datos):
    antes = _hojas()
    _rechazo(pedir(accion, datos, token=sesion), "tu firma es KU1")
    assert _hojas() == antes


@con_bases
def test_firma_propia_o_vacia_firma_con_la_sesion(pedir, sesion, unidad):
    assert pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "firma": " KU1 "},
                 token=sesion)["data"]["firma"] == "KU1"
    assert pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "FSS", "total": 20}, token=sesion)["data"]["firma"] == "KU1"
    r = pedir("EPISODIO_ESCALA", {"idCama": "2", "escala": "ECF", "valor": 4, "firma": ""}, token=sesion)
    assert r["data"]["firma"] == "KU1"
    assert [(a, c, p) for a, c, p, _ in _audit()] == [
        ("EVAL_REGISTRAR", "1", A), ("EVAL_REGISTRAR", "1", A), ("EPISODIO_ESCALA", "2", B)]


# --- 4. anulaId --------------------------------------------------------------------------------------------------------

@pytest.fixture
def mediciones(unidad):
    base = {"ID_CAMA": "1", "FECHA": "2026-12-08", "TURNO": "Dia", "ITEMS_JSON": "", "FIRMA": "KU1",
            "ORIGEN": "tarjeta", "ID_EVOLUCION": "", "TIMESTAMP": "2026-12-08 10:00:00"}
    repo.insertar("EVALUACIONES", {**base, "ID_EVAL": "ev-a-mrc", "PATIENT_ID": A, "ESCALA": "MRC", "TOTAL": "40",
                                   "ANULADA": False})
    repo.insertar("EVALUACIONES", {**base, "ID_EVAL": "ev-b-mrc", "PATIENT_ID": B, "ID_CAMA": "2", "ESCALA": "MRC",
                                   "TOTAL": "30", "ANULADA": False})
    repo.insertar("EVALUACIONES", {**base, "ID_EVAL": "ev-a-anulada", "PATIENT_ID": A, "ESCALA": "MRC",
                                   "TOTAL": "35", "ANULADA": True})


@pytest.mark.parametrize("anula, escala, error", [
    ("ev-no-existe", "MRC", "no es de este paciente"),
    ("ev-b-mrc", "MRC", "no es de este paciente"),
    ("ev-a-mrc", "FSS", "no es de este paciente"),
    ("ev-a-anulada", "MRC", "ya estaba corregida"),   # Diego 0b22283: un solo mensaje
])
@con_bases
def test_anula_id_que_no_calza_es_rechazo_sin_escribir(pedir, sesion, mediciones, anula, escala, error):
    antes = _hojas()
    _rechazo(pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": escala, "total": 20, "anulaId": anula},
                   token=sesion), error)
    assert _hojas() == antes


@con_bases
def test_anula_id_valido_anula_la_anterior(pedir, sesion, mediciones):
    r = pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 44, "anulaId": "ev-a-mrc",
                                 "fecha": "2026-12-08", "origen": "correccion"}, token=sesion)
    assert r["ok"]
    assert repo.buscar("EVALUACIONES", "ID_EVAL", "ev-a-mrc")["ANULADA"] in (True, "TRUE", "true")
    assert repo.buscar("EVALUACIONES", "ID_EVAL", "ev-b-mrc")["ANULADA"] in (False, "FALSE", "", None)


# --- 5. Fecha de EVAL_REGISTRAR y su AUDIT_LOG -------------------------------------------------------------------------

@pytest.mark.parametrize("fecha, error", [
    ("2026-12-12", "está en el futuro"), ("2027-01-01", "está en el futuro"), ("2026-13-01", "no existe"),
    ("10/12/2026", "AAAA-MM-DD"), ("2026-12-10T00:00", "AAAA-MM-DD"), ("2026-12-1", "AAAA-MM-DD"),
])
@con_bases
def test_fecha_invalida_o_futura_es_rechazo(pedir, sesion, unidad, fecha, error):
    antes = _hojas()
    _rechazo(pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "fecha": fecha}, token=sesion),
             error)
    assert _hojas() == antes


@pytest.mark.parametrize("fecha", ["2026-12-10", "2025-06-01"])
@con_bases
def test_fecha_de_hoy_o_pasada_entra_y_audita_paciente_y_cama(pedir, sesion, unidad, fecha):
    r = pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "fecha": fecha}, token=sesion)
    assert r["ok"] and r["data"]["fecha"] == fecha and "_auditoria" not in r and "_auditoria" not in r["data"]
    assert _audit() == [("EVAL_REGISTRAR", "1", A, "medicion")]


@con_bases
def test_fecha_de_manana_se_rechaza(pedir, sesion, unidad):
    """Techo del rango (Manuel, 15-dic-2026, como Diego 7.32): quien sigue ingresado no tiene evaluaciones de mañana. Antes
    entraba con el día de margen de `timeline.fecha_invalida`, que sigue para las demás fechas."""
    r = pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40, "fecha": "2026-12-11"}, token=sesion)
    assert not r["ok"] and r["codigo"] == "VALIDACION" and "posterior al día de hoy" in r["error"]
    assert not repo.leer("EVALUACIONES")


# --- 6. GET_TIMELINE deja registro de acceso -----------------------------------------------------------------------

@con_bases
def test_get_timeline_registra_los_episodios_entregados(pedir, sesion, unidad):
    repo.insertar("TIMELINE", {"ID_HITO": "hito-viejo", "ID_CAMA": "1", "PATIENT_ID": "pid-inventado-anterior",
                               "TIPO": "nota", "TEXTO": "de un ocupante anterior", "TIMESTAMP": "2026-11-01 10:00:00"})
    repo.insertar("TIMELINE", {"ID_HITO": "hito-sin-pid", "ID_CAMA": "1", "PATIENT_ID": "", "TIPO": "general",
                               "TEXTO": "sin paciente", "TIMESTAMP": "2026-10-01 10:00:00"})
    assert len(pedir("GET_TIMELINE", {"idCama": "1"}, token=sesion)["data"]) == 3
    assert pedir("GET_TIMELINE", {"idCama": "4"}, token=sesion)["data"] == []
    assert _accesos() == [(KINE, "rce:GET_TIMELINE", [A, "pid-inventado-anterior", "sin-pid:hito:1"])]


# --- 7. Menores ----------------------------------------------------------------------------------------------------

def test_regex_de_fechas_solo_ascii_y_sin_salto_final():
    assert eventos._TURNO_KEY.match("2026-12-10-Dia")
    assert not eventos._TURNO_KEY.match("2026-12-10-Dia\n")
    assert not eventos._ISO.match("2026-12-10\n")
    assert not eventos._ISO.match("２０２６-12-10")
    assert not eventos._TS.match("2026-12-10 10:00\n")
    assert timeline.fecha_invalida("٢٠٢٦-12-10", None) == "La fecha debe venir como AAAA-MM-DD."


@con_bases
def test_anular_anexo_vacia_la_tarjeta_aunque_queden_hitos_de_otro_episodio(pedir, sesion, unidad):
    repo.insertar("TIMELINE", {"ID_HITO": "hito-anterior", "ID_CAMA": "1", "PATIENT_ID": "pid-inventado-anterior",
                               "TIPO": "nota", "TEXTO": "del ocupante anterior", "TIMESTAMP": "2026-11-01 10:00:00"})
    camas._sincronizar_timeline_cama("1")
    assert "IMT" in repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["TIMELINE_JSON"]
    assert pedir("ANULAR_ANEXO", {"idProc": "proc-inv-1"}, token=sesion)["ok"]
    assert [h["ID_HITO"] for h in repo.leer("TIMELINE")] == ["hito-anterior"]
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["TIMELINE_JSON"] == "[]"


@con_bases
def test_hito_nunca_responde_ok_sin_escribir(pedir, sesion, unidad, monkeypatch):
    antes = _hojas()

    def falla(hoja, celdas):
        raise RuntimeError("base caída inventada")

    monkeypatch.setattr(repo, "insertar", falla)
    r = pedir("AGREGAR_HITO", {"idCama": "1", "texto": "x"}, token=sesion)
    assert r == {"ok": False, "codigo": "INTERNO", "error": "agregarHito: RuntimeError"}
    monkeypatch.undo()
    assert _hojas() == antes


@con_bases
def test_error_del_cache_de_la_tarjeta_no_deshace_el_hito(pedir, sesion, unidad, monkeypatch):
    real = repo.actualizar

    def falla_cache(hoja, col, valor, cambios):
        if "TIMELINE_JSON" in cambios:
            raise RuntimeError("cache inventado")
        return real(hoja, col, valor, cambios)

    monkeypatch.setattr(repo, "actualizar", falla_cache)
    r = pedir("AGREGAR_HITO", {"idCama": "1", "texto": "Hito que queda"}, token=sesion)
    assert r["ok"]
    assert repo.buscar("TIMELINE", "ID_HITO", r["data"]["idHito"])["TEXTO"] == "Hito que queda"


@pytest.mark.parametrize("accion, datos", [
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40}),
    ("EPISODIO_ESCALA", {"idCama": "1", "escala": "ECF", "valor": 4}),
])
@con_bases
def test_actualizar_que_no_encuentra_la_fila_deshace_todo(pedir, sesion, unidad, monkeypatch, accion, datos):
    antes = _hojas()
    monkeypatch.setattr(repo, "actualizar", lambda *a, **k: False)
    r = pedir(accion, datos, token=sesion)
    assert r["ok"] is False and r["codigo"] == "INTERNO", r
    monkeypatch.undo()
    assert _hojas() == antes
