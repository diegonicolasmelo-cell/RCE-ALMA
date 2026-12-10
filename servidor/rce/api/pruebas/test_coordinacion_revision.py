"""Revisión de seguridad del PR #46 (familia 2b, modo Coordinación): una prueba por punto. Todo inventado."""
from datetime import timedelta

from django.contrib.auth import hashers

from coordinacion.models import FallosCoordRce, IntentosCoordRce, SesionRce
from rce.api.pruebas.test_coordinacion import CLAVE, codigo, cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import coordinacion as coord
from rce.logica import repo

OTRO_KINE = "kine.dos@inventado.test"


def _entrar_como(quien, usuario="mcc@inventado.test", clave="mala", cod="000000", ahora=AHORA):
    return coord.entrar({"usuario": usuario, "clave": clave, "codigo": cod}, ahora, quien)


def _auditoria(accion):
    return [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == accion]


# --- 1. COORD_ENTRAR: misma respuesta y costo, bloqueo por persona + cuenta, tope global, sin carrera -------------

@con_bases
def test_cuenta_inexistente_responde_y_se_bloquea_igual_que_una_que_existe(cuenta):
    for usuario in ("nadie@inventado.test", "mcc@inventado.test"):
        assert [_entrar_como(KINE, usuario)["error"] for _ in range(3)] == ["Usuario o clave incorrectos."] * 3
        assert _entrar_como(KINE, usuario)["error"] == "Demasiados intentos. Vuelve a probar en 15 minutos."


@con_bases
def test_cuenta_inexistente_calcula_un_hash_igual(cuenta, monkeypatch):
    llamadas = []
    real = hashers.check_password
    monkeypatch.setattr(coord, "check_password", lambda *a, **k: llamadas.append(1) or real(*a, **k))
    _entrar_como(KINE, "nadie@inventado.test")
    assert llamadas == [1]


@con_bases
def test_un_kine_no_deja_afuera_a_la_coordinadora(cuenta):
    for _ in range(3):
        _entrar_como(OTRO_KINE)
    assert _entrar_como(OTRO_KINE, clave=CLAVE, cod=codigo(cuenta))["error"].startswith("Demasiados intentos")
    r = _entrar_como(KINE, clave=CLAVE, cod=codigo(cuenta))
    assert r["ok"] and r["data"]["firma"] == "MCC"


@con_bases
def test_tope_global_holgado_por_cuenta(cuenta):
    for i in range(coord.TOPE_CUENTA // coord.MAX_INTENTOS):
        for _ in range(coord.MAX_INTENTOS):
            _entrar_como(f"kine{i}@inventado.test")
    assert _entrar_como(KINE, clave=CLAVE, cod=codigo(cuenta))["error"].startswith("Demasiados intentos")
    assert [f["RESUMEN"] for f in _auditoria("COORD_BLOQUEO")][-1].endswith("(tope global): espera de 15 minutos")
    despues = AHORA + timedelta(minutes=coord.ESPERA_MIN, seconds=1)
    assert _entrar_como(KINE, clave=CLAVE, cod=codigo(cuenta), ahora=despues)["ok"]


@con_bases
def test_la_ventana_del_tope_global_vuelve_a_cero(cuenta):
    for i in range(coord.TOPE_CUENTA - 1):
        _entrar_como(f"kine{i}@inventado.test")
    tarde = AHORA + timedelta(minutes=coord.VENTANA_CUENTA_MIN, seconds=1)
    _entrar_como("otro@inventado.test", ahora=tarde)
    assert _auditoria("COORD_BLOQUEO") == []


@con_bases
def test_el_fallo_cuenta_aunque_otra_peticion_haya_leido_antes(cuenta, monkeypatch):
    """Dos peticiones paralelas: la segunda trae la fila leída con n viejo; el UPDATE con F() cuenta igual."""
    for _ in range(2):
        _entrar_como(KINE)
    real = IntentosCoordRce.objects.select_for_update

    class Vieja:
        def get_or_create(self, **kw):
            fila, creada = real().get_or_create(**kw)
            fila.n = 0
            return fila, creada

    monkeypatch.setattr(IntentosCoordRce.objects, "select_for_update", lambda: Vieja())
    _entrar_como(KINE)
    assert _entrar_como(KINE, clave=CLAVE, cod=codigo(cuenta))["error"].startswith("Demasiados intentos")


@con_bases
def test_los_contadores_no_guardan_el_texto(cuenta):
    _entrar_como(KINE, "secreto-tecleado@inventado.test")
    assert all(len(c) == 64 and "secreto" not in c for c in IntentosCoordRce.objects.values_list("clave", flat=True))


# --- 2. La auditoría dice qué kine actuó ----------------------------------------------------------------------------

@con_bases
def test_auditoria_registra_al_kine_en_fallos_bloqueos_y_entrada(entrar):
    for _ in range(3):
        entrar(clave="mala")
    filas = repo.leer("AUDIT_LOG")
    assert [f["ACCION"] for f in filas] == ["COORD_INTENTO_FALLIDO"] * 3 + ["COORD_BLOQUEO"]
    assert {(f["USUARIO_EMAIL"], f["FIRMA"], f["ID_ENTIDAD"]) for f in filas} == {(KINE, "MCC", "mcc@inventado.test")}


# --- 3. Largo máximo en CORREGIR y fecha real en CORREGIR_EVENTO ----------------------------------------------------

@con_bases
def test_corregir_rechaza_texto_largo_sin_escribir(entrar, pedir, sesion):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3", "NOMBRE": "Uno"})
    token = entrar()["data"]["token"]
    r = pedir("COORD_CORREGIR", {"token": token, "idCama": "3", "cambios": {"NOMBRE": "x" * 151}}, token=sesion)
    assert r == {"ok": False, "error": "Nombre: máximo 150 caracteres.", "codigo": "VALIDACION"}
    r = pedir("COORD_CORREGIR", {"token": token, "idCama": "3", "cambios": {"DIAGNOSTICO": "d" * 500}}, token=sesion)
    assert r["ok"]
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["NOMBRE"] == "Uno"


@con_bases
def test_corregir_evento_con_fecha_imposible_es_validacion(entrar, pedir, sesion):
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "ev-1", "ID_CAMA": "3", "HORA": "2026-12-09 10:00", "CODIGO": "X"})
    token = entrar()["data"]["token"]
    r = pedir("COORD_CORREGIR_EVENTO", {"token": token, "idEvento": "ev-1", "fecha": "2026-02-30", "hora": "08:00",
                                        "motivo": "inventado"}, token=sesion)
    assert r == {"ok": False, "error": "Esa fecha no existe.", "codigo": "VALIDACION"}
    assert repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", "ev-1")["HORA"] == "2026-12-09 10:00"


# --- 4. Cambiar clave, clave temporal y tope de sesiones ------------------------------------------------------------

@con_bases
def test_cambiar_clave_cierra_las_otras_sesiones(entrar, pedir, sesion):
    vieja = entrar()["data"]["token"]
    actual = entrar()["data"]["token"]
    r = pedir("COORD_CAMBIAR_CLAVE", {"token": actual, "actual": CLAVE, "nueva": "Otra-clave-inventada-9"}, token=sesion)
    assert r["ok"]
    assert pedir("COORD_ESTADO", {"token": vieja}, token=sesion)["data"]["viva"] is False
    assert pedir("COORD_ESTADO", {"token": actual}, token=sesion)["data"]["viva"] is True


@con_bases
def test_cambiar_clave_cuenta_los_fallos_de_la_actual(entrar, pedir, sesion):
    token = entrar()["data"]["token"]
    datos = {"token": token, "actual": "mala", "nueva": "Otra-clave-inventada-9"}
    assert [pedir("COORD_CAMBIAR_CLAVE", datos, token=sesion)["error"] for _ in range(3)] == \
        ["La clave actual no coincide."] * 3
    r = pedir("COORD_CAMBIAR_CLAVE", {**datos, "actual": CLAVE}, token=sesion)
    assert r["error"].startswith("Demasiados intentos")
    assert entrar()["error"].startswith("Demasiados intentos")
    assert [f["RESUMEN"] for f in _auditoria("COORD_INTENTO_FALLIDO")] == ["clave actual incorrecta al cambiarla"] * 3


@con_bases
def test_sesion_con_clave_temporal_solo_cambia_la_clave(entrar, pedir, sesion, cuenta):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3"})
    FallosCoordRce.objects.create(usuario=cuenta, temporal=True)
    token = entrar()["data"]["token"]
    for accion in ("COORD_FICHA", "COORD_CORREGIR", "COORD_RESTABLECER", "COORD_CORREGIR_EVENTO",
                   "COORD_PIN_RESTABLECER"):
        r = pedir(accion, {"token": token, "idCama": "3"}, token=sesion)
        assert (r["ok"], r["codigo"], r["error"]) == (False, "NO_AUTORIZADO", coord.TEMPORAL), accion
    assert pedir("COORD_ESTADO", {"token": token}, token=sesion)["data"]["viva"] is True
    r = pedir("COORD_CAMBIAR_CLAVE", {"token": token, "nueva": "Otra-clave-inventada-9"}, token=sesion)
    assert r["ok"]
    assert pedir("COORD_FICHA", {"token": token, "idCama": "3"}, token=sesion)["ok"]


@con_bases
def test_tope_de_sesiones_por_cuenta_cierra_la_mas_vieja(entrar, pedir, sesion, cuenta):
    tokens = []
    for i in range(coord.MAX_SESIONES + 1):
        tokens.append(pedir("COORD_ENTRAR", {"usuario": "mcc@inventado.test", "clave": CLAVE, "codigo": codigo(cuenta)},
                            token=sesion, ahora=AHORA + timedelta(seconds=i))["data"]["token"])
    assert SesionRce.objects.filter(usuario=cuenta).count() == coord.MAX_SESIONES
    vivas = [pedir("COORD_ESTADO", {"token": t}, token=sesion, ahora=AHORA + timedelta(seconds=9))["data"]["viva"]
             for t in tokens]
    assert vivas == [False] + [True] * coord.MAX_SESIONES
