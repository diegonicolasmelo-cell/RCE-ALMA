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
         "MOVIMIENTOS_STOCK")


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
        assert "otro paciente" in r["error"], r["error"]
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
