"""Toda escritura deja escrito quién la hizo y de qué paciente es (decisión de Manuel, 13-dic-2026). Recorre los mismos
catálogos que test_bitacora_junto_al_cambio.py: los escenarios de paridad de la pantalla y del celular. El paciente que se
exige no se anota a mano: es el PATIENT_ID de cada fila que la acción creó, cambió o borró. Todo inventado."""
from movil.pruebas import paridad as paridad_movil
from rce import esquema
from rce.api.pruebas import paridad
from rce.api.pruebas.test_bitacora_junto_al_cambio import (CON_PRUEBA_PROPIA, ESCRIBEN, ESCRIBEN_MOVIL,
                                                           se_deshace)
from rce.api.pruebas.test_coordinacion import cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import con_bases
from rce.logica import autoria, repo

BITACORAS = ("AUDIT_LOG", "MOVIL_AUDITORIA")
CON_PACIENTE = [h for h in esquema.hojas() if h not in BITACORAS and esquema.hoja(h).tiene("PATIENT_ID")]


def foto() -> dict:
    return {h: dict(repo.leer_con_fila(h)) for h in (*CON_PACIENTE, *BITACORAS)}


def tocados(antes: dict, despues: dict) -> set:
    """PATIENT_ID de toda fila creada, cambiada o borrada."""
    pids = set()
    for h in CON_PACIENTE:
        for n in antes[h].keys() | despues[h].keys():
            a, d = antes[h].get(n), despues[h].get(n)
            if a != d:
                pids |= {str(x["PATIENT_ID"]) for x in (a, d) if x and x.get("PATIENT_ID")}
    return pids


def nuevas(antes: dict, despues: dict, hoja: str) -> list:
    return [f for n, f in despues[hoja].items() if n not in antes[hoja]]


def _dice_autor(x) -> bool:
    """Un correo, o que nadie lo declaró; nunca vacío ni el genérico «pulse»."""
    return "@" in str(x) or x in (autoria.SIN_AUTOR, autoria.VARIOS, "estacion") or str(x).startswith("rce:")


def faltas(antes, despues) -> list:
    lineas, salida = nuevas(antes, despues, "AUDIT_LOG"), []
    movil = nuevas(antes, despues, "MOVIL_AUDITORIA")
    if not lineas and not movil:
        return ["sin línea"]
    for f in lineas:
        if not _dice_autor(f.get("USUARIO_EMAIL", "")):
            salida.append(f"{f['ACCION']} sin autor")
    for f in movil:
        if not _dice_autor(f.get("usuario", "")):
            salida.append(f"{f['accion']} sin autor")
    nombrados = {str(f.get("PATIENT_ID", "")) for f in lineas}
    detalles = " ".join(str(f.get("detalle", "")) for f in movil)
    sin = {p for p in tocados(antes, despues) - nombrados if p not in detalles}
    if sin:
        salida.append(f"sin el paciente {sorted(sin)}")
    return salida


@con_bases
def test_catalogo_de_la_pantalla_dice_quien_y_de_que_paciente(client):
    vistas, mal = set(), {}
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            esc, _ = paridad.cargar(familia, nombre)
            with se_deshace(), paridad.corrida(esc) as ctx:
                paridad.sembrar(ctx)
                crudas = []
                for paso in esc.get("pasos", []):
                    accion = paso.get("api")
                    antes = foto() if accion in ESCRIBEN else None
                    r = paridad.ejecutar_paso(paso, ctx, client, crudas)
                    token = r.pop("_token", None)
                    crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)
                    if antes is None or not r["ok"]:
                        continue
                    despues = foto()
                    if antes == despues:
                        continue
                    vistas.add(accion)
                    for f in faltas(antes, despues):
                        mal.setdefault(accion, set()).add(f"{familia}/{nombre}: {f}")
    assert not mal, "\n".join(f"{a}: {sorted(v)}" for a, v in sorted(mal.items()))
    assert not ESCRIBEN - CON_PRUEBA_PROPIA - vistas, sorted(ESCRIBEN - CON_PRUEBA_PROPIA - vistas)


@con_bases
def test_catalogo_del_celular_dice_quien_y_de_que_paciente(client, settings):
    vistas, mal = set(), {}
    for nombre in paridad_movil.nombres():
        esc, grab = paridad_movil.cargar(nombre)
        with se_deshace(), paridad_movil.corrida(esc, settings) as ctx:
            paridad_movil.sembrar(ctx)
            for i, paso in enumerate(esc.get("pasos", [])):
                cuerpo = paso.get("post") if isinstance(paso.get("post"), dict) else {}
                accion = cuerpo.get("accion")
                ctx.acepto_registro = grab["pasos"][i].get("respuesta", {}).get("ok") is True
                antes = foto()
                r = paridad_movil.ejecutar_paso(paso, ctx, client)
                despues = foto()
                if accion not in ESCRIBEN_MOVIL | {"sincronizar"} or not r.get("ok") or antes == despues:
                    continue
                vistas.add(accion)
                for f in faltas(antes, despues):
                    mal.setdefault(accion, set()).add(f"{nombre} paso {i}: {f}")
    assert not mal, "\n".join(f"{a}: {sorted(v)}" for a, v in sorted(mal.items()))
    assert vistas == ESCRIBEN_MOVIL | {"sincronizar"}, sorted((ESCRIBEN_MOVIL | {"sincronizar"}) - vistas)
