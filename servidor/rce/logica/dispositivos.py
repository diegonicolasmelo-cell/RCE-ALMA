"""Relojes de los dispositivos de una cama (HME, HEPA, sonda): porte de `estadoDispositivos`, `_ventNombreDeCama`,
`_hepaFijoEquipo` y `_sumarDiasISO` (v2/svc_eventos.gs, commit de Diego 499358a).

`_ventNombreDeCama` de Diego memoriza VENTILADORES en una variable de módulo que en Apps Script muere con la
petición; aquí el mapa se arma por llamada a `ventiladores_por_cama()` y quien recorre la unidad lo reutiliza."""
from datetime import date, timedelta

from . import config, equipos, js
from .camas import leer_todos, s, stat_iso

EVENTO_DISPS = (
    {"k": "hme", "campo": "DISP_HME_FECHA", "nombre": "HME", "icono": "🌫️", "confKey": "FREC_HME_DIAS", "frecDef": 2},
    {"k": "hepa", "campo": "DISP_HEPA_FECHA", "nombre": "HEPA", "icono": "🛡️", "confKey": "FREC_HEPA_DIAS", "frecDef": 3},
    {"k": "sonda", "campo": "DISP_TC_FECHA", "nombre": "Sonda de aspiración", "icono": "➿", "confKey": "FREC_SONDA_DIAS",
     "frecDef": 3},
)


def fecha_js(texto) -> "date | None":
    """`new Date('yyyy-MM-dd')` de JS (medianoche UTC): la fecha, o None donde JS da Invalid Date."""
    t = js.texto(texto)
    if len(t) != 10:
        return None
    try:
        return date.fromisoformat(t)
    except ValueError:
        return None


def dias_js(hasta, desde):
    """Math.round((new Date(hasta) - new Date(desde)) / 864e5): días enteros, o None (NaN) si alguna no es fecha."""
    a, b = fecha_js(hasta), fecha_js(desde)
    return None if a is None or b is None else (a - b).days


def sumar_dias_iso(iso, n) -> str:
    """_sumarDiasISO: fecha ISO + n días (al mediodía UTC, sin corrimientos de zona)."""
    d = fecha_js(js.texto(iso)[:10])
    if d is None:
        raise ValueError("Invalid time value")   # toISOString() de una fecha inválida lanza RangeError
    return (d + timedelta(days=js.entero(n) or 0)).isoformat()


def ventiladores_por_cama() -> dict:
    """{id_cama: nombre} del VM invasivo (ACTIVO, en CAMA) de cada cama."""
    salida = {}
    try:
        for x in leer_todos("VENTILADORES"):
            if not config.es_verdadero(x.get("ACTIVO")) or x.get("UBIC_TIPO") != "CAMA" or not js.verdad(x.get("UBIC_DETALLE")):
                continue
            if not equipos.vm_es_de_cama(equipos.vm_categoria(x)):
                continue
            salida[js.texto(x["UBIC_DETALLE"])] = s(x.get("NOMBRE"))
    except Exception:  # noqa: BLE001 — sin inventario legible: «sin equipo», como Diego
        return {}
    return salida


def vent_nombre_de_cama(id_cama, por_cama: "dict | None" = None) -> str:
    por_cama = ventiladores_por_cama() if por_cama is None else por_cama
    return por_cama.get(js.texto(id_cama), "")


def hepa_fijo_equipo(nombre) -> bool:
    n = js.recortar(s(nombre)).upper()
    if not n:
        return False
    prefijos = [js.recortar(p).upper() for p in js.texto(config.valor("HEPA_FIJO_EQUIPOS", "PB,Avea")).split(",")]
    return any(n.startswith(p) for p in prefijos if p)


def estado_dispositivos(cama: dict, fecha_ref, por_cama: "dict | None" = None) -> list:
    """estadoDispositivos(cama, fechaRef): el reloj de HME, HEPA y sonda de una cama respecto de `fecha_ref`."""
    ref = js.texto(fecha_ref)[:10]
    en_vm = js.texto(cama.get("SOPORTE")) == "VM"
    va = s(cama.get("VIA_AEREA"))
    humid = bool(stat_iso(cama.get("DISP_HUMID_FECHA")))
    modo_hme = js.texto(cama.get("MODO")) == "HME"
    vent = vent_nombre_de_cama(cama.get("ID_CAMA"), por_cama) if en_vm else ""
    hepa_fija = bool(vent) and hepa_fijo_equipo(vent)
    salida = []
    for d in EVENTO_DISPS:
        fecha = stat_iso(cama.get(d["campo"]))
        frec = js.entero(config.valor(d["confKey"], str(d["frecDef"]))) or d["frecDef"]
        dias = dias_js(ref, fecha) if fecha else "nulo"   # "nulo" = null de JS; None = NaN
        fija = False
        if d["k"] == "hepa":
            aplica = en_vm and bool(vent) and bool(fecha)
            fija = aplica and hepa_fija
        elif d["k"] == "hme":
            aplica = ((en_vm and not humid) or modo_hme) and bool(fecha)
        else:
            aplica = va in ("TOT", "TQT") and bool(fecha)
        cicla = aplica and not fija
        hay = dias != "nulo" and dias is not None
        salida.append({
            "k": d["k"], "nombre": d["nombre"], "icono": d["icono"], "fecha": fecha, "frec": frec,
            "dias": None if dias == "nulo" else dias,
            "fechaCambio": sumar_dias_iso(fecha, frec) if fecha and not fija else "",
            "aplica": aplica, "fija": fija,
            "cambiaEstaNoche": cicla and hay and dias == frec - 1,
            "vence": cicla and hay and dias >= frec,
            "venceManana": cicla and hay and dias == frec - 2,
        })
    return salida
