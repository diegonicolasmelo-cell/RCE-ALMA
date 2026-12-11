"""Pestaña vieja y dos pestañas en el mismo equipo (arreglos A2 y A4 de las escrituras de la pantalla). Todo inventado
(@inventado.test).

A2. Las acciones que operan sobre la cama de un paciente comparan el paciente que manda la pantalla con el de la cama
    leída bajo el candado: igual → pasa; distinto → rechazo sin escribir nada. Desde la pantalla (cookie) el
    `patientId` es obligatorio; por el `token` del cuerpo (ensayos y paridad con Diego) sigue siendo opcional.
A4. Con la cookie de pantalla, la cabecera `X-RCE-Persona` (quien la pestaña cree tener) debe ser la de la sesión."""
import json
from datetime import datetime, timezone

import pytest
from django.contrib.auth.hashers import make_password
from django.test import Client

from movil.models import Credencial
from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import repo

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)   # 12:00 en Santiago, turno Día
A, B = "pid-inventado-1", "pid-inventado-2"
OTRA = "kine.dos@inventado.test"
PIN = "4321"
# Lo que una acción de cama puede escribir (AUDIT_LOG no: el rechazo deja su fila <ACCION>_RECHAZADO).
HOJAS = ("CAMAS_ESTADO", "ARCHIVO_PACIENTES", "EVOLUCIONES", "EVOLUCIONES_ARCHIVO", "TIMELINE", "STOCK_EQUIPOS",
         "MOVIMIENTOS_STOCK", "GSA_IMPORTADAS")


@pytest.fixture
def unidad(db, sesion):
    for i in range(1, 5):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    for cama, pid in (("1", A), ("2", B)):
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", cama), {
            "ID_CAMA": cama, "OCUPADA": True, "PATIENT_ID": pid, "NOMBRE": "Paciente Inventado " + cama,
            "COD_PACIENTE": "COD-" + cama, "FECHA_INGRESO": "2026-12-01", "SOPORTE": "VM"})
    repo.insertar("STOCK_EQUIPOS", {"ID_STOCK": "STK-1", "NOMBRE": "Aerogen", "CANTIDAD": 10, "ACTIVO": True,
                                    "ASIGNACION_JSON": "{}"})
    repo.insertar("GSA_IMPORTADAS", {"ID_GSA": "gsa_inventado_1", "FECHA": "2026-12-10", "HORA": "04:00", "PH": 7.3,
                                     "ARCHIVO": "gsa1.pdf", "ARCHIVO_ID": "d1", "ESTADO": "sin_emparejar"})
    # M2: una cama ocupada sin PATIENT_ID (ingreso antiguo o por el celular)
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "4"), {
        "ID_CAMA": "4", "OCUPADA": True, "PATIENT_ID": "", "NOMBRE": "Paciente Sin Pid Inventado",
        "FECHA_INGRESO": "2026-12-01", "SOPORTE": "VM"})


def _foto() -> str:
    return json.dumps({h: repo.leer(h) for h in HOJAS}, default=str, sort_keys=True)


# (acción, datos sin paciente, campos de paciente → valor correcto)
CASOS = [
    ("DAR_ALTA", {"idCama": "1", "motivoEgreso": "Alta"}, {"patientId": A}),
    ("GUARDAR_IDENTIFICACION", {"idCama": "1", "nombre": "Nombre Corregido Inventado"}, {"patientId": A}),
    ("GUARDAR_METAS", {"idCama": "1", "metas": {"protPulm": True}}, {"patientId": A}),
    ("CONFIRMAR_DISPOSITIVOS", {"idCama": "1", "fecha": "2026-12-09"}, {"patientId": A}),
    ("GUARDAR_HISTORIA_ENTREGA", {"idCama": "1", "texto": "Historia inventada", "firma": "KU1"}, {"patientId": A}),
    ("LIMPIAR_CAMA", {"idCama": "1"}, {"patientId": A}),
    ("EQUIPO_FILTRO_FECHA", {"idCama": "1", "k": "hme", "fecha": "2026-12-09"}, {"patientId": A}),
    ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": 1}, {"patientId": A}),
    ("MOVER_A_CAMA_VACIA", {"idOrigen": "1", "idDestino": "3"}, {"patientId": A}),
    ("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "2"}, {"patientIdA": A, "patientIdB": B}),
    ("GSA_PEGAR", {"idCama": "1", "fecha": "2026-12-10", "hora": "10:00", "valores": {"PH": 7.31}}, {"patientId": A}),
]
IDS = [c[0] for c in CASOS]


# --- A2: el paciente se compara bajo el candado (por cualquier puerta) -------------------------------------------------

@con_bases
@pytest.mark.parametrize("accion,datos,pids", CASOS, ids=IDS)
def test_paciente_igual_pasa(pedir, sesion, unidad, accion, datos, pids):
    r = pedir(accion, {**datos, **pids}, token=sesion, ahora=AHORA)
    assert r["ok"] is True, r


@con_bases
@pytest.mark.parametrize("accion,datos,pids", CASOS, ids=IDS)
def test_paciente_distinto_se_rechaza_sin_escribir(pedir, sesion, unidad, accion, datos, pids):
    for campo in pids:   # cada campo por separado: basta uno distinto
        antes = _foto()
        malos = {**pids, campo: "pid-de-una-pestana-vieja"}
        r = pedir(accion, {**datos, **malos}, token=sesion, ahora=AHORA)
        assert r["ok"] is False and r["codigo"] == "VALIDACION", r
        assert "otro paciente" in r["error"] or "cambió de paciente" in r["error"], r["error"]
        assert "pid-de-una-pestana-vieja" not in r["error"] and A not in r["error"]
        assert _foto() == antes, f"{accion} escribió con {campo} distinto"
    rechazos = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == accion + "_RECHAZADO"]
    assert rechazos, "el rechazo queda en AUDIT_LOG"


@con_bases
@pytest.mark.parametrize("accion,datos,pids", CASOS, ids=IDS)
def test_sin_paciente_por_el_token_del_cuerpo_sigue_como_diego(pedir, sesion, unidad, accion, datos, pids):
    """Paridad con Diego: por la puerta de ensayo (token del cuerpo) el paciente sigue siendo opcional."""
    assert pedir(accion, datos, token=sesion, ahora=AHORA)["ok"] is True


@con_bases
def test_desegresar_compara_el_paciente_del_egreso(pedir, sesion, unidad):
    alta = pedir("DAR_ALTA", {"idCama": "1", "patientId": A, "motivoEgreso": "Alta"}, token=sesion, ahora=AHORA)
    id_archivo = alta["data"]["idArchivo"]
    antes = _foto()
    r = pedir("DESEGRESAR", {"idArchivo": id_archivo, "idCama": "1", "patientId": B, "motivo": "Motivo inventado"},
              token=sesion, ahora=AHORA)
    assert r["codigo"] == "VALIDACION" and "otro paciente" in r["error"] and _foto() == antes
    r = pedir("DESEGRESAR", {"idArchivo": id_archivo, "idCama": "1", "patientId": A, "motivo": "Motivo inventado"},
              token=sesion, ahora=AHORA)
    assert r["ok"] is True and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["PATIENT_ID"] == A


@con_bases
def test_mover_a_cama_vacia_ocupada_entre_tanto_se_rechaza(pedir, sesion, unidad):
    """El destino de MOVER_A_CAMA_VACIA no lleva paciente: si otra pestaña lo ocupó, el servidor ya lo rechaza."""
    antes = _foto()
    r = pedir("MOVER_A_CAMA_VACIA", {"idOrigen": "1", "idDestino": "2", "patientId": A}, token=sesion, ahora=AHORA)
    assert r["codigo"] == "VALIDACION" and _foto() == antes


@con_bases
def test_asignar_stock_devolver_no_exige_paciente(pedir, sesion, unidad):
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": 1, "patientId": A}, token=sesion,
                 ahora=AHORA)["ok"]
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"OCUPADA": False, "PATIENT_ID": ""})   # el paciente se fue
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": -1}, token=sesion, ahora=AHORA)["ok"]


# --- A2 desde la pantalla (cookie): el paciente es obligatorio --------------------------------------------------------

@pytest.fixture
def pantalla(unidad, settings, monkeypatch):
    """Un navegador con la sesión de pantalla de KINE (cookie) y su función para pedir con o sin X-RCE-Persona."""
    from tens import reloj
    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    settings.MOVIL_PIMIENTA = "pimienta-inventada"
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KD2", "NOMBRE": "Kine Dos Inventada", "EMAIL": OTRA, "ACTIVO": True})
    for correo in (KINE, OTRA):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": "Inventada"})
        Credencial.objects.create(correo=correo, pin_hash=make_password(PIN + "pimienta-inventada"))
    c = Client()

    def entrar(correo=KINE):
        r = c.post("/rce/ingreso", data=json.dumps({"correo": correo, "pin": PIN}), content_type="text/plain")
        assert r.json()["ok"] is True

    def api(accion, datos=None, persona=KINE):
        extra = {"HTTP_X_RCE_USO": "1"}
        if persona is not None:
            extra["HTTP_X_RCE_PERSONA"] = persona
        r = c.post("/rce/api", data=json.dumps({"accion": accion, "datos": datos or {}, "token": ""}),
                   content_type="text/plain;charset=utf-8", **extra)
        assert r.status_code == 200
        return r.json()

    entrar()
    return type("Pantalla", (), {"api": staticmethod(api), "entrar": staticmethod(entrar)})


@con_bases
@pytest.mark.parametrize("accion,datos,pids", CASOS, ids=IDS)
def test_desde_la_pantalla_sin_paciente_se_rechaza(pantalla, accion, datos, pids):
    for campo in pids:
        antes = _foto()
        faltan = {k: x for k, x in pids.items() if k != campo}
        r = pantalla.api(accion, {**datos, **faltan})
        assert r["ok"] is False and r["codigo"] == "VALIDACION", r
        assert "recarga" in r["error"] and "No se guardó nada" in r["error"], r["error"]
        assert _foto() == antes
    assert pantalla.api(accion, {**datos, **pids})["ok"] is True


@con_bases
def test_desde_la_pantalla_desegresar_sin_paciente_se_rechaza(pantalla):
    id_archivo = pantalla.api("DAR_ALTA", {"idCama": "1", "patientId": A, "motivoEgreso": "Alta"})["data"]["idArchivo"]
    r = pantalla.api("DESEGRESAR", {"idArchivo": id_archivo, "motivo": "Motivo inventado"})
    assert r["codigo"] == "VALIDACION" and "recarga" in r["error"]
    assert pantalla.api("DESEGRESAR", {"idArchivo": id_archivo, "patientId": A, "motivo": "Motivo inventado"})["ok"]


@con_bases
def test_desde_la_pantalla_devolver_stock_sin_paciente_pasa(pantalla):
    assert pantalla.api("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": 1, "patientId": A})["ok"]
    assert pantalla.api("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": -1})["ok"]


@con_bases
@pytest.mark.parametrize("pids", [{}, {"patientId": A}, {"patientId": "pid-de-una-pestana-vieja"}])
def test_desde_la_pantalla_gsa_asignar_retirada_no_escribe(pantalla, pids):
    """La pantalla congelada (499358a) todavía tiene la bandeja de gases y el adaptador le pone el paciente a
    GSA_ASIGNAR. Diego la retiró (7.29): con o sin paciente responde el VALIDACION del retiro y no escribe nada (ni
    la fila <ACCION>_RECHAZADO)."""
    from rce.api import registro
    antes = _foto()
    r = pantalla.api("GSA_ASIGNAR", {"idGsa": "gsa_inventado_1", "idCama": "1", **pids})
    assert r == {"ok": False, "codigo": "VALIDACION", "error": registro.RETIRADAS["GSA_ASIGNAR"]}, r
    assert _foto() == antes and repo.leer("AUDIT_LOG") == []


@con_bases
def test_desde_la_pantalla_equipo_check_no_lleva_paciente(pantalla):
    """EQUIPO_CHECK es de la cama (sus equipos revisados en el turno), no del paciente: no se le exige."""
    assert pantalla.api("EQUIPO_CHECK", {"idCama": "1", "marcar": True})["ok"] is True


# --- A4: dos pestañas en el mismo equipo -------------------------------------------------------------------------------

@con_bases
def test_persona_distinta_se_rechaza_sin_escribir(pantalla):
    pantalla.entrar(OTRA)   # la otra pestaña: la cookie del equipo ahora es de OTRA
    antes = _foto()
    r = pantalla.api("GUARDAR_METAS", {"idCama": "1", "patientId": A, "metas": {"protPulm": True}}, persona=KINE)
    assert r["ok"] is False and r["codigo"] == "PERSONA_DISTINTA", r
    assert "otra persona" in r["error"].lower() and "No se guardó nada" in r["error"]
    assert KINE not in r["error"] and OTRA not in r["error"]
    assert _foto() == antes
    assert pantalla.api("WHOAMI", persona=KINE)["codigo"] == "PERSONA_DISTINTA"   # también una lectura
    assert pantalla.api("WHOAMI", persona=OTRA)["data"]["email"] == OTRA


@con_bases
def test_persona_sin_cabecera_solo_lee(pantalla):
    assert pantalla.api("WHOAMI", persona=None)["ok"] is True
    r = pantalla.api("GUARDAR_METAS", {"idCama": "1", "patientId": A, "metas": {}}, persona=None)
    assert r["codigo"] == "PERSONA_DISTINTA"


@con_bases
def test_persona_igual_sin_importar_mayusculas_ni_codificacion(pantalla):
    assert pantalla.api("WHOAMI", persona="Kine.Uno%40inventado.test")["ok"] is True


@con_bases
def test_persona_no_corre_en_la_publica(pantalla):
    assert pantalla.api("GET_LOGIN_INFO", persona="nadie@inventado.test")["ok"] is True


# --- M2 de la revisión del PR #68: cama ocupada sin PATIENT_ID ---------------------------------------------------------

SIN_PID = [  # (acción, datos sobre la cama 4, que está ocupada sin PATIENT_ID)
    ("DAR_ALTA", {"idCama": "4", "motivoEgreso": "Alta"}),
    ("GUARDAR_IDENTIFICACION", {"idCama": "4", "nombre": "Nombre Corregido Inventado"}),
    ("GUARDAR_METAS", {"idCama": "4", "metas": {"protPulm": True}}),
    ("CONFIRMAR_DISPOSITIVOS", {"idCama": "4"}),
    ("GUARDAR_HISTORIA_ENTREGA", {"idCama": "4", "texto": "Historia inventada", "firma": "KU1"}),
    ("LIMPIAR_CAMA", {"idCama": "4"}),
    ("EQUIPO_FILTRO_FECHA", {"idCama": "4", "k": "hme", "fecha": "2026-12-09"}),
    ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "4", "delta": 1}),
    ("MOVER_A_CAMA_VACIA", {"idOrigen": "4", "idDestino": "3"}),
]


@con_bases
@pytest.mark.parametrize("accion,datos", SIN_PID, ids=[c[0] for c in SIN_PID])
def test_cama_sin_pid_se_opera_con_el_marcador(pantalla, accion, datos):
    """La pantalla manda `sin-pid:<cama>`; el servidor lo acepta solo si la cama sigue ocupada sin PATIENT_ID."""
    antes = _foto()
    r = pantalla.api(accion, {**datos, "patientId": "sin-pid:1"})   # marcador de otra cama
    assert r["ok"] is False and _foto() == antes, r
    assert pantalla.api(accion, {**datos, "patientId": "sin-pid:4"})["ok"] is True


@con_bases
def test_el_marcador_no_vale_si_la_cama_ya_tiene_paciente(pantalla):
    antes = _foto()
    for accion, datos in (("GUARDAR_METAS", {"idCama": "1", "metas": {}}), ("DAR_ALTA", {"idCama": "1"}),
                          ("LIMPIAR_CAMA", {"idCama": "1"}), ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": 1})):
        r = pantalla.api(accion, {**datos, "patientId": "sin-pid:1"})
        assert r["codigo"] == "VALIDACION" and "otro paciente" in r["error"], (accion, r)
    assert _foto() == antes


@con_bases
def test_intercambiar_con_una_cama_sin_pid(pantalla):
    assert pantalla.api("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "4", "patientIdA": A,
                                                "patientIdB": "sin-pid:4"})["ok"] is True
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "4")["PATIENT_ID"] == A


@con_bases
def test_el_marcador_no_vale_en_una_cama_libre(pantalla):
    """H1 de la segunda revisión: la cama 3 está libre (PATIENT_ID vacío); el marcador no la habilita."""
    antes = _foto()
    r = pantalla.api("LIMPIAR_CAMA", {"idCama": "3", "patientId": "sin-pid:3"})
    assert r["ok"] is False, r
    r = pantalla.api("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "3", "patientIdA": A, "patientIdB": "sin-pid:3"})
    assert r["ok"] is False, r
    assert _foto() == antes


@con_bases
def test_marcador_cruzado_en_intercambiar(pantalla):
    """El marcador de la cama 4 en el campo de la cama 1 (con paciente) o al revés no vale."""
    antes = _foto()
    for a, b in (("sin-pid:4", "sin-pid:4"), (A, "sin-pid:1")):
        r = pantalla.api("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "4", "patientIdA": a, "patientIdB": b})
        assert r["ok"] is False, (a, b, r)
    assert _foto() == antes


@con_bases
@pytest.mark.parametrize("pid", ["", "   ", 7, ["x"], {"a": 1}, None, False])
@pytest.mark.parametrize("accion,datos", [("GSA_PEGAR", {"idCama": "1", "valores": {"PH": 7.3}}),
                                          ("GUARDAR_METAS", {"idCama": "1", "metas": {}}),
                                          ("DAR_ALTA", {"idCama": "1", "motivoEgreso": "Alta"})])
def test_pid_hostil_desde_la_pantalla(pantalla, accion, datos, pid):
    antes = _foto()
    r = pantalla.api(accion, {**datos, "patientId": pid})
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    assert _foto() == antes
    # Control: lo que se rechazó fue el pid, no el resto del pedido.
    if accion != "DAR_ALTA":
        assert pantalla.api(accion, {**datos, "patientId": A})["ok"] is True


@con_bases
def test_gas_en_cama_sin_pid_sigue_rechazado(pantalla):
    """Un gas necesita un paciente: el marcador no lo habilita."""
    r = pantalla.api("GSA_PEGAR", {"idCama": "4", "patientId": "sin-pid:4", "valores": {"PH": 7.3}})
    assert r["codigo"] == "VALIDACION"


@con_bases
@pytest.mark.parametrize("accion,datos", [("DAR_ALTA", {"idCama": "3"}), ("GUARDAR_METAS", {"idCama": "3", "metas": {}})])
def test_cama_libre_con_pid_se_rechaza(pantalla, accion, datos):
    antes = _foto()
    assert pantalla.api(accion, {**datos, "patientId": A})["codigo"] == "VALIDACION" and _foto() == antes


@con_bases
@pytest.mark.parametrize("accion", [None, 5, ["DAR_ALTA"], {"a": 1}])
def test_accion_que_no_es_texto_con_cookie(pantalla, accion):
    r = pantalla.api(accion, {"idCama": "1"})
    assert r["ok"] is False


@con_bases
def test_desegresar_un_egreso_sin_pid_con_el_marcador(pantalla):
    """Diego manda el `patientId` de la fila de Archivados (v2/index.html:17694); si el egreso no tenía paciente, el
    adaptador manda `sin-pid:<cama de origen>`, que vale solo para un egreso sin PATIENT_ID."""
    id_archivo = pantalla.api("DAR_ALTA", {"idCama": "4", "patientId": "sin-pid:4",
                                           "motivoEgreso": "Alta"})["data"]["idArchivo"]
    assert pantalla.api("DESEGRESAR", {"idArchivo": id_archivo, "idCama": "4", "patientId": "sin-pid:1",
                                       "motivo": "Motivo inventado"})["codigo"] == "VALIDACION"
    assert pantalla.api("DESEGRESAR", {"idArchivo": id_archivo, "idCama": "4", "patientId": "sin-pid:4",
                                       "motivo": "Motivo inventado"})["ok"] is True


# --- ANULAR_EVENTO desde la pantalla (revisión del PR #75, MEDIO) -----------------------------------------------------
# La pantalla de Diego manda {idCama, turnoKey, tipo, motivo}. Sin el paciente a la vista, una pestaña vieja que mostraba
# a otro paciente anulaba el evento del paciente que la cama tiene ahora. Desde la pantalla el `patientId` es
# obligatorio (pid_pantalla) y el servidor ubica la evolución por ese paciente y la cruza con la cama bajo el candado.

def _evo_con_cambio_de_tubo(cama, pid, id_evo=None):
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": id_evo or f"CAMA_{cama}_2026-12-10-Dia", "ID_CAMA": cama,
                                  "PATIENT_ID": pid, "TURNO_KEY": "2026-12-10-Dia", "FECHA": "2026-12-10",
                                  "TURNO": "Dia", "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "TOT_CAMBIO": True,
                                  "TOT_CAMBIO_MOTIVO": "Inventado", "PROC_JSON": '["CAMBIO TOT"]'})


ANULAR = {"idCama": "1", "turnoKey": "2026-12-10-Dia", "tipo": "cambio_tot", "motivo": "Duplicado"}


def _sin_copia_de_anulacion():
    return not any(f.get("ACCION") == "ANULAR_EVENTO_COPIA" for f in repo.leer("AUDIT_LOG"))


@con_bases
@pytest.mark.parametrize("pids", [{}, {"patientId": ""}, {"patientId": "   "}, {"patientId": B},
                                  {"patientId": "pid-de-una-pestana-vieja"}, {"patientId": 7},
                                  {"patientId": [A]}, {"patientId": {"a": A}}, {"patientId": None}],
                         ids=["ausente", "vacio", "blancos", "el-de-otra-cama", "desconocido", "numero", "lista",
                              "objeto", "nulo"])
def test_desde_la_pantalla_anular_evento_sin_el_paciente_de_la_cama_no_escribe(pantalla, pids):
    _evo_con_cambio_de_tubo("1", A)
    _evo_con_cambio_de_tubo("2", B)   # B también tiene evolución en ese turno (otra cama)
    antes = _foto()
    r = pantalla.api("ANULAR_EVENTO", {**ANULAR, **pids})
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    assert _foto() == antes and _sin_copia_de_anulacion()
    # Control: con el paciente que la cama tiene, anula.
    assert pantalla.api("ANULAR_EVENTO", {**ANULAR, "patientId": A})["ok"] is True


@con_bases
def test_desde_la_pantalla_anular_evento_de_una_pestana_vieja_no_toca_al_paciente_nuevo(pantalla):
    """La pestaña mostraba a A en la cama 1; A se fue y la cama 1 tiene ahora a B, con evolución en el mismo turno.
    Anular desde la pestaña vieja (paciente A) no toca el evento de B."""
    _evo_con_cambio_de_tubo("1", A, "EVO_A_INVENTADA")
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "2", {"OCUPADA": False, "PATIENT_ID": ""})
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"PATIENT_ID": B})
    _evo_con_cambio_de_tubo("1", B)
    antes = _foto()
    r = pantalla.api("ANULAR_EVENTO", {**ANULAR, "patientId": A})
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    assert _foto() == antes and _sin_copia_de_anulacion()
    assert pantalla.api("ANULAR_EVENTO", {**ANULAR, "patientId": B})["ok"] is True   # control


@con_bases
def test_desde_la_pantalla_anular_evento_de_un_paciente_egresado_no_escribe(pantalla):
    """Revisión 2 del PR #75: A tenía la evolución con el evento y ya egresó (la evolución pasó al archivo); la pestaña
    vieja manda A. No se anula nada, ni en el archivo ni en la cama."""
    _evo_con_cambio_de_tubo("1", A)
    assert pantalla.api("DAR_ALTA", {"idCama": "1", "patientId": A, "motivoEgreso": "Alta"})["ok"] is True
    antes = _foto()
    r = pantalla.api("ANULAR_EVENTO", {**ANULAR, "patientId": A})
    assert r["ok"] is False, r
    assert _foto() == antes and _sin_copia_de_anulacion()
