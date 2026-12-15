"""Paridad del bloque 2 contra las grabaciones del oráculo (código real de Diego): cada escenario de cada familia,
respuestas paso a paso y lo guardado al final. Nada se salta en silencio: lo que no pueda pasar todavía va en
PENDIENTES como xfail estricto, con su motivo."""
import pytest

from rce.api.pruebas import paridad
from rce.enrutador import ALIAS

con_bases = pytest.mark.django_db(databases=["default", ALIAS])

# (familia, escenario) → motivo. Las grabaciones son de la 7.32 de Diego (691eb09, 15-dic-2026); lo que sigue es lo que
# Django todavía hace distinto y nadie decidió como diferencia deliberada (lo decide Manuel; ver el PR de la regrabación).
_AVISO_INGRESO = ("GUARDAR_EVOLUCION: Diego responde siempre `avisoIngreso` (\"\" si no hay aviso); Django omite la clave "
                  "cuando no hay aviso (rce/logica/evolucion_escritura.py). Solo la forma de la respuesta.")
PENDIENTES: dict = {
    ("2b", "03_ficha_corregir"): "COORD_CORREGIR: Diego responde siempre `fueraDeRango` (0 si no sale ninguna medición); "
                                 "Django omite la clave cuando es 0 (rce/logica/coordinacion.py). Solo la forma de la respuesta.",
    ("2d", "2_01_minimo"): _AVISO_INGRESO,
    ("2d", "2_02_vm_texto"): _AVISO_INGRESO,
    ("2d", "2_03_soportes"): _AVISO_INGRESO,
    ("2d", "2_04_eventos_anular"): _AVISO_INGRESO,
    ("2d", "2_05_ingreso_rotacion"): _AVISO_INGRESO,
    ("2d", "2_06_diego_731"): _AVISO_INGRESO,
    ("2e", "05_revision"): "Techo del rango (regla clínica, la decide Manuel): Diego 7.32 rechaza una evaluación de un turno "
                           "posterior al de hoy si el paciente sigue hospitalizado (paso 10: FSS de la Noche de mañana, "
                           "VALIDACION «es posterior al día de hoy»); Django la acepta con el margen de un día de "
                           "`timeline.fecha_invalida` (rce/logica/rango.py, «Techo»).",
    ("2h", "02_entrega"): "ULT_COOP/ULT_PS sin fecha de ingreso (regla clínica, la decide Manuel): Diego los lee vacíos si la "
                          "cama no tiene ULTIMO_TURNO_KEY dentro de la hospitalización, aun sin fecha de ingreso (cama 5: "
                          "cooperación \"\"); Django sin fecha de ingreso no bloquea y los muestra (rango.campos_ajenos "
                          "salta las camas sin piso).",
}


def _casos():
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            motivo = PENDIENTES.get((familia, nombre))
            marcas = [pytest.mark.xfail(strict=True, reason=motivo)] if motivo else []
            yield pytest.param(familia, nombre, marks=marcas, id=f"{familia}-{nombre}")


@con_bases
@pytest.mark.parametrize("familia, nombre", list(_casos()))
def test_paridad(familia, nombre, client):
    # Desde la regrabación con la 7.32 la diferencia 43 se compara entera: Diego también lee vacíos ULT_COOP y ULT_PS
    # sembrados sin una evolución de esta hospitalización.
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
