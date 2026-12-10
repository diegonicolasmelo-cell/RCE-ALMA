"""Familia 2h: entrega de turno y asignación (v2/api.gs → svc_entrega.gs y svc_turnos.gs; commit de Diego 499358a).

Como en Diego, GUARDAR_ENTREGA_TURNO y SET_ASIGNACION_TURNO pasan por `_auditar` (`auditada=True`) y escriben bajo
el candado; las lecturas no. La lógica vive en `rce/logica/entrega.py` y `rce/logica/turnos.py` (la asignación sale
de las Propiedades del script a la tabla protegida `PropiedadScript`, como en el bloque 1).

Además de Diego (decisiones 2h, en servidor/LEEME.md):
- GET_ENTREGA_TURNO entrega historia clínica (nombre, edad, diagnóstico, ventilación, plan…) de varias camas: va con
  `identidad=True` y deja en el registro de accesos el episodio de cada ficha. El paciente de cada cama sale de
  CAMAS_ESTADO; del cliente solo se toman las camas, la fecha y el turno.
- Topes y tipos de toda la entrada (`rce.api.topes`): `idCamas` es una lista de a lo más `CAMAS_MAX` ids (texto o
  número); fecha `aaaa-mm-dd` y turno Dia/Noche; `data` de SET_ASIGNACION_TURNO es texto JSON de a lo más
  `ASIGNACION_MAX` caracteres y `PROFUNDIDAD_ASIGNACION` niveles (su contenido lo revisa `turnos.asignacion_limpia`);
  el snapshot de la entrega, a lo más `SNAPSHOT_TOPE` (Diego lo corta a 45 000, y aquí también).
- GUARDAR_ENTREGA_TURNO: quien entrega (KINE_ENTREGA) y el correo salen de la sesión; `kineEntrega` del cliente no
  se usa. FECHA tiene que ser 'aaaa-mm-dd' real y TURNO Dia/Noche (rechazo sin escribir).
- GET_ENTREGAS_TURNO devuelve NOTAS (texto libre): va con `identidad=True` y anota `entrega:<ID>` por fila devuelta.
- SNAPSHOT_JSON y NOTAS se guardan cifrados (rce.esquema.IDENTIDAD, migración 0006_2h_cifrar_entregas_turno)."""
from rce.logica import entrega, js, turnos

from .. import topes
from ..registro import accion

CAMAS_MAX = 100
ASIGNACION_MAX = 10000
PROFUNDIDAD_ASIGNACION = 3
SNAPSHOT_TOPE = 50000
NOTAS_TOPE = 50000

_TOPES = {
    "idCamas": 20, "fecha": 30, "turno": 10, "key": 30, "data": ASIGNACION_MAX, "limite": 20,
    "kineEntrega": 20, "kineRecibe": 40, "notas": NOTAS_TOPE, "snapshotJson": SNAPSHOT_TOPE, "resumen": 40,
    "PLAN_FIRMA_KINE": 20, "firmaKine": 20,
}
_SOLO_TEXTO = frozenset(("fecha", "turno", "data", "kineEntrega", "kineRecibe", "notas", "snapshotJson",
                         "PLAN_FIRMA_KINE", "firmaKine"))
_IDS = frozenset(("limite",))


def _err(msg: str) -> dict:
    return {"ok": False, "error": msg, "codigo": topes.VALIDACION}


def _revisar(datos) -> "dict | None":
    r = topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS)
    if r or not isinstance(datos, dict):
        return r
    camas = datos.get("idCamas")
    if camas is not None:
        if not isinstance(camas, list):
            return _err("El campo «idCamas» debe ser una lista.")
        if len(camas) > CAMAS_MAX:
            return _err(f"El campo «idCamas» trae más de {CAMAS_MAX} camas.")
        if any(isinstance(c, bool) or not isinstance(c, (str, int, float)) for c in camas):
            return _err("El campo «idCamas» solo admite textos o números.")
    resumen = datos.get("resumen")
    if resumen is not None:
        if not isinstance(resumen, dict):
            return _err("El campo «resumen» debe ser un objeto.")
        for k in ("ocupadas", "enVM"):
            x = resumen.get(k)
            if x is not None and (isinstance(x, bool) or not isinstance(x, int) or not 0 <= x <= 10000):
                return _err(f"El campo «resumen.{k}» debe ser un número de camas.")
    data = datos.get("data")
    if isinstance(data, str) and topes.profundidad_json(data) > PROFUNDIDAD_ASIGNACION:
        return _err("El campo «data» está anidado demasiado hondo.")
    return None


def _con_topes(fn):
    def envuelta(datos, ctx, ahora, *resto):
        return _revisar(datos) or fn(datos, ctx, ahora, *resto)
    envuelta.__name__ = fn.__name__
    return envuelta


# --- Entrega de turno ----------------------------------------------------------------------------------------------

@accion("GET_ENTREGA_TURNO", identidad=True)
@_con_topes
def get_entrega_turno(datos, ctx, ahora, entregados):
    return entrega.obtener_entrega_turno(datos.get("idCamas"), datos.get("fecha"), datos.get("turno"), ahora=ahora,
                                         entregados=entregados)


@accion("GET_ENTREGAS_TURNO", identidad=True)
@_con_topes
def get_entregas_turno(datos, ctx, ahora, entregados):
    return entrega.obtener_entregas_turno(js.o(datos.get("limite"), 30), entregados)


@accion("GUARDAR_ENTREGA_TURNO", auditada=True)
@_con_topes
def guardar_entrega_turno(datos, ctx, ahora):
    return entrega.guardar_entrega_turno(datos, ctx, ahora=ahora)


# --- Asignación del turno ------------------------------------------------------------------------------------------

@accion("GET_ASIGNACION_TURNO")
@_con_topes
def get_asignacion_turno(datos, ctx, ahora):
    # `datos.key` ausente es `undefined` en Diego: el mensaje de rechazo dice «undefined».
    return turnos.obtener_asignacion_turno(datos["key"] if "key" in datos else "undefined")


@accion("SET_ASIGNACION_TURNO", auditada=True)
@_con_topes
def set_asignacion_turno(datos, ctx, ahora):
    return turnos.guardar_asignacion_turno(datos, ahora=ahora)
