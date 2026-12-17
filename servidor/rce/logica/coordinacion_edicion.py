"""Modo edición de Coordinación sobre la sábana (familia 2b, acciones nuevas de la 7.22 de Diego, `4bc290d`;
svc_kaptus.gs de 0b22283, bloque «MODO EDICIÓN DE COORDINACIÓN», PRD_MODO_EDICION_COORDINACION.md).

COORD_ANULAR_CONTROL, COORD_RESTAURAR_EVENTO, COORD_ANULAR_GSA, COORD_CORREGIR_VALOR y COORD_ANULADOS. Como en
Diego: nada se borra (anular cambia ESTADO; corregir guarda el valor que mandó el celular en DATOS_JSON._corr), cada
cambio deja una marca CORRECCION (origen RCE) que el enlace reparte a los teléfonos, y la sesión de coordinación se
exige AQUÍ, en cada acción (`coordinacion.exigir_sesion`). Las que escriben van bajo el candado de escritura del RCE
(`camas.con_candado`) y validan TODO antes de escribir: un rechazo no deja nada a medias.

Diferencias con Diego (declaradas en paridad/rce/2b/diferencias.json):
- La auditoría (`_pulseAuditar`) registra en USUARIO_EMAIL el correo de la sesión de persona (el kine que actuó), no
  «pulse» (revisión de seguridad del PR #46, igual que COORD_CORREGIR_EVENTO).
- COORD_ANULADOS deja una fila en el registro de accesos con el episodio (los gases traen el nombre del archivo del
  laboratorio, que puede llevar el nombre del paciente)."""
import math
import re
from datetime import datetime

from . import camas, fechas, js, kaptus_lote, repo
from .camas import err, ok
from .coordinacion import NO_ENCONTRADO, VALIDACION, _id_evento, _pulse_auditar, exigir_sesion, s

# COORD_MOTIVOS_ANULAR: la lista tipificada que muestran el celular y el PC (el servidor acepta cualquier texto de 4+).
MOTIVOS_ANULAR = ("Error de digitación", "Paciente equivocado", "Duplicado", "No ocurrió (anotado por adelantado)")

# COORD_VALORES_EDITABLES: lo que se corrige en un control, con su rango (los del celular). Lo calculado se recalcula.
VALORES_EDITABLES = {
    "KAP_FC": (20, 250), "KAP_PAS": (40, 300), "KAP_PAD": (15, 200), "VENT_SPO2": (50, 100), "SED_SAS": (1, 7),
    "VENT_VT": (80, 2000), "VENT_FLUJO": (0, 80), "VENT_TI": (0.2, 5), "VENT_FR": (0, 70),
    "VENT_PEEP": (0, 30), "VENT_EPAP": (0, 30), "VENT_PS": (0, 60), "VENT_IPAP": (0, 60),
    "VENT_PMAX": (0, 80), "VENT_PMEDIA": (0, 50), "VENT_PPL": (0, 60), "VENT_AUTOPEEP": (0, 30), "CALC_CESR": (5, 200),
    "VENT_FIO2": (21, 100), "VENT_MODO": "lista", "RESP_SECR_QTY": ("escasa", "moderada", "abundante", "auto"),
}
_LISTA = re.compile(r"^[A-Za-zÁÉÍÓÚáéíóúÑñ0-9 /+.-]{1,40}$")


def _motivo(m) -> str:
    """_coordMotivo: el motivo recortado a 200, o '' si tiene menos de 4 caracteres."""
    t = js.recortar(s(m))[:200]
    return t if len(t) >= 4 else ""


def _parse(texto) -> dict:
    """`try { JSON.parse(x || '{}') || {} } catch { {} }`."""
    try:
        d = js.parse(js.texto(js.o(texto, "{}")))
    except (ValueError, TypeError, RecursionError):
        return {}
    return d if isinstance(d, dict) else {}


def _marca(fila: dict, hora, firma: str, datos: dict, ahora: datetime) -> str:
    """_coordMarcaKaptus: marca CORRECCION (origen RCE, ESTADO anulado: no se muestra) colgada de lo que corrige."""
    id_ = _id_evento("corr", ahora)
    repo.insertar("KAPTUS_EVENTOS", {
        "ID_EVENTO": id_, "ID_CAMA": s(fila.get("ID_CAMA")), "PATIENT_ID": s(fila.get("PATIENT_ID")),
        "FECHA": fila.get("FECHA", ""), "TURNO": fila.get("TURNO", ""), "TURNO_KEY": fila.get("TURNO_KEY", ""),
        "HORA": s(hora)[:16], "CODIGO": "CORRECCION", "FIRMA": firma, "ESTADO": "anulado",
        "DATOS_JSON": js.stringify({"origen": "RCE", **datos}), "RECIBIDO_EN": fechas.ahora_ts(ahora)})
    return id_


def _gemelos(fila: dict) -> list:
    """_coordGemelos: las copias idénticas de un control (mismo episodio, cama, turno, hora, firma y datos) a la vista."""
    def k(f):
        return "\u0001".join([*(kaptus_lote._sin_nada(f.get(c)) for c in ("ID_CAMA", "TURNO_KEY", "HORA_TOMA", "FIRMA")),
                              s(f.get("DATOS_JSON")), s(f.get("EVENTOS_JSON"))])
    yo = k(fila)
    return [f for f in camas.leer_donde("KAPTUS_CONTROLES", "PATIENT_ID", s(fila.get("PATIENT_ID")))
            if s(f.get("ID_CONTROL")) != s(fila.get("ID_CONTROL")) and s(f.get("ESTADO")) != "anulado" and k(f) == yo]


def _anular_gemelos(fila: dict, id_: str, firma: str, ahora: datetime) -> None:
    for gm in _gemelos(fila):
        repo.actualizar("KAPTUS_CONTROLES", "ID_CONTROL", s(gm.get("ID_CONTROL")), {"ESTADO": "anulado"})
        _marca(gm, gm.get("HORA_TOMA"), firma, {
            "corrige": s(gm.get("ID_CONTROL")), "objeto": "control", "anula": True,
            "previo": s(js.o(gm.get("ESTADO"), "vigente")), "en": s(gm.get("HORA_TOMA"))[:16],
            "motivo": "Copia de " + id_}, ahora)


# ---------------------------------------------------------------------------------------------------------------------
# COORD_ANULAR_CONTROL
# ---------------------------------------------------------------------------------------------------------------------

def anular_control(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordAnularControlKaptus, bajo el candado de escritura del RCE."""
    return camas.con_candado("coordAnularControlKaptus", lambda: _anular_control(datos, ahora, quien))


def _anular_control(datos: dict, ahora: datetime, quien: str) -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    id_ = s(datos.get("idControl"))
    fila = camas.buscar_completa("KAPTUS_CONTROLES", "ID_CONTROL", id_) if id_ else None
    if not fila:
        return err("Ese control no está en el RCE.", NO_ENCONTRADO)
    restaurar = js.verdad(datos.get("restaurar"))
    motivo = (_motivo(datos.get("motivo")) or "Restaurado") if restaurar else _motivo(datos.get("motivo"))
    if not motivo:
        return err("Elige por qué se anula.", VALIDACION)
    estado = s(fila.get("ESTADO"))
    hora = s(fila.get("HORA_TOMA"))
    if restaurar:
        if estado != "anulado":
            return ok({"idControl": id_, "estado": estado})
        # Vuelve al estado que tenía antes de anularlo («vigente» o «revisar»), según la última marca.
        previo = "vigente"
        for m in camas.leer_donde("KAPTUS_EVENTOS", "PATIENT_ID", s(fila.get("PATIENT_ID"))):
            if js.texto(m.get("CODIGO")) != "CORRECCION":
                continue
            d = _parse(m.get("DATOS_JSON"))
            if d.get("corrige") == id_ and d.get("objeto") == "control" and d.get("anula") is True \
                    and js.verdad(d.get("previo")):
                previo = js.texto(d["previo"])
        nuevo = "revisar" if previo == "revisar" else "vigente"
        repo.actualizar("KAPTUS_CONTROLES", "ID_CONTROL", id_, {"ESTADO": nuevo})
        _marca(fila, fila.get("HORA_TOMA"), g["firma"], {"corrige": id_, "objeto": "control", "restaura": True,
                                                         "en": hora[:16], "motivo": motivo}, ahora)
        _pulse_auditar(ahora, quien, g["firma"], "COORD_RESTAURAR_CONTROL",
                       f"{id_} · {hora} · cama {js.texto(fila.get('ID_CAMA'))}", fila)
        return ok({"idControl": id_, "estado": nuevo, "firma": g["firma"]})
    if estado == "anulado":
        return ok({"idControl": id_, "estado": "anulado"})
    # Las copias idénticas del toque doble (la sábana muestra una sola) se anulan juntas: si no, la gemela escondida
    # aparecería en su lugar y parecería que la anulación no funcionó.
    _anular_gemelos(fila, id_, g["firma"], ahora)
    repo.actualizar("KAPTUS_CONTROLES", "ID_CONTROL", id_, {"ESTADO": "anulado"})
    _marca(fila, fila.get("HORA_TOMA"), g["firma"], {"corrige": id_, "objeto": "control", "anula": True,
                                                     "previo": estado or "vigente", "en": hora[:16],
                                                     "motivo": motivo}, ahora)
    _pulse_auditar(ahora, quien, g["firma"], "COORD_ANULAR_CONTROL",
                   f"{id_} · {hora} · cama {js.texto(fila.get('ID_CAMA'))} · {motivo[:80]}", fila)
    return ok({"idControl": id_, "estado": "anulado", "firma": g["firma"]})


# ---------------------------------------------------------------------------------------------------------------------
# COORD_RESTAURAR_EVENTO
# ---------------------------------------------------------------------------------------------------------------------

def restaurar_evento(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordRestaurarEventoKaptus, bajo el candado de escritura del RCE."""
    return camas.con_candado("coordRestaurarEventoKaptus", lambda: _restaurar_evento(datos, ahora, quien))


def _restaurar_evento(datos: dict, ahora: datetime, quien: str) -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    id_ = s(datos.get("idEvento"))
    fila = camas.buscar_completa("KAPTUS_EVENTOS", "ID_EVENTO", id_) if id_ else None
    if not fila:
        return err("Ese evento no está en el RCE.", NO_ENCONTRADO)
    cod = s(fila.get("CODIGO"))
    if cod in ("CORRECCION", "ANULACION"):
        return err("Una marca de corrección no se restaura.", VALIDACION)
    if s(fila.get("ESTADO")) != "anulado":
        return ok({"idEvento": id_, "estado": s(fila.get("ESTADO"))})
    repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", id_, {"ESTADO": "vigente"})
    kaptus_lote.refrescar_escalas(fila.get("PATIENT_ID"), ahora=ahora)
    _marca(fila, fila.get("HORA"), g["firma"], {"corrige": id_, "objeto": "evento", "restaura": True,
                                                "en": s(fila.get("HORA"))[:16],
                                                "motivo": _motivo(datos.get("motivo")) or "Restaurado"}, ahora)
    _pulse_auditar(ahora, quien, g["firma"], "COORD_RESTAURAR_EVENTO", f"{id_} · {cod} · {s(fila.get('HORA'))}",
                   fila)
    return ok({"idEvento": id_, "estado": "vigente", "firma": g["firma"]})


# ---------------------------------------------------------------------------------------------------------------------
# COORD_ANULAR_GSA
# ---------------------------------------------------------------------------------------------------------------------

def anular_gsa(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordAnularGsa, bajo el candado de escritura del RCE."""
    return camas.con_candado("coordAnularGsa", lambda: _anular_gsa(datos, ahora, quien))


def _anular_gsa(datos: dict, ahora: datetime, quien: str) -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    id_ = s(datos.get("idGsa"))
    fila = camas.buscar_completa("GSA_IMPORTADAS", "ID_GSA", id_) if id_ else None
    if not fila:
        return err("Ese examen no está en el RCE.", NO_ENCONTRADO)
    restaurar = js.verdad(datos.get("restaurar"))
    motivo = (_motivo(datos.get("motivo")) or "Restaurado") if restaurar else _motivo(datos.get("motivo"))
    if not motivo:
        return err("Elige por qué se anula.", VALIDACION)
    estado = s(fila.get("ESTADO"))
    if (estado != "anulado") if restaurar else (estado != "ok"):
        return err("Ese examen no está anulado." if restaurar else "Solo se anula un examen que se está mostrando.",
                   VALIDACION)
    sello = ("restaurado" if restaurar else "anulado") + " por " + g["firma"] + " " + fechas.ts(ahora) + ": " + motivo
    previo = s(fila.get("DETALLE"))
    det = (previo + (" · " if js.verdad(fila.get("DETALLE")) else "") + sello)[-480:]
    repo.actualizar("GSA_IMPORTADAS", "ID_GSA", id_, {"ESTADO": "ok" if restaurar else "anulado", "DETALLE": det})
    _pulse_auditar(ahora, quien, g["firma"], "COORD_RESTAURAR_GSA" if restaurar else "COORD_ANULAR_GSA",
                   f"{id_} · {s(fila.get('FECHA'))[:10]} {s(fila.get('HORA'))} · {motivo[:80]}", fila)
    return ok({"idGsa": id_, "estado": "ok" if restaurar else "anulado", "firma": g["firma"]})


# ---------------------------------------------------------------------------------------------------------------------
# COORD_CORREGIR_VALOR
# ---------------------------------------------------------------------------------------------------------------------

def _num(d: dict, k: str):
    """`parseFloat(String(d[k] == null ? '' : d[k]).replace(',', '.'))` si es finito; si no, None."""
    v = d.get(k)
    x = camas.flotante("" if v is None else js.texto(v).replace(",", ".", 1))
    return x if math.isfinite(x) else None


def _r1(x: float):
    return camas.numero_js(camas.redondear(x * 10) / 10)


def recalcular(d: dict, antes: dict) -> dict:
    """_coordRecalcular: lo derivado de los valores corregidos, con la misma fisiología del celular."""
    pas, pad = _num(d, "KAP_PAS"), _num(d, "KAP_PAD")
    if pas is not None and pad is not None:
        d["KAP_PAM"] = camas.redondear((pas + 2 * pad) / 3)
    else:
        d.pop("KAP_PAM", None)
    ppl = _num(d, "VENT_PPL")
    peep = _num(d, "VENT_PEEP") if _num(d, "VENT_PEEP") is not None else _num(d, "VENT_EPAP")
    ap = _num(d, "VENT_AUTOPEEP") or 0
    if ppl is not None and peep is not None and ppl - (peep + ap) > 0:
        d["CALC_DP"] = _r1(ppl - (peep + ap))
    else:
        d.pop("CALC_DP", None)
    vt = _num(d, "VENT_VT")
    vt0 = camas.flotante(antes.get("VENT_VT")) if antes.get("VENT_VT") is not None else math.nan
    mlkg0 = camas.flotante(antes.get("CALC_ML_KG")) if antes.get("CALC_ML_KG") is not None else math.nan
    if vt is None:
        d.pop("CALC_ML_KG", None)
    elif math.isfinite(vt0) and vt0 > 0 and math.isfinite(mlkg0):
        d["CALC_ML_KG"] = _r1(mlkg0 * vt / vt0)   # el peso ideal es el mismo
    fr = _num(d, "VENT_FR")
    if "CALC_VOL_MIN" in d:
        if fr is not None and vt is not None:
            d["CALC_VOL_MIN"] = _r1(fr * vt / 1000)
        else:
            d.pop("CALC_VOL_MIN")
    if "CALC_TOBIN" in d:
        if fr is not None and vt:
            d["CALC_TOBIN"] = camas.redondear(fr / (vt / 1000))
        else:
            d.pop("CALC_TOBIN")
    return d


def _valor(regla, crudo):
    """El valor corregido ya validado, o un texto de error."""
    if crudo == "" or crudo is None:
        return None, None   # borrar un dato mal anotado
    if regla == "lista":
        val = js.recortar(js.texto(crudo))[:40]
        return (val, None) if _LISTA.match(val) else (None, "Elige una opción de la lista.")
    if isinstance(regla[0], str):
        val = js.recortar(js.texto(crudo)).lower()
        return (val, None) if val in regla else (None, "Elige una opción de la lista.")
    x = camas.flotante(js.texto(crudo).replace(",", ".", 1))
    if not math.isfinite(x):
        return None, "Escribe un número."
    if x < regla[0] or x > regla[1]:
        return None, f"Fuera de rango ({js.numero(regla[0])} a {js.numero(regla[1])})."
    return camas.numero_js(x), None


def corregir_valor(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordCorregirValorKaptus, bajo el candado de escritura del RCE."""
    return camas.con_candado("coordCorregirValorKaptus", lambda: _corregir_valor(datos, ahora, quien))


def _corregir_valor(datos: dict, ahora: datetime, quien: str) -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    id_ = s(datos.get("idControl"))
    fila = camas.buscar_completa("KAPTUS_CONTROLES", "ID_CONTROL", id_) if id_ else None
    if not fila:
        return err("Ese control no está en el RCE.", NO_ENCONTRADO)
    if s(fila.get("ESTADO")) == "anulado":
        return err("El control está anulado: restáuralo antes de corregirlo.", VALIDACION)
    c = datos.get("cambios")
    cambios = ({str(i): x for i, x in enumerate(c)} if isinstance(c, list) else c) if isinstance(c, (dict, list)) else {}
    campos = js.claves(cambios)
    if not campos or len(campos) > 6:
        return err("No hay nada que corregir.", VALIDACION)
    d = _parse(fila.get("DATOS_JSON"))
    antes = js.parse(js.stringify(d))
    corr = d["_corr"] if isinstance(d.get("_corr"), dict) else {}
    nuevos, previos = {}, {}
    # Todo se valida antes de escribir: un campo malo en medio deja el control como estaba (Diego tampoco escribe:
    # sale con el error antes de repoActualizar).
    for k in campos:
        regla = VALORES_EDITABLES.get(k)
        if not regla:
            return err("Ese dato no se corrige aquí.", VALIDACION)
        val, error = _valor(regla, cambios[k])
        if error:
            return err(error, VALIDACION)
        actual = d.get(k)
        if js.texto(actual) == js.texto(val):
            continue
        previos[k] = actual
        nuevos[k] = val
        orig = corr[k].get("a") if js.verdad(corr.get(k)) and isinstance(corr.get(k), dict) else actual
        if js.texto(orig) == js.texto(val):
            corr.pop(k, None)   # volvió a lo que mandó el celular
        else:
            corr[k] = {"a": orig, "f": g["firma"], "ts": fechas.ts(ahora)}
        if val is None:
            d.pop(k, None)
        else:
            d[k] = val
    if not nuevos:
        return ok({"idControl": id_, "sinCambios": True})
    recalcular(d, antes)
    if corr:
        d["_corr"] = corr
    else:
        d.pop("_corr", None)
    # La copia idéntica escondida (toque doble) dejaría de ser idéntica y aparecería con el valor viejo.
    _anular_gemelos(fila, id_, g["firma"], ahora)
    nuevo_json = js.stringify(d)
    repo.actualizar("KAPTUS_CONTROLES", "ID_CONTROL", id_, {"DATOS_JSON": nuevo_json})
    hora = s(fila.get("HORA_TOMA"))
    _marca(fila, fila.get("HORA_TOMA"), g["firma"], {
        "corrige": id_, "objeto": "control", "valores": js.stringify(nuevos)[:300],
        "antes": js.stringify(previos)[:300], "en": hora[:16], "motivo": "Corrección de valor"}, ahora)
    detalle = ", ".join(f"{k} {js.texto(previos[k])}→{js.texto(nuevos[k])}" for k in nuevos)[:200]
    _pulse_auditar(ahora, quien, g["firma"], "COORD_CORREGIR_VALOR",
                   f"{id_} · {hora} · cama {js.texto(fila.get('ID_CAMA'))} · {detalle}", fila)
    out = kaptus_lote.controles_de_filas([{**fila, "DATOS_JSON": nuevo_json}])[0]
    return ok({"idControl": id_, "control": out, "firma": g["firma"]})


# ---------------------------------------------------------------------------------------------------------------------
# COORD_ANULADOS (lectura)
# ---------------------------------------------------------------------------------------------------------------------

def _anulados_de_filas(kc: list, ke: list) -> dict:
    """_kaptusAnuladosDeFilas: lo anulado del episodio, cada uno con quién, cuándo y por qué (de su marca)."""
    por_obj = {}
    for f in ke:
        cod = s(f.get("CODIGO"))
        if cod not in ("CORRECCION", "ANULACION"):
            continue
        d = _parse(f.get("DATOS_JSON"))
        obj = js.texto(js.o(d.get("anula"), "") if cod == "ANULACION" else js.o(d.get("corrige"), ""))
        if not obj or (cod == "CORRECCION" and d.get("anula") is not True):
            continue
        ts = s(f.get("RECIBIDO_EN"))
        if obj not in por_obj or not js.menor(ts, por_obj[obj]["en"]):
            por_obj[obj] = {"motivo": s(d.get("motivo")), "firma": s(f.get("FIRMA")), "en": ts}
    controles = kaptus_lote.controles_de_filas([f for f in kc if s(f.get("ESTADO")) == "anulado"], con_anulados=True)
    for c in controles:
        c["anul"] = por_obj.get(c["ID_CONTROL"])
    vivos = [{**f, "ESTADO": ""} for f in ke if s(f.get("ESTADO")) == "anulado"
             and s(f.get("CODIGO")) not in ("CORRECCION", "ANULACION", "SUPERVISION_SUCCION")]
    eventos = kaptus_lote.eventos_de_filas(vivos)
    for x in eventos:
        x["anul"] = por_obj.get(x["ID_EVENTO"])
    return {"controles": controles, "eventos": eventos}


def anulados(datos: dict, ahora: datetime, entregados: list, quien: str = "") -> dict:
    """coordAnuladosEpisodio: exige la sesión (lo anulado no lo ve quien solo mira). Lectura: sin candado."""
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    pid = s(datos.get("pid"))
    if not pid:
        return err("Falta el episodio.", VALIDACION)
    kc = camas.leer_donde("KAPTUS_CONTROLES", "PATIENT_ID", pid)
    ke = camas.leer_donde("KAPTUS_EVENTOS", "PATIENT_ID", pid)
    gs = [x for x in camas.leer_donde("GSA_IMPORTADAS", "PATIENT_ID", pid) if js.texto(x.get("ESTADO")) == "anulado"]
    a = _anulados_de_filas(kc, ke)
    entregados.append(pid)
    return ok({"controles": a["controles"], "eventos": a["eventos"], "gsa": gs, "firma": g["firma"]})
