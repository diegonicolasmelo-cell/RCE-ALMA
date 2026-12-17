"""Ingreso sin enlace (MOVIL_SIN_LLAVE): la app entra solo con correo y clave. Apagado, la puerta es la de siempre;
encendido, sin llave solo pasan login y definirPin, lo demás exige sesión, y nada delata qué correos existen. Todo
inventado."""
from datetime import timedelta

import pytest
from django.core.exceptions import ImproperlyConfigured

from movil import ingreso, puerta
from movil.models import Credencial, Sesion
from movil.pruebas.conftest import AHORA, KINE, KINE2, LLAVE_APP, LLAVE_ESTACION, auditoria, con_bases
from rce import esquema
from rce.logica import repo
from tens.pruebas.conftest import settings_produccion  # noqa: F401 — fixture

CERRADA = {"ok": False, "error": "PUERTA_CERRADA"}
TOKEN = {"ok": False, "error": "TOKEN_INVALIDO"}
SESION = {"ok": False, "error": "SESION_INVALIDA"}
NO_ENTRA = {"ok": False, "error": "PIN_INCORRECTO"}
NO_DEFINE = {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
CLAVE = "clave-inventada-1"
NADIE = "nadie@inventado.test"

DE_ESTACION = ("guardarReferencia", "purgarReferencia", "leerReferencia")
SIN_SESION = ("login", "definirPin", "pedirCodigo", "definirConCodigo", "opcionesIngresoHuella", "ingresarHuella")
CERRADAS = ("registrarLlaves",)   # responde REGISTRO_CERRADO siempre, con o sin llave
CON_PERMISO = ("respaldoLeer", "respaldoRun")   # las del PC de respaldo: sin sesión, con su permiso
CON_SESION = [a for a in puerta.ACCIONES if a not in DE_ESTACION + SIN_SESION + CERRADAS + CON_PERMISO]


@pytest.fixture
def sin_llave(settings, llaves):
    """El modo encendido, con MOVIL_EXIGIR_SESION apagado a propósito: la sesión se exige igual."""
    settings.MOVIL_SIN_LLAVE = True
    settings.MOVIL_PRIMER_PIN = "temporal"
    assert settings.MOVIL_EXIGIR_SESION is False


def _login(pedir, correo=KINE, pin=CLAVE, token=None, **kw):
    return pedir({"accion": "login", "correo": correo, "pin": pin}, token=token, **kw)


def _definir(pedir, correo=KINE, actual="", nuevo=CLAVE, token=None, **kw):
    return pedir({"accion": "definirPin", "correo": correo, "pinActual": actual, "pinNuevo": nuevo}, token=token, **kw)


def _enrolar(pedir, correo=KINE, clave=CLAVE):
    assert _definir(pedir, correo=correo, actual=ingreso.emitir_pin_temporal(correo, AHORA), nuevo=clave) == {"ok": True}


# --- Apagado: igual que hoy ----------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("accion", [a for a in puerta.ACCIONES if a != "registrarLlaves"] + ["otra", None])
def test_apagado_sin_llave_todo_post_es_puerta_cerrada(pedir, dotacion, accion):
    for token in ({}, {"token": None}, {"token": ""}):
        assert pedir({"accion": accion, "correo": KINE, **token}, token=None) == CERRADA


@con_bases
def test_apagado_sin_llave_todo_get_se_rechaza_como_hoy(leer, dotacion):
    assert leer() == CERRADA
    assert leer(recurso="dotacion") == TOKEN
    assert leer(recurso="referencia") == TOKEN
    assert leer(token="", recurso="") == CERRADA


@con_bases
def test_apagado_conserva_codigos_y_largo_minimo(pedir, dotacion):
    assert _login(pedir, correo=NADIE, token=LLAVE_APP) == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert _login(pedir, token=LLAVE_APP) == {"ok": False, "error": "PIN_NO_DEFINIDO"}
    assert _definir(pedir, nuevo="1234", token=LLAVE_APP) == {"ok": True}
    assert _definir(pedir, correo=NADIE, token=LLAVE_APP) == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}


# --- Ajustes -------------------------------------------------------------------------------------------------------

def test_ajustes_apagado_por_defecto(settings_produccion, monkeypatch):  # noqa: F811
    monkeypatch.delenv("MOVIL_SIN_LLAVE", raising=False)
    assert settings_produccion.recargar().MOVIL_SIN_LLAVE is False


@pytest.mark.parametrize("debug", ["", "1"])
@pytest.mark.parametrize("pimienta,primer_pin", [("", ""), ("   ", ""), ("pimienta-inventada", "libre")])
def test_ajustes_encendido_mal_configurado_no_arranca(settings_produccion, monkeypatch, pimienta, primer_pin,  # noqa: F811
                                                      debug):
    monkeypatch.setenv("DEBUG", debug)
    monkeypatch.setenv("MOVIL_SIN_LLAVE", "1")
    monkeypatch.setenv("MOVIL_PIMIENTA", pimienta)
    monkeypatch.setenv("MOVIL_PRIMER_PIN", primer_pin)
    with pytest.raises(ImproperlyConfigured, match="MOVIL_SIN_LLAVE"):
        settings_produccion.recargar()


def test_ajustes_encendido_bien_configurado(settings_produccion, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MOVIL_SIN_LLAVE", "1")
    monkeypatch.setenv("MOVIL_PIMIENTA", "pimienta-inventada")
    monkeypatch.delenv("MOVIL_PRIMER_PIN", raising=False)
    assert settings_produccion.recargar().MOVIL_SIN_LLAVE is True


# --- Encendido: la puerta ------------------------------------------------------------------------------------------

def _foto():
    return {h: repo.leer(h) for h in esquema.hojas()}


@con_bases
@pytest.mark.parametrize("token", [None, LLAVE_APP])
@pytest.mark.parametrize("accion", CON_SESION)
def test_toda_accion_sin_sesion_se_rechaza_sin_escribir(pedir, dotacion, sin_llave, settings, accion, token):
    """Recorre puerta.ACCIONES: una acción nueva entra sola a esta prueba."""
    settings.MOVIL_HUELLA, settings.MOVIL_HUELLA_ORIGEN = True, "https://kaptus.inventado.test"   # si no, no existen
    settings.MOVIL_PC_RESPALDO = True
    antes = _foto()
    cuerpo = {"accion": accion, "correo": KINE, "camas": [1], "controles": [{"id": "c1", "rutAutor": KINE}]}
    assert pedir(cuerpo, token=token) == SESION
    assert pedir({**cuerpo, "sesion": "f" * 64}, token=token) == SESION
    assert _foto() == antes


@con_bases
@pytest.mark.parametrize("token", [None, LLAVE_APP])
@pytest.mark.parametrize("accion", CON_PERMISO)
def test_las_del_pc_de_respaldo_sin_su_permiso_se_rechazan_sin_escribir(pedir, dotacion, sin_llave, settings, accion, token):
    """Van sin sesión, pero con el permiso del PC (movil/pc_respaldo.py)."""
    settings.MOVIL_PC_RESPALDO = True
    antes = _foto()
    for extra in ({}, {"permiso": "f" * 64}, {"sesion": "f" * 64}):
        assert pedir({"accion": accion, "correo": KINE, "episodios": ["ep-1"], **extra}, token=token) == {
            "ok": False, "error": "PERMISO_INVALIDO"}
    assert _foto() == antes


@con_bases
def test_una_sesion_vencida_o_de_la_pantalla_no_sirve(pedir, dotacion, sin_llave):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    assert pedir({"accion": "inventario", "sesion": sesion}, token=None)["ok"] is True
    assert pedir({"accion": "inventario", "sesion": sesion}, token=None, ahora=AHORA + timedelta(hours=9)) == SESION
    de_pantalla, _ = ingreso.abrir_sesion(KINE, AHORA, pantalla=True)
    assert pedir({"accion": "inventario", "sesion": de_pantalla}, token=None) == SESION


@con_bases
@pytest.mark.parametrize("token", [{}, {"token": ""}, {"token": LLAVE_APP}])
def test_gets_sin_sesion_se_rechazan(leer, pedir, dotacion, sin_llave, token):
    for consulta in ({}, {"recurso": "dotacion"}, {"recurso": "otro"}, {"desde": "2026-12-01"}):
        assert leer(**token, **consulta) == SESION
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    assert leer(**token, sesion=sesion)["ok"] is True
    assert len(leer(**token, recurso="dotacion", sesion=sesion)["dotacion"]) == 3


@con_bases
@pytest.mark.parametrize("mala", ["otra-llave-inventada", 0, False, [], {}, " "])
def test_una_llave_presente_pero_invalida_se_rechaza(pedir, leer, dotacion, sin_llave, mala):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    for accion in ("login", "inventario", "guardarReferencia"):
        assert pedir({"accion": accion, "correo": KINE, "pin": CLAVE, "sesion": sesion, "token": mala},
                     token=None) == CERRADA
    if isinstance(mala, str):
        assert leer(token=mala, sesion=sesion) == TOKEN
        assert leer(token=mala, recurso="dotacion", sesion=sesion) == TOKEN


@con_bases
@pytest.mark.parametrize("accion", DE_ESTACION)
def test_lo_de_estacion_sigue_exigiendo_su_llave(pedir, leer, dotacion, sin_llave, accion):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    cuerpo = {"accion": accion, "referencias": [], "episodioIds": [], "sesion": sesion}
    assert pedir(cuerpo, token=None) == TOKEN
    assert pedir(cuerpo, token=LLAVE_APP) == TOKEN
    assert pedir(cuerpo, token=LLAVE_ESTACION)["ok"] is True
    assert leer(recurso="referencia", sesion=sesion) == TOKEN
    assert leer(token=LLAVE_ESTACION, recurso="referencia") == {"ok": True, "referencias": []}
    assert pedir({"accion": "login", "correo": KINE, "pin": CLAVE}, token=LLAVE_ESTACION) == TOKEN


@con_bases
def test_sin_llaves_en_el_env_tambien_atiende_a_la_app(pedir, leer, dotacion, sin_llave, settings):
    settings.MOVIL_LLAVE_HASH = settings.MOVIL_LLAVE_ESTACION_HASH = ""
    _enrolar(pedir)
    assert leer(sesion=_login(pedir)["sesion"])["ok"] is True
    assert leer(recurso="referencia") == TOKEN


@con_bases
def test_rigen_las_reglas_de_autor_y_de_pase(pedir, dotacion, sin_llave):
    """Las mismas de MOVIL_EXIGIR_SESION: nadie firma como otro ni usa el pase de otra persona."""
    from movil import pases
    repo.insertar("MOVIL_USUARIOS", {"correo": "coord@inventado.test", "nombre": "Coord Inventada",
                                     "rol": "COORDINACION"})
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    assert pedir({"accion": "misCamas", "correo": KINE2, "camas": [1], "sesion": sesion}, token=None) == SESION
    assert pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": KINE2}], "sesion": sesion},
                 token=None) == SESION
    from movil import dotacion as dot
    pase = pases.emitir(dot.ficha("coord@inventado.test"), AHORA)["pase"]
    assert pedir({"accion": "pautaListar", "pase": pase, "mes": "2026-12", "sesion": sesion}, token=None) == SESION


@con_bases
def test_sin_base_clinica_se_contesta_como_a_la_app(client, sin_llave, monkeypatch):
    monkeypatch.setattr(puerta, "hay_base_clinica", lambda: False)
    r = client.post("/movil/exec", data="{}", content_type="text/plain").json()
    assert r == {"ok": False, "error": "SIN_BASE_CLINICA"}
    assert client.get("/movil/exec?token=mala").json() == CERRADA
    assert client.post("/movil/exec", data="{roto", content_type="text/plain").json() == CERRADA


# --- Encendido: no se sabe qué correos existen ---------------------------------------------------------------------

SIN_PIN = KINE2


def _contar(monkeypatch):
    """Cuenta los cálculos de hash (verificar o crear), que son lo que tarda."""
    cuenta = []
    for nombre in ("check_password", "make_password"):
        original = getattr(ingreso, nombre)
        monkeypatch.setattr(ingreso, nombre, lambda *a, _o=original, **k: cuenta.append(1) or _o(*a, **k))
    return cuenta


@con_bases
def test_login_responde_y_cuesta_lo_mismo_exista_o_no_el_correo(pedir, dotacion, sin_llave, settings, monkeypatch):
    settings.KAPTUS_LIMITE_FALLOS_ORIGEN = (1000, timedelta(minutes=15))
    _enrolar(pedir)
    ingreso.emitir_pin_temporal(SIN_PIN, AHORA)
    cuenta = _contar(monkeypatch)
    vistos = {}
    for correo in (KINE, NADIE, SIN_PIN, "medico.uno@inventado.test"):
        vistos[correo] = []
        for _ in range(12):   # pasa por el bloqueo (5.º) y por el tope por correo (10)
            del cuenta[:]
            vistos[correo].append((_login(pedir, correo=correo, pin="errada-inventada"), len(cuenta)))
    assert vistos[KINE][:10] == [(NO_ENTRA, 1)] * 10
    assert vistos[KINE][10:] == [({"ok": False, "error": "OCUPADO_REINTENTAR"}, 0)] * 2
    assert all(v == vistos[KINE] for v in vistos.values())
    assert Credencial.objects.get(correo=KINE).bloqueado_hasta is not None   # el bloqueo al 5.º fallo sigue


@con_bases
def test_definir_pin_responde_y_cuesta_lo_mismo_exista_o_no_el_correo(pedir, dotacion, sin_llave, settings, monkeypatch):
    settings.KAPTUS_LIMITE_FALLOS_ORIGEN = (1000, timedelta(minutes=15))
    _enrolar(pedir)
    ingreso.emitir_pin_temporal(SIN_PIN, AHORA)
    repo.insertar("MOVIL_USUARIOS", {"correo": "vencida@inventado.test", "nombre": "Vencida Inventada"})
    ingreso.emitir_pin_temporal("vencida@inventado.test", AHORA - timedelta(hours=25))
    cuenta = _contar(monkeypatch)
    vistos = {}
    for correo in (KINE, NADIE, SIN_PIN, "vencida@inventado.test", "medico.uno@inventado.test"):
        vistos[correo] = []
        for _ in range(12):
            del cuenta[:]
            vistos[correo].append((_definir(pedir, correo=correo, actual="000000-x"), len(cuenta)))
    assert vistos[KINE][:10] == [(NO_DEFINE, 2)] * 10
    assert all(v == vistos[KINE] for v in vistos.values())


@con_bases
def test_una_clave_nueva_ilegible_no_delata_el_correo(pedir, dotacion, sin_llave):
    for mala in ({"a": 1}, ["12345678"], "\ud800" * 9):
        respuestas = [_definir(pedir, correo=c, nuevo=mala) for c in (KINE, NADIE)]
        assert respuestas == [{"ok": False, "error": "PIN_DEMASIADO_CORTO"}] * 2


@con_bases
def test_bloqueado_ni_la_clave_buena_entra_y_al_terminar_si(pedir, dotacion, sin_llave):
    _enrolar(pedir)
    for _ in range(5):
        assert _login(pedir, pin="errada-inventada") == NO_ENTRA
    assert _login(pedir) == NO_ENTRA
    assert _definir(pedir, actual=CLAVE, nuevo="otra-inventada-2") == NO_DEFINE
    assert not Sesion.objects.exists()
    assert (KINE, "login_bloqueado", "") in auditoria()
    assert _login(pedir, ahora=AHORA + timedelta(minutes=16))["ok"] is True


@con_bases
def test_el_bloqueo_tambien_vale_al_adivinar_el_pin_temporal(pedir, dotacion, sin_llave):
    pin = ingreso.emitir_pin_temporal(KINE, AHORA)
    for _ in range(5):
        assert _definir(pedir, actual="no-es") == NO_DEFINE
    assert _definir(pedir, actual=pin) == NO_DEFINE


# --- Encendido: clave de 8 -----------------------------------------------------------------------------------------

@con_bases
def test_clave_nueva_de_ocho_y_el_temporal_es_el_pin_actual(pedir, dotacion, sin_llave):
    pin = ingreso.emitir_pin_temporal(KINE, AHORA)
    assert len(pin) == 8
    assert _definir(pedir, actual=pin, nuevo="1234567") == {"ok": False, "error": "PIN_DEMASIADO_CORTO"}
    assert _login(pedir, pin=pin) == NO_ENTRA   # el temporal no sirve para entrar
    assert _definir(pedir, actual=pin, nuevo="12345678") == {"ok": True}
    assert _login(pedir, pin="12345678")["ok"] is True


@con_bases
def test_una_clave_corta_de_antes_sigue_entrando(pedir, dotacion, sin_llave, settings):
    settings.MOVIL_SIN_LLAVE = False
    assert _definir(pedir, actual=ingreso.emitir_pin_temporal(KINE, AHORA), nuevo="1234", token=LLAVE_APP) == {"ok": True}
    settings.MOVIL_SIN_LLAVE = True
    assert _login(pedir, pin="1234")["ok"] is True


@con_bases
def test_la_pantalla_del_rce_pide_el_mismo_largo_y_tampoco_delata(client, dotacion, sin_llave):
    """Comparte la clave con el celular: si aceptara 4 caracteres, sería la puerta de atrás."""
    from rce.pantalla import vistas
    assert "8 caracteres" in vistas._rechazo_de_ingreso({"error": "PIN_DEMASIADO_CORTO"}).content.decode()


# --- Segunda revisión del PR #115 ----------------------------------------------------------------------------------

ESPEJO = {"id": "rce-f-pid-inventado-HEPA-2026-12-10", "episodioId": "rce-pid-inventado", "tipo": "CAMBIO_FILTRO",
          "elemento": "HEPA", "rutAutor": "", "origen": "RCE", "registradoEn": "2026-12-10T14:00:00.000Z"}


def _json(hoja):
    import json
    return {f["id"]: json.loads(f["json"]) for f in repo.leer(hoja)}


@con_bases
def test_g1_lo_que_la_app_refleja_del_rce_sube_con_el_control_propio(pedir, dotacion, sin_llave):
    """reflejoRce.ts crea solo el episodio de una cama ocupada en el RCE (titular vacío) y sus fechas de filtro (autor
    vacío): antes el lote entero se rechazaba y el control propio no subía."""
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    lote = {"episodios": [{"id": "rce-pid-inventado#1", "episodioId": "rce-pid-inventado", "rutTitular": ""},
                          {"id": "ep-2#1", "episodioId": "ep-2", "rutTitular": KINE2}],
            "eventos": [dict(ESPEJO)], "controles": [{"id": "c1", "episodioId": "rce-pid-inventado", "rutAutor": KINE}]}
    r = pedir({"accion": "sincronizar", "sesion": sesion, **lote}, token=None)
    assert r["ok"] is True, r
    eps = _json("MOVIL_EPISODIOS")
    assert eps["rce-pid-inventado#1"]["rutTitular"] == "" and eps["ep-2#1"]["rutTitular"] == KINE2   # no cambia
    assert {e["rutAutor"] for e in eps.values()} == {KINE}
    ev = _json("MOVIL_EVENTOS")[ESPEJO["id"]]
    assert ev["rutAutor"] == "" and ev["subidoPor"] == KINE


@con_bases
@pytest.mark.parametrize("cambio", [
    {"origen": "OTRO"}, {"origen": None}, {"tipo": "EXTUBACION"}, {"tipo": "ANULACION_EVENTO"}, {"id": "ev-propio-1"},
    {"rutAutor": KINE2}, {"rutTitular": KINE2}, {"autor": KINE2}])
def test_g1_un_evento_anonimo_o_de_otro_no_se_cuela_como_del_rce(pedir, dotacion, sin_llave, cambio):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    assert pedir({"accion": "sincronizar", "sesion": sesion, "eventos": [{**ESPEJO, **cambio}]}, token=None) == SESION
    assert repo.leer("MOVIL_EVENTOS") == []


@con_bases
def test_g1_lo_firmado_por_otro_sigue_rechazado(pedir, dotacion, sin_llave):
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    for lote in ({"controles": [{"id": "c1", "rutAutor": KINE2}]}, {"controles": [{"id": "c1", "rutAutor": ""}]},
                 {"controles": [{"id": "c1", "rutAutor": KINE, "rutTitular": KINE2}]},
                 {"eventos": [{"id": "e1", "rutAutor": KINE2}]}, {"apk": [{"id": "a1", "rutAutor": KINE2}]},
                 {"episodios": [{"id": "ep#1", "rutTitular": KINE, "rutAutor": KINE2}]}, {"episodios": ["texto"]},
                 {"paraRce": [{"id": "x1", "autor": ""}]}):
        assert pedir({"accion": "sincronizar", "sesion": sesion, **lote}, token=None) == SESION, lote


@con_bases
def test_g1_el_perfil_manda_sobre_quien_sube(pedir, dotacion, sin_llave):
    """Antes del cambio el titular decidía: un médico o Supervisión no pueden subir episodios ni reflejos ajenos."""
    superv = "superv@inventado.test"
    repo.insertar("MOVIL_USUARIOS", {"correo": superv, "nombre": "Superv Inventada", "rol": "SUPERVISION"})
    for correo in ("medico.uno@inventado.test", superv):
        _enrolar(pedir, correo=correo)
        sesion = _login(pedir, correo=correo)["sesion"]
        for lote in ({"episodios": [{"id": "ep#1", "rutTitular": KINE}]}, {"eventos": [dict(ESPEJO)]}):
            assert pedir({"accion": "sincronizar", "sesion": sesion, **lote}, token=None) == {
                "ok": False, "error": "SOLO_LECTURA"}
    assert repo.leer("MOVIL_EPISODIOS") == [] and repo.leer("MOVIL_EVENTOS") == []


@con_bases
def test_g1_apagado_no_agrega_nada_a_lo_guardado(pedir, dotacion):
    pedir({"accion": "sincronizar", "episodios": [{"id": "ep#1", "rutTitular": ""}], "eventos": [dict(ESPEJO)]})
    assert _json("MOVIL_EPISODIOS") == {"ep#1": {"id": "ep#1", "rutTitular": ""}}
    assert _json("MOVIL_EVENTOS") == {ESPEJO["id"]: ESPEJO}


@con_bases
def test_g2_tope_propio_de_300_por_origen_y_cupos_separados(pedir, client, dotacion, sin_llave, settings):
    assert settings.MOVIL_LIMITE_FALLOS_ORIGEN == (300, timedelta(minutes=15))
    assert settings.RCE_LIMITE_FALLOS_ORIGEN == (300, timedelta(minutes=15))
    assert settings.KAPTUS_LIMITE_FALLOS_ORIGEN == (20, timedelta(minutes=15))   # TENS y coordinación, sin cambios
    _enrolar(pedir)
    for i in range(25):   # 25 personas distintas se equivocan una vez desde la misma IP
        assert _login(pedir, correo=f"nadie{i}@inventado.test") == NO_ENTRA
    assert _login(pedir)["ok"] is True
    ocupado = {"ok": False, "error": "OCUPADO_REINTENTAR"}
    ip = "127.0.0.1"
    pantalla = {"correo": "x@inventado.test", "pin": "errada"}
    assert ingreso.login(pantalla, AHORA, ip, pantalla=True) == NO_ENTRA   # el celular no gastó su cupo
    for i in range(25):   # pasados los 20 de antes, la pantalla sigue atendiendo
        assert ingreso.login({**pantalla, "correo": f"x{i}@inventado.test"}, AHORA, ip, pantalla=True) == NO_ENTRA
    settings.RCE_LIMITE_FALLOS_ORIGEN = (26, timedelta(minutes=15))
    assert ingreso.login({**pantalla, "correo": "y@inventado.test"}, AHORA, ip, pantalla=True) == ocupado
    assert ingreso.definir_pin({"correo": "y@inventado.test", "pinNuevo": CLAVE}, AHORA, ip,
                               exigir_temporal=True) == ocupado
    assert _login(pedir)["ok"] is True   # ni la pantalla el del celular
    settings.MOVIL_LIMITE_FALLOS_ORIGEN = (26, timedelta(minutes=15))
    assert _login(pedir, correo="z@inventado.test") == NO_ENTRA
    assert _login(pedir) == ocupado


@con_bases
def test_g2_apagado_el_celular_sigue_con_20_y_la_pantalla_no_se_corta(pedir, dotacion):
    for i in range(20):
        _login(pedir, correo=f"nadie{i}@inventado.test", token=LLAVE_APP)
    assert _login(pedir, token=LLAVE_APP) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert ingreso.login({"correo": KINE}, AHORA, "127.0.0.1", pantalla=True)["error"] == "PIN_NO_DEFINIDO"   # la atiende


@con_bases
def test_m3_el_pin_temporal_limpia_el_bloqueo(pedir, dotacion, sin_llave):
    _enrolar(pedir)
    for _ in range(5):
        _login(pedir, pin="errada-inventada")
    Credencial.objects.filter(correo=KINE).update(fallos=3)
    pin = ingreso.emitir_pin_temporal(KINE, AHORA)
    cred = Credencial.objects.get(correo=KINE)
    assert (cred.fallos, cred.bloqueado_hasta) == (0, None)
    assert _definir(pedir, actual=pin, nuevo="otra-inventada-2") == {"ok": True}


@con_bases
def test_las_lecturas_van_por_post_con_la_sesion_exigida(pedir, leer, dotacion, sin_llave, settings):
    """Por GET la sesión queda en la URL (y en el registro de accesos del hosting)."""
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    assert pedir({"accion": "leer"}, token=None) == SESION
    assert pedir({"accion": "dotacion"}, token=None) == SESION
    assert pedir({"accion": "leer", "sesion": sesion}, token=None) == leer(sesion=sesion)
    assert pedir({"accion": "dotacion", "sesion": sesion}, token=None) == leer(recurso="dotacion", sesion=sesion)
    settings.MOVIL_SIN_LLAVE = False   # apagado: la respuesta de siempre
    for accion in ("leer", "dotacion"):
        assert pedir({"accion": accion}) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


@con_bases
def test_los_nombres_cifrados_se_leen_por_post_con_la_llave_de_estacion(pedir, leer, dotacion, sin_llave, settings):
    """Por GET la llave de estación queda en la URL (y en el registro de accesos del hosting)."""
    fila = {"episodioId": "ep-inventado", "registradoEn": "2026-12-12T10:00:00.000Z", "dato": "v1.aaaa.bbbb"}
    assert pedir({"accion": "guardarReferencia", "referencias": [fila]}, token=LLAVE_ESTACION)["ok"] is True
    r = pedir({"accion": "leerReferencia"}, token=LLAVE_ESTACION)
    assert r == leer(token=LLAVE_ESTACION, recurso="referencia") and len(r["referencias"]) == 1
    settings.RCE_SOLO_LECTURA = True   # es una lectura: sigue durante el corte
    assert pedir({"accion": "leerReferencia"}, token=LLAVE_ESTACION) == r
    settings.MOVIL_SIN_LLAVE = False   # apagado: la respuesta de siempre
    assert pedir({"accion": "leerReferencia"}, token=LLAVE_ESTACION) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


@con_bases
def test_cerrar_sesion_cierra_solo_la_que_se_presenta(pedir, dotacion, sin_llave, settings):
    _enrolar(pedir)
    _enrolar(pedir, correo=KINE2)
    pc, celular, otra = _login(pedir)["sesion"], _login(pedir)["sesion"], _login(pedir, correo=KINE2)["sesion"]
    pantalla, _ = ingreso.abrir_sesion(KINE, AHORA, pantalla=True)
    settings.RCE_SOLO_LECTURA = True   # salir se puede también durante el corte
    assert pedir({"accion": "cerrarSesion", "sesion": pc}, token=None) == {"ok": True}
    assert pedir({"accion": "inventario", "sesion": pc}, token=None) == SESION
    assert pedir({"accion": "cerrarSesion", "sesion": pc}, token=None) == SESION
    assert pedir({"accion": "cerrarSesion", "sesion": pantalla}, token=None) == SESION
    for viva in (celular, otra):
        assert pedir({"accion": "inventario", "sesion": viva}, token=None)["ok"] is True
    assert Sesion.objects.filter(pantalla=True).count() == 1
    settings.MOVIL_SIN_LLAVE = False   # apagado: la respuesta de siempre
    assert pedir({"accion": "cerrarSesion", "sesion": celular}) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


# --- Tercera revisión del PR #115 ----------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("vacio", [" ", "\t", [], [""]])
@pytest.mark.parametrize("campo", ["rutAutor", "autor"])
@pytest.mark.parametrize("tabla", ["controles", "eventos", "apk", "paraRce"])
def test_un_autor_en_blanco_no_es_un_autor(pedir, dotacion, sin_llave, tabla, campo, vacio):
    """« » o [] pasan por «trae autor» en JS, pero no son nadie: un registro anónimo que además esquiva el perfil."""
    _enrolar(pedir)
    sesion = _login(pedir)["sesion"]
    fila = {"id": "r1", "autor": vacio} if tabla == "paraRce" else {"id": "r1", campo: vacio}
    assert pedir({"accion": "sincronizar", "sesion": sesion, tabla: [fila]}, token=None) == SESION
    assert pedir({"accion": "sincronizar", "sesion": sesion, "eventos": [{**ESPEJO, campo: vacio}]}, token=None) == SESION
    assert pedir({"accion": "sincronizar", "sesion": sesion, "eventos": [dict(ESPEJO)]}, token=None)["ok"] is True


@con_bases
def test_el_pin_temporal_sirve_de_inmediato_aunque_se_haya_pasado_el_tope_por_correo(pedir, dotacion, sin_llave):
    _enrolar(pedir)
    for _ in range(10):
        _login(pedir, pin="errada-inventada")
        _login(pedir, correo=KINE2, pin="errada-inventada")
    ocupado = {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert _login(pedir) == ocupado
    pin = ingreso.emitir_pin_temporal(KINE, AHORA)
    assert _definir(pedir, actual=pin, nuevo="otra-inventada-2") == {"ok": True}
    assert _login(pedir, pin="otra-inventada-2")["ok"] is True
    assert _login(pedir, correo=KINE2) == ocupado   # solo el de esa persona
