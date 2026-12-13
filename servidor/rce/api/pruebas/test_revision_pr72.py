"""Revisión de seguridad del PR #72 (Diego 7.31: camas, motivo de anulación, identidad cruzada): una prueba hostil por
hallazgo. Todo inventado.

M1. ES_INGRESO del cliente no apaga el freno de identidad cruzada sobre una cama OCUPADA (diferencia deliberada con
    Diego 0b22283, que deja pasar; servidor/LEEME.md).
M2. INGRESAR_PACIENTE: una fechaIngreso AAAA-MM-DD inexistente, futura o de más de INGRESO_DIAS_ATRAS días atrás se
    rechaza sin escribir (Diego la toma tal cual e infla los días de VM/VA). El celular, en test_logica_kaptus_acciones.
m1. El motivo de ANULAR_EVENTO tiene que ser texto: true, números, listas u objetos son VALIDACION sin escribir."""
import pytest

from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_evoluciones_escritura import _evo, unidad  # noqa: F401
from rce.logica import config, repo

TK = "2026-12-10-Dia"


def _rechazo(r, *trozos):
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    for t in trozos:
        assert t in r["error"], r


def _dos_camas_ocupadas():
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"NOMBRE": "Paciente Uno Inventado", "RUT": "12345678-5"})
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "2", {
        "OCUPADA": True, "PATIENT_ID": "pid-inventado-2", "FECHA_INGRESO": "2026-12-01", "VIA_AEREA": "Natural",
        "SOPORTE": "Ambiente", "NOMBRE": "Paciente Dos Inventado", "RUT": "11111111-1"})


# --- M1 ------------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("ajeno", [{"PAC_NOMBRE": "paciente  DOS inventado"}, {"PAC_NOMBRE": "Paciente Uno Inventado", "PAC_RUT": "11.111.111-1"},
                                   {"PAC_NOMBRE": "Paciente Dos Inventado", "PAC_RUT": "11111111-1"}])
@pytest.mark.parametrize("es_ingreso", [True, "true", "TRUE"])
def test_es_ingreso_no_apaga_el_freno_en_cama_ocupada(pedir, sesion, unidad, ajeno, es_ingreso):
    _dos_camas_ocupadas()
    antes = [repo.buscar("CAMAS_ESTADO", "ID_CAMA", c) for c in ("1", "2")]
    r = pedir("GUARDAR_EVOLUCION", _evo(VENT_VIA_AEREA="Natural", VENT_SOPORTE="Ambiente", ES_INGRESO=es_ingreso,
                                        **ajeno), token=sesion)
    _rechazo(r, "son los del paciente de la cama 2")
    assert repo.leer("EVOLUCIONES") == []
    for hoja in ("PROCEDIMIENTOS", "TIMELINE", "EVALUACIONES"):
        assert repo.leer(hoja) == [], hoja
    assert [repo.buscar("CAMAS_ESTADO", "ID_CAMA", c) for c in ("1", "2")] == antes


@con_bases
def test_ingreso_real_en_cama_libre_admite_homonimos(pedir, sesion, unidad):
    """La cama libre no se frena (homónimos de otro paciente): M1 quita solo la puerta del flag del cliente."""
    _dos_camas_ocupadas()
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="3", VENT_VIA_AEREA="Natural", VENT_SOPORTE="Ambiente", ES_INGRESO=True,
                                        PAC_NOMBRE="Paciente Dos Inventado", PAC_COD_HOSPITAL="CP-INV-3"), token=sesion)
    assert r["ok"] is True, r


# --- M2 ------------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("fecha, hora, trozo", [
    ("1900-01-01", "08:00", "días atrás"), ("2026-10-10", "08:00", "días atrás"), ("2026-10-10", "", "días atrás"),
    ("2099-01-01", "08:00", "futuro"), ("2026-12-11", "08:00", "futuro"), ("2026-12-11", "", "futuro"),
    ("2026-12-10", "23:00", "futuro"), ("2026-99-99", "08:00", "no existe"), ("2026-02-30", "", "no existe"),
])
def test_ingresar_con_fecha_fuera_de_rango_es_rechazo_sin_escribir(pedir, sesion, unidad, fecha, hora, trozo):
    datos = {"idCama": "3", "nombre": "Fecha Rara Inventada", "firmaKine": "KU1", "viaAerea": "TOT", "soporte": "VM",
             "codHospital": "CP-INV-3", "fechaIngreso": fecha, "horaIngreso": hora}
    _rechazo(pedir("INGRESAR_PACIENTE", datos, token=sesion), trozo, "No se ingresó")
    c3 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert not config.es_verdadero(c3.get("OCUPADA")) and c3.get("TS_INGRESO", "") == ""
    assert repo.leer("TIMELINE") == []


@con_bases
@pytest.mark.parametrize("fecha, hora, ts", [
    ("2026-12-10", "08:00", "2026-12-10 08:00"), ("2026-10-12", "08:00", "2026-10-12 08:00"),   # 59 días atrás
    ("2026-12-10", "12:05", "2026-12-10 12:05"),   # dentro de 10 minutos: reloj del equipo adelantado
])
def test_ingresar_con_fecha_en_rango_pasa(pedir, sesion, unidad, fecha, hora, ts):
    datos = {"idCama": "3", "nombre": "Fecha Buena Inventada", "firmaKine": "KU1", "viaAerea": "TOT", "soporte": "VM",
             "codHospital": "CP-INV-3", "fechaIngreso": fecha, "horaIngreso": hora}
    assert pedir("INGRESAR_PACIENTE", datos, token=sesion)["ok"] is True
    c3 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert (c3["TS_INGRESO"], c3["TS_INICIO_VA"], c3["TS_INICIO_SOPORTE"]) == (ts,) * 3


# --- m1 ------------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("motivo", [True, 12345, 1.5e10, ["Error", "de digitación"], {"m": "Error de digitación"}])
def test_motivo_que_no_es_texto_es_rechazo_sin_escribir(pedir, sesion, unidad, motivo):
    assert pedir("GUARDAR_EVOLUCION", _evo(TOT_CAMBIO=True, TOT_CAMBIO_MOTIVO="Fuga inventada"), token=sesion)["ok"]
    antes = repo.leer("EVOLUCIONES")
    r = pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "cambio_tot", "motivo": motivo}, token=sesion)
    _rechazo(r, "Elige el motivo de la anulación.")
    assert repo.leer("EVOLUCIONES") == antes
    assert not [a for a in repo.leer("AUDIT_LOG") if a["ACCION"] in ("ANULAR_EVENTO", "ANULAR_EVENTO_COPIA")]


# --- M2 por GUARDAR_EVOLUCION (ingreso desde el formulario de evolución) --------------------------------------------

def _ingreso_evo(fecha, hora="08:00"):
    return _evo(ID_CAMA="3", VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", ES_INGRESO=True, PAC_NOMBRE="Ingreso Inventado", PAC_COD_HOSPITAL="CP-INV-3",
                PAC_FECHA_INGRESO=fecha, PAC_HORA_INGRESO=hora)


@con_bases
@pytest.mark.parametrize("fecha, hora, trozo", [
    ("1900-01-01", "08:00", "días atrás"), ("2026-10-10", "08:00", "días atrás"), ("2026-10-10", "", "días atrás"),
    ("2099-01-01", "08:00", "futuro"), ("2026-12-11", "", "futuro"), ("2026-12-10", "23:00", "futuro"),
    ("2026-99-99", "08:00", "no existe"), ("2026-02-30", "", "no existe"),
])
def test_ingreso_por_evolucion_con_fecha_fuera_de_rango_es_rechazo_sin_escribir(pedir, sesion, unidad, fecha, hora,
                                                                               trozo):
    antes = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    _rechazo(pedir("GUARDAR_EVOLUCION", _ingreso_evo(fecha, hora), token=sesion), trozo, "No se guardó nada")
    assert repo.leer("EVOLUCIONES") == [] and repo.leer("TIMELINE") == []
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3") == antes


@con_bases
@pytest.mark.parametrize("fecha, ts", [("2026-12-09", "2026-12-09 08:00"), ("2026-10-12", "2026-10-12 08:00")])
def test_ingreso_por_evolucion_con_fecha_en_rango_pasa(pedir, sesion, unidad, fecha, ts):
    assert pedir("GUARDAR_EVOLUCION", _ingreso_evo(fecha), token=sesion)["ok"] is True
    c3 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert (c3["FECHA_INGRESO"], c3["TS_INGRESO"]) == (fecha, ts)


# --- Revisión 2 del PR #72: M2-a (forma no exacta) y M2-b (fecha del turno en un ingreso) ----------------------------

_FORMAS_MALAS = ["1900-01-01x", "1900-01-01 ", " 1900-01-01", "1900-01-01T08:00", "1900-01-01\n", "1900-1-1",
                 "2099-01-01 zz", "2026-12-8", "no-es-fecha", "T08:00", 20261209]


@con_bases
@pytest.mark.parametrize("fecha", _FORMAS_MALAS)
@pytest.mark.parametrize("hora", ["08:00", ""])
def test_ingresar_con_fecha_mal_formada_es_rechazo_sin_escribir(pedir, sesion, unidad, fecha, hora):
    datos = {"idCama": "3", "nombre": "Fecha Rara Inventada", "firmaKine": "KU1", "viaAerea": "TOT", "soporte": "VM",
             "codHospital": "CP-INV-3", "fechaIngreso": fecha, "horaIngreso": hora}
    trozos = ("AAAA-MM-DD", "No se ingresó") if isinstance(fecha, str) else ("debe ser texto",)   # el número: la API
    _rechazo(pedir("INGRESAR_PACIENTE", datos, token=sesion), *trozos)
    c3 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert not config.es_verdadero(c3.get("OCUPADA")) and c3.get("FECHA_INGRESO", "") == ""
    assert repo.leer("TIMELINE") == []


@con_bases
def test_ingresar_sin_fecha_es_hoy(pedir, sesion, unidad):
    datos = {"idCama": "3", "nombre": "Sin Fecha Inventada", "firmaKine": "KU1", "viaAerea": "TOT", "soporte": "VM",
             "codHospital": "CP-INV-3"}
    assert pedir("INGRESAR_PACIENTE", datos, token=sesion)["ok"] is True
    c3 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert (c3["FECHA_INGRESO"], c3["FECHA_INICIO_VA"], c3["FECHA_INICIO_SOPORTE"]) == ("2026-12-10",) * 3


@con_bases
@pytest.mark.parametrize("fecha", _FORMAS_MALAS)
def test_ingreso_por_evolucion_con_fecha_mal_formada_es_rechazo(pedir, sesion, unidad, fecha):
    antes = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    _rechazo(pedir("GUARDAR_EVOLUCION", _ingreso_evo(fecha), token=sesion), "AAAA-MM-DD", "No se guardó nada")
    assert repo.leer("EVOLUCIONES") == [] and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3") == antes


@con_bases
@pytest.mark.parametrize("turno_key, hora, trozo", [
    ("2020-01-01-Dia", "08:00", "días atrás"), ("2020-01-01-Dia", "", "días atrás"),
    ("2026-10-10-Noche", "", "días atrás"), ("1900-01-01-Dia", "08:00", "días atrás"),
])
def test_ingreso_por_evolucion_con_turno_pasado_es_rechazo(pedir, sesion, unidad, turno_key, hora, trozo):
    """Sin PAC_FECHA_INGRESO la fecha del ingreso es la del turno: también pasa por el tope de 60 días."""
    antes = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    datos = _evo(ID_CAMA="3", TURNO_KEY=turno_key, VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", ES_INGRESO=True,
                 PAC_NOMBRE="Ingreso Inventado", PAC_COD_HOSPITAL="CP-INV-3", **({"PAC_HORA_INGRESO": hora} if hora else {}))
    _rechazo(pedir("GUARDAR_EVOLUCION", datos, token=sesion), trozo, "No se guardó nada")
    assert repo.leer("EVOLUCIONES") == [] and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3") == antes


@con_bases
@pytest.mark.parametrize("turno_key", ["2026-12-10-Dia", "2026-12-09-Noche", "2026-10-12-Dia"])
def test_ingreso_por_evolucion_con_turno_en_rango_pasa(pedir, sesion, unidad, turno_key):
    datos = _evo(ID_CAMA="3", TURNO_KEY=turno_key, VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", ES_INGRESO=True,
                 PAC_NOMBRE="Ingreso Inventado", PAC_COD_HOSPITAL="CP-INV-3")
    assert pedir("GUARDAR_EVOLUCION", datos, token=sesion)["ok"] is True
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["FECHA_INGRESO"] == turno_key[:10]
