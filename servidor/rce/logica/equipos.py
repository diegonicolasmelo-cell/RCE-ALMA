"""Equipos de la unidad: ventiladores, sus movimientos, filtros de la cama y el check de la ronda.

Porte de `v2/svc_equipos.gs` (`_vmCategoria`, `_vmUbicLabel`, `guardarVentilador`, `moverVentiladoresLote`,
`equipoFiltroFecha`, `equipoCheck`) y de `_eqClave` de svc_kaptus.gs (la clave que reconoce un equipo aunque cada
sistema lo escriba distinto). Commit de Diego 499358a. Mismas convenciones que `camas.py` (ok/err, candado
reentrante, `ahora` inyectado, ids de `rce.logica.ids`).

Familia 2g de la pantalla (etapa 4): se suman las lecturas (`obtenerVentiladores`, `obtenerMovimientosVM`,
`obtenerFallasVM`, `obtenerGrillaEquipos`, `obtenerHistorialEquipo`, `obtenerStockEquipos`, `obtenerMovimientosStock`)
y el resto de las escrituras (`moverVentilador`, `bajaVentilador`, `registrarFallaVM`, `equipoEnUso`,
`guardarStockEquipo`, `ajustarStockEquipo`, `asignarStockACama`). Endurecimientos respecto de Diego (listados en
servidor/LEEME.md, «Familia 2g»): un equipo o un tipo de stock dado de baja no se edita, ni se mueve de vuelta, ni se
le registra una falla (no se revive en silencio); `repo.actualizar` que no encuentra la fila revierte todo
(`_exigir`); asignar stock exige una cama que existe y tiene paciente (bajo el candado); la foto de una falla va al
disco del servidor (no a Drive), revisada (tipo, tamaño y bytes) y nunca servida desde aquí."""
import base64
import binascii
import math
import os
import logging
import re
import stat
import unicodedata
from pathlib import Path

from . import config, dispositivos, fechas, ids, indivisible, js, repo
from .camas import (VALIDACION, completa, con_candado, err, leer_donde, leer_todos, ok, pid_coincide, s, stat_iso)

registro_log = logging.getLogger(__name__)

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


def clave_es(texto: str):
    """Aproxima `a.localeCompare(b, 'es', {numeric: true})` (ICU): signos < números (por valor) < letras (sin
    acentos ni mayúsculas); empates por acentos y luego minúsculas primero."""
    texto = js.texto(texto)
    primaria = []
    for parte in re.findall(r"[0-9]+|[^0-9]", texto):
        if parte.isdigit():
            primaria.append((1, int(parte), ""))
        else:
            base = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFD", parte)).lower() or parte
            primaria.append((2 if base.isalpha() else 0, 0, base))
    return (primaria, unicodedata.normalize("NFD", texto).lower(), texto.swapcase())


def clave_locale(texto) -> tuple:
    """Aproxima `localeCompare` (ICU, sin `numeric`): signos < dígitos < letras (sin acentos ni mayúsculas)."""
    t = js.texto(texto)
    primaria = []
    for ch in t:
        base = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFD", ch)).lower() or ch
        primaria.append((2 if base.isalpha() else 1 if base.isdigit() else 0, base))
    return (primaria, unicodedata.normalize("NFD", t).lower(), t.swapcase())


MAX_UNIDADES = 10000   # tope de CANTIDAD y de un delta de stock (revisión del PR #57)
_MSG_MAX_UNIDADES = f"La cantidad no puede pasar de {MAX_UNIDADES}."


def _cama_existe(id_cama: str) -> bool:
    """La cama (ya recortada) es una fila de CAMAS_ESTADO: «3 Juan» o «77» no lo son (revisión del PR #57)."""
    return bool(id_cama) and repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama) is not None


class EscrituraFallida(RuntimeError):
    """Un `repo.actualizar` no encontró su fila: `con_candado` revierte todo en vez de dejar la escritura a medias."""


def _exigir(hecho: bool, que: str) -> None:
    if not hecho:
        raise EscrituraFallida(que)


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
        if previo and not config.es_verdadero(previo.get("ACTIVO")):   # Diego lo reactivaba en silencio (ACTIVO: true)
            return err("El ventilador está dado de baja.", VALIDACION)
        p = previo or {}
        # Revisión del PR #57: en EDICIÓN la ubicación no se toca (Diego aplicaba ubicTipo/ubicDetalle sin chequeo de
        # un VM por cama ni fila en MOVIMIENTOS_VM); mover es MOVER_VENTILADOR(ES_LOTE). En el alta sí se usa.
        if previo:
            ubic_tipo, ubic_detalle = p.get("UBIC_TIPO"), s(p.get("UBIC_DETALLE"))
        else:
            ubic_tipo = js.o(d.get("ubicTipo"), "BODEGA")
            ubic_detalle = js.recortar(s(d.get("ubicDetalle")))
        hoy = fechas.hoy(ahora)
        fila = {
            "ID_VM": id_vm, "NOMBRE": d["nombre"],
            "MARCA": js.o(d.get("marca"), ""), "MODELO": js.o(d.get("modelo"), ""),
            "NUM_SERIE": js.o(d.get("serie"), ""), "NUM_INVENTARIO": js.o(d.get("inventario"), ""),
            "ANIO_ADQ": js.o(d.get("anio"), ""),
            "UBIC_TIPO": ubic_tipo,
            "UBIC_DETALLE": ubic_detalle,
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
        if previo:   # upsert reescribe la fila entera: Diego borraba «VM en uso» al editar los metadatos (2g)
            fila["EN_USO"] = previo.get("EN_USO", "")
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
            det = js.recortar(js.texto(m["detalle"])) if tipo in ("CAMA", "PRESTAMO") else ""
            if tipo == "CAMA" and not _cama_existe(det):
                problemas.append(f"{nom}: la cama {det} no existe.")
                continue
            normal.append({
                "idVm": js.texto(m.get("idVm")), "vmx": vmx, "tipo": tipo,
                "detalle": det,
                "motivo": js.o(m.get("motivo"), ""), "fecha": js.o(stat_iso(m.get("fecha")), hoy),
                "estado": js.o(m.get("estado"), ""), "tieneEnUso": "enUso" in m, "enUso": m.get("enUso"),
            })
        if not problemas:
            cama_final = {}
            for x in equipos:
                if (not config.es_verdadero(x["ACTIVO"]) or x["UBIC_TIPO"] != "CAMA"
                        or not vm_es_de_cama(vm_categoria(x)) or js.texto(x["ID_VM"]) in vistos):
                    continue
                cama_final[js.recortar(js.texto(x["UBIC_DETALLE"]))] = js.o(x["NOMBRE"], x["ID_VM"])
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
            _exigir(repo.actualizar("VENTILADORES", "ID_VM", m["idVm"], cambios), "el ventilador " + m["idVm"])
            repo.insertar("MOVIMIENTOS_VM", {
                "ID_MOV": ids.nuevo_uid("MOV", ahora), "ID_VM": m["idVm"], "TIMESTAMP": fechas.ahora_ts(ahora),
                "FECHA": m["fecha"], "DESDE": desde, "HACIA": hacia, "MOTIVO": m["motivo"],
                "FIRMA": js.o(ctx.get("firma"), ""), "AUTOR_EMAIL": js.o(ctx.get("email"), ""),
            })
            resumen.append(f"{js.texto(js.o(m['vmx']['NOMBRE'], m['idVm']))}: {desde} → {hacia}")
        return ok({"entidad": "VENTILADORES", "accion": f"mover {len(normal)} equipos", "total": len(normal),
                   "detalle": resumen})

    return con_candado("moverVentiladoresLote", hacer)


def paciente_distinto(d: dict, cama: dict) -> bool:
    """Regla de la casa: el paciente sale de la cama leída bajo el candado. Si el cliente manda `patientId` (la
    pantalla de Diego no lo manda en estas acciones) y no es el de la cama, la cama cambió de paciente."""
    pid = d.get("patientId")
    return js.verdad(pid) and not pid_coincide(pid, cama, cama.get("ID_CAMA"))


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
        if paciente_distinto(d, cama):
            return err(f"La cama {id_cama} tiene otro paciente: recarga la lista.", VALIDACION)
        fecha = s(d.get("fecha"))[:10]
        if fecha and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", fecha):
            return err("Fecha inválida.", VALIDACION)
        edit = _eq_disp_edit(cama)
        edit[f["k"]] = {"ts": fechas.ahora_ts(ahora), "f": s(ctx.get("firma")), "o": js.texto(js.o(d.get("origen"), "grilla"))}
        _exigir(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama,
                                {"DISP_EDIT_JSON": js.stringify(edit), f["campo"]: fecha}), "la cama " + id_cama)
        return ok({"idCama": id_cama, "entidad": "CAMAS_ESTADO", "k": f["k"], "fecha": fecha, "edit": edit[f["k"]],
                   "accion": f"{f['nombre']} cama {id_cama}: {fecha or 'sin fecha'}"})

    return con_candado("equipoFiltroFecha", hacer)


def equipo_check(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """equipoCheck(d, ctx): «cama revisada» en el turno de AHORA (solo agregar: marcar 'ok', desmarcar 'anulado')."""
    ctx = ctx or {}

    def hacer():
        id_cama = js.recortar(s(d.get("idCama")))
        if not id_cama:
            return err("Falta la cama.", VALIDACION)
        n = js.entero(config.valor("NUM_CAMAS", "18")) or 18
        num = js.entero(id_cama)
        if num is None or not (1 <= num <= n):
            return err("Cama fuera de rango.", VALIDACION)
        if not _cama_existe(id_cama):   # «3 Juan» pasaba como cama 3 y se guardaba tal cual (revisión del PR #57)
            return err("Cama no encontrada.", VALIDACION)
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


# ---------------------------------------------------------------------------
# Familia 2g: lecturas
# ---------------------------------------------------------------------------

_NUMERO_JS = re.compile(r"[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)", re.ASCII)


def _numero(x) -> float:
    """Number(x) de JS para lo que pasa los topes (texto o número)."""
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, (int, float)):
        return float(x)
    t = js.recortar(js.texto(x))
    if t == "":
        return 0.0
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", t):
        return float(int(t[2:], 16))
    if _NUMERO_JS.fullmatch(t):
        return float(t.replace("Infinity", "inf"))
    return math.nan


def _fin_slice(x) -> int:
    """El `fin` de `arr.slice(0, x)` (ToIntegerOrInfinity); Python corta igual con un fin negativo."""
    n = _numero(x)
    if math.isnan(n):
        return 0
    if math.isinf(n):
        return 10 ** 9 if n > 0 else -(10 ** 9)
    return int(n)


def _parse_int(x, defecto: int) -> int:
    """`parseInt(x, 10) || defecto`."""
    n = js.entero(x)
    return n if n else defecto


def _ts_desc(filas: list, campo="TIMESTAMP") -> list:
    """`sort((a, b) => String(b.TS).localeCompare(String(a.TS)))`: con marcas de hora ISO, el orden de textos;
    estable (como el sort de JS), así los empates quedan en el orden de la hoja."""
    return sorted(filas, key=lambda r: js.texto(r.get(campo, "")), reverse=True)


def obtener_ventiladores() -> dict:
    """obtenerVentiladores: el inventario entero (también los dados de baja), ordenado por nombre."""
    filas = []
    for x in leer_todos("VENTILADORES"):
        cat = vm_categoria(x)
        filas.append({
            "id": x["ID_VM"], "nombre": x["NOMBRE"], "marca": x["MARCA"], "modelo": x["MODELO"],
            "serie": x["NUM_SERIE"], "inventario": x["NUM_INVENTARIO"], "anio": x["ANIO_ADQ"],
            "ubicTipo": x["UBIC_TIPO"], "ubicDetalle": s(x["UBIC_DETALLE"]),
            "fechaUbicacion": stat_iso(x["FECHA_UBICACION"]),
            "estado": js.o(x["ESTADO"], "Operativo"), "activo": config.es_verdadero(x["ACTIVO"]),
            "obs": js.o(x["OBS"], ""),
            "fechaMant": stat_iso(x["FECHA_MANT"]), "fechaMantProx": stat_iso(x["FECHA_MANT_PROX"]),
            "categoria": cat, "deCama": vm_es_de_cama(cat), "enUso": config.es_verdadero(x["EN_USO"]),
        })
    filas.sort(key=lambda r: clave_es(js.texto(r["nombre"])))
    return ok(filas)


def obtener_movimientos_vm(id_vm, limite) -> dict:
    """obtenerMovimientosVM(idVm, limite): sin idVm, los de todos los equipos."""
    filas = leer_todos("MOVIMIENTOS_VM")
    if js.verdad(id_vm):
        filas = [m for m in filas if js.texto(m["ID_VM"]) == js.texto(id_vm)]
    filas = _ts_desc(filas)
    if js.verdad(limite):
        filas = filas[:_fin_slice(limite)]
    return ok([{"fecha": stat_iso(m["FECHA"]), "desde": m["DESDE"], "hacia": m["HACIA"],
                "motivo": js.o(m["MOTIVO"], ""), "firma": js.o(m["FIRMA"], "")} for m in filas])


def obtener_fallas_vm(id_vm, limite) -> dict:
    """obtenerFallasVM(idVm, limite)."""
    lim = _parse_int(limite, 30)
    filas = _ts_desc(leer_donde("FALLAS_VM", "ID_VM", s(id_vm)))[:lim]
    salida = [{"id": x["ID_FALLA"], "fecha": stat_iso(x["FECHA"]), "desc": s(x["DESCRIPCION"]),
               "foto": s(x["FOTO_URL"]), "firma": s(x["FIRMA"])} for x in filas]
    return ok({"fallas": salida, "total": len(salida)})


def obtener_historial_equipo(id_vm, limite) -> dict:
    """obtenerHistorialEquipo(idVm, limite): movimientos y fallas en una sola línea de tiempo."""
    id_ = s(id_vm)
    if not id_:
        return err("Falta el equipo.", VALIDACION)
    lim = _parse_int(limite, 40)
    items = [{"tipo": "mov", "ts": s(m["TIMESTAMP"]), "fecha": stat_iso(m["FECHA"]), "desde": s(m["DESDE"]),
              "hacia": s(m["HACIA"]), "motivo": s(m["MOTIVO"]), "firma": s(m["FIRMA"])}
             for m in leer_donde("MOVIMIENTOS_VM", "ID_VM", id_)]
    items += [{"tipo": "falla", "ts": s(f["TIMESTAMP"]), "fecha": stat_iso(f["FECHA"]), "desc": s(f["DESCRIPCION"]),
               "foto": s(f["FOTO_URL"]), "firma": s(f["FIRMA"])} for f in leer_donde("FALLAS_VM", "ID_VM", id_)]
    items = sorted(items, key=lambda i: i["ts"], reverse=True)
    return ok({"idVm": id_, "items": items[:lim], "total": len(items)})


def _stk_asig(fila: dict) -> dict:
    """_stkAsig: el reparto por cama ({"4": 1, "7": 2}); tolera basura."""
    crudo = fila.get("ASIGNACION_JSON")
    try:
        o = js.parse(js.o(crudo, "{}")) if isinstance(crudo, str) else js.o(crudo, {})
    except (ValueError, TypeError, RecursionError):
        return {}
    if isinstance(o, dict):
        pares = [(k, o[k]) for k in js.claves(o)]
    elif isinstance(o, list):
        pares = [(str(i), v) for i, v in enumerate(o)]
    elif isinstance(o, str):
        pares = [(str(i), ch) for i, ch in enumerate(o)]
    else:
        pares = []
    limpio = {}
    for k, v in pares:
        n = js.entero(v) or 0
        if n > 0:
            limpio[k] = n
    return limpio


def _stk_en_uso(asig: dict) -> int:
    return sum(js.entero(v) or 0 for v in asig.values())


def obtener_stock_equipos() -> dict:
    """obtenerStockEquipos: los tipos activos, con su reparto por cama y el último ajuste."""
    filas = []
    for x in leer_todos("STOCK_EQUIPOS"):
        if not config.es_verdadero(x["ACTIVO"]):
            continue
        asig = _stk_asig(x)
        cant = js.entero(x["CANTIDAD"]) or 0
        en_uso = _stk_en_uso(asig)
        filas.append({"id": s(x["ID_STOCK"]), "nombre": s(x["NOMBRE"]), "marca": s(x["MARCA"]),
                      "modelo": s(x["MODELO"]), "categoria": s(x["CATEGORIA"]), "cantidad": cant,
                      "asignacion": asig, "enUso": en_uso, "disponible": max(0, cant - en_uso),
                      "estado": js.texto(js.o(x["ESTADO"], "Operativo")), "obs": s(x["OBS"])})
    filas.sort(key=lambda r: clave_es(r["nombre"]))
    ult = {}
    for m in leer_todos("MOVIMIENTOS_STOCK"):
        k = s(m["ID_STOCK"])
        if k not in ult or js.menor(js.texto(ult[k]["TIMESTAMP"]), js.texto(m["TIMESTAMP"])):
            ult[k] = m
    for f in filas:
        m = ult.get(f["id"])
        f["ultimo"] = ({"fecha": stat_iso(m["FECHA"]), "delta": js.entero(m["DELTA"]) or 0, "motivo": s(m["MOTIVO"]),
                        "firma": s(m["FIRMA"])} if m else None)
    return ok(filas)


def obtener_movimientos_stock(id_stock, limite) -> dict:
    """obtenerMovimientosStock(idStock, limite): a lo más 100."""
    lim = min(_parse_int(limite, 20), 100)
    filas = _ts_desc(leer_donde("MOVIMIENTOS_STOCK", "ID_STOCK", s(id_stock)))[:lim]
    salida = [{"fecha": stat_iso(x["FECHA"]), "delta": js.entero(x["DELTA"]) or 0,
               "final": js.entero(x["CANTIDAD_FINAL"]) or 0, "motivo": s(x["MOTIVO"]), "detalle": s(x["DETALLE"]),
               "firma": s(x["FIRMA"]), "desde": s(x["DESDE"]), "hacia": s(x["HACIA"])} for x in filas]
    return ok({"movs": salida, "total": len(salida)})


def _eq_resumen(x: dict) -> dict:
    return {
        "id": s(x["ID_VM"]), "nombre": s(x["NOMBRE"]), "marca": s(x["MARCA"]), "modelo": s(x["MODELO"]),
        "serie": s(x["NUM_SERIE"]), "categoria": vm_categoria(x), "estado": js.texto(js.o(x["ESTADO"], "Operativo")),
        "enUso": config.es_verdadero(x["EN_USO"]), "obs": s(x["OBS"]), "ubicTipo": s(x["UBIC_TIPO"]),
        "ubicDetalle": s(x["UBIC_DETALLE"]), "fechaUbicacion": stat_iso(x["FECHA_UBICACION"]),
        "fechaMantProx": stat_iso(x["FECHA_MANT_PROX"]),
    }


def _eq_checks_del_turno(turno_key: str) -> dict:
    """_eqChecksDelTurno: el check vigente de cada cama en un turno (la última fila manda)."""
    ult = {}
    for r in leer_donde("CHECK_EQUIPOS", "TURNO_KEY", turno_key):
        k = js.texto(r["ID_CAMA"])
        if k not in ult or js.menor(js.texto(ult[k]["TIMESTAMP"]), js.texto(r["TIMESTAMP"])):
            ult[k] = r
    return {k: {"hora": s(r["HORA"]), "firma": s(r["FIRMA"])} for k, r in ult.items() if js.texto(r["ESTADO"]) == "ok"}


def obtener_grilla_equipos(*, ahora) -> dict:
    """obtenerGrillaEquipos: las N camas con su equipo, filtros y check del turno de AHORA, y la bodega desglosada.
    Sin nombres ni RUT (habla de camas y equipos)."""
    n = js.entero(config.valor("NUM_CAMAS", "18")) or 18
    hora = fechas.hora(ahora)
    t = fechas.turno_logico(fechas.hoy(ahora), hora)
    checks = _eq_checks_del_turno(t["TURNO_KEY"])
    por_id = {js.texto(c["ID_CAMA"]): c for c in leer_todos("CAMAS_ESTADO")}
    vents = [x for x in leer_todos("VENTILADORES") if config.es_verdadero(x["ACTIVO"])]
    en_cama, otros_cama = {}, {}
    for x in vents:
        if x["UBIC_TIPO"] != "CAMA" or not js.verdad(x["UBIC_DETALLE"]):
            continue
        id_ = js.texto(x["UBIC_DETALLE"])
        if vm_es_de_cama(vm_categoria(x)):
            en_cama[id_] = x
        else:
            otros_cama.setdefault(id_, []).append(x)
    por_cama = dispositivos.ventiladores_por_cama()
    camas, revisadas = [], 0
    for i in range(1, n + 1):
        id_ = str(i)
        c = por_id.get(id_) or {"ID_CAMA": id_}
        ocupada = config.es_verdadero(c.get("OCUPADA"))
        en_vm = ocupada and js.texto(c.get("SOPORTE", "")) == "VM"
        vm = _eq_resumen(en_cama[id_]) if id_ in en_cama else None
        edit = _eq_disp_edit(c)
        est = dispositivos.estado_dispositivos(c, t["FECHA"], por_cama) if ocupada else []
        filtros = []
        for f in _EQ_FILTROS:
            e = next((x for x in est if x["k"] == f["ke"]), {})
            filtros.append({"k": f["k"], "nombre": f["nombre"], "fecha": stat_iso(c.get(f["campo"])),
                            "aplica": bool(e.get("aplica")), "fija": bool(e.get("fija")), "vence": bool(e.get("vence")),
                            "estaNoche": bool(e.get("cambiaEstaNoche")), "fechaCambio": js.o(e.get("fechaCambio"), ""),
                            "edit": edit.get(f["k"]) if js.verdad(edit.get(f["k"])) else None})
        alerta = ""
        if en_vm and not vm:
            alerta = "sin_equipo"
        elif vm and vm["enUso"] and not en_vm:
            alerta = "uso_sin_vm"
        elif en_vm and vm and not vm["enUso"]:
            alerta = "vm_sin_uso"
        chk = checks.get(id_)
        if chk:
            revisadas += 1
        camas.append({"cama": id_, "ocupada": ocupada, "enVM": en_vm, "viaAerea": s(c.get("VIA_AEREA")), "vm": vm,
                      "otros": [_eq_resumen(x) for x in otros_cama.get(id_, [])], "filtros": filtros, "check": chk,
                      "alerta": alerta})
    bodega = {"VM": [], "VNI": [], "CNAF": [], "APOYO": [], "stock": []}
    pasillo, equipos_med, prestamo = [], [], []
    for x in vents:
        r = _eq_resumen(x)
        tipo = x["UBIC_TIPO"]
        if tipo == "CAMA":
            continue
        if tipo == "PASILLO":
            pasillo.append(r)
        elif tipo == "EQUIPOS":
            equipos_med.append(r)
        elif tipo == "PRESTAMO":
            prestamo.append(r)
        else:
            (bodega[r["categoria"]] if r["categoria"] in bodega else bodega["APOYO"]).append(r)

    def por_nombre(r):
        return clave_es(r["nombre"])
    for k in ("VM", "VNI", "CNAF", "APOYO"):
        bodega[k].sort(key=por_nombre)
    for lista in (pasillo, equipos_med, prestamo):
        lista.sort(key=por_nombre)
    stock = []
    for x in leer_todos("STOCK_EQUIPOS"):
        if not config.es_verdadero(x["ACTIVO"]) or re.search("baja", s(x["ESTADO"]), re.IGNORECASE):
            continue
        asig = _stk_asig(x)
        cant = js.entero(x["CANTIDAD"]) or 0
        en_uso = _stk_en_uso(asig)
        stock.append({"id": s(x["ID_STOCK"]), "nombre": s(x["NOMBRE"]), "categoria": s(x["CATEGORIA"]),
                      "cantidad": cant, "enUso": en_uso, "disponible": max(0, cant - en_uso), "asignacion": asig})
    bodega["stock"] = sorted(stock, key=por_nombre)
    flota = sorted((_eq_resumen(x) for x in vents if vm_es_de_cama(vm_categoria(x))),
                   key=lambda r: (clave_locale(r["marca"]), clave_es(r["nombre"])))
    return ok({"fecha": t["FECHA"], "turno": t["TURNO"], "turnoKey": t["TURNO_KEY"], "hora": hora, "numCamas": n,
               "camas": camas, "revisadas": revisadas, "bodega": bodega, "pasillo": pasillo, "equipos": equipos_med,
               "prestamo": prestamo, "flota": flota})


# ---------------------------------------------------------------------------
# Familia 2g: escrituras
# ---------------------------------------------------------------------------

def _movimiento_vm(id_vm, fecha, desde, hacia, motivo, ctx: dict, *, ahora) -> None:
    repo.insertar("MOVIMIENTOS_VM", {
        "ID_MOV": ids.nuevo_uid("MOV", ahora), "ID_VM": id_vm, "TIMESTAMP": fechas.ahora_ts(ahora), "FECHA": fecha,
        "DESDE": desde, "HACIA": hacia, "MOTIVO": motivo,
        "FIRMA": s(ctx.get("firma")), "AUTOR_EMAIL": s(ctx.get("email")),
    })


def mover_ventilador(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """moverVentilador(d, ctx): a una cama (un solo VM invasivo por cama), bodega, préstamo, pasillo o equipos."""
    ctx = ctx or {}

    def hacer():
        vmx = repo.buscar("VENTILADORES", "ID_VM", d.get("idVm"))
        if not vmx:
            return err("Ventilador no encontrado.", VALIDACION)
        vmx = completa("VENTILADORES", vmx)
        if not config.es_verdadero(vmx["ACTIVO"]):
            return err("El ventilador está dado de baja.", VALIDACION)
        tipo = d.get("tipo")
        if tipo not in TIPOS_UBICACION:
            return err("Destino inválido.", VALIDACION)
        if tipo == "CAMA" and not js.verdad(d.get("detalle")):
            return err("Indica el número de cama.", VALIDACION)
        if tipo == "PRESTAMO" and not js.verdad(d.get("detalle")):
            return err("Indica la unidad del préstamo.", VALIDACION)
        detalle = js.recortar(js.texto(d["detalle"])) if tipo in ("CAMA", "PRESTAMO") else ""
        if tipo == "CAMA" and not _cama_existe(detalle):
            return err("Cama no encontrada.", VALIDACION)
        if tipo == "CAMA" and vm_es_de_cama(vm_categoria(vmx)):
            choque = next((x for x in leer_todos("VENTILADORES")
                           if config.es_verdadero(x["ACTIVO"]) and x["UBIC_TIPO"] == "CAMA"
                           and js.recortar(js.texto(x["UBIC_DETALLE"])) == detalle and x["ID_VM"] != vmx["ID_VM"]
                           and vm_es_de_cama(vm_categoria(x))), None)
            if choque:
                return err(f"La cama {detalle} ya tiene asignado {js.texto(choque['NOMBRE'])}. Muévelo primero.",
                           VALIDACION)
        fecha = js.o(stat_iso(d.get("fecha")), fechas.hoy(ahora))
        desde = vm_ubic_label(vmx["UBIC_TIPO"], vmx["UBIC_DETALLE"])
        hacia = vm_ubic_label(tipo, detalle)
        upd = {"UBIC_TIPO": tipo, "UBIC_DETALLE": detalle, "FECHA_UBICACION": fecha,
               "ESTADO": js.o(d.get("estado"), vmx["ESTADO"], "Operativo"), "TIMESTAMP": fechas.ahora_ts(ahora)}
        if tipo != "CAMA":
            upd["EN_USO"] = False
        elif "enUso" in d:
            upd["EN_USO"] = config.es_verdadero(d["enUso"])
        _exigir(repo.actualizar("VENTILADORES", "ID_VM", d["idVm"], upd), "el ventilador")
        _movimiento_vm(d["idVm"], fecha, desde, hacia, js.o(d.get("motivo"), ""), ctx, ahora=ahora)
        return ok({"id": d["idVm"], "accion": "mover", "entidad": "VENTILADORES", "resumen": desde + " → " + hacia})

    return con_candado("moverVentilador", hacer)


def baja_ventilador(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """bajaVentilador(d, ctx): no borra (conserva la trazabilidad). Uno ya dado de baja no se vuelve a bajar."""
    ctx = ctx or {}

    def hacer():
        vmx = repo.buscar("VENTILADORES", "ID_VM", d.get("idVm"))
        if not vmx:
            return err("Ventilador no encontrado.", VALIDACION)
        vmx = completa("VENTILADORES", vmx)
        if not config.es_verdadero(vmx["ACTIVO"]):
            return err("El ventilador ya está dado de baja.", VALIDACION)
        hoy = fechas.hoy(ahora)
        _exigir(repo.actualizar("VENTILADORES", "ID_VM", d["idVm"], {
            "ACTIVO": False, "ESTADO": "De baja", "UBIC_TIPO": "BODEGA", "UBIC_DETALLE": "",
            "FECHA_UBICACION": hoy, "TIMESTAMP": fechas.ahora_ts(ahora)}), "el ventilador")
        _movimiento_vm(d["idVm"], hoy, vm_ubic_label(vmx["UBIC_TIPO"], vmx["UBIC_DETALLE"]), "BAJA DE INVENTARIO",
                       js.o(d.get("motivo"), ""), ctx, ahora=ahora)
        return ok({"id": d["idVm"], "accion": "baja", "entidad": "VENTILADORES"})

    return con_candado("bajaVentilador", hacer)


def equipo_en_uso(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """equipoEnUso(d, ctx): el interruptor «VM en uso»; solo un equipo EN una cama puede estar en uso."""
    def hacer():
        vmx = repo.buscar("VENTILADORES", "ID_VM", s(d.get("idVm")))
        if not vmx:
            return err("Ventilador no encontrado.", VALIDACION)
        vmx = completa("VENTILADORES", vmx)
        if not config.es_verdadero(vmx["ACTIVO"]):
            return err("El ventilador está dado de baja.", VALIDACION)
        on = config.es_verdadero(d.get("enUso"))
        if on and vmx["UBIC_TIPO"] != "CAMA":
            return err("Para marcarlo en uso primero asígnalo a una cama.", VALIDACION)
        _exigir(repo.actualizar("VENTILADORES", "ID_VM", vmx["ID_VM"],
                                {"EN_USO": on, "TIMESTAMP": fechas.ahora_ts(ahora)}), "el ventilador")
        return ok({"id": vmx["ID_VM"], "entidad": "VENTILADORES", "enUso": on,
                   "accion": ("en uso" if on else "sin uso") + ": " + js.texto(js.o(vmx["NOMBRE"], vmx["ID_VM"]))})

    return con_candado("equipoEnUso", hacer)


# --- Foto de una falla (Diego: carpeta de Drive; aquí, el disco del servidor) -------------------------------------

FOTO_FIRMAS = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",)}
FOTO_EXTENSION = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
FOTO_PREFIJO = "foto-falla:"


def _foto_revisada(b64, mime, foto_max: int) -> tuple:
    """(bytes, None) si la foto es de un tipo permitido, cabe y sus bytes son de ese tipo; (None, rechazo) si no."""
    if mime not in FOTO_FIRMAS:
        return None, err("La foto debe ser JPEG, PNG o WebP.", VALIDACION)
    try:
        crudo = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        return None, err("La foto no se pudo leer (base64 inválido).", VALIDACION)
    if len(crudo) > foto_max:
        return None, err("La foto es demasiado grande incluso comprimida (máx ~2 MB).", VALIDACION)
    firma_ok = any(crudo.startswith(f) for f in FOTO_FIRMAS[mime])
    if mime == "image/webp":
        firma_ok = firma_ok and crudo[8:12] == b"WEBP"
    if not firma_ok:
        return None, err("El archivo debe ser una imagen.", VALIDACION)
    return crudo, None


def _carpeta_fotos(carpeta: str) -> str:
    """La carpeta de fotos ya expandida, o '' (fotos desactivadas) si no viene o no es absoluta: una ruta relativa
    dependería del directorio desde el que arranque el servidor (revisión del PR #57)."""
    if not carpeta:
        return ""
    ruta = os.path.expanduser(carpeta)
    return ruta if os.path.isabs(ruta) else ""


def _borrar_sin_tapar(ruta) -> None:
    """Borra un archivo propio en la limpieza de un fallo: si borrar también falla, se registra y sigue el error
    original (un `unlink` que lanza no debe tapar la causa)."""
    try:
        os.unlink(ruta)
    except FileNotFoundError:
        pass
    except OSError as e:
        registro_log.warning("foto de falla sin borrar: %s", type(e).__name__)


def borrar_foto_si_no_quedo(ruta, id_falla: str) -> None:
    """La transacción de la falla no se confirmó: borra su foto, salvo que la fila sí haya quedado o no se pueda saber
    (un corte justo al confirmar no dice cuál de las dos). Una foto de más no daña; una de menos deja una referencia
    rota."""
    try:
        quedo = repo.buscar_fila("FALLAS_VM", "ID_FALLA", id_falla) is not None
    except Exception as e:  # noqa: BLE001 — limpieza: no tapa el error original
        registro_log.warning("foto de falla sin comprobar, se conserva: %s (%s)", id_falla, type(e).__name__)
        return
    if not quedo:
        _borrar_sin_tapar(ruta)


def _guardar_foto(carpeta: str, id_falla: str, mime: str, crudo: bytes) -> Path:
    """Escribe la foto en la carpeta privada; nunca se ejecuta ni se sirve desde aquí. El nombre lo arma el servidor
    (el id de la falla), nunca el cliente. Revisión del PR #57: la carpeta queda en 700 (si ya existía más abierta se
    corrige; si es un enlace se rechaza), el archivo nace 600 con O_EXCL|O_NOFOLLOW (nunca pisa ni sigue un enlace)
    y, si la escritura falla a medias (disco lleno), el parcial se borra y el error sigue."""
    base = Path(carpeta)
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = os.lstat(base)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError("la carpeta de fotos no es una carpeta propia")
    if stat.S_IMODE(info.st_mode) != 0o700:
        os.chmod(base, 0o700)
    nombre = re.sub(r"[^A-Za-z0-9_-]", "_", id_falla) + "." + FOTO_EXTENSION[mime]
    ruta = base / nombre
    fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
            vista = memoryview(crudo)
            while vista:
                vista = vista[os.write(fd, vista):]
            os.fsync(fd)
        finally:
            os.close(fd)
    except BaseException:
        _borrar_sin_tapar(ruta)   # solo el archivo que este llamado creó (O_EXCL)
        raise
    return ruta


def registrar_falla_vm(d: dict, ctx: "dict | None" = None, *, ahora, carpeta_fotos: str = "",
                       foto_max: int = 0) -> dict:
    """registrarFallaVM(d, ctx): descripción obligatoria, foto opcional; el equipo queda «Con falla». TODO O NADA:
    si algo falla después de escribir la foto, la foto se borra y no queda fila. La firma es la de la sesión."""
    ctx = ctx or {}

    def hacer():
        id_vm = s(d.get("idVm"))
        desc = js.recortar(s(d.get("descripcion")))
        if not id_vm:
            return err("Falta el ventilador.", VALIDACION)
        if not desc:
            return err("La descripción de la falla es obligatoria.", VALIDACION)
        vmx = repo.buscar("VENTILADORES", "ID_VM", id_vm)
        if not vmx:
            return err("Ventilador no encontrado.", VALIDACION)
        vmx = completa("VENTILADORES", vmx)
        if not config.es_verdadero(vmx["ACTIVO"]):
            return err("El ventilador está dado de baja.", VALIDACION)
        crudo = mime = None
        if js.verdad(d.get("fotoB64")):
            mime = s(d.get("fotoMime"))
            if not mime.startswith("image/"):
                return err("El archivo debe ser una imagen.", VALIDACION)
            crudo, rechazo = _foto_revisada(d["fotoB64"], mime, foto_max)
            if rechazo:
                return rechazo
            if not carpeta:
                return err("Este servidor no tiene dónde guardar fotos: registra la falla sin foto.", VALIDACION)
        id_falla = ids.nuevo_uid("FALLA", ahora)
        ruta = _guardar_foto(carpeta, id_falla, mime, crudo) if crudo is not None else None
        if ruta:
            escrita.append((ruta, id_falla))
            # En la pantalla la falla se confirma después, junto con su línea de bitácora.
            indivisible.al_deshacer(lambda: borrar_foto_si_no_quedo(ruta, id_falla))
        foto_url = FOTO_PREFIJO + ruta.name if ruta else ""
        try:
            repo.insertar("FALLAS_VM", {
                "ID_FALLA": id_falla, "ID_VM": id_vm, "NOMBRE_VM": s(vmx["NOMBRE"]),
                "TIMESTAMP": fechas.ahora_ts(ahora), "FECHA": fechas.hoy(ahora), "DESCRIPCION": desc,
                "FOTO_URL": foto_url, "FIRMA": s(ctx.get("firma")), "AUTOR_EMAIL": s(ctx.get("email")),
            })
            _exigir(repo.actualizar("VENTILADORES", "ID_VM", id_vm, {"ESTADO": "Con falla"}), "el ventilador")
        except BaseException:
            if ruta:
                _borrar_sin_tapar(ruta)   # sin fila no queda foto huérfana; el error sigue hacia con_candado
            raise
        return ok({"entidad": "FALLAS_VM", "id": id_falla, "idVm": id_vm, "fotoUrl": foto_url,
                   "accion": "falla registrada: " + js.texto(js.o(vmx["NOMBRE"], id_vm))})

    carpeta = _carpeta_fotos(carpeta_fotos)
    escrita = []
    r = con_candado("registrarFallaVM", hacer)
    if not r.get("ok") and escrita:
        # La transacción no confirmó (p. ej. el COMMIT al salir del candado): la foto ya escrita no queda huérfana.
        borrar_foto_si_no_quedo(*escrita[0])
    return r


# --- Stock sin número ---------------------------------------------------------------------------------------------

def _movimiento_stock(item: dict, fecha, delta, final, motivo, detalle, ctx: dict, *, ahora, desde=None,
                      hacia=None) -> None:
    fila = {"ID_MOV": ids.nuevo_uid("MST", ahora), "ID_STOCK": item["ID_STOCK"], "NOMBRE": s(item["NOMBRE"]),
            "TIMESTAMP": fechas.ahora_ts(ahora), "FECHA": fecha, "DELTA": delta, "CANTIDAD_FINAL": final,
            "MOTIVO": motivo, "DETALLE": detalle, "FIRMA": s(ctx.get("firma")), "AUTOR_EMAIL": s(ctx.get("email"))}
    if desde is not None:
        fila.update(DESDE=desde, HACIA=hacia)
    repo.insertar("MOVIMIENTOS_STOCK", fila)


def guardar_stock_equipo(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """guardarStockEquipo(d, ctx): alta o edición de un tipo sin número. Sin `activo`, conserva el de la fila (Diego
    lo dejaba activo: editar uno dado de baja lo revivía)."""
    ctx = ctx or {}

    def hacer():
        if not js.verdad(d.get("nombre")):
            return err("El equipo necesita un nombre.", VALIDACION)
        es_nuevo = not js.verdad(d.get("id"))
        id_ = d["id"] if not es_nuevo else ids.nuevo_uid("STK", ahora)
        encontrado = None if es_nuevo else repo.buscar("STOCK_EQUIPOS", "ID_STOCK", id_)
        if not es_nuevo and not encontrado:
            return err("Equipo de stock no encontrado: " + js.texto(id_), VALIDACION)
        previo = completa("STOCK_EQUIPOS", encontrado) if encontrado else None
        if previo and not config.es_verdadero(previo.get("ACTIVO")):   # no se edita ni se revive (revisión PR #57)
            return err("Ese equipo de stock está dado de baja.", VALIDACION)
        p = previo or {}
        if "cantidad" in d and d["cantidad"] != "":
            cant = max(0, js.entero(d["cantidad"]) or 0)
        else:
            cant = (js.entero(p.get("CANTIDAD")) or 0) if previo else 0
        if cant > MAX_UNIDADES:
            return err(_MSG_MAX_UNIDADES, VALIDACION)
        if "activo" in d:
            activo = js.verdad(d["activo"])
        else:
            activo = config.es_verdadero(p.get("ACTIVO")) if previo else True
        estado = js.o(d.get("estado"), p.get("ESTADO"), "Operativo")
        if previo and (not activo or re.search("baja", js.texto(estado), re.IGNORECASE)):
            en_camas = _stk_en_uso(_stk_asig(previo))
            if en_camas:   # darlo de baja escondería unidades que siguen en camas (revisión del PR #57)
                return err(f"Hay {en_camas} en camas: devuélvelos antes de dar de baja el equipo.", VALIDACION)
        fila = {
            "ID_STOCK": id_, "NOMBRE": d["nombre"],
            "MARCA": d["marca"] if "marca" in d else s(p.get("MARCA")),
            "MODELO": d["modelo"] if "modelo" in d else s(p.get("MODELO")),
            "CATEGORIA": d["categoria"] if "categoria" in d else s(p.get("CATEGORIA")),
            "CANTIDAD": cant, "ESTADO": estado, "ACTIVO": activo,
            "OBS": d["obs"] if "obs" in d else s(p.get("OBS")), "TIMESTAMP": fechas.ahora_ts(ahora),
        }
        if previo:   # upsert reescribe la fila entera: el reparto por cama no se pierde al editar
            fila["ASIGNACION_JSON"] = previo.get("ASIGNACION_JSON", "")
        repo.upsert("STOCK_EQUIPOS", "ID_STOCK", fila)
        if es_nuevo and cant > 0:
            _movimiento_stock(fila, js.o(stat_iso(d.get("fecha")), fechas.hoy(ahora)), cant, cant,
                              js.o(d.get("motivo"), "Carga inicial"), js.o(d.get("detalle"), ""), ctx, ahora=ahora)
        return ok({"id": id_, "accion": "alta" if es_nuevo else "editar", "entidad": "STOCK_EQUIPOS"})

    return con_candado("guardarStockEquipo", hacer)


def _item_stock(d: dict) -> tuple:
    """(el tipo de stock vivo de `d.id`, None) o (None, rechazo)."""
    item = repo.buscar("STOCK_EQUIPOS", "ID_STOCK", s(d.get("id")))
    if not item:
        return None, err("Equipo de stock no encontrado.", VALIDACION)
    item = completa("STOCK_EQUIPOS", item)
    if not config.es_verdadero(item["ACTIVO"]):
        return None, err("Ese equipo de stock está dado de baja.", VALIDACION)
    return item, None


def ajustar_stock_equipo(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """ajustarStockEquipo(d, ctx): saca (delta < 0) o repone (> 0) unidades, con motivo obligatorio."""
    ctx = ctx or {}

    def hacer():
        item, rechazo = _item_stock(d)
        if rechazo:
            return rechazo
        delta = js.entero(d.get("delta")) or 0
        if not delta:
            return err("Indica cuántas unidades sacar o reponer.", VALIDACION)
        if abs(delta) > MAX_UNIDADES:
            return err(_MSG_MAX_UNIDADES, VALIDACION)
        if not js.recortar(s(d.get("motivo"))):
            return err("El ajuste necesita un motivo.", VALIDACION)
        antes = js.entero(item["CANTIDAD"]) or 0
        final = antes + delta
        if final < 0:
            return err(f"No puedes sacar {abs(delta)}: solo hay {antes}.", VALIDACION)
        if final > MAX_UNIDADES:
            return err(_MSG_MAX_UNIDADES, VALIDACION)
        en_uso = _stk_en_uso(_stk_asig(item))
        if final < en_uso:
            return err(f"Hay {en_uso} en camas: devuélvelos antes de sacarlos del inventario (disponibles: "
                       f"{antes - en_uso}).", VALIDACION)
        _exigir(repo.actualizar("STOCK_EQUIPOS", "ID_STOCK", item["ID_STOCK"],
                                {"CANTIDAD": final, "TIMESTAMP": fechas.ahora_ts(ahora)}), "el stock")
        _movimiento_stock(item, js.o(stat_iso(d.get("fecha")), fechas.hoy(ahora)), delta, final,
                          js.texto(d["motivo"]), s(d.get("detalle")), ctx, ahora=ahora)
        return ok({"id": item["ID_STOCK"], "antes": antes, "cantidad": final, "entidad": "STOCK_EQUIPOS"})

    return con_candado("ajustarStockEquipo", hacer)


def asignar_stock_a_cama(d: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """asignarStockACama(d, ctx): mueve unidades entre el disponible y una cama (delta > 0 asigna, < 0 devuelve).
    Asignar exige una cama que existe y tiene paciente (leída bajo el candado); devolver no, para poder vaciar la
    cama de un paciente que ya se fue."""
    ctx = ctx or {}

    def hacer():
        item, rechazo = _item_stock(d)
        if rechazo:
            return rechazo
        cama = js.recortar(s(d.get("idCama")))
        if not cama:
            return err("Indica a qué cama.", VALIDACION)
        delta = js.entero(d.get("delta")) or 0
        if not delta:
            return err("Indica cuántas unidades mover.", VALIDACION)
        if abs(delta) > MAX_UNIDADES:
            return err(_MSG_MAX_UNIDADES, VALIDACION)
        if delta > 0:
            fila_cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", cama)
            if not fila_cama:
                return err("Cama no encontrada.", VALIDACION)
            if not config.es_verdadero(fila_cama.get("OCUPADA")):
                return err(f"La cama {cama} no tiene paciente: no se le asignan equipos.", VALIDACION)
            if paciente_distinto(d, fila_cama):
                return err(f"La cama {cama} tiene otro paciente: recarga la lista.", VALIDACION)
        asig = _stk_asig(item)
        total = js.entero(item["CANTIDAD"]) or 0
        en_cama = js.entero(asig.get(cama)) or 0
        disponible = total - _stk_en_uso(asig)
        if delta > 0 and delta > disponible:
            return err(f"Solo hay {disponible} disponible(s) para asignar.", VALIDACION)
        if delta < 0 and abs(delta) > en_cama:
            return err(f"La cama {cama} tiene {en_cama}.", VALIDACION)
        nuevo = en_cama + delta
        if nuevo > 0:
            asig[cama] = nuevo
        else:
            asig.pop(cama, None)
        _exigir(repo.actualizar("STOCK_EQUIPOS", "ID_STOCK", item["ID_STOCK"],
                                {"ASIGNACION_JSON": js.stringify(asig), "TIMESTAMP": fechas.ahora_ts(ahora)}),
                "el stock")
        _movimiento_stock(item, js.o(stat_iso(d.get("fecha")), fechas.hoy(ahora)), 0, total,
                          "Asignado a cama" if delta > 0 else "Devuelto de cama", s(d.get("detalle")), ctx,
                          ahora=ahora, desde="Disponible" if delta > 0 else "Cama " + cama,
                          hacia="Cama " + cama if delta > 0 else "Disponible")
        return ok({"id": item["ID_STOCK"], "cama": cama, "enCama": nuevo, "disponible": total - _stk_en_uso(asig),
                   "entidad": "STOCK_EQUIPOS"})

    return con_candado("asignarStockACama", hacer)
