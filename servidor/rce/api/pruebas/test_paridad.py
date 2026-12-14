"""Paridad del bloque 2 contra las grabaciones del oráculo (código real de Diego): cada escenario de cada familia,
respuestas paso a paso y lo guardado al final. Nada se salta en silencio: lo que no pueda pasar todavía va en
PENDIENTES como xfail estricto, con su motivo."""
import pytest

from rce.api.pruebas import paridad
from rce.enrutador import ALIAS
from rce.logica import rango

con_bases = pytest.mark.django_db(databases=["default", ALIAS])

# (familia, escenario) → motivo. Vacío: la familia 2a está entera en paridad.
PENDIENTES: dict = {}


def _casos():
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            motivo = PENDIENTES.get((familia, nombre))
            marcas = [pytest.mark.xfail(strict=True, reason=motivo)] if motivo else []
            yield pytest.param(familia, nombre, marks=marcas, id=f"{familia}-{nombre}")


@con_bases
@pytest.mark.parametrize("familia, nombre", list(_casos()))
def test_paridad(familia, nombre, client, monkeypatch):
    # Los escenarios siembran ULT_COOP y ULT_PS a mano, sin la evolución que los respalde: aquí se apaga solo esa parte de
    # la diferencia 43 (se prueba en rce/pruebas/test_rango_hospitalizacion.py); lo fechado sí se compara.
    monkeypatch.setattr(rango, "SIN_FECHA", {})
    errores = paridad.errores(familia, nombre, client)
    assert not errores, f"{len(errores)} diferencias no declaradas:\n" + "\n".join(errores[:40])


def test_cada_escenario_tiene_grabacion_y_al_reves():
    for familia in paridad.familias():
        assert paridad.nombres(familia) == paridad.grabaciones(familia), familia


def test_diferencias_declaradas_con_motivo_y_valor_esperado():
    assert all(paridad.REGLAS.values())
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            for d in paridad.diferencias(familia, nombre):
                assert d.get("motivo") and "ruta" in d and "paso" in d, (familia, nombre, d)
                assert "esperadoDjango" in d, (familia, nombre, d["paso"], d["ruta"])


def test_grabaciones_anotan_el_commit_de_diego():
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            _, grab = paridad.cargar(familia, nombre)
            assert grab["oraculo"]["repo"] == "RCE-KINE" and len(grab["oraculo"]["commit"]) == 40


@con_bases
def test_humo_un_cambio_bajo_una_diferencia_declarada_se_ve(client, monkeypatch):
    """Si Django diera otra cosa bajo una ruta declarada, la paridad tiene que fallar."""
    import copy
    real = paridad.diferencias

    def alteradas(familia, nombre):
        lista = copy.deepcopy(real(familia, nombre))
        for d in lista:
            if d["paso"] == 0:
                d["esperadoDjango"] = {"ok": False, "error": "«alterado»", "codigo": "NO_AUTORIZADO"}
        return lista

    monkeypatch.setattr(paridad, "diferencias", alteradas)
    assert paridad.errores("2a", "02_modo_prueba", client), "la alteración no se vio"
