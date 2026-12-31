"""La sesión de Coordinación es de la persona que la abrió (revisión de la pantalla 7.32, M1): con el token en manos de
otra persona, toda acción que lo acepta responde como una sesión vencida y no escribe nada. Todo inventado."""
import importlib
import inspect
import json
import pathlib
from datetime import timedelta

import pytest
from django.contrib.auth.hashers import make_password
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client

import rce
from coordinacion.models import IntentosCoordRce, SesionRce
from movil import ingreso
from movil.models import Credencial
from rce.api import registro
from rce.api.pruebas.test_bitacora_junto_al_cambio import foto
from rce.api.pruebas.test_coordinacion import CLAVE, codigo, cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import coordinacion as coord
from rce.logica import repo

OTRA, PIN = "kine.dos@inventado.test", "4321"
PID = "pid-inventado-3"

# Cada acción que acepta el token de Coordinación, con un pedido que llega a mirarlo.
CON_TOKEN = {
    "COORD_CAMBIAR_CLAVE": {"actual": CLAVE, "nueva": "otra-clave-inventada-9"},
    "COORD_RESTABLECER": {"usuario": "dmv@inventado.test"},
    "COORD_FICHA": {"idCama": "3"},
    "COORD_CORREGIR": {"patientId": PID, "cambios": {"EDAD": "71"}},
    "COORD_CORREGIR_EVENTO": {"idEvento": "ev-1", "anular": True, "motivo": "Duplicado"},
    "COORD_PIN_RESTABLECER": {"firma": "KU1"},
    "COORD_ANULAR_CONTROL": {"idControl": "ctl-1", "motivo": "Duplicado"},
    "COORD_RESTAURAR_EVENTO": {"idEvento": "ev-1"},
    "COORD_ANULAR_GSA": {"idGsa": "gsa-1", "motivo": "Duplicado"},
    "COORD_CORREGIR_VALOR": {"idControl": "ctl-1", "cambios": {"PEEP": 8}},
    "COORD_ANULADOS": {"pid": PID},
    "COORD_MOVIL_DUPLICADOS": {},
    "COORD_MOVIL_UNIR": {"origen": "ep-a", "destino": "ep-b", "confirmar": True},
    "COORD_AVISO": {"texto": "Aviso inventado"},
    "PLANTILLA_GUARDAR": {"dueno": "UNIDAD", "caso": "general", "nombre": "Inventada", "cuerpo": "{soporte}"},
    "PLANTILLA_RETIRAR": {"id": "pl-1", "dueno": "UNIDAD"},
    "GENERAR_REM": {"anio": "2026", "mes": "11"},
    "ANEXAR_EVENTO": {"idCama": "3", "turnoKey": "2026-12-01-Dia", "patientId": PID, "tipo": "otro", "detalle": "Inventado"},
    "ANULAR_ANEXO": {"idProc": "proc-1"},
}
EN_COORD_TOKEN = {"GENERAR_REM", "ANEXAR_EVENTO", "ANULAR_ANEXO"}   # las demás lo llevan en `token`
# De la familia 2b, las que no dependen de una sesión abierta; COORD_ESTADO y COORD_SALIR tienen su prueba abajo.
SIN_TOKEN = {"COORD_ENTRAR", "COORD_PEDIR_CODIGO", "COORD_RECUPERAR", "COORD_SUPERVISIONES", "COORD_SOLICITAR",
             "COORD_SOLICITUD"}


def _todo() -> dict:
    return {**foto(), "sesiones": list(SesionRce.objects.order_by("pk").values()),
            "intentos": list(IntentosCoordRce.objects.order_by("pk").values())}


def _con(accion: str, token: str) -> dict:
    return {**CON_TOKEN[accion], "coordToken" if accion in EN_COORD_TOKEN else "token": token}


@pytest.fixture
def unidad(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": PID, "NOMBRE": "Paciente Inventado",
                                   "EDAD": 70, "FECHA_INGRESO": "2026-12-01"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_3_2026-12-01-Dia", "ID_CAMA": "3", "PATIENT_ID": PID,
                                  "TURNO_KEY": "2026-12-01-Dia", "FECHA": "2026-12-01", "TURNO": "Dia", "PROC_JSON": '["IMT"]'})
    repo.insertar("PROCEDIMIENTOS", {"ID_PROC": "proc-1", "ID_EVOLUCION": "CAMA_3_2026-12-01-Dia", "ID_CAMA": "3",
                                     "PATIENT_ID": PID, "FECHA": "2026-12-01", "TURNO": "Dia", "TIPO_PROC": "anexo",
                                     "NOMBRE_PROC": "IMT", "TIMESTAMP": "2026-12-01 10:00:00"})
    repo.insertar("TIMELINE", {"ID_HITO": "hito-1", "ID_CAMA": "3", "PATIENT_ID": PID, "FECHA": "2026-12-01",
                               "TURNO": "Dia", "TIPO": "anexo", "TEXTO": "🔧 IMT (anexo)", "TIMESTAMP": "2026-12-01 10:00:00"})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "ev-1", "ID_CAMA": "3", "PATIENT_ID": PID, "HORA": "2026-12-09 10:00",
                                     "CODIGO": "SUPERVISION_SUCCION", "FIRMA": "MCC"})
    repo.insertar("PLANTILLAS_EVOLUCION", {"ID": "pl-1", "DUENO": "UNIDAD", "NOMBRE": "Inventada", "ACTIVO": True})


@pytest.fixture
def otra(db):
    """La sesión de persona de OTRA."""
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KD2", "NOMBRE": "Kine Dos Inventada", "EMAIL": OTRA, "ACTIVO": True})
    return ingreso.abrir_sesion(OTRA, AHORA)[0]


# --- El punto común --------------------------------------------------------------------------------------------------

def test_el_token_solo_se_mira_en_un_lugar_y_siempre_con_la_persona():
    """Nadie más lee `SesionRce`, y ni `sesion` ni `exigir_sesion` se pueden llamar sin decir quién pregunta."""
    raiz = pathlib.Path(rce.__file__).parent.parent
    leen = {str(f.relative_to(raiz)) for app in ("rce", "movil", "tens", "coordinacion", "pulse", "kaptus")
            for f in (raiz / app).rglob("*.py") if "SesionRce" in f.read_text(encoding="utf-8")
            and "pruebas" not in f.parts and "migrations" not in f.parts}
    assert leen == {"coordinacion/models.py", "rce/logica/coordinacion.py"}
    for funcion in (coord.sesion, coord.exigir_sesion):
        assert inspect.signature(funcion).parameters["persona"].default is inspect.Parameter.empty


def test_estan_todas_las_acciones_de_coordinacion():
    assert set(registro.FAMILIAS["2b"][1]) == ({a for a in CON_TOKEN if a.startswith("COORD_")} - {"COORD_AVISO"}
                                               | SIN_TOKEN | {"COORD_ESTADO", "COORD_SALIR"})


# --- Otra persona con el token -----------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("accion", sorted(CON_TOKEN))
def test_con_otra_persona_responde_vencida_y_no_escribe(pedir, sesion, otra, unidad, entrar, accion):
    token = entrar()["data"]["token"]
    antes = _todo()
    r = pedir(accion, _con(accion, token), token=otra)
    assert r == {"ok": False, "error": coord.EXPIRADA, "codigo": "NO_AUTORIZADO"}
    assert _todo() == antes
    duena = pedir(accion, _con(accion, token), token=sesion)   # control: quien la abrió pasa de esa puerta
    assert duena.get("error") != coord.EXPIRADA, duena


@con_bases
def test_estado_y_salir_de_otra_persona_no_ven_ni_cierran_ni_renuevan_la_sesion(pedir, sesion, otra, entrar):
    token = entrar()["data"]["token"]
    antes, luego = _todo(), AHORA + timedelta(minutes=5)
    assert pedir("COORD_ESTADO", {"token": token}, token=otra, ahora=luego)["data"] == {"recuperaCorreo": False, "viva": False}
    assert pedir("COORD_SALIR", {"token": token}, token=otra, ahora=luego)["data"]["cerrada"] is False
    assert _todo() == antes
    assert pedir("COORD_ESTADO", {"token": token}, token=sesion, ahora=luego)["data"]["viva"] is True
    assert pedir("COORD_SALIR", {"token": token}, token=sesion, ahora=luego)["data"]["cerrada"] is True


@con_bases
def test_una_sesion_sin_duena_se_trata_como_vencida(pedir, sesion, entrar):
    """Las que quedaron abiertas antes de la migración `coordinacion/0004`, y las que abra el código anterior."""
    token = entrar()["data"]["token"]
    assert SesionRce.objects.get().persona == KINE
    for nadie in (None, ""):
        SesionRce.objects.update(persona=nadie)
        assert pedir("COORD_ESTADO", {"token": token}, token=sesion)["data"]["viva"] is False
        assert coord.sesion(token, AHORA, "") is None and coord.sesion(token, AHORA, None) is None


@con_bases
def test_la_misma_persona_en_otra_sesion_la_conserva(pedir, entrar):
    """F5, o el PIN de nuevo tras 15 minutos sin uso: cambia la sesión de persona, no la persona."""
    token = entrar()["data"]["token"]
    nueva = ingreso.abrir_sesion(KINE.upper(), AHORA)[0]
    assert pedir("COORD_ESTADO", {"token": token}, token=nueva)["data"]["viva"] is True


@con_bases
def test_la_persona_se_compara_sin_mayusculas_ni_espacios(entrar):
    """N2 de la 2ª revisión de la 7.32: el mismo correo escrito con otras mayúsculas o con espacios es la misma persona,
    al abrir la sesión y al usarla (`_persona` normaliza los dos lados); otro correo, no."""
    token = entrar()["data"]["token"]
    assert SesionRce.objects.get().persona == KINE
    for variante in (KINE.upper(), "  " + KINE.capitalize() + " "):
        assert coord.sesion(token, AHORA, variante) is not None, variante
    otro = coord.abrir_sesion(SesionRce.objects.get().usuario, "MCC", AHORA, " " + KINE.upper())
    assert SesionRce.objects.get(huella=coord._huella(otro)).persona == KINE
    assert coord.sesion(otro, AHORA, KINE) is not None
    assert coord.sesion(otro, AHORA, OTRA.upper()) is None


# --- Por la puerta de la pantalla: dos pestañas, y cierre por inactividad ------------------------------------------------

@pytest.fixture
def equipo(sesion, otra, unidad, cuenta, settings, monkeypatch):
    """El PC compartido: una sola cookie para todas sus pestañas."""
    from tens import reloj
    settings.MOVIL_PIMIENTA = "pimienta-inventada"
    estado = {"ahora": AHORA}
    monkeypatch.setattr(reloj, "ahora", lambda: estado["ahora"])
    for correo in (KINE, OTRA):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": "Inventada"})
        Credencial.objects.create(correo=correo, pin_hash=make_password(PIN + "pimienta-inventada"))
    navegador = Client()

    class Equipo:
        def pasan(self, minutos):
            estado["ahora"] += timedelta(minutes=minutos)

        def _post(self, ruta, cuerpo, persona=None):
            extra = {"HTTP_X_RCE_PERSONA": persona} if persona else {}
            return navegador.post(ruta, data=json.dumps(cuerpo), content_type="text/plain", **extra).json()

        def entra(self, correo):
            assert self._post("/rce/ingreso", {"correo": correo, "pin": PIN})["ok"]

        def pestana(self, persona, accion, datos):
            return self._post("/rce/api", {"accion": accion, "datos": datos, "token": ""}, persona)

        def coordinacion(self, persona):
            return self.pestana(persona, "COORD_ENTRAR", {"usuario": "mcc@inventado.test", "clave": CLAVE,
                                                          "codigo": codigo(cuenta)})["data"]["token"]

    return Equipo()


def _corregir(token, edad="71"):
    return {"token": token, "patientId": PID, "cambios": {"EDAD": edad}}


@con_bases
def test_dos_pestanas_quien_entra_despues_no_usa_la_coordinacion_de_la_primera(equipo):
    """El caso reproducido en la revisión: la pestaña vieja devuelve el token al bolsillo común del navegador."""
    equipo.entra(KINE)
    token = equipo.coordinacion(KINE)
    equipo.entra(OTRA)   # en la otra pestaña, sin COORD_SALIR
    antes = _todo()
    assert equipo.pestana(KINE, "COORD_CORREGIR", _corregir(token))["codigo"] == "PERSONA_DISTINTA"
    assert equipo.pestana(OTRA, "COORD_ESTADO", {"token": token})["data"]["viva"] is False
    assert equipo.pestana(OTRA, "COORD_CORREGIR", _corregir(token))["error"] == coord.EXPIRADA
    assert _todo() == antes and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["EDAD"] == 70
    propia = equipo.coordinacion(OTRA)   # con clave y código, la suya sí
    assert equipo.pestana(OTRA, "COORD_CORREGIR", _corregir(propia))["ok"]
    linea = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "COORD_CORRIGE_FICHA" or "CORR" in f["ACCION"]][-1]
    assert linea["USUARIO_EMAIL"] == OTRA


@con_bases
def test_cierre_por_inactividad_y_entra_otra_persona(equipo):
    equipo.entra(KINE)
    token = equipo.coordinacion(KINE)
    equipo.pasan(16)
    assert equipo.pestana(KINE, "COORD_ESTADO", {"token": token})["codigo"] == "SESION_INACTIVA"
    equipo.entra(OTRA)
    antes = _todo()
    assert equipo.pestana(OTRA, "COORD_ESTADO", {"token": token})["data"]["viva"] is False
    assert equipo.pestana(OTRA, "COORD_CORREGIR", _corregir(token))["error"] == coord.EXPIRADA
    assert _todo() == antes
    equipo.entra(KINE)   # la misma persona, dentro de los 30 minutos, la retoma
    assert equipo.pestana(KINE, "COORD_CORREGIR", _corregir(token))["ok"]


# --- La migración ------------------------------------------------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
def test_la_migracion_va_y_vuelve_sin_perder_sesiones():
    from django.contrib.auth import get_user_model
    modulo = importlib.import_module("coordinacion.migrations.0004_sesion_rce_persona")
    assert [type(o).__name__ for o in modulo.Migration.operations] == ["AddField"]   # aditiva
    antes, despues = [("coordinacion", "0003_intentos_rce")], [("coordinacion", "0004_sesion_rce_persona")]
    u = get_user_model().objects.create_user(username="mcc@inventado.test", password=CLAVE)
    try:
        MigrationExecutor(connection).migrate(antes)
        viejo = MigrationExecutor(connection).loader.project_state(antes).apps.get_model("coordinacion", "SesionRce")
        viejo.objects.create(usuario_id=u.pk, huella="a" * 64, firma="MCC", vence=AHORA)
        MigrationExecutor(connection).migrate(despues)
        assert SesionRce.objects.get().persona is None
        # El código anterior, con la columna ya puesta, puede seguir abriendo sesiones (volver atrás sin revertir).
        viejo.objects.create(usuario_id=u.pk, huella="b" * 64, firma="MCC", vence=AHORA)
        MigrationExecutor(connection).migrate(antes)
        assert viejo.objects.count() == 2
    finally:   # hasta la última, no solo la 0004: si no, faltan tablas para la prueba que venga después
        final = MigrationExecutor(connection)
        final.migrate(final.loader.graph.leaf_nodes())
