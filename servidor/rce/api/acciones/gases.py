"""Familia 2j: gases del laboratorio (v2/api.gs; svc_gsa.gs, commit de Diego 499358a). La lógica vive en
`rce/logica/gases.py`.

Como en Diego, las escrituras pasan por `_auditar` (`auditada=True`) y las lecturas no. Además de Diego (sección
«Familia 2j» de servidor/LEEME.md):
- GSA_IMPORTAR desde la pantalla ya no lee Drive: responde NO_ENCONTRADO y explica que los gases llegan solos por el
  importador (`POST /rce/gases`, con su llave; `rce/api/importador.py`).
- GET_GSA_DIA entrega valores de laboratorio por paciente (historia clínica): deja los episodios en el registro de
  accesos (6.3).
- Todo texto de entrada tiene largo máximo y tipo (`rce.api.topes`); `pids` es una lista (de a lo más 200)."""
from rce.logica import gases, js

from .. import topes
from ..registro import accion

NO_ENCONTRADO, VALIDACION = "NO_ENCONTRADO", "VALIDACION"
MAX_PIDS = 200
_TOPES = {"idCama": 20, "idGsa": 80, "patientId": 80, "fecha": 30, "hora": 10, "motivo": 500, "pids": 80,
          "valores": 40}
_SOLO_TEXTO = frozenset(("patientId", "fecha", "hora", "motivo"))
_IDS = frozenset(("idCama", "idGsa"))

IMPORTAR_NO_APLICA = ("Los gases del laboratorio ya no se importan desde este botón: el importador de la carpeta de "
                      "Drive los envía solo al servidor. Los que no se pudieron emparejar están en la bandeja.")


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


@accion("GET_GSA_PENDIENTES")
@_con_topes
def get_gsa_pendientes(datos, ctx, ahora):
    return gases.pendientes()


@accion("GSA_IMPORTAR", auditada=True)
@_con_topes
def gsa_importar(datos, ctx, ahora):
    return {"ok": False, "error": IMPORTAR_NO_APLICA, "codigo": NO_ENCONTRADO}


@accion("GSA_PEGAR", auditada=True)
@_con_topes
def gsa_pegar(datos, ctx, ahora):
    return gases.pegar(datos, ctx, ahora=ahora)


@accion("GSA_ASIGNAR", auditada=True)
@_con_topes
def gsa_asignar(datos, ctx, ahora):
    return gases.asignar(datos, ctx, ahora=ahora)


@accion("GSA_DESCARTAR", auditada=True)
@_con_topes
def gsa_descartar(datos, ctx, ahora):
    return gases.descartar(datos, ctx, ahora=ahora)
