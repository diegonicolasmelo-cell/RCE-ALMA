"""Registro de accesos (diseño 6.3): toda respuesta de la puerta del celular que entrega nombre o RUT de un paciente
deja UNA fila en `rce.RegistroAcceso` (quién, cuándo, desde dónde, qué acción y qué episodios). Datos inventados."""
from datetime import timedelta

import pytest

from movil import enlace, ingreso
from movil.pruebas.conftest import AHORA, KINE, con_bases
from rce.enrutador import ALIAS
from rce.logica import repo, repuesto
from rce.models import RegistroAcceso
from rce.pruebas.test_logica_camas import sembrar

PACIENTES = [{"cama": 3, "nombre": "Paciente Ficticio Tres", "edad": 64, "rut": "20111222-2"},
             {"cama": 5, "nombre": "", "edad": None, "rut": "19.333.444-K"}]


def _filas():
    return list(RegistroAcceso.objects.using(ALIAS).order_by("id").values("en", "quien", "desde", "accion",
                                                                           "episodios"))


def _rce_real(nombres="TRUE", rut="TRUE"):
    """El RCE de verdad (rce.logica): camas 3 y 5 ocupadas, enlace encendido, interruptores a gusto."""
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE", "KAPTUS_NOMBRES_CELULAR": nombres, "KAPTUS_RUT_CELULAR": rut,
             "SYNAPSE_URL": "https://synapse.inventado.test/visor?rut="})


@con_bases
def test_historias_con_nombres_deja_una_fila_con_los_episodios(pedir, dotacion):
    _rce_real()
    r = pedir({"accion": "historias", "correo": KINE, "camas": [5, 3, 4, 7]})
    assert [p["cama"] for p in r["pacientes"]] == [3, 5] and r["pacientes"][0]["nombre"] == "Paciente Ficticio Tres"
    assert _filas() == [{"en": AHORA, "quien": KINE, "desde": "127.0.0.1", "accion": "historias",
                         "episodios": ["pid-inventado-0003", "pid-inventado-0005"]}]


@con_bases
def test_historias_sin_identidad_no_deja_fila(pedir, dotacion):
    _rce_real(nombres="FALSE", rut="FALSE")
    r = pedir({"accion": "historias", "correo": KINE, "camas": [3, 5]})
    assert r["ok"] is True and "pacientes" not in r
    assert "pacientes" not in pedir({"accion": "historias", "correo": KINE, "camas": [4]})  # cama vacía
    assert _filas() == []


@con_bases
def test_solo_rut_tambien_es_identidad(pedir, dotacion):
    _rce_real(nombres="FALSE", rut="TRUE")
    r = pedir({"accion": "historias", "camas": [3]})
    assert r["pacientes"] == [{"cama": 3, "nombre": "", "edad": None, "rut": "20111222-2"}]
    assert [(f["quien"], f["episodios"]) for f in _filas()] == [("", ["pid-inventado-0003"])]


@con_bases
def test_una_sola_fila_por_peticion_aunque_salgan_varios_pacientes(pedir, dotacion, monkeypatch):
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": "TRUE"})
    monkeypatch.setattr(enlace, "historias_entrega", lambda camas, ahora: {
        "ok": True, "historias": [], "pacientes": PACIENTES + [{"cama": 6, "nombre": "Paciente Ficticio Seis"}],
        "censo": [{"cama": 3, "ocupada": True, "pid": "pid-inventado-0003"},
                  {"cama": 5, "ocupada": True, "pid": "pid-inventado-0005"},
                  {"cama": 6, "ocupada": True, "pid": "pid-inventado-0006"}]})
    pedir({"accion": "historias", "correo": KINE, "camas": [3, 5, 6]})
    pedir({"accion": "historias", "correo": KINE, "camas": [3, 5, 6]}, ahora=AHORA + timedelta(minutes=1))
    filas = _filas()
    assert len(filas) == 2  # una por petición, no una por paciente ni por campo
    assert filas[0]["episodios"] == ["pid-inventado-0003", "pid-inventado-0005", "pid-inventado-0006"]
    assert filas[1]["en"] == AHORA + timedelta(minutes=1)


@con_bases
def test_paciente_sin_pid_en_el_censo_queda_por_su_cama(pedir, dotacion, monkeypatch):
    """Si el RCE no dice el episodio de una cama que entregó nombre, el acceso igual queda, marcado por la cama."""
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": "TRUE"})
    monkeypatch.setattr(enlace, "historias_entrega", lambda camas, ahora: {
        "ok": True, "historias": [], "pacientes": PACIENTES[:1], "censo": []})
    pedir({"accion": "historias", "camas": [3]})
    assert [f["episodios"] for f in _filas()] == [["cama:3"]]


@con_bases
def test_ingreso_rce_deja_fila_con_el_pid(pedir, dotacion):
    _rce_real()
    r = pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 3, "rut": "20.111.222-2"}})
    assert r["estado"] == "sin_cambios" and r["paciente"]["nombre"] == "Paciente Ficticio Tres"
    assert [(f["accion"], f["quien"], f["episodios"]) for f in _filas()] == [
        ("ingresoRce", KINE, ["pid-inventado-0003"])]


@con_bases
def test_ingreso_sin_nombre_ni_rut_no_deja_fila(pedir, dotacion):
    """Regla nueva (RUT obligatorio, 13-dic-2026; antes una cama libre se ingresaba sin nombre ni RUT): sin RUT ni código
    de paciente se rechaza (FALTA_IDENTIFICACION) y no deja fila. Con un código (NN) se ingresa y devuelve el nombre
    provisorio «Sin nombre · cama N»: no es identidad. Los errores (OTRO_PACIENTE_EN_CAMA, CAMA_INVALIDA) tampoco la
    entregan."""
    _rce_real()
    r = pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 4}})
    assert r["ok"] is False and r["error"] == "RCE_FALTA_IDENTIFICACION"
    assert _filas() == []
    r = pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 4, "codHospital": "CP-INV-4"}})
    assert r["ok"] is True and r["paciente"]["nombre"].startswith("Sin nombre") and r["paciente"]["rut"] == ""
    assert pedir({"accion": "ingresoRce", "correo": KINE,
                  "datos": {"cama": 5, "rut": "20.111.222-2"}})["error"] == "RCE_OTRO_PACIENTE_EN_CAMA"
    assert _filas() == []


@con_bases
def test_las_demas_respuestas_no_dejan_fila(pedir, leer, dotacion):
    """egresoRce, guardarHistoria (texto anonimizado), inventario, lectura, dotación, login y la referencia cifrada
    no entregan nombre ni RUT en claro: no dejan fila."""
    _rce_real()
    from movil.pruebas.conftest import LLAVE_APP, LLAVE_ESTACION
    pedir({"accion": "guardarHistoria", "correo": KINE, "cama": 3, "pid": "pid-inventado-0003",
           "texto": "Paciente Ficticio Tres estable"})
    pedir({"accion": "egresoRce", "correo": KINE, "cama": 5, "pid": "pid-inventado-0005", "destino": "Domicilio"})
    pedir({"accion": "inventario"})
    pedir({"accion": "guardarReferencia", "referencias": [
        {"episodioId": "ep-ref-0001", "dato": "v1.aW52ZW50YWRv.ZGF0by1pbnZlbnRhZG8="}]},
        token=LLAVE_ESTACION)
    leer(token=LLAVE_ESTACION, recurso="referencia")
    leer(token=LLAVE_APP, desde="")
    leer(token=LLAVE_APP, recurso="dotacion")
    assert _filas() == []


@con_bases
def test_quien_es_el_de_la_sesion_si_la_hay(pedir, dotacion, settings):
    _rce_real()
    settings.MOVIL_EXIGIR_SESION = True
    token, _ = ingreso.abrir_sesion(KINE, AHORA)
    pedir({"accion": "historias", "camas": [3], "sesion": token})
    assert [f["quien"] for f in _filas()] == [KINE]


@con_bases
def test_si_no_se_puede_registrar_ni_en_el_repuesto_no_sale_la_identidad(pedir, dotacion, monkeypatch):
    _rce_real()

    def falla(*a, **k):
        raise RuntimeError("base caída (inventado)")

    monkeypatch.setattr(RegistroAcceso.objects, "using", falla)
    monkeypatch.setattr(repuesto, "guardar", falla)
    r = pedir({"accion": "historias", "correo": KINE, "camas": [3]})
    assert r == {"ok": False, "error": "ERROR_INTERNO"}
    # ingresoRce escribe: sin registro no queda nada y la app lo vuelve a mandar (13-dic-2026).
    r = pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 3, "pid": "pid-inventado-0003"}})
    assert r == {"ok": False, "error": "OCUPADO_REINTENTAR"}


@con_bases
def test_el_registro_no_entra_al_volcado_de_paridad(client, settings):
    """El escenario 12 pide historias con nombres (config_sembrada): deja filas en el registro, y el volcado final que
    se compara con el oráculo no las trae (no es una hoja del RCE ni del celular)."""
    from movil.pruebas import paridad
    esc, grab = paridad.cargar("12_historias")
    with paridad.corrida(esc, settings) as ctx:
        paridad.sembrar(ctx)
        paridad.ejecutar(ctx, client, grab["pasos"])
        final = paridad.volcar_final(ctx, client)
    assert _filas(), "el escenario debía entregar nombres"
    assert all("ACCESO" not in h.upper() for h in final["hojas"])
    assert not any("rce_x_registro_acceso" in repr(v) for v in final.values())


@con_bases
def test_ingreso_rce_con_interruptores_apagados_no_entrega_identidad_ni_deja_fila(pedir, dotacion):
    """Revisión G1: ingresoRce sobre una cama ocupada no baja nombre ni RUT si los interruptores están apagados."""
    _rce_real(nombres="FALSE", rut="FALSE")
    r = pedir({"accion": "ingresoRce", "correo": KINE, "datos": {"cama": 3, "pid": "pid-inventado-0003"}})
    assert r["estado"] == "sin_cambios"
    assert r["paciente"] == {"cama": 3, "nombre": "", "edad": None, "rut": ""}
    assert _filas() == []
