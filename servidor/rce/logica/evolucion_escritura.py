"""Escritura de la evolución del turno: porte de `guardarEvolucion` y `anularEvento` (v2/svc_evoluciones.gs, commit de
Diego 499358a; de 0b22283, `_identidadDeOtraCama`, el mensaje de la pestaña vieja y el motivo obligatorio de
ANULAR_EVENTO), con `_ubicarFilaGuardado` y `_pronoSellarCiclo`. `_ubicarEvolucionDeTurno`, `_pronoAbiertoTS` y
`obtenerEvolucionPrevia` son las de la parte 1 (`evoluciones_lectura.py`).

Todo corre bajo `con_candado`: la evolución, la cama, los procedimientos, el timeline, las evaluaciones, la
reintubación y la notificación se guardan todas o ninguna (en Apps Script lo que alcanzó a escribirse antes de un
error quedaba). A EVOLUCIONES se escriben solo las columnas de la hoja (como `esquemaObjetoAFila`): las llaves del
payload que no son columnas no se guardan.

Diferencias deliberadas con Diego (revisión de seguridad del PR #51; detalle en servidor/LEEME.md):
- GUARDAR_EVOLUCION rechaza sin escribir (VALIDACION) un TURNO_KEY que no sea `AAAA-MM-DD-Dia|Noche`; una cama que
  no existe; un PATIENT_ID (solo texto) que no es el de la cama; una cama libre, salvo el ingreso (ES_INGRESO, el
  botón «+ Ingresar Paciente» de la pantalla); un turno anterior al ingreso del paciente actual (más de un día antes
  de FECHA_INGRESO) o, en un turno pasado, una fila del turno que es de otro paciente. Un turno anterior al
  ULTIMO_TURNO_KEY de la cama guarda la evolución pero no retrocede la cama (solo se refresca su TIMELINE_JSON).
- Reintubación y evaluaciones van en la misma transacción (sin el try/catch que tragaba el error); re-guardar sin
  EXT_REINTUB quita la fila de REINTUBACIONES del turno. Un `repo.actualizar` sin fila revierte todo (`exigir`).
- El hito de ingreso sin diagnóstico dice «Sin especificar», nunca el nombre del paciente.
- ANULAR_EVENTO lee y valida todo dentro del candado, exige la evolución viva (EVOLUCIONES, no el archivo) y la cama
  ocupada por ese paciente, y deja en AUDIT_LOG (RESUMEN, cifrado) la copia de lo que borró.
- Residuos de la segunda revisión: ES_INGRESO solo vale con la cama libre (y se lee con esVerdadero en todas
  partes); TURNO_KEY no puede pasar del turno siguiente al vigente; ANULAR_EVENTO rechaza una evolución sin
  PATIENT_ID y saca del timeline los hitos del evento anulado."""
import logging
import re
import unicodedata
from datetime import date

from rce import esquema
from tens.formato import cortar_utf16, largo_utf16

from . import auditoria, coordinacion, fechas, ids, js, rango, repo
from .camas import (INTERNO, VALIDACION, calcular_pi, cod_unico, completa, con_candado, dias_vm_reloj, err, flotante,
                    fecha_de_anoche, fecha_ingreso_invalida, ingreso_futuro, generar_cod_paciente, leer_donde, ok, stat_iso)
from .camas import falta_identificacion, pid_coincide, ya_hospitalizado
from .config import es_verdadero
from .evolucion_comun import (EVO, cama_completa, calcular_respiratorio, disp_aplicar_ultima_edicion, disp_orig_de,
                              evolucion_previa, exigir, ingreso_escrito, ktm_cantidad, s, sync_cama_desde_evolucion,
                              ts_evento_turno, ts_fecha, ts_hora, validar_payload_evolucion, validar_transicion_va,
                              vm_por_horas)
from .evoluciones_lectura import prono_abierto_ts, ubicar_evolucion_de_turno
from .evolucion_efectos import (eval_desde_evolucion, evaluaciones_fuera_de_rango, guardar_procedimientos,
                                quitar_hitos_anulados, quitar_reintubacion, registrar_reintubacion, timeline_del_guardado)
from .kaptus_lote import controles_del_turno
from .notificaciones import notif_registrar
from .texto_clinico import generar_texto_evolucion

registro_log = logging.getLogger("rce")

_KTM_TRIO = ("KTM_REALIZADA", "KTM_SUSPENDIDA", "KTM_NO_REALIZADA")
_KTM_SATELITES = ("KTM_NO_RAZON", "KTM_NO_COMENTARIO", "KTM_CONTRA_TIPO", "KTM_CONTRA_CAT", "KTM_CONTRA_RAZON",
                  "KTM_CONTRA_MANUAL", "KTM_NIVEL_KTR", "KTM_ASISTENCIA", "KTM_TIEMPO_MIN", "KTM_CANT")
_FECHA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TURNO_KEY = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})-(?:Dia|Noche)")


def turno_key_valido(turno_key) -> bool:
    """`AAAA-MM-DD-Dia` o `AAAA-MM-DD-Noche` con una fecha que existe (lo único que arma la pantalla)."""
    m = _TURNO_KEY.fullmatch(turno_key) if isinstance(turno_key, str) else None
    if not m:
        return False
    try:
        date.fromisoformat(m.group(1))
    except ValueError:
        return False
    return True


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


def _prono_sellar_ciclo(turno_key, fecha, turno, datos, evos) -> None:
    if es_verdadero(datos.get("RESP_PRONO_EVENTO")):
        datos["PRONO_INICIO_TS"] = ts_evento_turno(fecha, turno, datos.get("RESP_PRONO_HORA"))
    if es_verdadero(datos.get("RESP_SUPINO_EVENTO")):
        t = ts_evento_turno(fecha, turno, datos.get("RESP_SUPINO_HORA"))
        datos["SUPINO_TS"] = t
        ini = js.o(datos.get("PRONO_INICIO_TS"), prono_abierto_ts(None, turno_key, evos))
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


def tope_turno_key(ahora) -> str:
    """El turno más adelantado que se acepta: el vigente (`turno_logico` de ahora) más un turno de margen (la
    pantalla puede abrir el turno siguiente unos minutos antes del cambio, o con el reloj del equipo algo adelantado)."""
    z = fechas.zona()
    t = fechas.turno_logico(fechas.hoy(ahora, z), fechas.hora(ahora, z))
    if t["TURNO"] == "Dia":
        return t["FECHA"] + "-Noche"
    return fechas.restar_dias(t["FECHA"], -1) + "-Dia"


def guardar_evolucion(datos: dict, ctx: "dict | None", *, ahora) -> dict:
    if isinstance(datos, dict) and "ES_INGRESO" in datos:
        # Un solo criterio de verdad (esVerdadero) para ES_INGRESO: Diego valida con `=== true || 'true'` y procesa
        # con esVerdadero, así un "SI" se saltaba la validación del ingreso y se procesaba como ingreso.
        datos["ES_INGRESO"] = es_verdadero(datos["ES_INGRESO"])
    errs = validar_payload_evolucion(datos)
    if errs:
        return err("Validación: " + "; ".join(errs), VALIDACION)
    turno_key = js.texto(js.o(datos.get("TURNO_KEY"), datos.get("turnoKey"), ""))
    if not turno_key_valido(turno_key):
        return err("TURNO_KEY inválido: se espera AAAA-MM-DD-Dia o AAAA-MM-DD-Noche.", VALIDACION)
    tope = tope_turno_key(ahora)
    if js.menor(tope, turno_key):
        return err(f"El turno {turno_key} es posterior al turno siguiente al vigente ({tope}): no se guarda una "
                   "evolución del futuro. Revisa la fecha del turno.", VALIDACION)
    pid = datos.get("PATIENT_ID")
    if pid is not None and not isinstance(pid, str):
        return err("El campo «PATIENT_ID» debe ser texto.", VALIDACION)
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
    rechazo = _rechazo_por_cama(datos, fila_cama, cama, id_cama, fecha, ctx)
    if rechazo:
        return rechazo
    # ES_INGRESO solo vale con la cama LIBRE (revisión del PR #51): sobre una cama ocupada no es un ingreso, así que
    # pasa por la validación normal y nunca reescribe FECHA_INGRESO/TS_INGRESO (eso se corrige con COORD_CORREGIR).
    # El re-guardado del turno de ingreso (la pantalla manda ES_INGRESO false) conserva la marca de la evolución.
    ingreso_libre = es_verdadero(datos.get("ES_INGRESO")) and not es_verdadero(cama.get("OCUPADA"))
    if not ingreso_libre and "ES_INGRESO" in datos:
        datos["ES_INGRESO"] = False
    # Revisión del PR #72 (M2 por esta puerta): la fecha de ingreso del formulario sigue el criterio de
    # INGRESAR_PACIENTE. En un ingreso se rechaza sin escribir; en una cama ocupada sin TS_INGRESO (filas antiguas) no
    # se usa y se cae en la hora del turno, para no trabar las evoluciones de una estadía larga.
    anoche = "" if js.verdad(cama.get("TS_INGRESO")) else \
        fecha_de_anoche(datos.get("PAC_FECHA_INGRESO"), datos.get("PAC_HORA_INGRESO"), ahora)
    if anoche:   # «23:00» de hoy, escrita a las 02:30, es de anoche
        datos["PAC_FECHA_INGRESO"] = anoche
    motivo_fi = fecha_ingreso_invalida(datos.get("PAC_FECHA_INGRESO"), datos.get("PAC_HORA_INGRESO"), ahora=ahora)
    if ingreso_libre and motivo_fi:
        return err(motivo_fi + " No se guardó nada: corrige la fecha y hora de ingreso.", VALIDACION)
    # Revisión 2 (M2-b): sin PAC_FECHA_INGRESO, la fecha del ingreso es la del turno; pasa por el mismo tope hacia
    # atrás (y que exista). Hacia adelante ya la acota tope_turno_key (a lo más el turno siguiente, que puede ser mañana).
    if ingreso_libre and not js.verdad(datos.get("PAC_FECHA_INGRESO")) and not js.menor(fechas.hoy(ahora), fecha):
        motivo_turno = fecha_ingreso_invalida(fecha, "", ahora=ahora)
        if motivo_turno:
            return err(motivo_turno + " Es la fecha del turno: un ingreso no se registra en un turno tan antiguo. "
                       "No se guardó nada.", VALIDACION)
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
    ult = js.recortar(s(cama.get("ULTIMO_TURNO_KEY")))
    pasado = bool(ult) and js.menor(turno_key, ult)
    if (pasado and ubic.get("ajena")) or (not js.verdad(cama.get("PATIENT_ID")) and prev is not None
                                          and js.verdad(js.recortar(s(prev.get("PATIENT_ID"))))):
        return err(f"La evolución de la cama {id_cama} en el turno {turno_key} es de otro paciente: no se guarda "
                   "sobre ella. Recarga la pantalla.", VALIDACION)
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

    # El paciente sale SIEMPRE de la cama leída bajo candado (o se genera en un ingreso sobre cama libre): el
    # PATIENT_ID del cliente solo sirvió para comparar (recortado) en _rechazo_por_cama. Diego toma el del cliente
    # primero; así un "  " o " pid " pasaba la comparación y quedaba escrito, desligando al paciente de su cama.
    patient_id = js.o(cama.get("PATIENT_ID"), "")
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

    if ingreso_libre:
        cama.update(rango.ESPEJO_VACIO)   # lo que quedó de otro episodio no es de quien ingresa
    cama_antes = dict(cama)
    h_form = fechas.hora_valida(datos.get("PAC_HORA_INGRESO"))
    pfi = s(datos.get("PAC_FECHA_INGRESO"))
    f_form = pfi if _FECHA.fullmatch(pfi) and not motivo_fi else ""
    ts_ing = (f_form + " " + (h_form or fechas.hora(ahora))) if f_form else (ts_evento_turno(fecha, turno, h_form) if h_form else "")
    if ts_ing and (otra := fecha_de_anoche(ts_fecha(ts_ing), ts_hora(ts_ing), ahora)):
        ts_ing, anoche = otra + " " + ts_hora(ts_ing), otra
    if ts_ing and ingreso_futuro(ts_ing, ahora):
        if ingreso_libre:
            return err(_msg_ingreso_futuro(ts_ing), VALIDACION)
        ts_ing = ""   # cama antigua sin hora: lo armado con la fecha del turno no sirve, y no se frena el turno
    if ingreso_libre and f_form and not coordinacion.campo_corregido(cama, "FECHA_INGRESO"):
        cama["FECHA_INGRESO"], cama["TS_INGRESO"] = f_form, ts_ing
    if not js.verdad(cama.get("FECHA_INGRESO")):
        cama["FECHA_INGRESO"] = ts_fecha(ts_ing) if ts_ing else fecha
    disp_aplicar_ultima_edicion(datos, cama, disp_orig)
    if not js.verdad(cama.get("TS_INGRESO")):
        cama["TS_INGRESO"] = ts_ing or fechas.ts(ahora)
        if not ts_ing and not ingreso_libre and (rango.fuera(cama, fecha, turno, ahora)
                                                 or rango.evaluaciones_que_salen(patient_id, cama_antes, cama, ahora)):
            cama["TS_INGRESO"] = ""   # la hora de este guardado no es la del ingreso: el paciente ya estaba antes
    elif not rango.ingreso_de_coordinacion(cama):
        hora = h_form if h_form and not coordinacion.campo_corregido(cama, "FECHA_INGRESO") else ts_hora(cama["TS_INGRESO"])
        nuevo = ts_fecha(cama["TS_INGRESO"]) + " " + hora
        if otra := fecha_de_anoche(ts_fecha(nuevo), hora, ahora):   # también endereza una futura ya guardada
            nuevo, anoche = otra + " " + hora, otra
            if js.menor(otra, stat_iso(cama["FECHA_INGRESO"])):
                cama["FECHA_INGRESO"] = otra
        legible = fechas.ms_de_ts(nuevo) is not None   # una hora guardada que no se entiende no frena ni se toca
        if legible and hora != ts_hora(cama["TS_INGRESO"]) and ingreso_futuro(nuevo, ahora):
            return err(_msg_ingreso_futuro(nuevo), VALIDACION)   # una que ya estaba guardada no frena: la corrige Coordinación
        if nuevo != js.texto(cama["TS_INGRESO"])[:16] and legible:
            cama["TS_INGRESO"] = nuevo
    # Al corregir un turno pasado la cama no se guarda: lo que manda es el ingreso ya escrito, no el del formulario.
    salen = [] if ingreso_libre or pasado else rango.evaluaciones_que_salen(patient_id, cama_antes, cama, ahora)
    sin_ingreso = bool(salen) and rango.piso(cama_antes, ahora) is None
    if sin_ingreso:   # no se inventa un ingreso que deje afuera lo propio: queda vacío y lo escribe Coordinación
        cama.update({k: js.o(cama_antes.get(k), "") for k in ("FECHA_INGRESO", "TS_INGRESO")})
    elif salen:
        return err(rango.motivo_que_salen(salen), VALIDACION)
    if not ingreso_libre and not pasado and cama["TS_INGRESO"] != cama_antes.get("TS_INGRESO"):
        cama.update(rango.espejo_propio(cama, patient_id, ahora))
    rechazo = evaluaciones_fuera_de_rango(datos, cama_antes if pasado else cama, id_evolucion, fecha, turno, ahora=ahora)
    if rechazo:
        return rechazo
    if js.verdad(cama.get("FECHA_INGRESO")):
        datos["DIA_ESTADIA"] = fechas.dias_entre(cama["FECHA_INGRESO"], fecha)
    elif sin_ingreso:
        datos["DIA_ESTADIA"] = ""   # no se sabe: no vale el que mande el formulario
    if sin_ingreso or js.verdad(cama.get("FECHA_INGRESO")):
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
        # Diego cae al nombre del paciente si no hay diagnóstico; aquí no (TIMELINE.TEXTO va en claro).
        hitos.append({"tipo": "ingreso", "texto": "Ingreso UCI. Dx: " + js.texto(js.o(evo.get("PAC_DIAGNOSTICO"),
                      "Sin especificar")), "autor": firma, "autorEmail": email})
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
    if pasado:
        # Corrección de un turno anterior al último de la cama: la evolución queda, la cama no retrocede.
        exigir(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {"TIMELINE_JSON": tl}), "la cama " + id_cama)
    else:
        sync_cama_desde_evolucion(id_cama, cama, evo, turno, turno_key, fecha, patient_id, fila_cama, tl, ahora=ahora)
    aviso_eval = eval_desde_evolucion(evo, id_cama, id_evolucion, ctx, ahora=ahora)
    if es_verdadero(evo.get("EXT_REINTUB")):
        registrar_reintubacion(evo, id_cama, id_evolucion, fecha, turno, ctx, evos_cama(), ahora=ahora)
    else:
        quitar_reintubacion(id_evolucion)
    accion = ("crear (fila aparte: la cama rotó sin alta)" if ubic.get("ajena") else "crear") if es_nuevo else "actualizar"
    aviso = ""
    if sin_ingreso:
        aviso = ("La cama no tiene fecha de ingreso y el paciente tiene evaluaciones de antes de este turno. La evolución se "
                 "guardó; pide a Coordinación que escriba la fecha de ingreso.")
    elif anoche and not pasado and ts_fecha(cama["TS_INGRESO"]) == anoche:
        aviso = "La hora de ingreso es de anoche: quedó el " + _dma_hora(cama["TS_INGRESO"]) + "."
    return ok({"idEvolucion": id_evolucion, "idCama": id_cama, "patientId": patient_id, "turnoKey": turno_key,
               "accion": accion, "entidad": EVO, "TEXTO_GENERADO": js.o(evo.get("TEXTO_GENERADO"), ""),
               "avisoIngreso": " ".join(x for x in (aviso, aviso_eval) if x)})   # siempre, como Diego 7.32 ("" = sin aviso; la pantalla solo mira si trae texto)


def _dma_hora(ts) -> str:
    t = s(ts)
    return f"{t[8:10]}-{t[5:7]}-{t[:4]} a las {t[11:16]}"


def _msg_ingreso_futuro(ts) -> str:
    return (f"La hora de ingreso ({_dma_hora(ts)}) queda en el futuro. No se guardó nada. Corrige la fecha o la hora de "
            "ingreso; si la fecha está bloqueada, la cambia Coordinación.")


def _rechazo_por_cama(datos, fila_cama, cama, id_cama, fecha, ctx=None) -> "dict | None":
    """Lo que la revisión de seguridad del PR #51 exige antes de escribir: la cama existe, el PATIENT_ID que manda
    el cliente (la pantalla de Diego no lo manda) es el de la cama, una cama libre solo se escribe con un ingreso y el
    turno no es anterior al ingreso del paciente de la cama."""
    if fila_cama is None:
        return err(f"La cama {id_cama} no existe.", VALIDACION)
    pid_cama = js.recortar(s(cama.get("PATIENT_ID")))
    pid_cli = js.recortar(s(datos.get("PATIENT_ID")))
    if not es_verdadero(cama.get("OCUPADA")):
        if not es_verdadero(datos.get("ES_INGRESO")):
            return err(f"La cama {id_cama} está libre: un paciente nuevo se registra con «+ Ingresar Paciente». "
                       "No se guardó nada.", VALIDACION)
        if pid_cli:
            return err(f"La cama {id_cama} está libre: un ingreso no trae PATIENT_ID. No se guardó nada.", VALIDACION)
        cama["PATIENT_ID"] = ""   # un resto de un episodio anterior no se hereda
        cama["RUT"] = cama["COD_HOSPITAL"] = ""   # menos aún su identidad (RUT obligatorio, 13-dic-2026)
        # La pantalla del RCE ingresa por aquí, no por INGRESAR_PACIENTE: la misma regla en las dos puertas.
        rut, cod = datos.get("PAC_RUT"), datos.get("PAC_COD_HOSPITAL")
        return falta_identificacion(rut, cod) or ya_hospitalizado(rut, cod, id_cama)
    if (ctx or {}).get("pantalla") and es_verdadero(datos.get("ES_INGRESO")) and not pid_cli:
        # M1 de la revisión del PR #79: un formulario de ingreso abierto con la cama libre (sin paciente, exento en
        # pid_pantalla._exige) llega cuando otro kine ya ingresó a alguien. Sin este freno ES_INGRESO se bajaba a False
        # y la evolución se escribía sobre ese paciente. Desde la pantalla se rechaza; por el `token` del cuerpo sigue la
        # paridad con Diego (el paciente es opcional, ver PESTANA_VIEJA.md).
        return err(f"La cama {id_cama} ya tiene un paciente: este formulario de ingreso se abrió cuando estaba libre "
                   "(una pestaña antigua). No se guardó nada. Cierra el formulario, recarga con 🔄 y vuelve a abrir "
                   f"la cama {id_cama}.", VALIDACION)
    otra = identidad_de_otra_cama(datos, cama, id_cama)
    if otra:
        return err(f"Los datos personales del formulario (nombre o RUT) son los del paciente de la cama {otra}, no los de "
                   f"la cama {id_cama}. No se guardó nada. Cierra el formulario y vuelve a abrir la cama {id_cama}.",
                   VALIDACION)
    if pid_cli and not pid_coincide(pid_cli, cama, id_cama):
        # Diego 0b22283 (falla 1) ya rechaza igual; el mensaje es el suyo. Una cama ocupada sin PATIENT_ID se nombra
        # con el marcador `sin-pid:<cama>` (camas.pid_coincide): desde la pantalla el paciente es obligatorio.
        return err(f"Este formulario es de un paciente que ya no está en la cama {id_cama} (una pestaña antigua). "
                   f"No se guardó nada. Cierra el formulario, toca 🔄 y vuelve a abrir la cama {id_cama}.", VALIDACION)
    fi = stat_iso(cama.get("FECHA_INGRESO"))
    # Con la cama ocupada ES_INGRESO no cuenta: el chequeo de fecha corre siempre.
    if _FECHA.fullmatch(fi or "") and js.menor(fecha, fechas.restar_dias(fi, 1)):
        return err(f"El turno es anterior al ingreso del paciente que está hoy en la cama {id_cama}: no se guarda "
                   "sobre él. No se guardó nada.", VALIDACION)
    return None


def _norm_nombre(x) -> str:
    """norm de _identidadDeOtraCama: minúsculas, sin tildes (NFD sin U+0300-U+036F), espacios colapsados."""
    t = unicodedata.normalize("NFD", js.texto(x).lower() if js.verdad(x) else "")
    t = "".join(c for c in t if not 0x300 <= ord(c) <= 0x36F)
    return re.sub(r"\s+", " ", t).strip()


def _rut_n(x) -> str:
    return re.sub(r"[^0-9kK]", "", js.texto(x) if js.verdad(x) else "").upper()


def identidad_de_otra_cama(datos, cama, id_cama) -> str:
    """_identidadDeOtraCama (Diego 0b22283, 7.24): si el nombre o el RUT del formulario NO son los de esta cama y SÍ son
    los del paciente de OTRA cama ocupada, esa cama (el formulario está mezclado); si no, ''. No aplica a una cama
    libre (un ingreso de verdad: existen los homónimos). Diferencia deliberada (revisión del PR #72, M1): Diego también
    se lo salta si el cliente manda ES_INGRESO; aquí no, porque con la cama ocupada ES_INGRESO no cuenta (el flag lo
    pone la pantalla y apagaba el freno de un formulario mezclado)."""
    nom, rut = _norm_nombre(datos.get("PAC_NOMBRE")), _rut_n(datos.get("PAC_RUT"))
    if re.fullmatch(r"n\.?\s*n\.?\s*[0-9]*|(sin nombre|desconocid[oa])\b.*", nom):
        nom = ""   # dos NN no son un formulario mezclado: no puede frenar la evolución (13-dic-2026)
    if not cama or not es_verdadero(cama.get("OCUPADA")):
        return ""
    nom_propio = bool(nom) and bool(_norm_nombre(cama.get("NOMBRE"))) and nom != _norm_nombre(cama.get("NOMBRE"))
    rut_propio = bool(rut) and rut != _rut_n(cama.get("RUT"))
    if not nom_propio and not rut_propio:
        return ""
    for c in repo.leer("CAMAS_ESTADO"):
        if js.texto(c.get("ID_CAMA")) == js.texto(id_cama) or not es_verdadero(c.get("OCUPADA")):
            continue
        if ((rut_propio and _rut_n(c.get("RUT")) and _rut_n(c.get("RUT")) == rut)
                or (nom_propio and _norm_nombre(c.get("NOMBRE")) and _norm_nombre(c.get("NOMBRE")) == nom)):
            return js.texto(c.get("ID_CAMA"))
    return ""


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


def anular_evento(datos: dict, ctx: "dict | None", *, ahora) -> dict:
    id_cama = js.texto(js.o(datos.get("idCama"), datos.get("ID_CAMA"), ""))
    turno_key = js.texto(js.o(datos.get("turnoKey"), datos.get("TURNO_KEY"), ""))
    tipo = js.texto(js.o(datos.get("tipo"), ""))
    if not id_cama or not turno_key or not tipo:
        return err("Faltan idCama/turnoKey/tipo.", VALIDACION)
    # Diego 0b22283 (7.26): anular exige un motivo (de la lista de la pantalla u «Otro: …»; el servidor de Diego solo
    # mira el largo). Aquí además queda en la copia de lo anulado (AUDIT_LOG ANULAR_EVENTO_COPIA, cifrada). Revisión del
    # PR #72 (m1): solo texto; Diego hace String(x) y `true`, 12345 o un objeto pasaban como motivo.
    motivo_cli = datos.get("motivo")
    motivo = js.recortar(motivo_cli) if isinstance(motivo_cli, str) else ""
    if largo_utf16(motivo) < 4:
        return err("Elige el motivo de la anulación.", VALIDACION)
    if tipo not in _GRUPOS:
        return err("Tipo de evento desconocido: " + tipo, VALIDACION)
    pid_cli = js.texto(js.o(datos.get("patientId"), ""))
    return con_candado("anularEvento", lambda: _anular_validado(id_cama, turno_key, tipo, pid_cli, ctx or {}, ahora,
                                                               cortar_utf16(motivo, 200)))


def _anular_validado(id_cama, turno_key, tipo, pid_cli, ctx, ahora, motivo="") -> dict:
    """Las lecturas y validaciones de anularEvento, ahora dentro del candado (Diego las hace antes de tomarlo)."""
    ubic = ubicar_evolucion_de_turno(pid_cli, turno_key, id_cama)
    if ubic and ubic.get("ambigua"):
        return err(f"La cama {id_cama} tuvo dos pacientes en ese turno: hay que indicar de cuál se está hablando.", VALIDACION)
    if not ubic:
        return err("No existe evolución para ese turno.", VALIDACION)
    if not ubic.get("vivo"):
        return err("Esa evolución ya está en el archivo (el paciente egresó): no se puede anular un evento desde ella.",
                   VALIDACION)
    evo = ubic["obj"]
    cama_act = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
    if cama_act is None:
        return err(f"La cama {id_cama} no existe.", VALIDACION)
    pid_cama, pid_evo = s(cama_act.get("PATIENT_ID")), s(evo.get("PATIENT_ID"))
    if not es_verdadero(cama_act.get("OCUPADA")) or not pid_cama:
        return err(f"La cama {id_cama} está libre: anular desde aquí la volvería a ocupar.", VALIDACION)
    if not pid_evo:
        # Diego deja pasar una evolución legada sin PATIENT_ID: el cruce de paciente no puede hacerse y anular le
        # reescribiría el estado al paciente de la cama. Solo pasaría si la cama tampoco tuviera PATIENT_ID, y una
        # cama sin PATIENT_ID ya se rechaza arriba.
        return err("Esa evolución no tiene paciente asociado (registro antiguo): no se puede anular un evento desde "
                   "ella. Avisar a coordinación.", VALIDACION)
    if pid_cama != pid_evo:
        return err(f"Esa evolución es de un episodio anterior de la cama {id_cama}. Anular desde aquí le reescribiría "
                   "el estado al paciente que está ahora.", VALIDACION)
    posteriores = [e for e in leer_donde(EVO, "PATIENT_ID", evo.get("PATIENT_ID"))
                   if js.menor(turno_key, js.texto(e.get("TURNO_KEY")))]
    if posteriores:
        return err(f"Solo se puede anular un evento desde la ÚLTIMA evolución del paciente (hay {len(posteriores)} "
                   "turnos posteriores que se construyeron sobre este estado).", VALIDACION)
    tipos = [tipo] + (["reintub"] if tipo == "pve_ext" and es_verdadero(evo.get("EXT_REINTUB")) else [])
    return _anular(evo, tipo, tipos, id_cama, turno_key, ctx, ahora, motivo)


def _copia_de_lo_anulado(evo, tipos) -> dict:
    campos = {c: evo.get(c) for t in tipos for c in _GRUPOS[t] if s(evo.get(c)) != ""}
    otros = ("N_REINTUB", "PROC_JSON") + (() if tipos[0] in ("cambio_tot", "cambio_tqt") else
                                          ("VENT_VIA_AEREA_FINAL", "VENT_SOPORTE_FINAL", "VENT_MODO_FINAL",
                                           "DIAS_VM_PREVIOS"))
    for c in otros:
        if s(evo.get(c)) != "":
            campos[c] = evo.get(c)
    return {"tipos": tipos, "turnoKey": s(evo.get("TURNO_KEY")), "antes": campos}


def _anular(evo, tipo, tipos, id_cama, turno_key, ctx, ahora, motivo="") -> dict:
    copia = _copia_de_lo_anulado(evo, tipos)
    copia["motivo"] = motivo
    try:
        procs_antes = js.parse(s(js.o(evo.get("PROC_JSON"), "[]")))
    except ValueError:
        procs_antes = []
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
    from .kaptus_lote import refrescar_escalas
    refrescar_escalas(evo.get("PATIENT_ID"), ahora=ahora)   # la cama recibió la escala escrita en la evolución
    quitados = [p for p in (procs_antes if isinstance(procs_antes, list) else []) if p not in procs]
    copia["hitosQuitados"] = quitar_hitos_anulados(id_cama, s(evo.get("PATIENT_ID")), fecha, js.texto(evo.get("TURNO")),
                                                   quitados)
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
            exigir(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, campos), "la cama " + id_cama)
    # Copia de lo anulado (RESUMEN se guarda cifrado): Diego no la deja y el borrado no se puede deshacer. Va en la
    # misma transacción, en la bitácora o en su repuesto: sin copia no hay anulación.
    auditoria.auditar(ahora, email=js.o(ctx.get("email"), ""), firma=js.o(ctx.get("firma"), ""), accion="ANULAR_EVENTO_COPIA",
                      entidad=EVO, id_entidad=js.texto(js.o(evo.get("ID_EVOLUCION"), "")),
                      patient_id=js.texto(js.o(evo.get("PATIENT_ID"), "")), resumen=js.stringify(copia))
    return ok({"idEvolucion": evo.get("ID_EVOLUCION"), "idCama": id_cama, "patientId": js.o(evo.get("PATIENT_ID"), ""),
               "turnoKey": turno_key, "accion": "anular_" + "+".join(tipos), "entidad": EVO,
               "TEXTO_GENERADO": js.o(evo.get("TEXTO_GENERADO"), "")})


__all__ = ["guardar_evolucion", "anular_evento", "INTERNO"]
