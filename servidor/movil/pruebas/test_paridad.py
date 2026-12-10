"""Paridad del bloque 1 contra las grabaciones del oráculo (código real de Diego). Cada escenario se prueba en tres
partes: las respuestas paso a paso, lo final del celular (hojas MOVIL_*, propiedades, bajada de lectura, dotación y
referencia) y lo final del RCE (hojas del RCE, vistaRce, historias e inventario). Lo que depende del enlace con el RCE
(que portan otros agentes) va en PENDIENTES_DEL_ENLACE como xfail estricto, con su motivo: nada se salta en silencio."""
import pytest

from movil.pruebas import paridad
from movil.pruebas.conftest import con_bases

# (escenario, parte) → motivo, para lo que todavía no puede pasar (xfail estricto, a la vista). Parte: "pasos",
# "final_movil", "final_rce". Vacío desde que llegaron kaptus_lote y kaptus_acciones: los 17 escenarios en paridad.
PENDIENTES_DEL_ENLACE: dict = {}


def _casos():
    for e in paridad.nombres():
        for parte in ("pasos", "final_movil", "final_rce"):
            motivo = PENDIENTES_DEL_ENLACE.get((e, parte))
            marcas = [pytest.mark.xfail(strict=True, reason=motivo)] if motivo else []
            yield pytest.param(e, parte, marks=marcas, id=f"{e}-{parte}")


def _correr(nombre, client, settings):
    esc, grab = paridad.cargar(nombre)
    with paridad.corrida(esc, settings) as ctx:
        paridad.sembrar(ctx)
        obtenidas = paridad.ejecutar(ctx, client, grab["pasos"])
        final = paridad.volcar_final(ctx, client)
    return grab, obtenidas, final


@con_bases
@pytest.mark.parametrize("nombre, parte", list(_casos()))
def test_paridad(nombre, parte, client, settings):
    grab, obtenidas, final = _correr(nombre, client, settings)
    declaradas = paridad.diferencias(nombre)
    errores = []
    if parte == "pasos":
        assert len(obtenidas) == len(grab["pasos"])
        for i, (g, o) in enumerate(zip(grab["pasos"], obtenidas)):
            g, o = paridad.normalizar_respuesta(g["respuesta"], o)
            errores += paridad.comparar(g, o, declaradas, paso=i)
    else:
        movil = parte == "final_movil"
        claves = ("leer", "dotacion", "referencia") if movil else ("historias", "inventario")
        g = {"hojas": {h: v for h, v in grab["final"]["hojas"].items() if h.startswith("MOVIL_") == movil},
             "bajada": {k: grab["final"]["bajada"][k] for k in claves}}
        o = {"hojas": {h: v for h, v in final["hojas"].items() if h.startswith("MOVIL_") == movil},
             "bajada": {k: final["bajada"][k] for k in claves}}
        if movil:
            g["propiedades"], o["propiedades"] = grab["final"]["propiedades"], final["propiedades"]
            # Regla secretos_no_son_propiedades: el oráculo vuelca también llaves y pases.
            g["propiedades"] = {k: v for k, v in g["propiedades"].items() if paridad.esquema.propiedad_se_traslada(k)}
            for h in [h for h, v in g["hojas"].items() if v is None]:  # regla hoja_movil_ausente
                g["hojas"].pop(h)
                o["hojas"].pop(h, None)
        else:
            g["vistaRce"], o["vistaRce"] = grab["final"]["vistaRce"], final["vistaRce"]
            g["hojas"], o["hojas"] = paridad.json_ralo(g["hojas"]), paridad.json_ralo(paridad.enmascarar(o["hojas"]))
        errores = paridad.comparar(g, paridad.enmascarar(o), declaradas, paso="final")
    assert not errores, f"{len(errores)} diferencias no declaradas:\n" + "\n".join(errores[:40])


def test_cada_escenario_tiene_grabacion_y_al_reves():
    assert paridad.nombres() == paridad.grabaciones()


def test_reglas_y_diferencias_tienen_motivo():
    assert all(m for m in paridad.REGLAS.values())
    for nombre in paridad.nombres():
        for d in paridad.diferencias(nombre):
            assert d.get("motivo") and "ruta" in d and "paso" in d, (nombre, d)
