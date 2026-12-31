from datetime import datetime, timezone

from tens.formato import (cabe_en_la_base, cortar_utf16, iso, largo_utf16, leer_iso, numero_json, recortar_js,
                          registro_a_json)
from tens.models import Registro

UTC = timezone.utc


def test_iso_tiene_milisegundos_y_z():
    assert iso(datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)) == "2026-12-10T12:00:00.000Z"
    assert iso(datetime(2026, 12, 10, 12, 0, 0, 123456, tzinfo=UTC)) == "2026-12-10T12:00:00.123Z"


def test_leer_iso_rechaza_sin_zona_y_basura():
    assert leer_iso("2026-12-10T12:00:00") is None
    assert leer_iso("ayer") is None and leer_iso(5) is None and leer_iso(None) is None
    assert leer_iso("2026-12-10T09:00:00-03:00") == datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    assert leer_iso("2026-12-10T12:00:00.000Z") == datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def test_numero_json_entero_si_es_entero():
    assert numero_json(1.0) == 1 and isinstance(numero_json(1.0), int)
    assert isinstance(numero_json(7), int)
    assert numero_json(36.6) == 36.6 and isinstance(numero_json(36.6), float)


def test_leer_iso_fuera_de_rango_es_none_no_excepcion():
    assert leer_iso("0001-01-01T00:00:00+01:00") is None
    assert leer_iso("9999-12-31T23:59:59-03:00") is None


def test_leer_iso_solo_forma_extendida_con_zona():
    for malo in ("20261210T120000Z", "2026-12-10T12Z", "2026-W50-4T12:00Z", "2026-12-10", " 2026-12-10T12:00:00Z",
                 "2026-12-10T12:00:00+0300", "2026-12-10 12:00:00Z"):
        assert leer_iso(malo) is None, malo
    esperado = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    for bueno in ("2026-12-10T12:00Z", "2026-12-10T12:00:00Z", "2026-12-10T12:00:00.000Z",
                  "2026-12-10T09:00-03:00", "2026-12-10T12:00:00.0000000Z"):
        assert leer_iso(bueno) == esperado, bueno


def test_recortar_js_usa_los_espacios_de_ecmascript():
    assert recortar_js("﻿hola﻿") == "hola"        # Python strip() no lo quita
    assert recortar_js("\x1chola\x1f") == "\x1chola\x1f"    # Python strip() sí lo quita; JS no
    assert recortar_js(" \t\n 　x ") == "x"


def test_largo_utf16_cuenta_pares_sustitutos():
    assert largo_utf16("ab") == 2 and largo_utf16("😀") == 2 and largo_utf16("á") == 1


def test_cortar_utf16_es_slice_de_js_sin_dejar_medio_par():
    assert cortar_utf16("abc", 5) == "abc"
    assert cortar_utf16("x" * 10, 4) == "xxxx"
    assert cortar_utf16("😀" * 5, 4) == "😀😀"
    assert cortar_utf16("a" + "😀" * 5, 4) == "a😀"          # el par partido en la unidad 4 se descarta entero


def test_cortar_utf16_no_lanza_con_un_sustituto_suelto_y_lo_conserva():
    assert cortar_utf16("x" * 139 + "\ud83d", 140) == "x" * 139 + "\ud83d"
    assert cortar_utf16("\udfff" + "x" * 200, 140) == "\udfff" + "x" * 139
    assert cortar_utf16("x" * 200 + "\ud83d", 140) == "x" * 140


def test_cabe_en_la_base_sin_nul_ni_sustituto_suelto():
    assert cabe_en_la_base("hola 😀") is True
    assert cabe_en_la_base("a\x00b") is False
    assert cabe_en_la_base("a\ud800") is False


def test_json_lleva_detalle():
    h = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    base = dict(id="r1", pid="pid-inventado-0001", cama=1.0, tipo="PERDIDA", hora_control=h, clase="OTRA", ml=80,
                recibido_en=h, cursor_en=h)
    assert registro_a_json(Registro(**base, detalle="ostomía inventada"))["detalle"] == "ostomía inventada"
    for vacio in (None, ""):
        j = registro_a_json(Registro(**base, detalle=vacio))
        assert "detalle" in j and j["detalle"] is None
