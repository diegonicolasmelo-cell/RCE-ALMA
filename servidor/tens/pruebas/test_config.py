import pytest

from tens.logica.tiempo import CONFIG_POR_DEFECTO
from tens.models import Ajuste, Auditoria
from tens.servicio import config
from tens.servicio.config import auditar, leer, poner_prop, prop
from datetime import datetime, timezone

pytestmark = pytest.mark.django_db


def test_config_por_defecto_y_escritura():
    assert leer() == {"config": CONFIG_POR_DEFECTO, "escritura": True, "origenCenso": "ENSAYO"}
    Ajuste.objects.create(clave="escritura", valor="no")
    assert leer()["escritura"] is False
    Ajuste.objects.create(clave="mlMax", valor="abc")
    assert leer()["config"]["mlMax"] == 2000


def test_config_no_comparte_el_diccionario_por_defecto():
    leer()["config"]["mlMax"] = 1
    assert CONFIG_POR_DEFECTO["mlMax"] == 2000


@pytest.mark.parametrize("valor,esperado", [
    ("false", False), ("FALSE", False), (" No ", False), ("0", False),
    ("si", True), ("true", True), ("", True), ("1", True), ("nope", True),
])
def test_escritura_como_logica(valor, esperado):
    Ajuste.objects.create(clave="escritura", valor=valor)
    assert leer()["escritura"] is esperado


@pytest.mark.parametrize("texto,esperado", [
    ("1500", 1500), (" 35.5 ", 35.5), ("1e3", 1000), ("0x10", 16), ("+7", 7), (".5", 0.5), ("5.", 5),
    ("0b11", 3), ("0o17", 15),
])
def test_numero_valido_como_number_de_js(texto, esperado):
    Ajuste.objects.create(clave="tempMin", valor=texto)
    assert leer()["config"]["tempMin"] == esperado


@pytest.mark.parametrize("texto", ["", "   ", "abc", "nan", "inf", "Infinity", "-Infinity", "1_000", "1e999", "٣", "0x", "-0x10", "1,5"])
def test_numero_invalido_deja_el_por_defecto(texto):
    Ajuste.objects.create(clave="tempMin", valor=texto)
    assert leer()["config"]["tempMin"] == 34


def test_entero_sale_entero():
    Ajuste.objects.create(clave="mlMax", valor="2500.0")
    v = leer()["config"]["mlMax"]
    assert v == 2500 and isinstance(v, int)


def test_clave_con_espacios_y_clave_desconocida():
    Ajuste.objects.create(clave=" mlMax ", valor="3000")
    Ajuste.objects.create(clave="otra", valor="1")
    r = leer()
    assert r["config"]["mlMax"] == 3000 and "otra" not in r["config"]


def test_origen_censo():
    Ajuste.objects.create(clave="origenCenso", valor=" puente ")
    assert leer()["origenCenso"] == "PUENTE"
    Ajuste.objects.filter(clave="origenCenso").update(valor="  ")
    assert leer()["origenCenso"] == "ENSAYO"


def test_props_con_prefijo():
    assert prop("CENSO_EN") is None
    poner_prop("CENSO_EN", "2026-12-10T12:00:00.000Z")
    assert prop("CENSO_EN") == "2026-12-10T12:00:00.000Z"
    assert Ajuste.objects.get(clave="prop:CENSO_EN").valor == "2026-12-10T12:00:00.000Z"
    poner_prop("CENSO_EN", "otro")
    assert prop("CENSO_EN") == "otro" and Ajuste.objects.filter(clave="prop:CENSO_EN").count() == 1
    poner_prop("N", 5)
    assert prop("N") == "5"


def test_una_prop_no_pisa_la_config():
    poner_prop("mlMax", "9")
    assert leer()["config"]["mlMax"] == 2000


def test_auditar():
    ahora = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    auditar(ahora, None, "fallo", None)
    a = Auditoria.objects.get()
    assert (a.en, a.quien, a.accion, a.detalle) == (ahora, "", "fallo", "")
    auditar(ahora, "sistema", "censo_rechazado", "fila 1")
    assert Auditoria.objects.count() == 2
