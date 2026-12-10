"""Escritura de la evolución del turno: porte de `guardarEvolucion` y `anularEvento` (v2/svc_evoluciones.gs, commit de
Diego 499358a), con `_ubicarFilaGuardado`, `_ubicarEvolucionDeTurno`, `_pronoSellarCiclo` y `_pronoAbiertoTS`.

Todo corre bajo `con_candado`: la evolución, la cama, los procedimientos, el timeline, las evaluaciones, la
reintubación y la notificación se guardan todas o ninguna (en Apps Script lo que alcanzó a escribirse antes de un
error quedaba). A EVOLUCIONES se escriben solo las columnas de la hoja (como `esquemaObjetoAFila`): las llaves del
payload que no son columnas no se guardan."""
import logging
import re

from django.db import transaction

from rce import esquema
from rce.enrutador import ALIAS
from tens.formato import cortar_utf16, largo_utf16

from . import coordinacion, fechas, ids, js, repo
from .camas import (INTERNO, VALIDACION, calcular_pi, cod_unico, completa, con_candado, dias_vm_reloj, err, flotante,
                    generar_cod_paciente, leer_donde, ok, stat_iso)
from .config import es_verdadero
from .evolucion_comun import (EVO, cama_completa, calcular_respiratorio, disp_aplicar_ultima_edicion, disp_orig_de,
                              evolucion_previa, ingreso_escrito, ktm_cantidad, s, sync_cama_desde_evolucion,
                              ts_evento_turno, ts_fecha, ts_hora, validar_payload_evolucion, validar_transicion_va,
                              vm_por_horas)
from .evolucion_efectos import eval_desde_evolucion, guardar_procedimientos, registrar_reintubacion, timeline_del_guardado
from .kaptus_lote import controles_del_turno
from .notificaciones import notif_registrar
from .texto_clinico import generar_texto_evolucion

registro_log = logging.getLogger("rce")

_KTM_TRIO = ("KTM_REALIZADA", "KTM_SUSPENDIDA", "KTM_NO_REALIZADA")
_KTM_SATELITES = ("KTM_NO_RAZON", "KTM_NO_COMENTARIO", "KTM_CONTRA_TIPO", "KTM_CONTRA_CAT", "KTM_CONTRA_RAZON",
                  "KTM_CONTRA_MANUAL", "KTM_NIVEL_KTR", "KTM_ASISTENCIA", "KTM_TIEMPO_MIN", "KTM_CANT")
_FECHA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _celdas_evo(evo: dict) -> dict:
    """La fila de EVOLUCIONES: solo columnas de la hoja; un objeto o lista del payload se guarda como JSON."""
    hoja = esquema.hoja(EVO)
    return {k: (js.stringify(x) if isinstance(x, (dict, list)) else ("" if x is None else x))
            for k, x in evo.items() if hoja.tiene(k)}


def _escribir_evo(fila, evo) -> str:
    if fila is None:
        repo.insertar(EVO, _celdas_evo(evo))
        return "crear"
    repo.escribir_fila(EVO, fila, _celdas_evo(evo))
    return "actualizar"


def _ubicar_fila_guardado(id_cama: str, turno_key: str, pid_cama: str) -> dict:
    base = f"CAMA_{id_cama}_{turno_key}"
    cands = []
    for fila, c in repo.leer_columnas(EVO, ["ID_EVOLUCION", "ID_CAMA", "PATIENT_ID", "TURNO_KEY"]):
        if js.recortar(js.texto(c.get("ID_CAMA", ""))) != id_cama or js.recortar(js.texto(c.get("TURNO_KEY", ""))) != turno_key:
            continue
        cands.append({"fila": fila, "id": js.recortar(js.texto(c.get("ID_EVOLUCION", ""))),
                      "pid": js.recortar(s(c.get("PATIENT_ID")))})
    if not cands:
        return {"fila": None, "id": base}
    pid = js.recortar(pid_cama)
    if pid:
        mias = [x for x in cands if x["pid"] == pid]
        if len(mias) > 1:
            return {"ambigua": True}
        if mias:
            return {"fila": mias[0]["fila"], "id": mias[0]["id"]}
        legacy = next((x for x in cands if not x["pid"]), None)
        if legacy:
            return {"fila": legacy["fila"], "id": legacy["id"]}
        return {"fila": None, "id": base + "~" + cortar_utf16(pid.replace("-", ""), 8), "ajena": True}
    por_clave = next((x for x in cands if x["id"] == base), cands[0])
    return {"fila": por_clave["fila"], "id": por_clave["id"]}


def _prono_abierto_ts(turno_key, evos) -> str:
    objetivo = s(turno_key)
    previas = sorted((e for e in evos if s(e.get("TURNO_KEY")) and (not objetivo or s(e.get("TURNO_KEY")) < objetivo)),
                     key=lambda e: js.texto(e.get("TURNO_KEY")))
    abierto = ""
    for e in previas:
        if es_verdadero(e.get("RESP_PRONO_EVENTO")) and js.verdad(e.get("PRONO_INICIO_TS")):
            abierto = js.texto(e["PRONO_INICIO_TS"])
        if es_verdadero(e.get("RESP_SUPINO_EVENTO")):
            abierto = ""
    return abierto


def _prono_sellar_ciclo(turno_key, fecha, turno, datos, evos) -> None:
    if es_verdadero(datos.get("RESP_PRONO_EVENTO")):
        datos["PRONO_INICIO_TS"] = ts_evento_turno(fecha, turno, datos.get("RESP_PRONO_HORA"))
    if es_verdadero(datos.get("RESP_SUPINO_EVENTO")):
        t = ts_evento_turno(fecha, turno, datos.get("RESP_SUPINO_HORA"))
        datos["SUPINO_TS"] = t
        ini = js.o(datos.get("PRONO_INICIO_TS"), _prono_abierto_ts(turno_key, evos))
        datos["PRONO_HORAS"] = fechas.horas_entre_ts(ini, t) if js.verdad(ini) else ""


def _historial(base, columna, turno_key, fecha, resultado) -> str:
    try:
        hist = js.parse(js.o(base.get(columna) if base else "", "[]"))
        hist = hist if js.verdad(hist) else []
    except ValueError:
        hist = []
    if not isinstance(hist, list):
        raise TypeError("hist.filter is not a function")
    hist = [h for h in hist if js.verdad(h) and not (isinstance(h, dict) and h.get("turnoKey") == turno_key)]
    hist.append({"turnoKey": turno_key, "fecha": fecha, "resultado": resultado})
    return js.stringify(hist)


def _a_salvo(nombre: str, fn) -> None:
    """try { … } catch (e) { console.warn } de Diego, en su propio punto de guardado."""
    try:
        with transaction.atomic(using=ALIAS):
            fn()
    except Exception as e:  # noqa: BLE001
        registro_log.warning("%s: %s", nombre, type(e).__name__)


def guardar_evolucion(datos: dict, ctx: "dict | None", *, ahora) -> dict:
    errs = validar_payload_evolucion(datos)
    if errs:
        return err("Validación: " + "; ".join(errs), VALIDACION)
    ctx = ctx or {}
    return con_candado("guardarEvolucion", lambda: _guardar(datos, ctx, ahora))


def _guardar(datos: dict, ctx: dict, ahora) -> dict:  # noqa: C901 — sigue paso a paso a guardarEvolucion
    id_cama = js.texto(js.o(datos.get("ID_CAMA"), datos.get("idCama"), ""))
    turno_key = js.texto(js.o(datos.get("TURNO_KEY"), datos.get("turnoKey"), ""))
    if not id_cama or not turno_key:
        return err("Faltan ID_CAMA o TURNO_KEY.", VALIDACION)
    f = s(datos.get("PLAN_FIRMA_KINE"))
    if largo_utf16(f) > 15 or "\n" in f:
        datos["PLAN_FIRMA_KINE"] = ""
    p = turno_key.split("-")
    parte = [p[i] if i < len(p) else "undefined" for i in range(3)]
    fecha = "-".join(parte)
    turno = p[3] if len(p) > 3 and p[3] else "Dia"
    datos["FECHA"], datos["TURNO"] = fecha, turno
    disp_orig = disp_orig_de(datos)
    texto_cliente = js.recortar(s(datos.get("TEXTO_GENERADO")))
    texto_auto_cli = js.recortar(s(datos.get("TEXTO_AUTO")))
    texto_manual_cli = es_verdadero(datos.get("TEXTO_MANUAL"))
    texto_bloques_cli = js.recortar(s(datos.get("TEXTO_BLOQUES")))

    fila_cama, cama = cama_completa(id_cama)
    errs = validar_transicion_va(datos, cama)
    if errs:
        return err("Validación: " + "; ".join(errs), VALIDACION)

    payload_ktm = {k: datos[k] for k in _KTM_TRIO if k in datos}
    decl_payload = any(es_verdadero(payload_ktm.get(k)) for k in _KTM_TRIO)

    ubic = _ubicar_fila_guardado(id_cama, turno_key, s(cama.get("PATIENT_ID")))
    if ubic.get("ambigua"):
        return err(f"La cama {id_cama} tiene DOS evoluciones del mismo paciente en el turno {turno_key}. No se guarda "
                   "sobre ninguna: avisar a coordinación (auditoriaIntegridad).", VALIDACION)
    fila_evo, id_evolucion = ubic["fila"], ubic["id"]
    prev = None if fila_evo is None else completa(EVO, repo.leer_fila(EVO, fila_evo))
    if prev is not None:
        pid_prev, pid_cama = s(prev.get("PATIENT_ID")), s(cama.get("PATIENT_ID"))
        if not (pid_prev and pid_cama and pid_prev != pid_cama):
            for k, x in prev.items():
                if k not in ("PATIENT_ID", "PAC_COD") and k not in datos:
                    datos[k] = x
            if es_verdadero(prev.get("ES_INGRESO")):
                datos["ES_INGRESO"] = True
        decl_prev = any(es_verdadero(prev.get(k)) for k in _KTM_TRIO)
        if not decl_payload and decl_prev:
            for k in _KTM_TRIO + _KTM_SATELITES:
                datos[k] = prev.get(k)
        elif decl_payload:
            for k in _KTM_TRIO:
                if k not in payload_ktm and es_verdadero(datos.get(k)):
                    datos[k] = False

    patient_id = js.o(datos.get("PATIENT_ID"), cama.get("PATIENT_ID"), "")
    if not js.verdad(patient_id):
        patient_id = ids.nuevo_uuid()
    datos["PATIENT_ID"] = patient_id
    n_k = controles_del_turno(js.texto(patient_id), turno_key)
    if n_k > (js.entero(datos.get("RESP_KTR_CANT")) or 0):
        datos["RESP_KTR_CANT"] = n_k
    cod = js.o(datos.get("PAC_COD"), cama.get("COD_PACIENTE"), "")
    if not js.verdad(cod) and js.verdad(datos.get("PAC_NOMBRE")):
        cod = cod_unico(generar_cod_paciente(datos["PAC_NOMBRE"], datos.get("PAC_EDAD"), fecha, ahora=ahora))
    datos["PAC_COD"] = cod
    if not js.verdad(datos.get("PAC_PESO_IDEAL")) or flotante(datos.get("PAC_PESO_IDEAL")) <= 0:
        datos["PAC_PESO_IDEAL"] = js.o(calcular_pi(datos.get("PAC_SEXO"), datos.get("PAC_TALLA")), "")
    datos.update(calcular_respiratorio(datos))

    memo = []

    def evos_cama():
        if not memo:
            memo.append(leer_donde(EVO, "ID_CAMA", id_cama))
        return memo[0]

    h_form = fechas.hora_valida(datos.get("PAC_HORA_INGRESO"))
    pfi = s(datos.get("PAC_FECHA_INGRESO"))
    f_form = pfi if _FECHA.fullmatch(pfi) else ""
    ts_ing = (f_form + " " + (h_form or fechas.hora(ahora))) if f_form else (ts_evento_turno(fecha, turno, h_form) if h_form else "")
    if es_verdadero(datos.get("ES_INGRESO")) and f_form and not coordinacion.campo_corregido(cama, "FECHA_INGRESO"):
        cama["FECHA_INGRESO"], cama["TS_INGRESO"] = f_form, ts_ing
    if not js.verdad(cama.get("FECHA_INGRESO")):
        cama["FECHA_INGRESO"] = ts_fecha(ts_ing) if ts_ing else fecha
    disp_aplicar_ultima_edicion(datos, cama, disp_orig)
    if not js.verdad(cama.get("TS_INGRESO")):
        cama["TS_INGRESO"] = ts_ing or fechas.ts(ahora)
    elif h_form and h_form != ts_hora(cama["TS_INGRESO"]) and not coordinacion.campo_corregido(cama, "FECHA_INGRESO"):
        cama["TS_INGRESO"] = ts_fecha(cama["TS_INGRESO"]) + " " + h_form
    if js.verdad(cama.get("FECHA_INGRESO")):
        datos["DIA_ESTADIA"] = fechas.dias_entre(cama["FECHA_INGRESO"], fecha)
        _contadores(datos, cama, patient_id, turno_key, fecha, turno, evos_cama)

    bdt = "+" if es_verdadero(datos.get("EVAL_T_BDT_POS")) else ("-" if es_verdadero(datos.get("EVAL_T_BDT_NEG")) else "")
    if bdt:
        base = prev
        if not base or not js.verdad(base.get("BDT_JSON")):
            base = evolucion_previa(turno_key, evos_cama()) or base
        datos["BDT_JSON"] = _historial(base, "BDT_JSON", turno_key, fecha, bdt)
        datos["BDT_ULTIMO"] = f"{bdt} ({fecha})"
    ap = js.recortar(s(datos.get("APNEA_TEST")))
    if ap:
        base = prev
        if not base or not js.verdad(base.get("APNEA_JSON")):
            base = evolucion_previa(turno_key, evos_cama()) or base
        datos["APNEA_JSON"] = _historial(base, "APNEA_JSON", turno_key, fecha, ap)
        datos["APNEA_ULTIMO"] = f"{ap} ({fecha})"
    if es_verdadero(datos.get("DECAN_OCURRIO")):
        pr = evolucion_previa(turno_key, evos_cama())
        hrs = pr["_VFON_HORAS"] if (pr and js.verdad(pr.get("_VFON_HORAS"))) else 0
        if js.texto(datos.get("VENT_MODO")) == "Válvula de fonación" or es_verdadero(datos.get("VFON_USADA")):
            hrs += 12
        datos["_VFON_HORAS"] = hrs
    _prono_sellar_ciclo(turno_key, fecha, turno, datos, memo[0] if memo else leer_donde(EVO, "ID_CAMA", id_cama))

    if not es_verdadero(datos.get("KTM_REALIZADA")):
        for k in ("KTM_NIVEL_KTR", "KTM_CANT"):
            if s(datos.get(k)) != "":
                datos[k] = ""
    else:
        datos["KTM_CANT"] = ktm_cantidad(datos.get("KTM_CANT"))
    if es_verdadero(datos.get("PVE_SUP_SIN_EXT")):
        datos.update(EXT_OCURRIO=False, EXT_HORA="", EXT_TS="", EXT_TIPO="", EXT_PE_MODO="", EXT_POST_DET="")
    elif "PVE_SUP_SIN_EXT" in datos:
        datos["PVE_SUP_SIN_EXT_RAZ"] = ""

    datos["TEXTO_GENERADO"] = texto_cliente or generar_texto_evolucion(datos)
    datos["TEXTO_AUTO"] = texto_auto_cli or ("" if texto_manual_cli else datos["TEXTO_GENERADO"])
    datos["TEXTO_MANUAL"] = texto_manual_cli
    datos["TEXTO_BLOQUES"] = texto_bloques_cli if texto_auto_cli else ""

    procs = []
    if js.verdad(datos.get("PROC_JSON")):
        try:
            procs = js.parse(js.texto(datos["PROC_JSON"])) or []
        except ValueError:
            pass
    if not isinstance(procs, list):
        procs = []
    if "PROC_RESUMEN" not in datos:
        datos["PROC_RESUMEN"] = ", ".join("" if x is None else js.texto(x) for x in procs)
    if "PROC_CANTIDAD" not in datos:
        datos["PROC_CANTIDAD"] = len(procs)

    evo = {**datos, "ID_EVOLUCION": id_evolucion, "ID_CAMA": id_cama, "PATIENT_ID": patient_id, "COD_PACIENTE": cod,
           "TURNO_KEY": turno_key, "FECHA": fecha, "TURNO": turno, "TIMESTAMP": fechas.ahora_ts(ahora),
           "AUTOR_EMAIL": js.o(ctx.get("email"), ""),
           "PLAN_FIRMA_KINE": js.o(datos.get("PLAN_FIRMA_KINE"), ctx.get("firma"), "")}
    es_nuevo = _escribir_evo(fila_evo, evo) == "crear"
    email = js.o(ctx.get("email"), "")
    firma = evo["PLAN_FIRMA_KINE"]

    hitos = []
    if es_verdadero(evo.get("ES_INGRESO")) and es_nuevo:
        hitos.append({"tipo": "ingreso", "texto": "Ingreso UCI. Dx: " + js.texto(js.o(evo.get("PAC_DIAGNOSTICO"),
                      evo.get("PAC_NOMBRE"), "Sin especificar")), "autor": firma, "autorEmail": email})
    nota = js.recortar(s(evo.get("PLAN_NOTA_TURNO")))
    if nota:
        corta = cortar_utf16(nota, 219) + "…" if largo_utf16(nota) > 220 else nota
        hitos.append({"tipo": "nota", "texto": "📌 Nota: " + corta, "autor": firma, "autorEmail": email})
        notif_registrar({"tipo": "nota", "titulo": "📌 Nota del turno — cama " + id_cama, "detalle": nota,
                         "refCama": id_cama, "autor": s(firma),
                         "origenId": js.texto(js.o(evo.get("ID_EVOLUCION"), id_cama + "|" + turno_key))}, ahora)
    por_proc = _datos_por_proc(evo)
    trans = js.recortar(s(datos.get("TRANS_MOTIVO")))
    if trans and js.verdad(cama.get("VIA_AEREA")):
        va_sale = s(js.o(evo.get("VENT_VIA_AEREA_FINAL"), evo.get("VENT_VIA_AEREA")))
        if va_sale and va_sale != js.texto(cama["VIA_AEREA"]):
            corto = cortar_utf16(trans, 159) + "…" if largo_utf16(trans) > 160 else trans
            hitos.append({"tipo": "via_aerea",
                          "texto": f"⚠️ Vía aérea {js.texto(cama['VIA_AEREA'])} → {va_sale} sin evento declarado: «{corto}»",
                          "autor": firma, "autorEmail": email,
                          "datos": {"evento": "transicion_sin_evento", "de": js.texto(cama["VIA_AEREA"]), "a": va_sale,
                                    "motivo": trans, "firma": _vv(evo, "PLAN_FIRMA_KINE")}})
    try:
        anot = js.parse(s(evo.get("ANOTACIONES_JSON")) or "[]")
        for a in (anot if isinstance(anot, list) else []):
            t = js.recortar(s(a.get("t") if isinstance(a, dict) else None))
            if not t:
                continue
            h = js.recortar(s(a.get("h") if isinstance(a, dict) else None))
            hitos.append({"tipo": "nota", "texto": "📌 " + (cortar_utf16(t, 199) + "…" if largo_utf16(t) > 200 else t)
                          + (f" ({h})" if h else ""), "autor": firma, "autorEmail": email})
    except ValueError:
        pass

    stats = [x for x in procs if not re.match(r"SUPINACI", js.texto(x), re.I)]
    guardar_procedimientos(id_evolucion, id_cama, patient_id, fecha, turno, stats, email, ahora=ahora)
    tl = timeline_del_guardado(id_cama, fecha, turno, procs, firma, email, patient_id, hitos, por_proc, ahora=ahora)
    sync_cama_desde_evolucion(id_cama, cama, evo, turno, turno_key, fecha, patient_id, fila_cama, tl, ahora=ahora)
    _a_salvo("_evalDesdeEvolucion", lambda: eval_desde_evolucion(evo, id_cama, id_evolucion, ctx, ahora=ahora))
    if es_verdadero(evo.get("EXT_REINTUB")):
        _a_salvo("_registrarReintubacion", lambda: registrar_reintubacion(
            evo, id_cama, id_evolucion, fecha, turno, ctx, evos_cama(), ahora=ahora))
    accion = ("crear (fila aparte: la cama rotó sin alta)" if ubic.get("ajena") else "crear") if es_nuevo else "actualizar"
    return ok({"idEvolucion": id_evolucion, "idCama": id_cama, "patientId": patient_id, "turnoKey": turno_key,
               "accion": accion, "entidad": EVO, "TEXTO_GENERADO": js.o(evo.get("TEXTO_GENERADO"), "")})


def _vv(evo, k) -> str:
    x = evo.get(k)
    return "" if x is None else js.texto(x)


def _datos_por_proc(evo) -> dict:
    v = lambda k: _vv(evo, k)  # noqa: E731
    por = {}
    firma = v("PLAN_FIRMA_KINE")
    if es_verdadero(evo.get("EXT_OCURRIO")):
        dx = {"evento": "extubacion", "hora": v("EXT_HORA"), "ts": v("EXT_TS"), "tipo": v("EXT_TIPO"),
              "motivo": v("EXT_MOTIVO"), "pve": v("PVE_VAL"), "pveResultado": v("PVE_RESULTADO"),
              "quedaVA": v("EXT_PE_VA"), "quedaSop": v("EXT_PE_SOP"), "quedaModo": v("EXT_PE_MODO"), "firma": firma}
        for k in ("EXTUBACIÓN C/PROTOCOLO", "EXTUBACIÓN S/PROTOCOLO", "AUTOEXTUBACIÓN", "EXTUBACIÓN ACCIDENTAL"):
            por[k] = dx
    if es_verdadero(evo.get("INTUB_OCURRIO")):
        por["INTUBACIÓN"] = {"evento": "intubacion", "hora": v("INTUB_HORA"), "totN": v("INTUB_TOT_N"),
                             "totCm": v("INTUB_TOT_CM"), "sopPrevio": v("INTUB_SOP_PREVIO"), "detalle": v("INTUB_DET"),
                             "firma": firma}
    if es_verdadero(evo.get("EXT_REINTUB")):
        por["REINTUBACIÓN"] = {"evento": "reintubacion", "hora": v("REINTUB_HORA"), "razon": v("EXT_REINTUB_RAZ"),
                               "n": v("N_REINTUB"), "totN": v("REINTUB_TOT_N"), "totCm": v("REINTUB_TOT_CM"),
                               "modo": v("REINTUB_MODO"), "firma": firma}
    if es_verdadero(evo.get("TQT_OCURRIO")):
        por["TQT"] = {"evento": "tqt", "hora": v("TQT_HORA"), "tecnica": v("TQT_TECNICA"), "tipo": v("VENT_TQT_TIPO"),
                      "calibre": v("VENT_TQT_CALIBRE"), "detalle": v("TQT_DET"), "firma": firma}
    if es_verdadero(evo.get("MUE_REALIZADAS")):
        try:
            tipos = js.parse(s(js.o(evo.get("MUE_TIPOS_JSON"), "[]"))) or []
        except ValueError:
            tipos = []
        por["CULTIVO DE SECRECIONES"] = {"evento": "cultivo", "hora": v("MUE_HORA_TOMA"), "tipos": tipos,
                                         "conATB": es_verdadero(evo.get("MUE_CON_ATB")), "objetivo": v("RESP_CULT_OBJ"),
                                         "resultado": v("EX_CULT_RESULTADO"), "firma": firma}
    if es_verdadero(evo.get("DECAN_OCURRIO")):
        por["DECANULACIÓN"] = {"evento": "decanulacion", "hora": v("DECAN_HORA"), "tipo": v("DECAN_TIPO"),
                               "quedaDisp": v("DECAN_QUEDA_DISP"), "quedaFlujo": v("DECAN_QUEDA_FLUJO"),
                               "quedaSpo2": v("DECAN_QUEDA_SPO2"), "detalle": v("DECAN_DET"), "firma": firma}
    return por


def _contadores(datos, cama, patient_id, turno_key, fecha, turno, evos_cama) -> None:
    sop_t = js.o(datos.get("VENT_SOPORTE_FINAL"), datos.get("VENT_SOPORTE"))
    va_t = js.o(datos.get("VENT_VIA_AEREA_FINAL"), datos.get("VENT_VIA_AEREA"))

    def es_va(x):
        return js.verdad(x) and js.texto(x) != "Natural"
    epi = [x for x in evos_cama() if js.texto(x.get("PATIENT_ID")) == js.texto(patient_id)
           and js.menor(s(x.get("TURNO_KEY")), turno_key)]
    epi.sort(key=lambda x: js.texto(x.get("TURNO_KEY")), reverse=True)
    ts_ref = fechas.ts_inicio_turno(fecha, turno)

    def tramos(campo, en_s, termino, f_ini, ts_ini=""):
        if not en_s:
            return (js.entero(epi[0].get(campo)) or 0) if epi else 0
        base, hubo = 0, False
        for e in epi:
            if termino(e):
                base, hubo = js.entero(e.get(campo)) or 0, True
                break
        ini = f_ini
        if not hubo and epi:
            f0 = s(epi[-1].get("FECHA"))[:10]
            if f0 and (not js.verdad(ini) or js.menor(f0, js.texto(ini))):
                ini = f0
        if campo == "DIAS_VM" and vm_por_horas() and js.verdad(ts_ini) and ini == f_ini:
            return base + dias_vm_reloj(ts_ini, ini, ts_ref, fecha)
        d = fechas.dias_entre(ini, fecha)
        return base + max(0, d if (d == d and d) else 0)

    def fin_sop(x):
        return s(js.o(x.get("VENT_SOPORTE_FINAL"), x.get("VENT_SOPORTE")))

    def fin_va(x):
        return s(js.o(x.get("VENT_VIA_AEREA_FINAL"), x.get("VENT_VIA_AEREA")))
    ing_vent = (es_verdadero(datos.get("ES_INGRESO")) and ingreso_escrito(datos) and js.texto(datos.get("VENT_SOPORTE")) == "VM"
                and not fechas.hora_valida(datos.get("INTUB_HORA")) and not fechas.hora_valida(datos.get("REINTUB_HORA"))
                and js.verdad(cama.get("FECHA_INGRESO")))
    cama_vm = js.texto(cama.get("SOPORTE")) == "VM"
    datos["DIAS_VM"] = tramos(
        "DIAS_VM", js.texto(datos.get("VENT_SOPORTE")) == "VM" or js.texto(sop_t) == "VM", lambda x: fin_sop(x) != "VM",
        cama.get("FECHA_INICIO_SOPORTE") if cama_vm else (cama.get("FECHA_INGRESO") if ing_vent else fecha),
        js.o(cama.get("TS_INICIO_SOPORTE"), "") if cama_vm else (js.o(cama.get("TS_INGRESO"), "") if ing_vent else ""))
    datos["DIAS_VNI"] = tramos(
        "DIAS_VNI", js.texto(datos.get("VENT_SOPORTE")) == "VNI" or js.texto(sop_t) == "VNI", lambda x: fin_sop(x) != "VNI",
        cama.get("FECHA_INICIO_SOPORTE") if js.texto(cama.get("SOPORTE")) == "VNI" else fecha)
    datos["DIAS_VA"] = tramos(
        "DIAS_VA", es_va(datos.get("VENT_VIA_AEREA")) or es_va(va_t), lambda x: not es_va(fin_va(x)),
        cama.get("FECHA_INICIO_VA") if es_va(cama.get("VIA_AEREA")) else fecha)


# --- ANULAR_EVENTO --------------------------------------------------------------------------------------------------

_GRUPOS = {
    "pve_ext": ("PVE_RESULTADO", "PVE_FR_MOTIVOS", "PVE_SC_RAZON", "PVE_SC_DET", "PVE_VAL", "EXT_OCURRIO", "EXT_HORA",
                "EXT_TS", "EXT_TIPO", "EXT_MOTIVO", "EXT_POST_DET", "EXT_PE_VA", "EXT_PE_SOP", "EXT_PE_MODO"),
    "reintub": ("REINTUB_TOT_N", "REINTUB_TOT_CM", "REINTUB_MODO", "REINTUB_PARAMS", "REINTUB_HORA", "REINTUB_SOP_PREV",
                "EXT_REINTUB", "EXT_REINTUB_RAZ", "REINTUB_SOP_POST", "REINTUB_VT", "REINTUB_FR", "REINTUB_PEEP",
                "REINTUB_FIO2", "REINTUB_SPO2", "REINTUB_PMAX", "REINTUB_PPL", "REINTUB_AUTOPEEP", "REINTUB_PS",
                "REINTUB_PAFI"),
    "intub": ("INTUB_OCURRIO", "INTUB_HORA", "INTUB_DET", "INTUB_SOP_PREVIO", "INTUB_VA_PREVIA", "INTUB_MODO_PREVIO",
              "INTUB_VA_POST", "INTUB_SOP_POST", "INTUB_MODO_POST", "INTUB_TOT_N", "INTUB_TOT_CM", "INTUB_VT",
              "INTUB_FR", "INTUB_PEEP", "INTUB_FIO2", "INTUB_SPO2"),
    "decan": ("DECAN_OCURRIO", "DECAN_TIPO", "DECAN_QUEDA_DISP", "DECAN_QUEDA_FLUJO", "DECAN_QUEDA_SPO2", "DECAN_DET",
              "DECAN_RECANUL"),
    "desvinc": ("DESVINC_OCURRIO", "DESVINC_HORA", "DESVINC_A", "DESVINC_MOTIVO", "DESVINC_RECONEXION",
                "DESVINC_HORA_RECON", "DESVINC_HORAS", "DESVINC_DET"),
    "cambio_tot": ("TOT_CAMBIO", "TOT_CAMBIO_MOTIVO"),
    "cambio_tqt": ("TQT_CAMBIO", "TQT_CAMBIO_MOTIVO"),
}
_PROCS_QUITAR = {
    "pve_ext": ("PVE", "EXTUBACIÓN C/PROTOCOLO", "EXTUBACIÓN S/PROTOCOLO", "AUTOEXTUBACIÓN", "EXTUBACIÓN ACCIDENTAL"),
    "reintub": ("REINTUBACIÓN",), "intub": ("INTUBACIÓN",), "decan": ("DECANULACIÓN", "RECANULACIÓN"),
    "desvinc": ("DESVINCULACIÓN",), "cambio_tot": ("CAMBIO TOT",), "cambio_tqt": ("CAMBIO TQT",),
}


def _ubicar_evolucion_de_turno(patient_id, turno_key, id_cama):
    """_ubicarEvolucionDeTurno: (fila, objeto) de la evolución viva o archivada; {'ambigua'}; o None."""
    pid = js.recortar("" if patient_id is None else js.texto(patient_id))
    tk = js.recortar("" if turno_key is None else js.texto(turno_key))
    if not tk:
        return None
    if pid:
        for hoja in (EVO, "EVOLUCIONES_ARCHIVO"):
            hit = [(f, c) for f, c in repo.leer_con_fila(hoja)
                   if js.recortar(js.texto(c.get("TURNO_KEY", ""))) == tk and js.recortar(js.texto(c.get("PATIENT_ID", ""))) == pid]
            if len(hit) > 1:
                return {"ambigua": True}
            if hit:
                return {"hoja": hoja, "fila": hit[0][0], "obj": completa(hoja, hit[0][1])}
        return None
    clave = f"CAMA_{js.texto(id_cama)}_{tk}"
    halladas = [{"hoja": h, "fila": f, "obj": completa(h, c)} for h in (EVO, "EVOLUCIONES_ARCHIVO")
                for f, c in repo.leer_con_fila(h) if js.recortar(js.texto(c.get("ID_EVOLUCION", ""))) == clave]
    if not halladas:
        return None
    return {"ambigua": True} if len(halladas) > 1 else halladas[0]


def anular_evento(datos: dict, ctx: "dict | None", *, ahora) -> dict:
    id_cama = js.texto(js.o(datos.get("idCama"), datos.get("ID_CAMA"), ""))
    turno_key = js.texto(js.o(datos.get("turnoKey"), datos.get("TURNO_KEY"), ""))
    tipo = js.texto(js.o(datos.get("tipo"), ""))
    if not id_cama or not turno_key or not tipo:
        return err("Faltan idCama/turnoKey/tipo.", VALIDACION)
    ubic = _ubicar_evolucion_de_turno(js.texto(js.o(datos.get("patientId"), "")), turno_key, id_cama)
    if ubic and ubic.get("ambigua"):
        return err(f"La cama {id_cama} tuvo dos pacientes en ese turno: hay que indicar de cuál se está hablando.", VALIDACION)
    if not ubic:
        return err("No existe evolución para ese turno.", VALIDACION)
    evo = ubic["obj"]
    cama_act = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama) or {}
    pid_cama, pid_evo = s(cama_act.get("PATIENT_ID")), s(evo.get("PATIENT_ID"))
    if pid_cama and pid_evo and pid_cama != pid_evo:
        return err(f"Esa evolución es de un episodio anterior de la cama {id_cama}. Anular desde aquí le reescribiría "
                   "el estado al paciente que está ahora.", VALIDACION)
    posteriores = [e for e in leer_donde(EVO, "PATIENT_ID", evo.get("PATIENT_ID"))
                   if js.menor(turno_key, js.texto(e.get("TURNO_KEY")))]
    if posteriores:
        return err(f"Solo se puede anular un evento desde la ÚLTIMA evolución del paciente (hay {len(posteriores)} "
                   "turnos posteriores que se construyeron sobre este estado).", VALIDACION)
    if tipo not in _GRUPOS:
        return err("Tipo de evento desconocido: " + tipo, VALIDACION)
    tipos = [tipo] + (["reintub"] if tipo == "pve_ext" and es_verdadero(evo.get("EXT_REINTUB")) else [])
    return con_candado("anularEvento", lambda: _anular(evo, tipo, tipos, id_cama, turno_key, ahora))


def _anular(evo, tipo, tipos, id_cama, turno_key, ahora) -> dict:
    for t in tipos:
        for c in _GRUPOS[t]:
            evo[c] = ""
        if t == "reintub":
            repo.borrar("REINTUBACIONES", "ID_REINTUB", js.texto(evo.get("ID_EVOLUCION")) + "_REINTUB")
            evo["N_REINTUB"] = max(0, (js.entero(evo.get("N_REINTUB")) or 1) - 1)
    try:
        procs = js.parse(js.o(evo.get("PROC_JSON"), "[]") if isinstance(js.o(evo.get("PROC_JSON"), "[]"), str)
                         else js.texto(evo.get("PROC_JSON"))) or []
    except ValueError:
        procs = []
    if not isinstance(procs, list):
        raise TypeError("procs.filter is not a function")
    quitar = [q for t in tipos for q in _PROCS_QUITAR[t]]
    procs = [p for p in procs if not any(js.texto(p).upper() == q or js.texto(p).upper().startswith(q + " ") for q in quitar)]
    evo["PROC_JSON"] = js.stringify(procs)
    evo["PROC_RESUMEN"] = ", ".join("" if x is None else js.texto(x) for x in procs)
    evo["PROC_CANTIDAD"] = len(procs)
    if tipo not in ("cambio_tot", "cambio_tqt"):
        evo["VENT_VIA_AEREA_FINAL"] = evo.get("VENT_VIA_AEREA")
        evo["VENT_SOPORTE_FINAL"] = evo.get("VENT_SOPORTE")
        evo["VENT_MODO_FINAL"] = evo.get("VENT_MODO")
        if tipo in ("pve_ext", "decan"):
            dvm = js.entero(evo.get("DIAS_VM")) or 0
            evo["DIAS_VM_PREVIOS"] = max(0, (js.entero(evo.get("DIAS_VM_PREVIOS")) or 0) - dvm)
    evo["TEXTO_GENERADO"] = generar_texto_evolucion(evo)
    repo.upsert(EVO, "ID_EVOLUCION", _celdas_evo(evo))
    fecha = stat_iso(evo.get("FECHA"))
    from .camas import obtener_cama
    rc = obtener_cama(id_cama, ahora=ahora)
    cama = rc["data"] if rc.get("ok") and isinstance(rc.get("data"), dict) else {}
    sync_cama_desde_evolucion(id_cama, cama, evo, evo.get("TURNO"), turno_key, fecha, evo.get("PATIENT_ID"), None, None,
                              ahora=ahora)
    if tipo not in ("cambio_tot", "cambio_tqt"):
        campos = {}
        dvm, dva = js.entero(evo.get("DIAS_VM")) or 0, js.entero(evo.get("DIAS_VA")) or 0
        act = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama) or {}
        if evo.get("VENT_SOPORTE") == "VM" and fecha and not coordinacion.campo_corregido(act, "FECHA_INICIO_SOPORTE"):
            campos["FECHA_INICIO_SOPORTE"] = fechas.restar_dias(fecha, dvm)
        va = evo.get("VENT_VIA_AEREA")
        if js.verdad(va) and va != "Natural" and fecha and not coordinacion.campo_corregido(act, "FECHA_INICIO_VA"):
            campos["FECHA_INICIO_VA"] = fechas.restar_dias(fecha, dva)
        if campos:
            repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, campos)
    return ok({"idEvolucion": evo.get("ID_EVOLUCION"), "idCama": id_cama, "patientId": js.o(evo.get("PATIENT_ID"), ""),
               "turnoKey": turno_key, "accion": "anular_" + "+".join(tipos), "entidad": EVO,
               "TEXTO_GENERADO": js.o(evo.get("TEXTO_GENERADO"), "")})


__all__ = ["guardar_evolucion", "anular_evento", "INTERNO"]
