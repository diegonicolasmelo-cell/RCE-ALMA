"""Familia 2g: equipos y stock (v2/api.gs → svc_equipos.gs; commit de Diego 499358a).

Como en Diego, las escrituras pasan por `_auditar` (`auditada=True`) y las lecturas no. La lógica vive en
`rce/logica/equipos.py` (la misma que usa el celular, `movil/`). Ninguna acción entrega nombre ni RUT de pacientes
(hablan de camas y equipos): no van con `identidad`.

Además de Diego (decisiones 2g, en servidor/LEEME.md):
- Topes de entrada (`rce.api.topes`) antes de leer o escribir nada: largo de cada texto, ids y textos con su tipo
  (`idVm` e `id` solo texto; cama, cantidades y límites, texto o número), `movimientos` una lista de a lo más
  `MAX_MOVIMIENTOS` objetos, la foto con su propio tope.
- REGISTRAR_FALLA_VM: la firma es la de la sesión (Diego tomaba `firmaKine` del cliente si la sesión no traía) y la
  foto va al disco del servidor (`RCE_FALLAS_FOTOS_DIR`), no a Drive."""
from django.conf import settings

from rce.logica import equipos, js

from .. import topes
from ..registro import accion

MAX_MOVIMIENTOS = 200
_TOPES = {
    "idVm": 80, "id": 80, "idCama": 20, "patientId": 80, "nombre": 120, "marca": 80, "modelo": 80, "serie": 80,
    "inventario": 80, "anio": 10, "categoria": 30, "estado": 60, "obs": 2000, "motivo": 500, "detalle": 500,
    "descripcion": 2000, "fotoB64": topes.FOTO_B64_MAX, "fotoMime": 60, "fecha": 30, "fechaMant": 30,
    "fechaMantProx": 30, "ubicTipo": 20, "ubicDetalle": 80, "tipo": 20, "k": 10, "origen": 20, "firmaKine": 20,
    "limite": 20, "delta": 20, "cantidad": 20,
}
_SOLO_TEXTO = frozenset((
    "idVm", "id", "patientId", "nombre", "marca", "modelo", "serie", "inventario", "categoria", "estado", "obs",
    "motivo", "descripcion", "fotoB64", "fotoMime", "fecha", "fechaMant", "fechaMantProx", "ubicTipo", "tipo", "k",
    "origen", "firmaKine"))
_IDS = frozenset(("idCama", "limite", "delta", "cantidad", "anio", "ubicDetalle"))


MAX_ELEMENTOS_DETALLE = 100   # claves y elementos de `detalle` (EQUIPO_CHECK lo guarda en DETALLE_JSON), contados a fondo


def _elementos(v) -> int:
    if isinstance(v, dict):
        return len(v) + sum(_elementos(x) for x in v.values())
    if isinstance(v, list):
        return len(v) + sum(_elementos(x) for x in v)
    return 0


def _revisar(datos) -> "dict | None":
    r = topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS)
    if not r and isinstance(datos, dict) and _elementos(datos.get("detalle")) > MAX_ELEMENTOS_DETALLE:
        r = topes._err("El campo «detalle» trae demasiados elementos.")   # revisión del PR #57
    if r or not isinstance(datos, dict) or "movimientos" not in datos:
        return r
    movs = datos["movimientos"]
    if movs is None:
        return None
    if not isinstance(movs, list) or not all(isinstance(m, dict) for m in movs):
        return topes._err("El campo «movimientos» debe ser una lista de movimientos.")
    if len(movs) > MAX_MOVIMIENTOS:
        return topes._err(f"El campo «movimientos» pasa de {MAX_MOVIMIENTOS} equipos.")
    for m in movs:
        r = topes.revisar(m, _TOPES, _SOLO_TEXTO, _IDS | {"detalle"})
        if r:
            return r
    return None


def _con_topes(fn):
    def envuelta(datos, ctx, ahora):
        return _revisar(datos) or fn(datos, ctx, ahora)
    envuelta.__name__ = fn.__name__
    return envuelta


# --- Lecturas ------------------------------------------------------------------------------------------------------

@accion("GET_VENTILADORES")
@_con_topes
def get_ventiladores(datos, ctx, ahora):
    return equipos.obtener_ventiladores()


@accion("GET_MOVIMIENTOS_VM")
@_con_topes
def get_movimientos_vm(datos, ctx, ahora):
    return equipos.obtener_movimientos_vm(js.o(datos.get("idVm"), ""), js.o(datos.get("limite"), 40))


@accion("GET_FALLAS_VM")
@_con_topes
def get_fallas_vm(datos, ctx, ahora):
    return equipos.obtener_fallas_vm(js.o(datos.get("idVm"), ""), js.o(datos.get("limite"), 30))


@accion("GET_GRILLA_EQUIPOS")
@_con_topes
def get_grilla_equipos(datos, ctx, ahora):
    return equipos.obtener_grilla_equipos(ahora=ahora)


@accion("GET_HISTORIAL_EQUIPO")
@_con_topes
def get_historial_equipo(datos, ctx, ahora):
    return equipos.obtener_historial_equipo(js.o(datos.get("idVm"), ""), js.o(datos.get("limite"), 40))


@accion("GET_STOCK")
@_con_topes
def get_stock(datos, ctx, ahora):
    return equipos.obtener_stock_equipos()


@accion("GET_MOVS_STOCK")
@_con_topes
def get_movs_stock(datos, ctx, ahora):
    return equipos.obtener_movimientos_stock(js.o(datos.get("id"), ""), js.o(datos.get("limite"), 20))


# --- Escrituras ----------------------------------------------------------------------------------------------------

@accion("GUARDAR_VENTILADOR", auditada=True)
@_con_topes
def guardar_ventilador(datos, ctx, ahora):
    return equipos.guardar_ventilador(datos, ctx, ahora=ahora)


@accion("MOVER_VENTILADOR", auditada=True)
@_con_topes
def mover_ventilador(datos, ctx, ahora):
    return equipos.mover_ventilador(datos, ctx, ahora=ahora)


@accion("MOVER_VENTILADORES_LOTE", auditada=True)
@_con_topes
def mover_ventiladores_lote(datos, ctx, ahora):
    return equipos.mover_ventiladores_lote(datos, ctx, ahora=ahora)


@accion("BAJA_VENTILADOR", auditada=True)
@_con_topes
def baja_ventilador(datos, ctx, ahora):
    return equipos.baja_ventilador(datos, ctx, ahora=ahora)


@accion("REGISTRAR_FALLA_VM", auditada=True)
@_con_topes
def registrar_falla_vm(datos, ctx, ahora):
    return equipos.registrar_falla_vm(datos, ctx, ahora=ahora, carpeta_fotos=settings.RCE_FALLAS_FOTOS_DIR,
                                      foto_max=topes.FOTO_MAX_BYTES)


@accion("EQUIPO_EN_USO", auditada=True)
@_con_topes
def equipo_en_uso(datos, ctx, ahora):
    return equipos.equipo_en_uso(datos, ctx, ahora=ahora)


@accion("EQUIPO_FILTRO_FECHA", auditada=True)
@_con_topes
def equipo_filtro_fecha(datos, ctx, ahora):
    return equipos.equipo_filtro_fecha(datos, ctx, ahora=ahora)


@accion("EQUIPO_CHECK", auditada=True)
@_con_topes
def equipo_check(datos, ctx, ahora):
    return equipos.equipo_check(datos, ctx, ahora=ahora)


@accion("GUARDAR_STOCK", auditada=True)
@_con_topes
def guardar_stock(datos, ctx, ahora):
    return equipos.guardar_stock_equipo(datos, ctx, ahora=ahora)


@accion("AJUSTAR_STOCK", auditada=True)
@_con_topes
def ajustar_stock(datos, ctx, ahora):
    return equipos.ajustar_stock_equipo(datos, ctx, ahora=ahora)


@accion("ASIGNAR_STOCK", auditada=True)
@_con_topes
def asignar_stock(datos, ctx, ahora):
    return equipos.asignar_stock_a_cama(datos, ctx, ahora=ahora)
