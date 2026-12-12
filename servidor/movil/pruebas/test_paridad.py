"""Paridad del bloque 1 contra las grabaciones del oráculo (código real de Diego). Cada escenario se prueba en tres
partes: las respuestas paso a paso, lo final del celular (hojas MOVIL_*, propiedades, bajada de lectura, dotación y
referencia) y lo final del RCE (hojas del RCE, vistaRce, historias e inventario). Lo que depende del enlace con el RCE
(que portan otros agentes) va en PENDIENTES_DEL_ENLACE como xfail estricto, con su motivo: nada se salta en silencio."""
import pytest

from movil.pruebas import paridad
from movil.pruebas.conftest import con_bases

# (escenario, parte) → motivo, para lo que todavía no puede pasar (xfail estricto, a la vista). Parte: "pasos",
# "final_movil", "final_rce". Vacío desde que llegaron kaptus_lote y kaptus_acciones: los 18 escenarios en paridad.
PENDIENTES_DEL_ENLACE: dict = {}

# Campos que una grabación hecha contra un RCE-KINE más nuevo trae y Django todavía NO entrega (porte pendiente de otra
# tanda, no diferencia deliberada). Solo se excusa la AUSENCIA exacta de esa ruta en Django: si Django diera cualquier
# valor ahí, se compara igual. escenario → {ruta: motivo}.
# La columna «admin» de la dotación ya está portada (tanda 2): las grabaciones de 499358a, que no la traen, se comparan
# con la regla `admin_de_0b22283` de paridad.REGLAS.
CAMPOS_DE_VERSION_PENDIENTES: dict = {
    "18_supervision_huella_error": {  # grabado contra RCE-KINE 891edfa; los otros 17, contra 499358a
        "bajada.leer.reasignados": "`reasignados` de la descarga (svc_movil_unir.gs): pendiente",
        "bajada.historias.censo[2].residente": "`residente` en el censo de historias: pendiente",
        "bajada.historias.censo[4].residente": "`residente` en el censo de historias: pendiente",
    },
    "19_pase_pautas_auditoria": {  # grabado contra RCE-KINE 0b22283 (tanda 2: pase, pautas y auditoría)
        "bajada.leer.reasignados": "`reasignados` de la descarga (svc_movil_unir.gs): pendiente",
        "bajada.historias.censo[2].residente": "`residente` en el censo de historias: pendiente",
        "bajada.historias.censo[4].residente": "`residente` en el censo de historias: pendiente",
    },
}


def _sin_campos_de_version(nombre, errores) -> list:
    rutas = CAMPOS_DE_VERSION_PENDIENTES.get(nombre, {})
    return [e for e in errores if not any(e.startswith(f"paso final · {r}: ") and e.endswith('Django "<falta>"')
                                          for r in rutas)]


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
    errores = errores_de(nombre, parte, client, settings)
    assert not errores, f"{len(errores)} diferencias no declaradas:\n" + "\n".join(errores[:40])


def diferencias_0b22283(nombre) -> list:
    """Lo que el RCE de Django ya hace como Diego 0b22283 (PR A de la mudanza: restos del episodio y marca del celular
    en camas) y estas grabaciones del celular, de 499358a, no traen. Solo lo final del RCE, con valor esperado exacto.
    Se borra el archivo al regrabar el celular contra 0b22283 (PR D)."""
    import json
    archivo = paridad.CARPETA / "diferencias_0b22283.json"
    return json.loads(archivo.read_text(encoding="utf-8")).get(nombre, []) if archivo.exists() else []


def errores_de(nombre, parte, client, settings) -> list:
    grab, obtenidas, final = _correr(nombre, client, settings)
    declaradas = paridad.diferencias(nombre) + diferencias_0b22283(nombre)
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
        o = paridad.enmascarar(o)
        paridad.admin_de_version(g, o)
        errores = _sin_campos_de_version(nombre, paridad.comparar(g, o, declaradas, paso="final"))
    return errores


def test_cada_escenario_tiene_grabacion_y_al_reves():
    assert paridad.nombres() == paridad.grabaciones()


def test_reglas_y_diferencias_tienen_motivo():
    assert all(m for m in paridad.REGLAS.values())
    for nombre in paridad.nombres():
        for d in paridad.diferencias(nombre):
            assert d.get("motivo") and "ruta" in d and "paso" in d, (nombre, d)


def test_toda_diferencia_declarada_trae_el_valor_que_debe_dar_django():
    """Revisión M2: una declaración sin `esperadoDjango` taparía cualquier valor bajo su ruta. Solo se admite sin él
    con una justificación explícita `sinEsperado`."""
    for nombre in paridad.nombres():
        for d in paridad.diferencias(nombre):
            assert "esperadoDjango" in d or d.get("sinEsperado"), (nombre, d["paso"], d["ruta"])


@con_bases
@pytest.mark.parametrize("nombre, parte, paso, ruta", [
    ("04_sincronizar_apagado", "final_movil", "final", "hojas.MOVIL_EPISODIOS[0].registradoEn"),
    ("04_sincronizar_apagado", "final_movil", "final", "bajada.leer.episodios[0].cama"),
    ("16_referencia", "pasos", 8, "referencias[2].dato"),
    ("16_referencia", "pasos", 13, "referencias[0].dato"),
    ("16_referencia", "final_movil", "final", "hojas.MOVIL_REFERENCIA[0].dato"),
    ("16_referencia", "final_movil", "final", "bajada.referencia.referencias[0].dato"),
])
def test_humo_un_cambio_bajo_una_diferencia_declarada_se_ve(nombre, parte, paso, ruta, client, settings, monkeypatch):
    """Revisión M2: si Django diera otra cosa bajo una ruta declarada, la paridad tiene que fallar. Se simula
    alterando una copia de lo que Django debe dar (el `esperadoDjango` de esa ruta)."""
    import copy
    import re
    real = paridad.diferencias

    def alteradas(n):
        lista = copy.deepcopy(real(n))
        for d in lista:
            if n == nombre and d["paso"] == paso and ruta.startswith(d["ruta"]):
                v, partes = d, ["esperadoDjango"] + re.findall(r"[^.\[\]]+|\[\d+\]", ruta[len(d["ruta"]):])
                for p_ in partes[:-1]:
                    v = v[int(p_[1:-1])] if p_.startswith("[") else v[p_]
                ultima = partes[-1]
                if ultima.startswith("["):
                    v[int(ultima[1:-1])] = "«alterado»"
                else:
                    v[ultima] = "«alterado»"
        return lista

    monkeypatch.setattr(paridad, "diferencias", alteradas)
    assert errores_de(nombre, parte, client, settings), "la alteración no se vio"
