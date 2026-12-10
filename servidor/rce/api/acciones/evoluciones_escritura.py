"""Familia 2d, parte 2: GUARDAR_EVOLUCION y ANULAR_EVENTO (v2/api.gs → svc_evoluciones.gs; commit de Diego 499358a).

Las dos pasan por `_auditar` (como en Diego) y escriben bajo `con_candado`: evolución, cama, procedimientos,
timeline, evaluaciones, reintubación y notificación se guardan todas o ninguna. La lógica vive en
`rce/logica/evolucion_escritura.py` (con `evolucion_comun.py`, `evolucion_efectos.py` y `texto_clinico.py`).

Además de Diego (decisiones 2d-2, en servidor/LEEME.md):
- Topes de entrada (`rce.api.topes`) que no rechazan lo que manda la pantalla: el formulario envía ~400 llaves de
  texto, número, booleano y JSON en texto, y sus cuadros de texto no tienen `maxlength`. Cada texto tiene a lo más
  `TOPE_CAMPO`; el texto clínico, sus bloques y toda llave `*_JSON`, a lo más `TOPE_TEXTO` (el límite de una celda de
  Sheets: lo que Apps Script tampoco podría guardar). Solo los identificadores (cama, turno) y la firma tienen tipo.
- La firma: `autorizar` ya exige que PLAN_FIRMA_KINE sea la del kinesiólogo de la sesión (como Diego); si falta,
  Diego rechaza («Falta firma del kinesiólogo») y la auditoría registra al kine de `ctx`.
- Ninguna de las dos entrega nombre ni RUT (la respuesta trae ids y el texto clínico, que no los lleva)."""
from rce.logica import evolucion_escritura as escritura

from .. import topes
from ..registro import accion

TOPE_CAMPO = 5000
TOPE_TEXTO = 50000
_LARGOS = ("TEXTO_GENERADO", "TEXTO_AUTO", "TEXTO_BLOQUES", "PLAN_PLANES", "PLAN_NOTA_TURNO")
_IDS = frozenset(("ID_CAMA", "idCama", "TURNO_KEY", "turnoKey"))
_SOLO_TEXTO = frozenset(("PLAN_FIRMA_KINE", "TEXTO_GENERADO", "TEXTO_AUTO", "TEXTO_BLOQUES", "tipo", "patientId"))


def _revisar(datos) -> "dict | None":
    if not isinstance(datos, dict):
        return None
    t = {k: (TOPE_TEXTO if (k in _LARGOS or str(k).endswith("_JSON")) else TOPE_CAMPO) for k in datos}
    t.update({k: 40 for k in _IDS}, PLAN_FIRMA_KINE=200, tipo=40, patientId=80)
    return topes.revisar(datos, t, _SOLO_TEXTO, _IDS)


@accion("GUARDAR_EVOLUCION", auditada=True)
def guardar_evolucion(datos, ctx, ahora):
    return _revisar(datos) or escritura.guardar_evolucion(datos, ctx, ahora=ahora)


@accion("ANULAR_EVENTO", auditada=True)
def anular_evento(datos, ctx, ahora):
    return _revisar(datos) or escritura.anular_evento(datos, ctx, ahora=ahora)
