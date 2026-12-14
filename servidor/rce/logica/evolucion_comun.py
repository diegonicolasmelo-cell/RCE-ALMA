"""Piezas comunes de GUARDAR_EVOLUCION y ANULAR_EVENTO (v2/svc_evoluciones.gs, dominio_validacion.gs,
dominio_calculos.gs e infra_fechas.gs; commit de Diego 499358a): validación del payload, cálculos respiratorios,
fechas del turno, la evolución previa y la sincronización de la cama (`_syncCamaDesdeEvolucion`).

`d.get(k)` hace de `d.k` de JS; donde Diego distingue «la llave no vino» (undefined) de null o '', se pregunta
`k in d`. Las filas de la cama y de las evoluciones son objetos completos (`camas.completa`): todas las columnas,
vacías = '' (como `esquemaFilaAObjeto` en Apps Script)."""
import math
import re

from tens.formato import cortar_utf16, largo_utf16

from . import coordinacion, fechas, js, rango, repo
from .camas import (apache_norm, codigo_identifica, completa, flotante, redondear, rut_identifica, rut_normal,
                    ts_desde_hora)
from .config import es_verdadero

EVO = "EVOLUCIONES"


def s(x) -> str:
    return js.texto(js.o(x, ""))


def val(a, b):
    """val(a, b) de _syncCamaDesdeEvolucion: a si viene (no undefined/null/''), si no `b || ''`."""
    if a is not None and not (isinstance(a, str) and a == ""):
        return a
    return js.o(b, "")


def vv(x) -> bool:
    """`x === true || String(x) === 'true'`."""
    return x is True or js.texto(x) == "true"


# --- Validación (dominio_validacion.gs) ----------------------------------------------------------------------------

def _rango(errs, val_, etiqueta, minimo, maximo, entero):
    from .camas import _rango as rango
    rango(errs, val_, etiqueta, minimo, maximo, entero)


def validar_pve(d) -> list:
    errs = []

    def v3(x):
        return x is True or js.texto(x) in ("true", "TRUE")
    if s(d.get("PVE_VAL")) == "si" and v3(d.get("PVE_SUP_SIN_EXT")):
        if s(d.get("PVE_RESULTADO")) != "superada":
            errs.append("PVE: «no se extubó» solo aplica a una PVE superada.")
        raz = js.recortar(s(d.get("PVE_SUP_SIN_EXT_RAZ")))
        if not raz:
            errs.append("PVE superada sin extubar: indica por qué no se extubó.")
        if re.fullmatch(r"otra", raz, re.I):
            errs.append("PVE superada sin extubar: «Otra» necesita que describas el motivo.")
        if v3(d.get("EXT_OCURRIO")):
            errs.append("PVE superada sin extubar: no puede venir marcada una extubación en el mismo turno.")
        return errs
    if s(d.get("PVE_VAL")) != "no":
        return errs
    if v3(d.get("EXT_OCURRIO")) and s(d.get("EXT_TIPO")) != "sin_condiciones":
        return errs
    raz = js.recortar(s(d.get("PVE_SC_RAZON")))
    if not raz:
        errs.append("PVE: indica por qué NO se realizó la prueba de ventilación espontánea.")
        return errs
    if raz == "Otra" and not js.recortar(s(d.get("PVE_SC_DET"))):
        errs.append(f"PVE: «{raz}» necesita que describas el motivo.")
    return errs


def validar_payload_evolucion(d) -> list:
    if not d:
        return ["Payload vacío"]
    errs = []
    if not js.verdad(d.get("ID_CAMA")) and not js.verdad(d.get("idCama")):
        errs.append("Falta ID_CAMA")
    if not js.verdad(d.get("TURNO_KEY")) and not js.verdad(d.get("turnoKey")):
        errs.append("Falta TURNO_KEY")
    if not js.verdad(d.get("PLAN_FIRMA_KINE")) or js.recortar(js.texto(d.get("PLAN_FIRMA_KINE"))) == "":
        errs.append("Falta firma del kinesiólogo")
    if vv(d.get("ES_INGRESO")) and (not js.verdad(d.get("PAC_NOMBRE")) or js.recortar(js.texto(d.get("PAC_NOMBRE"))) == ""):
        errs.append("Falta nombre del paciente (ingreso)")
    _rango(errs, d.get("PAC_EDAD"), "Edad", 15, 110, True)
    _rango(errs, d.get("PAC_TALLA"), "Talla (cm)", 100, 230, False)
    _rango(errs, d.get("VENT_FIO2"), "FiO₂ (%)", 21, 100, False)
    _rango(errs, d.get("VENT_SPO2"), "SpO₂ (%)", 0, 100, False)
    _rango(errs, d.get("VENT_VT"), "VT (ml)", 50, 1500, False)
    _rango(errs, d.get("VENT_FR"), "FR (rpm)", 4, 60, False)
    _rango(errs, d.get("PAC_BARTHEL"), "Barthel", 0, 100, True)
    if js.verdad(d.get("VENT_PEEP")):
        p = flotante(d.get("VENT_PEEP"))
        if not math.isnan(p) and p > 30:
            errs.append("PEEP > 30 cmH₂O — verificar: " + js.texto(d.get("VENT_PEEP")))
    errs.extend(validar_pve(d))
    return errs


def validar_transicion_va(d, cama) -> list:
    errs = []
    if vv(d.get("ES_INGRESO")):
        return errs
    ini = js.recortar(s(cama.get("VIA_AEREA")))
    if not ini or not js.verdad(cama.get("PATIENT_ID")):
        return errs
    va = js.recortar(s(js.o(d.get("VENT_VIA_AEREA_FINAL"), d.get("VENT_VIA_AEREA"))))
    if not va or va == ini:
        return errs
    if any(vv(d.get(k)) for k in ("EXT_OCURRIO", "INTUB_OCURRIO", "EXT_REINTUB", "TQT_OCURRIO", "DECAN_OCURRIO")):
        return errs

    def inv(x):
        return x in ("TOT", "TQT")
    motivo = js.recortar(s(d.get("TRANS_MOTIVO")))

    def falta(msg):
        if largo_utf16(motivo) < 5:
            errs.append(msg)
    pie = " Decláralo en «¿Qué pasó hoy con la vía aérea?» o escribe por qué."
    if ini == "TOT" and va == "TQT" and not vv(d.get("TQT_OCURRIO")):
        falta("Venía con TOT y queda con TQT, pero no hay traqueostomía registrada." + pie)
    if ini == "TOT" and not inv(va) and not vv(d.get("EXT_OCURRIO")):
        falta(f"Venía con TOT y queda con {va}, pero no hay extubación registrada." + pie)
    if ini == "TQT" and not inv(va) and not vv(d.get("DECAN_OCURRIO")):
        falta(f"Venía con TQT y queda con {va}, pero no hay decanulación registrada." + pie)
    if not inv(ini) and inv(va) and not vv(d.get("INTUB_OCURRIO")) and not vv(d.get("EXT_REINTUB")) and not vv(d.get("TQT_OCURRIO")):
        falta(f"Venía con {ini} y queda con {va}, pero no hay intubación ni reintubación registrada." + pie)
    return errs


def ktm_cantidad(x) -> str:
    n = js.entero(x)
    return js.texto(min(9, max(1, 1 if n is None else n)))


# --- Cálculos (dominio_calculos.gs) --------------------------------------------------------------------------------

def _r(x: float, d: int):
    """Math.round(x * 10^d) / 10^d, escrito como número de JS."""
    f = 10 ** d
    y = redondear(x * f) / f
    return int(y) if float(y).is_integer() else y


def calcular_respiratorio(evo: dict) -> dict:
    def n(k):
        x = flotante(evo.get(k)) if not isinstance(evo.get(k), (list, dict)) else math.nan
        return 0.0 if (math.isnan(x) or x == 0) else x
    vt, fr, peep, ppl = n("VENT_VT"), n("VENT_FR"), n("VENT_PEEP"), n("VENT_PPL")
    flujo, ti, fio2, spo2, pi = n("VENT_FLUJO"), n("VENT_TI"), n("VENT_FIO2"), n("VENT_SPO2"), n("PAC_PESO_IDEAL")
    modo = js.o(evo.get("VENT_MODO"), "")
    calc = {}
    if vt > 0 and pi > 0:
        calc["CALC_ML_KG"] = _r(vt / pi, 1)
    if vt > 0 and fr > 0:
        calc["CALC_VOL_MIN"] = _r(vt * fr / 1000, 2)
    if modo in ("ACVC", "ACPC") and flujo > 0 and fr > 0 and ti > 0:
        te = 60 / fr - ti
        if te > 0:
            calc["CALC_IE"] = "1:" + js.numero(_r(te / ti, 1))
    peep_tot = peep + n("VENT_AUTOPEEP")
    if ppl > 0 and peep >= 0:
        calc["CALC_DP"] = _r(ppl - peep_tot, 1)
    if vt > 0 and ppl > 0 and (ppl - peep_tot) > 0:
        calc["CALC_CESR"] = _r(vt / (ppl - peep_tot), 1)
    if modo in ("CPAP/PS", "CFLEX", "S/T") and fr > 0 and vt > 0:
        calc["CALC_TOBIN"] = _r(fr / (vt / 1000), 1)
    if modo in ("CNAF", "OAF/CTAF", "CTAF") and spo2 > 0 and fio2 > 0 and fr > 0:
        calc["CALC_IROX"] = _r((spo2 / (fio2 / 100)) / fr, 2)
    return calc


# --- Fechas (infra_fechas.gs) --------------------------------------------------------------------------------------

def ref_turno(fecha_iso, turno) -> dict:
    f = s(fecha_iso)[:10]
    if js.texto(turno) == "Noche":
        return {"fecha": fechas.restar_dias(f, -1), "hora": "03:00"}
    return {"fecha": f, "hora": "15:00"}


def ts_evento_turno(fecha, turno, hora) -> str:
    f = s(fecha)[:10]
    if not f:
        return ""
    h = fechas.hora_valida(hora)
    if not h:
        r = ref_turno(f, turno)
        return r["fecha"] + " " + r["hora"]
    if js.texto(turno) == "Noche" and int(h[:2]) < 12:
        f = fechas.restar_dias(f, -1)
    return f + " " + h


def ts_fecha(ts) -> str:
    return s(ts)[:10]


def ts_hora(ts) -> str:
    return fechas.hora_valida(s(ts)[11:16])


def vm_por_horas() -> bool:
    from . import config
    return js.recortar(js.texto(js.o(config.valor("VM_POR_HORAS", "TRUE"), "TRUE"))).upper() != "FALSE"


def ingreso_escrito(d) -> bool:
    return re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s(d.get("PAC_FECHA_INGRESO") if d else "")) is not None


# --- Evolución previa: la de la parte 1 (evoluciones_lectura.obtener_evolucion_previa) -------------------------------

def evolucion_previa(turno_key, evos: list):
    """El objeto de obtenerEvolucionPrevia (con `_PREVIA_DIA` y `_VFON_HORAS`), o None."""
    from .evoluciones_lectura import obtener_evolucion_previa
    r = obtener_evolucion_previa(None, turno_key, evos)
    return r["data"] if r.get("ok") else None


# --- Dispositivos (fechas editadas en la tarjeta) ------------------------------------------------------------------

_DISP_PUERTAS = (("hme", "DISP_HME_FECHA", "DISP_HME_FECHA"), ("hepa", "DISP_HEPA_FECHA", "DISP_HEPA_FECHA"),
                 ("tc", "VENT_FECHA_SONDA", "DISP_TC_FECHA"))


def disp_orig_de(d):
    try:
        j = js.parse(s(d.get("DISP_ORIG_JSON") if d else "") or "null")
    except ValueError:
        return None
    return j if isinstance(j, dict) else None   # un arreglo también es objeto en JS, pero no trae las llaves


def disp_iso(x) -> str:
    return js.texto(x)[:10] if js.verdad(x) else ""


def disp_aplicar_ultima_edicion(datos: dict, cama: dict, orig) -> None:
    if not orig or cama is None:
        return
    for k, payload, en_cama in _DISP_PUERTAS:
        antes = datos.get(payload)
        bueno = antes
        if k in orig:
            o, p, c = disp_iso(orig[k]), disp_iso(antes), disp_iso(cama.get(en_cama))
            if p == o and c != o:
                bueno = cama.get(en_cama)
        if disp_iso(bueno) != disp_iso(antes):
            datos[payload] = disp_iso(bueno)


def disp_sello_edicion(cama, evo, fecha, ahora) -> str:
    try:
        sello = js.parse(s(cama.get("DISP_EDIT_JSON")) or "{}") if cama else {}
    except ValueError:
        sello = {}
    if not js.verdad(sello) or not isinstance(sello, dict):
        sello = {} if not isinstance(sello, list) else sello
    for k, payload, en_cama in _DISP_PUERTAS:
        nuevo, viejo = disp_iso(evo.get(payload)), disp_iso(cama.get(en_cama) if cama else None)
        if nuevo and nuevo != viejo and isinstance(sello, dict):
            sello[k] = {"ts": fechas.ahora_ts(ahora), "f": s(evo.get("PLAN_FIRMA_KINE")), "o": "evolucion", "t": s(fecha)}
    return js.stringify(sello)


# --- Sincronización de la cama (_syncCamaDesdeEvolucion) -----------------------------------------------------------

def _metas_leer(texto):
    try:
        m = js.parse(s(texto) or "{}")
    except ValueError:
        return None
    return m if isinstance(m, dict) and m else None


def sync_cama_desde_evolucion(id_cama, cama, evo, turno, turno_key, fecha, patient_id, fila_cama, timeline_json,
                              *, ahora) -> None:
    def ev(k):
        return evo.get(k)
    cama = rango.espejo_vigente({**cama, "OCUPADA": True}, ahora)   # el espejo de otro paciente no se arrastra
    es_ingreso = es_verdadero(ev("ES_INGRESO"))
    va_fin = js.o(ev("VENT_VIA_AEREA_FINAL"), ev("VENT_VIA_AEREA"), "")
    sop_fin = js.o(ev("VENT_SOPORTE_FINAL"), ev("VENT_SOPORTE"), "")
    modo_fin = js.o(ev("VENT_MODO_FINAL"), ev("VENT_MODO"), "")
    sop_new = js.o(sop_fin, cama.get("SOPORTE"), "Ambiente")
    sop_ant = js.o(cama.get("SOPORTE"), "")
    es_vent = sop_new in ("VM", "VNI")
    sop_corr = coordinacion.campo_corregido(cama, "FECHA_INICIO_SOPORTE")
    va_corr = coordinacion.campo_corregido(cama, "FECHA_INICIO_VA")
    marcas = None
    horas_ev = (fechas.hora_valida(ev("INTUB_HORA")), fechas.hora_valida(ev("REINTUB_HORA")), fechas.hora_valida(ev("TQT_HORA")))
    hora_ev = js.o(*horas_ev)
    if not es_vent:
        f_sop, h_sop = js.o(cama.get("FECHA_INICIO_SOPORTE"), ""), js.o(cama.get("TS_INICIO_SOPORTE"), "")
    elif sop_corr and sop_new == sop_ant:
        f_sop, h_sop = cama.get("FECHA_INICIO_SOPORTE"), js.o(cama.get("TS_INICIO_SOPORTE"), "")
    elif sop_new != sop_ant or not js.verdad(cama.get("FECHA_INICIO_SOPORTE")):
        f_sop = fecha
        h_sop = js.o(ts_desde_hora(hora_ev, ahora=ahora), fechas.ts(ahora))
        if es_ingreso and js.verdad(cama.get("TS_INGRESO")) and ingreso_escrito(evo) and not any(horas_ev):
            f_sop, h_sop = js.o(ts_fecha(cama.get("TS_INGRESO")), f_sop), cama.get("TS_INGRESO")
    else:
        f_sop, h_sop = cama.get("FECHA_INICIO_SOPORTE"), js.o(cama.get("TS_INICIO_SOPORTE"), "")
    deja_vm = sop_ant == "VM" and sop_new != "VM"
    hact = es_verdadero(ev("VENT_H_ACTIVA"))
    humid_nueva = s(ev("DISP_HUMID_FECHA"))[:10]
    humid_final = js.o(humid_nueva, s(cama.get("DISP_HUMID_FECHA"))[:10], fecha) if (hact or humid_nueva) else ""

    try:
        wean = js.parse(js.o(cama.get("WEAN_PVE_JSON"), "{}"))
        wean = wean if js.verdad(wean) else {}
    except (ValueError, TypeError):
        wean = {}
    if ev("PVE_VAL") == "si" and js.verdad(ev("PVE_RESULTADO")) and isinstance(wean, dict):
        wean[turno_key] = ev("PVE_RESULTADO")

    cand_pve = False
    if sop_new == "VM" and ev("PVE_VAL") not in ("si", "nc"):
        def n(k):
            x = ev(k)
            return flotante(x) if not isinstance(x, (list, dict)) else math.nan
        dva_txt = s(ev("HEMO_DVA"))
        cand_pve = (n("VENT_FIO2") > 0 and n("VENT_FIO2") <= 50 and n("VENT_PEEP") > 0 and n("VENT_PEEP") <= 8
                    and n("VENT_SPO2") >= 90 and ev("HEMO_ESTADO") != "Inestable"
                    and (dva_txt == "" or re.search(r"sin requerimientos|dosis bajas", dva_txt, re.I) is not None)
                    and not es_verdadero(ev("SED_BNM")))

    va_new = js.o(va_fin, cama.get("VIA_AEREA"), "Natural")
    va_ant = js.o(cama.get("VIA_AEREA"), "")
    if va_new == "Natural":
        f_va = h_va = ""
    elif va_corr and va_new == va_ant:
        f_va, h_va = cama.get("FECHA_INICIO_VA"), js.o(cama.get("TS_INICIO_VA"), "")
    elif va_new != va_ant or not js.verdad(cama.get("FECHA_INICIO_VA")):
        dias_prev = js.entero(ev("VA_EXTERNO_DIAS")) or 0
        f_va = fechas.restar_dias(fecha, dias_prev) if (es_verdadero(ev("VA_EXTERNO")) and dias_prev > 0) else fecha
        h_va = js.o(ts_desde_hora(hora_ev, ahora=ahora), fechas.ts(ahora))
        if (es_ingreso and js.verdad(cama.get("TS_INGRESO")) and ingreso_escrito(evo)
                and not es_verdadero(ev("VA_EXTERNO")) and not any(horas_ev)):
            f_va, h_va = js.o(ts_fecha(cama.get("TS_INGRESO")), f_va), cama.get("TS_INGRESO")
    else:
        f_va, h_va = cama.get("FECHA_INICIO_VA"), js.o(cama.get("TS_INICIO_VA"), "")

    if (sop_corr and sop_new != sop_ant) or (va_corr and va_new != va_ant):
        corr = coordinacion.correcciones(cama)
        if sop_corr and sop_new != sop_ant:
            corr = [x for x in corr if not js.verdad(x) or not isinstance(x, dict) or x.get("c") != "FECHA_INICIO_SOPORTE"]
        if va_corr and va_new != va_ant:
            corr = [x for x in corr if not js.verdad(x) or not isinstance(x, dict) or x.get("c") != "FECHA_INICIO_VA"]
        marcas = js.stringify(corr) if corr else ""

    tot_n = val(ev("INTUB_TOT_N"), val(ev("VENT_TOT_NUM"), cama.get("TOT_NUMERO")))
    tot_cm = val(ev("INTUB_TOT_CM"), val(ev("VENT_TOT_CM"), cama.get("TOT_CM_LABIO")))
    tqt_tipo = val(ev("VENT_TQT_TIPO"), cama.get("TQT_TIPO"))
    tqt_cal = val(ev("VENT_TQT_CALIBRE"), cama.get("TQT_CALIBRE"))
    cambio_va = any(s(x) != s(cama.get(k)) for k, x in (("TOT_NUMERO", tot_n), ("TOT_CM_LABIO", tot_cm),
                                                        ("TQT_TIPO", tqt_tipo), ("TQT_CALIBRE", tqt_cal)))
    firma = s(ev("PLAN_FIRMA_KINE"))

    def serie(col, ult, fec, fir):
        hoy = val(ev(col), "") != ""
        return {ult: val(ev(col), cama.get(ult)), fec: fecha if hoy else js.o(cama.get(fec), ""),
                fir: firma if hoy else js.o(cama.get(fir), "")}

    def activo(k):
        x = ev(k)
        return es_verdadero(cama.get(k)) if (x == "" and isinstance(x, str)) or x is None else es_verdadero(x)

    def fecha_activo(k, kf):
        x = ev(k)
        if es_verdadero(x) and not es_verdadero(cama.get(k)):
            return fecha
        return js.o(cama.get(kf), "") if (es_verdadero(x) or (x == "" and isinstance(x, str)) or x is None) else ""

    if es_verdadero(ev("VA_EXTERNO")):
        va_prev = js.entero(ev("VA_EXTERNO_DIAS")) or 0
    else:
        va_prev = js.o(cama.get("VA_PREV_DIAS"), "") if "VA_EXTERNO" not in evo else 0

    # RUT obligatorio (13-dic-2026): la evolución se guarda siempre, pero un RUT o un código que no identifican a nadie
    # («-», «NN», dígito malo) no pisan al que la cama tiene. Diego escribe lo que venga.
    # Tampoco un formulario abierto antes pisa el RUT que Coordinación corrigió, como con las fechas.
    rut = ev("PAC_RUT") if rut_identifica(ev("PAC_RUT")) else cama.get("RUT")
    if rut_identifica(cama.get("RUT")) and coordinacion.campo_corregido(cama, "RUT"):
        rut = cama.get("RUT")
    cod_hosp = val(ev("PAC_COD_HOSPITAL"), cama.get("COD_HOSPITAL"))
    if codigo_identifica(cama.get("COD_HOSPITAL")) and not codigo_identifica(cod_hosp):
        cod_hosp = cama.get("COD_HOSPITAL")

    campos = {
        "OCUPADA": True, "STATUS_CAMA": "Ocupada", "PATIENT_ID": patient_id,
        "COD_PACIENTE": val(ev("COD_PACIENTE"), cama.get("COD_PACIENTE")),
        "NOMBRE": val(ev("PAC_NOMBRE"), cama.get("NOMBRE")), "EDAD": val(ev("PAC_EDAD"), cama.get("EDAD")),
        "SEXO": val(ev("PAC_SEXO"), cama.get("SEXO")), "RUT": rut_normal(rut),
        "COD_HOSPITAL": cortar_utf16(js.recortar(s(cod_hosp)), 20),
        "RESIDENTE": cortar_utf16(js.recortar(s(val(ev("PAC_RESIDENTE"), cama.get("RESIDENTE")))).upper(), 6),
        "TALLA_CM": val(ev("PAC_TALLA"), cama.get("TALLA_CM")),
        "PESO_IDEAL_KG": val(ev("PAC_PESO_IDEAL"), cama.get("PESO_IDEAL_KG")),
        "BARTHEL": val(ev("PAC_BARTHEL"), cama.get("BARTHEL")), "ECF": val(ev("PAC_ECF"), cama.get("ECF")),
        "DIAGNOSTICO": val(ev("PAC_DIAGNOSTICO"), cama.get("DIAGNOSTICO")),
        "DIAG_REM": val(ev("PAC_DIAG_REM"), cama.get("DIAG_REM")),
        "CHARLSON": val(ev("PAC_CHARLSON"), cama.get("CHARLSON")),
        "INGRESO_TIPO": val(ev("PAC_INGRESO_TIPO"), cama.get("INGRESO_TIPO")),
        "APACHE2": apache_norm(val(ev("PAC_APACHE2"), cama.get("APACHE2"))),
        "AISLAMIENTO": es_verdadero(ev("PAC_AISLAMIENTO")),
        "AISL_MICRO": val(ev("PAC_AISL_MICRO"), cama.get("AISL_MICRO")),
        "VIA_AEREA": js.o(val(va_fin, cama.get("VIA_AEREA")), "Natural"),
        "TOT_NUMERO": tot_n, "TOT_CM_LABIO": tot_cm, "TQT_TIPO": tqt_tipo, "TQT_CALIBRE": tqt_cal,
        "SOPORTE": sop_new, "MODO": val(modo_fin, cama.get("MODO")),
        "VA_PREV_DIAS": va_prev,
        "TS_DATOS_VA": fechas.ts(ahora) if cambio_va else js.o(cama.get("TS_DATOS_VA"), ""),
        "FASE_JSON": val(ev("FASE_JSON"), cama.get("FASE_JSON")),
        "KTM_NIVEL": (js.o(ev("KTM_NIVEL_KTR"), "") if es_verdadero(ev("KTM_REALIZADA"))
                      else (js.o(cama.get("KTM_NIVEL"), "") if turno == "Noche" else "")),
        "KTM_SUSP": es_verdadero(ev("KTM_SUSPENDIDA")),
        "FIRMA_KINE": val(ev("PLAN_FIRMA_KINE"), cama.get("FIRMA_KINE")), "AUTOR_EMAIL": js.o(ev("AUTOR_EMAIL"), ""),
        "CAT_RESP_PJE": val(ev("CAT_RESP_PJE"), cama.get("CAT_RESP_PJE")),
        "CAT_RESP_NIVEL": val(ev("CAT_RESP_NIVEL"), cama.get("CAT_RESP_NIVEL")),
        "CAT_MOTOR_PJE": val(ev("CAT_MOTOR_PJE"), cama.get("CAT_MOTOR_PJE")),
        "CAT_MOTOR_NIVEL": val(ev("CAT_MOTOR_NIVEL"), cama.get("CAT_MOTOR_NIVEL")),
        "ULT_COOP": val(ev("SED_COOPERACION"), cama.get("ULT_COOP")),
        **serie("EVAL_T_MRC", "ULT_MRC", "ULT_MRC_FECHA", "ULT_MRC_FIRMA"),
        **serie("EVAL_T_FSS", "ULT_FSS", "ULT_FSS_FECHA", "ULT_FSS_FIRMA"),
        "AET_ACTIVA": activo("AET_ACTIVA"), "AET_NIVEL": val(ev("AET_NIVEL"), cama.get("AET_NIVEL")),
        "AET_FECHA": fecha_activo("AET_ACTIVA", "AET_FECHA"),
        "UPOT_ACTIVO": activo("UPOT_ACTIVO"), "UPOT_MEDIDAS": val(ev("UPOT_MEDIDAS"), cama.get("UPOT_MEDIDAS")),
        "UPOT_FECHA": fecha_activo("UPOT_ACTIVO", "UPOT_FECHA"),
        "ULT_DINAMO": val(ev("EVAL_T_DINAMO"), cama.get("ULT_DINAMO")),
        "ULT_PS": val(ev("VENT_PS"), cama.get("ULT_PS")),
        **serie("EVAL_T_PIM", "ULT_PIM", "ULT_PIM_FECHA", "ULT_PIM_FIRMA"),
        "DISP_HME_FECHA": "" if (humid_final or (deja_vm and modo_fin != "HME")) else val(ev("DISP_HME_FECHA"), cama.get("DISP_HME_FECHA")),
        "DISP_HEPA_FECHA": "" if deja_vm else val(ev("DISP_HEPA_FECHA"), cama.get("DISP_HEPA_FECHA")),
        "DISP_TC_FECHA": "" if (deja_vm and va_new not in ("TOT", "TQT")) else val(ev("VENT_FECHA_SONDA"), cama.get("DISP_TC_FECHA")),
        "DISP_HUMID_FECHA": humid_final,
        "DISP_EDIT_JSON": disp_sello_edicion(cama, evo, fecha, ahora),
        "WEAN_PVE_JSON": js.stringify(wean),
        "WEAN_CAND_PVE": cand_pve,
        "ULTIMO_TURNO_KEY": turno_key,
        "FECHA_INGRESO": js.o(cama.get("FECHA_INGRESO"), fecha if es_ingreso else ""),
        "FECHA_INICIO_VA": f_va, "FECHA_INICIO_SOPORTE": f_sop, "TS_INICIO_VA": h_va, "TS_INICIO_SOPORTE": h_sop,
        "TS_INGRESO": js.o(cama.get("TS_INGRESO"), ""),
    }
    if marcas is not None:
        campos["CORRECCIONES_JSON"] = marcas
    ktr = js.entero(ev("RESP_KTR_CANT")) or 0
    ktm_turno = (js.o(ev("KTM_NIVEL_KTR"), "") if es_verdadero(ev("KTM_REALIZADA"))
                 else ("C" if es_verdadero(ev("KTM_SUSPENDIDA")) else ""))
    proc_str, firma_t = js.o(ev("PROC_RESUMEN"), ""), js.o(ev("PLAN_FIRMA_KINE"), "")
    if turno == "Dia":
        campos.update(TEXTO_EVO_DIA=js.o(ev("TEXTO_GENERADO"), ""), KTR_DIA=ktr, KTM_DIA=ktm_turno, PROC_DIA=proc_str,
                      FIRMA_DIA=firma_t, KEY_DIA=turno_key)
    else:
        campos.update(TEXTO_EVO_NOCHE=js.o(ev("TEXTO_GENERADO"), ""), KTR_NOCHE=ktr, PROC_NOCHE=proc_str,
                      FIRMA_NOCHE=firma_t, KEY_NOCHE=turno_key)
    if timeline_json is not None:
        campos["TIMELINE_JSON"] = timeline_json
    try:
        mk = js.parse(s(cama.get("VA_KAPTUS_JSON")) or "null")
        if isinstance(mk, dict) and mk.get("turnoKey") == turno_key:
            campos["VA_KAPTUS_JSON"] = ""
    except ValueError:
        pass
    mm = _metas_leer(cama.get("METAS_JSON")) or {}
    try:
        fl = js.parse(js.o(ev("FASE_JSON"), "[]"))
        fl = fl if js.verdad(fl) else []
        primero = fl[0] if isinstance(fl, (list, str)) and len(fl) else None
        fase_evo = js.recortar(s(primero))
    except ValueError:
        fase_evo = ""
    plan_evo = cortar_utf16(js.recortar(s(ev("PLAN_PLANES"))), 300)
    cambia = False
    if fase_evo and fase_evo != js.o(mm.get("fase"), ""):
        mm["fase"] = cortar_utf16(fase_evo, 80)
        cambia = True
    if plan_evo and plan_evo != js.o(mm.get("plan"), ""):
        mm["plan"] = plan_evo
        cambia = True
    if cambia:
        campos["METAS_JSON"] = js.stringify(mm)
        campos["TS_METAS"] = fechas.ts(ahora)[:16]
    if fila_cama:
        nueva = dict(cama)
        for k, x in campos.items():
            nueva[k] = "" if x is None else x
        repo.escribir_fila("CAMAS_ESTADO", fila_cama, nueva)
    else:
        exigir(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, campos), "la cama " + js.texto(id_cama))


class EscrituraFallida(RuntimeError):
    """Un `repo.actualizar` no encontró la fila que debía cambiar (revisión de seguridad del PR #51): se lanza para
    que `con_candado` revierta todo el guardado en vez de seguir con la escritura a medias."""


def exigir(hecho: bool, que: str) -> None:
    if not hecho:
        raise EscrituraFallida(que)


def cama_completa(id_cama):
    fila = repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", id_cama)
    return fila, ({} if fila is None else completa("CAMAS_ESTADO", repo.leer_fila("CAMAS_ESTADO", fila)))
