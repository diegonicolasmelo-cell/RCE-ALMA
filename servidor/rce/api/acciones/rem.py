"""Familia 2i, parte 2: GENERAR_REM y GET_AUDITORIA (v2/api.gs; svc_rem.gs, svc_auditoria.gs; commit de Diego 499358a;
GENERAR_REM al día con 0b22283, versión 7.31).

- GENERAR_REM: desde 7.27 (Diego, 10-dic-2026) lo generan solo los coordinadores: exige la sesión de coordinación
  (`datos.coordToken`, la misma de las COORD_*) ANTES de todo, así que sin ella no hay fila en AUDIT_LOG (ni siquiera
  GENERAR_REM_RECHAZADO), como Diego, que la revisa antes de `_auditar`. Una sesión abierta con clave temporal tampoco
  sirve (como en las COORD_* de Django). La fila de AUDIT_LOG lleva el correo y la firma de la PERSONA (`ctx`), como
  Diego. Escritura auditada como en Diego (`_auditar`: AUDIT_LOG si sale bien, `GENERAR_REM_RECHAZADO` si es
  un rechazo VALIDACION). Escribe ESTADISTICAS_REM bajo el candado; la conciliación (`detalle`) trae nombres de
  pacientes, así que deja registro de acceso. Lógica: `rce/logica/rem.py`.
- GET_AUDITORIA: lectura sin auditar, como en Diego; cada cama con hallazgos trae nombre y código del paciente, así
  que deja registro de acceso. Lógica: `rce/logica/auditoria_calidad.py`.

Entrada acotada (`rce.api.topes`): `anio` y `mes` son texto o número de a lo más 10 unidades; el resto, el tope
general. Las diferencias con Diego están en servidor/LEEME.md («Familia 2i, parte 2»)."""
from rce.logica import auditoria_calidad, rem
from rce.logica.coordinacion import exigir_sesion

from .. import solo_lectura, topes
from ..registro import accion

_TOPES = {"anio": 10, "mes": 10}
_IDS = frozenset(("anio", "mes"))   # texto o número (la pantalla manda texto; un número pasa por String como en Diego)


@accion("GENERAR_REM", auditada=True, identidad=True)
def generar_rem(datos, ctx, ahora, entregados):
    sc = exigir_sesion(datos.get("coordToken"), ahora, ctx["email"])
    if not sc["ok"]:
        return sc
    return (topes.revisar(datos, _TOPES, ids=_IDS)
            or rem.generar_rem(datos.get("anio"), datos.get("mes"), email=ctx["email"], ahora=ahora,
                               entregados=entregados, guardar=not solo_lectura.activo()))


@accion("GET_AUDITORIA", identidad=True)
def get_auditoria(datos, ctx, ahora, entregados):
    return topes.revisar(datos, {}) or auditoria_calidad.auditoria_calidad(ahora=ahora, entregados=entregados)
