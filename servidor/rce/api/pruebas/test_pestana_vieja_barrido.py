"""Barrido sistemático de la «pestaña vieja» sobre TODAS las escrituras del registro y del celular (ver
`PESTANA_VIEJA.md`, la tabla acciones × resultado, en esta misma carpeta). Todo inventado (@inventado.test).

El caso, el mismo para cada acción: P1 está en la cama 1 con datos (evolución del turno con un cambio de tubo, anexo,
hito, medición, evento y control del celular, stock asignado); P1 egresa; P2 ingresa a la misma cama 1. Una pestaña (o
un celular) que todavía muestra a P1 manda la acción con lo que tenía a la vista:
  (a) sin el campo del paciente, (b) con el campo en blanco, (c) con el paciente P1,
  (d) con el id (evolución, anexo, medición, evento, control, egreso) de P1, cuando la acción lo usa.
Por la pantalla (cookie de sesión) van las cuatro. Por el `token` del cuerpo van (c) y (d): ahí el paciente es
opcional por diseño (paridad con Diego, puerta de ensayo; `rce/api/pid_pantalla.py`), así que (a) y (b) no se piden.

Lo esperado: rechazo sin escribir nada (foto de las hojas antes y después; AUDIT_LOG fuera, porque el rechazo deja su
fila `<ACCION>_RECHAZADO`). Lo que escribe sobre P2 o revive algo de P1 es un DEFECTO: queda marcado
`xfail(strict=True)` en DEFECTOS, sin arreglarse aquí; el día que se arregle, la prueba pasa y obliga a quitar la marca.
Cada acción tiene además un control: con el paciente que la cama tiene ahora (P2) la misma petición sí escribe, así
el rechazo se debe al paciente y no a una petición mal armada.

Se corre en dos escenarios: P2 recién ingresado (sin evolución en el turno) y P2 con su evolución del turno ya
guardada (con un cambio de tubo propio)."""
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest
from django.contrib.auth.hashers import make_password
from django.test import Client

from movil.models import Credencial
from rce import esquema
from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import coordinacion, coordinacion_edicion, coordinacion_movil, js, kaptus_acciones, kaptus_lote, repo

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)   # 12:00 en Santiago, turno Día 2026-12-10-Dia
TK = "2026-12-10-Dia"
PIN = "4321"
COORD = "coord-token-inventado-barrido"
RUT_P1 = "22222222-2"
# Lo de P1 que una pestaña vieja puede nombrar por su id (d).
PROC_P1 = "proc-p1-inventado"
HITO_P1 = "hito-p1-inventado"
EVAL_P1 = "eval-p1-inventado"
KEV_P1 = "kev-p1-inventado"
KCTL_P1 = "kctl-p1-inventado"
KEV_P1_ANULADO = "kev-p1-anulado-inventado"
GSA_P1 = "gsa-p1-inventado"

# Todas las hojas del RCE menos AUDIT_LOG (el rechazo deja su fila `<ACCION>_RECHAZADO`).
with open(Path(esquema.__file__).with_name("esquema_rce.json"), encoding="utf-8") as _f:
    HOJAS = tuple(h for h in sorted(json.load(_f)["hojas"]) if h != "AUDIT_LOG")


def _foto() -> dict:
    return {h: json.dumps(repo.leer(h), default=str, sort_keys=True) for h in HOJAS}


def _cambio(antes: dict, despues: dict) -> list:
    """Las hojas que cambiaron (para el mensaje de la prueba)."""
    return [h for h in HOJAS if antes[h] != despues[h]]


class Escenario:
    nombre = p1 = p2 = p3 = id_archivo = evo_p1 = ""


ESCENARIOS = ("p2-sin-evolucion", "p2-con-evolucion", "p1-sin-evolucion-del-turno", "p1-trasladado")


@pytest.fixture(params=ESCENARIOS)
def escenario(request, db, sesion, pedir, monkeypatch):
    """P1 en la cama 1 con datos → alta de P1 → ingreso de P2 en la cama 1. P3 ocupa la cama 2 (INTERCAMBIAR).
    - p2-sin-evolucion: P1 tiene su evolución del turno de hoy; P2 recién ingresado, sin evolución.
    - p2-con-evolucion: además P2 ya guardó su evolución del turno (con un cambio de tubo propio).
    - p1-sin-evolucion-del-turno: la última evolución de P1 (con su anexo) es del turno anterior.
    - p1-trasladado: en vez del alta, P1 se traslada a la cama 3 (sus datos siguen vivos, con ID_CAMA 1) y P2 ingresa
      a la cama 1 en el mismo turno."""
    e = Escenario()
    e.nombre = request.param
    tk1 = TK if request.param != "p1-sin-evolucion-del-turno" else "2026-12-09-Noche"
    f1, t1 = tk1[:10], tk1[11:]
    for i in range(1, 5):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.insertar("STOCK_EQUIPOS", {"ID_STOCK": "STK-1", "NOMBRE": "Aerogen", "CANTIDAD": 10, "ACTIVO": True,
                                    "ASIGNACION_JSON": "{}"})
    repo.insertar("VENTILADORES", {"ID_VM": "VM-1", "NOMBRE": "Servo 1", "CATEGORIA": "VM", "UBIC_TIPO": "CAMA",
                                   "UBIC_DETALLE": "1", "ACTIVO": True, "ESTADO": "Operativo", "EN_USO": True})
    repo.insertar("VENTILADORES", {"ID_VM": "VM-2", "NOMBRE": "Servo 2", "CATEGORIA": "VM", "UBIC_TIPO": "BODEGA",
                                   "ACTIVO": True, "ESTADO": "Operativo"})
    ayer = AHORA - timedelta(days=1)
    r = pedir("INGRESAR_PACIENTE", {"idCama": "1", "nombre": "Paciente Uno Inventado", "rut": RUT_P1,
                                    "firmaKine": "KU1", "viaAerea": "TOT", "soporte": "VM"}, token=sesion, ahora=ayer)
    assert r["ok"], r
    e.p1 = r["data"]["patientId"]
    r = pedir("INGRESAR_PACIENTE", {"idCama": "2", "nombre": "Paciente Tres Inventado", "firmaKine": "KU1",
                                    "codHospital": "CP-INV-3"},
              token=sesion, ahora=ayer)
    assert r["ok"], r
    e.p3 = r["data"]["patientId"]
    # Datos de P1 en el turno de hoy.
    e.evo_p1 = "CAMA_1_" + tk1
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": e.evo_p1, "ID_CAMA": "1", "PATIENT_ID": e.p1, "TURNO_KEY": tk1,
                                  "FECHA": f1, "TURNO": t1, "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM",
                                  "TOT_CAMBIO": True, "TOT_CAMBIO_MOTIVO": "Inventado", "PROC_JSON": '["CAMBIO TOT", "IMT"]',
                                  "PLAN_FIRMA_KINE": "KU1"})
    repo.insertar("PROCEDIMIENTOS", {"ID_PROC": PROC_P1, "ID_EVOLUCION": e.evo_p1, "ID_CAMA": "1", "PATIENT_ID": e.p1,
                                     "FECHA": f1, "TURNO": t1, "TIPO_PROC": "anexo", "NOMBRE_PROC": "IMT",
                                     "TIMESTAMP": "2026-12-10 10:00:00"})
    repo.insertar("TIMELINE", {"ID_HITO": HITO_P1, "ID_CAMA": "1", "PATIENT_ID": e.p1, "FECHA": f1,
                               "TURNO": t1, "TIPO": "anexo", "TEXTO": "🔧 IMT (anexo)",
                               "TIMESTAMP": "2026-12-10 10:00:00"})
    repo.insertar("EVALUACIONES", {"ID_EVAL": EVAL_P1, "PATIENT_ID": e.p1, "ID_CAMA": "1", "FECHA": "2026-12-10",
                                   "TURNO": "Dia", "ESCALA": "MRC", "TOTAL": "40", "ITEMS_JSON": "", "FIRMA": "KU1",
                                   "ORIGEN": "tarjeta", "ID_EVOLUCION": "", "ANULADA": False,
                                   "TIMESTAMP": "2026-12-10 10:00:00"})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": KEV_P1, "ID_CAMA": "1", "PATIENT_ID": e.p1, "FECHA": "2026-12-10",
                                     "TURNO": "Dia", "TURNO_KEY": TK, "HORA": "2026-12-10 10:00", "CODIGO": "ASPIRACION",
                                     "FIRMA": "KU1", "ESTADO": "vigente", "DATOS_JSON": "{}",
                                     "RECIBIDO_EN": "2026-12-10 10:01"})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": KEV_P1_ANULADO, "ID_CAMA": "1", "PATIENT_ID": e.p1,
                                     "FECHA": "2026-12-10", "TURNO": "Dia", "TURNO_KEY": TK, "HORA": "2026-12-10 09:00",
                                     "CODIGO": "KTM", "FIRMA": "KU1", "ESTADO": "anulado", "DATOS_JSON": "{}",
                                     "RECIBIDO_EN": "2026-12-10 09:01"})
    repo.insertar("GSA_IMPORTADAS", {"ID_GSA": GSA_P1, "ID_CAMA": "1", "PATIENT_ID": e.p1, "FECHA": "2026-12-10",
                                     "HORA": "09:30", "PH": 7.35, "ESTADO": "ok"})
    repo.insertar("KAPTUS_CONTROLES", {"ID_CONTROL": KCTL_P1, "ID_CAMA": "1", "PATIENT_ID": e.p1,
                                       "FECHA": "2026-12-10", "TURNO": "Dia", "TURNO_KEY": TK,
                                       "HORA_TOMA": "2026-12-10 10:00", "FIRMA": "KU1", "ESTADO": "vigente",
                                       "DATOS_JSON": "{}", "RECIBIDO_EN": "2026-12-10 10:01"})
    assert pedir("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": 1, "patientId": e.p1}, token=sesion,
                 ahora=AHORA - timedelta(hours=2))["ok"]
    # Alta de P1 a las 11:00 (o su traslado a la cama 3) e ingreso de P2 a las 11:30 (Santiago), en la misma cama 1.
    if request.param == "p1-trasladado":
        r = pedir("MOVER_A_CAMA_VACIA", {"idOrigen": "1", "idDestino": "3", "patientId": e.p1}, token=sesion,
                  ahora=AHORA - timedelta(hours=1))
        assert r["ok"], r
    else:
        r = pedir("DAR_ALTA", {"idCama": "1", "patientId": e.p1, "motivoEgreso": "Alta"}, token=sesion,
                  ahora=AHORA - timedelta(hours=1))
        assert r["ok"], r
        e.id_archivo = r["data"]["idArchivo"]
    r = pedir("INGRESAR_PACIENTE", {"idCama": "1", "nombre": "Paciente Dos Inventado", "firmaKine": "KU1",
                                    "codHospital": "CP-INV-2",
                                    "viaAerea": "TOT", "soporte": "VM"}, token=sesion,
              ahora=AHORA - timedelta(minutes=30))
    assert r["ok"], r
    e.p2 = r["data"]["patientId"]
    assert e.p2 != e.p1
    if request.param == "p2-con-evolucion":
        r = pedir("GUARDAR_EVOLUCION", {"ID_CAMA": "1", "TURNO_KEY": TK, "PLAN_FIRMA_KINE": "KU1", "PATIENT_ID": e.p2,
                                        "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "TOT_CAMBIO": True,
                                        "TOT_CAMBIO_MOTIVO": "Inventado P2"}, token=sesion, ahora=AHORA)
        assert r["ok"], r
    # La coordinación sin pasar por la clave (no es lo que se prueba).
    real = coordinacion.exigir_sesion

    def exigir(token, ahora, persona, permitir_temporal=False):
        if token == COORD:
            return {"ok": True, "firma": "COORD-INV"}
        return real(token, ahora, persona, permitir_temporal)

    for modulo in (coordinacion, coordinacion_edicion, coordinacion_movil):
        monkeypatch.setattr(modulo, "exigir_sesion", exigir, raising=False)
    return e


@pytest.fixture
def pantalla(escenario, settings, monkeypatch):
    """Un navegador con la sesión de pantalla de KINE (cookie)."""
    from tens import reloj
    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    settings.MOVIL_PIMIENTA = "pimienta-inventada"
    repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Inventada"})
    Credencial.objects.create(correo=KINE, pin_hash=make_password(PIN + "pimienta-inventada"))
    c = Client()
    r = c.post("/rce/ingreso", data=json.dumps({"correo": KINE, "pin": PIN}), content_type="text/plain")
    assert r.json()["ok"] is True

    def api(accion, datos):
        r = c.post("/rce/api", data=json.dumps({"accion": accion, "datos": datos, "token": ""}),
                   content_type="text/plain;charset=utf-8", HTTP_X_RCE_USO="1", HTTP_X_RCE_PERSONA=KINE)
        assert r.status_code == 200
        return r.json()

    return api


# --- Las acciones del registro que tocan al paciente de una cama --------------------------------------------------------
# (acción, datos base (función del escenario), campo del paciente o None, datos de (d) o None)
_SIN = object()

ACCIONES = {
    "DAR_ALTA": (lambda e: {"idCama": "1", "motivoEgreso": "Alta"}, "patientId", None),
    "GUARDAR_IDENTIFICACION": (lambda e: {"idCama": "1", "nombre": "Nombre Corregido Inventado"}, "patientId", None),
    "GUARDAR_METAS": (lambda e: {"idCama": "1", "metas": {"protPulm": True}}, "patientId", None),
    "CONFIRMAR_DISPOSITIVOS": (lambda e: {"idCama": "1", "fecha": "2026-12-09"}, "patientId", None),
    "GUARDAR_HISTORIA_ENTREGA": (lambda e: {"idCama": "1", "texto": "Historia inventada", "firma": "KU1"},
                                 "patientId", None),
    "LIMPIAR_CAMA": (lambda e: {"idCama": "1"}, "patientId", None),
    "EQUIPO_FILTRO_FECHA": (lambda e: {"idCama": "1", "k": "hme", "fecha": "2026-12-09"}, "patientId", None),
    "ASIGNAR_STOCK": (lambda e: {"id": "STK-1", "idCama": "1", "delta": 1}, "patientId", None),
    "MOVER_A_CAMA_VACIA": (lambda e: {"idOrigen": "1", "idDestino": "4"}, "patientId", None),
    "INTERCAMBIAR_CAMAS": (lambda e: {"idCamaA": "1", "idCamaB": "2", "patientIdB": e.p3}, "patientIdA", None),
    "GSA_PEGAR": (lambda e: {"idCama": "1", "fecha": "2026-12-10", "hora": "11:45", "valores": {"PH": 7.31}},
                  "patientId", None),
    "ANULAR_EVENTO": (lambda e: {"idCama": "1", "turnoKey": TK, "tipo": "cambio_tot", "motivo": "Duplicado"},
                      "patientId", None),
    "GUARDAR_EVOLUCION": (lambda e: {"ID_CAMA": "1", "TURNO_KEY": TK, "PLAN_FIRMA_KINE": "KU1",
                                     "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "TEXTO_GENERADO": "Evolución de P1"},
                          "PATIENT_ID", lambda e: {"ID_EVOLUCION": e.evo_p1, "PATIENT_ID": e.p1}),
    "AGREGAR_HITO": (lambda e: {"idCama": "1", "texto": "Hito inventado de P1"}, "patientId", None),
    "ANEXAR_EVENTO": (lambda e: {"idCama": "1", "turnoKey": TK, "tipo": "otro", "detalle": "Evento inventado de P1"},
                      "patientId", None),
    "EVAL_REGISTRAR": (lambda e: {"idCama": "1", "escala": "MRC", "total": 44, "firma": "KU1"}, "patientId",
                       lambda e: {"anulaId": EVAL_P1, "patientId": e.p1}),
    "EPISODIO_ESCALA": (lambda e: {"idCama": "1", "escala": "ECF", "valor": 4, "firma": "KU1"}, "patientId", None),
    "COORD_CORREGIR": (lambda e: {"token": COORD, "idCama": "1", "cambios": {"DIAGNOSTICO": "Diagnóstico de P1"}},
                       "patientId", None),
    # Sin campo de paciente: solo (a) y (d).
    "INGRESAR_PACIENTE": (lambda e: {"idCama": "1", "nombre": "Paciente Uno Inventado", "firmaKine": "KU1",
                                         "codHospital": "CP-INV-1"}, None, None),
    "DESEGRESAR": (lambda e: {"idArchivo": e.id_archivo, "idCama": "1", "motivo": "Motivo inventado"},
                   "patientId", lambda e: {"patientId": e.p1}),
    "ANULAR_ANEXO": (lambda e: {"idProc": PROC_P1}, None, lambda e: {}),   # (d) sin clave de coordinación
}


VARIANTES = {
    "a": lambda e, campo: {},
    "b": lambda e, campo: {campo: ""},
    "c": lambda e, campo: {campo: e.p1},
}

# (acción, variante, puerta) → (el defecto, escenarios donde aparece o None = todos). Puerta: "pantalla" (cookie) o
# "token" (cuerpo). NO se arreglan aquí: cuando se arreglen, la prueba pasa y xfail(strict) obliga a quitar la marca.
# Los 12 defectos de la pantalla de este barrido (GUARDAR_EVOLUCION, AGREGAR_HITO, EVAL_REGISTRAR, EPISODIO_ESCALA,
# ANEXAR_EVENTO y COORD_CORREGIR en (a) y (b)) se cerraron en fix/pestana-vieja-defectos: el paciente pasó a ser
# obligatorio desde la pantalla (pid_pantalla.CAMPOS). Un defecto nuevo vuelve a anotarse aquí, en xfail(strict).
DEFECTOS: dict = {}


def _casos():
    for esc in ESCENARIOS:
        for accion, (base, campo, d) in ACCIONES.items():
            for puerta in ("pantalla", "token"):
                if campo is None:
                    variantes = ["a"] if puerta == "pantalla" else []
                else:
                    variantes = ["a", "b", "c"] if puerta == "pantalla" else ["c"]
                if accion == "COORD_CORREGIR":   # (c) va al egreso de P1, por diseño: test_coordinacion_por_id_…
                    variantes = [v for v in variantes if v != "c"]
                if d is not None:
                    variantes.append("d")
                for v in variantes:
                    marca = DEFECTOS.get((accion, v, puerta))
                    marks = []
                    if marca and (marca[1] is None or esc in marca[1]):
                        marks = [pytest.mark.xfail(strict=True, reason="pestaña vieja: " + marca[0])]
                    yield pytest.param(esc, accion, v, puerta, id=f"{esc}-{accion}-{v}-{puerta}", marks=marks)


def _datos(e, accion, variante):
    base, campo, d = ACCIONES[accion]
    datos = base(e)
    if variante == "d":
        return {**datos, **d(e)}
    if campo is None:
        return datos
    return {**datos, **VARIANTES[variante](e, campo)}


@con_bases
@pytest.mark.parametrize("escenario,accion,variante,puerta", list(_casos()), indirect=["escenario"])
def test_pestana_vieja_no_escribe(escenario, pantalla, pedir, sesion, accion, variante, puerta):
    e = escenario
    datos = _datos(e, accion, variante)
    antes = _foto()
    if puerta == "pantalla":
        r = pantalla(accion, datos)
    else:
        r = pedir(accion, datos, token=sesion, ahora=AHORA)
    assert r["ok"] is False, (f"{accion} ({variante}, {puerta}) aceptó la pestaña vieja y escribió en "
                              f"{_cambio(antes, _foto())}")
    despues = _foto()
    assert despues == antes, f"{accion} ({variante}, {puerta}) escribió aunque rechazó: {_cambio(antes, despues)}"


# --- GUARDAR_EVOLUCION en modo ingreso sobre una cama que ya está ocupada (M1 de la revisión del PR #79) ------------
# El formulario de ingreso se abrió con la cama 1 libre (la pantalla manda ES_INGRESO verdadero y no tiene paciente);
# mientras tanto P2 ingresó. Sin paciente, la pestaña vieja quedaba exenta del pid (pid_pantalla._exige) y, como sobre
# una cama ocupada ES_INGRESO no cuenta, la evolución se escribía sobre P2. Variantes: sin PATIENT_ID (a), en blanco
# (b) y de solo espacios (s).
INGRESO_VIEJO = {"a": {}, "b": {"PATIENT_ID": ""}, "s": {"PATIENT_ID": "  \t"}}


def _ingreso(cama="1"):
    return {"ID_CAMA": cama, "TURNO_KEY": TK, "PLAN_FIRMA_KINE": "KU1", "ES_INGRESO": True,
            "PAC_NOMBRE": "Paciente Cuatro Inventado", "PAC_COD_HOSPITAL": "CP-INV-4", "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM",
            "TEXTO_GENERADO": "Ingreso abierto con la cama libre"}


@con_bases
@pytest.mark.parametrize("variante", list(INGRESO_VIEJO))
def test_ingreso_de_pestana_vieja_sobre_cama_ocupada_no_escribe(escenario, pantalla, variante):
    antes = _foto()
    r = pantalla("GUARDAR_EVOLUCION", {**_ingreso(), **INGRESO_VIEJO[variante]})
    assert r["ok"] is False, f"el ingreso ({variante}) escribió sobre P2: {_cambio(antes, _foto())}"
    assert "recarga" in r["error"], r
    assert _foto() == antes, f"escribió aunque rechazó: {_cambio(antes, _foto())}"


@con_bases
def test_ingreso_real_sobre_cama_libre_sigue_escribiendo(escenario, pantalla):
    """Control: el mismo formulario de ingreso sobre una cama LIBRE (la 4) registra al paciente nuevo."""
    r = pantalla("GUARDAR_EVOLUCION", _ingreso("4"))
    assert r["ok"] is True, r
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "4")
    pid = js.recortar(js.texto(cama.get("PATIENT_ID")))
    assert js.verdad(cama.get("OCUPADA")) and pid and pid not in (escenario.p1, escenario.p2), cama


CONTROL = [a for a, (_, campo, _d) in ACCIONES.items() if campo is not None and a != "DESEGRESAR"]


@con_bases
@pytest.mark.parametrize("accion", CONTROL)
def test_control_con_el_paciente_de_la_cama_escribe(escenario, pantalla, accion):
    """La misma petición con el paciente que la cama tiene ahora (P2) sí escribe: el rechazo de arriba es por el
    paciente, no por una petición mal armada."""
    e = escenario
    base, campo, _ = ACCIONES[accion]
    if accion == "ANULAR_EVENTO" and not any(f["PATIENT_ID"] == e.p2 for f in repo.leer("EVOLUCIONES")):
        pytest.skip("sin evolución de P2 no hay evento que anular")
    antes = _foto()
    r = pantalla(accion, {**base(e), campo: e.p2})
    assert r["ok"] is True, r
    assert _foto() != antes


# --- Coordinación: va por el id que la pantalla tenía a la vista (P1), nunca a P2 -------------------------------------

def _de_p2(e) -> str:
    """Todas las filas de P2 (en cualquier hoja) y la cama 1: lo que una corrección de P1 no puede tocar."""
    filas = {h: [f for f in repo.leer(h) if js.texto(f.get("PATIENT_ID", "")) == e.p2] for h in HOJAS}
    return json.dumps({"filas": filas, "cama1": repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")}, default=str,
                      sort_keys=True)


POR_ID = {
    # COORD_CORREGIR con el patientId de P1: corrige el egreso archivado de P1 (lo que la pantalla mostraba).
    "COORD_CORREGIR-c": ("COORD_CORREGIR", lambda e: {"token": COORD, "patientId": e.p1, "idCama": "1",
                                                      "cambios": {"DIAGNOSTICO": "Diagnóstico de P1"}},
                         "ARCHIVO_PACIENTES"),
    # COORD_CORREGIR_EVENTO con el idEvento de P1: anula ese evento del celular de P1.
    "COORD_CORREGIR_EVENTO-d": ("COORD_CORREGIR_EVENTO", lambda e: {"token": COORD, "idEvento": KEV_P1,
                                                                   "anular": True, "motivo": "Duplicado inventado"},
                                "KAPTUS_EVENTOS"),
    # Las 5 COORD_* de escritura del PR #76 (0b22283), por el id del registro de P1 que la sábana mostraba.
    "COORD_ANULAR_CONTROL-d": ("COORD_ANULAR_CONTROL", lambda e: {"token": COORD, "idControl": KCTL_P1,
                                                                 "motivo": "Duplicado inventado"},
                               "KAPTUS_CONTROLES KAPTUS_EVENTOS"),
    "COORD_CORREGIR_VALOR-d": ("COORD_CORREGIR_VALOR", lambda e: {"token": COORD, "idControl": KCTL_P1,
                                                                 "cambios": {"KAP_FC": 90}, "motivo": "Mal digitado"},
                               "KAPTUS_CONTROLES KAPTUS_EVENTOS"),
    "COORD_RESTAURAR_EVENTO-d": ("COORD_RESTAURAR_EVENTO", lambda e: {"token": COORD, "idEvento": KEV_P1_ANULADO,
                                                                     "motivo": "Restaurado inventado"},
                                 "KAPTUS_EVENTOS"),
    "COORD_ANULAR_GSA-d": ("COORD_ANULAR_GSA", lambda e: {"token": COORD, "idGsa": GSA_P1,
                                                         "motivo": "Duplicado inventado"}, "GSA_IMPORTADAS"),
}


@con_bases
@pytest.mark.parametrize("caso", list(POR_ID))
def test_coordinacion_por_id_va_a_p1_y_no_toca_a_p2(escenario, pantalla, caso):
    accion, datos, hoja = POR_ID[caso]
    e = escenario
    if e.nombre == "p1-trasladado" and caso == "COORD_CORREGIR-c":
        hoja = "CAMAS_ESTADO"
    antes, p2 = _foto(), _de_p2(e)
    r = pantalla(accion, datos(e))
    assert r["ok"] is True, r
    despues = _foto()
    assert _cambio(antes, despues) == hoja.split(), _cambio(antes, despues)
    assert _de_p2(e) == p2
    if e.nombre == "p1-trasladado":   # P1 sigue hospitalizado en la cama 3: su ficha viva es la que se corrige
        assert caso != "COORD_CORREGIR-c" or repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["DIAGNOSTICO"]
    else:
        assert not any(js.texto(c.get("PATIENT_ID", "")) == e.p1 for c in repo.leer("CAMAS_ESTADO"))   # P1 no revive


@con_bases
def test_anular_anexo_de_p1_con_coordinacion_no_toca_a_p2(escenario, pantalla):
    """ANULAR_ANEXO va por el idProc de P1: sin clave de coordinación se rechaza (variante d de la matriz); con ella,
    o se rechaza (la evolución de P1 está en el archivo) o borra el anexo de P1, nunca algo de P2 ni la cama."""
    e = escenario
    p2 = _de_p2(e)
    pantalla("ANULAR_ANEXO", {"idProc": PROC_P1, "coordToken": COORD})
    assert _de_p2(e) == p2
    assert e.nombre == "p1-trasladado" or not any(js.texto(c.get("PATIENT_ID", "")) == e.p1
                                                  for c in repo.leer("CAMAS_ESTADO"))


# --- «No aplica»: acciones que no son de un paciente ----------------------------------------------------------------
# Se corren después del alta de P1 y el ingreso de P2 en la cama 1: no tocan ninguna hoja de paciente.
HOJAS_DE_PACIENTE = ("CAMAS_ESTADO", "ARCHIVO_PACIENTES", "EVOLUCIONES", "EVOLUCIONES_ARCHIVO", "TIMELINE",
                     "PROCEDIMIENTOS", "EVALUACIONES", "GSA_IMPORTADAS", "KAPTUS_CONTROLES", "KAPTUS_EVENTOS",
                     "REINTUBACIONES")

NO_APLICA = [
    ("SET_BANNER", {"tab": "G", "valor": "degradado-inventado"}),
    ("AGREGAR_FASE", {"nombre": "Fase inventada"}),
    ("PLANTILLA_GUARDAR", {"nombre": "Plantilla inventada", "cuerpo": "Texto inventado", "caso": "general"}),
    ("PLANTILLA_RETIRAR", {"id": "plantilla-inexistente"}),
    ("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": "KU1"}),
    ("SET_SUGERENCIA_ESTADO", {"id": "sug-inexistente", "estado": "hecha"}),
    ("COORD_AVISO", {"token": COORD, "texto": "Cama 1: aviso inventado"}),
    ("COORD_CAMBIAR_CLAVE", {"usuario": "coord.inventada", "actual": "x", "nueva": "y"}),
    ("COORD_PEDIR_CODIGO", {"usuario": "coord.inventada"}),
    ("COORD_RECUPERAR", {"usuario": "coord.inventada", "codigo": "000000"}),
    ("COORD_RESTABLECER", {"token": COORD, "usuario": "coord.inventada"}),
    ("COORD_PIN_RESTABLECER", {"token": COORD, "correo": "nadie@inventado.test"}),
    ("GUARDAR_VENTILADOR", {"id": "VM-2", "nombre": "Servo 2", "obs": "nota inventada"}),
    ("MOVER_VENTILADOR", {"idVm": "VM-2", "tipo": "PASILLO"}),
    ("MOVER_VENTILADORES_LOTE", {"movimientos": [{"idVm": "VM-2", "tipo": "BODEGA"}]}),
    ("BAJA_VENTILADOR", {"idVm": "VM-2"}),
    ("REGISTRAR_FALLA_VM", {"idVm": "VM-1", "descripcion": "Fuga inventada"}),
    ("EQUIPO_EN_USO", {"idVm": "VM-1", "enUso": False}),
    ("EQUIPO_CHECK", {"idCama": "1", "marcar": True}),
    ("GUARDAR_STOCK", {"id": "STK-1", "nombre": "Aerogen", "obs": "nota inventada"}),
    ("AJUSTAR_STOCK", {"id": "STK-1", "delta": 1, "motivo": "Inventado"}),
    ("ASIGNAR_STOCK", {"id": "STK-1", "idCama": "1", "delta": -1}),   # devolver: la unidad es de la cama
    ("GUARDAR_ENTREGA_TURNO", {"fecha": "2026-12-10", "turno": "Dia", "kineRecibe": "KD2", "idCamas": ["1"],
                               "resumen": {"ocupadas": 2}, "notas": "Nota inventada"}),
    # Une dos estadías del celular (MOVIL_EPISODIOS, por id): no es la cama ni el paciente del RCE.
    ("COORD_MOVIL_UNIR", {"token": COORD, "origen": "ep-inventado-a", "destino": "ep-inventado-b"}),
    ("SET_ASIGNACION_TURNO", {"key": TK, "data": "{\"team\":[\"KU1\"],\"assign\":{\"1\":\"KU1\"}}"}),
]
NO_APLICA_ESCRIBE = {"SET_BANNER", "AGREGAR_FASE", "GUARDAR_SUGERENCIA", "GUARDAR_VENTILADOR", "MOVER_VENTILADOR",
                     "MOVER_VENTILADORES_LOTE", "BAJA_VENTILADOR", "REGISTRAR_FALLA_VM", "EQUIPO_EN_USO",
                     "EQUIPO_CHECK", "GUARDAR_STOCK", "AJUSTAR_STOCK", "ASIGNAR_STOCK", "GUARDAR_ENTREGA_TURNO",
                     "SET_ASIGNACION_TURNO"}


@con_bases
@pytest.mark.parametrize("accion,datos", NO_APLICA, ids=[a for a, _ in NO_APLICA])
def test_no_aplica_no_toca_hojas_de_paciente(escenario, pantalla, accion, datos):
    antes = {h: json.dumps(repo.leer(h), default=str, sort_keys=True) for h in HOJAS_DE_PACIENTE}
    r = pantalla(accion, datos)
    if accion in NO_APLICA_ESCRIBE:   # escribe de verdad (la prueba no pasa por un rechazo cualquiera)
        assert r["ok"] is True, r
    assert {h: json.dumps(repo.leer(h), default=str, sort_keys=True) for h in HOJAS_DE_PACIENTE} == antes


def test_el_barrido_cubre_todas_las_escrituras():
    """Cada acción de ESCRITURAS (también las 5 COORD_* de escritura del PR #76) está en la matriz, en «por id» o en
    «no aplica»: una escritura nueva sin clasificar hace fallar esta prueba."""
    from rce.api import solo_lectura
    cubiertas = set(ACCIONES) | {a for a, _d, _h in POR_ID.values()} | {a for a, _ in NO_APLICA}
    assert set(solo_lectura.ESCRITURAS) - cubiertas == set()
    assert set(solo_lectura.MOVIL_ESCRITURAS) - set(CELULAR_CLASIFICADAS) == set()


# --- El celular (enlace Kaptus): lo que llega del celular sobre una cama ------------------------------------------------
# Se prueba el lado del RCE del enlace (rce.logica.kaptus_acciones / kaptus_lote): movil/acciones.py solo reenvía. Un
# celular «viejo» todavía cree que en la cama 1 está P1: o no manda el pid (a), o lo manda en blanco (b), o manda P1
# (c), o reenvía un registro de P1 que ya estaba guardado (d).
def _pid(e, v):
    # (e…) solo para ingresoRce: sin pid pero con la hora de ingreso de P1 en el celular, que la app siempre manda
    # (`ts` = ingresadoEn del episodio, src/celular/ingresoRce.tsx): (e) una app anterior, sin pidVisto; (ev) con P1 a
    # la vista; (el) el formulario se abrió con la cama libre; (ex) un pidVisto que no es nada.
    ts = {"ts": "2026-12-09 12:00"}
    return {"a": {}, "b": {"pid": ""}, "c": {"pid": e.p1}, "d": {"pid": e.p1}, "e": ts, "ev": {**ts, "pidVisto": e.p1},
            "el": {**ts, "pidVisto": "libre"}, "ex": {**ts, "pidVisto": "cualquiera"}}[v]


def _control_tardio(e, v):
    """Un control tomado a P1 a las 10:30 (antes del alta) que el celular sube tarde."""
    id_ = KCTL_P1 if v == "d" else "kctl-tardio-0001"
    return kaptus_lote.desde_servidor([{"id": id_, "tipo": "CONTROL", "cama": 1, "horaToma": "2026-12-10 10:30",
                                        "autor": KINE, "datos": {"KAP_FC": 88}, **_pid(e, v)}], ahora=AHORA)


def _evento_tardio(e, v):
    id_ = KEV_P1 if v == "d" else "kev-tardio-0001"
    return kaptus_lote.desde_servidor([{"id": id_, "tipo": "EVENTO", "evento": "KTM", "cama": 1,
                                        "horaToma": "2026-12-10 10:30", "autor": KINE, **_pid(e, v)}], ahora=AHORA)


CELULAR = {
    "ingresoRce": lambda e, v: kaptus_acciones.ingreso({"cama": 1, "rut": RUT_P1, "nombre": "Paciente Uno Inventado",
                                                        "autor": KINE, **_pid(e, v)}, ahora=AHORA),
    "egresoRce": lambda e, v: kaptus_acciones.egreso({"cama": 1, "destino": "Sala", "autor": KINE, **_pid(e, v)},
                                                     ahora=AHORA),
    "guardarHistoria": lambda e, v: kaptus_acciones.guardar_historia(
        {"cama": 1, "texto": "Historia de P1 dictada en el celular", "autor": KINE, **_pid(e, v)}, ahora=AHORA),
    "sincronizar-CONTROL": _control_tardio,
    "sincronizar-EVENTO": _evento_tardio,
}
# Las escrituras del celular que no tocan al paciente de una cama (ver PESTANA_VIEJA.md).
CELULAR_CLASIFICADAS = {"ingresoRce", "egresoRce", "guardarHistoria", "sincronizar", "guardarReferencia",
                        "purgarReferencia", "ubicarEquipos", "altaEquipo", "fichaEquipo", "misCamas",
                        # Tanda 2: no escriben hojas de paciente. errorCelular solo MOVIL_AUDITORIA; pautaGuardar y
                        # pautaAnular solo PAUTAS_APLICADAS (pautaGuardar anota el PATIENT_ID que HOY tiene la cama
                        # pedida, como Diego: una pauta tardía queda con el paciente nuevo; ver el PR de la tanda 2).
                        "errorCelular", "pautaGuardar", "pautaAnular",
                        # TENS (etapa 1, 21-dic-2026): tensSincronizar escribe solo tens.* en la base `default`, no
                        # hojas del RCE. De quién es cada control lo decide el servidor en la etapa 2 (Tarea 6, R5).
                        "tensSincronizar"}
# Todos cerrados. Los tres últimos —guardarHistoria (a, b) e ingresoRce (e)— en fix/celular-manda-pid: la app manda el
# paciente que el usuario tenía a la vista (fijado al abrir el formulario) y el RCE rechaza sin él. Un defecto nuevo se
# anota aquí, {(acción, variante): motivo}, y queda xfail estricto.
DEFECTOS_CELULAR: dict = {}


def _casos_celular():
    for esc in ESCENARIOS:
        for accion in CELULAR:
            for v in ("a", "b", "c") + (("d",) if accion.startswith("sincronizar") else ()) + (
                    ("e", "ev", "el", "ex") if accion == "ingresoRce" else ()):
                marca = DEFECTOS_CELULAR.get((accion, v))
                marks = [pytest.mark.xfail(strict=True, reason="celular viejo: " + marca)] if marca else []
                yield pytest.param(esc, accion, v, id=f"{esc}-{accion}-{v}", marks=marks)


@con_bases
@pytest.mark.parametrize("escenario,accion,variante", list(_casos_celular()), indirect=["escenario"])
def test_celular_viejo_no_escribe(escenario, accion, variante):
    e = escenario
    antes, p2 = _foto(), _de_p2(e)
    r = CELULAR[accion](e, variante)
    despues = _foto()
    if e.nombre == "p1-trasladado" and accion.startswith("sincronizar") and variante == "c":
        # P1 sigue hospitalizado (cama 3) y el celular dice que es de P1: el registro va a P1, que es lo correcto.
        assert _de_p2(e) == p2 and r["recibidos"], r
        assert all(js.texto(f["PATIENT_ID"]) == e.p1 and js.texto(f["ID_CAMA"]) == "3"
                   for h in ("KAPTUS_CONTROLES", "KAPTUS_EVENTOS") for f in repo.leer(h)
                   if js.texto(f["ID_CONTROL" if h == "KAPTUS_CONTROLES" else "ID_EVENTO"]).endswith("tardio-0001"))
        return
    assert despues == antes, f"{accion} ({variante}) escribió: {_cambio(antes, despues)} — {r}"


@con_bases
@pytest.mark.parametrize("accion,extra", [
    ("guardarHistoria", lambda e: {"pid": e.p2}),
    ("ingresoRce", lambda e: {"pid": e.p2}),
    ("ingresoRce", lambda e: {"pidVisto": e.p2, "ts": "2026-12-10 11:30"}),
], ids=["historia-pid", "ingreso-pid", "ingreso-pidVisto"])
def test_celular_con_p2_a_la_vista_si_escribe(escenario, accion, extra):
    """El control: la misma petición con el paciente que la cama tiene ahora sí escribe, y solo en P2."""
    e = escenario
    if accion == "guardarHistoria":
        r = kaptus_acciones.guardar_historia({"cama": 1, "texto": "Historia de P2", "autor": KINE, **extra(e)}, ahora=AHORA)
    else:
        r = kaptus_acciones.ingreso({"cama": 1, "codHospital": "CP-INV-2", "autor": KINE, **extra(e)}, ahora=AHORA)
    assert r["ok"] is True, r
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    assert c["PATIENT_ID"] == e.p2
    assert (c["HISTORIA_ENTREGA"] if accion == "guardarHistoria" else c["COD_HOSPITAL"]) in ("Historia de P2", "CP-INV-2")


# --- Lecturas que precargan un formulario de escritura (pedido de la revisión del PR #77) ----------------------------
# Quien mira a P2 (la cama 1 de hoy) abre el formulario: la pantalla precarga con estas lecturas. Si alguna devuelve
# datos de P1, el formulario de P2 sale con lo de P1 y al guardar se escriben en P2: DEFECTO. Variantes: sin patientId
# (a), en blanco (b), de solo espacios (s, M2 de la revisión del PR #79) y con el patientId de P2 (p2, lo que manda una pantalla al día).
LECTURAS = {
    "GET_EVO_TURNO": {"idCama": "1", "turnoKey": TK},
    "GET_EVOLUCION": {"idCama": "1", "turnoKey": TK},
    "GET_EVOLUCION_PREVIA": {"idCama": "1", "turnoKey": TK},
    "GET_EVALUACIONES": {"idCama": "1"},
    "GET_CAMA": {"idCama": "1"},
}
# GET_EVOLUCION sin patientId (a, b) devolvía la evolución archivada de P1: cerrado en fix/pestana-vieja-defectos (desde
# la pantalla, sin paciente solo vale la evolución viva del paciente de la cama).
DEFECTOS_LECTURA: dict = {}


def _casos_lectura():
    for esc in ESCENARIOS:
        for accion in LECTURAS:
            for v in ("a", "b", "s", "p2"):
                marca = DEFECTOS_LECTURA.get((accion, v))
                marks = []
                if marca and (marca[1] is None or esc in marca[1]):
                    marks = [pytest.mark.xfail(strict=True, reason="precarga de P1 para P2: " + marca[0])]
                yield pytest.param(esc, accion, v, id=f"{esc}-{accion}-{v}", marks=marks)


@con_bases
@pytest.mark.parametrize("escenario,accion,variante", list(_casos_lectura()), indirect=["escenario"])
def test_lectura_para_p2_no_trae_datos_de_p1(escenario, pantalla, accion, variante):
    e = escenario
    extra = {"a": {}, "b": {"patientId": ""}, "s": {"patientId": "  \t"}, "p2": {"patientId": e.p2}}[variante]
    r = pantalla(accion, {**LECTURAS[accion], **extra})
    assert r["ok"] is True, r
    texto = json.dumps(r["data"], default=str)
    for de_p1 in (e.p1, e.evo_p1, EVAL_P1, KEV_P1, KCTL_P1, PROC_P1, HITO_P1, "Paciente Uno Inventado", RUT_P1):
        assert de_p1 not in texto or (de_p1 == e.evo_p1 and e.p1 not in texto), (accion, variante, de_p1, r["data"])
