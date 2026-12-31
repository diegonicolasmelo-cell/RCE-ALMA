"""El censo de TENS desde CAMAS_ESTADO del RCE (R4, R11): la misma lectura que usa Kaptus kine.

Saca las camas ocupadas con `rce.logica.kaptus_acciones.censo` y deja solo pid, cama, ingreso, sexo y edad. Nunca
lee ni copia NOMBRE, RUT ni DIAGNOSTICO: `kaptus_acciones.censo` no los entrega y aquí se arma cada fila con una
lista cerrada de llaves (lo demás, como `faltaRut` o la vía aérea, se descarta). El ingreso llega como
«YYYY-MM-DD HH:MM» en hora de Santiago y sale como ISO con su zona (`settings.KAPTUS_ZONA`). Un ingreso vacío o
con otra forma queda en None; `censo.refrescar_desde_origen` lo completa (el que ya tenía la copia, o `ahora` con una
línea `censo_ingreso_faltante` que nombra la cama) en vez de rechazar el censo entero (revisión I3).
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from django.conf import settings

from rce.enrutador import ALIAS


class SinBaseClinica(Exception):
    """El servidor no tiene la base clínica (alias `rce`): no hay de dónde leer el censo real."""


def hay_base() -> bool:
    return ALIAS in settings.DATABASES


def _ingreso(texto: object) -> "str | None":
    if not isinstance(texto, str):
        return None
    try:
        local = datetime.strptime(texto, "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return local.replace(tzinfo=ZoneInfo(settings.KAPTUS_ZONA)).isoformat(timespec="seconds")


def filas_desde_rce(ahora: datetime) -> list:
    """Filas {pid, cama, ingreso, sexo, edad} de cada cama ocupada de CAMAS_ESTADO, por número de cama."""
    if not hay_base():
        raise SinBaseClinica()
    from rce.logica import kaptus_acciones, repo

    ids = [celda for _, celda in repo.columna("CAMAS_ESTADO", "ID_CAMA")]
    filas, camas_vistas = [], set()
    for c in kaptus_acciones.censo(ids, ahora):
        # Una ID_CAMA repetida en la hoja devolvería la misma cama dos veces: cuenta una sola.
        if not c.get("ocupada") or c["cama"] in camas_vistas:
            continue
        camas_vistas.add(c["cama"])
        filas.append({"pid": c["pid"], "cama": c["cama"], "ingreso": _ingreso(c.get("ingreso")),
                      "sexo": c.get("sexo") or None, "edad": c.get("edad")})
    filas.sort(key=lambda x: x["cama"])
    return filas
