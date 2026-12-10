"""Equipos de la unidad: ventiladores, sus movimientos, filtros de la cama y el check de la ronda.

Porte de `v2/svc_equipos.gs` (`_vmCategoria`, `_vmUbicLabel`, `guardarVentilador`, `moverVentiladoresLote`,
`equipoFiltroFecha`, `equipoCheck`) y de `_eqClave` de svc_kaptus.gs (la clave que reconoce un equipo aunque cada
sistema lo escriba distinto). Commit de Diego 499358a. Mismas convenciones que `camas.py` (ok/err, candado
reentrante, `ahora` inyectado, ids de `rce.logica.ids`)."""
import re
import unicodedata

from . import config, fechas, ids, js, repo
from .camas import (VALIDACION, completa, con_candado, err, leer_todos, ok, s, stat_iso)

TIPOS_UBICACION = ("CAMA", "BODEGA", "PRESTAMO", "PASILLO", "EQUIPOS")
_EQ_FILTROS = (
    {"k": "tc", "ke": "sonda", "campo": "DISP_TC_FECHA", "nombre": "Trachcare"},
    {"k": "hepa", "ke": "hepa", "campo": "DISP_HEPA_FECHA", "nombre": "HEPA"},
    {"k": "hme", "ke": "hme", "campo": "DISP_HME_FECHA", "nombre": "HME"},
)


def vm_categoria(x: dict) -> str:
    """_vmCategoria: la CATEGORIA guardada o, si está vacía, la que se deduce del modelo/nombre/marca/obs."""
    guardada = js.recortar(s(x.get("CATEGORIA"))).upper()
    if guardada:
        return guardada
    t = " ".join(s(x.get(k)) for k in ("MODELO", "NOMBRE", "MARCA", "OBS")).upper()
    if re.search(r"AIRVO|CNAF|OPTIFLOW", t):
        return "CNAF"
    if re.search(r"V60|CARINA|BIPAP|VNI", t):
        return "VNI"
    if re.search(r"MR ?850|AEROGEN|CAPN[OÓ]GRAFO|NIHON|DR[AÄ]GER VISTA|HUMIDIFICAD", t):
        return "APOYO"
    return "VM"


def vm_es_de_cama(cat) -> bool:
    """_vmEsDeCama: solo el VM invasivo ocupa el casillero de la cama."""
    return js.texto(cat) == "VM"


def vm_ubic_label(tipo, detalle) -> str:
    """_vmUbicLabel: etiqueta legible de una ubicación (historial de movimientos)."""
    if tipo == "CAMA":
        return "Cama " + js.texto(detalle)
    if tipo == "PRESTAMO":
        return "Préstamo: " + js.texto(js.o(detalle, "¿unidad?"))
    if tipo == "PASILLO":
        return "Pasillo"
    if tipo == "EQUIPOS":
        return "Equipos médicos"
    return "Bodega"


def eq_clave(nombre) -> str:
    """_eqClave (svc_kaptus.gs:957), la única copia: también la usan kaptus_lote (`_kaptusAplicarEquipos`) y
    kaptus_acciones. «Meckis 12» = «Mek 12» · «PB 840 1» = «PB 1» · «V60 Nº1» = «V60 1» · «Servo-u» = «Servo U»."""
    t = unicodedata.normalize("NFD", s(nombre).lower())
    t = re.sub("[\u0300-\u036f]", "", t)
    t = re.sub(r"n\.?\s*[ºo°]\.?\s*", " ", t)
    t = re.sub(r"[-_]", " ", t)
    t = js.recortar(re.sub(r"\s+", " ", t))

    def n(x):
        return js.numero(int(x))  # el número como lo escribe JS (1e+22 pasado 2^53)

    m = re.fullmatch(r"(meckis|mekics|mekic|mek)\s*([0-9]+)", t)
    if m:
        return "mek" + n(m.group(2))
    if re.fullmatch(r"pb\s*980(\s*[0-9]+)?", t):
        return "pb980"
    m = re.fullmatch(r"pb\s*840\s*([0-9]+)", t) or re.fullmatch(r"pb\s*([0-9]+)", t)
    if m:
        return "pb" + n(m.group(1))
    m = re.fullmatch(r"airvo\s*2?\s+([0-9]+)", t) or re.fullmatch(r"airvo2\s*([0-9]+)", t)
    if m:
        return "airvo" + n(m.group(1))
    if re.fullmatch(r"servo\s*u", t):
        return "servou"
    m = re.fullmatch(r"([a-z]+)\s*([0-9]+)", re.sub(r"\s+(?=[0-9])", " ", t, count=1))
    if m:
        return m.group(1) + n(m.group(2))
    return re.sub(r"\s+", "", t)


def guardar_ventilador(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """guardarVentilador(d, ctx): alta o edición de metadatos (la ubicación se mueve por otra vía)."""
    def hacer():
        if not js.verdad(d.get("nombre")):
            return err("El ventilador necesita un nombre/código.", VALIDACION)
        es_nuevo = not js.verdad(d.get("id"))
        id_vm = d["id"] if not es_nuevo else ids.nuevo_uid("VM", ahora)
        encontrado = None if es_nuevo else repo.buscar("VENTILADORES", "ID_VM", id_vm)
        previo = completa("VENTILADORES", encontrado) if encontrado else None
        if not es_nuevo and not previo:
            return err("Ventilador no encontrado: " + js.texto(id_vm), VALIDACION)
        p = previo or {}
        ubic_tipo = js.o(d.get("ubicTipo"), p.get("UBIC_TIPO"), "BODEGA")
        hoy = fechas.hoy(ahora)
        fila = {
            "ID_VM": id_vm, "NOMBRE": d["nombre"],
            "MARCA": js.o(d.get("marca"), ""), "MODELO": js.o(d.get("modelo"), ""),
            "NUM_SERIE": js.o(d.get("serie"), ""), "NUM_INVENTARIO": js.o(d.get("inventario"), ""),
            "ANIO_ADQ": js.o(d.get("anio"), ""),
            "UBIC_TIPO": ubic_tipo,
            "UBIC_DETALLE": s(d["ubicDetalle"]) if "ubicDetalle" in d else s(p.get("UBIC_DETALLE")),
            "FECHA_UBICACION": (js.o(stat_iso(d.get("fecha")), hoy) if es_nuevo
                                else (p["FECHA_UBICACION"] if previo else hoy)),
            "ESTADO": js.o(d.get("estado"), p.get("ESTADO"), "Operativo"),
            "ACTIVO": True, "OBS": d["obs"] if "obs" in d else js.o(p.get("OBS"), ""),
            "FECHA_MANT": js.o(stat_iso(d["fechaMant"]), "") if "fechaMant" in d else s(p.get("FECHA_MANT")),
            "FECHA_MANT_PROX": (js.o(stat_iso(d["fechaMantProx"]), "") if "fechaMantProx" in d
                                else s(p.get("FECHA_MANT_PROX"))),
            "TIMESTAMP": fechas.ahora_ts(ahora),
        }
        fila["CATEGORIA"] = js.recortar(s(d.get("categoria"))).upper() or vm_categoria({**p, **fila})
        repo.upsert("VENTILADORES", "ID_VM", fila)
        if es_nuevo:
            repo.insertar("MOVIMIENTOS_VM", {
                "ID_MOV": ids.nuevo_uid("MOV", ahora), "ID_VM": id_vm, "TIMESTAMP": fechas.ahora_ts(ahora),
                "FECHA": fila["FECHA_UBICACION"], "DESDE": "ALTA EN INVENTARIO",
                "HACIA": vm_ubic_label(fila["UBIC_TIPO"], fila["UBIC_DETALLE"]),
                "MOTIVO": js.o(d.get("motivo"), "Ingreso al inventario"),
                "FIRMA": js.o((ctx or {}).get("firma"), ""), "AUTOR_EMAIL": js.o((ctx or {}).get("email"), ""),
            })
        return ok({"id": id_vm, "accion": "alta" if es_nuevo else "editar", "entidad": "VENTILADORES"})

    return con_candado("guardarVentilador", hacer)


def mover_ventiladores_lote(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """moverVentiladoresLote(d, ctx): TODO O NADA. Valida el lote completo contra el estado final y luego mueve,
    dejando una fila en MOVIMIENTOS_VM por equipo. Una cama admite un solo VM invasivo."""
    ctx = ctx or {}

    def hacer():
        movs = js.o((d or {}).get("movimientos"), [])
        if not movs:
            return err("No hay movimientos que aplicar.", VALIDACION)
        equipos = leer_todos("VENTILADORES")
        por_id = {js.texto(x["ID_VM"]): x for x in equipos}
        problemas, vistos, normal = [], set(), []
        hoy = fechas.hoy(ahora)
        for i, m in enumerate(movs):
            n = i + 1
            vmx = por_id.get(js.texto(m.get("idVm")))
            nom = js.texto(js.o(vmx and vmx["NOMBRE"], f"movimiento {n}"))
            if not vmx:
                problemas.append(f"Movimiento {n}: ventilador no encontrado.")
                continue
            if not config.es_verdadero(vmx["ACTIVO"]):
                problemas.append(nom + ": está dado de baja.")
                continue
            if js.texto(m.get("idVm")) in vistos:
                problemas.append(nom + ": aparece dos veces en la lista.")
                continue
            vistos.add(js.texto(m.get("idVm")))
            tipo = m.get("tipo")
            if tipo not in TIPOS_UBICACION:
                problemas.append(nom + ": destino inválido.")
                continue
            if tipo == "CAMA" and not js.verdad(m.get("detalle")):
                problemas.append(nom + ": falta el número de cama.")
                continue
            if tipo == "PRESTAMO" and not js.verdad(m.get("detalle")):
                problemas.append(nom + ": falta la unidad del préstamo.")
                continue
            normal.append({
                "idVm": js.texto(m.get("idVm")), "vmx": vmx, "tipo": tipo,
                "detalle": js.texto(m["detalle"]) if tipo in ("CAMA", "PRESTAMO") else "",
                "motivo": js.o(m.get("motivo"), ""), "fecha": js.o(stat_iso(m.get("fecha")), hoy),
                "estado": js.o(m.get("estado"), ""), "tieneEnUso": "enUso" in m, "enUso": m.get("enUso"),
            })
        if not problemas:
            cama_final = {}
            for x in equipos:
                if (not config.es_verdadero(x["ACTIVO"]) or x["UBIC_TIPO"] != "CAMA"
                        or not vm_es_de_cama(vm_categoria(x)) or js.texto(x["ID_VM"]) in vistos):
                    continue
                cama_final[js.texto(x["UBIC_DETALLE"])] = js.o(x["NOMBRE"], x["ID_VM"])
            for m in normal:
                if m["tipo"] != "CAMA" or not vm_es_de_cama(vm_categoria(m["vmx"])):
                    continue
                ya = cama_final.get(m["detalle"])
                if js.verdad(ya):
                    problemas.append(f"La cama {m['detalle']} quedaría con dos ventiladores: {js.texto(ya)} y "
                                     f"{js.texto(js.o(m['vmx']['NOMBRE'], m['idVm']))}.")
                else:
                    cama_final[m["detalle"]] = js.o(m["vmx"]["NOMBRE"], m["idVm"])
        if problemas:
            return err("No se aplicó ningún movimiento:\n· " + "\n· ".join(problemas), VALIDACION)

        resumen = []
        for m in normal:
            desde = vm_ubic_label(m["vmx"]["UBIC_TIPO"], m["vmx"]["UBIC_DETALLE"])
            hacia = vm_ubic_label(m["tipo"], m["detalle"])
            cambios = {"UBIC_TIPO": m["tipo"], "UBIC_DETALLE": m["detalle"], "FECHA_UBICACION": m["fecha"],
                       "ESTADO": js.o(m["estado"], m["vmx"]["ESTADO"], "Operativo"), "TIMESTAMP": fechas.ahora_ts(ahora)}
            if m["tipo"] != "CAMA":
                cambios["EN_USO"] = False
            elif m["tieneEnUso"]:
                cambios["EN_USO"] = config.es_verdadero(m["enUso"])
            repo.actualizar("VENTILADORES", "ID_VM", m["idVm"], cambios)
            repo.insertar("MOVIMIENTOS_VM", {
                "ID_MOV": ids.nuevo_uid("MOV", ahora), "ID_VM": m["idVm"], "TIMESTAMP": fechas.ahora_ts(ahora),
                "FECHA": m["fecha"], "DESDE": desde, "HACIA": hacia, "MOTIVO": m["motivo"],
                "FIRMA": js.o(ctx.get("firma"), ""), "AUTOR_EMAIL": js.o(ctx.get("email"), ""),
            })
            resumen.append(f"{js.texto(js.o(m['vmx']['NOMBRE'], m['idVm']))}: {desde} → {hacia}")
        return ok({"entidad": "VENTILADORES", "accion": f"mover {len(normal)} equipos", "total": len(normal),
                   "detalle": resumen})

    return con_candado("moverVentiladoresLote", hacer)


def _eq_disp_edit(cama: dict) -> dict:
    try:
        j = js.parse(js.o(s(cama.get("DISP_EDIT_JSON")), "{}"))
        return j if isinstance(j, dict) else {}
    except (ValueError, TypeError):
        return {}


def equipo_filtro_fecha(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """equipoFiltroFecha(d, ctx): fecha de un filtro (HME/HEPA/Trachcare) de la cama, con su sello en DISP_EDIT_JSON."""
    ctx = ctx or {}

    def hacer():
        f = next((x for x in _EQ_FILTROS if x["k"] == s(d.get("k"))), None)
        if not f:
            return err("Filtro desconocido.", VALIDACION)
        id_cama = s(d.get("idCama"))
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if not cama:
            return err("Cama no encontrada.", VALIDACION)
        if not config.es_verdadero(cama.get("OCUPADA")):
            return err(f"La cama {id_cama} no tiene paciente: los filtros se registran con el episodio.", VALIDACION)
        fecha = s(d.get("fecha"))[:10]
        if fecha and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", fecha):
            return err("Fecha inválida.", VALIDACION)
        edit = _eq_disp_edit(cama)
        edit[f["k"]] = {"ts": fechas.ahora_ts(ahora), "f": s(ctx.get("firma")), "o": js.texto(js.o(d.get("origen"), "grilla"))}
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {"DISP_EDIT_JSON": js.stringify(edit), f["campo"]: fecha})
        return ok({"idCama": id_cama, "entidad": "CAMAS_ESTADO", "k": f["k"], "fecha": fecha, "edit": edit[f["k"]],
                   "accion": f"{f['nombre']} cama {id_cama}: {fecha or 'sin fecha'}"})

    return con_candado("equipoFiltroFecha", hacer)


def equipo_check(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """equipoCheck(d, ctx): «cama revisada» en el turno de AHORA (solo agregar: marcar 'ok', desmarcar 'anulado')."""
    ctx = ctx or {}

    def hacer():
        id_cama = s(d.get("idCama"))
        if not id_cama:
            return err("Falta la cama.", VALIDACION)
        n = js.entero(config.valor("NUM_CAMAS", "18")) or 18
        num = js.entero(id_cama)
        if num is None or not (1 <= num <= n):
            return err("Cama fuera de rango.", VALIDACION)
        marcar = True if d.get("marcar") is None else config.es_verdadero(d.get("marcar"))
        hora = fechas.hora(ahora)
        t = fechas.turno_logico(fechas.hoy(ahora), hora)
        try:
            detalle = js.stringify(js.o(d.get("detalle"), {}))
        except (TypeError, ValueError):
            detalle = "{}"
        fila = {
            "ID_CHECK": ids.nuevo_uid("CHK", ahora), "TURNO_KEY": t["TURNO_KEY"], "FECHA": t["FECHA"],
            "TURNO": t["TURNO"], "ID_CAMA": id_cama, "HORA": hora, "FIRMA": s(ctx.get("firma")),
            "AUTOR_EMAIL": s(ctx.get("email")), "ESTADO": "ok" if marcar else "anulado", "DETALLE_JSON": detalle,
            "TIMESTAMP": fechas.ahora_ts(ahora),
        }
        repo.insertar("CHECK_EQUIPOS", fila)
        return ok({"idCama": id_cama, "entidad": "CHECK_EQUIPOS", "id": fila["ID_CHECK"], "turnoKey": t["TURNO_KEY"],
                   "check": {"hora": hora, "firma": fila["FIRMA"]} if marcar else None,
                   "accion": ("revisada" if marcar else "check anulado") + " cama " + id_cama})

    return con_candado("equipoCheck", hacer)
