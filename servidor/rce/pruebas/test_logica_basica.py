"""Pruebas de rce.logica: js, ids y fechas (porte de infra_fechas.gs). Sin base: funciones puras salvo lo que lee
CONFIG, que se prueba con la base vacía (valores por defecto de Diego)."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from rce.logica import fechas, ids, js
from rce.pruebas.conftest import con_base

SANTIAGO = ZoneInfo("America/Santiago")


# ---------------------------------------------------------------------------
# js: lo que hace JavaScript con textos, números y JSON
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("valor, esperado", [
    (True, "true"), (False, "false"), (None, "null"), (5, "5"), (5.0, "5"), (36.5, "36.5"),
    (1e-7, "1e-7"), (0.00001, "0.00001"), (1e21, "1e+21"), (123456789012345680000.0, "123456789012345680000"),
    ("hola", "hola"), ([1, "a"], "1,a"), ({"a": 1}, "[object Object]"),
])
def test_texto_como_string_de_js(valor, esperado):
    assert js.texto(valor) == esperado


def test_stringify_como_json_stringify():
    assert js.stringify({"b": 1.0, "a": [True, None, "ñ"], "2": 0, "1": 3}) == '{"1":3,"2":0,"b":1,"a":[true,null,"ñ"]}'


@pytest.mark.parametrize("valor, esperado", [
    ("", False), ("0", True), (0, False), (0.0, False), (None, False), (False, False), ([], True), ({}, True), (7, True),
])
def test_verdad_como_en_js(valor, esperado):
    assert js.verdad(valor) is esperado


@pytest.mark.parametrize("texto, esperado", [("9", 9), (" 21x", 21), ("x", None), ("", None), (None, None), (7.9, 7)])
def test_entero_como_parseint(texto, esperado):
    assert js.entero(texto) == esperado


def test_menor_compara_unidades_utf16():
    assert js.menor("2026-12-09", "2026-12-10")
    assert not js.menor("b", "a")
    # Un carácter fuera del plano básico (sustituto 0xD83D…) va antes que uno alto del plano básico en UTF-16.
    assert js.menor("😀", "￿")


# ---------------------------------------------------------------------------
# ids: generador inyectable
# ---------------------------------------------------------------------------

def test_ids_al_azar_y_fijados():
    a, b = ids.nuevo_uuid(), ids.nuevo_uuid()
    assert a != b and len(a) == 36
    ids.fijar(ids.Secuencia())
    try:
        assert ids.nuevo_uuid() == "00000000-0000-4000-8000-000000000001"
        ahora = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
        assert ids.nuevo_uid("AUD", ahora) == f"AUD_{int(ahora.timestamp() * 1000)}_00002"
    finally:
        ids.fijar(None)
    assert ids.nuevo_uid("", datetime(2026, 1, 1, tzinfo=timezone.utc)).startswith("ID_")


# ---------------------------------------------------------------------------
# fechas (infra_fechas.gs)
# ---------------------------------------------------------------------------

@con_base
def test_turno_logico_madrugada_es_noche_del_dia_anterior():
    assert fechas.turno_logico("2026-12-10", "03:00") == {"FECHA": "2026-12-09", "TURNO": "Noche",
                                                          "TURNO_KEY": "2026-12-09-Noche"}


@con_base
def test_turno_logico_cortes():
    assert fechas.turno_logico("2026-12-10", "21:00")["TURNO_KEY"] == "2026-12-10-Noche"
    assert fechas.turno_logico("2026-12-10", "09:00")["TURNO_KEY"] == "2026-12-10-Dia"
    assert fechas.turno_logico("2026-12-10", "20:59")["TURNO_KEY"] == "2026-12-10-Dia"
    assert fechas.turno_logico("2026-12-10", "08:59")["TURNO_KEY"] == "2026-12-09-Noche"
    assert fechas.turno_logico("2026-01-01", "")["TURNO_KEY"] == "2025-12-31-Noche"  # sin hora = 00:00


@con_base
def test_turno_logico_lee_los_cortes_de_config():
    from rce.logica import repo
    repo.insertar("CONFIG", {"CLAVE": "TURNO_DIA_INICIO", "VALOR": "8"})
    assert fechas.turno_logico("2026-12-10", "08:30")["TURNO"] == "Dia"


@con_base
def test_ts_hoy_y_hora_en_la_zona_de_config():
    ahora = datetime(2026, 12, 10, 3, 5, 9, tzinfo=timezone.utc)  # 00:05 en Santiago (verano, -03)
    assert fechas.ts(ahora) == "2026-12-10 00:05"
    assert fechas.hoy(ahora) == "2026-12-10"
    assert fechas.hora(ahora) == "00:05"
    assert fechas.ahora_ts(ahora) == "2026-12-10 00:05:09"


def test_dias_entre():
    assert fechas.dias_entre("2026-12-01", "2026-12-10") == 9
    assert fechas.dias_entre("2026-12-10 10:00", "2026-12-01") == 0
    assert fechas.dias_entre("", "2026-12-01") == 0
    assert fechas.dias_entre("x", "2026-12-01") != fechas.dias_entre("x", "2026-12-01")  # NaN, como en JS


def test_ms_de_ts_e_inicio_de_turno():
    assert fechas.ms_de_ts("2026-12-10 09:30") == int(datetime(2026, 12, 10, 9, 30, tzinfo=timezone.utc).timestamp() * 1000)
    assert fechas.ms_de_ts("2026-12-10T09:30") is not None
    assert fechas.ms_de_ts("10-12-2026") is None
    assert fechas.horas_entre_ts("2026-12-10 09:00", "2026-12-10 10:30") == 1.5
    assert fechas.horas_entre_ts("2026-12-10 10:00", "2026-12-10 09:00") == ""


@con_base
def test_inicio_de_turno_y_restar_dias():
    assert fechas.ts_inicio_turno("2026-12-10", "Noche") == "2026-12-10 21:00"
    assert fechas.ts_inicio_turno("2026-12-10", "Dia") == "2026-12-10 09:00"
    assert fechas.ts_inicio_turno("", "Dia") == ""
    assert fechas.restar_dias("2026-03-01", 1) == "2026-02-28"
    assert fechas.restar_dias("no", 1) == "no"


@con_base
def test_fin_del_turno():
    dia = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)      # 12:00 Santiago → vence a las 21:00
    assert fechas.fin_del_turno(dia) == datetime(2026, 12, 10, 21, 0, tzinfo=SANTIAGO)
    noche = datetime(2026, 12, 11, 2, 0, tzinfo=timezone.utc)     # 23:00 del 10 → vence 09:00 del 11
    assert fechas.fin_del_turno(noche) == datetime(2026, 12, 11, 9, 0, tzinfo=SANTIAGO)
    madrugada = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)  # 03:00 del 11 → vence 09:00 del 11
    assert fechas.fin_del_turno(madrugada) == datetime(2026, 12, 11, 9, 0, tzinfo=SANTIAGO)


def test_hora_valida():
    assert fechas.hora_valida(" 07:05xx") == "07:05"
    assert fechas.hora_valida("24:00") == ""
    assert fechas.hora_valida(None) == ""


@con_base
def test_interruptores_de_identidad_apagados_sin_su_fila():
    """Revisión m4: sin la fila en CONFIG, KAPTUS_NOMBRES_CELULAR y KAPTUS_RUT_CELULAR valen FALSE también para
    `config.valor` sin defecto (diseño 6.3), no el TRUE con que Diego siembra la hoja."""
    from rce.logica import config
    assert config.valor("KAPTUS_NOMBRES_CELULAR") == "FALSE"
    assert config.valor("KAPTUS_RUT_CELULAR") == "FALSE"
