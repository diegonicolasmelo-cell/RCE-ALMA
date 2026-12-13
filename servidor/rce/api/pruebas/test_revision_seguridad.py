"""Arreglos de la revisión de seguridad del PR #44 (bloque 2a): registro de acceso sin PATIENT_ID, límite por origen
y tope de cuerpo de POST /rce/api, topes de largo de SET_BANNER, AGREGAR_FASE y el sello de versión, y el fallo de
AUDIT_LOG a nivel ERROR. Todo inventado (@inventado.test)."""
import json
import logging
from datetime import timedelta

import pytest

from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import auditoria, indivisible, repo
from rce.models import RegistroAcceso


# --- 1. GET_BOOT: nombre o RUT sin PATIENT_ID también deja registro --------------------------------------------------

@con_bases
def test_boot_cama_con_nombre_sin_patient_id_deja_marcador(pedir, sesion):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "4", "OCUPADA": True, "NOMBRE": "Paciente Inventado Sin Pid"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": True, "RUT": "1-9"})
    repo.insertar("EVOLUCIONES", {"ID_CAMA": "6", "TURNO_KEY": "2026-12-10-Dia", "PAC_NOMBRE": "Evo Inventada"})
    assert pedir("GET_BOOT", {"fecha": "2026-12-10"}, token=sesion)["ok"] is True
    filas = list(RegistroAcceso.objects.using(ALIAS).values_list("accion", "episodios"))
    assert filas == [("rce:GET_BOOT", ["sin-pid:cama:4", "sin-pid:cama:5", "sin-pid:evo:6"])]


# --- 2. Límite de peticiones por origen y tope de cuerpo ------------------------------------------------------------

@con_bases
def test_limite_de_peticiones_por_origen(client, settings, monkeypatch):
    from tens import reloj
    settings.RCE_LIMITE_PETICIONES_ORIGEN = (3, timedelta(minutes=1))
    hora = {"v": AHORA}
    monkeypatch.setattr(reloj, "ahora", lambda: hora["v"])

    def post(ip):
        return client.post("/rce/api", data=json.dumps({"accion": "GET_LOGIN_INFO"}), content_type="text/plain",
                           REMOTE_ADDR=ip).json()

    assert [post("10.0.0.1")["ok"] for _ in range(3)] == [True] * 3
    assert post("10.0.0.1")["codigo"] == "OCUPADO_REINTENTAR"
    assert post("10.0.0.2")["ok"] is True                      # otro origen no se ve afectado
    hora["v"] = AHORA + timedelta(minutes=2)
    assert post("10.0.0.1")["ok"] is True


@con_bases
def test_limite_con_contador_propio_del_de_movil(client, settings, monkeypatch):
    from tens import reloj
    from tens.models import Intento
    settings.RCE_LIMITE_PETICIONES_ORIGEN = (5, timedelta(minutes=1))
    monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
    client.post("/rce/api", data="{}", content_type="text/plain", REMOTE_ADDR="10.0.0.9")
    assert list(Intento.objects.values_list("clave", flat=True)) == ["rce:o:10.0.0.9"]


def test_el_umbral_es_el_de_movil():
    from kaptus import settings as ajustes
    assert ajustes.RCE_LIMITE_PETICIONES_ORIGEN == ajustes.MOVIL_LIMITE_PETICIONES_ORIGEN


@con_bases
def test_cuerpo_grande_se_rechaza_sin_leerlo(client, settings, monkeypatch):
    from rce.api import vistas
    settings.RCE_API_MAX_BYTES = 1000
    leidos = []
    real = vistas._leer_cuerpo
    monkeypatch.setattr(vistas, "_leer_cuerpo", lambda r: leidos.append(1) or real(r))
    grande = json.dumps({"accion": "GET_LOGIN_INFO", "datos": {"x": "a" * 2000}})
    r = client.post("/rce/api", data=grande, content_type="text/plain").json()
    assert r == {"ok": False, "error": "La petición es demasiado grande.", "codigo": "VALIDACION"}
    assert leidos == []
    chico = json.dumps({"accion": "GET_LOGIN_INFO", "datos": {"x": "a" * 500}})
    assert client.post("/rce/api", data=chico, content_type="text/plain").json()["ok"] is True


def test_tope_de_cuerpo_cabe_la_foto_de_una_falla_y_es_bajo():
    from kaptus import settings as ajustes
    foto_b64 = 4 * -(-1_000_000 // 3)   # JPEG de 1 MB (1280 px a 0,8, caso malo) en base64
    assert foto_b64 < ajustes.RCE_API_MAX_BYTES <= 5_000_000 < ajustes.DATA_UPLOAD_MAX_MEMORY_SIZE


# --- 3. Topes de largo ------------------------------------------------------------------------------------------------

@con_bases
def test_set_banner_largo_se_rechaza_y_se_audita(pedir, sesion):
    from rce.api.acciones import arranque
    assert pedir("SET_BANNER", {"tab": "G", "valor": "https://inventado.test/" + "a" * 1900}, token=sesion)["ok"]
    r = pedir("SET_BANNER", {"tab": "G", "valor": "x" * (arranque.MAX_BANNER + 1)}, token=sesion)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": "La portada es demasiado larga (máximo 2000 caracteres)."}
    assert [f["ACCION"] for f in repo.leer("AUDIT_LOG")] == ["SET_BANNER", "SET_BANNER_RECHAZADO"]
    from rce.logica import config
    assert config.valor("BANNER_G", "").startswith("https://inventado.test/")


@con_bases
def test_agregar_fase_larga_se_rechaza(pedir, sesion):
    r = pedir("AGREGAR_FASE", {"nombre": "F" * 81}, token=sesion)
    assert r["codigo"] == "VALIDACION" and "demasiado largo" in r["error"]
    assert pedir("AGREGAR_FASE", {"nombre": "  " + "F" * 80 + "  "}, token=sesion)["ok"] is True   # se recorta antes


@pytest.mark.parametrize("version, acepta", [
    ("7.18-ctaf-sin-vol-min", True), ("9.99-inventada", True), ("", True), ("  ", True),
    ("<img src=x>", False), ("7.18 con espacios", False), ("Hola 👋", False), ("7" + "x" * 60, False)])
def test_sello_de_version(version, acepta):
    from rce.api.acciones import arranque
    assert arranque.version_aceptable(version) is acepta


@con_bases
def test_version_con_texto_libre_no_llega_al_buzon(pedir, sesion):
    assert pedir("GET_BOOT", {"version": "Aviso falso: llamar a 555"}, token=sesion)["ok"] is True
    assert repo.leer("NOTIFICACIONES") == []
    assert pedir("GET_BOOT", {"version": "9.99-inventada"}, token=sesion)["ok"] is True
    assert len(repo.leer("NOTIFICACIONES")) == 1


# --- 4. Fallo de AUDIT_LOG a nivel ERROR, y la operación no se guarda ---------------------------------------------------
# Hasta el 13-dic-2026 estas dos pruebas fijaban lo contrario («como Diego»: la operación seguía y solo quedaba el log).
# Manuel decidió que cada cambio se guarda junto con su línea o no se guarda: cambian a propósito. El aviso al log sigue
# igual. El recorrido de todas las acciones está en test_bitacora_junto_al_cambio.py.

@con_bases
def test_fallo_de_audit_log_va_al_log_de_error_y_no_guarda(pedir, sesion, monkeypatch, caplog):
    real = repo.insertar

    def falla(hoja, fila):
        if hoja == "AUDIT_LOG":
            raise RuntimeError("Paciente Inventado 1-9")
        return real(hoja, fila)

    monkeypatch.setattr(repo, "insertar", falla)
    with caplog.at_level(logging.ERROR, logger="rce"):
        r = pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)
    from rce.logica import config
    assert (r["ok"], r["codigo"]) == (False, "INTERNO") and config.valor("BANNER_G", "") == ""
    errores = [x for x in caplog.records if x.levelno == logging.ERROR and "AUDIT_LOG_FALLO" in x.getMessage()]
    assert len(errores) == 1
    assert "SET_BANNER" in errores[0].getMessage() and "RuntimeError" in errores[0].getMessage()
    assert "Paciente" not in errores[0].getMessage()


def test_fallo_de_audit_log_directo(monkeypatch, caplog):
    from datetime import datetime, timezone
    monkeypatch.setattr(auditoria.repo, "insertar", lambda h, f: (_ for _ in ()).throw(ValueError("x")))
    monkeypatch.setattr(auditoria.transaction, "atomic", lambda using=None: _Nada())
    with caplog.at_level(logging.ERROR, logger="rce"):
        with pytest.raises(indivisible.BitacoraFallo):
            auditoria.auditar(datetime(2026, 12, 10, tzinfo=timezone.utc), accion="WHOAMI")
    assert [r.levelname for r in caplog.records if "AUDIT_LOG_FALLO" in r.getMessage()] == ["ERROR"]


class _Nada:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False
