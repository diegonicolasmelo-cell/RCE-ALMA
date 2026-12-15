"""Segunda revisión de seguridad del PR #52 (familia 2e): un caso por hallazgo. Todo inventado.

G  ANEXAR_EVENTO y ANULAR_ANEXO no escriben sobre una evolución del archivo (paciente egresado), ni con coordToken.
M1 ANEXAR_EVENTO sin paciente (cama libre y sin evolución) se rechaza: no deja hitos con PATIENT_ID vacío.
M2 EVAL_REGISTRAR: si el hito falla, se revierte todo (medición, espejo en la cama) y responde INTERNO.
M3 GET_EVALUACIONES y GET_PROCEDIMIENTOS dejan registro de acceso.
m  Menores: patientId de una pestaña vieja (ANEXAR_EVENTO sin evolución y EPISODIO_ESCALA), firma solo de la sesión,
   reloj de dispositivos con `exigir_escrito`, turnoKey en el futuro y turno de AGREGAR_HITO."""
import pytest

from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_timeline_eventos import A, B, _accesos, unidad  # noqa: F401 — fixture
from rce.logica import camas, coordinacion, eventos, repo

EGRESADO = "pid-inventado-egresado"
COORD = "coord-inventado"
_HOJAS = ("CAMAS_ESTADO", "EVOLUCIONES", "EVOLUCIONES_ARCHIVO", "PROCEDIMIENTOS", "TIMELINE", "EVALUACIONES")


def _hojas():
    return {h: repo.leer(h) for h in _HOJAS}


def _rechazo(r, texto):
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and texto in r["error"], r


@pytest.fixture
def coord(monkeypatch):
    """Un coordToken válido (inventado) sin pasar por la clave: la sesión de coordinación no es lo que se prueba."""
    real = coordinacion.exigir_sesion

    def exigir(token, ahora, persona, permitir_temporal=False):
        if token == COORD:
            return {"ok": True, "firma": "COORD-INV"}
        return real(token, ahora, persona, permitir_temporal)

    monkeypatch.setattr(coordinacion, "exigir_sesion", exigir)
    return COORD


@pytest.fixture
def egresado(unidad):
    """Un paciente egresado ayer de la cama 4 (hoy libre): su evolución está en EVOLUCIONES_ARCHIVO, con un anexo."""
    repo.insertar("EVOLUCIONES_ARCHIVO", {"ID_EVOLUCION": "CAMA_4_2026-12-09-Dia", "ID_CAMA": "4",
                                          "PATIENT_ID": EGRESADO, "TURNO_KEY": "2026-12-09-Dia",
                                          "PROC_JSON": '["IMT"]'})
    repo.insertar("PROCEDIMIENTOS", {"ID_PROC": "proc-egresado", "ID_EVOLUCION": "CAMA_4_2026-12-09-Dia",
                                     "ID_CAMA": "4", "PATIENT_ID": EGRESADO, "FECHA": "2026-12-09", "TURNO": "Dia",
                                     "TIPO_PROC": "anexo", "NOMBRE_PROC": "IMT", "TIMESTAMP": "2026-12-09 10:00:00"})
    repo.insertar("TIMELINE", {"ID_HITO": "hito-egresado", "ID_CAMA": "4", "PATIENT_ID": EGRESADO,
                               "FECHA": "2026-12-09", "TURNO": "Dia", "TIPO": "anexo", "TEXTO": "🔧 IMT (anexo)",
                               "TIMESTAMP": "2026-12-09 10:00:00"})


# --- G. Nada sobre el archivo ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("extra", [
    {"tipo": "procedimiento", "proc": "IMT"},
    {"tipo": "otro", "detalle": "evento inventado"},
    {"tipo": "cultivo", "cultTipo": "Hemocultivo"},
])
@con_bases
def test_anexar_evento_sobre_evolucion_archivada_es_rechazo(pedir, sesion, egresado, coord, extra):
    antes = _hojas()
    r = pedir("ANEXAR_EVENTO", {"idCama": "4", "turnoKey": "2026-12-09-Dia", "patientId": EGRESADO,
                                "coordToken": coord, **extra}, token=sesion)
    _rechazo(r, "archivo")
    assert _hojas() == antes


@con_bases
def test_anular_anexo_de_evolucion_archivada_es_rechazo(pedir, sesion, egresado, coord):
    antes = _hojas()
    _rechazo(pedir("ANULAR_ANEXO", {"idProc": "proc-egresado", "coordToken": coord}, token=sesion), "archivo")
    assert _hojas() == antes


# --- M1. Sin paciente no hay hito ------------------------------------------------------------------------------------

@pytest.mark.parametrize("extra", [{"tipo": "otro", "detalle": "evento inventado"},
                                   {"tipo": "cultivo", "cultTipo": "Hemocultivo"}])
@con_bases
def test_anexar_evento_en_cama_libre_sin_evolucion_es_rechazo(pedir, sesion, unidad, coord, extra):
    antes = _hojas()
    r = pedir("ANEXAR_EVENTO", {"idCama": "4", "turnoKey": "2026-12-09-Noche", "coordToken": coord, **extra},
              token=sesion)
    _rechazo(r, "no tiene paciente")
    assert _hojas() == antes


# --- M2. El hito de EVAL_REGISTRAR no se traga ----------------------------------------------------------------------

@con_bases
def test_eval_registrar_con_hito_fallido_revierte_todo(pedir, sesion, unidad, monkeypatch):
    antes = _hojas()

    def falla(hito, *, ahora):
        raise RuntimeError("timeline caída inventada")

    monkeypatch.setattr(camas, "agregar_hito_sin_sync", falla)
    r = pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "INTERNO", r
    monkeypatch.undo()
    assert _hojas() == antes


# --- M3. Registro de acceso en las lecturas de historia --------------------------------------------------------------

@con_bases
def test_get_evaluaciones_y_get_procedimientos_registran_el_acceso(pedir, sesion, unidad, egresado):
    assert pedir("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40}, token=sesion)["ok"]
    assert len(pedir("GET_EVALUACIONES", {"patientId": A}, token=sesion)["data"]["serie"]) == 1
    assert pedir("GET_EVALUACIONES", {"patientId": "pid-inventado-sin-mediciones"}, token=sesion)["ok"]  # nada entregado
    assert len(pedir("GET_PROCEDIMIENTOS", {"idEvolucion": "CAMA_4_2026-12-09-Dia"}, token=sesion)["data"]) == 1
    repo.insertar("PROCEDIMIENTOS", {"ID_PROC": "proc-sin-pid", "ID_EVOLUCION": "CAMA_3_2026-12-10-Dia",
                                     "ID_CAMA": "3", "PATIENT_ID": "", "TIPO_PROC": "anexo", "NOMBRE_PROC": "IMT"})
    assert pedir("GET_PROCEDIMIENTOS", {"idEvolucion": "CAMA_3_2026-12-10-Dia"}, token=sesion)["ok"]
    assert [a for a in _accesos() if a[1] in ("rce:GET_EVALUACIONES", "rce:GET_PROCEDIMIENTOS")] == [
        (KINE, "rce:GET_EVALUACIONES", [A]),
        (KINE, "rce:GET_PROCEDIMIENTOS", [EGRESADO]),
        (KINE, "rce:GET_PROCEDIMIENTOS", ["sin-pid:proc:3"]),
    ]


# --- m. Menores ------------------------------------------------------------------------------------------------------

@con_bases
def test_anexar_evento_sin_evolucion_con_patient_id_de_otro_es_rechazo(pedir, sesion, unidad):
    antes = _hojas()
    r = pedir("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Noche", "tipo": "otro",
                                "detalle": "evento inventado", "patientId": B}, token=sesion)
    _rechazo(r, "ya tiene a otro paciente")
    assert _hojas() == antes


@con_bases
def test_episodio_escala_con_patient_id_de_otro_es_rechazo(pedir, sesion, unidad):
    antes = _hojas()
    _rechazo(pedir("EPISODIO_ESCALA", {"idCama": "1", "escala": "ECF", "valor": 4, "patientId": B}, token=sesion),
             "ya tiene a otro paciente")
    assert _hojas() == antes
    assert pedir("EPISODIO_ESCALA", {"idCama": "1", "escala": "ECF", "valor": 4, "patientId": A}, token=sesion)["ok"]


@con_bases
def test_anexar_evento_firma_solo_con_la_sesion(unidad):
    r = eventos.anexar_evento_rapido({"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "otro",
                                      "detalle": "evento inventado", "firma": "INTRUSO"},
                                     {"email": "kine@inventado.test", "firma": ""}, ahora=AHORA)
    assert r["ok"], r
    hito = [h for h in repo.leer("TIMELINE") if "evento inventado" in h["TEXTO"]][0]
    assert "INTRUSO" not in hito["TEXTO"] and "INTRUSO" not in str(hito)


@con_bases
def test_reloj_de_dispositivos_que_no_se_escribe_deshace_todo(pedir, sesion, unidad, monkeypatch):
    antes = _hojas()
    monkeypatch.setattr(repo, "actualizar", lambda *a, **k: False)
    r = pedir("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "hme"}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "INTERNO", r
    monkeypatch.undo()
    assert _hojas() == antes


@pytest.mark.parametrize("turno_key, error", [("2026-12-20-Dia", "está en el futuro"),
                                              ("2026-02-30-Dia", "no existe")])
@con_bases
def test_anexar_evento_con_turno_futuro_o_inexistente_es_rechazo(pedir, sesion, unidad, coord, turno_key, error):
    antes = _hojas()
    r = pedir("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": turno_key, "tipo": "otro", "detalle": "x",
                                "coordToken": coord}, token=sesion)
    _rechazo(r, error)
    assert _hojas() == antes


@pytest.mark.parametrize("turno", ["Tarde", "dia", "2026-12-20-Dia"])
@con_bases
def test_agregar_hito_con_turno_desconocido_es_rechazo(pedir, sesion, unidad, turno):
    antes = _hojas()
    _rechazo(pedir("AGREGAR_HITO", {"idCama": "1", "texto": "x", "turno": turno}, token=sesion), "turno")
    assert _hojas() == antes
    assert pedir("AGREGAR_HITO", {"idCama": "1", "texto": "x", "turno": "Noche"}, token=sesion)["ok"]
