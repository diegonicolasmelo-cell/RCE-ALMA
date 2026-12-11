"""Modo edición de Coordinación (7.22 de Diego) y unir estadías del celular (7.17): lo que la paridad no cubre.
Sesión de coordinación exigida, rechazo sin escribir (foto de la base antes y después), candado, auditoría con la
persona de la sesión, registro de accesos y la sábana sin anulados ni copias idénticas. Todo inventado."""
import json
from contextlib import contextmanager

import pytest

from rce.api.pruebas.test_coordinacion import cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_solo_lectura import _foto
from rce.enrutador import ALIAS
from rce.logica import candado, config, kaptus_lote, repo
from rce.models import RegistroAcceso

PID = "pid-inventado-2"
DATOS = {"KAP_PAS": 120, "KAP_PAD": 60, "KAP_PAM": 80, "VENT_VT": 450, "CALC_ML_KG": 7.5, "VENT_FR": 18,
         "CALC_VOL_MIN": 8.1, "VENT_PEEP": 8, "VENT_PPL": 22, "CALC_DP": 14}


def _control(id_, hora="2026-12-10 10:00", estado="vigente", datos=None, firma="KU1"):
    repo.insertar("KAPTUS_CONTROLES", {
        "ID_CONTROL": id_, "ID_CAMA": "2", "PATIENT_ID": PID, "FECHA": "2026-12-10", "TURNO": "Dia",
        "TURNO_KEY": "2026-12-10-Dia", "HORA_TOMA": hora, "FIRMA": firma, "ESTADO": estado,
        "DATOS_JSON": json.dumps(datos if datos is not None else DATOS), "EVENTOS_JSON": "[]",
        "RECIBIDO_EN": "2026-12-10 10:00:30"})


@pytest.fixture
def episodio(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "2", "OCUPADA": True, "PATIENT_ID": PID, "NOMBRE": "Paciente Inventado",
                                   "RUT": "22.222.222-2", "FECHA_INGRESO": "2026-12-05"})
    _control("ctl-inv-1")
    _control("ctl-inv-1b")   # copia idéntica (toque doble)
    _control("ctl-inv-2", hora="2026-12-10 11:00", estado="revisar")
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "ev-inv-5", "ID_CAMA": "2", "PATIENT_ID": PID, "FECHA": "2026-12-10",
                                     "TURNO": "Dia", "TURNO_KEY": "2026-12-10-Dia", "HORA": "2026-12-10 10:00",
                                     "CODIGO": "PRONO", "FIRMA": "KU1", "ESTADO": "anulado",
                                     "DATOS_JSON": '{"texto":"Prono inventado"}', "RECIBIDO_EN": "2026-12-10 10:00:30"})
    repo.insertar("GSA_IMPORTADAS", {"ID_GSA": "gsa-inv-1", "PATIENT_ID": PID, "ID_CAMA": "2", "FECHA": "2026-12-10",
                                     "HORA": "09:00", "PH": 7.35, "ESTADO": "ok", "ARCHIVO": "informe-inventado.pdf"})


@pytest.fixture
def coord(entrar):
    return entrar()["data"]["token"]


def _estado(id_):
    return repo.buscar("KAPTUS_CONTROLES", "ID_CONTROL", id_).get("ESTADO", "")


def _datos(id_):
    return json.loads(repo.buscar("KAPTUS_CONTROLES", "ID_CONTROL", id_)["DATOS_JSON"])


ESCRITURAS = [
    ("COORD_ANULAR_CONTROL", {"idControl": "ctl-inv-1", "motivo": "Duplicado"}),
    ("COORD_RESTAURAR_EVENTO", {"idEvento": "ev-inv-5"}),
    ("COORD_ANULAR_GSA", {"idGsa": "gsa-inv-1", "motivo": "Duplicado"}),
    ("COORD_CORREGIR_VALOR", {"idControl": "ctl-inv-1", "cambios": {"KAP_PAS": "130"}}),
]


@con_bases
@pytest.mark.parametrize("accion, datos", ESCRITURAS + [("COORD_ANULADOS", {"pid": PID}),
                                                        ("COORD_MOVIL_DUPLICADOS", {}),
                                                        ("COORD_MOVIL_UNIR", {"origen": "a", "destino": "b",
                                                                              "confirmar": True})])
def test_sin_sesion_de_coordinacion_no_entrega_ni_escribe(accion, datos, pedir, sesion, episodio, cuenta):
    antes = _foto()
    for token in (None, "token-inventado-malo"):
        r = pedir(accion, {**datos, "token": token}, token=sesion)
        assert (r["ok"], r["codigo"]) == (False, "NO_AUTORIZADO")
    assert _foto() == antes
    assert not RegistroAcceso.objects.using(ALIAS).exists()


@con_bases
@pytest.mark.parametrize("accion, datos", ESCRITURAS)
def test_con_el_candado_ocupado_no_escribe(accion, datos, pedir, sesion, episodio, coord, monkeypatch):
    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    antes = _foto()
    assert pedir(accion, {**datos, "token": coord}, token=sesion)["codigo"] == "LOCK_TIMEOUT"
    assert _foto() == antes


@con_bases
def test_anular_un_control_anula_su_copia_y_sale_de_la_sabana(pedir, sesion, episodio, coord):
    assert [c["ID_CONTROL"] for c in kaptus_lote.controles_de_episodio(PID)] == ["ctl-inv-1", "ctl-inv-2"]
    assert kaptus_lote.controles_del_turno(PID, "2026-12-10-Dia") == 2   # la copia cuenta una vez
    r = pedir("COORD_ANULAR_CONTROL", {"token": coord, "idControl": "ctl-inv-1", "motivo": "Duplicado"}, token=sesion)
    assert r["data"] == {"idControl": "ctl-inv-1", "estado": "anulado", "firma": "MCC"}
    assert (_estado("ctl-inv-1"), _estado("ctl-inv-1b")) == ("anulado", "anulado")
    assert [c["ID_CONTROL"] for c in kaptus_lote.controles_de_episodio(PID)] == ["ctl-inv-2"]
    marcas = [json.loads(f["DATOS_JSON"]) for f in repo.leer("KAPTUS_EVENTOS") if f["CODIGO"] == "CORRECCION"]
    assert [(m["origen"], m["corrige"], m["motivo"]) for m in marcas] == [
        ("RCE", "ctl-inv-1b", "Copia de ctl-inv-1"), ("RCE", "ctl-inv-1", "Duplicado")]
    fila = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "COORD_ANULAR_CONTROL"][0]
    assert (fila["USUARIO_EMAIL"], fila["FIRMA"]) == (KINE, "MCC")
    # Lo anulado lo ve Coordinación, tachado y con su motivo, y queda en el registro de accesos.
    a = pedir("COORD_ANULADOS", {"token": coord, "pid": PID}, token=sesion)["data"]
    assert [(c["ID_CONTROL"], c["anul"]["motivo"]) for c in a["controles"]] == [("ctl-inv-1", "Duplicado")]
    assert [e["ID_EVENTO"] for e in a["eventos"]] == ["ev-inv-5"] and a["gsa"] == []
    assert list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios")) == [
        (KINE, "rce:COORD_ANULADOS", [PID])]


@con_bases
def test_restaurar_vuelve_al_estado_previo_y_sin_motivo_no_anula(pedir, sesion, episodio, coord):
    antes = _foto()
    r = pedir("COORD_ANULAR_CONTROL", {"token": coord, "idControl": "ctl-inv-2", "motivo": "no"}, token=sesion)
    assert (r["ok"], r["error"]) == (False, "Elige por qué se anula.") and _foto() == antes
    pedir("COORD_ANULAR_CONTROL", {"token": coord, "idControl": "ctl-inv-2", "motivo": "Paciente equivocado"},
          token=sesion)
    r = pedir("COORD_ANULAR_CONTROL", {"token": coord, "idControl": "ctl-inv-2", "restaurar": True}, token=sesion)
    assert r["data"]["estado"] == "revisar" and _estado("ctl-inv-2") == "revisar"


@con_bases
def test_un_reenvio_del_celular_no_revive_lo_anulado(pedir, sesion, episodio, coord):
    pedir("COORD_ANULAR_CONTROL", {"token": coord, "idControl": "ctl-inv-2", "motivo": "Duplicado"}, token=sesion)
    config.escribir("NUM_CAMAS", "12")
    r = kaptus_lote.desde_servidor([{"tipo": "CONTROL", "id": "ctl-inv-2", "cama": 2, "horaToma": "2026-12-10 11:00",
                                     "autor": "kine.uno@inventado.test", "datos": {"KAP_PAS": 999}}], ahora=AHORA)
    assert r["recibidos"] == ["ctl-inv-2"]
    assert _estado("ctl-inv-2") == "anulado" and _datos("ctl-inv-2")["KAP_PAS"] == 120


@con_bases
def test_corregir_valor_guarda_el_original_y_recalcula(pedir, sesion, episodio, coord):
    r = pedir("COORD_CORREGIR_VALOR", {"token": coord, "idControl": "ctl-inv-1",
                                       "cambios": {"KAP_PAS": "150", "VENT_VT": "500"}}, token=sesion)
    d = r["data"]["control"]["datos"]
    assert (d["KAP_PAS"], d["KAP_PAM"], d["VENT_VT"], d["CALC_ML_KG"], d["CALC_VOL_MIN"]) == (150, 90, 500, 8.3, 9)
    assert d["_corr"]["KAP_PAS"]["a"] == 120 and d["_corr"]["VENT_VT"]["a"] == 450
    assert _estado("ctl-inv-1b") == "anulado"   # la copia idéntica habría reaparecido con el valor viejo
    # Volver al valor del celular quita la marca de ese campo.
    pedir("COORD_CORREGIR_VALOR", {"token": coord, "idControl": "ctl-inv-1", "cambios": {"KAP_PAS": 120}}, token=sesion)
    assert list(_datos("ctl-inv-1")["_corr"]) == ["VENT_VT"]


@con_bases
@pytest.mark.parametrize("cambios, error", [
    ({"KAP_PAS": "130", "KAP_FC": "999"}, "Fuera de rango (20 a 250)."),
    ({"KAP_PAS": "130", "VENT_TI": "abc"}, "Escribe un número."),
    ({"KAP_PAS": "130", "PATIENT_ID": "pid-inventado-9"}, "Ese dato no se corrige aquí."),
    ({"KAP_PAS": "130", "RESP_SECR_QTY": "mucha"}, "Elige una opción de la lista."),
    ({}, "No hay nada que corregir."),
    ({f"KAP_{i}": 1 for i in range(7)}, "No hay nada que corregir."),
])
def test_corregir_valor_rechaza_sin_escribir_nada(cambios, error, pedir, sesion, episodio, coord):
    antes = _foto()
    r = pedir("COORD_CORREGIR_VALOR", {"token": coord, "idControl": "ctl-inv-1", "cambios": cambios}, token=sesion)
    assert (r["ok"], r["error"], r["codigo"]) == (False, error, "VALIDACION")
    assert _foto() == antes


@con_bases
def test_gases_y_eventos(pedir, sesion, episodio, coord):
    r = pedir("COORD_ANULAR_GSA", {"token": coord, "idGsa": "gsa-inv-1", "restaurar": True}, token=sesion)
    assert r["error"] == "Ese examen no está anulado."
    pedir("COORD_ANULAR_GSA", {"token": coord, "idGsa": "gsa-inv-1", "motivo": "Duplicado"}, token=sesion)
    fila = repo.buscar("GSA_IMPORTADAS", "ID_GSA", "gsa-inv-1")
    assert (fila["ESTADO"], fila["DETALLE"]) == ("anulado", "anulado por MCC 2026-12-10 12:00: Duplicado")
    assert pedir("COORD_ANULADOS", {"token": coord, "pid": PID}, token=sesion)["data"]["gsa"][0]["ID_GSA"] == "gsa-inv-1"
    r = pedir("COORD_RESTAURAR_EVENTO", {"token": coord, "idEvento": "ev-inv-5"}, token=sesion)
    assert r["data"]["estado"] == "vigente"
    marca = [f["ID_EVENTO"] for f in repo.leer("KAPTUS_EVENTOS") if f["CODIGO"] == "CORRECCION"][0]
    r = pedir("COORD_RESTAURAR_EVENTO", {"token": coord, "idEvento": marca}, token=sesion)
    assert r["error"] == "Una marca de corrección no se restaura."


# --- Unir estadías del celular -----------------------------------------------------------------------------------

def _version(id_, episodio, en, **j):
    repo.insertar("MOVIL_EPISODIOS", {"id": id_, "episodioId": episodio, "registradoEn": en,
                                      "json": json.dumps({"episodioId": episodio, **j})})


@pytest.fixture
def partidas(episodio):
    _version("v1", "ep-inv-a", "2026-12-08T10:00:00.000Z", cama="UCI-2", pidRce=PID, ingresadoEn="2026-12-05T10:00",
             viaAereaActual="TOT", activo=True)
    _version("v2", f"rce-{PID}", "2026-12-09T10:00:00.000Z", cama="UCI-2", ingresadoEn="2026-12-08T10:00",
             viaAereaActual="Natural", viaDesde="2026-12-09T09:00", activo=True)
    for i, ep in enumerate(("ep-inv-a", "ep-inv-a", f"rce-{PID}")):
        repo.insertar("MOVIL_CONTROLES", {"id": f"c{i}", "episodioId": ep, "registradoEn": f"2026-12-0{8 + i}T11:00",
                                          "json": json.dumps({"id": f"c{i}", "episodioId": ep})})


@con_bases
def test_duplicados_entrega_nombre_y_deja_registro_de_acceso(pedir, sesion, partidas, coord):
    g = pedir("COORD_MOVIL_DUPLICADOS", {"token": coord}, token=sesion)["data"]["grupos"]
    assert [(x["pid"], x["nombre"], [e["id"] for e in x["episodios"]]) for x in g] == [
        (PID, "Paciente Inventado", ["ep-inv-a", f"rce-{PID}"])]
    assert list(RegistroAcceso.objects.using(ALIAS).values_list("accion", "episodios")) == [
        ("rce:COORD_MOVIL_DUPLICADOS", [PID])]


@con_bases
def test_unir_simulacro_no_escribe_y_confirmado_mueve_todo(pedir, sesion, partidas, coord):
    antes = _foto()
    datos = {"token": coord, "origen": "ep-inv-a", "destino": f"rce-{PID}"}
    r = pedir("COORD_MOVIL_UNIR", datos, token=sesion)["data"]
    assert (r["controles"], r["versionesOrigen"], r["escrito"]) == (2, 1, False) and _foto() == antes
    r = pedir("COORD_MOVIL_UNIR", {**datos, "confirmar": True}, token=sesion)["data"]
    assert r["escrito"] is True
    assert {f["episodioId"] for f in repo.leer("MOVIL_CONTROLES")} == {f"rce-{PID}"}
    assert [f["episodioId"] for f in repo.leer("MOVIL_EPISODIOS")] == [f"rce-{PID}", f"rce-{PID}"]
    fusion = json.loads(repo.leer("MOVIL_EPISODIOS")[-1]["json"])
    assert (fusion["viaAereaActual"], fusion["ingresadoEn"], fusion["pidRce"]) == ("Natural", "2026-12-05T10:00", PID)
    assert json.loads(config.propiedad("MOVIL_REASIGNADOS"))[0]["de"] == "ep-inv-a"
    fila = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "COORD_MOVIL_UNIR"][0]
    assert (fila["USUARIO_EMAIL"], fila["PATIENT_ID"]) == (KINE, PID)


@con_bases
def test_unir_rechaza_sin_escribir(pedir, sesion, partidas, coord, monkeypatch):
    _version("v3", "ep-inv-z", "2026-12-09T10:00:00.000Z", cama="UCI-7", pidRce="pid-inventado-7", activo=True)
    antes = _foto()
    for datos, codigo in (({"origen": "ep-inv-a", "destino": "ep-inv-a"}, "VALIDACION"),
                          ({"origen": "ep-inv-a", "destino": "no-existe"}, "NO_ENCONTRADO"),
                          ({"origen": "ep-inv-a", "destino": "ep-inv-z", "confirmar": True}, "VALIDACION")):
        assert pedir("COORD_MOVIL_UNIR", {**datos, "token": coord}, token=sesion)["codigo"] == codigo

    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    from rce.logica import coordinacion_movil
    monkeypatch.setattr(coordinacion_movil, "bajo_candado", ocupado)
    r = pedir("COORD_MOVIL_UNIR", {"token": coord, "origen": "ep-inv-a", "destino": f"rce-{PID}", "confirmar": True},
              token=sesion)
    assert (r["ok"], r["error"]) == (False, "El servidor del celular está ocupado: reintenta en un minuto.")
    assert _foto() == antes


# --- Revisión independiente del PR #76: hallazgos cerrados antes del merge ------------------------------------------

SIETE = ESCRITURAS + [("COORD_ANULADOS", {"pid": PID}), ("COORD_MOVIL_DUPLICADOS", {}),
                      ("COORD_MOVIL_UNIR", {"origen": "ep-inv-a", "destino": f"rce-{PID}", "confirmar": True})]


@con_bases
@pytest.mark.parametrize("accion, datos", SIETE)
def test_sesion_con_clave_temporal_no_entrega_ni_escribe(accion, datos, pedir, sesion, partidas, entrar, cuenta):
    from coordinacion.models import FallosCoordRce
    from rce.logica import coordinacion as coord_logica
    FallosCoordRce.objects.create(usuario=cuenta, temporal=True)
    token = entrar()["data"]["token"]
    antes = _foto()
    r = pedir(accion, {**datos, "token": token}, token=sesion)
    assert (r["ok"], r["codigo"], r["error"]) == (False, "NO_AUTORIZADO", coord_logica.TEMPORAL)
    assert _foto() == antes
    assert not RegistroAcceso.objects.using(ALIAS).exists()


@con_bases
@pytest.mark.parametrize("accion, datos", SIETE)
def test_sesion_vencida_no_entrega_ni_escribe(accion, datos, pedir, sesion, partidas, coord):
    from datetime import timedelta

    from rce.logica import coordinacion as coord_logica
    antes = _foto()
    despues = AHORA + timedelta(minutes=coord_logica.MINUTOS_SESION, seconds=1)
    r = pedir(accion, {**datos, "token": coord}, token=sesion, ahora=despues)
    assert (r["ok"], r["codigo"], r["error"]) == (False, "NO_AUTORIZADO", coord_logica.EXPIRADA)
    assert _foto() == antes
    assert not RegistroAcceso.objects.using(ALIAS).exists()


MOTIVOS_MALOS = ["<img src=x onerror=alert(1)>", "Dupli>cado", 'Dupli"cado', "Dupli'cado", "Dupli`cado",
                 "Dupli\\cado", "Dupli\x00cado", "Dupli\ncado", "Dupli\x1bcado", "Dupli\x7fcado"]


@con_bases
@pytest.mark.parametrize("motivo", MOTIVOS_MALOS)
@pytest.mark.parametrize("accion, datos", [
    ("COORD_ANULAR_CONTROL", {"idControl": "ctl-inv-1"}),
    ("COORD_ANULAR_CONTROL", {"idControl": "ctl-inv-2", "restaurar": True}),
    ("COORD_RESTAURAR_EVENTO", {"idEvento": "ev-inv-5"}),
    ("COORD_ANULAR_GSA", {"idGsa": "gsa-inv-1"}),
])
def test_motivo_con_caracteres_de_codigo_es_validacion_sin_escribir(accion, datos, motivo, pedir, sesion, episodio,
                                                                     coord):
    if datos.get("restaurar"):
        repo.actualizar("KAPTUS_CONTROLES", "ID_CONTROL", "ctl-inv-2", {"ESTADO": "anulado"})
    antes = _foto()
    r = pedir(accion, {**datos, "token": coord, "motivo": motivo}, token=sesion)
    assert (r["ok"], r["codigo"]) == (False, "VALIDACION"), r
    assert "motivo" in r["error"]
    assert _foto() == antes


@con_bases
@pytest.mark.parametrize("motivo", [["<img src=x onerror=alert(1)>"], ["Dupli", "cado"], {"a": "<b>"}, 12345, 1.5,
                                    True])
@pytest.mark.parametrize("accion, datos", [
    ("COORD_ANULAR_CONTROL", {"idControl": "ctl-inv-1"}),
    ("COORD_ANULAR_CONTROL", {"idControl": "ctl-inv-2", "restaurar": True}),
    ("COORD_RESTAURAR_EVENTO", {"idEvento": "ev-inv-5"}),
    ("COORD_ANULAR_GSA", {"idGsa": "gsa-inv-1"}),
])
def test_motivo_que_no_es_texto_es_validacion_sin_escribir(accion, datos, motivo, pedir, sesion, episodio, coord):
    # Revisión 2 del PR #76: `js.texto` convierte una lista en «a,b» y se saltaba el filtro, que solo miraba los str.
    if datos.get("restaurar"):
        repo.actualizar("KAPTUS_CONTROLES", "ID_CONTROL", "ctl-inv-2", {"ESTADO": "anulado"})
    antes = _foto()
    r = pedir(accion, {**datos, "token": coord, "motivo": motivo}, token=sesion)
    assert (r["ok"], r["codigo"]) == (False, "VALIDACION"), r
    assert "motivo" in r["error"]
    assert _foto() == antes


@con_bases
def test_motivo_null_es_como_no_mandarlo(pedir, sesion, episodio, coord):
    antes = _foto()
    r = pedir("COORD_ANULAR_CONTROL", {"token": coord, "idControl": "ctl-inv-1", "motivo": None}, token=sesion)
    assert (r["ok"], r["error"]) == (False, "Elige por qué se anula.") and _foto() == antes
    r = pedir("COORD_RESTAURAR_EVENTO", {"token": coord, "idEvento": "ev-inv-5", "motivo": None}, token=sesion)
    assert r["data"]["estado"] == "vigente"
    marca = [json.loads(f["DATOS_JSON"]) for f in repo.leer("KAPTUS_EVENTOS") if f["CODIGO"] == "CORRECCION"][0]
    assert marca["motivo"] == "Restaurado"


@con_bases
@pytest.mark.parametrize("campo, accion, datos", [
    ("idControl", "COORD_ANULAR_CONTROL", {"motivo": "Duplicado"}),
    ("idControl", "COORD_CORREGIR_VALOR", {"cambios": {"KAP_PAS": "130"}}),
    ("pid", "COORD_ANULADOS", {}),
    ("origen", "COORD_MOVIL_UNIR", {"destino": f"rce-{PID}"}),
    ("destino", "COORD_MOVIL_UNIR", {"origen": "ep-inv-a"}),
])
def test_ids_de_coordinacion_sin_comillas_ni_codigo(campo, accion, datos, pedir, sesion, partidas, coord):
    antes = _foto()
    r = pedir(accion, {**datos, "token": coord, campo: "x');alert(1)//"}, token=sesion)
    assert (r["ok"], r["codigo"], r["error"]) == (
        False, "VALIDACION", f"El campo «{campo}» trae caracteres que un identificador no lleva.")
    assert _foto() == antes


@con_bases
@pytest.mark.parametrize("cual", ["origen", "destino"])
@pytest.mark.parametrize("confirmar", [False, True])
def test_unir_no_fusiona_una_estadia_egresada_con_la_actual_de_la_misma_cama(cual, confirmar, pedir, sesion, partidas,
                                                                            coord):
    # Un paciente anterior de la misma cama, ya egresado y sin vínculo con el RCE: no es la misma persona.
    _version("v9", "ep-inv-viejo", "2026-12-01T10:00:00.000Z", cama="UCI-2", ingresadoEn="2026-11-20T10:00",
             activo=False, egreso={"en": "2026-12-01T09:00", "destino": "Sala"})
    otro = "ep-inv-viejo"
    datos = {"origen": otro, "destino": f"rce-{PID}"} if cual == "origen" else {"origen": f"rce-{PID}", "destino": otro}
    antes = _foto()
    r = pedir("COORD_MOVIL_UNIR", {**datos, "token": coord, "confirmar": confirmar}, token=sesion)
    assert (r["ok"], r["codigo"]) == (False, "VALIDACION"), r
    assert _foto() == antes


@con_bases
def test_unir_revalida_bajo_el_candado_si_otra_union_gano_la_carrera(pedir, sesion, partidas, coord, monkeypatch):
    from rce.logica import coordinacion_movil
    real = coordinacion_movil.episodios_con_json
    llamadas = []

    def falso():
        llamadas.append(1)
        eps = real()
        # Fuera del candado se ve el origen; dentro, otra unión ya lo borró.
        return eps if len(llamadas) == 1 else [e for e in eps if e["id"] != "ep-inv-a"]

    monkeypatch.setattr(coordinacion_movil, "episodios_con_json", falso)
    antes = _foto()
    r = pedir("COORD_MOVIL_UNIR", {"token": coord, "origen": "ep-inv-a", "destino": f"rce-{PID}", "confirmar": True},
              token=sesion)
    assert (r["ok"], r["codigo"]) == (False, "NO_ENCONTRADO"), r
    assert _foto() == antes


@con_bases
def test_unir_si_una_excepcion_escapa_de_la_auditoria_no_queda_la_union_hecha(pedir, sesion, partidas, coord,
                                                                             monkeypatch):
    # Prueba que la auditoría va dentro de la transacción. Un fallo de base al insertar AUDIT_LOG no llega aquí:
    # `auditoria.auditar` se lo traga por diseño y la unión queda hecha (2ª revisión del PR #76).
    from rce.logica import coordinacion_movil

    def rota(*a, **k):
        raise RuntimeError("auditoría inventada caída")

    monkeypatch.setattr(coordinacion_movil, "_auditar", rota)
    antes = _foto()
    r = pedir("COORD_MOVIL_UNIR", {"token": coord, "origen": "ep-inv-a", "destino": f"rce-{PID}", "confirmar": True},
              token=sesion)
    assert r["ok"] is False
    assert _foto() == antes
