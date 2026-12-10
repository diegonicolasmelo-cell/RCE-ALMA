"""Pruebas propias de la familia 2e (línea de tiempo, procedimientos, eventos y escalas) que la paridad no cubre:
registro de accesos, topes y tipos, candado (también la reversión entera ante un error interno), auditoría con el kine
de la sesión, filtro en la base, logs sin datos del paciente y el registro por familias. Todo inventado."""
import logging
from contextlib import contextmanager

import pytest

from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import camas, candado, repo, timeline
from rce.models import RegistroAcceso

A, B = "pid-inventado-a", "pid-inventado-b"
NOMBRE_A = "Paciente Inventada Uno"


@pytest.fixture
def unidad(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": A, "NOMBRE": NOMBRE_A,
                                   "VIA_AEREA": "TOT", "DISP_TC_FECHA": "2026-12-06"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "2", "OCUPADA": True, "PATIENT_ID": B, "NOMBRE": "",
                                   "VIA_AEREA": "TQT", "DISP_TC_FECHA": "2026-12-06"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "NOMBRE": "Sin Pid Inventado",
                                   "VIA_AEREA": "TOT", "DISP_TC_FECHA": "2026-12-06"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "4", "OCUPADA": False})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-10-Dia", "ID_CAMA": "1", "PATIENT_ID": A,
                                  "TURNO_KEY": "2026-12-10-Dia", "PAC_NOMBRE": NOMBRE_A, "PROC_JSON": "[]"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_2_2026-12-10-Dia", "ID_CAMA": "2", "PATIENT_ID": B,
                                  "TURNO_KEY": "2026-12-10-Dia"})
    repo.insertar("PROCEDIMIENTOS", {"ID_PROC": "proc-inv-1", "ID_EVOLUCION": "CAMA_1_2026-12-10-Dia", "ID_CAMA": "1",
                                     "PATIENT_ID": A, "FECHA": "2026-12-10", "TURNO": "Dia", "TIPO_PROC": "anexo",
                                     "NOMBRE_PROC": "IMT", "TIMESTAMP": "2026-12-10 10:00:00"})
    repo.insertar("TIMELINE", {"ID_HITO": "hito-inv-1", "ID_CAMA": "1", "PATIENT_ID": A, "FECHA": "2026-12-10",
                               "TURNO": "Dia", "TIPO": "anexo", "TEXTO": "🔧 IMT (anexo)",
                               "TIMESTAMP": "2026-12-10 10:00:00"})


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))


def _ocupado(monkeypatch):
    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)


def _hojas():
    return {h: repo.leer(h) for h in ("CAMAS_ESTADO", "EVOLUCIONES", "PROCEDIMIENTOS", "TIMELINE", "EVALUACIONES")}


# --- Registro por familias -------------------------------------------------------------------------------------------

def test_2e_registrada_entera():
    from rce.api import registro
    portadas = registro.portadas()
    assert set(registro.FAMILIAS["2e"][1]) <= set(portadas)
    for nombre in ("AGREGAR_HITO", "ANEXAR_EVENTO", "ANULAR_ANEXO", "EVAL_REGISTRAR", "EPISODIO_ESCALA"):
        assert portadas[nombre].auditada and not portadas[nombre].identidad, nombre
    for nombre in ("GET_HISTORIAL_PACIENTE", "GET_HISTORIAL_UNIDAD", "GET_CAMBIOS_NOCHE", "GET_TIMELINE"):
        assert portadas[nombre].identidad and not portadas[nombre].auditada, nombre
    for nombre in ("GET_PROCEDIMIENTOS", "GET_EVALUACIONES"):
        assert not portadas[nombre].identidad and not portadas[nombre].auditada, nombre


# --- Registro de accesos ---------------------------------------------------------------------------------------------

@con_bases
def test_lecturas_con_nombre_dejan_registro_de_acceso(pedir, sesion, unidad):
    assert pedir("GET_HISTORIAL_PACIENTE", {"idCama": "1"}, token=sesion)["ok"]
    assert pedir("GET_HISTORIAL_UNIDAD", {}, token=sesion)["ok"]
    r = pedir("GET_CAMBIOS_NOCHE", {"fecha": "2026-12-10"}, token=sesion)
    assert [c["idCama"] for c in r["data"]["camas"]] == ["1", "2", "3"]
    assert pedir("GET_TIMELINE", {"idCama": "1"}, token=sesion)["ok"]
    assert pedir("GET_EVALUACIONES", {"idCama": "1"}, token=sesion)["ok"]
    assert _accesos() == [
        (KINE, "rce:GET_HISTORIAL_PACIENTE", [A]),
        (KINE, "rce:GET_HISTORIAL_UNIDAD", [A]),          # la de B no trae nombre ni código
        (KINE, "rce:GET_CAMBIOS_NOCHE", [A, "sin-pid:cama:3"]),   # la cama 2 viene sin nombre
        (KINE, "rce:GET_TIMELINE", [A]),                  # revisión del PR #52: entrega hitos de la cama
    ]


# --- Topes y tipos ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos, error", [
    ("GET_TIMELINE", {"idCama": {"x": 1}}, "El campo «idCama» debe ser texto o número."),
    ("GET_HISTORIAL_PACIENTE", {"idCama": "1", "patientId": 7}, "El campo «patientId» debe ser texto."),
    ("GET_CAMBIOS_NOCHE", {"fecha": ["2026-12-10"]}, "El campo «fecha» debe ser texto."),
    ("GET_EVALUACIONES", {"patientId": "p" * 81}, "El campo «patientId» pasa de 80 caracteres."),
])
@con_bases
def test_lecturas_rechazan_entradas_fuera_de_tipo(pedir, sesion, unidad, accion, datos, error):
    assert pedir(accion, datos, token=sesion) == {"ok": False, "codigo": "VALIDACION", "error": error}
    assert _accesos() == []


@pytest.mark.parametrize("accion, datos, error", [
    ("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "otro", "detalle": "x" * 2001},
     "El campo «detalle» pasa de 2000 caracteres."),
    ("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": 5}, "El campo «tipo» debe ser texto."),
    ("ANEXAR_EVENTO", {"idCama": True, "turnoKey": "2026-12-10-Dia", "tipo": "otro"},
     "El campo «idCama» debe ser texto o número."),
    ("ANULAR_ANEXO", {"idProc": ["proc-inv-1"]}, "El campo «idProc» debe ser texto o número."),
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": {"v": 5}}, "El campo «total» debe ser texto o número."),
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 5, "items": {"a": "x" * 2001}},
     "El campo «items» trae un texto demasiado largo."),
    ("EPISODIO_ESCALA", {"idCama": "1", "escala": "ECF", "valor": 4, "firma": 12}, "El campo «firma» debe ser texto."),
    ("AGREGAR_HITO", {"idCama": "1", "texto": "x" * 5001}, "El campo «texto» pasa de 5000 caracteres."),
])
@con_bases
def test_escrituras_rechazan_fuera_de_tipo_sin_escribir_y_auditan(pedir, sesion, unidad, accion, datos, error):
    antes = _hojas()
    assert pedir(accion, datos, token=sesion) == {"ok": False, "codigo": "VALIDACION", "error": error}
    assert _hojas() == antes
    assert [(f["ACCION"], f["USUARIO_EMAIL"], f.get("RESUMEN")) for f in repo.leer("AUDIT_LOG")] == [
        (accion + "_RECHAZADO", KINE, error)]


# --- Candado ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos", [
    ("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "procedimiento", "proc": "KTM"}),
    ("ANULAR_ANEXO", {"idProc": "proc-inv-1"}),
    ("EVAL_REGISTRAR", {"idCama": "1", "escala": "MRC", "total": 40}),
    ("EPISODIO_ESCALA", {"idCama": "1", "escala": "ECF", "valor": 4}),
    ("AGREGAR_HITO", {"idCama": "1", "texto": "Hito inventado"}),
])
@con_bases
def test_escrituras_con_candado_ocupado_no_escriben(pedir, sesion, unidad, monkeypatch, accion, datos):
    antes = _hojas()
    _ocupado(monkeypatch)
    assert pedir(accion, datos, token=sesion)["codigo"] == "LOCK_TIMEOUT"
    assert _hojas() == antes
    assert repo.leer("AUDIT_LOG") == []      # LOCK_TIMEOUT no se audita (como Diego)


@con_bases
def test_error_interno_deshace_todo_y_no_deja_datos_en_el_log(pedir, sesion, unidad, monkeypatch, caplog):
    """Diego deja lo que alcanzó a escribir; aquí la transacción se deshace entera y el mensaje lleva solo el tipo."""
    antes = _hojas()

    def explota(*a, **k):
        raise RuntimeError(NOMBRE_A)

    monkeypatch.setattr(camas, "agregar_hito_interno", explota)
    with caplog.at_level(logging.DEBUG):
        r = pedir("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "procedimiento",
                                    "proc": "KTM", "detalle": NOMBRE_A}, token=sesion)
    assert r == {"ok": False, "codigo": "INTERNO", "error": "anexarEventoRapido: RuntimeError"}
    assert _hojas() == antes                  # ni la fila de PROCEDIMIENTOS ni el PROC_JSON quedaron a medias
    assert NOMBRE_A not in caplog.text and A not in caplog.text


# --- Auditoría -------------------------------------------------------------------------------------------------------

@con_bases
def test_auditoria_y_hito_con_el_kine_aunque_el_cliente_diga_otra_cosa(pedir, sesion, unidad):
    assert pedir("AGREGAR_HITO", {"idCama": "1", "texto": "Hito inventado", "autor": "OTRA",
                                  "autorEmail": "otra@inventado.test"}, token=sesion)["ok"]
    assert pedir("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "otro",
                                   "detalle": "nota inventada"}, token=sesion)["ok"]
    filas = [(f["ACCION"], f["USUARIO_EMAIL"], f["FIRMA"], f.get("ID_ENTIDAD", ""), f.get("PATIENT_ID", ""))
             for f in repo.leer("AUDIT_LOG")]
    assert filas == [("AGREGAR_HITO", KINE, "KU1", "1", A), ("ANEXAR_EVENTO", KINE, "KU1", "1", A)]
    hito = [h for h in repo.leer("TIMELINE") if h.get("TEXTO") == "Hito inventado"][0]
    # Diego deja que el cliente pise autor y correo; desde la revisión del PR #52 van los de la sesión.
    assert (hito["AUTOR"], hito["AUTOR_EMAIL"], hito["PATIENT_ID"]) == ("KU1", KINE, A)
    anexo = [h for h in repo.leer("TIMELINE") if "nota inventada" in h.get("TEXTO", "")][0]
    assert anexo["AUTOR_EMAIL"] == KINE and anexo["TEXTO"].endswith(" · KU1")


@con_bases
def test_anexar_y_anular_dejan_las_tres_caras_coherentes(pedir, sesion, unidad):
    r = pedir("ANEXAR_EVENTO", {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "procedimiento", "proc": "EMS",
                                "hora": "11:00"}, token=sesion)
    assert r["ok"] and r["data"]["texto"] == "🔧 EMS 11:00 hrs (anexo)"
    proc = [p for p in repo.leer("PROCEDIMIENTOS") if p.get("NOMBRE_PROC") == "EMS"][0]
    assert repo.buscar("EVOLUCIONES", "ID_EVOLUCION", "CAMA_1_2026-12-10-Dia")["PROC_JSON"] == '["EMS"]'
    assert pedir("ANULAR_ANEXO", {"idProc": proc["ID_PROC"]}, token=sesion)["ok"]
    assert [p["ID_PROC"] for p in repo.leer("PROCEDIMIENTOS")] == ["proc-inv-1"]
    assert repo.buscar("EVOLUCIONES", "ID_EVOLUCION", "CAMA_1_2026-12-10-Dia")["PROC_JSON"] == "[]"
    assert [h["ID_HITO"] for h in repo.leer("TIMELINE") if h.get("TIPO") == "anexo"] == ["hito-inv-1"]


# --- Filtro en la base -----------------------------------------------------------------------------------------------

@con_bases
def test_lecturas_no_bajan_hojas_enteras(pedir, sesion, unidad, monkeypatch):
    """GET_TIMELINE, GET_PROCEDIMIENTOS, los historiales y GET_EVALUACIONES filtran en la base: nunca piden una hoja
    clínica entera (CAMAS_ESTADO, de una fila por cama, y CONFIG sí se leen enteras como Diego)."""
    real = repo.leer

    def solo_camas(hoja):
        assert hoja in ("CAMAS_ESTADO", "CONFIG"), f"se bajó {hoja} entera"
        return real(hoja)

    monkeypatch.setattr(repo, "leer", solo_camas)
    assert len(pedir("GET_TIMELINE", {"idCama": "1"}, token=sesion)["data"]) == 1
    assert len(pedir("GET_PROCEDIMIENTOS", {"idEvolucion": "CAMA_1_2026-12-10-Dia"}, token=sesion)["data"]) == 1
    assert len(pedir("GET_HISTORIAL_PACIENTE", {"idCama": "1"}, token=sesion)["data"]["evoluciones"]) == 1
    r = pedir("GET_HISTORIAL_UNIDAD", {}, token=sesion)
    r = r["data"]
    assert sorted(r["porPid"]) == [A, B]
    assert pedir("GET_EVALUACIONES", {"idCama": "1"}, token=sesion)["ok"]


@con_bases
def test_historial_unidad_solo_trae_episodios_en_cama(unidad):
    repo.insertar("TIMELINE", {"ID_HITO": "hito-otro", "ID_CAMA": "4", "PATIENT_ID": "pid-inventado-a-viejo",
                               "TIMESTAMP": "2026-12-01 10:00:00"})
    repo.insertar("TIMELINE", {"ID_HITO": "hito-espacios", "ID_CAMA": "1", "PATIENT_ID": f" {A} ",
                               "TIMESTAMP": "2026-12-02 10:00:00"})
    r = timeline.obtener_historial_unidad(ahora=__import__("datetime").datetime(2026, 12, 10, 12))
    hitos = [h["ID_HITO"] for h in r["data"]["porPid"][A]["hitos"]]
    assert hitos == ["hito-inv-1", "hito-espacios"]      # el «a-viejo» contiene el pid pero no calza
