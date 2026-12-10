"""Familia 2j: gases del laboratorio (v2/api.gs; svc_gsa.gs, commit de Diego 0b22283). La lógica vive en
`rce/logica/gases.py`.

Diego retiró en la 7.29 la importación por PDF y su bandeja (GSA_IMPORTAR, GET_GSA_PENDIENTES, GSA_ASIGNAR,
GSA_DESCARTAR): quedan GET_GSA_DIA y GSA_PEGAR. Las retiradas las responde el despachador (`registro.RETIRADAS`).

Como en Diego, las escrituras pasan por `_auditar` (`auditada=True`) y las lecturas no. Además de Diego (sección
«Familia 2j» de servidor/LEEME.md):
- GET_GSA_DIA entrega valores de laboratorio por paciente (historia clínica): deja los episodios en el registro de
  accesos (6.3).
- Todo texto de entrada tiene largo máximo y tipo (`rce.api.topes`); `pids` es una lista (de a lo más 200)."""
from rce.logica import gases, js

from .. import topes
from ..registro import accion

VALIDACION = "VALIDACION"
MAX_PIDS = 200
_TOPES = {"idCama": 20, "patientId": 80, "fecha": 30, "hora": 10, "pids": 80, "valores": 40}
_SOLO_TEXTO = frozenset(("patientId", "fecha", "hora"))
_IDS = frozenset(("idCama",))


def _con_topes(fn):
    def envuelta(datos, ctx, ahora, *resto):
        return topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS) or fn(datos, ctx, ahora, *resto)
    envuelta.__name__ = fn.__name__
    return envuelta


@accion("GET_GSA_DIA", identidad=True)
@_con_topes
def get_gsa_dia(datos, ctx, ahora, entregados):
    pids = datos.get("pids")
    if js.verdad(pids) and not isinstance(pids, list):
        return {"ok": False, "error": "El campo «pids» debe ser una lista.", "codigo": VALIDACION}
    if isinstance(pids, list) and (len(pids) > MAX_PIDS or any(isinstance(p, (dict, list, bool)) for p in pids)):
        return {"ok": False, "error": "El campo «pids» trae demasiados pacientes o uno que no es texto.",
                "codigo": VALIDACION}
    fecha = datos.get("fecha")
    if fecha is not None and not isinstance(fecha, str):
        return {"ok": False, "error": "El campo «fecha» debe ser texto.", "codigo": VALIDACION}
    return gases.del_dia(fecha, pids, ahora=ahora, entregados=entregados)


@accion("GSA_PEGAR", auditada=True)
@_con_topes
def gsa_pegar(datos, ctx, ahora):
    return gases.pegar(datos, ctx, ahora=ahora)
