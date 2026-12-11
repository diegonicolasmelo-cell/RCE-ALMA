"""Familia 2d, parte 1: las lecturas de evoluciones y las plantillas (v2/api.gs; svc_evoluciones.gs y
svc_plantillas.gs, commit de Diego 499358a). GUARDAR_EVOLUCION y ANULAR_EVENTO (parte 2) viven en otro módulo.

Como en Diego, PLANTILLA_GUARDAR y PLANTILLA_RETIRAR pasan por `_auditar` (`auditada=True`) y las lecturas no. La
lógica vive en `rce/logica/evoluciones_lectura.py`, `rce/logica/plantillas.py` y, para GET_EVOS_DEL_DIA y
GET_PLANTILLAS, en `rce/logica/evoluciones.py` (portado en 2a para GET_BOOT).

Además de Diego (decisiones 2d-1, en servidor/LEEME.md):
- Las que entregan evoluciones enteras o el Registro Diario (traen PAC_NOMBRE y COD_PACIENTE) van con
  `identidad=True` y dejan el episodio en el registro de accesos (6.3); sin PATIENT_ID, `sin-pid:evo:<cama>`.
- Todo texto de entrada tiene largo máximo y tipo (`rce.api.topes`); `pids` tiene que ser una lista de textos o
  números (a lo más `PIDS_MAX`), antes de leer o escribir nada."""
from rce.logica import config, evoluciones, js, plantillas, repo
from rce.logica.camas import ok
from rce.logica import evoluciones_lectura as lect

from .. import topes
from ..registro import accion

_TOPES = {
    "idCama": 20, "ID_CAMA": 20, "turnoKey": 30, "patientId": 80, "fecha": 30, "limite": 20, "pids": 80,
    "dueno": 100, "caso": 100, "nombre": 200, "cuerpo": 10000, "id": 80, "token": 200,
    "PLAN_FIRMA_KINE": 20, "firmaKine": 20,
}
_SOLO_TEXTO = frozenset(("turnoKey", "patientId", "fecha", "dueno", "caso", "nombre", "cuerpo", "token",
                         "PLAN_FIRMA_KINE", "firmaKine"))
_IDS = frozenset(("idCama", "ID_CAMA", "id", "limite"))
PIDS_MAX = 1000


def _err(msg: str) -> dict:
    return {"ok": False, "error": msg, "codigo": topes.VALIDACION}


def _revisar(datos: dict) -> "dict | None":
    r = topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS)
    if r or not isinstance(datos, dict) or datos.get("pids") is None:
        return r
    pids = datos["pids"]
    if not isinstance(pids, list):
        return _err("El campo «pids» debe ser una lista.")
    if len(pids) > PIDS_MAX:
        return _err(f"El campo «pids» trae más de {PIDS_MAX} elementos.")
    if any(isinstance(p, bool) or not isinstance(p, (str, int, float)) for p in pids):
        return _err("El campo «pids» solo admite textos o números.")
    return None


def _con_topes(fn):
    def envuelta(datos, ctx, ahora, *resto):
        return _revisar(datos) or fn(datos, ctx, ahora, *resto)
    envuelta.__name__ = fn.__name__
    return envuelta


def _d(datos: dict, clave: str):
    """`datos.clave`, con `undefined` si no vino."""
    return datos[clave] if clave in datos else lect.INDEFINIDO


def anotar_evos(evos, entregados: list) -> None:
    """Anota el episodio de cada evolución que entrega nombre o código del paciente (también la `_PREVIA_DIA` que
    viaja adentro); sin PATIENT_ID, `sin-pid:evo:<ID_CAMA>`."""
    for e in evos:
        if not isinstance(e, dict):
            continue
        if isinstance(e.get("_PREVIA_DIA"), dict):
            anotar_evos([e["_PREVIA_DIA"]], entregados)
        if not (js.verdad(e.get("PAC_NOMBRE")) or js.verdad(e.get("COD_PACIENTE"))):
            continue
        entregados.append(js.texto(e["PATIENT_ID"]) if js.verdad(e.get("PATIENT_ID"))
                          else f"sin-pid:evo:{js.texto(js.o(e.get('ID_CAMA'), '?'))}")


def _del_paciente_de_la_cama(evo: dict, id_cama) -> bool:
    """¿La evolución está viva (EVOLUCIONES) y es del paciente que la cama tiene ahora?"""
    if not js.verdad(id_cama):
        return False
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama))
    if not cama or not config.es_verdadero(cama.get("OCUPADA")):
        return False
    id_evo = js.recortar(js.texto(js.o(evo.get("ID_EVOLUCION"), "")))
    viva = repo.buscar("EVOLUCIONES", "ID_EVOLUCION", id_evo) if id_evo else None
    if not viva or js.recortar(js.texto(js.o(viva.get("PATIENT_ID"), ""))) != js.recortar(
            js.texto(js.o(evo.get("PATIENT_ID"), ""))):
        return False
    return js.recortar(js.texto(js.o(evo.get("PATIENT_ID"), ""))) == js.recortar(js.texto(js.o(cama.get("PATIENT_ID"), "")))


# --- Lecturas ------------------------------------------------------------------------------------------------------

@accion("GET_EVOLUCION", identidad=True)
@_con_topes
def get_evolucion(datos, ctx, ahora, entregados):
    r = lect.obtener_evolucion(_d(datos, "idCama"), _d(datos, "turnoKey"), _d(datos, "patientId"))
    pid = datos.get("patientId")
    # M2 de la revisión del PR #79: un patientId de solo espacios es «verdadero» pero obtener_evolucion lo recorta a
    # vacío y cae a `CAMA_<cama>_<turno>` (también en el archivo): vale como «sin paciente».
    if (ctx or {}).get("pantalla") and not (js.verdad(pid) and js.recortar(js.texto(pid))) and (
            (r.get("ok") and r["data"] and not _del_paciente_de_la_cama(r["data"], datos.get("idCama")))
            or (not r.get("ok") and r.get("codigo") == "VALIDACION")):
        # Barrido de la pestaña vieja (PR #78, defecto 4): sin patientId, `CAMA_<cama>_<turno>` también se busca en
        # EVOLUCIONES_ARCHIVO y devolvía la evolución de un paciente egresado a quien mira al que la cama tiene ahora
        # (o, si el nuevo ya guardó la suya, el rechazo «dos pacientes en ese turno»). Desde la pantalla, sin paciente
        # solo vale la evolución viva del paciente de la cama; si no, «sin evolución» (diferencia con Diego, que
        # devuelve la archivada; su pantalla 0b22283 no llama a GET_EVOLUCION).
        return ok(None)
    if r.get("ok") and r["data"]:
        anotar_evos([r["data"]], entregados)
    return r


@accion("GET_EVO_TURNO", identidad=True)
@_con_topes
def get_evo_turno(datos, ctx, ahora, entregados):
    r = lect.obtener_evo_turno(_d(datos, "idCama"), _d(datos, "turnoKey"), js.o(datos.get("patientId"), ""))
    if r.get("ok"):
        anotar_evos([r["data"]["actual"], r["data"]["previa"]], entregados)
    return r


@accion("GET_EVOLUCION_PREVIA", identidad=True)
@_con_topes
def get_evolucion_previa(datos, ctx, ahora, entregados):
    r = lect.obtener_evolucion_previa(_d(datos, "idCama"), _d(datos, "turnoKey"))
    if r.get("ok") and r["data"]:
        anotar_evos([r["data"]], entregados)
    return r


@accion("GET_EVOLUCIONES_RECIENTES", identidad=True)
@_con_topes
def get_evoluciones_recientes(datos, ctx, ahora, entregados):
    r = lect.obtener_evoluciones_recientes(_d(datos, "idCama"), js.o(datos.get("limite"), 14))
    if r.get("ok"):
        anotar_evos(r["data"], entregados)
    return r


@accion("GET_EVOS_DEL_DIA", identidad=True)
@_con_topes
def get_evos_del_dia(datos, ctx, ahora, entregados):
    r = evoluciones.obtener_evos_del_dia(datos.get("fecha"), ahora)
    if r.get("ok"):
        anotar_evos(r["data"], entregados)
    return r


@accion("GET_REINTUB_N")
@_con_topes
def get_reintub_n(datos, ctx, ahora):
    return lect.contar_reintubaciones(datos.get("pids"))


@accion("GET_PLANTILLAS")
@_con_topes
def get_plantillas(datos, ctx, ahora):
    return {"ok": True, "data": {"plantillas": evoluciones.plantillas_listar()}}


# --- Escrituras ----------------------------------------------------------------------------------------------------

@accion("PLANTILLA_GUARDAR", auditada=True)
@_con_topes
def plantilla_guardar(datos, ctx, ahora):
    return plantillas.guardar(datos, ahora, ctx)


@accion("PLANTILLA_RETIRAR", auditada=True)
@_con_topes
def plantilla_retirar(datos, ctx, ahora):
    return plantillas.desactivar(datos, ahora, ctx)
