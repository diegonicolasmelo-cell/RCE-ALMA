"""El texto clínico de la evolución: porte de `generarTextoEvolucion` (v2/dominio_texto.gs, commit de Diego 499358a),
con `_lcIni`, `_reintubEquipoTxt`, `_faseIntro` y `_parseFases`.

El texto tiene que salir IDÉNTICO carácter a carácter al de Apps Script: por eso los números se escriben como los
escribe JS (`js.numero`: 450, no 450.0), `String(x)` es `js.texto`, los `replace` de JS con texto o regex sin `g`
cambian solo la primera coincidencia y `\\d` es solo 0-9. Lo usan GUARDAR_EVOLUCION (cuando la pantalla no manda
el texto de la vista previa) y ANULAR_EVENTO (siempre regenera).

Donde JS lanzaría un TypeError fuera de un try (p. ej. un elemento `null` en EX_RUIDOS_JSON), aquí también se lanza:
quien llama responde el error interno, como Diego."""
import math
import re

from . import js
from .kaptus_lote import detalle_seguro
from .config import es_verdadero

_NADA = object()


def _vv(d: dict, k: str) -> "str | None":
    """v(k): String(d[k]) si viene y no es null ni '', si no None."""
    x = d.get(k, _NADA)
    if x is _NADA or x is None or x == "" and isinstance(x, str):
        return None
    return js.texto(x)


def _flot(x) -> float:
    """parseFloat(x) || 0."""
    from .camas import flotante
    n = flotante(x) if not isinstance(x, (list, dict)) else flotante(js.texto(x))
    return 0.0 if (math.isnan(n) or n == 0) else n


def _vn(d: dict, k: str) -> float:
    return _flot(d.get(k))


def _n(x) -> str:
    """`${número}` de JS."""
    return js.numero(x)


def _prop(obj, k):
    """`obj.k` de JS para lo que sale de un JSON: un null lanza TypeError; un número o texto no tiene la llave."""
    if obj is None:
        raise TypeError("Cannot read properties of null")
    return obj.get(k) if isinstance(obj, dict) else None


def _parse(texto):
    """JSON.parse(String(texto)); lanza ValueError si no es JSON."""
    return js.parse(texto if isinstance(texto, str) else js.texto(texto))


def _unir(lista, sep: str) -> str:
    """Array.prototype.join."""
    return sep.join("" if x is None else js.texto(x) for x in lista)


def _largo(x) -> int:
    """`x.length` como verdad: listas y textos tienen largo; lo demás, undefined (0)."""
    return len(x) if isinstance(x, (list, str)) else 0


def _lista_o_lanza(x) -> list:
    """Para `x.map`/`x.join` fuera de un try: un texto con largo lanza TypeError como en JS."""
    if isinstance(x, list):
        return x
    raise TypeError("x.map is not a function")


def _min(s: str) -> str:
    return s.lower()


def _sub1(patron: str, reemplazo, texto: str, flags=0) -> str:
    return re.sub(patron, reemplazo, texto, count=1, flags=flags)


def lc_ini(s) -> str:
    """_lcIni: baja la primera letra, salvo que la primera palabra sea una sigla (toda en mayúsculas)."""
    s = js.texto(js.o(s, ""))
    if not s:
        return ""
    t = re.split(r"[\s/-]", s)[0]
    if len(t) > 1 and t == t.upper() and re.search(r"[A-ZÁÉÍÓÚÑ]", t):
        return s
    return s[0].lower() + s[1:]


def _reintub_equipo_txt(d: dict) -> str:
    def val(k):
        return js.recortar(js.texto(js.o(d.get(k), "")))
    tn, cm = val("REINTUB_TOT_N"), val("REINTUB_TOT_CM")
    mo, pa = val("REINTUB_MODO"), val("REINTUB_PARAMS")
    t = ""
    if tn:
        t += f" con TOT N° {tn}{' a ' + cm + ' cm' if cm else ''}"
    if mo:
        t += f", quedando en modo {mo}{' (' + pa + ')' if pa else ''}"
    elif pa:
        t += f", quedando con {pa}"
    return t


def fase_intro(fase) -> str:
    f = js.texto(js.o(fase, "")).lower()
    if re.search(r"second look", f):
        return "A la espera de second look."
    if re.match(r"espera de ", f):
        return f"A la espera de {_sub1(r'^espera de ', '', f)}."
    if re.search(r"reanimaci|weaning|rehabilitaci", f):
        return f"En proceso de {f}."
    if re.search(r"protecci|neuroprotecci|postoperatorio|postparo", f):
        return f"En {f}."
    return f"En fase de {f}."


def parse_fases(fase_json) -> list:
    if not js.verdad(fase_json):
        return []
    try:
        a = _parse(fase_json)
    except ValueError:
        return []
    return [x for x in a if js.verdad(x)] if isinstance(a, list) else []


def _json_lista(x, defecto="[]"):
    """`JSON.parse(x || defecto) || []` dentro de un try (un JSON malo da [])."""
    try:
        r = _parse(js.o(x, defecto))
    except ValueError:
        return []
    return r if js.verdad(r) else []


_ESC_KAPTUS = re.compile(r"[%s]*\(esc\.[%s]*[0-9]\)[%s]*\Z" % ((re.escape(js._ESPACIOS_JS),) * 3))


def bombas_kaptus(x) -> list:
    """_textoBombasKaptus (Diego 7.23): «Fentanilo 1,2 mcg/kg/h (esc. 2) · Propofol 2 mg/kg/h» →
    ['fentanilo 1,2 mcg/kg/h', 'propofol 2 mg/kg/h'].

    El detalle llega por dos caminos: el lote del celular (kaptus_lote.limpiar_datos lo filtra) y GUARDAR_EVOLUCION,
    donde lo manda el cliente (la acción lo rechaza con `topes.texto_libre_seguro` y el filtro de RUT); la evolución
    regenerada (anular un evento) lo lee de lo guardado. Aquí se aplica el mismo filtro otra vez (revisión del PR #77):
    lo que no es texto (Diego hace String(x); un entero de más de 1e308 rompía js.texto), con RUT o con caracteres de
    código no se narra."""
    if not isinstance(x, str) or not detalle_seguro(js.recortar(x)):
        return []
    partes = (js.recortar(_ESC_KAPTUS.sub("", s, count=1)) for s in x.split(" · "))
    return [s[0].lower() + s[1:] for s in partes if s]


def y_lista(xs: list) -> str:
    """_textoYLista: «a», «a y b», «a, b y c»."""
    return (xs[0] if xs else "") if len(xs) <= 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def _solo_digitos(s: str) -> bool:
    return re.fullmatch(r"[0-9]+", s) is not None


def generar_texto_evolucion(d: dict) -> str:
    def v(k):
        return _vv(d, k)

    def vn(k):
        return _vn(d, k)

    txt = []

    es_ingreso = es_verdadero(d.get("ES_INGRESO"))
    turno_label = "TURNO NOCHE" if d.get("TURNO") == "Noche" else "TURNO DÍA"
    txt.append(f"KINESIOLOGÍA {turno_label} — INGRESO" if es_ingreso else f"KINESIOLOGÍA {turno_label}")

    dx = v("PAC_DIAGNOSTICO")
    if es_ingreso:
        txt.append(f"Paciente ingresa a UCI{' con diagnóstico de ' + dx if dx else ''}.")
    else:
        dias = v("DIA_ESTADIA") or "?"
        txt.append(f"Paciente en día {dias} de estadía en UCI{'. Dx: ' + dx if dx else ''}.")

    fases = parse_fases(d.get("FASE_JSON"))
    if fases:
        txt.append(" ".join(fase_intro(f) for f in fases))

    # ── Sedación y neurológico ──
    sed = v("SED_TIPO") or "Sin sedación"
    sas = v("SED_SAS")
    gcs_o, gcs_v, gcs_m = v("SED_GCS_O") or "?", v("SED_GCS_V") or "?", v("SED_GCS_M") or "?"
    gcs_tot = v("SED_GCS_TOT") or "?"
    s5q, coop = v("SED_S5Q"), v("SED_COOPERACION")
    bnm = es_verdadero(d.get("SED_BNM"))
    va = v("VENT_VIA_AEREA") or "Natural"
    intubado = va in ("TOT", "TQT")
    meta = v("SED_SAS_META")
    sas_txt = (f" con SAS {sas}{f' (meta {meta})' if meta else ''}" if sas
               else (f" para meta SAS {meta}" if meta else ""))
    esc_txt = (("fuera de escalón" if sed == "Fuera de escalón" else f"en {sed.lower()}")
               if (sed and sed != "Sin sedación") else "")
    vigil_txt = " vigil (control de agitación)" if es_verdadero(d.get("SED_VIGIL")) else ""
    farm = _json_lista(d.get("SED_FARMACOS"))
    if _largo(farm):
        nombres = ", ".join(js.texto(x).lower() for x in _lista_o_lanza(farm))
        farm_txt = f" ({nombres})" if sas_txt else f" con {nombres}"
    else:
        farm_txt = ""
    # Diego 7.23 (734cdd5): con las dosis del celular, «Sedado con fentanilo 1,2 mcg/kg/h y propofol 2 mg/kg/h, SAS 3».
    sed_dos = bombas_kaptus(d.get("KAP_SED_DETALLE")) if (sed and sed != "Sin sedación") else []
    sas_dos = (f", SAS {sas}{f' (meta {meta})' if meta else ''}" if sas
               else (f", meta SAS {meta}" if meta else ""))
    if sed_dos:
        sed_str = (f"Sedado con {y_lista(sed_dos)}+BNM{sas_dos or ', meta SAS 1'}." if bnm
                   else f"Sedado{vigil_txt} con {y_lista(sed_dos)}{sas_dos}.")
    elif bnm:
        sed_str = f"Sedado{' ' + esc_txt if esc_txt else ''}+BNM{sas_txt or ' para meta SAS 1'}{farm_txt}."
    elif sed == "Sin sedación":
        sed_str = "Sin sedoanalgesia."
    else:
        sed_str = f"Sedado{vigil_txt} {esc_txt}{sas_txt}{farm_txt}."
    sed_str += f" GCS {gcs_tot}{'' if intubado else '/15'} (O:{gcs_o}, V:{gcs_v}, M:{gcs_m})"
    s5q_txt = "<3" if s5q == "lt3" else ("≥3" if s5q == "gte3" else s5q)
    if s5q:
        sed_str += f", S5Q {s5q_txt}/5"
    sas_n, gcs_n = js.entero(sas), js.entero(gcs_tot)
    if coop and ((sas_n is not None and sas_n not in (1, 2)) or (gcs_n is not None and gcs_n > 7)):
        sed_str += f", {coop}"
    sed_str += "."
    if bnm:
        sed_str += " Bajo BNM."
    txt.append(sed_str)

    # ── Hemodinamia ──
    h_est = v("HEMO_ESTADO")
    dva = v("HEMO_DVA")
    m_dva, n_dva = es_verdadero(d.get("HEMO_MULTI_DVA")), v("HEMO_NUM_DVA")
    tend, tend_t = es_verdadero(d.get("HEMO_TENDENCIA")), v("HEMO_TEND_TIPO")
    hemo = f"HDN {'estable' if h_est == 'Estable' else 'inestable'}"
    # Diego 7.23: cada droga con su dosis, sin «droga vasoactiva» ni «dosis baja/media/alta».
    sin_dva = not dva or dva in ("Sin requerimientos", "sin DVA")
    dva_dos = [] if sin_dva else bombas_kaptus(d.get("KAP_DVA_DETALLE"))
    if sin_dva:
        hemo += " s/DVA"
    elif dva_dos:
        hemo += " con " + y_lista(dva_dos)
    else:
        hemo += " c/DVA"
        if m_dva and n_dva:
            hemo += f" ({n_dva} drogas en paralelo)"
    if es_verdadero(d.get("HEMO_META_PAM")) and v("HEMO_PAM"):
        hemo += f" para meta PAM {v('HEMO_PAM')} mmHg"
    if v("HEMO_PA"):
        hemo += f", PA {_sub1(r'[(]([0-9]+)[)]', r'(PAM \1)', v('HEMO_PA'))} mmHg"
    fc = js.recortar(v("HEMO_FC") or "")
    if _solo_digitos(fc):
        hemo += f", FC {fc} lpm"
    if tend and tend_t:
        hemo += f", con tendencia a {tend_t}"
    if h_est:
        txt.append(hemo + ".")
    bic = [re.sub(r"^(\S+)\s+", r"\1 en BIC a ", x, count=1) for x in bombas_kaptus(d.get("KAP_OTRAS_DETALLE"))]
    if bic:
        t = y_lista(bic)
        txt.append(t[:1].upper() + t[1:] + ".")
    pic, ppc = vn("HEMO_PIC"), vn("HEMO_PPC")
    if pic > 0 or ppc > 0:
        nm = []
        if pic > 0:
            nm.append(f"PIC {_n(pic)} mmHg")
        if ppc > 0:
            nm.append(f"PPC {_n(ppc)} mmHg")
        txt.append("Neuromonitoreo: " + ", ".join(nm) + ".")

    if es_verdadero(d.get("NEURO_DVE")):
        alt = vn("NEURO_DVE_ALTURA")
        txt.append("Derivación ventricular externa (DVE)" + (f" a {_n(alt)} cmH2O" if alt > 0 else "") + ".")

    # ── Vía aérea ──
    dias_va = v("DIAS_VA")
    tot_n, tot_cm, tqt_t = v("VENT_TOT_NUM"), v("VENT_TOT_CM"), v("VENT_TQT_TIPO")

    def con_motivo(m):
        m = js.recortar(js.texto(js.o(m, "")))
        if not m:
            return ""
        ml = m.lower()
        return " " + ml if (ml.startswith("por ") or ml.startswith("para ")) else " por " + ml

    if va == "TOT" and es_verdadero(d.get("TOT_CAMBIO")):
        txt.append(f"Se realiza cambio de TOT{con_motivo(v('TOT_CAMBIO_MOTIVO'))}.")
    if va == "TQT" and es_verdadero(d.get("TQT_CAMBIO")):
        txt.append(f"Se realiza cambio de cánula de TQT{con_motivo(v('TQT_CAMBIO_MOTIVO'))}.")
    if va == "TOT":
        desc = f" N° {tot_n or '?'} a {tot_cm or '?'} cm de arcada dental" if (tot_n or tot_cm) else ""
        txt.append(f"VAA mediante TOT{desc}{f' (día {dias_va})' if dias_va else ''}"
                   f"{' (tubo nuevo)' if es_verdadero(d.get('TOT_CAMBIO')) else ''}.")
    elif va == "TQT" and not es_verdadero(d.get("TQT_OCURRIO")):
        tqt_n = v("VENT_TQT_CALIBRE")
        desc = (f" N° {tqt_n}" if tqt_n else "") + (f" tipo {tqt_t}" if tqt_t else "")
        txt.append(f"VAA mediante TQT{desc}{f' (día {dias_va})' if dias_va else ''}"
                   f"{' (cánula nueva)' if es_verdadero(d.get('TQT_CAMBIO')) else ''}.")
    elif va in ("Full Face", "Oronasal"):
        txt.append(f"Paciente con máscara {va} de VNI.")

    if es_verdadero(d.get("TQT_OCURRIO")):
        tqt_n = v("VENT_TQT_CALIBRE")
        tec = (v("TQT_TECNICA") or "").lower()
        hq = v("TQT_HORA")
        det = js.recortar(v("TQT_DET") or "")
        dvm_n = js.entero(d.get("DIAS_VM"))
        tras = f"Tras {dvm_n} día{'' if dvm_n == 1 else 's'} de VM, se" if (dvm_n is not None and dvm_n > 0) else "Se"
        txt.append(f"{tras} realiza traqueostomía{' ' + tec if tec else ''}{' a las ' + hq + ' hrs' if hq else ''}, "
                   f"con cánula N° {tqt_n or '?'}{' ' + tqt_t.lower() if tqt_t else ''}{' (' + det + ')' if det else ''}.")
        t_sop, t_modo, t_par = v("TQT_SOP_POST"), v("TQT_MODO_POST"), v("TQT_PARAMS")
        if t_sop or t_modo:
            if t_sop == "VM":
                q = f"Queda conectado a VM{' en modo ' + t_modo if t_modo else ''}"
            else:
                q = f"Queda en {t_sop or 'oxigenoterapia'}{', ' + lc_ini(t_modo) if t_modo else ''}"
            txt.append(q + (f". {t_par}" if t_par else "") + ".")

    # ── Soporte ventilatorio ──
    sop = v("VENT_SOPORTE") or "Ambiente"
    modo = v("VENT_MODO") or ""
    dias_sop = v("DIAS_VM")
    vt, fr, peep = vn("VENT_VT"), vn("VENT_FR"), vn("VENT_PEEP")
    pmax, fio2, spo2 = vn("VENT_PMAX"), vn("VENT_FIO2"), vn("VENT_SPO2")
    mlkg, vmin, dp = vn("CALC_ML_KG"), vn("CALC_VOL_MIN"), vn("CALC_DP")
    ipap, epap, ps = vn("VENT_IPAP"), vn("VENT_EPAP"), vn("VENT_PS")
    flujo, irox, tobin = vn("VENT_FLUJO"), vn("CALC_IROX"), vn("CALC_TOBIN")
    hact = es_verdadero(d.get("VENT_H_ACTIVA"))
    pafi = vn("VENT_PAFI")

    def j(a):
        return ", ".join(x for x in a if x)

    if es_verdadero(d.get("TQT_OCURRIO")):
        pass
    elif sop == "VM":
        pinsp, pmedia, ppl = vn("VENT_PINSP"), vn("VENT_PMEDIA"), vn("VENT_PPL")
        autopeep, cesr, ie, ti = vn("VENT_AUTOPEEP"), vn("CALC_CESR"), v("CALC_IE"), vn("VENT_TI")
        intro = f"En VMI, modo {modo or '?'}{f' (día {dias_sop} de VM)' if dias_sop else ''}"
        ad = d.get("VENT_ADAPTADO", _NADA)
        if ad is not _NADA and ad is not None and not (isinstance(ad, str) and ad == ""):
            intro += f", con {'adecuada' if es_verdadero(ad) else 'inadecuada'} interacción P-VM"
        if hact:
            intro += ", con humidificación activa"
        txt.append(intro + ".")
        l1 = j([
            f"Vti {_n(vt)} ml{f' ({_n(mlkg)} ml/kg PI)' if mlkg > 0 else ''}" if vt > 0 else None,
            f"PS {_n(ps)} cmH₂O" if ps > 0 else None,
            f"Pinsp {_n(pinsp)} cmH₂O" if pinsp > 0 else None,
            f"FR {_n(fr)} rpm" if fr > 0 else None,
            f"VM {_n(vmin)} L/min" if vmin > 0 else None,
            f"Flujo {_n(flujo)} L/min" if flujo > 0 else None,
            f"Ti {_n(ti)} s" if ti > 0 else None,
            f"I:E {ie}" if ie else None,
            f"Índice de Tobin {_n(tobin)}" if tobin > 0 else None,
        ])
        l2 = j([
            f"Pmax {_n(pmax)} cmH₂O" if pmax > 0 else None,
            f"Pmedia {_n(pmedia)} cmH₂O" if pmedia > 0 else None,
            f"PEEP {_n(peep)} cmH₂O" if peep > 0 else None,
            f"Ppl {_n(ppl)} cmH₂O" if ppl > 0 else None,
            f"AutoPEEP {_n(autopeep)} cmH₂O" if autopeep > 0 else None,
            f"DP {_n(dp)} cmH₂O" if dp > 0 else None,
            f"Cesr {_n(cesr)} ml/cmH₂O" if cesr > 0 else None,
        ])
        uma_vm = v("KTM_UMA")
        l3 = j([
            f"FiO₂ {_n(fio2)}%" if fio2 > 0 else None,
            f"SpO₂ {_n(spo2)}%" if spo2 > 0 else None,
            f"PaFiO₂ {_n(pafi)}" if pafi > 0 else None,
            f"UMA {uma_vm}" if uma_vm else None,
        ])
        if l1:
            txt.append(f"Parámetros: {l1}.")
        if l2:
            txt.append(l2 + ".")
        if l3:
            txt.append(l3 + ".")
    elif sop == "VNI":
        ipap_max = vn("VENT_IPAP_MAX")
        if modo == "CPAP":
            vent = f"En VNI modo CPAP, CPAP {_n(peep) if peep > 0 else '?'} cmH₂O"
        else:
            vent = (f"En VNI modo {modo}, IPAP {_n(ipap) if ipap > 0 else '?'}"
                    f"{'–' + _n(ipap_max) if ipap_max > 0 else ''}/{_n(epap) if epap > 0 else '?'} cmH₂O")
        if vt > 0:
            vent += f", VT {_n(vt)} ml"
        if fio2 > 0:
            vent += f", FiO₂ {_n(fio2)}%"
        if spo2 > 0:
            vent += f", SpO₂ {_n(spo2)}%"
        if pafi > 0:
            vent += f", PaFiO₂ {_n(pafi)}"
        txt.append(vent + ".")
    elif modo in ("CNAF", "OAF/CTAF", "CTAF") or sop == "CNAF":
        temp, uma_c = vn("VENT_TEMP"), v("KTM_UMA")
        txt.append(f"Ventila espontáneo con apoyo de {modo or 'CNAF'}{' con humidificación activa' if hact else ''}.")
        pb = j([
            f"Flujo {_n(flujo)} L/min" if flujo > 0 else None,
            f"T° {_n(temp)}°C" if temp > 0 else None,
            f"FiO2 {_n(fio2)}%" if fio2 > 0 else None,
            f"FR {_n(fr)} rpm" if fr > 0 else None,
            f"UMA {uma_c}" if uma_c else None,
            f"SpO2 {_n(spo2)}%" if spo2 > 0 else None,
            f"índice ROX {_n(irox)}" if irox > 0 else None,
        ])
        if pb:
            txt.append(f"Parámetros: {pb}.")
    elif sop in ("Oxigenoterapia/OAF", "Oxigenoterapia"):
        litros, uma_o = vn("VENT_LITROS"), v("KTM_UMA")
        largo = {"MR": "mascarilla de reservorio", "Mascarilla": "mascarilla de reservorio"}
        dev = (largo.get(modo) or modo) if (modo and modo != "Sin soporte") else ""
        if modo == "Válvula de fonación":
            txt.append(f"Ventila espontáneo con válvula de fonación{' y O2 adicional' if (litros > 0 or fio2 > 0) else ''}.")
        else:
            txt.append(f"Ventila espontáneo con FiO2 adicional{' por ' + dev if dev else ''}.")
        pb = j([
            f"{_n(litros)} Lpm" if litros > 0 else None,
            f"FiO2 {_n(fio2)}%" if fio2 > 0 else None,
            f"FR {_n(fr)} rpm" if fr > 0 else None,
            f"UMA {uma_o}" if uma_o else None,
            f"SpO2 {_n(spo2)}%" if spo2 > 0 else None,
        ])
        if pb:
            txt.append(f"Oxigenoterapia: {pb}.")
    else:
        uma_a = v("KTM_UMA")
        vfon = " con válvula de fonación" if modo == "Válvula de fonación" else ""
        partes = [x for x in (f"FR {_n(fr)} rpm" if fr > 0 else None, f"UMA {uma_a}" if uma_a else None,
                              f"SpO2 {_n(spo2)}%" if spo2 > 0 else None) if x]
        txt.append(f"Ventila espontáneo{vfon} sin O2 adicional{', ' + ', '.join(partes) if partes else ''}.")

    _pve_extubacion(d, v, txt)

    if es_verdadero(d.get("PROC_RCP")):
        ciclos, hr, det = v("PROC_RCP_CICLOS"), v("PROC_RCP_HORA"), v("PROC_RCP_DET")
        txt.append(f"Se realiza reanimación cardiopulmonar{' a las ' + hr + ' hrs' if hr else ''}"
                   f"{f', {ciclos} ciclo' + ('' if ciclos == '1' else 's') if ciclos else ''}{'. ' + det if det else ''}.")

    if es_verdadero(d.get("DESVINC_OCURRIO")):
        dh, da, dm = v("DESVINC_HORA"), v("DESVINC_A"), v("DESVINC_MOTIVO")
        t1 = f"Se desvincula de ventilación mecánica{' a las ' + dh + ' hrs' if dh else ''}{', quedando con ' + da if da else ''}"
        if dm:
            t1 += f" ({lc_ini(dm)})"
        txt.append(t1 + ".")
        if es_verdadero(d.get("DESVINC_RECONEXION")):
            hrs = js.texto(js.o(d.get("DESVINC_HORAS"), "")).replace(".", ",", 1)
            hr2 = v("DESVINC_HORA_RECON")
            txt.append(f"Se reconecta a VM{' a las ' + hr2 + ' hrs' if hr2 else ''}"
                       f"{f', completando {hrs} h de desvinculación' if hrs else ''}.")
        else:
            txt.append("Continúa desvinculado de VM al término del turno.")
        if v("DESVINC_DET"):
            txt.append(v("DESVINC_DET") + ".")

    if es_verdadero(d.get("VFON_USADA")):
        t2 = f"Se instala válvula de fonación{' por ' + v('VFON_MIN') + ' minutos' if v('VFON_MIN') else ''}"
        if v("VFON_TOL"):
            t2 += f", con tolerancia {lc_ini(v('VFON_TOL'))}"
        if v("VFON_DET"):
            t2 += f". {v('VFON_DET')}"
        txt.append(t2 + ".")

    if es_verdadero(d.get("GSA_TOMADA")):
        def g(k, lbl, u=""):
            x = v(k)
            return f"{lbl} {x.replace('.', ',', 1)}{u}" if x else None
        gp = j([g("GSA_PH", "pH"), g("GSA_PAO2", "PaO2", " mmHg"), g("GSA_PACO2", "PaCO2", " mmHg"),
                g("GSA_HCO3", "HCO3", " mEq/L"), g("GSA_EB", "EB"), g("GSA_LACTATO", "lactato", " mmol/L"),
                g("GSA_SAO2", "SaO2", "%")])
        if gp:
            txt.append(f"GSA{' de las ' + v('GSA_HORA') + ' hrs' if v('GSA_HORA') else ''}: {gp}."
                       f"{' ' + v('GSA_INTERP') + '.' if v('GSA_INTERP') else ''}")

    if es_verdadero(d.get("DECAN_OCURRIO")):
        dt = v("DECAN_TIPO")
        dt_txt = {"protocolo": " según protocolo", "sin_protocolo": " sin protocolo", "accidental": " accidental"}.get(dt, "")
        dh = v("DECAN_HORA")
        vfh = js.entero(d.get("_VFON_HORAS")) or 0
        cumple = f"Cumple ~{vfh} h con válvula de fonación, por lo que se" if vfh >= 12 else "Se"
        t2 = f"{cumple} realiza decanulación{dt_txt}{' a las ' + dh + ' hrs' if dh else ''}"
        if es_verdadero(d.get("DECAN_RECANUL")):
            t2 += ", sin embargo paciente requiere recanulación"
        else:
            dq, df, ds = v("DECAN_QUEDA_DISP"), v("DECAN_QUEDA_FLUJO"), v("DECAN_QUEDA_SPO2")
            if dq:
                t2 += f", quedando con {dq}{' ' + df if df else ''}{f', SpO2 {ds}%' if ds else ''}"
        if v("DECAN_DET"):
            t2 += f". {v('DECAN_DET')}"
        txt.append(t2 + ".")

    if es_verdadero(d.get("EXT_REINTUB")) and not es_verdadero(d.get("EXT_OCURRIO")):
        rh, rz = v("REINTUB_HORA"), v("EXT_REINTUB_RAZ")
        txt.append(f"Paciente requirió reintubación{' a las ' + rh + ' hrs' if rh else ''}"
                   f"{' por ' + rz.lower() if rz else ''}{_reintub_equipo_txt(d)}.")

    if es_verdadero(d.get("INTUB_OCURRIO")):
        ih, idt, isp = v("INTUB_HORA"), v("INTUB_DET"), v("INTUB_SOP_PREVIO")
        prev_txt = f"Previo en {lc_ini(isp)}, p" if isp else "P"
        txt.append(f"{prev_txt}aciente requiere intubación orotraqueal{' a las ' + ih + ' hrs' if ih else ''}"
                   f"{' en contexto de ' + idt if idt else ''}.")
        pva, psop, pmodo = v("INTUB_VA_POST") or "TOT", v("INTUB_SOP_POST") or "VM", v("INTUB_MODO_POST")
        ptn, ptc = v("INTUB_TOT_N"), v("INTUB_TOT_CM")
        if pva or psop or pmodo:
            q = (f"Queda con {'TQT' if pva == 'TQT' else 'TOT'}{' N° ' + ptn if ptn else ''}"
                 f"{' a ' + ptc + ' cm de arcada dental' if ptc else ''}")
            q += (f", conectado a VM{' en modo ' + pmodo if pmodo else ''}" if psop == "VM"
                  else (", en " + pmodo if pmodo else ""))
            pares = (("INTUB_VT", "Vt ", " ml"), ("INTUB_FR", "FR ", " rpm"), ("INTUB_PINSP", "Pinsp ", " cmH2O"),
                     ("INTUB_PS", "PS ", " cmH2O"), ("INTUB_PMAX", "Pmax ", " cmH2O"), ("INTUB_PPL", "Ppl ", " cmH2O"),
                     ("INTUB_PEEP", "PEEP ", " cmH2O"), ("INTUB_AUTOPEEP", "AutoPEEP ", " cmH2O"),
                     ("INTUB_FIO2", "FiO2 ", "%"), ("INTUB_SPO2", "SpO2 ", "%"), ("INTUB_PAFI", "PaFiO2 ", ""))
            pp = j([f"{a}{v(k)}{b}" if v(k) else None for k, a, b in pares])
            txt.append(q + (f". {pp}" if pp else "") + ".")

    _auscultacion(d, v, txt)
    _respiratorio(d, v, txt)
    _motor(d, v, txt)
    _evaluaciones(v, txt)

    if es_verdadero(d.get("UPOT_ACTIVO")):
        u = "Paciente en seguimiento por UPOT, con sospecha de muerte cerebral"
        ap = v("APNEA_TEST")
        if ap:
            u += f". Test de apnea {ap.lower()}"
        if es_verdadero(d.get("UPOT_MEDIDAS")):
            u += ". Se mantienen medidas de protección de órganos"
        txt.append(u + ".")

    if es_verdadero(d.get("MUE_REALIZADAS")):
        tipos_str = v("MUE_TIPOS_JSON")
        mue = "Se obtienen muestras microbiológicas"
        if tipos_str:
            try:
                t = _parse(tipos_str)
                if t is None:
                    raise TypeError("null")
                if _largo(t):
                    mue += f" ({_unir(_lista_o_lanza(t), ', ')})"
            except (ValueError, TypeError):
                pass
        txt.append(mue + ".")

    planes, nota = v("PLAN_PLANES"), v("PLAN_NOTA_TURNO")
    try:
        anot = _parse(js.o(v("ANOTACIONES_JSON"), "[]"))
        anot = anot if js.verdad(anot) else []
        for a in _lista_o_lanza(anot):
            t_ = js.recortar(js.texto(js.o(a and _prop(a, "t"), "")))
            if not t_:
                continue
            h_ = js.recortar(js.texto(js.o(a and _prop(a, "h"), "")))
            txt.append(t_ + (f" a las {h_}" if h_ else "") + ".")
    except (ValueError, TypeError):
        pass
    if nota:
        txt.append(f"Nota: {nota}")
    if planes:
        txt.append(f"Plan: {planes}")
    return "\n".join(t for t in txt if t)


def _pve_extubacion(d, v, txt) -> None:
    pve_val, pve_res = v("PVE_VAL"), v("PVE_RESULTADO")
    ext_h, ext_tipo, ext_mot = v("EXT_HORA"), v("EXT_TIPO"), v("EXT_MOTIVO")
    post_det, pe_modo = v("EXT_POST_DET"), v("EXT_PE_MODO")
    hora_txt = f" a las {ext_h} hrs" if ext_h else ""

    def queda():
        if pe_modo:
            txt.append(f"Paciente queda con {'vía aérea natural sin soporte' if pe_modo == 'Ambiente' else pe_modo}"
                       f"{'. ' + post_det if post_det else ''}.")
        elif post_det:
            txt.append(post_det + ".")

    if pve_val == "nc":
        txt.append("No procede PVE ni extubación en este turno: causa de base no resuelta. Mantiene soporte ventilatorio.")
        return
    if pve_val == "si":
        if pve_res == "superada" and es_verdadero(d.get("PVE_SUP_SIN_EXT")):
            sr = v("PVE_SUP_SIN_EXT_RAZ")
            txt.append(f"Se realiza PVE con resultado superado. No se extuba{' por ' + lc_ini(sr) if sr else ''}; "
                       "mantiene ventilación mecánica.")
        elif pve_res == "superada":
            txt.append(f"Se realiza PVE con resultado superado, progresando a extubación{hora_txt}.")
            if es_verdadero(d.get("EXT_REINTUB")):
                rz, rh = v("EXT_REINTUB_RAZ"), v("REINTUB_HORA")
                txt.append(f"Sin embargo, paciente evoluciona con {(rz or 'falla respiratoria').lower()} por lo que se "
                           f"reintuba{' a las ' + rh + ' hrs' if rh else ''}{_reintub_equipo_txt(d)}.")
            else:
                queda()
        elif pve_res == "frustra":
            try:
                mots = _parse(js.o(d.get("PVE_FR_MOTIVOS"), "[]"))
                mots = mots if js.verdad(mots) else []
            except ValueError:
                mots = []
            mstr = _unir(_lista_o_lanza(mots), ", ") if _largo(mots) else "aspectos clínicos"
            txt.append(f"Se realiza PVE según protocolo con resultado fallido por {mstr}. "
                       "Paciente continúa con soporte ventilatorio.")
        else:
            txt.append("Se realiza PVE según protocolo.")
    elif pve_val == "no" and not es_verdadero(d.get("EXT_OCURRIO")):
        sc_r, sc_d = v("PVE_SC_RAZON"), v("PVE_SC_DET")
        txt.append(f"No se realiza PVE en este turno{' por ' + lc_ini(sc_r) if sc_r else ''}"
                   f"{' (' + sc_d + ')' if sc_d else ''}. Mantiene soporte ventilatorio.")
    elif es_verdadero(d.get("EXT_OCURRIO")):
        if ext_tipo == "autoextubacion":
            e2 = f"Paciente se autoextuba{hora_txt}"
        elif ext_tipo == "accidental":
            e2 = f"Extubación accidental{hora_txt}"
        else:
            e2 = f"Se realiza extubación{' sin protocolo' if ext_tipo == 'sin_protocolo' else ''}{hora_txt}"
        if ext_mot:
            e2 += f". {ext_mot}"
        txt.append(e2 + ".")
        if es_verdadero(d.get("EXT_REINTUB")):
            rz, rh = v("EXT_REINTUB_RAZ"), v("REINTUB_HORA")
            txt.append(f"Posteriormente requiere reintubación{' a las ' + rh + ' hrs' if rh else ''}"
                       f"{' por ' + rz.lower() if rz else ''}{_reintub_equipo_txt(d)}.")
        else:
            queda()


def _auscultacion(d, v, txt) -> None:
    mp, ruidos, ruidos_loc = v("EX_MP"), v("EX_RUIDOS"), v("EX_RUIDOS_LOC")
    rs = [{"tipo": ruidos or "", "loc": ruidos_loc or ""}]
    try:
        extra = _parse(js.o(v("EX_RUIDOS_JSON"), "[]"))
        extra = extra if js.verdad(extra) else []
        for r in _lista_o_lanza(extra):
            rs.append(r)
    except (ValueError, TypeError):
        pass

    def sin_ruidos(x) -> bool:
        return re.match(r"sin ruidos", js.texto(x) if x is not None else "null", re.I) is not None

    con = [r for r in rs if js.verdad(_prop(r, "tipo")) and not sin_ruidos(_prop(r, "tipo"))]
    sin = any(sin_ruidos(js.o(_prop(r, "tipo"), "")) for r in rs)
    ex = ""
    if mp:
        if mp == "Presente Bilateral":
            mp_txt = "MP(+) bilateral"
        elif re.match(r"Abolido", mp, re.I):
            mp_txt = "MP(−) " + _sub1(r"^Abolido\s*", "abolido ", mp, re.I)
        else:
            mp_txt = "MP(+), " + mp
        ex += f"Auscultación: {mp_txt}"
    if con:
        def uno(r):
            tipo, loc = _prop(r, "tipo"), _prop(r, "loc")
            if tipo == "Otro" and js.verdad(loc):
                return js.texto(loc)
            return js.texto(tipo) + (" " + js.texto(loc) if js.verdad(loc) else "")
        lst = [uno(r) for r in con]
        ex += (", con " if mp else "Auscultación: ") + (", ".join(lst[:-1]) + " y " + lst[-1] if len(lst) > 1 else lst[0])
    elif sin:
        ex += ", sin ruidos agregados" if mp else "Auscultación: sin ruidos agregados"
    if ex:
        txt.append(ex + ".")


def _respiratorio(d, v, txt) -> None:
    if es_verdadero(d.get("RESP_SIN_KTR")):
        txt.append("Sin requerimientos de KTR en turno.")
        return
    perm = []
    for k, nombre in (("RESP_SET", "SET"), ("RESP_SOF", "SOF"), ("RESP_SNF", "SNF"), ("RESP_SNT", "SNT"),
                      ("RESP_ATOS", "asistencia de tos")):
        if es_verdadero(d.get(k)):
            perm.append(nombre)
    reol, car, qty = v("RESP_SECR_REOL"), v("RESP_SECR_CAR"), v("RESP_SECR_QTY")
    qty_txt = {"+": "escasa cantidad", "++": "moderada cantidad", "+++": "abundante cantidad"}.get(qty, "")
    secr = []
    if qty not in ("-", "auto"):
        if reol:
            secr.append(reol.lower())
        if car:
            secr.append(car.lower())
        if qty_txt:
            secr.append("en " + qty_txt)
    secr_txt = (f", secreciones {' '.join(secr)}" if secr
                else (", sin secreciones" if qty == "-" else (", tose, moviliza y deglute secreciones" if qty == "auto" else "")))
    if v("EX_CULT_RESULTADO"):
        txt.append("Resultado de cultivo: " + v("EX_CULT_RESULTADO") + ".")
    linea = ""
    if perm:
        linea = f"KTR + {' + '.join(perm)}{secr_txt}"
    elif secr:
        linea = f"Secreciones {' '.join(secr)}"
    elif qty == "-":
        linea = "Sin secreciones"
    elif qty == "auto":
        linea = "Tose, moviliza y deglute secreciones"
    if linea:
        txt.append(linea + ".")
    if es_verdadero(d.get("RESP_INHALO")):
        txt.append("Se administra inhaloterapia según indicación médica (SOS).")
    if es_verdadero(d.get("RESP_POS_PRONO")) and es_verdadero(d.get("RESP_PRONO_EVENTO")):
        txt.append(f"Se prona a las {v('RESP_PRONO_HORA')} hrs." if v("RESP_PRONO_HORA") else "Se prona en este turno.")
    elif es_verdadero(d.get("RESP_POS_PRONO")):
        txt.append("Paciente continúa en prono.")
    if es_verdadero(d.get("RESP_POS_SUPINO")) and es_verdadero(d.get("RESP_SUPINO_EVENTO")):
        x = d.get("PRONO_HORAS")
        cero = isinstance(x, (int, float)) and not isinstance(x, bool) and x == 0
        ph = ("0" if cero else js.texto(js.o(x, ""))).replace(".", ",", 1)
        cierre = f", tras {ph} h en prono" if ph else ""
        txt.append(f"Se supina a las {v('RESP_SUPINO_HORA')} hrs{cierre}." if v("RESP_SUPINO_HORA")
                   else f"Se supina en este turno{cierre}.")


def _motor(d, v, txt) -> None:
    ktm_r, ktm_s = es_verdadero(d.get("KTM_REALIZADA")), es_verdadero(d.get("KTM_SUSPENDIDA"))
    nivel, tiempo, uma = v("KTM_NIVEL_KTR"), v("KTM_TIEMPO_MIN"), v("KTM_UMA")
    if ktm_r:
        cant = min(9, max(1, js.entero(v("KTM_CANT")) or 1))
        niv_txt = f" nivel {nivel}" if nivel else ""
        s = f"Se realizan {cant} sesiones de KTM{niv_txt}" if cant > 1 else f"Se realiza KTM{niv_txt}"
        if v("KTM_ASISTENCIA"):
            s += f" con asistencia {v('KTM_ASISTENCIA').lower()}"
        if tiempo:
            s += f" durante {tiempo} minutos"
        if uma:
            s += f". UMA {uma}"
        txt.append(s + ".")
    elif ktm_s:
        item, obs = v("KTM_CONTRA_RAZON"), js.recortar(v("KTM_CONTRA_MANUAL") or "")
        c = f"KTM contraindicada por {lc_ini(item)}." if item else "KTM contraindicada."
        if obs:
            c += f" {_sub1(r'[ \t\n\r\f\v]*[.][ \t\n\r\f\v]*$', '', obs[0].upper() + obs[1:])}."
        txt.append(c)
    elif es_verdadero(d.get("KTM_NO_REALIZADA")):
        nr, nc = v("KTM_NO_RAZON"), js.recortar(v("KTM_NO_COMENTARIO") or "")
        if nr == "Otro" and nc:
            s2 = f"KTM no realizada: {nc}"
        else:
            s2 = "KTM no realizada"
            if nr:
                largo = {"Motivo ingreso": "ingreso reciente",
                         "Sin equipo o tiempo disponible": "falta de equipo o tiempo disponible"}
                s2 += f" por {largo.get(nr) or nr.lower()}"
            if nc:
                s2 += f". {nc}"
        txt.append(_sub1(r"[ \t\n\r\f\v]*[.][ \t\n\r\f\v]*$", "", s2) + ".")

    if es_verdadero(d.get("KTM_IMT")):
        imt = "Se realiza IMT"
        if v("KTM_IMT_FREQ"):
            imt += f" {v('KTM_IMT_FREQ')} series"
        if v("KTM_IMT_INT"):
            imt += f" al {v('KTM_IMT_INT')}% de PiMáx"
        if v("KTM_IMT_T"):
            imt += f" por {v('KTM_IMT_T')} min"
        if v("KTM_IMT_DES"):
            imt += f", descanso {v('KTM_IMT_DES')} seg entre series"
        txt.append(imt + ".")
    if es_verdadero(d.get("KTM_EMS")):
        ems = "Se realiza electroestimulación neuromuscular (EMS)"
        if v("KTM_EMS_GRUPO"):
            ems += f" en {v('KTM_EMS_GRUPO').lower()}"
        ems_p = [x for x in (f"{v('KTM_EMS_FREQ')} Hz" if v("KTM_EMS_FREQ") else "",
                             f"{v('KTM_EMS_INT')} mA" if v("KTM_EMS_INT") else "",
                             f"ancho de pulso {v('KTM_EMS_PULSO')} µs" if v("KTM_EMS_PULSO") else "") if x]
        if ems_p:
            ems += f" ({', '.join(ems_p)})"
        if v("KTM_EMS_T"):
            ems += f" por {v('KTM_EMS_T')} min"
        txt.append(ems + ".")
    if es_verdadero(d.get("KTM_ALERTA")):
        txt.append(f"KTM suspendida durante la sesión por señal de alerta {(v('KTM_ALERTA_CAT') or '').lower()}: "
                   f"{v('KTM_ALERTA_RAZ') or 'sin especificar'}.")
    if es_verdadero(d.get("EDU_REALIZADA")):
        txt.append("Se realiza educación a usuario/cuidador/familia.")


def _evaluaciones(v, txt) -> None:
    ev = []
    for k, fmt in (("EVAL_T_MRC", "MRC-ss {}/60"), ("EVAL_T_DINAMO", "Dinamometría {} kg"),
                   ("EVAL_T_FSS", "FSS-ICU {}/35"), ("CPAX_TOTAL", "CPAx {}/50"), ("EVAL_T_PIM", "PIM {} cmH₂O"),
                   ("EVAL_T_PEM", "PEM {} cmH₂O"), ("EVAL_T_FEM", "FEM {} L/min"),
                   ("EVAL_T_GROSOR", "Grosor diafragmático {} mm"), ("EVAL_T_HALLAZGOS", "Ecografía: {}")):
        if v(k):
            ev.append(fmt.format(v(k)))
    if v("EVAL_T_CUAD_D") or v("EVAL_T_CUAD_I"):
        ev.append(f"Grosor cuádriceps D/I {v('EVAL_T_CUAD_D') or '—'}/{v('EVAL_T_CUAD_I') or '—'} mm")
    if v("EVAL_DEGLUCION"):
        ev.append(f"Deglución: {v('EVAL_DEGLUCION')}")
    if v("EVAL_IMS"):
        ev.append(f"IMS {v('EVAL_IMS')}/10")
    elif v("EVAL_NIVEL_MOTOR"):
        ev.append(f"Hito motor {v('EVAL_NIVEL_MOTOR')}/6")
    if ev:
        txt.append("Evaluaciones funcionales: " + "; ".join(ev) + ".")
