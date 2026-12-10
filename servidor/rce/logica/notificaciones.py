"""El buzón 📨 y la campana 🔔: porte de `notifRegistrar`, `notifListar`, `notifVersionVista`, `alertasUnidad` y
`_weanClaseSrv` (v2/svc_notificaciones.gs, commit de Diego 499358a). NOVEDADES se copió tal cual a `novedades.json`.

La hoja NOTIFICACIONES es de solo agregar (regla de Diego): nada se edita ni se borra desde aquí."""
import json
import math
import re
from pathlib import Path

from tens.formato import largo_utf16

from . import cierre, config, fechas, ids, js, repo
from .camas import flotante, leer_todos, numero_js, s, stat_iso
from .dispositivos import dias_js, estado_dispositivos, sumar_dias_iso, vent_nombre_de_cama, ventiladores_por_cama

NOVEDADES = json.loads((Path(__file__).with_name("novedades.json")).read_text(encoding="utf-8"))["novedades"]


def notif_registrar(n: dict, ahora, *, estricto: bool = False) -> "str | None":
    """notifRegistrar: agrega una fila y devuelve su ID, o None si faltan tipo/título o si ya hay una idéntica con
    el mismo origen. Con `estricto` (COORD_AVISO, familia 2f) un fallo de escritura se propaga en vez de tragarse."""
    try:
        tipo = js.recortar(s(n.get("tipo")))
        titulo = js.recortar(s(n.get("titulo")))
        if not tipo or not titulo:
            return None
        detalle = js.recortar(s(n.get("detalle")))
        origen = js.recortar(s(n.get("origenId")))
        if origen:
            for x in leer_todos("NOTIFICACIONES"):
                if (js.texto(x.get("TIPO")) == tipo and js.texto(x.get("ORIGEN_ID")) == origen
                        and js.texto(x.get("TITULO")) == titulo and js.texto(x.get("DETALLE")) == detalle):
                    return None
        fila = {"ID_NOTIF": ids.nuevo_uid("ntf", ahora), "TS": fechas.ahora_ts(ahora), "FECHA": fechas.hoy(ahora),
                "TIPO": tipo, "TITULO": titulo, "DETALLE": detalle, "REF_CAMA": s(n.get("refCama")),
                "AUTOR": s(n.get("autor")), "ORIGEN_ID": origen}
        repo.insertar("NOTIFICACIONES", fila)
        return fila["ID_NOTIF"]
    except Exception:  # noqa: BLE001 — como Diego: el buzón nunca rompe a quien lo llama
        if estricto:
            raise
        return None


def notif_listar(datos) -> dict:
    """notifListar: las últimas (60 por defecto, hasta 200), de la más nueva a la más vieja."""
    datos = datos if isinstance(datos, dict) else {}
    lim = min(js.entero(js.o(datos.get("limite"), 60)) or 60, 200)
    filas = sorted(leer_todos("NOTIFICACIONES"), key=lambda x: js.texto(x.get("TS")), reverse=True)
    return {"ok": True, "data": {"notifs": filas[:max(lim, 0)] if lim >= 0 else filas[:lim]}}


def notif_version_vista(version, ahora) -> None:
    """notifVersionVista: la primera vez que se ve un sello de versión queda en el buzón (con sus novedades si hay)."""
    v = js.recortar(js.texto(js.o(version, "")))
    if not v or largo_utf16(v) > 60:
        return
    lineas = NOVEDADES.get(v)
    notif_registrar({"tipo": "version", "origenId": "v:" + v,
                     "titulo": ("🚀 Novedades de la versión " + v.split("-")[0]) if lineas else ("🚀 Se publicó la versión " + v),
                     "detalle": "\n".join(lineas) if lineas else ""}, ahora)


def wean_clase_srv(texto_json, fecha_ref) -> "dict | None":
    """_weanClaseSrv: prolongado (≥3 PVE fracasadas o más de 7 días desde la primera), difícil (≥1) o None."""
    try:
        w = js.parse(js.o(texto_json, "{}"))
    except (ValueError, TypeError):
        return None
    if not js.verdad(w) or not isinstance(w, (dict, list)):
        w = {}
    claves = sorted((js.texto(i) for i in range(len(w))) if isinstance(w, list) else w.keys(),
                    key=lambda k: k.encode("utf-16-be", "surrogatepass"))
    if not claves:
        return None
    valor = (lambda k: w[int(k)]) if isinstance(w, list) else (lambda k: w[k])
    primer = claves[0][:10]
    frustras = sum(1 for k in claves if valor(k) == "frustra")
    dias = dias_js(js.texto(fecha_ref)[:10], primer)
    d = None if dias is None else (0 if dias < 0 else dias)
    clase = "prolongado" if (frustras >= 3 or (d is not None and d > 7)) else ("dificil" if frustras >= 1 else "")
    return {"clase": clase, "frustras": frustras, "dias": d, "primerPve": primer} if clase else None


def _dd(iso) -> str:
    t = js.texto(iso) if js.verdad(iso) else ""
    return t[8:10] + "-" + t[5:7] if t else ""


def _num_cama(c) -> int:
    return js.entero(c) or 99


def alertas_unidad(fecha, ahora) -> list:
    """alertasUnidad: la campana, calculada en vivo. Rojas primero; dentro de cada nivel, por cama (orden estable)."""
    ref = js.texto(js.o(fecha, fechas.hoy(ahora)))[:10]
    alertas = []
    try:
        camas = [c for c in leer_todos("CAMAS_ESTADO") if config.es_verdadero(c.get("OCUPADA"))]
        nom_disp = {"hme": "HME", "hepa": "Filtro HEPA", "tc": "Trach Care"}
        por_cama = ventiladores_por_cama()
        for c in camas:
            id_cama = js.texto(c.get("ID_CAMA"))
            for x in estado_dispositivos(c, ref, por_cama):
                if not x["aplica"] or not x["vence"]:
                    continue
                vencio = sumar_dias_iso(x["fecha"], x["frec"] - 1)
                alertas.append({"nivel": "rojo", "icono": x["icono"] or "🏷️", "cama": id_cama, "ir": "cama",
                                "titulo": (nom_disp.get(x["k"]) or x["nombre"]) + " vencido (" + _dd(vencio) + ")",
                                "detalle": "rótulo " + _dd(x["fecha"])})
            if js.recortar(s(c.get("ULT_COOP"))).lower() == "cooperador":
                corte = js.entero(config.valor("EVAL_DIAS_ALERTA", "5")) or 5
                for nombre, valor in (("MRC-ss", c.get("ULT_MRC")), ("FSS-ICU", c.get("ULT_FSS"))):
                    if valor != "" and valor is not None:
                        continue
                    alertas.append({"nivel": "ambar", "icono": "📋", "cama": id_cama, "ir": "cama",
                                    "titulo": nombre + " pendiente",
                                    "detalle": "paciente cooperador sin medición en el episodio — evaluable desde ya"})
                for nombre, valor, f_med in (("MRC-ss", c.get("ULT_MRC"), c.get("ULT_MRC_FECHA")),
                                             ("FSS-ICU", c.get("ULT_FSS"), c.get("ULT_FSS_FECHA"))):
                    if valor == "" or valor is None or not js.verdad(f_med):
                        continue
                    f = js.texto(f_med)[:10]
                    edad = dias_js(ref, f)
                    if edad is not None and edad > corte:
                        alertas.append({"nivel": "ambar", "icono": "📋", "cama": id_cama, "ir": "cama",
                                        "titulo": f"{nombre} sin re-evaluar (hace {edad} días)",
                                        "detalle": "última " + js.texto(valor) + " el " + _dd(f)})
            if js.texto(c.get("SOPORTE")) == "VM" and js.texto(c.get("MODO")) == "CPAP/PS" and c.get("ULT_PIM") in ("", None):
                ps = flotante(c.get("ULT_PS"))
                ps_max = flotante(config.valor("PIMO_PS_MAX", "14"))
                ps_max = 14 if math.isnan(ps_max) or ps_max == 0 else ps_max
                if not math.isnan(ps) and ps < ps_max:
                    wc = wean_clase_srv(c.get("WEAN_PVE_JSON"), ref)
                    vm_dias = 0
                    if js.verdad(c.get("FECHA_INICIO_SOPORTE")):
                        dd = dias_js(ref, stat_iso(c.get("FECHA_INICIO_SOPORTE")))
                        vm_dias = None if dd is None else max(0, dd)
                    vm_corte = js.entero(config.valor("PIMO_VM_DIAS", "21")) or 21
                    if wc and wc["clase"] == "prolongado":
                        motivo = "destete prolongado: " + (f"{wc['frustras']} PVE fracasadas" if wc["frustras"] >= 3
                                                           else ("NaN" if wc["dias"] is None else js.texto(wc["dias"]))
                                                           + " días desde la primera PVE")
                    else:
                        motivo = ("VM prolongada: " + js.texto(vm_dias) + " días") if vm_dias is not None and vm_dias >= vm_corte else ""
                    if motivo:
                        alertas.append({"nivel": "ambar", "icono": "🫁", "cama": id_cama, "ir": "cama",
                                        "titulo": "Pendiente medir pimometría (soporte " + js.texto(numero_js(ps)) + " cmH2O)",
                                        "detalle": motivo + " — orienta por qué no baja el soporte y si requiere rehabilitación pulmonar"})
            if js.texto(c.get("SOPORTE")) == "VM" and not vent_nombre_de_cama(id_cama, por_cama):
                alertas.append({"nivel": "rojo", "icono": "🫁", "cama": id_cama, "ir": "tablero",
                                "titulo": "Paciente en VM sin ventilador asignado",
                                "detalle": "el tablero de equipos no tiene ninguno en esta cama"})
        for x in leer_todos("VENTILADORES"):
            if not config.es_verdadero(x.get("ACTIVO")):
                continue
            prox = stat_iso(x.get("FECHA_MANT_PROX"))
            if not prox:
                continue
            d = dias_js(prox, ref)
            nombre = s(x.get("NOMBRE")) or "equipo"
            if d is None:
                continue
            if d < 0:
                alertas.append({"nivel": "rojo", "icono": "🛠️", "cama": "", "ir": "tablero",
                                "titulo": "Mantención vencida — " + nombre,
                                "detalle": f"programada para el {_dd(prox)} (hace {abs(d)} días)"})
            elif d <= 7:
                alertas.append({"nivel": "ambar", "icono": "🛠️", "cama": "", "ir": "tablero",
                                "titulo": "Mantención por vencer — " + nombre,
                                "detalle": "programada para HOY" if d == 0 else f"programada para el {_dd(prox)} (en {d} días)"})
        try:
            ajenas = {}
            for e in repo.leer("EVOLUCIONES"):
                c = next((x for x in camas if js.texto(x.get("ID_CAMA")) == js.texto(e.get("ID_CAMA", ""))), None)
                pe, pc = s(e.get("PATIENT_ID")), (s(c.get("PATIENT_ID")) if c else "")
                if not c or not pc or not pe or pe == pc:
                    continue
                clave = js.texto(e.get("ID_CAMA", ""))
                ajenas[clave] = ajenas.get(clave, 0) + 1
            for id_cama in js.claves(ajenas):
                alertas.append({"nivel": "ambar", "icono": "🛏️", "cama": id_cama, "ir": "cama",
                                "titulo": f"Evoluciones de un paciente anterior sin archivar ({ajenas[id_cama]})",
                                "detalle": "la cama rotó sin dar el alta — dar el alta pendiente o correr repararEvolucionesAjenas"})
        except Exception:  # noqa: BLE001 — sin esta lectura la campana sigue
            pass
        try:
            ci = cierre.aviso_cierre_anio(ahora)
            if ci:
                alertas.append({"nivel": "ambar", "icono": "🗓️", "cama": "", "ir": "", "titulo": "Cierre de año pendiente",
                                "detalle": js.texto(js.o(ci.get("texto"), ci.get("mensaje"),
                                                         "quedan evoluciones del año anterior por archivar"))})
        except Exception:  # noqa: BLE001 — el aviso nunca tumba la campana
            pass
        alertas.sort(key=lambda a: (a["nivel"] != "rojo", _num_cama(a["cama"])))
    except Exception:  # noqa: BLE001 — una campana rota no puede tumbar el arranque
        pass
    return alertas


# --- COORD_AVISO (familia 2f) --------------------------------------------------------------------------------------

def _identidad_en_texto(texto: str) -> bool:
    """Algo con forma de RUT, o el nombre completo o el código de un paciente de una cama ocupada (leídos bajo el
    candado). Un nombre suelto o un apellido no se pueden distinguir de cualquier palabra: no se buscan."""
    from .camas import _RE_RUT_TEXTO
    if _RE_RUT_TEXTO.search(texto):
        return True
    bajo = re.sub(r"\s+", " ", texto.lower())
    for c in leer_todos("CAMAS_ESTADO"):
        if not config.es_verdadero(c.get("OCUPADA")):
            continue
        nombre = re.sub(r"\s+", " ", js.recortar(s(c.get("NOMBRE"))).lower())
        cod = js.recortar(s(c.get("COD_PACIENTE"))).lower()
        if (nombre and nombre in bajo) or (cod and cod in bajo):
            return True
    return False


def coord_aviso(datos: dict, ahora) -> dict:
    """coordAviso: aviso de coordinación al buzón del equipo (exige la sesión de coordinación dentro de la acción).

    Además de Diego: corre bajo `con_candado` con la escritura sin tragar el error (Diego no toma candado y su
    notifRegistrar se traga el fallo), y rechaza un aviso que traiga un RUT o el nombre completo, el RUT o el código
    de un paciente internado: NOTIFICACIONES.DETALLE va en claro."""
    from . import coordinacion
    from .camas import VALIDACION, con_candado, err, ok
    ses = coordinacion.exigir_sesion(s(datos.get("token")), ahora)
    if not ses.get("ok"):
        return err(js.o(ses.get("error"), "Publicar un aviso requiere sesión de coordinación: entra en la pestaña 🔐 y "
                                          "vuelve a intentarlo."), coordinacion.NO_AUTORIZADO)
    texto = js.recortar(s(datos.get("texto")))
    if not texto:
        return err("Escribe el aviso antes de publicarlo.", VALIDACION)
    if largo_utf16(texto) > 500:
        return err("El aviso es muy largo (máximo 500 caracteres).", VALIDACION)

    def escribir():
        if _identidad_en_texto(texto):
            return err("El aviso no puede llevar el nombre, el RUT ni el código de un paciente: el buzón se lee en "
                       "claro. Nombra la cama.", VALIDACION)
        id_ = notif_registrar({"tipo": "coord", "titulo": "📣 Aviso de coordinación", "detalle": texto,
                               "autor": s(ses.get("firma"))}, ahora, estricto=True)
        return ok({"id": id_}) if id_ else err("No se pudo registrar el aviso.", "INTERNO")
    return con_candado("coordAviso", escribir)
