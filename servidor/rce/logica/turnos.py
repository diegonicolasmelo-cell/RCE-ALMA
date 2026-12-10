"""Asignación de camas del turno («🎨 Asignar turno»): porte de `v2/svc_turnos.gs` (commit de Diego 499358a).

Diego la guarda en Propiedades del script (`ASIG_TURNO_<turnoKey>` = JSON `{team:[firma], assign:{"<cama>": firma}}`)
y conserva las 30 claves más recientes. Aquí viven en las propiedades protegidas de `rce.logica.config` (la tabla
`PropiedadScript`, que admite el prefijo `ASIG_TURNO_`). `_asigPodarViejas(props)` pierde el parámetro `props`:
las propiedades no se pasan, se leen de la base."""
import re

from . import config, js
from .camas import INTERNO, VALIDACION, err, ok

ASIG_PREFIX = "ASIG_TURNO_"
ASIG_MAX_KEYS = 30   # ~2 semanas de turnos

_CLAVE_TURNO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-(Dia|Noche)")


def asig_key_valida(key) -> bool:
    """_asigKeyValida: 'yyyy-MM-dd-Dia' | 'yyyy-MM-dd-Noche'."""
    return bool(_CLAVE_TURNO.fullmatch(js.texto(js.o(key, ""))))


def asig_podar_viejas() -> None:
    """_asigPodarViejas: borra las claves de asignación más antiguas cuando pasan de ASIG_MAX_KEYS."""
    claves = sorted(config.propiedades_con_prefijo(ASIG_PREFIX))   # orden lexicográfico = cronológico
    if len(claves) <= ASIG_MAX_KEYS:
        return
    for clave in claves[:len(claves) - ASIG_MAX_KEYS]:
        config.borrar_propiedad(clave)


def obtener_asignacion_turno(key) -> dict:
    """obtenerAsignacionTurno(key): ok({team, assign}) del turno; vacío si no hay."""
    if not asig_key_valida(key):
        return err("Clave de turno inválida: " + js.texto(key), VALIDACION)
    crudo = config.propiedad(ASIG_PREFIX + js.texto(key))
    if not crudo:
        return ok({"team": [], "assign": {}})
    try:
        data = js.parse(crudo)
    except ValueError:
        data = {"team": [], "assign": {}}
    if data is None:   # JSON.parse('null').team lanza en Diego: cae al catch externo
        return err("obtenerAsignacionTurno: TypeError", INTERNO)
    if not isinstance(data, dict):
        data = {}
    return ok({"team": js.o(data.get("team"), []), "assign": js.o(data.get("assign"), {})})
