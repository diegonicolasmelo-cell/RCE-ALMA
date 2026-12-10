"""Familia 2e: línea de tiempo, procedimientos, eventos y escalas (v2/api.gs; svc_timeline.gs, svc_procedimientos.gs,
svc_eventos.gs, svc_evaluaciones.gs y obtenerHistorialPaciente/Unidad de svc_evoluciones.gs; commit de Diego 499358a).

Como en Diego, AGREGAR_HITO, ANEXAR_EVENTO, ANULAR_ANEXO, EVAL_REGISTRAR y EPISODIO_ESCALA pasan por `_auditar` y las
lecturas no. La lógica vive en `rce/logica/timeline.py`, `eventos.py` y `evaluaciones.py`.

Además de Diego (decisiones 2e, en servidor/LEEME.md):
- GET_HISTORIAL_PACIENTE y GET_HISTORIAL_UNIDAD entregan evoluciones enteras (PAC_NOMBRE, COD_PACIENTE) y
  GET_CAMBIOS_NOCHE el NOMBRE de cada cama: van con `identidad=True` (registro de accesos, 6.3).
- Todo texto de entrada tiene largo máximo y tipo (`rce.api.topes`), antes de leer o escribir nada.
- Revisión de seguridad del PR #52: AGREGAR_HITO exige cama ocupada, toma el paciente de la cama, firma con la
  sesión (el cliente ya no pisa autor ni correo), limita el tipo y valida la fecha; EVAL_REGISTRAR y EPISODIO_ESCALA
  firman con la sesión y EVAL_REGISTRAR toma el paciente de la cama; las tres dejan paciente y cama en AUDIT_LOG.
  GET_TIMELINE deja registro de acceso (entrega hitos de ocupantes anteriores de la cama).
- 2ª revisión del PR #52: GET_EVALUACIONES y GET_PROCEDIMIENTOS leen historia de un patientId o idEvolucion
  cualquiera: también van con `identidad=True`."""
from rce.logica import evaluaciones, eventos, js, timeline
from rce.logica.evoluciones_lectura import INDEFINIDO, cadena

from .. import topes
from ..registro import accion
from .evoluciones_lectura import anotar_evos

_TOPES = {
    "idCama": 20, "ID_CAMA": 20, "patientId": 80, "PATIENT_ID": 80, "idEvolucion": 80, "ID_EVOLUCION": 80,
    "turnoKey": 30, "tipo": 30, "hora": 10, "detalle": 2000, "proc": 200, "cultTipo": 200, "cultHallazgo": 2000,
    "coordToken": 200, "idProc": 80, "fecha": 30, "FECHA": 30, "turno": 10, "TURNO": 10, "escala": 30, "ESCALA": 30,
    "total": 30, "TOTAL": 30, "valor": 30, "firma": 60, "FIRMA": 60, "firmaKine": 20, "PLAN_FIRMA_KINE": 20,
    "origen": 30, "ORIGEN": 30, "anulaId": 80, "texto": 5000, "autor": 60, "autorEmail": 200,
}
_SOLO_TEXTO = frozenset((
    "patientId", "PATIENT_ID", "turnoKey", "tipo", "hora", "detalle", "proc", "cultTipo", "cultHallazgo",
    "coordToken", "fecha", "FECHA", "turno", "TURNO", "escala", "ESCALA", "firma", "FIRMA", "firmaKine",
    "PLAN_FIRMA_KINE", "origen", "ORIGEN", "texto", "autor", "autorEmail"))
# Identificadores y valores de escala: texto o número.
_IDS = frozenset(("idCama", "ID_CAMA", "idEvolucion", "ID_EVOLUCION", "idProc", "anulaId", "total", "TOTAL", "valor"))


def _con_topes(fn):
    def envuelta(datos, ctx, ahora, *resto):
        return topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS) or fn(datos, ctx, ahora, *resto)
    envuelta.__name__ = fn.__name__
    return envuelta


def _d(datos: dict, clave: str):
    """`datos.clave`, con `undefined` si no vino."""
    return datos[clave] if clave in datos else INDEFINIDO


# --- Lecturas ------------------------------------------------------------------------------------------------------

@accion("GET_TIMELINE", identidad=True)
@_con_topes
def get_timeline(datos, ctx, ahora, entregados):
    r = timeline.obtener_timeline(cadena(_d(datos, "idCama")))
    if r.get("ok"):
        for h in r["data"]:
            entregados.append(js.texto(h["PATIENT_ID"]) if js.verdad(h.get("PATIENT_ID"))
                              else f"sin-pid:hito:{js.texto(js.o(h.get('ID_CAMA'), '?'))}")
    return r


@accion("GET_PROCEDIMIENTOS", identidad=True)
@_con_topes
def get_procedimientos(datos, ctx, ahora, entregados):
    r = timeline.obtener_procedimientos(cadena(_d(datos, "idEvolucion")))
    if r.get("ok"):
        for p in r["data"]:
            entregados.append(js.texto(p["PATIENT_ID"]) if js.verdad(p.get("PATIENT_ID"))
                              else f"sin-pid:proc:{js.texto(js.o(p.get('ID_CAMA'), '?'))}")
    return r


@accion("GET_HISTORIAL_PACIENTE", identidad=True)
@_con_topes
def get_historial_paciente(datos, ctx, ahora, entregados):
    r = timeline.obtener_historial_paciente(_d(datos, "idCama"), js.o(datos.get("patientId"), ""), ahora=ahora)
    if r.get("ok"):
        anotar_evos(r["data"]["evoluciones"], entregados)
    return r


@accion("GET_HISTORIAL_UNIDAD", identidad=True)
@_con_topes
def get_historial_unidad(datos, ctx, ahora, entregados):
    r = timeline.obtener_historial_unidad(ahora=ahora)
    if r.get("ok"):
        cols = r["data"]["evoCols"]
        for pid, b in r["data"]["porPid"].items():
            anotar_evos([dict(zip(cols, fila)) for fila in b["evoluciones"]], entregados)
    return r


@accion("GET_CAMBIOS_NOCHE", identidad=True)
@_con_topes
def get_cambios_noche(datos, ctx, ahora, entregados):
    return eventos.cambios_esta_noche(datos.get("fecha"), ahora=ahora, entregados=entregados)


@accion("GET_EVALUACIONES", identidad=True)
@_con_topes
def get_evaluaciones(datos, ctx, ahora, entregados):
    r = evaluaciones.obtener_evaluaciones(datos)
    if r.get("ok") and r["data"]["serie"]:
        entregados.append(js.texto(r["data"]["patientId"]))
    return r


# --- Escrituras ----------------------------------------------------------------------------------------------------

@accion("AGREGAR_HITO", auditada=True)
@_con_topes
def agregar_hito(datos, ctx, ahora):
    return timeline.agregar_hito(datos, ctx, ahora=ahora)


@accion("ANEXAR_EVENTO", auditada=True)
@_con_topes
def anexar_evento(datos, ctx, ahora):
    return eventos.anexar_evento_rapido(datos, ctx, ahora=ahora)


@accion("ANULAR_ANEXO", auditada=True)
@_con_topes
def anular_anexo(datos, ctx, ahora):
    return eventos.anular_anexo(datos, ctx, ahora=ahora)


@accion("EVAL_REGISTRAR", auditada=True)
@_con_topes
def eval_registrar(datos, ctx, ahora):
    return evaluaciones.eval_registrar(datos, ctx, ahora=ahora)


@accion("EPISODIO_ESCALA", auditada=True)
@_con_topes
def episodio_escala(datos, ctx, ahora):
    return evaluaciones.episodio_escala(datos, ctx, ahora=ahora)
