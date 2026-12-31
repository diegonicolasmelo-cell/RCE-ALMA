"""Copia del censo (porta tensRefrescarCenso y tensPacienteVisible).

La copia (tabla Paciente) nunca guarda nombre, RUT, edad exacta ni diagnóstico: solo rango de edad.
`refrescar` es todo o nada: si el origen trae algo con forma inesperada (o un pid o una cama repetidos) no toca nada,
porque es mejor una lista vieja con su hora que camas equivocadas (PRD §7). El aviso `censo_rechazado` dice la cama
de la fila mala cuando se puede leer (si no, su posición), nunca el pid.
Diferencia deliberada 5: un `ingreso` sin zona se rechaza por formato (leer_iso ya lo exige).
Cada refresco exitoso actualiza también las estadías (Estadia) bajo el mismo candado; uno rechazado no las toca.
"""
from datetime import datetime, timedelta

from django.db.models import Q

from tens.formato import es_numero, iso, leer_iso, numero_json, paciente_a_json
from tens.logica.censo import paciente_desde_fila
from tens.models import CensoEnsayo, Estadia, Paciente
from tens.servicio import acceso, censo_rce, config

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


def refrescar_desde_origen(ahora: datetime) -> dict:
    """Refresca desde el origen que diga el Ajuste `origenCenso`: "RCE" lee CAMAS_ESTADO; cualquier otro valor (y
    el por defecto, ENSAYO) lee CensoEnsayo como siempre. Sin base clínica no toca nada: SIN_BASE_CLINICA.
    La foto del origen se toma ya dentro del candado (revisión M2): dos refrescos cruzados no aplican una foto vieja
    después de una nueva. No arma un abrazo mortal: la lectura de la base `rce` es un SELECT sin `FOR UPDATE` (en
    MariaDB, lectura consistente que no espera candados de fila); en SQLite, si un escritor la traba, sale «database is
    locked» y `bajo_candado` responde OCUPADO_REINTENTAR en vez de colgarse."""
    def dentro():
        if config.leer()["origenCenso"] == "RCE":
            try:
                filas = censo_rce.filas_desde_rce(ahora)
            except censo_rce.SinBaseClinica:
                return {"ok": False, "error": "SIN_BASE_CLINICA"}
            _completar_ingresos(ahora, filas)
        else:
            filas = filas_de_ensayo()
        return refrescar(ahora, filas)

    return acceso.bajo_candado(dentro)


def _completar_ingresos(ahora: datetime, filas: list) -> None:
    """Revisión I3: una cama ocupada del RCE sin ingreso legible no rechaza todo el censo. Si el paciente ya estaba en
    la copia ocupando cama, conserva el ingreso que se le puso; si no, su ingreso es `ahora` (lo anotado antes queda
    a revisar, porque su estadía empieza ahí) y queda `censo_ingreso_faltante` con la cama, sin el pid."""
    for fila in filas:
        if fila.get("ingreso") is not None:
            continue
        previo = Paciente.objects.filter(pid=fila.get("pid"), ocupando=True).first()
        if previo is not None:
            fila["ingreso"] = iso(previo.ingreso)
            continue
        fila["ingreso"] = iso(ahora)
        config.auditar(ahora, "sistema", "censo_ingreso_faltante", f"cama {_cama_legible(fila) or '?'}")


def _cama_legible(fila: object) -> "str | None":
    cama = fila.get("cama") if isinstance(fila, dict) else None
    if es_numero(cama) and cama > 0 and float(cama).is_integer():
        return str(numero_json(cama))
    return None


def refrescar(ahora: datetime, filas_origen: object) -> dict:
    """tensRefrescarCenso. Escribe dentro del candado; {ok, ocupadas} o {ok: False, error: "FORMATO_CENSO"}."""
    if not isinstance(filas_origen, list):
        return _error()
    visto_en = iso(ahora)
    nuevos = []
    vistos, camas = set(), set()
    mala = None  # «cama N» (o «fila N», desde 1) de la primera fila con forma inesperada, pid o cama repetidos
    for i, fila in enumerate(filas_origen):
        p = paciente_desde_fila(fila, visto_en)
        if p is None or p["pid"] in vistos or p["cama"] in camas:
            cama = _cama_legible(fila)
            mala = f"cama {cama}" if cama else f"fila {i + 1}"
            break
        vistos.add(p["pid"])
        camas.add(p["cama"])
        nuevos.append(p)

    def rechazar():
        # Bajo el candado, como Codigo.gs (tensConCandado envuelve todo tensRefrescarCenso).
        config.auditar(ahora, "sistema", "censo_rechazado", f"{mala} con forma inesperada")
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
        _actualizar_estadias(ahora, nuevos)
        config.poner_prop("CENSO_EN", visto_en)
        return {"ok": True, "ocupadas": len(filas_origen)}

    return acceso.bajo_candado(dentro)


def _actualizar_estadias(ahora: datetime, nuevos: list) -> None:
    """Dentro del candado de `refrescar`: cierra (hasta = ahora) la estadía abierta que ya no calza con el censo y
    abre una por cada pid que aparece o cambia de cama. Primero se cierra y después se abre, para que una estadía
    nueva nunca se monte sobre la del ocupante anterior de esa cama."""
    cama_de = {p["pid"]: p["cama"] for p in nuevos}
    sigue = set()
    cerrar = []
    for e in Estadia.objects.filter(hasta__isnull=True).order_by("desde", "id"):
        if cama_de.get(e.pid) == e.cama and e.pid not in sigue:
            sigue.add(e.pid)
        else:
            cerrar.append(e.pk)
    if cerrar:
        Estadia.objects.filter(pk__in=cerrar).update(hasta=ahora)
    for p in nuevos:
        if p["pid"] in sigue:
            continue
        if Estadia.objects.filter(pid=p["pid"]).exists():
            desde = ahora  # traslado o vuelta: la estadía nueva empieza cuando el censo la ve
        else:
            desde = _desde_el_ingreso(min(ahora, leer_iso(p["ingreso"])), p["cama"])
        Estadia.objects.create(pid=p["pid"], cama=p["cama"], desde=desde)


def _desde_el_ingreso(ingreso: datetime, cama) -> datetime:
    """Primera estadía de un pid: según el origen, la cama es suya desde su ingreso. Una estadía de otro en esa cama
    que empezó antes de ese ingreso y terminó después se cierra en el ingreso (revisión I2: antes se corría el inicio
    del nuevo hasta la salida del anterior y ese hueco quedaba del anterior, aunque el RCE decía otra cosa). Si empezó
    después del ingreso, el origen y el censo no calzan: esa no se toca y la nueva empieza cuando sale."""
    desde = ingreso
    for e in Estadia.objects.filter(cama=cama, hasta__gt=ingreso).order_by("desde", "id"):
        if e.hasta <= desde:
            continue
        if e.desde < desde:
            e.hasta = desde
            e.save(update_fields=["hasta"])
        else:
            desde = e.hasta
    return desde


def ocupante(cama: float, hora: datetime) -> "str | None":
    """El pid cuya estadía en esa cama cubre la hora (desde <= hora < hasta, o abierta), o None.
    Si por un reloj que retrocedió hubiera dos, manda la que empezó más tarde."""
    e = (Estadia.objects.filter(cama=cama, desde__lte=hora).filter(Q(hasta__isnull=True) | Q(hasta__gt=hora))
         .order_by("-desde", "-id").first())
    return None if e is None else e.pid


def visibles(ahora: datetime) -> list:
    """Pacientes que ocupan cama o salieron hace menos de 7 días (R19), por cama, como tensPacienteVisible."""
    limite = ahora - timedelta(days=DIAS_VISIBLE)
    todos = [p for p in Paciente.objects.order_by("orden", "pid") if p.ocupando or p.visto_en >= limite]
    todos.sort(key=lambda p: p.cama)  # estable: a igual cama manda el orden de la hoja CENSO
    return [paciente_a_json(p) for p in todos]
