"""Pruebas propias de la puerta de la pantalla (familia 2a): registro por familias, autorizar con sesión, transporte,
auditoría, registro de accesos y errores sin datos. Todo inventado (@inventado.test)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from movil import ingreso
from rce.api import despachador, registro
from rce.enrutador import ALIAS
from rce.logica import repo
from rce.models import RegistroAcceso

con_bases = pytest.mark.django_db(databases=["default", ALIAS])
AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)   # 12:00 en Santiago
KINE = "kine.uno@inventado.test"


@pytest.fixture
def pedir(client, monkeypatch):
    from tens import reloj

    def _pedir(accion, datos=None, token=None, ahora=AHORA, crudo=None):
        monkeypatch.setattr(reloj, "ahora", lambda: ahora)
        cuerpo = crudo if crudo is not None else json.dumps({"accion": accion, "datos": datos or {}, "token": token})
        r = client.post("/rce/api", data=cuerpo, content_type="text/plain;charset=utf-8")
        assert r.status_code == 200
        return r.json()

    return _pedir


@pytest.fixture
def sesion(db):
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KU1", "NOMBRE": "Kine Uno Inventada", "EMAIL": KINE, "ACTIVO": True})
    token, _ = ingreso.abrir_sesion(KINE, AHORA)
    return token


# --- Registro por familias -------------------------------------------------------------------------------------------

def test_las_104_acciones_en_10_familias_sin_repetir():
    """99 de 499358a menos las 4 de gases que Diego retiró en la 7.29 (`registro.RETIRADAS`), más las 7 de
    coordinación que sumó hasta 0b22283 (modo edición y unir estadías del celular), más las 2 de Django para entrar a
    Coordinación confirmando en el teléfono (COORD_SOLICITAR y COORD_SOLICITUD, Manuel, 17-dic-2026)."""
    todas = [n for _, nombres in registro.FAMILIAS.values() for n in nombres]
    assert len(todas) == 104 and len(set(todas)) == 104 and not set(todas) & set(registro.RETIRADAS)
    assert list(registro.FAMILIAS) == ["2a", "2b", "2c", "2d", "2e", "2f", "2g", "2h", "2i", "2j"]
    assert [len(n) for _, n in registro.FAMILIAS.values()] == [10, 21, 15, 11, 11, 6, 18, 5, 5, 2]


PARTE1_2I = {"GET_STATS", "GET_PIVOT", "GET_INDICADORES"}   # familia 2i, parte 1 (test_estadisticas.py)


def test_2a_2b_y_2c_enteras_y_las_demas_pendientes():
    pend = registro.pendientes()
    assert "2a" not in pend and "2b" not in pend and "2c" not in pend and "2e" not in pend
    portadas = set(registro.portadas())
    assert portadas >= (set(registro.FAMILIAS["2a"][1]) | set(registro.FAMILIAS["2b"][1])
                        | set(registro.FAMILIAS["2c"][1]))
    # Familia 2d: la parte 1 (lecturas y plantillas) y, cuando llegue, la parte 2 (GUARDAR_EVOLUCION, ANULAR_EVENTO).
    parte1_2d = {"GET_EVOLUCION", "GET_EVO_TURNO", "GET_EVOLUCION_PREVIA", "GET_EVOLUCIONES_RECIENTES",
                 "GET_EVOS_DEL_DIA", "GET_REINTUB_N", "GET_PLANTILLAS", "PLANTILLA_GUARDAR", "PLANTILLA_RETIRAR"}
    assert portadas >= parte1_2d
    assert portadas <= set(registro.FAMILIAS["2a"][1]) | set(registro.FAMILIAS["2b"][1]) | set(
        registro.FAMILIAS["2c"][1]) | set(registro.FAMILIAS["2d"][1]) | set(registro.FAMILIAS["2e"][1]) | set(
        registro.FAMILIAS["2f"][1]) | set(registro.FAMILIAS["2h"][1]) | PARTE1_2I | {
        "GENERAR_REM", "GET_AUDITORIA"} | set(registro.FAMILIAS["2g"][1]) | set(registro.FAMILIAS["2j"][1])   # 2i-2, 2g y 2j
    assert "2g" not in pend   # familia 2g entera (equipos y stock)
    assert "2j" not in pend   # familia 2j (gases) entera
    assert sum(len(v) for v in pend.values()) == 104 - len(portadas)
    assert "2d" not in pend   # parte 2: GUARDAR_EVOLUCION y ANULAR_EVENTO
    assert "2f" not in pend   # notificaciones, alertas y sugerencias
    assert "2h" not in pend   # familia 2h: entrega de turno y asignación


def test_no_se_registra_una_accion_que_api_gs_no_tiene():
    with pytest.raises(ValueError):
        registro.accion("INVENTADA_QUE_NO_EXISTE")(lambda d, c, a: None)


@con_bases
def test_accion_pendiente_dice_su_familia(pedir, sesion, monkeypatch):
    # Con 2j las 95 acciones quedan portadas: se simula una pendiente sacándola del registro solo en esta prueba.
    registro.portadas()   # carga el registro antes de quitarla
    monkeypatch.delitem(registro._PORTADAS, "GET_GSA_DIA")
    r = pedir("GET_GSA_DIA", token=sesion)
    assert r == {"ok": False, "codigo": "INTERNO",
                 "error": 'La acción "GET_GSA_DIA" todavía no está en este servidor (familia 2j de la mudanza).'}


# --- Autorizar -------------------------------------------------------------------------------------------------------

@con_bases
def test_sesion_vencida_no_entra(pedir, sesion):
    assert pedir("WHOAMI", token=sesion)["data"] == {"email": KINE, "firma": "KU1", "dev": False}
    despues = AHORA + timedelta(hours=9, minutes=1)   # 21:01 en Santiago: pasó el corte de turno
    assert pedir("WHOAMI", token=sesion, ahora=despues)["codigo"] == "NO_AUTORIZADO"


@con_bases
def test_auth_dev_mode_no_abre_la_puerta(pedir, sesion):
    repo.insertar("CONFIG", {"CLAVE": "AUTH_DEV_MODE", "VALOR": "TRUE"})
    assert pedir("WHOAMI")["error"].startswith("Sesión no válida")
    assert pedir("WHOAMI", token=sesion)["data"]["dev"] is False


@con_bases
def test_dar_de_baja_rige_al_instante(pedir, sesion):
    assert pedir("WHOAMI", token=sesion)["ok"] is True
    repo.actualizar("KINESIOLOGOS", "EMAIL", KINE, {"ACTIVO": False})
    assert pedir("WHOAMI", token=sesion)["error"] == f"Tu correo ({KINE}) no está registrado como kinesiólogo."


@con_bases
def test_token_largo_o_no_texto(pedir, sesion):
    assert pedir("WHOAMI", token="x" * 500)["codigo"] == "NO_AUTORIZADO"
    assert pedir("WHOAMI", crudo=json.dumps({"accion": "WHOAMI", "token": {"a": 1}}))["codigo"] == "NO_AUTORIZADO"


# --- Transporte ------------------------------------------------------------------------------------------------------

@con_bases
def test_solo_post_y_cuerpo_json(client, pedir):
    assert client.get("/rce/api").status_code == 405
    assert pedir(None, crudo="no es json") == {"ok": False, "error": "Petición inválida.", "codigo": "VALIDACION"}
    assert pedir(None, crudo="[1,2]")["codigo"] == "VALIDACION"


@con_bases
def test_login_info_es_publica(pedir):
    repo.insertar("CONFIG", {"CLAVE": "OAUTH_CLIENT_ID", "VALOR": "cliente-inventado"})
    assert pedir("GET_LOGIN_INFO") == {"ok": True, "data": {"clientId": "cliente-inventado"}}


# --- Errores y auditoría ---------------------------------------------------------------------------------------------

@con_bases
def test_excepcion_responde_interno_sin_datos(pedir, sesion, monkeypatch):
    real = registro.buscar("WHOAMI")

    def revienta(datos, ctx, ahora):
        raise ValueError("Paciente Inventado con RUT 1-9")

    monkeypatch.setitem(registro._PORTADAS, "WHOAMI", registro.Accion("WHOAMI", "2a", revienta))
    r = pedir("WHOAMI", token=sesion)
    assert r == {"ok": False, "error": "Error en WHOAMI: ValueError", "codigo": "INTERNO"}
    assert real is not None


@con_bases
def test_rechazo_de_validacion_se_audita_recortado(pedir, sesion):
    pedir("AGREGAR_FASE", {"nombre": "Fase inventada"}, token=sesion)
    pedir("AGREGAR_FASE", {"nombre": "fase inventada", "idCama": "7"}, token=sesion)
    filas = repo.leer("AUDIT_LOG")
    assert [(f["ACCION"], f.get("ID_ENTIDAD", "")) for f in filas] == [("AGREGAR_FASE", ""), ("AGREGAR_FASE_RECHAZADO", "7")]
    assert filas[1]["RESUMEN"] == 'La fase "fase inventada" ya existe.'
    assert filas[0]["USUARIO_EMAIL"] == KINE and filas[0]["FIRMA"] == "KU1"


@con_bases
def test_lecturas_no_auditan(pedir, sesion):
    for accion in ("WHOAMI", "GET_CONFIG_UI", "GET_CATALOGO", "GET_FECHA_HOY", "GET_HISTORICOS", "GET_BOOT"):
        assert pedir(accion, token=sesion)["ok"] is True
    assert repo.leer("AUDIT_LOG") == []


# --- GET_BOOT: registro de accesos y números que no son finitos ------------------------------------------------------

@con_bases
def test_boot_registra_los_episodios_con_nombre(pedir, sesion):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1",
                                   "NOMBRE": "Paciente Inventado", "FECHA_INGRESO": "2026-12-01"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "2", "OCUPADA": True, "PATIENT_ID": "pid-sin-nombre"})
    repo.insertar("EVOLUCIONES", {"ID_CAMA": "3", "TURNO_KEY": "2026-12-10-Dia", "PATIENT_ID": "pid-evo",
                                  "PAC_NOMBRE": "Otro Inventado"})
    assert pedir("GET_BOOT", {"fecha": "2026-12-10"}, token=sesion)["ok"] is True
    filas = list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))
    assert filas == [(KINE, "rce:GET_BOOT", ["pid-inventado-1", "pid-evo"])]


@con_bases
def test_boot_sin_identidad_no_deja_fila(pedir, sesion):
    assert pedir("GET_BOOT", token=sesion)["ok"] is True
    assert not RegistroAcceso.objects.using(ALIAS).exists()


@con_bases
def test_dia_imposible_sale_como_null(pedir, sesion):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1",
                                   "FECHA_INGRESO": "2026-13-45"})
    cama = pedir("GET_BOOT", token=sesion)["data"]["camas"][0]
    assert cama["DIA_ESTADIA"] is None   # NaN en JS → null en JSON


def test_despachador_trata_datos_no_objeto_como_vacios(monkeypatch):
    vistos = []
    monkeypatch.setattr(despachador, "autorizar", lambda t, f, a: vistos.append(f) or {"ok": False, "error": "x", "codigo": "NO_AUTORIZADO"})
    despachador.api("WHOAMI", "texto suelto", None, AHORA)
    despachador.api("WHOAMI", {"firmaKine": "KU1"}, None, AHORA)
    assert vistos == ["", "KU1"]
