"""Entrega de turno imprimible y su historial: porte de `v2/svc_entrega.gs` (commit de Diego 499358a):
`obtenerEntregaTurno` (con `_entFicha`, `_turnoCandidatoPve`, `_weaningClase`, `_entParams`, `_entMec` y
`_hitoMotorEpisodio`), `guardarEntregaTurno` y `obtenerEntregasTurno`. `ultimosCultivos` (la hoja impresa) no es una
acción de la pantalla y no se porta aquí.

Los textos de la ficha (eventos, evaluaciones, alertas, parámetros) son idénticos carácter a carácter a los de Diego:
la ficha se arma con lo que hay en la base, nunca con lo que manda el cliente (el cliente elige camas, fecha y turno;
el paciente de cada cama sale de CAMAS_ESTADO). Lo que difiere a propósito está en servidor/LEEME.md (familia 2h).

Convenciones del porte (como camas.py): filas completas (`completa`, celda vacía = ''); `ok`/`err`; la hora de
`ahora`; una excepción responde `<función>: <tipo de error>` (INTERNO), sin el mensaje."""
import math
import re
from datetime import date, datetime, timedelta, timezone

from . import config, dispositivos, fechas, js, rango, repo
from .camas import INTERNO, VALIDACION, completa, con_candado, err, ok, stat_iso
from .evolucion_comun import ts_evento_turno
from .evoluciones_lectura import a_numero_js

# Qué NOMBRE_PROC cuenta como estudio microbiológico (_ENT_RE_CULTIVO).
_RE_CULTIVO = re.compile(r"CULTIVO|HISOPADO|PCR|FILMARRAY|MINI ?LAB|CCAET")
_SOP_ETIQ = {"VM": "VMI", "VNI": "VNI", "Oxigenoterapia/OAF": "Oxigenoterapia", "Ambiente": "Ambiente"}
_ENT_MAX_EVENTOS = 8
SNAPSHOT_MAX = 45000
# \s de JavaScript (sin la bandera u): espacios de String.prototype.trim y terminadores de línea.
_S_JS = "[\t\n\v\f\r    -     　﻿]"
_RE_DVA = re.compile(r"^DVA" + _S_JS + "*", re.IGNORECASE | re.ASCII)
_RE_COOP = re.compile(r"cooperador", re.IGNORECASE | re.ASCII)
_RE_DVA_BAJA = re.compile(r"sin requerimientos|dosis bajas", re.IGNORECASE | re.ASCII)
_RE_NRC = re.compile(r"NRC|Naricera(-NRC)?|MR|Mascarilla", re.IGNORECASE | re.ASCII)
_RE_CNAF = re.compile(r"CNAF|OAF/CTAF|CTAF", re.IGNORECASE | re.ASCII)
_FECHA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EPOCA = datetime(1970, 1, 1, tzinfo=timezone.utc)


class _Indef:
    """`undefined` de JS (un parámetro que no se pasó)."""


_U = _Indef()


# ---------------------------------------------------------------------------
# Lo que hace JavaScript, en el idioma de la ficha
# ---------------------------------------------------------------------------

def _vacio_js(x) -> bool:
    """`x === '' || x === null || x === undefined`."""
    return x is None or x is _U or (isinstance(x, str) and x == "")


def _val(a, b=_U):
    """val(a, b) de _entFicha: `a` si no es '', null ni undefined; si no, `b` (o '' si `b` es null/undefined)."""
    if not _vacio_js(a):
        return a
    return "" if b is None or b is _U else b


def _ev(e, k):
    """`e && e.K`: null si no hay evolución."""
    return None if e is None else e.get(k)


def _es_v(x) -> bool:
    return config.es_verdadero(x)


def _t(x) -> str:
    """String(x) de lo que se concatena (null/undefined no llegan aquí: se pregunta antes por su verdad)."""
    return js.texto(x)


def _s(x) -> str:
    """String(x || '')."""
    return js.texto(js.o(x, ""))


def _dd(x) -> str:
    """dd(x): 'dd-MM' de una fecha ('' si no hay)."""
    iso = stat_iso(x)
    return iso[8:10] + "-" + iso[5:7] if iso else ""


def _parse_js(x):
    """JSON.parse(x) (x pasa por String); lanza ValueError donde JS lanza SyntaxError."""
    return js.parse(js.texto(x))


def _flot(x) -> float:
    """parseFloat(x)."""
    from .camas import flotante
    return flotante(x)


def _ent(x):
    """parseInt(x) / parseInt(x, 10): int, o None donde JS da NaN."""
    return js.entero(x)


def _reemplazar_punto(x: str) -> str:
    """String.prototype.replace('.', ','): solo el primero."""
    return x.replace(".", ",", 1)


def _num(n):
    """Un número de JS en la respuesta: NaN e Infinity viajan como null (JSON.stringify)."""
    if isinstance(n, float) and not math.isfinite(n):
        return None
    if isinstance(n, float) and n.is_integer():
        return int(n)
    return n


# ---------------------------------------------------------------------------
# Piezas de la ficha
# ---------------------------------------------------------------------------

def turno_candidato_pve(e: dict) -> bool:
    """_turnoCandidatoPve: ¿el turno cumplía el tamizaje de candidato a PVE sin registrar PVE?"""
    if _t(e.get("VENT_SOPORTE")) != "VM" or e.get("PVE_VAL") == "si" or e.get("PVE_VAL") == "nc":
        return False
    dva = _s(e.get("HEMO_DVA"))
    fio2, peep, spo2 = _flot(e.get("VENT_FIO2")), _flot(e.get("VENT_PEEP")), _flot(e.get("VENT_SPO2"))
    return (fio2 > 0 and fio2 <= 50 and peep > 0 and peep <= 8 and spo2 >= 90
            and e.get("HEMO_ESTADO") != "Inestable"
            and (dva == "" or bool(_RE_DVA_BAJA.search(dva)))
            and not _es_v(e.get("SED_BNM")))


def weaning_clase(pves: dict, fecha_ref, soporte):
    """_weaningClase: {clase, frustras, dias, primerPve} del weaning en curso (difícil / prolongado) o None."""
    if _t(soporte) != "VM":
        return None
    keys = sorted(pves, key=lambda k: k.encode("utf-16-be", "surrogatepass"))
    if not keys:
        return None
    primer = keys[0][:10]
    frustras = sum(1 for k in keys if pves[k] == "frustra")
    dias = fechas.dias_entre(primer, fecha_ref)
    clase = "prolongado" if (frustras >= 3 or dias > 7) else ("dificil" if frustras >= 1 else "")
    return {"clase": clase, "frustras": frustras, "dias": _num(dias), "primerPve": primer} if clase else None


def _empujar(e: dict, out: list, lbl: str, key: str) -> None:
    x = e.get(key)
    if not _vacio_js(x):
        out.append(lbl + " " + _t(x))


def ent_params(e: dict) -> str:
    """_entParams: parámetros ventilatorios clave en texto compacto (solo los no vacíos)."""
    out: list = []
    for lbl, key in (("FiO₂", "VENT_FIO2"), ("PEEP", "VENT_PEEP"), ("PS", "VENT_PS"), ("IPAP", "VENT_IPAP"),
                     ("EPAP", "VENT_EPAP"), ("VT", "VENT_VT"), ("FR", "VENT_FR"), ("SpO₂", "VENT_SPO2")):
        _empujar(e, out, lbl, key)
    sop, modo = _s(e.get("VENT_SOPORTE")), _s(e.get("VENT_MODO"))
    es_cnaf = sop == "CNAF" or bool(_RE_CNAF.fullmatch(modo))
    if _RE_NRC.fullmatch(modo):
        _empujar(e, out, "L", "VENT_LITROS")
    if es_cnaf:
        _empujar(e, out, "Flujo", "VENT_FLUJO")
    return " · ".join(out)


def ent_mec(e: dict) -> str:
    """_entMec: Pmax · Ppl · DP · Cest · PaFi."""
    out: list = []
    for lbl, key in (("Pmax", "VENT_PMAX"), ("Ppl", "VENT_PPL"), ("DP", "CALC_DP"), ("Cest", "CALC_CESR"),
                     ("PaFi", "VENT_PAFI")):
        _empujar(e, out, lbl, key)
    return " · ".join(out)


def hito_motor_episodio(episodio: list):
    """_hitoMotorEpisodio: el peldaño motor más alto del episodio ({nivel, ims, fecha}) o None."""
    lbl = ("", "en cama", "SBC", "bípedo", "marcha")

    def rango(n: int) -> int:
        return 4 if n >= 6 else 3 if n >= 4 else 2 if n >= 3 else 1

    def rango_ktm(n: int) -> int:
        return 4 if n >= 5 else 3 if n >= 4 else 2 if n >= 3 else 1

    maximo, fecha_max, ims_max = 0, "", ""
    for ev in episodio:
        ims_c = ev.get("EVAL_IMS")
        ims_raw = js.recortar("0" if (ims_c == 0 and not isinstance(ims_c, bool)) else _s(ims_c))
        ims = None if ims_raw == "" else _ent(ims_raw)
        niv = _ent(ev.get("KTM_NIVEL_KTR"))
        r, ims_val = 0, ""
        if ims is not None:
            r, ims_val = rango(ims), ims_raw
        elif _es_v(ev.get("KTM_REALIZADA")) and niv is not None:
            r = rango_ktm(niv)
        if r and r >= maximo:
            maximo, fecha_max, ims_max = r, _dd(ev.get("FECHA")), ims_val
    return {"nivel": lbl[maximo], "ims": ims_max, "fecha": fecha_max} if maximo else None


def _eventos(episodio: list) -> list:
    """Los eventos FECHADOS del episodio, con el corte que nunca sacrifica un hito de vía aérea ni un RCP."""
    eventos: list = []

    def hito(t):
        eventos.append((t, True))

    def otro(t):
        eventos.append((t, False))

    def h(x) -> str:
        return " " + _t(x) if js.verdad(x) else ""

    sop_anterior = None
    for ev in episodio:
        f = _dd(ev.get("FECHA"))
        if _es_v(ev.get("INTUB_OCURRIO")):
            hito("🫁 Intubación " + f + h(ev.get("INTUB_HORA")))
        if ev.get("PVE_VAL") == "si" and js.verdad(ev.get("PVE_RESULTADO")):
            mot = ""
            if ev.get("PVE_RESULTADO") == "frustra":
                try:
                    m = _parse_js(js.o(ev.get("PVE_FR_MOTIVOS"), "[]"))
                    if isinstance(m, str) and len(m):
                        raise TypeError("m.join is not a function")
                    if isinstance(m, list) and len(m):
                        mot = " (" + ", ".join("" if x is None else js.texto(x) for x in m) + ")"
                except (ValueError, TypeError):
                    pass
            sin_ext = ev.get("PVE_RESULTADO") == "superada" and _es_v(ev.get("PVE_SUP_SIN_EXT"))
            cab = (("▲ PVE superada sin extubar " if sin_ext else "▲ PVE superada ")
                   if ev.get("PVE_RESULTADO") == "superada" else "▼ PVE frustra ")
            otro(cab + f + mot + (" (" + _t(ev.get("PVE_SUP_SIN_EXT_RAZ")) + ")"
                                  if sin_ext and js.verdad(ev.get("PVE_SUP_SIN_EXT_RAZ")) else ""))
        if _es_v(ev.get("EXT_OCURRIO")):
            hito("<b>✂️ Extubación " + f + h(ev.get("EXT_HORA"))
                 + (" (" + _t(ev.get("EXT_TIPO")) + ")" if js.verdad(ev.get("EXT_TIPO")) else "") + "</b>")
        if _es_v(ev.get("EXT_REINTUB")):
            raz = ev.get("EXT_REINTUB_RAZ")
            hito("<b>⚠️ Reintubación " + f + h(ev.get("REINTUB_HORA"))
                 + (" · por " + _t(raz).lower() if js.verdad(raz) else "") + "</b>")
        if _es_v(ev.get("TQT_OCURRIO")):
            tec = ev.get("TQT_TECNICA")
            hito("<b>🔪 TQT " + f + h(ev.get("TQT_HORA")) + (" (" + _t(tec).lower() + ")" if js.verdad(tec) else "")
                 + "</b>")
        if _es_v(ev.get("DECAN_OCURRIO")):
            hito("⭕ Decanulación " + f + h(ev.get("DECAN_HORA"))
                 + (" → recanulado" if _es_v(ev.get("DECAN_RECANUL")) else ""))
        if _es_v(ev.get("PROC_RCP")):
            ciclos = js.recortar(_s(ev.get("PROC_RCP_CICLOS")))
            hito("🚨 RCP " + f + h(ev.get("PROC_RCP_HORA"))
                 + (" · " + ciclos + " ciclo" + ("" if ciclos == "1" else "s") if ciclos else "")
                 + (" — " + _t(ev.get("PROC_RCP_DET")) if js.verdad(ev.get("PROC_RCP_DET")) else ""))
        if _es_v(ev.get("PROC_PABELLON")):
            otro("🏥 Traslado a pabellón " + f)
        if _es_v(ev.get("PROC_IMAGEN")):
            otro("🩻 Traslado a imagenología " + f)
        if _es_v(ev.get("DESVINC_OCURRIO")):
            hrs = _reemplazar_punto(_s(ev.get("DESVINC_HORAS")))
            hito("<b>🔌 Desvinculación de VM " + f + h(ev.get("DESVINC_HORA"))
                 + (" → " + _t(ev.get("DESVINC_A")) if js.verdad(ev.get("DESVINC_A")) else "")
                 + ((" · reconectado" + (" tras " + hrs + " h" if hrs else ""))
                    if _es_v(ev.get("DESVINC_RECONEXION")) else " · SIN reconexión registrada") + "</b>")
        if _es_v(ev.get("TOT_CAMBIO")):
            otro("🔄 Cambio de tubo " + f)
        if _es_v(ev.get("TQT_CAMBIO")):
            otro("🔄 Cambio de cánula " + f)
        via = _s(ev.get("VENT_VIA_AEREA"))
        sop = _s(ev.get("VENT_SOPORTE"))
        if via == "TQT":
            sop_anterior = None
        elif sop:
            ya_narrado = (_es_v(ev.get("INTUB_OCURRIO")) or _es_v(ev.get("EXT_OCURRIO"))
                          or _es_v(ev.get("TQT_OCURRIO")) or _es_v(ev.get("DESVINC_OCURRIO")))
            if sop_anterior and sop_anterior != sop and not ya_narrado:
                otro("<b>🔄 Cambio de soporte: " + (_SOP_ETIQ.get(sop_anterior) or sop_anterior) + " → "
                     + (_SOP_ETIQ.get(sop) or sop) + " " + f + " · turno "
                     + ("☀️ Día" if ev.get("TURNO") == "Dia" else "🌙 Noche") + "</b>")
            sop_anterior = sop
        prono_ev = ev.get("RESP_PRONO_EVENTO")
        prono = _es_v(ev.get("RESP_POS_PRONO")) if _sin_campo(prono_ev) else _es_v(prono_ev)
        sup_ev = ev.get("RESP_SUPINO_EVENTO")
        supino = _es_v(ev.get("RESP_POS_SUPINO")) if _sin_campo(sup_ev) else _es_v(sup_ev)
        if prono:
            otro("<b>🔃 Prono " + f + (" " + _t(ev.get("RESP_PRONO_HORA")) + " hrs"
                                      if js.verdad(ev.get("RESP_PRONO_HORA")) else "") + "</b>")
        if supino:
            ph_c = ev.get("PRONO_HORAS")
            ph = _reemplazar_punto("0" if (ph_c == 0 and not isinstance(ph_c, bool)) else _s(ph_c))
            otro("<b>🔃 Supino " + f + (" " + _t(ev.get("RESP_SUPINO_HORA")) + " hrs"
                                       if js.verdad(ev.get("RESP_SUPINO_HORA")) else "")
                 + (" · tras " + ph + " h en prono" if ph else "") + "</b>")
    por_ceder = max(0, len(eventos) - _ENT_MAX_EVENTOS)
    salida = []
    for t, fijo in eventos:
        if por_ceder > 0 and not fijo:
            por_ceder -= 1
            continue
        salida.append(t)
    return salida


def _sin_campo(x) -> bool:
    """`x === undefined || x === ''`: la fila no trae el campo (en una fila completa la celda vacía es '', y una
    columna que la hoja no tiene llega como None)."""
    return x is None or x is _U or (isinstance(x, str) and x == "")


def _json_lista(x) -> list:
    """`JSON.parse(x || '[]')` que sea lista, o [] (también si no se puede leer)."""
    try:
        a = _parse_js(js.o(x, "[]"))
    except ValueError:
        return []
    return a if isinstance(a, list) else []


def ent_ficha(id_: str, c: dict, e, episodio: list, cultivo, fecha: str, turno: str, e_prev, *, vent_por_cama: dict,
              cut_eval: int, cut_pve: int) -> dict:
    """_entFicha: la ficha de entrega de una cama (`c` = su fila de CAMAS_ESTADO, {} si no existe)."""
    tiene_evo = e is not None
    heredado_de = _s(e_prev.get("TURNO_KEY")) if (e is None and e_prev is not None) else ""
    if e is None and e_prev is not None:
        e = e_prev
    g = c.get

    eventos = _eventos(episodio)

    pves = {}
    for ev in episodio:
        if ev.get("PVE_VAL") == "si" and js.verdad(ev.get("PVE_RESULTADO")):
            pves[js.texto(ev.get("TURNO_KEY"))] = ev.get("PVE_RESULTADO")
    weaning = weaning_clase(pves, fecha, _val(_ev(e, "VENT_SOPORTE"), g("SOPORTE", _U)))

    evals = []

    def fir(f) -> str:
        return ", " + _t(f) if _val(f) != "" else ""

    if _val(g("ULT_MRC", _U)) != "":
        evals.append("MRC-SS " + _t(g("ULT_MRC")) + (" (" + _dd(g("ULT_MRC_FECHA")) + fir(g("ULT_MRC_FIRMA", _U)) + ")"
                                                     if js.verdad(g("ULT_MRC_FECHA")) else ""))
    if _val(g("ULT_FSS", _U)) != "":
        evals.append("FSS " + _t(g("ULT_FSS")) + (" (" + _dd(g("ULT_FSS_FECHA")) + fir(g("ULT_FSS_FIRMA", _U)) + ")"
                                                  if js.verdad(g("ULT_FSS_FECHA")) else ""))
    if _val(g("ULT_DINAMO", _U)) != "":
        evals.append("Dinamo " + _t(g("ULT_DINAMO")) + " kg")
    cpax, cpax_f = "", ""
    for ev in episodio:
        if _val(ev.get("CPAX_TOTAL", _U)) != "":
            cpax, cpax_f = ev.get("CPAX_TOTAL"), _dd(ev.get("FECHA"))
    if not (isinstance(cpax, str) and cpax == ""):
        evals.append("CPAx " + _t(cpax) + (" (" + cpax_f + ")" if cpax_f else ""))

    hito_motor = hito_motor_episodio(episodio)

    def profunda(ev) -> bool:
        tipo = _s(ev.get("SED_TIPO"))
        if not tipo or tipo == "Sin sedación":
            return False
        return not _es_v(ev.get("SED_VIGIL"))

    sed_susp, bnm_susp, sed_antes, bnm_antes = "", "", False, False
    for ev in episodio:
        tipo = _s(ev.get("SED_TIPO"))
        if profunda(ev):
            sed_antes, sed_susp = True, ""
        elif tipo and sed_antes and not sed_susp:
            sed_susp = _dd(ev.get("FECHA"))
        if _es_v(ev.get("SED_BNM")):
            bnm_antes, bnm_susp = True, ""
        elif bnm_antes and not bnm_susp:
            bnm_susp = _dd(ev.get("FECHA"))

    try:
        a = _parse_js(js.o(_val(_ev(e, "FASE_JSON"), g("FASE_JSON", _U)), "[]"))
        fases = [x for x in a if js.verdad(x)] if isinstance(a, list) else []
    except ValueError:
        fases = []

    disp = []
    en_vm = js.texto(g("SOPORTE", "undefined")) == "VM"
    va_c = _s(g("VIA_AEREA"))
    humid_c = bool(stat_iso(g("DISP_HUMID_FECHA")))
    vent_c = vent_por_cama.get(js.texto(g("ID_CAMA", "undefined")), "") if en_vm else ""
    for nombre, valor, dur, aplica in (
            ("HME", g("DISP_HME_FECHA"), 2, (en_vm and not humid_c) or js.texto(g("MODO", "undefined")) == "HME"),
            ("HEPA", g("DISP_HEPA_FECHA"), 3, en_vm and bool(vent_c) and not dispositivos.hepa_fijo_equipo(vent_c)),
            ("T.Care", g("DISP_TC_FECHA"), 3, va_c in ("TOT", "TQT"))):
        if not aplica:
            continue
        iso = stat_iso(valor)
        if not iso:
            continue
        dias = fechas.dias_entre(iso, fecha)
        cambio = dispositivos.sumar_dias_iso(iso, dur)
        disp.append({"n": nombre, "dia": _num(dias + 1), "dur": dur, "cambio": _dd(cambio),
                     "estado": "vencido" if dias >= dur else ("cambiar" if dias == dur - 1 else "ok")})

    if e is not None:
        dias_vm = _val(e.get("DIAS_VM"), "")
        dias_est = _val(e.get("DIA_ESTADIA"), "")
    else:
        dias_vm = fechas.dias_entre(g("FECHA_INICIO_SOPORTE"), fecha) if js.texto(g("SOPORTE", "undefined")) == "VM" else ""
        dias_est = fechas.dias_entre(g("FECHA_INGRESO"), fecha) if js.verdad(g("FECHA_INGRESO")) else ""
    alertas = []
    n_vm, n_est = _ent(dias_vm), _ent(dias_est)
    if n_vm is not None and n_vm >= 14:
        alertas.append("VM " + _t(dias_vm) + "d")
    if n_est is not None and n_est >= 21:
        alertas.append(_t(dias_est) + "d UCI")
    if _es_v(g("KTM_SUSP")):
        alertas.append("KTM contraindicada")
    coop = bool(_RE_COOP.fullmatch(js.recortar(_s(g("ULT_COOP")))))
    mrc_vacio, fss_vacio = _val(g("ULT_MRC", _U)) == "", _val(g("ULT_FSS", _U)) == ""
    if coop and mrc_vacio:
        alertas.append("MRC-SS pendiente — cooperador, evaluable desde ya")
    if coop and fss_vacio:
        alertas.append("FSS-ICU pendiente — cooperador, evaluable desde ya")
    if not coop and mrc_vacio and fss_vacio:
        cp = js.recortar(_s(g("ULT_COOP")))
        alertas.append("MRC/FSS no evaluables aún — " + ("cooperación: " + cp if cp else "sedación/cooperación sin registrar"))

    def edad_eval(f):
        iso = stat_iso(f)
        return fechas.dias_entre(iso, fecha) if iso else None

    edad_mrc = edad_eval(g("ULT_MRC_FECHA")) if coop and not mrc_vacio else None
    if edad_mrc is not None and edad_mrc > cut_eval:
        alertas.append("MRC-SS hace " + _t(edad_mrc) + "d")
    edad_fss = edad_eval(g("ULT_FSS_FECHA")) if coop and not fss_vacio else None
    if edad_fss is not None and edad_fss > cut_eval:
        alertas.append("FSS-ICU hace " + _t(edad_fss) + "d")
    if not tiene_evo:
        alertas.append("Sin evolución de este turno")

    prono_ts = ""
    for ev2 in episodio:
        if _es_v(ev2.get("RESP_PRONO_EVENTO")) and js.verdad(ev2.get("PRONO_INICIO_TS")):
            prono_ts = js.texto(ev2.get("PRONO_INICIO_TS"))
        if _es_v(ev2.get("RESP_SUPINO_EVENTO")):
            prono_ts = ""
    prono = None
    if prono_ts:
        turno_ref = js.o(turno, _ev(e, "TURNO"), "")
        h_ent = fechas.horas_entre_ts(prono_ts, ts_evento_turno(fecha, turno_ref, ""))
        prono = {"desde": prono_ts, "horas": h_ent}

    mrc_n = _ent(g("ULT_MRC"))
    icuaw = ({"mrc": g("ULT_MRC"), "fecha": _dd(g("ULT_MRC_FECHA"))}
             if coop and not mrc_vacio and mrc_n is not None and mrc_n < 48 else None)
    candidato_pve = js.texto(g("SOPORTE", "undefined")) == "VM" and _es_v(g("WEAN_CAND_PVE"))
    pve_racha = 0
    if candidato_pve:
        for ev in reversed(episodio):
            if not turno_candidato_pve(ev):
                break
            pve_racha += 1
        if pve_racha >= cut_pve:
            alertas.append("Candidato a PVE hace " + str(pve_racha) + " turnos sin PVE")

    def resultado_cultivo() -> str:
        filas = sorted(episodio, key=lambda x: js.texto(x.get("TURNO_KEY")), reverse=True)
        if e is not None and js.recortar(_s(e.get("EX_CULT_RESULTADO"))):
            return js.recortar(js.texto(e.get("EX_CULT_RESULTADO")))
        for fila in filas:
            r = js.recortar(_s(fila.get("EX_CULT_RESULTADO")))
            if r:
                return r
        return ""

    def secr() -> str:
        partes = [js.texto(x) for x in (e.get("RESP_SECR_REOL"), e.get("RESP_SECR_CAR"), e.get("RESP_SECR_QTY"))
                  if js.verdad(x)]
        return "tose, moviliza y deglute" if js.texto(e.get("RESP_SECR_QTY")) == "auto" else " ".join(partes)

    def pendientes() -> object:
        try:
            p = _parse_js(js.o(e.get("PLAN_PENDIENTES"), "[]"))
        except ValueError:
            return []
        return js.o(p, [])

    hay = e is not None
    return {
        "idCama": id_,
        "ocupada": _es_v(g("OCUPADA")),
        "tieneEvo": tiene_evo,
        "heredadoDe": heredado_de,
        "nombre": _val(_ev(e, "PAC_NOMBRE"), g("NOMBRE", _U)),
        "edad": _val(_ev(e, "PAC_EDAD"), g("EDAD", _U)),
        "sexo": _val(_ev(e, "PAC_SEXO"), g("SEXO", _U)),
        "diagnostico": _val(_ev(e, "PAC_DIAGNOSTICO"), g("DIAGNOSTICO", _U)),
        "diasEstadia": _num(dias_est), "diasVM": _num(dias_vm),
        "fechaIngreso": _s(g("FECHA_INGRESO"))[:10],
        "viaAerea": _val(_ev(e, "VENT_VIA_AEREA"), g("VIA_AEREA", _U)),
        "totN": _val(_ev(e, "VENT_TOT_NUM"), g("TOT_NUMERO", _U)),
        "totCm": _val(_ev(e, "VENT_TOT_CM"), g("TOT_CM_LABIO", _U)),
        "tqtN": _val(_ev(e, "VENT_TQT_CALIBRE"), g("TQT_CALIBRE", _U)),
        "soporte": _val(_ev(e, "VENT_SOPORTE"), g("SOPORTE", _U)),
        "modo": _val(_ev(e, "VENT_MODO"), g("MODO", _U)),
        "params": ent_params(e) if hay else "",
        "mec": ent_mec(e) if hay else "",
        "gcs": _val(e.get("SED_GCS_TOT")) if hay else "",
        "gcsOVM": ("O" + _t(e.get("SED_GCS_O")) + "·V" + _t(e.get("SED_GCS_V")) + "·M" + _t(e.get("SED_GCS_M"))
                   if hay and all(_val(e.get(k)) != "" for k in ("SED_GCS_O", "SED_GCS_V", "SED_GCS_M")) else ""),
        "pic": _val(e.get("HEMO_PIC")) if hay else "", "ppc": _val(e.get("HEMO_PPC")) if hay else "",
        "fases": fases,
        "hitoMotor": hito_motor,
        "sedSusp": sed_susp, "bnmSusp": bnm_susp,
        "catResp": {"pje": _val(g("CAT_RESP_PJE", _U)), "nivel": _val(g("CAT_RESP_NIVEL", _U))},
        "catMotor": {"pje": _val(g("CAT_MOTOR_PJE", _U)), "nivel": _val(g("CAT_MOTOR_NIVEL", _U))},
        "sedTipo": _val(e.get("SED_TIPO")) if hay else "",
        "sas": _val(e.get("SED_SAS")) if hay else "",
        "sasMeta": _val(e.get("SED_SAS_META")) if hay else "",
        "sedVigil": _es_v(e.get("SED_VIGIL")) if hay else False,
        "sedFarmacos": _json_lista(_ev(e, "SED_FARMACOS")),
        "bnm": _es_v(e.get("SED_BNM")) if hay else False,
        "cooperacion": _val(_ev(e, "SED_COOPERACION"), g("ULT_COOP", _U)),
        "dva": (_RE_DVA.sub("", _s(e.get("HEMO_DVA")).replace("Sin requerimientos", "", 1), count=1)
                if hay else ""),
        "hemoEstado": _val(e.get("HEMO_ESTADO")) if hay else "",
        "secr": secr() if hay else "",
        "ktmNivel": _val(e.get("KTM_NIVEL_KTR"), "") if hay else _val(g("KTM_NIVEL", _U), ""),
        "ktmRealizada": _es_v(e.get("KTM_REALIZADA")) if hay else False,
        "ktmSuspendida": _es_v(e.get("KTM_SUSPENDIDA")) if hay else _es_v(g("KTM_SUSP")),
        "ktmContra": _val(e.get("KTM_CONTRA_RAZON"), _val(e.get("KTM_CONTRA_CAT"))) if hay else "",
        "ktmAlerta": _es_v(e.get("KTM_ALERTA")) if hay else False,
        "ktmAlertaRaz": _val(e.get("KTM_ALERTA_RAZ"), _val(e.get("KTM_ALERTA_CAT"))) if hay else "",
        "ktr": _val(e.get("RESP_KTR_CANT"), "") if hay else "",
        "eventos": eventos,
        "evals": evals,
        "dispositivos": disp,
        "alertas": alertas,
        "weaning": weaning,
        "prono": prono,
        "icuaw": icuaw,
        "candidatoPve": candidato_pve,
        "pveRacha": pve_racha,
        "ultimoCultivo": ({"fecha": _dd(cultivo["iso"]), "nombre": cultivo["nombre"], "micro": _val(g("AISL_MICRO", _U)),
                           "resultado": resultado_cultivo()} if cultivo else None),
        "plan": _val(e.get("PLAN_PLANES")) if hay else "",
        "pendientes": pendientes() if hay else [],
        "nota": _val(e.get("PLAN_NOTA_TURNO")) if hay else "",
        "firma": _val(_ev(e, "PLAN_FIRMA_KINE"), g("FIRMA_KINE", _U)),
    }


# ---------------------------------------------------------------------------
# Lecturas de la base
# ---------------------------------------------------------------------------

def _evos_de_camas(sel: set) -> list:
    """repoLeerFiltrado('EVOLUCIONES', 'ID_CAMA', v => sel[String(v).trim()]): filas completas, en orden. Baja solo la
    columna ID_CAMA para elegir y después las filas que calzan."""
    numeros = [f for f, celda in repo.columna("EVOLUCIONES", "ID_CAMA") if js.recortar(js.texto(celda)) in sel]
    if not numeros:
        return []
    return [completa("EVOLUCIONES", celdas) for _, celdas in sorted(repo.leer_filas("EVOLUCIONES", numeros).items())]


def _procedimientos() -> list:
    """Las cuatro columnas de PROCEDIMIENTOS que mira la entrega (Diego baja la hoja entera)."""
    cols = ("ID_CAMA", "PATIENT_ID", "NOMBRE_PROC", "FECHA")
    return [{c: celdas.get(c, "") for c in cols} for _, celdas in repo.leer_columnas("PROCEDIMIENTOS", cols)]


def fecha_y_turno_validos(fecha, turno) -> "str | None":
    """El motivo del rechazo si la fecha no es 'yyyy-MM-dd' o el turno no es Dia/Noche (endurecimiento 2h)."""
    f = stat_iso(fecha)
    try:
        valida = bool(_FECHA.fullmatch(f)) and date.fromisoformat(f) is not None
    except ValueError:
        valida = False
    if not valida:
        return "Fecha inválida (se espera aaaa-mm-dd)."
    if turno not in ("Dia", "Noche"):
        return "Turno inválido (Dia o Noche)."
    return None


def obtener_entrega_turno(id_camas: list, fecha, turno, *, ahora, entregados: "list | None" = None) -> dict:
    """obtenerEntregaTurno(idCamas, fecha, turno): la entrega de las camas elegidas. `entregados` recibe los
    episodios cuya ficha salió (registro de accesos)."""
    try:
        if not id_camas:
            return err("No se seleccionaron camas.", VALIDACION)
        motivo = fecha_y_turno_validos(fecha, turno)
        if motivo:
            return err(motivo, VALIDACION)
        fecha = stat_iso(fecha)
        turno_key = fecha + "-" + turno
        sel = [js.texto(x) for x in id_camas]
        set_sel = set(sel)

        camas = rango.espejos_vigentes([completa("CAMAS_ESTADO", c) for c in repo.leer("CAMAS_ESTADO")], ahora)
        cama_por_id = {}
        for c in camas:
            cama_por_id[js.texto(c.get("ID_CAMA"))] = c

        evo_turno, episodio_por_cama = {}, {}
        for e in _evos_de_camas(set_sel):
            id_ = js.texto(e.get("ID_CAMA"))
            if id_ not in set_sel:
                continue
            cama = cama_por_id.get(id_)
            pid_c = _s(cama.get("PATIENT_ID")) if cama else ""
            pid_e = _s(e.get("PATIENT_ID"))
            ajena = bool(pid_c) and bool(pid_e) and pid_c != pid_e
            if js.texto(e.get("TURNO_KEY")) == turno_key and not ajena:
                evo_turno[id_] = e
            if cama and js.verdad(cama.get("PATIENT_ID")) and js.texto(e.get("PATIENT_ID")) == js.texto(cama["PATIENT_ID"]):
                episodio_por_cama.setdefault(id_, []).append(e)
        for lista in episodio_por_cama.values():
            lista.sort(key=lambda x: js.texto(x.get("TURNO_KEY")))

        cultivo_por_cama = {}
        for p in _procedimientos():
            id_ = js.texto(p.get("ID_CAMA"))
            if id_ not in set_sel:
                continue
            pid_cu = _s(cama_por_id[id_].get("PATIENT_ID")) if id_ in cama_por_id else ""
            pid_pr = _s(p.get("PATIENT_ID"))
            if pid_cu and pid_pr and pid_cu != pid_pr:
                continue
            if not _RE_CULTIVO.search(_s(p.get("NOMBRE_PROC")).upper()):
                continue
            iso = stat_iso(p.get("FECHA"))
            if not iso:
                continue
            if id_ not in cultivo_por_cama or js.menor(cultivo_por_cama[id_]["iso"], iso):
                cultivo_por_cama[id_] = {"iso": iso, "nombre": p.get("NOMBRE_PROC")}

        evo_prev = {}
        for id_ in sel:
            if id_ in evo_turno:
                continue
            epi = episodio_por_cama.get(id_, [])
            for x in reversed(epi):
                if js.menor(js.texto(x.get("TURNO_KEY")), turno_key):
                    evo_prev[id_] = x
                    break

        vent_por_cama = dispositivos.ventiladores_por_cama()
        cut_eval = _ent(config.valor("EVAL_DIAS_ALERTA", "5")) or 5
        cut_pve = _ent(config.valor("PVE_TURNOS_ALERTA", "2")) or 2
        fichas = []
        for id_ in sel:
            c = cama_por_id.get(id_, {})
            e = evo_turno.get(id_)
            fichas.append(ent_ficha(id_, c, e, episodio_por_cama.get(id_, []), cultivo_por_cama.get(id_), fecha,
                                    turno, evo_prev.get(id_), vent_por_cama=vent_por_cama, cut_eval=cut_eval,
                                    cut_pve=cut_pve))
            if entregados is not None:
                _anotar(entregados, id_, c, e if e is not None else evo_prev.get(id_), fichas[-1])

        ocupadas = sum(1 for c in camas if _es_v(c.get("OCUPADA")))
        en_vm = sum(1 for c in camas if _es_v(c.get("OCUPADA")) and js.texto(c.get("SOPORTE")) == "VM")
        momento = ahora.astimezone(timezone.utc)
        return ok({
            "fecha": fecha, "turno": turno, "turnoKey": turno_key,
            "generado": momento.strftime("%Y-%m-%dT%H:%M:%S.") + f"{momento.microsecond // 1000:03d}Z",
            "resumen": {"ocupadas": ocupadas, "enVM": en_vm, "totalCamas": len(camas), "entregadas": len(fichas)},
            "fichas": fichas,
        })
    except Exception as e:  # noqa: BLE001 — como el try/catch de Diego, sin el mensaje (puede traer datos)
        return err(f"obtenerEntregaTurno: {type(e).__name__}", INTERNO)


def _anotar(entregados: list, id_: str, c: dict, e, ficha: dict) -> None:
    """Registro de accesos: el episodio de la cama y, si la ficha se armó con una evolución de otro PATIENT_ID (cama sin
    paciente anotado), también ese. Una ficha sin episodio ni datos del paciente no se anota."""
    antes = len(entregados)
    pid_c = _s(c.get("PATIENT_ID"))
    if pid_c:
        entregados.append(pid_c)
    pid_e = _s(e.get("PATIENT_ID")) if e is not None else ""
    if pid_e and pid_e != pid_c:
        entregados.append(pid_e)
    if len(entregados) == antes and (e is not None or js.verdad(ficha.get("nombre"))):
        entregados.append(f"sin-pid:cama:{id_}")


# ---------------------------------------------------------------------------
# Historial
# ---------------------------------------------------------------------------

def guardar_entrega_turno(payload: dict, ctx: dict, *, ahora) -> dict:
    """guardarEntregaTurno(payload, ctx): una fila en ENTREGAS_TURNO, bajo el candado. Quien entrega y el correo salen
    de la sesión (Diego toma `kineEntrega` del cliente)."""
    from tens.formato import cortar_utf16

    def hacer():
        motivo = fecha_y_turno_guardado(payload.get("fecha"), payload.get("turno"))
        if motivo:
            return err(motivo, VALIDACION)
        r = payload.get("resumen") if isinstance(payload.get("resumen"), dict) else {}
        ids_camas = payload.get("idCamas") if isinstance(payload.get("idCamas"), list) else []
        fila = {
            "ID": "ENT_" + str((ahora - _EPOCA) // timedelta(milliseconds=1)),   # Date.now()
            "TIMESTAMP": fechas.ahora_ts(ahora),
            "FECHA": js.o(payload.get("fecha"), ""),
            "TURNO": js.o(payload.get("turno"), ""),
            "KINE_ENTREGA": js.o(ctx.get("firma"), ""),
            "KINE_RECIBE": js.o(payload.get("kineRecibe"), ""),
            "AUTOR_EMAIL": js.o(ctx.get("email"), ""),
            "CAMAS_N": len(ids_camas),
            "OCUPADAS": js.o(r.get("ocupadas"), ""),
            "EN_VM": js.o(r.get("enVM"), ""),
            "CAMAS_IDS": ",".join("" if x is None else js.texto(x) for x in ids_camas),
            "NOTAS": js.o(payload.get("notas"), ""),
            "SNAPSHOT_JSON": cortar_utf16(_s(payload.get("snapshotJson")), SNAPSHOT_MAX),
        }
        repo.insertar("ENTREGAS_TURNO", {k: v for k, v in fila.items() if not (isinstance(v, str) and v == "")})
        return ok({"id": fila["ID"], "entidad": "ENTREGAS_TURNO"})

    return con_candado("guardarEntregaTurno", hacer)


def fecha_y_turno_guardado(fecha, turno) -> "str | None":
    """El motivo del rechazo de GUARDAR_ENTREGA_TURNO (endurecimiento 2h, revisión del PR #58): FECHA tiene que ser un
    texto 'aaaa-mm-dd' que exista en el calendario (nada de horas ni de fechas como 2026-02-30) y TURNO Dia o Noche.
    Diego guarda lo que llegue (o vacío)."""
    if not isinstance(fecha, str) or not _FECHA.fullmatch(fecha):
        return "Fecha inválida (se espera aaaa-mm-dd)."
    return fecha_y_turno_validos(fecha, turno)


def obtener_entregas_turno(limite, entregados: "list | None" = None) -> dict:
    """obtenerEntregasTurno(limite): cabeceras del historial, de la más nueva a la más vieja, sin el snapshot.
    `entregados` recibe `entrega:<ID>` por cada fila devuelta (registro de accesos: NOTAS es texto libre del kine y
    puede traer lo que sea de los pacientes)."""
    try:
        cols = ("ID", "TIMESTAMP", "FECHA", "TURNO", "KINE_ENTREGA", "KINE_RECIBE", "CAMAS_N", "OCUPADAS", "EN_VM",
                "CAMAS_IDS", "NOTAS")
        filas = [{c: celdas.get(c, "") for c in cols} for _, celdas in repo.leer_columnas("ENTREGAS_TURNO", cols)]
        rows = [{"id": v["ID"], "timestamp": v["TIMESTAMP"], "fecha": v["FECHA"], "turno": v["TURNO"],
                 "kineEntrega": v["KINE_ENTREGA"], "kineRecibe": v["KINE_RECIBE"], "camasN": v["CAMAS_N"],
                 "ocupadas": v["OCUPADAS"], "enVM": v["EN_VM"], "camasIds": v["CAMAS_IDS"], "notas": v["NOTAS"]}
                for v in filas]
        rows.reverse()
        if js.verdad(limite):
            rows = rows[:_corte(limite, len(rows))]
        if entregados is not None:
            entregados.extend("entrega:" + js.texto(v["id"]) for v in rows)
        return ok(rows)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerEntregasTurno: {type(e).__name__}", INTERNO)


def _corte(limite, n: int) -> int:
    """El `end` de Array.prototype.slice(0, limite) sobre n elementos."""
    x = a_numero_js(limite)
    if x != x:   # NaN
        return 0
    if math.isinf(x):
        return n if x > 0 else 0
    fin = int(x)  # trunca hacia 0
    return max(n + fin, 0) if fin < 0 else min(fin, n)
