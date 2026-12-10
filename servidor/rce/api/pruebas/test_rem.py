"""Pruebas propias de la familia 2i, parte 2 (GENERAR_REM y GET_AUDITORIA) que la paridad no cubre: las cifras de la
hoja visual REM_28 contra lo que escribió el código de Diego, el texto (solo cambia la última línea), registro de
accesos, topes, candado, firma de la sesión, idempotencia y bordes de las auxiliares. Todo inventado (@inventado.test).
"""
import logging
from contextlib import contextmanager

import pytest

from rce.api.pruebas import paridad
from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import auditoria_calidad, candado, rem, repo
from rce.models import RegistroAcceso

P1, P2 = "pid-inventado-1", "pid-inventado-2"
NOMBRE1 = "Paciente Inventado Uno"
ULTIMA_DIEGO = "✅ Hoja «REM_28» actualizada en la planilla con el detalle por sexo, edad y diagnóstico."


@pytest.fixture
def coord(db):
    """Una sesión de coordinación viva (la de las COORD_*): GENERAR_REM la exige (Diego 7.27, 10-dic-2026)."""
    from django.contrib.auth import get_user_model

    from coordinacion.cuentas import permiso_administrar
    from rce.api.pruebas.test_despachador import AHORA
    from rce.logica import coordinacion
    u = get_user_model().objects.create_user(username="mcc@inventado.test", email="mcc@inventado.test",
                                             password="clave-inventada-coord")
    u.user_permissions.add(permiso_administrar())
    return coordinacion.abrir_sesion(u, "MCC", AHORA)


@pytest.fixture
def pedir_rem(pedir, coord):
    def _pedir_rem(datos, token=None, **k):
        return pedir("GENERAR_REM", {**datos, "coordToken": coord} if isinstance(datos, dict) else datos, token=token,
                     **k)
    return _pedir_rem


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))


@pytest.fixture
def unidad(db):
    for i in range(1, 4):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": P1, "NOMBRE": NOMBRE1, "FECHA_INGRESO": "2026-11-05",
        "EDAD": 45, "SEXO": "F", "DIAG_REM": "ACV"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-11-05-Dia", "ID_CAMA": "1", "PATIENT_ID": P1,
                                  "TURNO_KEY": "2026-11-05-Dia", "FECHA": "2026-11-05", "TURNO": "Dia",
                                  "ES_INGRESO": True, "RESP_KTR_CANT": 2})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-11-06-Dia", "ID_CAMA": "1", "PATIENT_ID": P1,
                                  "TURNO_KEY": "2026-11-06-Dia", "FECHA": "2026-11-06", "TURNO": "Dia",
                                  "EVAL_T_MRC": 40})


# --- Registro ----------------------------------------------------------------------------------------------------------

def test_registradas_como_diego_mas_identidad():
    from rce.api import registro
    p = registro.portadas()
    assert p["GENERAR_REM"].auditada and p["GENERAR_REM"].identidad
    assert not p["GET_AUDITORIA"].auditada and p["GET_AUDITORIA"].identidad


# --- Hoja REM_28: las cifras de Diego, celda a celda -------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("nombre", ["01_rem_validacion", "02_rem_mes", "04_rem_celular"])
def test_cifras_rem28_iguales_a_la_hoja_que_escribe_diego(client, nombre):
    esc, grab = paridad.cargar("2i-2", nombre)
    with paridad.corrida(esc) as ctx:
        paridad.sembrar(ctx)
        obtenidas = paridad.ejecutar(ctx, client)
    comparadas = 0
    for paso, o in zip(grab["pasos"], obtenidas):
        hoja = paso.get("hojaREM28")
        if not hoja or not o.get("ok"):
            continue
        for (fila, col), valor in rem.celdas_rem28(o["data"]["rem28"]).items():
            assert hoja[str(fila)][col - 1] == valor, (nombre, fila, col)
            comparadas += 1
        assert set(hoja) == {str(f) for f, _ in rem.celdas_rem28(o["data"]["rem28"])}
    assert comparadas >= 2 * 801   # 801 casillas por REM generado; al menos dos pasos en cada escenario


@con_bases
@pytest.mark.parametrize("nombre", ["01_rem_validacion", "02_rem_mes", "04_rem_celular"])
def test_texto_rem_solo_cambia_la_ultima_linea(client, nombre):
    esc, grab = paridad.cargar("2i-2", nombre)
    with paridad.corrida(esc) as ctx:
        paridad.sembrar(ctx)
        obtenidas = paridad.ejecutar(ctx, client)
    vistos = 0
    for paso, o in zip(grab["pasos"], obtenidas):
        g = paso["respuesta"]
        if g.get("ok") and o.get("ok") and "textoREM" in g["data"]:
            a, b = g["data"]["textoREM"].split("\n"), o["data"]["textoREM"].split("\n")
            assert a[:-1] == b[:-1] and a[-1] == ULTIMA_DIEGO and "no se genera" in b[-1]
            vistos += 1
    assert vistos >= 2


def test_celdas_rem28_cubren_todas_las_casillas_de_diego():
    vacio = {"T": 0, "H": 0, "M": 0, **{r + s: 0 for r in rem.RANGOS for s in "HM"}}
    r28 = {"A": {"ingresos": vacio, "pti": vacio, "porDiagnostico": {d: vacio for d in rem.DIAGS},
                 "egresosAlta": vacio, "egresosFallecimiento": vacio},
           "B2": vacio, "B3": vacio, "B4": vacio,
           "B6": {"fisioterapia": 0, "ejercicios": 0, "educacion": 0, "respiratoria": 0, "total": 0},
           "codigos": {c: {"actividades": 0, "beneficiarios": 0} for c in rem.CODIGOS}}
    celdas = rem.celdas_rem28(r28)
    # filaA: 3 + 28 + 1 = 32 celdas × 21 filas; filaB: 1 + 14 + 1 = 16 × 6; B.6: 5; códigos: 4 × 7.
    assert len(celdas) == 32 * 21 + 16 * 6 + 5 + 4 * 7


# --- Escritura: firma de la sesión, idempotencia, candado, topes -------------------------------------------------------

@con_bases
def test_generar_rem_firma_de_la_sesion_y_misma_fila(pedir, pedir_rem, sesion, unidad):
    datos = {"anio": "2026", "mes": "11", "email": "otro@inventado.test", "firmaKine": "KU1",
             "GENERADO_POR": "otro@inventado.test"}
    r1 = pedir_rem(datos, token=sesion)
    r2 = pedir_rem(datos, token=sesion)
    assert r1["ok"] and r2["ok"] and r1["data"]["ingresos"] == 1 and r1["data"]["evalIntermedia"] == 1
    filas = repo.leer("ESTADISTICAS_REM")
    assert len(filas) == 1 and filas[0]["MES"] == "2026-11" and filas[0]["GENERADO_POR"] == KINE
    assert filas[0]["INGRESOS"] == 1 and filas[0]["SUM_KTR"] == 2 and filas[0]["KTR_PROM"] == 1
    auditoria = [(f["ACCION"], f["USUARIO_EMAIL"]) for f in repo.leer("AUDIT_LOG")]
    assert auditoria == [("GENERAR_REM", KINE)] * 2


# --- Diego 7.27 (10-dic-2026): el REM lo generan solo los coordinadores, con su sesión ------------------------------

@con_bases
@pytest.mark.parametrize("extra", [{}, {"coordToken": ""}, {"coordToken": "token-que-no-existe"},
                                   {"coordToken": {"x": 1}}, {"coordToken": "a" * 5000}, {"token": "«coord»"}])
def test_sin_sesion_de_coordinacion_no_genera_ni_audita(pedir, sesion, unidad, coord, extra):
    r = pedir("GENERAR_REM", {"anio": "2026", "mes": "11", **extra}, token=sesion)
    assert r == {"ok": False, "codigo": "NO_AUTORIZADO",
                 "error": "Tu sesión de coordinación expiró. Vuelve a entrar con tu clave."}
    assert repo.leer("ESTADISTICAS_REM") == [] and repo.leer("AUDIT_LOG") == [] and _accesos() == []


@con_bases
def test_la_sesion_se_revisa_antes_que_anio_y_mes(pedir, sesion, unidad, coord):
    """Sin sesión de coordinación, ni siquiera un rechazo de año/mes deja su fila GENERAR_REM_RECHAZADO."""
    r = pedir("GENERAR_REM", {"anio": "abc", "mes": "13"}, token=sesion)
    assert r["codigo"] == "NO_AUTORIZADO" and repo.leer("AUDIT_LOG") == []


@con_bases
def test_clave_temporal_no_genera_rem(pedir, sesion, unidad, coord):
    from coordinacion.models import FallosCoordRce, SesionRce
    FallosCoordRce.objects.create(usuario=SesionRce.objects.get().usuario, temporal=True)
    r = pedir("GENERAR_REM", {"anio": "2026", "mes": "11", "coordToken": coord}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "NO_AUTORIZADO" and "temporal" in r["error"]
    assert repo.leer("ESTADISTICAS_REM") == [] and repo.leer("AUDIT_LOG") == []


@con_bases
def test_con_sesion_de_coordinacion_audita_con_la_firma_de_la_persona(pedir_rem, sesion, unidad):
    r = pedir_rem({"anio": "2026", "mes": "11"}, token=sesion)
    assert r["ok"] and r["data"]["fuente"] == "EVOLUCION" and r["data"]["paralelo"] is None
    assert [(f["ACCION"], f["USUARIO_EMAIL"], f["FIRMA"]) for f in repo.leer("AUDIT_LOG")] == [
        ("GENERAR_REM", KINE, "KU1")]


@con_bases
@pytest.mark.parametrize("mes", ["0", "00", "13", "99"])
def test_mes_fuera_de_1_a_12_se_rechaza_sin_escribir(pedir, pedir_rem, sesion, unidad, mes):
    r = pedir_rem({"anio": "2026", "mes": mes}, token=sesion)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": "Indica año y mes válidos."}
    assert repo.leer("ESTADISTICAS_REM") == []
    assert [f["ACCION"] for f in repo.leer("AUDIT_LOG")] == ["GENERAR_REM_RECHAZADO"]


@con_bases
@pytest.mark.parametrize("datos, error", [
    ({"anio": {"x": 1}, "mes": "11"}, "El campo «anio» debe ser texto o número."),
    ({"anio": "2026", "mes": [11]}, "El campo «mes» debe ser texto o número."),
    ({"anio": "2026", "mes": True}, "El campo «mes» debe ser texto o número."),
    ({"anio": "2" * 11, "mes": "11"}, "El campo «anio» pasa de 10 caracteres."),
])
def test_topes_y_tipos(pedir, pedir_rem, sesion, unidad, datos, error):
    assert pedir_rem(datos, token=sesion) == {"ok": False, "codigo": "VALIDACION", "error": error}
    assert repo.leer("ESTADISTICAS_REM") == [] and _accesos() == []


@con_bases
def test_candado_ocupado_no_escribe(pedir, pedir_rem, sesion, unidad, monkeypatch):
    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    r = pedir_rem({"anio": "2026", "mes": "11"}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "LOCK_TIMEOUT"
    assert repo.leer("ESTADISTICAS_REM") == [] and _accesos() == []


@con_bases
@pytest.mark.parametrize("anio", ["0000", "1999", "2019", "2101", "9999"])
def test_anio_fuera_de_2020_a_2100_se_rechaza_sin_escribir(pedir, pedir_rem, sesion, unidad, anio):
    r = pedir_rem({"anio": anio, "mes": "11"}, token=sesion)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": "Indica año y mes válidos."}
    assert repo.leer("ESTADISTICAS_REM") == [] and _accesos() == []
    assert [f["ACCION"] for f in repo.leer("AUDIT_LOG")] == ["GENERAR_REM_RECHAZADO"]


@pytest.mark.parametrize("anio, ok_", [("2020", True), ("2100", True), (2026, True), ("2019", False), ("2101", False)])
def test_bordes_del_anio(anio, ok_):
    assert (rem.validar(anio, "1") is not None) is ok_


@con_bases
def test_el_calculo_corre_fuera_del_candado_y_el_upsert_dentro(pedir, pedir_rem, sesion, unidad, monkeypatch):
    original_candado, original_calcular, original_upsert = candado.bajo_candado, rem._calcular, repo.upsert
    dentro, visto = [False], []

    @contextmanager
    def espia(nombre, espera_s=30):
        with original_candado(nombre, espera_s):
            dentro[0] = True
            try:
                yield
            finally:
                dentro[0] = False

    def calcular(*a, **k):
        visto.append(("calcular", dentro[0]))
        return original_calcular(*a, **k)

    def upsert(*a, **k):
        visto.append(("upsert", dentro[0]))
        return original_upsert(*a, **k)

    monkeypatch.setattr(candado, "bajo_candado", espia)
    monkeypatch.setattr(rem, "_calcular", calcular)
    monkeypatch.setattr(repo, "upsert", upsert)
    r = pedir_rem({"anio": "2026", "mes": "11"}, token=sesion)
    assert r["ok"] and r["data"]["ingresos"] == 1
    assert visto == [("calcular", False), ("upsert", True)]


@con_bases
def test_un_fallo_del_calculo_no_toma_candado_ni_escribe(pedir, pedir_rem, sesion, unidad, monkeypatch, caplog):
    def falla(*a, **k):
        raise RuntimeError(NOMBRE1)

    def sin_candado(*a, **k):
        raise AssertionError("no debía tomar el candado")

    monkeypatch.setattr(rem, "_calcular", falla)
    monkeypatch.setattr(candado, "bajo_candado", sin_candado)
    with caplog.at_level(logging.DEBUG):
        r = pedir_rem({"anio": "2026", "mes": "11"}, token=sesion)
    assert r == {"ok": False, "codigo": "INTERNO", "error": "generarREM: RuntimeError"}
    assert NOMBRE1 not in caplog.text and repo.leer("ESTADISTICAS_REM") == [] and _accesos() == []


@con_bases
def test_un_fallo_al_escribir_no_se_traga_ni_deja_nombres_en_el_log(pedir, pedir_rem, sesion, unidad, monkeypatch, caplog):
    def falla(*a, **k):
        raise RuntimeError(NOMBRE1)

    monkeypatch.setattr(repo, "upsert", falla)
    with caplog.at_level(logging.DEBUG):
        r = pedir_rem({"anio": "2026", "mes": "11"}, token=sesion)
    assert r == {"ok": False, "codigo": "INTERNO", "error": "generarREM: RuntimeError"}
    assert NOMBRE1 not in caplog.text and repo.leer("ESTADISTICAS_REM") == []


# --- Registro de accesos y nada de identidad fuera de la respuesta -----------------------------------------------------

@con_bases
def test_generar_rem_con_nombres_deja_registro_de_acceso(pedir, pedir_rem, sesion, unidad):
    r = pedir_rem({"anio": "2026", "mes": "11"}, token=sesion)
    assert r["data"]["detalle"]["ingresos"]["filas"][0]["nombre"] == NOMBRE1
    assert _accesos() == [(KINE, "rce:GENERAR_REM", [P1])]
    pedir_rem({"anio": "2026", "mes": "05"}, token=sesion)       # mes sin filas: sin nombres, sin fila
    assert len(_accesos()) == 1
    for hoja in ("AUDIT_LOG", "ESTADISTICAS_REM"):
        assert NOMBRE1 not in str(repo.leer(hoja))


@con_bases
def test_auditoria_deja_registro_de_las_camas_con_hallazgos(pedir, pedir_rem, sesion, unidad):
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "2"), {
        "ID_CAMA": "2", "OCUPADA": True, "PATIENT_ID": P2, "FECHA_INGRESO": "2026-12-10"})   # sin hallazgos
    r = pedir("GET_AUDITORIA", {}, token=sesion)
    assert r["ok"] and [f["cama"] for f in r["data"]["filas"]] == ["1"] and r["data"]["filas"][0]["nombre"] == NOMBRE1
    assert _accesos() == [(KINE, "rce:GET_AUDITORIA", [P1])]
    assert repo.leer("AUDIT_LOG") == []


@con_bases
def test_detalle_recortado_registra_solo_lo_que_sale(db):
    det = rem._Detalle()
    for i in range(305):
        det.add("x", {"cama": "", "nombre": f"N{i}", "fecha": f"2026-11-{i % 28 + 1:02d}"}, f"pid-inventado-{i}")
    det.add("x", {"cama": "4", "nombre": "(sin nombre)", "fecha": "2026-11-01"}, "")
    entregados = []
    out = det.cerrar(300, entregados)
    assert out["x"]["n"] == 306 and out["x"]["recortada"] and len(out["x"]["filas"]) == 300
    assert len(entregados) == 299 and all(e.startswith("pid-inventado-") for e in entregados)


# --- Auxiliares ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("key, siguiente", [
    ("2026-12-10-Dia", "2026-12-10-Noche"),
    ("2026-11-30-Noche", "2026-12-01-Dia"),
    ("2026-12-31-Noche", "2027-01-01-Dia"),
    ("2028-02-28-Noche", "2028-02-29-Dia"),
    ("basura", "NaN-aN-aN-Dia"),
    ("2026-13-01-Noche", "2027-01-02-Dia"),
])
def test_turno_siguiente_como_js(key, siguiente):
    assert auditoria_calidad.turno_siguiente(key) == siguiente


@pytest.mark.parametrize("anio, mm, texto", [("2026", "07", "julio de 2026"), ("2027", "01", "enero de 2027"),
                                             ("0050", "12", "diciembre de 1950")])
def test_nombre_mes(anio, mm, texto):
    assert rem.nombre_mes(anio, mm) == texto


@pytest.mark.parametrize("edad, rango", [(14, ""), ("15", "15-19"), (19.9, "15-19"), ("57 años", "55-59"),
                                         (79, "75-79"), (80, "80+"), ("", ""), (None, "")])
def test_rango(edad, rango):
    assert rem.rango(edad) == rango


@pytest.mark.parametrize("x, sexo", [("M", "H"), ("masculino", "H"), (" f", "M"), ("Femenino", "M"), ("", ""),
                                     (None, ""), ("X", "")])
def test_sexo(x, sexo):
    assert rem.sexo(x) == sexo


# --- Guardia de Diego build/checks/rem.js (su fixture y sus cifras esperadas, celda a celda) -------------------------

@con_bases
def test_guardia_rem_js_de_diego():
    from datetime import datetime, timezone
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "PATIENT_ID": "p1", "EDAD": 45, "SEXO": "M", "DIAG_REM": "ACV",
                                   "OCUPADA": True})
    for a in ({"ID_ARCHIVO": "A2", "PATIENT_ID": "p2", "EDAD": 82, "SEXO": "F", "FECHA_EGRESO": "2026-07-10",
               "MOTIVO_EGRESO": "Traslado a sala"},
              {"ID_ARCHIVO": "A3", "PATIENT_ID": "p3", "EDAD": 60, "SEXO": "M", "DIAG_REM": "COVID-19",
               "FECHA_EGRESO": "2026-07-20", "MOTIVO_EGRESO": "Fallecimiento"}):
        repo.insertar("ARCHIVO_PACIENTES", a)
    for e in (
        {"PATIENT_ID": "p1", "FECHA": "2026-07-02", "TURNO_KEY": "2026-07-02-Dia", "ES_INGRESO": True,
         "KTM_REALIZADA": True, "KTM_NIVEL_KTR": 2, "KTM_CANT": 1, "RESP_KTR_CANT": 2, "EVAL_T_MRC": 40,
         "VENT_SOPORTE": "VM"},
        {"PATIENT_ID": "p1", "FECHA": "2026-07-03", "TURNO_KEY": "2026-07-03-Dia", "KTM_REALIZADA": True,
         "KTM_NIVEL_KTR": 4, "RESP_KTR_CANT": 3, "EVAL_T_FSS": 28, "KTM_EMS": True, "EDU_REALIZADA": True,
         "KTM_IMT": True, "VENT_SOPORTE": "VM"},
        {"PATIENT_ID": "p1", "FECHA": "2026-07-03", "TURNO_KEY": "2026-07-03-Noche", "KTM_REALIZADA": True,
         "KTM_NIVEL_KTR": 4, "KTM_CANT": 2, "RESP_KTR_CANT": 1, "EVAL_T_PIM": 30, "VENT_SOPORTE": "VNI"},
        {"PATIENT_ID": "p1", "FECHA": "2026-07-04", "TURNO_KEY": "2026-07-04-Dia", "KTM_REALIZADA": True,
         "KTM_NIVEL_KTR": 5, "TQT_CAMBIO": True, "INTUB_OCURRIO": True},
    ):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": e["TURNO_KEY"], **e})
    for e in (
        {"PATIENT_ID": "p2", "FECHA": "2026-06-28", "TURNO_KEY": "2026-06-28-Dia", "ES_INGRESO": True, "PAC_EDAD": 82,
         "PAC_SEXO": "F"},
        {"PATIENT_ID": "p2", "FECHA": "2026-06-30", "TURNO_KEY": "2026-06-30-Dia", "KTM_REALIZADA": True,
         "KTM_NIVEL_KTR": 4},
        {"PATIENT_ID": "p2", "FECHA": "2026-07-01", "TURNO_KEY": "2026-07-01-Dia", "KTM_REALIZADA": True,
         "KTM_NIVEL_KTR": 4, "RESP_KTR_CANT": 2},
    ):
        repo.insertar("EVOLUCIONES_ARCHIVO", {"ID_EVOLUCION": e["TURNO_KEY"], **e})
    repo.insertar("REINTUBACIONES", {"ID_REINTUB": "R1", "PATIENT_ID": "p1", "FECHA": "2026-07-05"})

    r = rem.generar_rem("2026", "7", email="x@inventado.test", ahora=datetime(2026, 8, 1, 15, tzinfo=timezone.utc),
                        entregados=[])
    assert r["ok"]
    d = r["data"]
    assert (d["ingresos"], d["egresosAlta"], d["egresosFallecimiento"], d["evalInicial"], d["evalIntermedia"]) == (
        1, 1, 1, 1, 1)
    assert (d["sumKTR"], d["sumKTM"], d["sesiones"], d["turnosEMS"], d["turnosEdu"], d["turnosIMT"]) == (8, 6, 14, 1, 1, 1)
    assert (d["pto"], d["asistenciasVA"]) == (1, 4)
    c = rem.celdas_rem28(d["rem28"])
    assert (c[(27, 4)], c[(28, 4)], c[(29, 4)], c[(29, 19)], c[(27, 36)]) == (1, 1, 1, 1, 1)
    assert (c[(57, 4)], c[(59, 4)], c[(67, 4)], c[(79, 4)], c[(90, 4)], c[(90, 25)]) == (1, 1, 1, 1, 14, 14)
    assert (c[(100, 4)], c[(120, 4)]) == (6, 9)
    assert [c[(129, k)] for k in (5, 6, 7, 10)] == [1, 1, 1, 1]
    assert (c[(174, 5)], c[(174, 6)], c[(170, 5)]) == (1, 1, 4)


@con_bases
def test_fuente_rem_por_defecto_como_siembra_diego():
    """Sin filas en CONFIG valen las que siembra Diego (esquema.gs, 0b22283): PARALELO desde 2026-12."""
    from rce.logica import config
    assert config.valor("FUENTE_REM") == "PARALELO" and config.valor("FUENTE_REM_DESDE") == "2026-12"
    assert (rem.fuente("2026-11"), rem.fuente("2026-12"), rem.fuente("2027-03")) == ("EVOLUCION", "PARALELO", "PARALELO")


# --- Modo PARALELO (diciembre, KAPTUS_*): nombres solo con registro de acceso, nunca RUT ------------------------------

P_CEL = "pid-inventado-solo-celular"
NOMBRE_CEL = "Paciente Solo Celular"
RUT1, RUT_CEL = "11.111.111-1", "22.222.222-2"


@pytest.fixture
def diciembre_paralelo(db):
    """Dos pacientes con nombre y RUT inventados. P1 tiene evolución y celular en diciembre; P_CEL ingresó en octubre
    y en diciembre SOLO tiene registros del celular: su nombre sale únicamente en `paralelo.diferencias`."""
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": P1, "NOMBRE": NOMBRE1, "RUT": RUT1,
                                   "FECHA_INGRESO": "2026-12-03", "EDAD": 45, "SEXO": "F", "DIAG_REM": "ACV"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "2", "OCUPADA": True, "PATIENT_ID": P_CEL, "NOMBRE": NOMBRE_CEL,
                                   "RUT": RUT_CEL, "FECHA_INGRESO": "2026-10-20", "EDAD": 60, "SEXO": "M",
                                   "DIAG_REM": "TEC"})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-03-Dia", "ID_CAMA": "1", "PATIENT_ID": P1,
                                  "TURNO_KEY": "2026-12-03-Dia", "FECHA": "2026-12-03", "TURNO": "Dia",
                                  "ES_INGRESO": True, "RESP_KTR_CANT": 2})
    for i, (pid, cama, fecha) in enumerate([(P1, "1", "2026-12-04"), (P_CEL, "2", "2026-12-05"),
                                            (P_CEL, "2", "2026-12-06")]):
        repo.insertar("KAPTUS_CONTROLES", {"ID_CONTROL": f"KC_{i}", "ID_CAMA": cama, "PATIENT_ID": pid, "FECHA": fecha,
                                           "TURNO": "Dia", "TURNO_KEY": f"{fecha}-Dia", "HORA_TOMA": f"{fecha}T10:00:00",
                                           "FIRMA": "KU1", "ESTADO": "vigente", "DATOS_JSON": {}})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "KE_1", "ID_CAMA": "2", "PATIENT_ID": P_CEL, "FECHA": "2026-12-05",
                                     "TURNO": "Dia", "TURNO_KEY": "2026-12-05-Dia", "HORA": "2026-12-05T11:00:00",
                                     "CODIGO": "KTM", "FIRMA": "KU1", "ESTADO": "vigente", "DATOS_JSON": {"nivel": 4}})


@con_bases
def test_paralelo_cada_nombre_de_las_diferencias_deja_registro_y_ningun_rut(pedir_rem, sesion, diciembre_paralelo):
    r = pedir_rem({"anio": "2026", "mes": "12"}, token=sesion)
    assert r["ok"] and r["data"]["fuente"] == "PARALELO", r
    difs = r["data"]["paralelo"]["diferencias"]
    nombres = {f["nombre"] for c in difs.values() for f in c["filas"]}
    assert NOMBRE_CEL in nombres and difs["ktr"]["n"] >= 1 and difs["pto"]["n"] == 1
    # P_CEL solo aparece con nombre en `paralelo`: si diferencias() no llena `entregados`, falta en el registro.
    assert NOMBRE_CEL not in str(r["data"]["detalle"])
    pid_de = {NOMBRE1: P1, NOMBRE_CEL: P_CEL}
    [(quien, accion_, episodios)] = _accesos()
    assert (quien, accion_) == (KINE, "rce:GENERAR_REM")
    assert {pid_de[n] for n in nombres if n in pid_de} <= set(episodios) and P_CEL in episodios
    texto = str(r)
    for rut in (RUT1, RUT_CEL, "11111111", "22222222"):
        assert rut not in texto
    for hoja in ("AUDIT_LOG", "ESTADISTICAS_REM"):
        assert NOMBRE_CEL not in str(repo.leer(hoja)) and RUT_CEL not in str(repo.leer(hoja))


# --- Sesión de coordinación vencida o de otra persona ------------------------------------------------------------------

@con_bases
def test_coord_token_vencido_no_genera(pedir, sesion, unidad, coord):
    from datetime import timedelta

    from rce.api.pruebas.test_despachador import AHORA
    from rce.logica.coordinacion import MINUTOS_SESION
    tarde = AHORA + timedelta(minutes=MINUTOS_SESION, seconds=1)
    r = pedir("GENERAR_REM", {"anio": "2026", "mes": "11", "coordToken": coord}, token=sesion, ahora=tarde)
    assert r == {"ok": False, "codigo": "NO_AUTORIZADO",
                 "error": "Tu sesión de coordinación expiró. Vuelve a entrar con tu clave."}
    assert repo.leer("ESTADISTICAS_REM") == [] and repo.leer("AUDIT_LOG") == [] and _accesos() == []


@con_bases
def test_sesion_de_coordinacion_de_otra_persona_sirve_como_en_diego(pedir, sesion, unidad, coord):
    """Como Diego (coordExigirSesion no mira quién pide): la sesión de coordinación no se liga al kine de la sesión de
    persona. La fila de AUDIT_LOG y el registro de acceso quedan a nombre del kine que pidió, no de quien abrió la
    sesión de coordinación (MCC). Si algún día se liga, esta prueba tiene que cambiar a propósito."""
    from coordinacion.models import SesionRce
    assert SesionRce.objects.get().usuario.email != KINE
    r = pedir("GENERAR_REM", {"anio": "2026", "mes": "11", "coordToken": coord}, token=sesion)
    assert r["ok"]
    assert [(f["ACCION"], f["USUARIO_EMAIL"]) for f in repo.leer("AUDIT_LOG")] == [("GENERAR_REM", KINE)]
    assert _accesos() == [(KINE, "rce:GENERAR_REM", [P1])]
