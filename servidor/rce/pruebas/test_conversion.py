"""T5: celda de la planilla ⇄ valor de la base, estricta y sin pérdida."""
from datetime import date, datetime, timezone

import pytest

from rce.esquema import Columna
from rce.traslado import conversion
from rce.traslado.conversion import a_base, a_celda, iguales


def col(tipo, identidad=False):
    return Columna("C", tipo, identidad=identidad)


@pytest.mark.parametrize("tipo, celda, valor", [
    ("texto", "hola", "hola"),
    ("uuid", "rce-pid-03", "rce-pid-03"),
    ("email", "No Es Correo", "No Es Correo"),
    ("entero", 12, 12),
    ("entero", 12.0, 12),
    ("entero", 0, 0),
    ("decimal", 3.5, 3.5),
    ("decimal", 4, 4.0),
    ("bool", True, True),
    ("bool", False, False),
    ("fecha", "2026-08-01", date(2026, 8, 1)),
    ("ts", "2026-08-01T14:30:00.123Z", datetime(2026, 8, 1, 14, 30, 0, 123000, tzinfo=timezone.utc)),
    ("json", '{"a":1,"ñ":[1,2.5]}', {"a": 1, "ñ": [1, 2.5]}),
    ("json", "[]", []),
])
def test_celda_del_tipo_declarado_entra_a_la_columna(tipo, celda, valor):
    obtenido, crudo = a_base(col(tipo), celda)
    assert obtenido == valor and crudo is None
    assert iguales(a_celda(col(tipo), obtenido, {}), celda)


@pytest.mark.parametrize("tipo, celda", [
    ("texto", 4521), ("texto", True),
    ("entero", "12"), ("entero", 3.5), ("entero", True), ("entero", 2 ** 70),
    ("decimal", "3,5"), ("decimal", False),
    ("bool", "SI"), ("bool", "TRUE"), ("bool", 1), ("bool", 0),
    ("fecha", "01/08/2026"), ("fecha", "2026-02-30"), ("fecha", 46235),
    ("ts", "2026-08-05 10:00"), ("ts", "ayer"), ("ts", 46235.5),
    ("json", "{mal cerrado"), ("json", "null"), ("json", 7), ("json", '""'), ("json", "NaN"),
    ("json", '{"a":NaN}'), ("json", "[Infinity]"), ("json", "-Infinity"),
])
def test_celda_fuera_de_tipo_deja_la_columna_vacia_y_se_guarda_tal_cual(tipo, celda):
    valor, crudo = a_base(col(tipo), celda)
    assert valor in (None, "")
    assert crudo == celda and type(crudo) is type(celda)
    devuelta = a_celda(col(tipo), valor, {"C": crudo})
    assert devuelta == celda and type(devuelta) is type(celda)


@pytest.mark.parametrize("tipo, celda", [
    ("ts", "2026-08-05T10:00:00-04:00"),   # con desfase
    ("ts", "2026-08-05T14:00:00Z"),        # sin milisegundos
    ("json", '{"fase": 2}'),               # con espacios
    ("json", '{"a":1,"a":2}'),             # clave repetida
    ("json", '{"n":1e2}'),                 # otra forma de escribir el número
])
def test_celda_legible_pero_no_canonica_entra_tipada_y_ademas_se_guarda(tipo, celda):
    valor, crudo = a_base(col(tipo), celda)
    assert valor is not None and crudo == celda
    assert a_celda(col(tipo), valor, {"C": crudo}) == celda


def test_la_marca_de_tiempo_con_desfase_queda_en_el_instante_correcto():
    valor, _ = a_base(col("ts"), "2026-08-05T10:00:00-04:00")
    assert valor == datetime(2026, 8, 5, 14, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("tipo", ["texto", "entero", "decimal", "bool", "fecha", "ts", "uuid", "email", "json"])
def test_vacio_es_vacio_en_todos_los_tipos(tipo):
    for celda in ("", None):
        valor, crudo = a_base(col(tipo), celda)
        assert valor in (None, "") and crudo is None
        assert a_celda(col(tipo), valor, {}) == ""


def test_falso_y_cero_no_son_vacio():
    assert a_celda(col("bool"), a_base(col("bool"), False)[0], {}) is False
    assert a_celda(col("entero"), a_base(col("entero"), 0)[0], {}) == 0


@pytest.mark.parametrize("celda", ["Ñandú 🫁", 99990011, "99.990.001-5", True])
def test_identidad_se_cifra_entera_y_nunca_va_a_crudo(celda):
    valor, crudo = a_base(col("texto", identidad=True), celda)
    assert crudo is None and isinstance(valor, str) and str(celda) not in valor
    devuelta = a_celda(col("texto", identidad=True), valor, {})
    assert devuelta == celda and type(devuelta) is type(celda)


def test_iguales_distingue_tipos_pero_no_5_de_5_0():
    assert iguales(5, 5.0) and iguales("", None) and iguales("a", "a")
    assert not iguales(True, 1) and not iguales(1, True) and not iguales("1", 1)
    assert not iguales(False, "") and not iguales(0, "") and not iguales("a", "A") and not iguales("a", "a ")


def test_huella_de_fila_no_depende_del_orden_ni_de_las_vacias_ni_de_5_0():
    a = conversion.huella_de_fila({"X": 5, "Y": "a", "Z": ""})
    assert a == conversion.huella_de_fila({"Y": "a", "X": 5.0})
    assert a != conversion.huella_de_fila({"Y": "a", "X": 6})
    assert a != conversion.huella_de_fila({"Y": "a", "X": "5"})
    assert len(a) == 64
