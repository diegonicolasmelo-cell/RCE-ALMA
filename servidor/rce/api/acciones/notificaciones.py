"""Familia 2f: notificaciones, alertas y sugerencias (v2/api.gs; svc_notificaciones.gs y svc_turnos.gs, commit de
Diego 499358a). Seis acciones: GET_ALERTAS, GET_NOTIFICACIONES, COORD_AVISO, GET_SUGERENCIAS, GUARDAR_SUGERENCIA y
SET_SUGERENCIA_ESTADO.

La campana (`alertas_unidad`) y el buzón (`notif_listar`) ya estaban portados en 2a para GET_BOOT
(`rce/logica/notificaciones.py`): aquí se reutilizan. Lo nuevo: `coord_aviso` (mismo módulo) y
`rce/logica/sugerencias.py`. Como en Diego, GUARDAR_SUGERENCIA y SET_SUGERENCIA_ESTADO pasan por `_auditar`;
COORD_AVISO exige la sesión de coordinación dentro de la acción. Se audita sin el texto del aviso (Diego no lo hace).

Además de Diego (reglas de la casa; detalle en servidor/LEEME.md, familia 2f):
- Entradas con `topes` (largo, tipo); la fecha de GET_ALERTAS, si viene, es `AAAA-MM-DD` ASCII, existe y no pasa de un
  año en el futuro (la pantalla manda `gDate` o hoy).
- GET_ALERTAS y GET_NOTIFICACIONES quedan en el registro de accesos: la campana es estado clínico por cama (se anota
  el PATIENT_ID de cada cama con alerta) y el buzón trae las notas del turno y los gases importados (se anota
  `sin-pid:notif:<cama>` por cada fila con cama: `camas_de_notif`).
- La firma de GUARDAR_SUGERENCIA sale de la sesión; COORD_AVISO y las sugerencias escriben bajo candado."""
import re
from datetime import date, timedelta

from rce.logica import camas, fechas, js, notificaciones, sugerencias

from .. import topes
from ..registro import accion

ok, err = camas.ok, camas.err
_TOPES = {"fecha": 30, "limite": 20, "token": 200, "texto": 50000, "firma": 20, "id": 80, "estado": 20, "nota": 2000}
_SOLO_TEXTO = frozenset(("fecha", "token", "texto", "firma", "estado", "nota"))
_IDS = frozenset(("limite", "id"))
_FECHA = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})\Z", re.ASCII)
FUTURO_MAX_DIAS = 366


def _con_topes(fn):
    def envuelta(datos, ctx, ahora, *resto):
        return topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS) or fn(datos, ctx, ahora, *resto)
    envuelta.__name__ = fn.__name__
    return envuelta


def fecha_alertas(fecha, ahora) -> "str | None":
    """La fecha de referencia de la campana: '' si no viene (hoy), la fecha si es válida, None si se rechaza."""
    if not js.verdad(fecha):
        return ""
    m = _FECHA.match(fecha) if isinstance(fecha, str) else None
    if not m:
        return None
    try:
        d = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    if d > date.fromisoformat(fechas.hoy(ahora)) + timedelta(days=FUTURO_MAX_DIAS):
        return None
    return fecha


_GSA_CAMAS = re.compile(r"camas ([0-9]+(?:, [0-9]+)*)")


def camas_de_notif(n: dict) -> list:
    """Las camas de una fila del buzón que trae detalle clínico: toda fila con REF_CAMA (hoy la «nota» del turno;
    cualquier tipo futuro que la lleve también) y la importación de gases de Diego («gsa»), que nombra las camas en
    el DETALLE («camas 3, 5 · …»). «version» y «coord» no traen cama (el aviso pasa por `identidad_texto`)."""
    if js.verdad(n.get("REF_CAMA")):
        return [js.texto(n["REF_CAMA"])]
    if js.texto(n.get("TIPO")) == "gsa":
        m = _GSA_CAMAS.match(js.texto(n.get("DETALLE")))
        return m[1].split(", ") if m else []
    return []


@accion("GET_ALERTAS", identidad=True)
@_con_topes
def get_alertas(datos, ctx, ahora, entregados):
    ref = fecha_alertas(datos.get("fecha"), ahora)
    if ref is None:
        return err("Fecha inválida: se espera AAAA-MM-DD (y no más de un año adelante).", camas.VALIDACION)
    alertas = notificaciones.alertas_unidad(ref or None, ahora)
    con_cama = {js.texto(a.get("cama")) for a in alertas if js.verdad(a.get("cama"))}
    if con_cama:
        for c in camas.leer_todos("CAMAS_ESTADO"):
            id_ = js.texto(c.get("ID_CAMA"))
            if id_ in con_cama:
                entregados.append(js.texto(c["PATIENT_ID"]) if js.verdad(c.get("PATIENT_ID")) else f"sin-pid:cama:{id_}")
    return ok({"alertas": alertas})


@accion("GET_NOTIFICACIONES", identidad=True)
@_con_topes
def get_notificaciones(datos, ctx, ahora, entregados):
    r = notificaciones.notif_listar(datos)
    for n in r["data"]["notifs"]:
        for cama in camas_de_notif(n):
            entregados.append("sin-pid:notif:" + cama)
    return r


@accion("COORD_AVISO", auditada=True)
@_con_topes
def coord_aviso(datos, ctx, ahora):
    return notificaciones.coord_aviso(datos, ahora, ctx["email"])


@accion("GET_SUGERENCIAS")
@_con_topes
def get_sugerencias(datos, ctx, ahora):
    return sugerencias.obtener_sugerencias()


@accion("GUARDAR_SUGERENCIA", auditada=True)
@_con_topes
def guardar_sugerencia(datos, ctx, ahora):
    return sugerencias.guardar_sugerencia(datos, ctx, ahora=ahora)


@accion("SET_SUGERENCIA_ESTADO", auditada=True)
@_con_topes
def set_sugerencia_estado(datos, ctx, ahora):
    return sugerencias.set_sugerencia_estado(datos, ahora=ahora)
