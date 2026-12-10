"""Pruebas propias de la familia 2i, parte 1 (GET_STATS, GET_PIVOT, GET_INDICADORES) que la paridad no cubre:
las guardias de Diego como pruebas (cifras calculadas a mano en build/checks/indicadores.js, pivot.js,
ktm_otro_fundamento.js y pve_otra_motivo.js), la lista blanca del pivot (jamás nombre ni RUT), su tope de filas, el
registro de accesos (también el de GET_INDICADORES en paralelo, 7.28), los topes de entrada y la fecha de JS. Todo inventado (@inventado.test, pid-inventado-…)."""
import json

import pytest

from rce.api.pruebas import paridad
from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import config, estadisticas, repo
from rce.models import RegistroAcceso

JULIO = {"desde": "2026-07-01", "hasta": "2026-07-31"}
AGOSTO = {"desde": "2026-08-01", "hasta": "2026-08-31"}


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))


@pytest.fixture
def escenario(db):
    """Siembra la base con un escenario de paridad (las guardias de Diego, con ids inventados)."""
    def _sembrar(nombre):
        esc, _ = paridad.cargar("2i", nombre)
        with paridad.corrida(esc) as ctx:
            paridad.sembrar(ctx)
    return _sembrar


def test_parte_1_de_2i_registrada():
    from rce.api import registro
    portadas = registro.portadas()
    for nombre in ("GET_STATS", "GET_INDICADORES", "GET_PIVOT"):
        assert nombre in portadas and portadas[nombre].familia == "2i" and not portadas[nombre].auditada
    assert portadas["GET_PIVOT"].identidad
    assert not portadas["GET_STATS"].identidad
    # Desde 7.28 (Diego): en PARALELO/CELULAR `paralelo.diferencias` trae el nombre del paciente (nunca el RUT).
    assert portadas["GET_INDICADORES"].identidad


# --- Guardias de Diego como pruebas ----------------------------------------------------------------------------------

@con_bases
def test_guardia_indicadores(pedir, sesion, escenario):
    """build/checks/indicadores.js: los números escritos a mano en la guardia."""
    escenario("02_guardia_indicadores")
    d = pedir("GET_INDICADORES", JULIO, token=sesion)["data"]
    assert (d["extubaciones"], d["fracaso"], d["fracasoPrecoz"], d["fracasoTardio"]) == (2, 2, 1, 1)
    assert d["autoextubaciones"] == 1 and d["fueraProtocolo"] == 1
    assert d["motivosFuera"]["Agitación psicomotora"]["noche"] == 1
    assert d["pve"] == 1 and d["medianaVMpreTQT"] == 9 and d["vmProlongada"] == 1
    assert d["diasVM"] == 12 and d["ventilados"] == 4            # el turno que TERMINA en VM cuenta
    assert d["atenciones"] == 7
    assert (d["cuffTurnos"], d["cuffVerificados"], d["cuffAjustes"], d["cuffAdherenciaPct"]) == (3, 2, 1, 67)
    assert d["reingresos"] == 1 and d["egresos"] == 2 and d["mortalidadPct"] == 50
    assert d["tendencia"][0] == {"mes": "2026-05", "fuente": "planilla", "fracasoPct": 20}
    assert {"mes": "2026-07", "fuente": "rce", "fracasoPct": 100} in d["tendencia"]


@con_bases
def test_guardia_dos_reintubaciones_en_el_mismo_paciente(pedir, sesion, escenario):
    escenario("03_guardia_dos_reintubaciones")
    d = pedir("GET_INDICADORES", JULIO, token=sesion)["data"]
    assert (d["extubaciones"], d["fracaso"], d["fracasoPrecoz"], d["fracasoTardio"]) == (3, 2, 1, 1)
    assert d["fracasoPct"] == 66.7                                # jamás 200 %


@con_bases
def test_guardia_ktm_mes_completo_y_subregistro(pedir, sesion, escenario):
    escenario("04_guardia_ktm_mes")
    st = pedir("GET_STATS", AGOSTO, token=sesion)["data"]
    assert st["evos"]["total"] == 6 and st["pacientes"]["atendidos"] == 2
    assert (st["ktm"]["realizada"], st["ktm"]["contraindicada"], st["ktm"]["noRealizada"]) == (1, 2, 3)
    otros = {o["fundamento"]: o for o in st["ktm"]["otros"]}
    assert otros["Laparostomía contenida"]["grupo"] == "contra"
    assert otros["Laparostomía contenida"]["meses"] == {"2026-08": 1}
    assert otros["En hemodiálisis todo el turno"]["grupo"] == "noReal"
    assert "La familia pidió no intervenir ese turno" in otros      # el egresado cuenta
    assert st["ktm"]["sinFundamento"] == 1
    assert not any(o["motivo"] == "PAM <60 mmHg" for o in st["ktm"]["otros"])
    suma = dict(st["ktm"]["motivosContra"])
    for k, v in st["ktm"]["motivosNoReal"].items():
        suma[k] = suma.get(k, 0) + v
    assert suma == st["ktm"]["motivosNo"]


@con_bases
def test_guardia_ktm_variantes_y_hueco(pedir, sesion, escenario):
    escenario("05_guardia_ktm_variantes")
    st = pedir("GET_STATS", AGOSTO, token=sesion)["data"]
    egreso = next(o for o in st["ktm"]["otros"] if "egreso" in o["fundamento"].lower())
    assert (egreso["n"], egreso["fundamento"], egreso["variantes"]) == (4, "Egreso", 3)
    assert next(o for o in st["ktm"]["otros"] if o["fundamento"] == "Extubación programada")["variantes"] == 0
    assert all(o["motivo"] == "Otro" or o["grupo"] == "contra" for o in st["ktm"]["otros"])
    assert st["ktm"]["motivosNoReal"]["Indicación médica"] == 1
    assert st["ktm"]["sinMotivo"] == {"n": 1, "noReal": 1, "contra": 0, "meses": {"2026-08": 1}}
    assert st["ktm"]["noRealizada"] == 8


@con_bases
def test_guardia_pve_no_realizada(pedir, sesion, escenario):
    escenario("06_guardia_pve")
    st = pedir("GET_STATS", AGOSTO, token=sesion)["data"]
    p = st["pve"]
    assert p["noRealizadas"] == 9 and st["eventos"]["pveRealizadas"] == 1
    assert p["motivosNo"] == {"Otra": 5, "Sedación profunda / BNM": 1, "Menos de 24 h de VM": 1,
                              "Sin motivo registrado": 1, "Extubación en el turno (sin PVE)": 1}
    pab = next(o for o in p["otros"] if "pabell" in o["detalle"].lower())
    assert (pab["n"], pab["detalle"], pab["variantes"], pab["meses"]) == (4, "Pabellón de urgencia", 3,
                                                                           {"2026-08": 4})
    assert p["sinDetalle"] == 1 and p["sinMotivo"] == {"n": 1, "meses": {"2026-08": 1}}
    piv = pedir("GET_PIVOT", AGOSTO, token=sesion)["data"]["filas"]
    f1 = next(r for r in piv if r["FECHA"] == "2026-08-01")
    assert (f1["PVE_MOTIVO"], f1["PVE_DETALLE"]) == ("Otra", "Pabellón de urgencia")
    assert next(r for r in piv if r["FECHA"] == "2026-08-06")["PVE_MOTIVO"] == ""
    assert sum(r["PVE_MOTIVO"] == "Otra" for r in piv) == p["motivosNo"]["Otra"]


@con_bases
def test_guardia_pivot_lista_blanca(pedir, sesion, escenario):
    escenario("07_guardia_pivot")
    r = pedir("GET_PIVOT", JULIO, token=sesion)["data"]
    assert len(r["filas"]) == 4                                   # agosto fuera; la archivada entra
    for f in r["filas"]:
        assert tuple(f) == estadisticas.LISTA_BLANCA_PIVOT
    texto = json.dumps(r, ensure_ascii=False)
    for prohibido in ("Paciente Inventado Pivot", "Otra Persona", "11.111.111", "pid-inventado", "Pinvp1",
                      "PAC_NOMBRE", "PAC_RUT", "PATIENT_ID", "COD_PACIENTE", "NOMBRE", "RUT"):
        assert prohibido not in texto, prohibido
    f0 = next(f for f in r["filas"] if f["FECHA"] == "2026-07-10" and f["TURNO"] == "Dia")
    assert (f0["MES"], f0["KTM"], f0["EXTUBACION"], f0["KTR"]) == ("2026-07", "Sí", "", 3)
    assert str(f0["PAFI"]) in ("280", "280.0") and str(f0["MRC"]) == "42"
    assert next(f for f in r["filas"] if f["CAMA"] == "9")["KTM"] == "Suspendida"


def test_lista_blanca_no_trae_identidad():
    prohibidas = {"NOMBRE", "PAC_NOMBRE", "RUT", "PAC_RUT", "COD_PACIENTE", "PATIENT_ID", "AUTOR_EMAIL"}
    assert not prohibidas & set(estadisticas.LISTA_BLANCA_PIVOT)
    assert not prohibidas - {"PATIENT_ID"} & set(estadisticas.CAMPOS_PIVOT)   # ni siquiera se leen (ni descifran)
    assert not {"PAC_NOMBRE", "PAC_RUT", "NOMBRE", "RUT"} & set(estadisticas.CAMPOS_STATS)
    assert not {"PAC_NOMBRE", "PAC_RUT", "NOMBRE", "RUT"} & set(estadisticas.CAMPOS_INDICADORES)


# --- Tope de filas y registro de accesos -----------------------------------------------------------------------------

@con_bases
def test_pivot_tope_de_2500_con_aviso(pedir, sesion):
    for i in range(estadisticas.PIVOT_TOPE + 100):
        repo.insertar("EVOLUCIONES", {"TURNO_KEY": "2026-07-10-Dia", "FECHA": "2026-07-10", "TURNO": "Dia",
                                      "ID_CAMA": "1", "PATIENT_ID": f"pid-inventado-{i % 3}"})
    r = pedir("GET_PIVOT", {"desde": "", "hasta": ""}, token=sesion)["data"]
    assert len(r["filas"]) == 2500 and r["truncado"] is True and r["total"] == 2600
    assert _accesos() == [(KINE, "rce:GET_PIVOT", [f"pid-inventado-{i}" for i in range(3)])]


@con_bases
def test_pivot_deja_registro_y_stats_indicadores_no(pedir, sesion, escenario):
    escenario("07_guardia_pivot")
    assert pedir("GET_STATS", JULIO, token=sesion)["ok"]
    assert pedir("GET_INDICADORES", JULIO, token=sesion)["ok"]
    assert _accesos() == []
    assert pedir("GET_PIVOT", JULIO, token=sesion)["ok"]
    assert _accesos() == [(KINE, "rce:GET_PIVOT", ["sin-pid:pivot:5", "pid-inventado-v9", "pid-inventado-v1",
                                                   ])]
    assert pedir("GET_PIVOT", {"desde": "2027-01-01"}, token=sesion)["data"]["filas"] == []
    assert len(_accesos()) == 1                                    # sin filas entregadas, sin registro


# --- GET_INDICADORES desde el celular (Diego 7.28/7.29) ---------------------------------------------------------------

DICIEMBRE = {"desde": "2026-12-01", "hasta": "2026-12-31"}
I1, I2, I3, I4 = (f"pid-inventado-i{n}" for n in (1, 2, 3, 4))


@con_bases
def test_indicadores_paralelo_cada_nombre_deja_registro_y_ningun_rut(pedir, sesion, escenario):
    """PARALELO (sin fila FUENTE_REM): las diferencias traen nombre; cada PATIENT_ID con nombre va al registro de
    accesos, el que sale «(sin nombre)» no, y en la respuesta no hay ningún RUT."""
    escenario("08_indicadores_celular")
    repo.actualizar("ARCHIVO_PACIENTES", "ID_ARCHIVO", "ARCH_I3", {"RUT": "11.111.111-1"})
    r = pedir("GET_INDICADORES", DICIEMBRE, token=sesion)
    d = r["data"]
    assert d["fuente"] == "PARALELO" and d["paralelo"]["evolucion"]["fracaso24"] == 1
    assert (d["paralelo"]["celular"]["fracaso24"], d["paralelo"]["celular"]["fracaso48"]) == (2, 3)
    filas = [f for c in d["paralelo"]["diferencias"].values() for f in c["filas"]]
    assert {f["nombre"] for f in filas} >= {"Paciente Tablero Uno", "Paciente Tablero Tres", "(sin nombre)"}
    texto = json.dumps(r, ensure_ascii=False)
    assert "11.111.111-1" not in texto and "11111111" not in texto and "RUT" not in texto
    [(quien, accion, episodios)] = _accesos()
    assert (quien, accion) == (KINE, "rce:GET_INDICADORES")
    assert set(episodios) == {I1, I2, I3} and I4 not in episodios


@con_bases
def test_indicadores_sin_paralelo_no_deja_registro(pedir, sesion, escenario):
    escenario("08_indicadores_celular")
    d = pedir("GET_INDICADORES", {"desde": "2026-11-01", "hasta": "2026-11-30"}, token=sesion)["data"]
    assert d["fuente"] == "EVOLUCION" and d["paralelo"] is None
    assert _accesos() == []


@con_bases
def test_indicadores_celular_manda_cuando_todo_el_rango_cae_desde_el_corte(pedir, sesion, escenario):
    escenario("08_indicadores_celular")
    config.escribir("FUENTE_REM", "CELULAR")
    d = pedir("GET_INDICADORES", DICIEMBRE, token=sesion)["data"]
    assert d["fuente"] == "CELULAR" and (d["fracaso24"], d["fracaso48"], d["fracaso"]) == (2, 3, 3)
    assert d["extubaciones"] == d["paralelo"]["celular"]["extubaciones"] == 5
    assert pedir("GET_INDICADORES", {"desde": "2026-11-15", "hasta": "2026-12-31"}, token=sesion)["data"][
        "fuente"] == "PARALELO"


@pytest.mark.parametrize("ts, minutos", [
    ("1970-01-01T00:00", 0), ("1970-01-01 00:01:59", 1), ("2026-12-04T08:00:00", None), ("2026-13-01T00:00", None),
    ("2026-12-04", None), ("2026-12-04X08:00", None), ("", None), (None, None), ("２０２６-12-04T08:00", None),
])
def test_minutos_como_date_utc(ts, minutos):
    from datetime import datetime, timezone

    from rce.logica.indicadores_celular import minutos as m
    if ts in ("2026-12-04T08:00:00", "2026-13-01T00:00"):   # contra la aritmética de Date.UTC (un mes 13 es enero)
        y, mo = (2026, 12) if ts.startswith("2026-12") else (2027, 1)
        esperado = int(datetime(y, mo, 4 if mo == 12 else 1, 8 if mo == 12 else 0, tzinfo=timezone.utc).timestamp()
                       // 60)
        assert m(ts) == esperado
    else:
        assert m(ts) == minutos


@pytest.mark.parametrize("ts", ["9999-13-01T00:00", "9999-99-99T99:99"])
def test_minutos_fuera_de_rango_es_dato_invalido(ts):
    """Una HORA que se sale del calendario de Python (año 10000) no tumba el tablero: se ignora como dato inválido."""
    from rce.logica.indicadores_celular import minutos
    assert minutos(ts) is None


def _evento(i, pid, fecha, hora, codigo, datos=None, cama="1"):
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": f"KE_T{i}", "ID_CAMA": cama, "PATIENT_ID": pid, "FECHA": fecha,
                                     "TURNO": "Dia", "TURNO_KEY": f"{fecha}-Dia", "HORA": hora, "CODIGO": codigo,
                                     "FIRMA": "KU1", "ESTADO": "vigente", "DATOS_JSON": datos or {}})


@con_bases
def test_indicadores_hora_fuera_de_rango_no_tumba_y_no_cuenta_fracaso(pedir, sesion, escenario):
    escenario("08_indicadores_celular")
    _evento(1, I4, "2026-12-10", "9999-13-01T10:00:00", "EXTUBACION")
    _evento(2, I4, "2026-12-10", "9999-13-02T10:00:00", "REINTUBACION")
    r = pedir("GET_INDICADORES", DICIEMBRE, token=sesion)
    assert r["ok"], r
    cel = r["data"]["paralelo"]["celular"]
    # base de diciembre: 5 extubaciones, 3 fracasos, 4 reintubaciones; los dos eventos cuentan, el fracaso no
    assert (cel["extubaciones"], cel["fracaso"], cel["reintubaciones"]) == (6, 3, 5)


@con_bases
@pytest.mark.parametrize("datos", ["{roto", "[1, 2]", "\"texto\"", "0", 7])
def test_indicadores_datos_json_roto_o_no_objeto_es_vacio(pedir, sesion, escenario, datos):
    """DATOS_JSON roto o que no es objeto: como {} (sin `sinPve`, sin soporte VM), sin error."""
    escenario("08_indicadores_celular")
    _evento(1, I1, "2026-12-10", "2026-12-10T10:00:00", "EXTUBACION", datos=datos)
    repo.insertar("KAPTUS_CONTROLES", {"ID_CONTROL": "KC_T1", "ID_CAMA": "1", "PATIENT_ID": I1, "FECHA": "2026-12-10",
                                       "TURNO": "Dia", "TURNO_KEY": "2026-12-10-Dia", "HORA_TOMA": "2026-12-10T09:00:00",
                                       "FIRMA": "KU1", "ESTADO": "vigente", "DATOS_JSON": datos})
    r = pedir("GET_INDICADORES", DICIEMBRE, token=sesion)
    assert r["ok"], r
    cel = r["data"]["paralelo"]["celular"]
    assert (cel["extubaciones"], cel["fueraProtocolo"], cel["pacienteDias"], cel["diasVM"]) == (6, 2, 7, 4)


@con_bases
def test_indicadores_tope_de_200_filas_por_casilla_y_solo_se_registra_lo_visible(pedir, sesion):
    """250 pacientes con extubación solo en el celular: la casilla trae 200 filas, `n` 250 y `recortada`; al registro
    van solo los 200 entregados."""
    for i in range(250):
        pid = f"pid-inventado-t{i:03d}"
        repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": f"ARCH_T{i}", "PATIENT_ID": pid, "NOMBRE": f"Paciente T{i}",
                                            "FECHA_INGRESO": "2026-12-01"})
        _evento(i, pid, f"2026-12-{1 + i % 28:02d}", f"2026-12-{1 + i % 28:02d}T10:00:00", "EXTUBACION", cama=str(i))
    c = pedir("GET_INDICADORES", DICIEMBRE, token=sesion)["data"]["paralelo"]["diferencias"]["extubaciones"]
    assert (c["n"], len(c["filas"]), c["recortada"]) == (250, 200, True)
    [(_, _, episodios)] = _accesos()
    assert len(episodios) == 200 and set(episodios) <= {f"pid-inventado-t{i:03d}" for i in range(250)}


@con_bases
def test_indicadores_celular_tambien_deja_registro(pedir, sesion, escenario):
    """Con fuente CELULAR la respuesta sigue trayendo `paralelo.diferencias` con nombres: también deja fila."""
    escenario("08_indicadores_celular")
    config.escribir("FUENTE_REM", "CELULAR")
    d = pedir("GET_INDICADORES", DICIEMBRE, token=sesion)["data"]
    assert d["fuente"] == "CELULAR"
    con_nombre = {f["nombre"] for c in d["paralelo"]["diferencias"].values() for f in c["filas"]} - {"(sin nombre)"}
    assert con_nombre
    [(quien, accion, episodios)] = _accesos()
    assert (quien, accion) == (KINE, "rce:GET_INDICADORES") and set(episodios) == {I1, I2, I3}


# --- Entrada ---------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("accion", ["GET_STATS", "GET_INDICADORES", "GET_PIVOT"])
def test_topes_de_entrada(pedir, sesion, accion):
    assert pedir(accion, JULIO)["codigo"] == "NO_AUTORIZADO"
    for malo in ({"desde": 20260701, "hasta": "2026-07-31"}, {"desde": ["2026-07-01"], "hasta": "2026-07-31"},
                 {"desde": "2026-07-01", "hasta": {"x": 1}}, {"desde": "2026-07-01" + "x" * 30, "hasta": "2026-07-31"},
                 {"desde": "2026-07-01", "hasta": "2026-07-31", "otro": "y" * 3000}):
        r = pedir(accion, malo, token=sesion)
        assert r["ok"] is False and r["codigo"] == "VALIDACION", (accion, malo, r)
    assert pedir(accion, {"desde": None, "hasta": None}, token=sesion).get("codigo") in (None, "VALIDACION")
    assert _accesos() == []


# --- La fecha de JS --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("texto, ms", [
    ("2026-02-30", 1772409600000), ("2026-02-31", 1772496000000), ("2026-04-31", 1777593600000),
    ("2026", 1767225600000), ("2026-07", 1782864000000), ("2026-07-04", 1783123200000),
    ("0000-01-01", -62167219200000)])
def test_ms_fecha_como_v8(texto, ms):
    assert estadisticas.ms_fecha(texto) == ms


@pytest.mark.parametrize("texto", ["2026-02-32", "2026-13-01", "2026-02-00", "2026-00-10", "20260704", "abc", ""])
def test_ms_fecha_invalida_es_nan(texto):
    assert estadisticas.ms_fecha(texto) != estadisticas.ms_fecha(texto)


def test_motivos_una_sola_formula():
    """ktm_otro_fundamento.js §6: _ktmMotivo."""
    m = estadisticas.ktm_motivo
    assert m({"KTM_SUSPENDIDA": "TRUE", "KTM_CONTRA_RAZON": "PAM <60 mmHg"}) == "PAM <60 mmHg"
    assert m({"KTM_SUSPENDIDA": "TRUE", "KTM_CONTRA_CAT": "Otra"}) == "Otra"
    assert m({"KTM_NO_REALIZADA": "TRUE", "KTM_NO_RAZON": "Otro"}) == "Otro"
    assert m({"KTM_NO_REALIZADA": "TRUE"}) == "Sin motivo registrado"
    assert m({"KTM_REALIZADA": "TRUE"}) == "" and m({}) == ""
    assert m({"KTM_SUSPENDIDA": "SI"}) == ""                       # solo true / 'TRUE' / 'true', como Diego
    assert estadisticas.fund_norm("  Pabellón   de URGENCIA ") == "pabellon de urgencia"
