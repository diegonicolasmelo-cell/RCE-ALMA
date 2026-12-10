"""Asignación de camas del turno («🎨 Asignar turno»): porte de `v2/svc_turnos.gs` (commit de Diego 499358a).

Diego la guarda en Propiedades del script (`ASIG_TURNO_<turnoKey>` = JSON `{team:[firma], assign:{"<cama>": firma}}`)
y conserva las 30 claves más recientes. Aquí viven en las propiedades protegidas de `rce.logica.config` (la tabla
`PropiedadScript`, que admite el prefijo `ASIG_TURNO_`). `_asigPodarViejas(props)` pierde el parámetro `props`:
las propiedades no se pasan, se leen de la base.

`guardar_asignacion_turno` (SET_ASIGNACION_TURNO, familia 2h) revisa el JSON más que Diego (decisiones 2h en
servidor/LEEME.md): la asignación tiene que ser un objeto; `team`, una lista de firmas (texto o número de a lo más
`FIRMA_MAX` caracteres); `assign`, un objeto `{cama: firma}` de a lo más `ASSIGN_MAX` camas. Diego guarda cualquier
`assign` que sea objeto (también una lista o algo anidado) y pasa a texto lo que venga en `team`. Las claves que no son
`team` ni `assign` se descartan, como en Diego."""
import re

from . import config, js
from .camas import INTERNO, VALIDACION, con_candado, err, ok

ASIG_PREFIX = "ASIG_TURNO_"
ASIG_MAX_KEYS = 30   # ~2 semanas de turnos
TEAM_MAX = 6         # Diego: data.team.slice(0, 6)
TEAM_LISTA_MAX = 50  # firmas que se aceptan en `team` antes de cortar a TEAM_MAX
ASSIGN_MAX = 100     # camas en `assign` (la unidad tiene 18)
FIRMA_MAX = 20
CAMA_MAX = 20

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
    """obtenerAsignacionTurno(key): ok({team, assign}) del turno; vacío si no hay. Quien llama pasa el texto
    'undefined' cuando `datos.key` no vino (es lo que escribe `'…: ' + key` en Diego)."""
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


def _es_firma(x, tope: int) -> bool:
    """Texto, o número finito (Diego lo pasa por String), de a lo más `tope` caracteres."""
    if isinstance(x, bool) or not isinstance(x, (str, int, float)):
        return False
    t = js.texto(x)
    return t not in ("NaN", "Infinity", "-Infinity") and len(t) <= tope


def asignacion_limpia(data) -> tuple:
    """(limpio, "") con el `limpio` de `_guardarAsignacionTurnoInterno` ({team, assign}), o (None, motivo) si la
    asignación no pasa la revisión."""
    if not isinstance(data, dict):
        return None, "La asignación debe ser un objeto {team, assign}."
    team = data.get("team")
    if team is None:
        team = []
    if not isinstance(team, list) or len(team) > TEAM_LISTA_MAX or not all(_es_firma(f, FIRMA_MAX) for f in team):
        return None, f"El equipo («team») debe ser una lista de firmas de a lo más {FIRMA_MAX} caracteres."
    assign = data.get("assign")
    if not js.verdad(assign):   # `data.assign && typeof data.assign === 'object'`: lo falso queda en {}
        assign = {}
    if not isinstance(assign, dict) or len(assign) > ASSIGN_MAX:
        return None, f"Las camas («assign») deben ser un objeto {{cama: firma}} de a lo más {ASSIGN_MAX} camas."
    for cama, firma in assign.items():
        if len(cama) > CAMA_MAX or (firma is not None and not _es_firma(firma, FIRMA_MAX)):
            return None, f"Cada cama de «assign» lleva una firma de a lo más {FIRMA_MAX} caracteres."
    return {"team": [js.texto(f) for f in team[:TEAM_MAX]], "assign": assign}, ""


def guardar_asignacion_turno(datos: dict, *, ahora) -> dict:
    """guardarAsignacionTurno(datos): `datos.key` y `datos.data` (JSON en texto), bajo el candado como Diego."""
    datos = datos if isinstance(datos, dict) else {}

    def hacer():
        key = js.texto(js.o(datos.get("key"), ""))
        if not asig_key_valida(key):
            return err("Clave de turno inválida: " + key, VALIDACION)
        try:
            data = js.parse(js.texto(js.o(datos.get("data"), "{}")))
        except ValueError:
            return err("Payload de asignación no es JSON válido", VALIDACION)
        limpio, motivo = asignacion_limpia(data)
        if limpio is None:
            return err(motivo, VALIDACION)
        config.fijar_propiedad(ASIG_PREFIX + key, js.stringify(limpio), ahora)
        asig_podar_viejas()
        return ok({"accion": "asignacion_guardada", "key": key})

    return con_candado("guardarAsignacionTurno", hacer)
