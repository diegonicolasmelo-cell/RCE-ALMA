from datetime import datetime, timezone

from tens.formato import iso, leer_iso, numero_json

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
