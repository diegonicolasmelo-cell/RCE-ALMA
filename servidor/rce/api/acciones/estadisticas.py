"""Familia 2i, parte 1: GET_STATS, GET_PIVOT y GET_INDICADORES (v2/api.gs; svc_stats.gs y svc_indicadores.gs, commit
de Diego 499358a; GET_INDICADORES al día con 0b22283 + svc_indicadores_celular.gs). GENERAR_REM y GET_AUDITORIA
(parte 2) viven en otro módulo. La lógica está en `rce/logica/estadisticas.py` e `indicadores_celular.py`.

Son lecturas: no toman el candado ni pasan por `_auditar`, como en Diego. Además de Diego (decisiones 2i-1, en
servidor/LEEME.md):
- `desde` y `hasta` son texto (o null / ausentes) de a lo más 30 caracteres (`rce.api.topes`); Diego los pasaba por
  `String()`. Cualquier otro campo de `datos` se acota con el tope general.
- GET_PIVOT entrega una fila por turno (sin nombre ni RUT, pero con cama, fecha, edad, sexo y diagnóstico): va con
  `identidad=True` y deja en el registro de accesos (6.3) el PATIENT_ID de cada fila entregada; sin PATIENT_ID,
  `sin-pid:pivot:<cama>`. GET_STATS solo entrega agregados y no deja fila.
- GET_INDICADORES (al día con 0b22283, 7.31): desde 7.28 Diego suma `fuente`, `paralelo`, fracaso a 24 y 48 h y
  `reintubaciones`; en PARALELO/CELULAR `paralelo.diferencias` trae el NOMBRE del paciente (nunca el RUT), así que va
  con `identidad=True` y deja en el registro de accesos el PATIENT_ID de cada fila entregada con nombre. Con fuente
  EVOLUCION (rangos antes de CONFIG.FUENTE_REM_DESDE) sigue siendo solo agregados y no deja fila. Como en Diego, la
  puede pedir cualquier kine con sesión (no exige la sesión de coordinación de GENERAR_REM)."""
from rce.logica import estadisticas

from .. import topes
from ..registro import accion

_TOPES = {"desde": 30, "hasta": 30, "token": 200, "PLAN_FIRMA_KINE": 20, "firmaKine": 20}
_SOLO_TEXTO = frozenset(("desde", "hasta", "token", "PLAN_FIRMA_KINE", "firmaKine"))


def _revisar(datos) -> "dict | None":
    return topes.revisar(datos, _TOPES, _SOLO_TEXTO)


@accion("GET_STATS")
def get_stats(datos, ctx, ahora):
    return _revisar(datos) or estadisticas.obtener_stats(datos.get("desde"), datos.get("hasta"))


@accion("GET_INDICADORES", identidad=True)
def get_indicadores(datos, ctx, ahora, entregados):
    return _revisar(datos) or estadisticas.calcular_indicadores(datos.get("desde"), datos.get("hasta"), entregados)


@accion("GET_PIVOT", identidad=True)
def get_pivot(datos, ctx, ahora, entregados):
    return _revisar(datos) or estadisticas.datos_pivot(datos.get("desde"), datos.get("hasta"), entregados)
