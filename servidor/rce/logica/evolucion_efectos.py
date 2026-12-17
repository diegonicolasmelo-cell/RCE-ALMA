"""Lo que un guardado de evolución deja fuera de EVOLUCIONES (commit de Diego 499358a):
`_guardarProcedimientosInterno` y `_clasificarProcedimiento` (svc_procedimientos.gs), `_timelineDelGuardado`
(svc_timeline.gs), `_evalDesdeEvolucion`, `_evalRegistrarInterno` y `_cultivoALaSerie` (svc_evaluaciones.gs) y
`_registrarReintubacion` / `_tiempoExtubado` (svc_evoluciones.gs). Todo corre dentro del candado de quien llama.

Diferencias deliberadas (revisión de seguridad del PR #51, en servidor/LEEME.md): un `repo.actualizar` que no encuentra
su fila lanza (`exigir`) y revierte el guardado; una evaluación corregida en el mismo turno reemplaza a la anterior
(la anterior queda ANULADA y su hito sale del timeline) en vez de sumar una segunda; `quitar_reintubacion` borra la
fila de REINTUBACIONES del turno cuando se re-guarda con EXT_REINTUB desmarcado."""
import re

from . import fechas, ids, js, rango, repo
from .camas import VALIDACION, _sincronizar_timeline_cama, completa, err, flotante, leer_donde
from .config import es_verdadero
from .evolucion_comun import exigir, s, ts_evento_turno

# --- Procedimientos -------------------------------------------------------------------------------------------------


def clasificar_procedimiento(nombre) -> str:
    n = js.texto(nombre).lower()
    if any(x in n for x in ("vía aérea", "tot", "tqt", "decanulación")):
        return "via_aerea"
    if any(x in n for x in ("ktm", "movilización", "marcha", "cicloergo", "verticalización", "rehabilitación")):
        return "kine"
    if any(x in n for x in ("instalación", "punción", "drenaje", "broncoscop", "sbt", "bdt")):
        return "procedimiento"
    return "general"


def guardar_procedimientos(id_evolucion, id_cama, patient_id, fecha, turno, lista, autor_email, *, ahora) -> None:
    pid = s(patient_id)
    borrar = []
    for fila, c in repo.leer_columnas("PROCEDIMIENTOS", ["ID_EVOLUCION", "PATIENT_ID"]):
        if js.texto(c.get("ID_EVOLUCION", "")) != js.texto(id_evolucion):
            continue
        pf = s(c.get("PATIENT_ID"))
        if pid and pf and pf != pid:
            continue
        borrar.append(fila)
    if borrar:
        repo.borrar_filas("PROCEDIMIENTOS", borrar)
    for nom in lista:
        nombre = js.recortar(s(nom))
        if not nombre:
            continue
        repo.insertar("PROCEDIMIENTOS", {
            "ID_PROC": ids.nuevo_uid("PROC", ahora), "ID_EVOLUCION": id_evolucion, "ID_CAMA": js.texto(id_cama),
            "PATIENT_ID": js.o(patient_id, ""), "FECHA": fecha, "TURNO": turno,
            "TIPO_PROC": clasificar_procedimiento(nombre), "NOMBRE_PROC": nombre, "DESCRIPCION": "",
            "AUTOR_EMAIL": js.o(autor_email, ""), "TIMESTAMP": fechas.ahora_ts(ahora)})


# --- Timeline -------------------------------------------------------------------------------------------------------

_V, _P, _K = "via_aerea", "procedimiento", "kine"
PROC_TO_HITO = {
    "INGRESO": ("ingreso", "Ingreso a UCI"), "INTUBACIÓN": (_V, "Intubación orotraqueal"),
    "PVE": (_V, "PVE (Prueba de Ventilación Espontánea)"), "EXTUBACIÓN C/PROTOCOLO": (_V, "Extubación c/protocolo"),
    "EXTUBACIÓN S/PROTOCOLO": (_V, "Extubación s/protocolo"), "AUTOEXTUBACIÓN": (_V, "Autoextubación"),
    "EXTUBACIÓN ACCIDENTAL": (_V, "Extubación accidental"), "REINTUBACIÓN": (_V, "Reintubación"),
    "DESVINCULACIÓN": (_V, "Desvinculación de VM"), "CAMBIO TOT": (_V, "Cambio de TOT"), "TQT": (_V, "Traqueostomía"),
    "CAMBIO TQT": (_V, "Cambio de TQT"), "DECANULACIÓN": (_V, "Decanulación"), "RECANULACIÓN": (_V, "Recanulación"),
    "PRONO": (_P, "Decúbito prono"), "SUPINO": (_P, "Decúbito supino"), "IMAGENOLOGÍA": (_P, "Imagenología"),
    "CULTIVO DE SECRECIONES": (_P, "Cultivo de secreciones"), "ECOGRAFÍA": (_P, "Ecografía"),
    "TEST APNEA": (_P, "Test de apnea"), "PABELLÓN": (_P, "Traslado a pabellón"),
    "RCP": ("general", "Reanimación cardiopulmonar (RCP)"), "FALLECE": ("egreso", "Fallece"),
    "ASISTENCIA EN PROCEDIMIENTO MÉDICO": (_P, "Asistencia en procedimiento médico"),
    "EDUCACIÓN A USUARIO/FAMILIA": (_K, "Educación a usuario/familia"),
    "EVALUACIÓN INTERMEDIA": (_K, "Evaluación kinésica intermedia"), "PCR COVID": (_P, "PCR COVID"),
    "Hito Motor 1": (_K, "Hito Motor 1 — Sedestación borde de cama"),
    "Hito Motor 2": (_K, "Hito Motor 2 — Bipedestación asistida"),
    "Hito Motor 3": (_K, "Hito Motor 3 — Marcha asistida"),
    "Hito Motor 4": (_K, "Hito Motor 4 — Marcha autónoma corta"),
    "Hito Motor 5": (_K, "Hito Motor 5 — Marcha autónoma extendida"),
    "IMT": (_K, "IMT (entrenamiento muscular inspiratorio)"), "EMS": (_K, "Electroestimulación muscular"),
}
_TIPOS_AUTO = ("via_aerea", "procedimiento", "kine", "general", "nota")
_SIGLAS = set(("RCP TQT TOT VNI CNAF VM VMI VMNI PCR COVID NAVM HEPA HME SDRA EPOC UCI GSA PVE IMT EMS KTM KTR MRC FSS "
               "CPAX APK RHB DVA BNM SAS TEC HIC HSA EPA PAFI FILMARRAY ECMO VAFO NRC OAF BPAP CPAP TAC ECG PIM PEM "
               "FEM S5Q").split(" "))


def proc_clave_hito(proc) -> str:
    k = js.recortar(s(proc)).upper()
    k = re.sub(r"\s+[0-9]{1,2}:[0-9]{2}\s*HRS?$", "", k, count=1)
    k = re.sub(r"\s+[0-9]+\s+CICLOS?$", "", k, count=1)
    return "SUPINO" if k in ("SUPINACIÓN", "SUPINACION") else k


def proc_label_generico(proc) -> str:
    t = js.recortar(s(proc))
    if not t or t != t.upper():
        return t

    def palabra(w):
        limpio = re.sub(r"[^A-ZÁÉÍÓÚÑ0-9]", "", w)
        if re.search(r"[0-9]", w) or limpio in _SIGLAS:
            return w
        return w[:1] + w[1:].lower()
    return " ".join(palabra(w) for w in t.split(" "))


def _datos_json(d) -> str:
    if not js.verdad(d):
        return ""
    return d if isinstance(d, str) else js.stringify(d)


def timeline_del_guardado(id_cama, fecha, turno, procs, autor, autor_email, patient_id, hitos_extra, datos_por_proc,
                          *, ahora) -> str:
    id_ = js.texto(id_cama)
    todos = [(f, completa("TIMELINE", c)) for f, c in repo.leer_con_fila("TIMELINE")]
    pid_ep = s(patient_id)

    def del_turno_auto(h):
        if not (js.texto(h["ID_CAMA"]) == id_ and js.texto(h["FECHA"]) == js.texto(fecha) and h["TURNO"] == turno
                and h["TIPO"] in _TIPOS_AUTO):
            return False
        hp = s(h["PATIENT_ID"])
        return not pid_ep or not hp or hp == pid_ep

    borrar = [f for f, h in todos if del_turno_auto(h)]
    if borrar:
        repo.borrar_filas("TIMELINE", borrar)
    sobreviven = [h for _, h in todos if not del_turno_auto(h)]
    pid = s(patient_id)

    def es_ingreso(h):
        if js.texto(h["TIPO"]) != "ingreso":
            return False
        if pid:
            return s(h["PATIENT_ID"]) == pid
        return js.texto(h["ID_CAMA"]) == id_ and js.texto(h["FECHA"]) == js.texto(fecha)
    hay_ingreso = any(es_ingreso(h) for h in sobreviven)
    anexos = {}
    for h in sobreviven:
        if js.texto(h["TIPO"]) != "anexo" or js.texto(h["ID_CAMA"]) != id_ or js.texto(h["FECHA"]) != js.texto(fecha) \
                or h["TURNO"] != turno:
            continue
        t = s(h["TEXTO"])
        anexos[t] = anexos.get(t, 0) + 1

    def descontar(proc):
        pref = "🔧 " + s(proc)
        for t in anexos:
            if anexos[t] > 0 and t.startswith(pref):
                anexos[t] -= 1
                return True
        return False

    nuevos = []
    puesto = [hay_ingreso]

    def agregar(h):
        if js.texto(h.get("tipo")) == "ingreso":
            if puesto[0]:
                return
            puesto[0] = True
        nuevos.append({
            "ID_HITO": ids.nuevo_uid("HITO", ahora), "ID_CAMA": id_, "PATIENT_ID": js.o(h.get("patientId"), patient_id, ""),
            "FECHA": js.o(h.get("fecha"), fecha), "TURNO": js.o(h.get("turno"), turno), "TIPO": js.o(h.get("tipo"), "general"),
            "TEXTO": js.o(h.get("texto"), ""), "AUTOR": js.o(h.get("autor"), autor, ""),
            "AUTOR_EMAIL": js.o(h.get("autorEmail"), autor_email, ""), "TIMESTAMP": fechas.ahora_ts(ahora),
            "DATOS_JSON": _datos_json(h.get("datos"))})

    for h in hitos_extra:
        agregar(h)
    for proc in procs:
        if descontar(proc):
            continue
        clave = proc_clave_hito(proc)
        tipo, label = PROC_TO_HITO.get(clave) or ("procedimiento", proc_label_generico(proc))
        if not label:
            continue
        agregar({"tipo": tipo, "texto": label, "datos": (datos_por_proc or {}).get(clave)})
    for h in nuevos:
        repo.insertar("TIMELINE", h)
    cama = [h for _, h in todos if js.texto(h["ID_CAMA"]) == id_ and not del_turno_auto(h)
            and (not pid_ep or not s(h["PATIENT_ID"]) or s(h["PATIENT_ID"]) == pid_ep)] + nuevos
    cama.sort(key=lambda h: js.texto(h["TIMESTAMP"]), reverse=True)   # estable: los empates quedan en su orden
    return js.stringify(cama[:30])


def quitar_hitos_anulados(id_cama, patient_id, fecha, turno, procs_quitados) -> list:
    """ANULAR_EVENTO (diferencia deliberada, revisión del PR #51): Diego deja en el timeline los hitos del evento
    anulado. Aquí se borran de TIMELINE los hitos automáticos que el guardado sacó de esos procedimientos: misma cama,
    mismo paciente (PATIENT_ID igual, nunca vacío), misma fecha y turno, tipo automático y el TEXTO exacto de
    PROC_TO_HITO. Si para un procedimiento hay MÁS hitos que veces que figuraba en PROC_JSON (otro origen escribió uno
    igual), no se puede saber cuál es el del evento: esos se dejan. Luego se rehace CAMAS_ESTADO.TIMELINE_JSON con los
    hitos del episodio (sin tragar el error). Devuelve los textos borrados (para la copia en AUDIT_LOG)."""
    id_, pid = js.texto(id_cama), s(patient_id)
    if not pid or not procs_quitados:
        return []
    esperados = {}
    for proc in procs_quitados:
        par = PROC_TO_HITO.get(proc_clave_hito(proc))
        if par:
            esperados[par] = esperados.get(par, 0) + 1
    if not esperados:
        return []
    candidatos = {}
    for fila, c in repo.leer_con_fila("TIMELINE"):
        h = completa("TIMELINE", c)
        if (js.texto(h["ID_CAMA"]) != id_ or s(h["PATIENT_ID"]) != pid or js.texto(h["FECHA"])[:10] != js.texto(fecha)
                or js.texto(h["TURNO"]) != js.texto(turno)):
            continue
        par = (js.texto(h["TIPO"]), s(h["TEXTO"]))
        if par in esperados:
            candidatos.setdefault(par, []).append(fila)
    borrar, textos = [], []
    for par, filas in candidatos.items():
        if len(filas) <= esperados[par]:
            borrar.extend(filas)
            textos.extend([par[1]] * len(filas))
    if not borrar:
        return []
    repo.borrar_filas("TIMELINE", borrar)
    hitos = [h for h in leer_donde("TIMELINE", "ID_CAMA", id_)
             if not s(h["PATIENT_ID"]) or s(h["PATIENT_ID"]) == pid]
    hitos.sort(key=lambda h: js.texto(h["TIMESTAMP"]), reverse=True)
    exigir(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_, {"TIMELINE_JSON": js.stringify(hitos[:30])}),
           "la cama " + id_)
    return textos


# --- Evaluaciones ---------------------------------------------------------------------------------------------------

EVAL_SERIE = {
    "MRC": {"ult": "ULT_MRC", "fecha": "ULT_MRC_FECHA", "firma": "ULT_MRC_FIRMA", "max": 60},
    "FSS": {"ult": "ULT_FSS", "fecha": "ULT_FSS_FECHA", "firma": "ULT_FSS_FIRMA", "max": 35},
    "PIM": {"ult": "ULT_PIM", "fecha": "ULT_PIM_FECHA", "firma": "ULT_PIM_FIRMA"},
    "DINAMO": {"ult": "ULT_DINAMO"}, "CPAX": {"max": 50}, "PEM": {}, "FEM": {}, "ECO": {}, "DEGLUCION": {}, "CULTIVO": {},
}
_NOMBRE = {"MRC": "MRC-ss", "FSS": "FSS-ICU", "CPAX": "CPAx", "PIM": "Pimáx", "PEM": "PEM", "FEM": "FEM",
           "DINAMO": "Dinamometría", "ECO": "Ecografía", "DEGLUCION": "Deglución", "CULTIVO": "Cultivo"}


def eval_del_episodio(pid) -> list:
    if not js.verdad(pid):
        return []
    filas = [e for e in leer_donde("EVALUACIONES", "PATIENT_ID", js.texto(pid)) if not es_verdadero(e["ANULADA"])]
    return sorted(filas, key=lambda e: (js.texto(e["FECHA"]), js.texto(e["TIMESTAMP"])))


def _eval_registrar(d: dict, ctx: dict, *, ahora) -> bool:
    """_evalRegistrarInterno con lo que manda _evalDesdeEvolucion. True si registró."""
    id_cama = js.recortar(s(d["idCama"]))
    escala = d["escala"]
    total = js.recortar(js.texto(d["total"]))
    if not id_cama or (total == "" and escala != "CULTIVO"):
        return False
    mx = EVAL_SERIE[escala].get("max")
    if mx is not None:
        n = flotante(total.replace(",", ".", 1))
        if n != n or n < 0 or n > mx:
            return False
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
    if cama is None:
        return False
    pid = s(cama.get("PATIENT_ID"))
    if not pid:
        return False
    firma = js.recortar(s(js.o(d.get("firma"), ctx.get("firma"))))
    if len(firma) > 15 or "\n" in firma:
        firma = ""
    items = d.get("items")
    items = items if isinstance(items, str) else (js.stringify(items) if js.verdad(items) else "")
    fila = {"ID_EVAL": ids.nuevo_uid("EVAL", ahora), "PATIENT_ID": pid, "ID_CAMA": id_cama, "FECHA": d["fecha"],
            "TURNO": d["turno"], "ESCALA": escala, "TOTAL": total, "ITEMS_JSON": js.o(items, ""), "FIRMA": firma,
            "ORIGEN": "turno", "ID_EVOLUCION": js.texto(d["idEvolucion"]), "ANULADA": False,
            "TIMESTAMP": fechas.ahora_ts(ahora)}
    repo.insertar("EVALUACIONES", fila)
    serie = [e for e in eval_del_episodio(pid) if e["ESCALA"] == escala and not rango.fuera(cama, e["FECHA"], None, ahora)]
    if serie and serie[-1]["ID_EVAL"] == fila["ID_EVAL"]:
        defn, campos = EVAL_SERIE[escala], {}
        if "ult" in defn:
            campos[defn["ult"]] = total
        if "fecha" in defn:
            campos[defn["fecha"]] = fila["FECHA"]
        if "firma" in defn:
            campos[defn["firma"]] = firma
        if campos:
            exigir(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, campos), "la cama " + id_cama)
    fila_hito = {
        "ID_HITO": ids.nuevo_uid("HITO", ahora), "ID_CAMA": id_cama, "PATIENT_ID": pid, "FECHA": d["fecha"],
        "TURNO": d["turno"], "TIPO": "evaluacion",
        "TEXTO": "📐 " + _NOMBRE.get(escala, escala) + " " + total + (f" ({firma})" if firma else ""),
        "AUTOR": firma, "AUTOR_EMAIL": js.o(ctx.get("email"), ""), "TIMESTAMP": fechas.ahora_ts(ahora),
        "DATOS_JSON": js.stringify({"escala": escala, "total": total, "firma": firma, "fecha": d["fecha"]})}
    repo.insertar("TIMELINE", fila_hito)
    _sincronizar_timeline_cama(id_cama)
    return True


def _eval_reemplazada(e: dict) -> None:
    """La evaluación que una corrección del mismo turno deja atrás: ANULADA (no se borra) y su hito fuera."""
    exigir(repo.actualizar("EVALUACIONES", "ID_EVAL", js.texto(e["ID_EVAL"]), {"ANULADA": True}), "la evaluación")

    def es_su_hito(h):
        if js.texto(h["TIPO"]) != "evaluacion" or js.texto(h["ID_CAMA"]) != js.texto(e["ID_CAMA"]) \
                or s(h["PATIENT_ID"]) != s(e["PATIENT_ID"]) or js.texto(h["FECHA"]) != js.texto(e["FECHA"]) \
                or js.texto(h["TURNO"]) != js.texto(e["TURNO"]):
            return False
        try:
            dj = js.parse(s(h["DATOS_JSON"]) or "{}")
        except ValueError:
            return False
        return isinstance(dj, dict) and dj.get("escala") == e["ESCALA"] and js.texto(dj.get("total")) == js.texto(e["TOTAL"])
    filas = [f for f, h in repo.leer_con_fila("TIMELINE") if es_su_hito(completa("TIMELINE", h))]
    if filas:
        repo.borrar_filas("TIMELINE", filas[:1])


_AUSENTE = object()


def _arr(evo, claves):
    """Un arreglo de JS con valores que pueden faltar: undefined se escribe null en JSON."""
    return [evo.get(k) for k in claves]


def _obj(evo, pares):
    """Un objeto de JS: una llave cuyo valor es undefined no se escribe."""
    return {n: evo[k] for n, k in pares if k in evo}


def _pares(evo) -> list:
    """(escala, total, ítems) de cada evaluación que trae el formulario."""
    mrc = {"D": _arr(evo, [f"EVAL_MRC_D{i}" for i in range(1, 7)]), "I": _arr(evo, [f"EVAL_MRC_I{i}" for i in range(1, 7)])}
    eco = _obj(evo, (("cuadD", "EVAL_T_CUAD_D"), ("cuadI", "EVAL_T_CUAD_I"), ("heckmatt", "EVAL_T_HECKMATT"),
                     ("fedD", "EVAL_T_FED_D"), ("fedI", "EVAL_T_FED_I"), ("excD", "EVAL_T_EXC_D"),
                     ("excI", "EVAL_T_EXC_I"), ("hallazgos", "EVAL_T_HALLAZGOS")))
    return [("MRC", evo.get("EVAL_T_MRC"), mrc),
            ("FSS", evo.get("EVAL_T_FSS"), _arr(evo, [f"EVAL_FSS_IT{i}" for i in range(1, 6)])),
            ("CPAX", evo.get("CPAX_TOTAL"), _arr(evo, [f"CPAX_IT{i}" for i in range(1, 11)])),
            ("PIM", evo.get("EVAL_T_PIM"), None), ("PEM", evo.get("EVAL_T_PEM"), None),
            ("FEM", evo.get("EVAL_T_FEM"), None), ("DINAMO", evo.get("EVAL_T_DINAMO"), None),
            ("ECO", evo.get("EVAL_T_GROSOR"), eco), ("DEGLUCION", evo.get("EVAL_DEGLUCION"), None)]


def _puntaje(total) -> "float | str":
    """El total como número («48,0» es 48); si no es un número, su texto."""
    t = js.texto("" if total is None else total)
    n = flotante(t.replace(",", ".", 1))
    return t if n != n else n


def _ya_registrada(evo, escala, total, id_evolucion, pid, fecha) -> tuple:
    """(¿ya está?, las vigentes de esta evolución y escala): con el mismo valor, aquí o desde el celular, no se repite."""
    mias = [e for e in leer_donde("EVALUACIONES", "ID_EVOLUCION", js.texto(id_evolucion))
            if e["ESCALA"] == escala and not es_verdadero(e["ANULADA"])
            # ID_EVOLUCION es cama + turno: tras un alta lo repite quien ingresa después. Solo las de ESTE paciente.
            and (not s(pid) or s(e["PATIENT_ID"]) in ("", s(pid)))]
    # Diego 7.31: el MISMO valor que el celular ya midió ese día para este episodio no se repite (es del celular).
    return (any(js.texto(e["TOTAL"]) == js.texto(total) for e in mias)
            or eval_ya_del_celular(pid, escala, total, fecha)
            or bool(_retirada_del_celular(pid, escala, total, fecha))), mias


def _retirada_del_celular(pid, escala, total, fecha) -> str:
    """'anulada' o 'corregida' si ese valor es el de una medición del celular de ese día que ya no vale ahí: se anuló o se le
    cambió el día. El formulario se había rellenado con ella; guardarlo de nuevo no la revive (Diego, 17-dic-2026)."""
    from .kaptus_lote import medicion_de_evento
    if not js.verdad(pid) or escala not in ("MRC", "FSS"):   # las que el celular lleva a la tarjeta; el resto, como Diego
        return ""
    dia, valor = js.texto(fecha)[:10], flotante(js.texto(total).replace(",", ".", 1))
    for f in leer_donde("KAPTUS_EVENTOS", "PATIENT_ID", js.texto(pid)):
        m = medicion_de_evento(f)
        if m and m["escala"] == escala and m["n"] == valor and dia in m["fechas"] and (m["anulada"] or m["FECHA"] != dia):
            return "anulada" if m["anulada"] else "corregida"
    return ""


def evaluaciones_fuera_de_rango(evo, cama, id_evolucion, fecha, turno, *, ahora) -> "dict | None":
    """El rechazo si la evolución trae evaluaciones NUEVAS de un turno fuera de la hospitalización, antes de escribir. Lo ya
    registrado no traba el re-guardado. La evolución de ingreso vale también en el turno anterior a la hora escrita: suele
    escribirse tarde y la hora de ingreso puede ser la del guardado."""
    cual = rango.fuera(cama, fecha, turno, ahora, de_ingreso=es_verdadero(evo.get("ES_INGRESO")))
    if not cual:
        return None
    pid = s(evo.get("PATIENT_ID"))
    nuevas = [_NOMBRE[e] for e, total, _ in _pares(evo)
              if total is not None and js.recortar(js.texto(total)) != ""
              and not _ya_registrada(evo, e, total, id_evolucion, pid, fecha)[0]]
    if _cultivo_nuevo(evo, pid, id_evolucion):
        nuevas.append(_NOMBRE["CULTIVO"])
    if not nuevas:
        return None
    return err(rango.motivo_fuera(cama, "Esta evolución trae evaluaciones (" + ", ".join(nuevas) + ") y", fecha, turno, cual),
               VALIDACION)


def eval_desde_evolucion(evo, id_cama, id_evolucion, ctx, *, ahora) -> str:
    """Las evaluaciones del formulario a la serie. Devuelve el aviso de las que no se registraron ('' = ninguna)."""
    firma = s(js.o(evo.get("PLAN_FIRMA_KINE"), ctx.get("firma")))
    fecha = js.texto(js.o(evo.get("FECHA"), fechas.hoy(ahora)))
    turno = js.texto(js.o(evo.get("TURNO"), "Dia"))
    pid_cel = s(evo.get("PATIENT_ID"))
    if not pid_cel:
        pid_cel = s((repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama)) or {}).get("PATIENT_ID"))
    retiradas = []
    for escala, total, items in _pares(evo):
        if total is None or (isinstance(total, str) and total == ""):
            continue
        ya, mias = _ya_registrada(evo, escala, total, id_evolucion, pid_cel, fecha)
        if ya:
            if not eval_ya_del_celular(pid_cel, escala, total, fecha) and not any(
                    js.texto(e["TOTAL"]) == js.texto(total) for e in mias):
                como = _retirada_del_celular(pid_cel, escala, total, fecha)
                if como:
                    retiradas.append(f"{_NOMBRE[escala]} {js.texto(total)} ("
                                     + ("se anuló" if como == "anulada" else "se cambió a otra fecha") + ")")
            # Corregida al valor del celular: lo que esta evolución había registrado antes ya no dice eso, y sin esto seguiría
            # vigente y, por ser más nuevo, volvería a la tarjeta.
            atras = [e for e in mias if _puntaje(e["TOTAL"]) != _puntaje(total)]   # «48» y «48,0» son el mismo
            for e in atras:
                _eval_reemplazada(e)
            if atras:
                _sincronizar_timeline_cama(id_cama)
            continue
        d = {"idCama": id_cama, "escala": escala, "total": total, "items": items, "firma": firma,
             "fecha": fecha, "turno": turno, "idEvolucion": id_evolucion}
        if _eval_registrar(d, ctx, ahora=ahora) and mias:
            for e in mias:
                _eval_reemplazada(e)
            _sincronizar_timeline_cama(id_cama)
    _cultivo_a_la_serie(evo, id_cama, id_evolucion, firma, fecha, turno, ctx, ahora=ahora)
    from .kaptus_lote import refrescar_escalas
    refrescar_escalas(pid_cel, ahora=ahora)   # la cama se escribió con lo del formulario: manda la última vigente
    return ("Esta evolución trae " + ", ".join(retiradas) + ", de una medición retirada en el celular: no se registró para este día, y la "
            "tarjeta sigue con la última vigente. Bórralo de la evolución o, si lo mediste de nuevo, regístralo otra vez en el celular.") if retiradas else ""


def eval_ya_del_celular(pid, escala, total, fecha) -> bool:
    """_evalYaDelCelular (Diego 0b22283, 7.31): ¿un evento EVALUACION vigente del celular de este episodio, ese día,
    trae esta escala con este mismo valor? (parseFloat de los dos, con la coma como punto)."""
    from .evaluaciones import eval_escala
    if not js.verdad(pid):
        return False
    dia = js.texto(fecha)[:10]
    valor = flotante(js.texto(total).replace(",", ".", 1))
    for f in leer_donde("KAPTUS_EVENTOS", "PATIENT_ID", js.texto(pid)):
        if s(f.get("CODIGO")) != "EVALUACION" or s(f.get("ESTADO")) == "anulado" or s(f.get("FECHA"))[:10] != dia:
            continue
        try:
            d = js.parse(s(f.get("DATOS_JSON")) or "{}")
        except ValueError:
            continue
        if d is None:   # JSON.parse('null').escala lanza: el try/catch de Diego responde false
            return False
        if not isinstance(d, dict):
            continue
        n = flotante(js.texto(d["total"]).replace(",", ".", 1) if "total" in d else "undefined")
        if eval_escala(d.get("escala")) == escala and n == valor:   # NaN nunca es igual (como ===)
            return True
    return False


def _lista_json(x) -> list:
    try:
        a = js.parse(s(x) or "[]")
    except ValueError:
        return []
    return [y for y in a if js.verdad(y)] if isinstance(a, list) else []


def _resultado_cultivo(evo) -> str:
    return js.o(js.recortar(s(evo.get("EX_CULT_RESULTADO"))),
                ", ".join(js.texto(x) for x in _lista_json(evo.get("MUE_RESULTADOS_JSON"))))


def _cultivo_nuevo(evo, pid, id_evolucion) -> bool:
    """¿`_cultivo_a_la_serie` agregaría un cultivo? (completar uno pendiente o ya anotado no es agregar)."""
    serie = [e for e in eval_del_episodio(pid) if e["ESCALA"] == "CULTIVO"]
    if es_verdadero(evo.get("MUE_REALIZADAS")):
        return not any(js.texto(e["ID_EVOLUCION"]) == js.texto(id_evolucion) for e in serie)
    res = _resultado_cultivo(evo)
    return bool(res) and not any(js.texto(e["TOTAL"]) == "pendiente" for e in serie) \
        and not (serie and js.texto(serie[-1]["TOTAL"]) == res)


def _cultivo_a_la_serie(evo, id_cama, id_evolucion, firma, fecha, turno, ctx, *, ahora) -> None:
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama)) or {}
    pid = s(js.o(cama.get("PATIENT_ID"), evo.get("PATIENT_ID")))
    if not pid:
        return
    res = _resultado_cultivo(evo)
    serie = [e for e in eval_del_episodio(pid) if e["ESCALA"] == "CULTIVO"]
    base = {"idCama": id_cama, "escala": "CULTIVO", "firma": firma, "fecha": fecha, "turno": turno,
            "idEvolucion": id_evolucion}
    if es_verdadero(evo.get("MUE_REALIZADAS")):
        det = {"tipos": _lista_json(evo.get("MUE_TIPOS_JSON")), "hora": s(evo.get("MUE_HORA_TOMA")),
               "conATB": es_verdadero(evo.get("MUE_CON_ATB")), "objetivo": s(evo.get("RESP_CULT_OBJ"))}
        mia = next((e for e in serie if js.texto(e["ID_EVOLUCION"]) == js.texto(id_evolucion)), None)
        total = res or "pendiente"
        if mia is None:
            _eval_registrar({**base, "total": total, "items": det}, ctx, ahora=ahora)
        elif js.texto(mia["TOTAL"]) != total or s(mia["ITEMS_JSON"]) != js.stringify(det):
            exigir(repo.actualizar("EVALUACIONES", "ID_EVAL", js.texto(mia["ID_EVAL"]),
                                   {"TOTAL": total, "ITEMS_JSON": js.stringify(det)}), "la evaluación")
        return
    if not res:
        return
    pend = [e for e in serie if js.texto(e["TOTAL"]) == "pendiente"]
    if pend:
        p = pend[-1]
        try:
            it = js.parse(s(p["ITEMS_JSON"]) or "{}")
            it = it if isinstance(it, dict) else {}
        except ValueError:
            it = {}
        it["resultadoFecha"], it["resultadoFirma"] = fecha, firma
        exigir(repo.actualizar("EVALUACIONES", "ID_EVAL", js.texto(p["ID_EVAL"]),
                               {"TOTAL": res, "ITEMS_JSON": js.stringify(it)}), "la evaluación")
        return
    if serie and js.texto(serie[-1]["TOTAL"]) == res:
        return
    _eval_registrar({**base, "total": res, "items": {"sinToma": True}}, ctx, ahora=ahora)


# --- Reintubación ---------------------------------------------------------------------------------------------------

def _tiempo_extubado(evo, id_cama, fecha, turno, evos) -> str:
    try:
        hora_re = js.o(evo.get("REINTUB_HORA"), evo.get("EXT_HORA"), "")
        if not js.verdad(hora_re):
            return ""
        ts_re = ts_evento_turno(fecha, turno, hora_re)
        ts_ext = (ts_evento_turno(fecha, turno, evo.get("EXT_HORA"))
                  if (es_verdadero(evo.get("EXT_OCURRIO")) and js.verdad(evo.get("EXT_HORA"))) else "")
        if not ts_ext:
            cand = [e for e in evos if es_verdadero(e.get("EXT_OCURRIO")) and js.verdad(e.get("EXT_HORA"))
                    and js.texto(e.get("PATIENT_ID")) == s(evo.get("PATIENT_ID"))
                    and js.texto(e.get("TURNO_KEY")) <= s(evo.get("TURNO_KEY"))]
            cand.sort(key=lambda e: js.texto(e.get("TURNO_KEY")), reverse=True)
            if cand:
                from .camas import stat_iso
                ts_ext = ts_evento_turno(stat_iso(cand[0].get("FECHA")), cand[0].get("TURNO"), cand[0].get("EXT_HORA"))
        if not ts_ext:
            return ""
        h = fechas.horas_entre_ts(ts_ext, ts_re)
        return "" if h == "" else js.numero(h) + " h"
    except Exception:  # noqa: BLE001 — como Diego: sin tiempo, '' y sigue
        return ""


def registrar_reintubacion(evo, id_cama, id_evolucion, fecha, turno, ctx, evos, *, ahora) -> None:
    id_r = id_evolucion + "_REINTUB"
    fila = {"ID_REINTUB": id_r, "PATIENT_ID": js.o(evo.get("PATIENT_ID"), ""), "TIMESTAMP": fechas.ahora_ts(ahora),
            "FECHA": fecha, "TURNO": turno, "ID_CAMA": js.texto(id_cama), "ID_EVOLUCION": id_evolucion,
            "NOMBRE": js.o(evo.get("PAC_NOMBRE"), ""), "COD_PACIENTE": js.o(evo.get("PAC_COD"), ""),
            "DIAGNOSTICO": js.o(evo.get("PAC_DIAGNOSTICO"), ""), "TIPO_DESVINCULACION": js.o(evo.get("EXT_TIPO"), ""),
            "MOTIVO": js.o(evo.get("EXT_REINTUB_RAZ"), ""),
            "SOPORTE_PREVIO": js.o(evo.get("REINTUB_SOP_PREV"), evo.get("EXT_PE_SOP"), ""),
            "TIEMPO_EXTUBADO": _tiempo_extubado(evo, id_cama, fecha, turno, evos),
            "HORA_REINTUBACION": js.o(evo.get("REINTUB_HORA"), evo.get("EXT_HORA"), ""),
            "KINESIOLOGO": js.o(evo.get("PLAN_FIRMA_KINE"), ""), "AUTOR_EMAIL": js.o(ctx.get("email"), "")}
    repo.upsert("REINTUBACIONES", "ID_REINTUB", fila)


def quitar_reintubacion(id_evolucion) -> int:
    """La fila de REINTUBACIONES de este turno, si el re-guardado ya no marca la reintubación."""
    return repo.borrar("REINTUBACIONES", "ID_REINTUB", js.texto(id_evolucion) + "_REINTUB")
