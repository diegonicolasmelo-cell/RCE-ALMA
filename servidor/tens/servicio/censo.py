"""Copia del censo (porta tensRefrescarCenso y tensPacienteVisible).

La copia (tabla Paciente) nunca guarda nombre, RUT, edad exacta ni diagnóstico: solo rango de edad.
`refrescar` es todo o nada: si el origen trae algo con forma inesperada (o un pid repetido) no toca nada,
porque es mejor una lista vieja con su hora que camas equivocadas (PRD §7).
Diferencia deliberada 5: un `ingreso` sin zona se rechaza por formato (leer_iso ya lo exige).
"""
from datetime import datetime, timedelta

from tens.formato import iso, leer_iso, numero_json, paciente_a_json
from tens.logica.censo import paciente_desde_fila
from tens.models import CensoEnsayo, Paciente
from tens.servicio import acceso, config

DIAS_VISIBLE = 7


def _error() -> dict:
    return {"ok": False, "error": "FORMATO_CENSO"}


def filas_de_ensayo() -> list:
    """Lee CensoEnsayo (la fuente ficticia de ensayo) como filas de origen: pid, cama, ingreso, sexo, edad."""
    return [
        {"pid": c.pid, "cama": numero_json(c.cama), "ingreso": iso(c.ingreso), "sexo": c.sexo,
         "edad": None if c.edad is None else numero_json(c.edad)}
        for c in CensoEnsayo.objects.order_by("id")
    ]


def refrescar(ahora: datetime, filas_origen: object) -> dict:
    """tensRefrescarCenso. Escribe dentro del candado; {ok, ocupadas} o {ok: False, error: "FORMATO_CENSO"}."""
    if not isinstance(filas_origen, list):
        return _error()
    visto_en = iso(ahora)
    nuevos = []
    vistos = set()
    mala = None  # número de fila (desde 1) de la primera fila con forma inesperada o pid repetido
    for i, fila in enumerate(filas_origen):
        p = paciente_desde_fila(fila, visto_en)
        if p is None or p["pid"] in vistos:
            mala = i + 1
            break
        vistos.add(p["pid"])
        nuevos.append(p)

    def rechazar():
        # Bajo el candado, como Codigo.gs (tensConCandado envuelve todo tensRefrescarCenso).
        config.auditar(ahora, "sistema", "censo_rechazado", f"fila {mala} con forma inesperada")
        return _error()

    if mala is not None:
        return acceso.bajo_candado(rechazar)

    def dentro():
        anteriores = list(Paciente.objects.exclude(pid__in=vistos).order_by("orden", "pid"))
        for i, p in enumerate(nuevos):
            Paciente.objects.update_or_create(pid=p["pid"], defaults={
                "cama": p["cama"], "ingreso": leer_iso(p["ingreso"]), "sexo": p["sexo"],
                "rango_edad": p["rangoEdad"], "ocupando": True, "visto_en": ahora, "orden": i})
        # Los que ya no aparecen quedan sin cama, detrás y en su orden anterior (como la hoja CENSO);
        # visto_en queda en la última vez que aparecieron.
        for j, a in enumerate(anteriores):
            a.ocupando = False
            a.orden = len(nuevos) + j
        Paciente.objects.bulk_update(anteriores, ["ocupando", "orden"])
        config.poner_prop("CENSO_EN", visto_en)
        return {"ok": True, "ocupadas": len(filas_origen)}

    return acceso.bajo_candado(dentro)


def visibles(ahora: datetime) -> list:
    """Pacientes que ocupan cama o salieron hace menos de 7 días (R19), por cama, como tensPacienteVisible."""
    limite = ahora - timedelta(days=DIAS_VISIBLE)
    todos = [p for p in Paciente.objects.order_by("orden", "pid") if p.ocupando or p.visto_en >= limite]
    todos.sort(key=lambda p: p.cama)  # estable: a igual cama manda el orden de la hoja CENSO
    return [paciente_a_json(p) for p in todos]
