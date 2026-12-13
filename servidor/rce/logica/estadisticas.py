"""Estadísticas, tabla dinámica e indicadores de la pantalla (familia 2i, parte 1): porte de `obtenerStats`,
`datosPivot`, `_ktmMotivo`, `_pveMotivo`, `_ktmFundNorm` y `_statISO` (v2/svc_stats.gs) y de `calcularIndicadores`
(v2/svc_indicadores.gs), commit de Diego 499358a.

Las cifras tienen que ser las MISMAS que las de Apps Script: cada comparación, cada `parseInt`/`parseFloat`, cada
`Math.round` y cada `||` siguen al pie de la letra el código de Diego (`rce.logica.js` y `camas.flotante`/`redondear`).
Donde la skill `rce-kine` (references/indicadores.md) dice otra cosa, manda Diego (las diferencias están anotadas en
servidor/LEEME.md, familia 2i-1).

Diferencias con Diego en CÓMO se lee, no en lo que se responde:
- Diego baja las hojas enteras (`repoLeerTodos`; los indicadores, solo `_CAMPOS_INDICADORES` de EVOLUCIONES). Aquí
  se bajan solo las columnas que cada cálculo usa (`repo.leer_columnas`), así nombre y RUT de las evoluciones ni
  siquiera se descifran. Una celda vacía se lee "" (como la fila completa de Apps Script).
- Lo que comparten con la familia 2i-2 (GENERAR_REM, GET_AUDITORIA) — `stat_iso`, `ktm_motivo`, `pve_motivo`,
  `fund_norm` y `ms_fecha` — queda público aquí con nombre claro."""
import math
import re
import unicodedata

from . import config, indicadores_celular, js, rem, repo
from .camas import VALIDACION, err, flotante, numero_js, ok, redondear, rut_normal, stat_iso
from .pacientes import _clave_locale

HOJAS_EVO = ("EVOLUCIONES", "EVOLUCIONES_ARCHIVO")
PIVOT_TOPE = 2500   # datosPivot: LIM

# _KTM_RAZON_SUBREGISTRO / _PVE_RAZON_SUBREGISTRO / _PVE_MOT_EXTUBADO de svc_stats.gs.
KTM_RAZON_SUBREGISTRO = ("Otro",)
PVE_RAZON_SUBREGISTRO = ("Otra",)
PVE_MOT_EXTUBADO = "Extubación en el turno (sin PVE)"

# _CAMPOS_INDICADORES de svc_indicadores.gs: lo que no esté aquí el cálculo de Diego lo ve vacío.
CAMPOS_INDICADORES = (
    "PATIENT_ID", "FECHA", "TURNO_KEY",
    "VENT_SOPORTE", "VENT_SOPORTE_FINAL", "VENT_VIA_AEREA", "VENT_CUFF_EST",
    "EXT_OCURRIO", "EXT_TIPO", "EXT_HORA", "EXT_MOTIVO",
    "PVE_VAL", "TQT_OCURRIO",
    "KTM_REALIZADA", "KTM_CANT", "RESP_KTR_CANT",
    "DESVINC_OCURRIO", "DESVINC_RECONEXION", "DESVINC_HORAS",
    "VFON_USADA", "VFON_MIN",
)

# Columnas de EVOLUCIONES que lee obtenerStats (incluida la DAUCI actual, que recorre todas las evoluciones).
CAMPOS_STATS = (
    "PATIENT_ID", "COD_PACIENTE", "FECHA", "TURNO", "TURNO_KEY", "PAC_DIAG_REM", "ES_INGRESO", "VENT_SOPORTE",
    "INTUB_OCURRIO", "EXT_OCURRIO", "EXT_TIPO", "PVE_VAL", "PVE_RESULTADO", "PVE_SUP_SIN_EXT", "PVE_SC_RAZON",
    "PVE_SC_DET", "DECAN_OCURRIO", "DECAN_RECANUL", "TOT_CAMBIO", "KTM_REALIZADA", "KTM_NIVEL_KTR", "KTM_TIEMPO_MIN",
    "KTM_SUSPENDIDA", "KTM_CONTRA_RAZON", "KTM_CONTRA_MANUAL", "KTM_CONTRA_CAT", "KTM_NO_REALIZADA", "KTM_NO_RAZON",
    "KTM_NO_COMENTARIO", "RESP_KTR_CANT", "KTM_IMT", "PROC_JSON", "CAT_RESP_NIVEL", "CAT_RESP_PJE",
    "CAT_MOTOR_NIVEL", "CAT_MOTOR_PJE", "EVAL_T_MRC",
)

# Columnas de EVOLUCIONES que lee datosPivot (su lista blanca de salida + lo que necesita para armarla). PATIENT_ID
# se lee SOLO para el registro de accesos: nunca sale en una fila.
CAMPOS_PIVOT = (
    "PATIENT_ID", "FECHA", "TURNO_KEY", "TURNO", "ID_CAMA", "PAC_SEXO", "PAC_EDAD", "PAC_DIAG_REM", "FASE_JSON",
    "VENT_VIA_AEREA", "VENT_SOPORTE", "VENT_MODO", "DIA_ESTADIA", "RESP_KTR_CANT", "KTM_REALIZADA", "KTM_SUSPENDIDA",
    "KTM_NO_REALIZADA", "KTM_CONTRA_RAZON", "KTM_CONTRA_CAT", "KTM_NO_RAZON", "KTM_NIVEL_KTR", "KTM_IMT", "KTM_EMS",
    "EVAL_IMS", "PVE_VAL", "PVE_RESULTADO", "PVE_SC_RAZON", "PVE_SC_DET", "EXT_OCURRIO", "EXT_TIPO",
    "VENT_CUFF_EST", "VENT_FIO2", "VENT_PEEP", "VENT_PAFI", "EVAL_T_MRC", "CPAX_TOTAL",
)
# Las llaves de cada fila del pivot, en el orden de Diego. Ninguna es nombre, RUT, código ni PATIENT_ID.
LISTA_BLANCA_PIVOT = (
    "FECHA", "MES", "TURNO", "CAMA", "SEXO", "EDAD", "DIAG_REM", "FASE", "VIA_AEREA", "SOPORTE", "MODO",
    "DIA_ESTADIA", "KTR", "KTM", "KTM_MOTIVO", "NIVEL_KTM", "IMT", "EMS", "IMS", "PVE", "PVE_RESULTADO",
    "PVE_MOTIVO", "PVE_DETALLE", "EXTUBACION", "CUFF", "FIO2", "PEEP", "PAFI", "MRC", "CPAX",
)

_ISO_FECHA = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_FECHA_DATE = re.compile(r"^([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?$")
_HORA_JS = re.compile(r"^[0-9]{1,2}:[0-9]{2}")
_FALLEC = re.compile(r"fallec", re.IGNORECASE)
_NOCHE = re.compile(r"Noche$", re.IGNORECASE)
_MARCAS = re.compile("[̀-ͯ]")
_ESPACIOS = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# Utilidades (compartidas con 2i-2)
# ---------------------------------------------------------------------------

def _vv(v) -> bool:
    """`v === true || v === 'TRUE' || v === 'true'` (el booleano propio de _ktmMotivo/_pveMotivo/datosPivot)."""
    return v is True or v == "TRUE" or v == "true"


def _es_t(v) -> bool:
    """`esT` de datosPivot: `v === true || v === 'TRUE'`."""
    return v is True or v == "TRUE"


def _trim(x) -> str:
    """`String(x || '').trim()`."""
    return js.recortar(js.texto(js.o(x, "")))


def ktm_motivo(e: dict) -> str:
    """_ktmMotivo: la etiqueta del motivo por el que NO se hizo la KTM ('' si se hizo o no se declaró)."""
    if _vv(e.get("KTM_SUSPENDIDA")):
        return _trim(e.get("KTM_CONTRA_RAZON")) or _trim(e.get("KTM_CONTRA_CAT")) or "Contraindicada"
    if _vv(e.get("KTM_NO_REALIZADA")):
        return _trim(e.get("KTM_NO_RAZON")) or "Sin motivo registrado"
    return ""


def pve_motivo(e: dict) -> str:
    """_pveMotivo: la etiqueta del motivo por el que NO se realizó la PVE ('' si se hizo o no corresponde)."""
    if js.texto(js.o(e.get("PVE_VAL"), "")) != "no":
        return ""
    if _vv(e.get("EXT_OCURRIO")) and js.texto(js.o(e.get("EXT_TIPO"), "")) != "sin_condiciones":
        return PVE_MOT_EXTUBADO
    return _trim(e.get("PVE_SC_RAZON")) or "Sin motivo registrado"


def fund_norm(t) -> str:
    """_ktmFundNorm: minúsculas, sin tildes y con los espacios de más colapsados (clave para agrupar textos)."""
    s = js.recortar(js.texto(js.o(t, ""))).lower()
    s = _MARCAS.sub("", unicodedata.normalize("NFD", s))
    return _ESPACIOS.sub(" ", s)


def _dias_civiles(a: int, m: int, d: int) -> int:
    """Días desde 1970-01-01 (calendario gregoriano proléptico; vale para cualquier año, también el 0)."""
    a -= m <= 2
    era = (a if a >= 0 else a - 399) // 400
    yoe = a - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def ms_fecha(texto) -> float:
    """`new Date(texto).getTime()` para una fecha ISO sin hora (AAAA, AAAA-MM o AAAA-MM-DD): medianoche UTC. Como V8,
    el día 1..31 se acepta en cualquier mes y se corre al mes siguiente (2026-02-30 = 2 de marzo). Cualquier otra forma
    da NaN (V8 probaría su lector heredado, en hora local: no se imita)."""
    m = _FECHA_DATE.match(js.texto(texto))
    if not m:
        return math.nan
    a, mes, dia = int(m[1]), int(m[2] or 1), int(m[3] or 1)
    if not (1 <= mes <= 12 and 1 <= dia <= 31):
        return math.nan
    return float((_dias_civiles(a, mes, 1) + dia - 1) * 86400000)


def _r1(x: float):
    """`Math.round(x * 10) / 10`."""
    return numero_js(redondear(x * 10) / 10)


def _nulo(x):
    """Un número que no es finito sale como null (JSON.stringify)."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return numero_js(x)


def _tally(obj: dict, k) -> None:
    k = js.recortar(js.texto(js.o(k, "")))
    if not k:
        return
    obj[k] = obj.get(k, 0) + 1


def _entero_o(x, defecto):
    """`parseInt(x) || defecto`."""
    n = js.entero(x)
    return n if n else defecto


def _leer_evos(campos, hojas=HOJAS_EVO) -> list:
    """repoLeerTodos('EVOLUCIONES').concat(repoLeerTodos('EVOLUCIONES_ARCHIVO')), solo con esas columnas."""
    salida = []
    for hoja in hojas:
        salida += [c for _, c in repo.leer_columnas(hoja, campos)]
    return salida


def _leer(hoja: str, campos) -> list:
    return [c for _, c in repo.leer_columnas(hoja, campos)]


# ---------------------------------------------------------------------------
# GET_STATS
# ---------------------------------------------------------------------------

def _cerrar_otros(otros: dict, campo: str) -> list:
    """El subregistro de «otros»: la etiqueta es la variante MÁS ESCRITA (empates por localeCompare), ordenado por n."""
    salida = []
    for f in otros.values():
        vs = list(f["_var"])
        if vs:
            vs.sort(key=_clave_locale)
            vs.sort(key=lambda x: -f["_var"][x])
            f[campo] = vs[0]
        f["variantes"] = len(vs) if len(vs) > 1 else 0
        del f["_var"]
        salida.append(f)
    salida.sort(key=lambda f: -f["n"])
    return salida


def obtener_stats(desde, hasta) -> dict:
    """obtenerStats: agregados del período (nunca filas crudas)."""
    desde, hasta = stat_iso(desde), stat_iso(hasta)
    if not desde or not hasta:
        return err("Faltan fechas desde/hasta.", VALIDACION)
    if js.menor(hasta, desde):
        desde, hasta = hasta, desde

    def en_rango(f) -> bool:
        return bool(f) and not js.menor(f, desde) and not js.menor(hasta, f)

    all_evos = _leer_evos(CAMPOS_STATS)
    evos = [e for e in all_evos if en_rango(stat_iso(e.get("FECHA")))]

    pacientes: dict = {}
    vm_dias: dict = {}
    dia = noche = ingresos = turnos_vm = 0
    intub = ext = ext_prog = autoext = pve_si = pve_sup = pve_frus = pve_sup_sin_ext = 0
    decan = recanul = cambios_tot = 0
    ktm_r = ktm_c = ktm_n = ktr_ses = imt_ses = 0
    ktm_tiempo, ktm_tiempo_n = 0.0, 0
    ktm_niveles, ktm_motivos_no, procs, cat_resp, cat_motor = {}, {}, {}, {}, {}
    ktm_motivos_contra, ktm_motivos_no_real = {}, {}
    ktm_otros: dict = {}

    def otro(grupo, motivo, fundamento, mes):
        motivo = _trim(motivo) or "(sin motivo)"
        fundamento = _trim(fundamento)
        k = grupo + "|" + motivo + "|" + fund_norm(fundamento)
        if k not in ktm_otros:
            ktm_otros[k] = {"grupo": grupo, "motivo": motivo, "fundamento": fundamento, "n": 0, "meses": {}, "_var": {}}
        f = ktm_otros[k]
        f["n"] += 1
        if fundamento:
            f["_var"][fundamento] = f["_var"].get(fundamento, 0) + 1
        if mes:
            f["meses"][mes] = f["meses"].get(mes, 0) + 1

    ktm_sin_motivo = {"n": 0, "noReal": 0, "contra": 0, "meses": {}}

    def sin_motivo(grupo, mes):
        ktm_sin_motivo["n"] += 1
        ktm_sin_motivo["contra" if grupo == "contra" else "noReal"] += 1
        if mes:
            ktm_sin_motivo["meses"][mes] = ktm_sin_motivo["meses"].get(mes, 0) + 1

    pve_no = 0
    pve_motivos_no: dict = {}
    pve_otros: dict = {}

    def pve_otro(motivo, detalle, mes):
        motivo = _trim(motivo) or "(sin motivo)"
        detalle = _trim(detalle)
        k = motivo + "|" + fund_norm(detalle)
        if k not in pve_otros:
            pve_otros[k] = {"motivo": motivo, "detalle": detalle, "n": 0, "meses": {}, "_var": {}}
        f = pve_otros[k]
        f["n"] += 1
        if detalle:
            f["_var"][detalle] = f["_var"].get(detalle, 0) + 1
        if mes:
            f["meses"][mes] = f["meses"].get(mes, 0) + 1

    pve_sin_motivo = {"n": 0, "meses": {}}

    def pve_sin(mes):
        pve_sin_motivo["n"] += 1
        if mes:
            pve_sin_motivo["meses"][mes] = pve_sin_motivo["meses"].get(mes, 0) + 1

    def cat_nivel(p, n):
        return "Baja" if p <= n else ("Media" if p <= n * 2 else "Alta")

    es_v = config.es_verdadero
    for e in evos:
        pid = js.texto(js.o(e.get("PATIENT_ID"), e.get("COD_PACIENTE"), "sin-id"))
        f = stat_iso(e.get("FECHA"))
        mes = f[:7]
        pac = pacientes.setdefault(pid, {"rem": "", "vm": False})
        if js.verdad(e.get("PAC_DIAG_REM")):
            pac["rem"] = e["PAC_DIAG_REM"]

        if js.texto(e.get("TURNO")) == "Noche":
            noche += 1
        else:
            dia += 1
        if es_v(e.get("ES_INGRESO")):
            ingresos += 1
        if e.get("VENT_SOPORTE") == "VM":
            turnos_vm += 1
            vm_dias[pid + "|" + f] = True
            pac["vm"] = True

        if es_v(e.get("INTUB_OCURRIO")):
            intub += 1
        if es_v(e.get("EXT_OCURRIO")):
            ext += 1
            if e.get("PVE_VAL") == "si":
                ext_prog += 1
            if "autoext" in js.texto(js.o(e.get("EXT_TIPO"), "")).lower():
                autoext += 1
        if e.get("PVE_VAL") == "si":
            pve_si += 1
        if e.get("PVE_RESULTADO") == "superada":
            pve_sup += 1
            if es_v(e.get("PVE_SUP_SIN_EXT")):
                pve_sup_sin_ext += 1
        if e.get("PVE_RESULTADO") == "frustra":
            pve_frus += 1
        if e.get("PVE_VAL") == "no":
            pve_no += 1
            p_raz = pve_motivo(e)
            _tally(pve_motivos_no, p_raz)
            if p_raz == "Sin motivo registrado":
                pve_sin(mes)
            elif p_raz in PVE_RAZON_SUBREGISTRO:
                pve_otro(p_raz, e.get("PVE_SC_DET"), mes)
        if es_v(e.get("DECAN_OCURRIO")):
            decan += 1
        if es_v(e.get("DECAN_RECANUL")):
            recanul += 1
        if es_v(e.get("TOT_CAMBIO")):
            cambios_tot += 1

        if es_v(e.get("KTM_REALIZADA")):
            ktm_r += 1
            nivel = e.get("KTM_NIVEL_KTR")
            _tally(ktm_niveles, "Nivel " + js.texto(nivel) if js.verdad(nivel) else "")
            t = flotante(e.get("KTM_TIEMPO_MIN"))
            if t > 0:
                ktm_tiempo += t
                ktm_tiempo_n += 1
        elif es_v(e.get("KTM_SUSPENDIDA")):
            ktm_c += 1
            c_raz = _trim(e.get("KTM_CONTRA_RAZON"))
            c_man = _trim(e.get("KTM_CONTRA_MANUAL"))
            c_cat = _trim(e.get("KTM_CONTRA_CAT"))
            c_etq = ktm_motivo(e)
            _tally(ktm_motivos_no, c_etq)
            _tally(ktm_motivos_contra, c_etq)
            if c_etq == "Contraindicada":
                sin_motivo("contra", mes)
            elif c_cat == "Otra" or (not c_raz and c_man):
                otro("contra", c_etq, c_man, mes)
        elif es_v(e.get("KTM_NO_REALIZADA")):
            ktm_n += 1
            n_raz = ktm_motivo(e)
            _tally(ktm_motivos_no, n_raz)
            _tally(ktm_motivos_no_real, n_raz)
            if n_raz == "Sin motivo registrado":
                sin_motivo("noReal", mes)
            elif n_raz in KTM_RAZON_SUBREGISTRO:
                otro("noReal", n_raz, e.get("KTM_NO_COMENTARIO"), mes)
        kt = js.entero(e.get("RESP_KTR_CANT"))
        if kt is not None and kt > 0:
            ktr_ses += kt
        if es_v(e.get("KTM_IMT")):
            imt_ses += 1
        if js.verdad(e.get("PROC_JSON")):
            _tally_procs(procs, e["PROC_JSON"])
        n_r = _trim(e.get("CAT_RESP_NIVEL"))
        cr = _entero_o(e.get("CAT_RESP_PJE"), 0)
        if n_r:
            _tally(cat_resp, n_r)
        elif cr:
            _tally(cat_resp, cat_nivel(cr, 5))
        n_m = _trim(e.get("CAT_MOTOR_NIVEL"))
        cm = _entero_o(e.get("CAT_MOTOR_PJE"), 0)
        if n_m:
            _tally(cat_motor, n_m)
        elif cm:
            _tally(cat_motor, cat_nivel(cm, 4))

    # DAUCI actual: foto de hoy (camas ocupadas, MRC-SS más reciente de su episodio).
    c_dauci = flotante(config.valor("CORTE_MRC_DAUCI", "48"))
    c_dauci = c_dauci if js.verdad(c_dauci) else 48
    c_sev = flotante(config.valor("CORTE_MRC_SEVERA", "36"))
    c_sev = c_sev if js.verdad(c_sev) else 36
    activos = {}
    for c in _leer("CAMAS_ESTADO", ("OCUPADA", "PATIENT_ID")):
        if es_v(c.get("OCUPADA")) and js.verdad(c.get("PATIENT_ID")):
            activos[js.texto(c["PATIENT_ID"])] = True
    mrc_act: dict = {}
    for e in all_evos:
        pid = js.texto(js.o(e.get("PATIENT_ID"), ""))
        if pid not in activos:
            continue
        m = flotante(e.get("EVAL_T_MRC"))
        if math.isnan(m) or m <= 0:
            continue
        kk = js.texto(js.o(e.get("TURNO_KEY"), stat_iso(e.get("FECHA")) + "-" + js.texto(e.get("TURNO", ""))))
        if pid not in mrc_act or js.menor(mrc_act[pid]["key"], kk):
            mrc_act[pid] = {"val": m, "key": kk}
    mrc_eval = mrc_dauci = mrc_sev = 0
    for pid in mrc_act:
        mrc_eval += 1
        val = mrc_act[pid]["val"]
        if val < c_dauci:
            mrc_dauci += 1
        if val < c_sev:
            mrc_sev += 1
    ingresados_n = len(activos)

    rem: dict = {}
    for pid in pacientes:
        _tally(rem, js.o(pacientes[pid]["rem"], "Sin grupo"))

    reintubs = sum(1 for r in _leer("REINTUBACIONES", ("FECHA",)) if en_rango(stat_iso(r.get("FECHA"))))

    arch = [a for a in _leer("ARCHIVO_PACIENTES", ("FECHA_EGRESO", "DESTINO_EGRESO", "MOTIVO_EGRESO", "DIAS_TOTAL",
                                                   "DAUCI", "MRC_INTERP", "FSS_INTERP", "MRC_SS_EGRESO",
                                                   "FSS_EGRESO", "CPAX_EGRESO"))
            if en_rango(stat_iso(a.get("FECHA_EGRESO")))]
    destinos, motivos_egr, mrc_interp, fss_interp = {}, {}, {}, {}
    dias_tot, dias_n, dauci = 0.0, 0, 0
    mrc_sum = fss_sum = cpax_sum = 0.0
    mrc_n = fss_n = cpax_n = 0
    for a in arch:
        _tally(destinos, js.o(a.get("DESTINO_EGRESO"), "Sin destino"))
        _tally(motivos_egr, js.o(a.get("MOTIVO_EGRESO"), "Sin motivo"))
        d = flotante(a.get("DIAS_TOTAL"))
        if d > 0:
            dias_tot += d
            dias_n += 1
        if es_v(a.get("DAUCI")):
            dauci += 1
        if js.verdad(a.get("MRC_INTERP")):
            _tally(mrc_interp, a["MRC_INTERP"])
        if js.verdad(a.get("FSS_INTERP")):
            _tally(fss_interp, a["FSS_INTERP"])
        m = flotante(a.get("MRC_SS_EGRESO"))
        if m > 0:
            mrc_sum += m
            mrc_n += 1
        fs = flotante(a.get("FSS_EGRESO"))
        if fs > 0:
            fss_sum += fs
            fss_n += 1
        cp = flotante(a.get("CPAX_EGRESO"))
        if cp > 0:
            cpax_sum += cp
            cpax_n += 1

    ktm_total = ktm_r + ktm_c + ktm_n
    pve_lista = _cerrar_otros(pve_otros, "detalle")
    ktm_lista = _cerrar_otros(ktm_otros, "fundamento")
    return ok({
        "desde": desde, "hasta": hasta,
        "evos": {"total": len(evos), "dia": dia, "noche": noche},
        "pacientes": {
            "atendidos": len(pacientes), "ingresos": ingresos, "egresos": len(arch),
            "ventilados": sum(1 for p in pacientes.values() if p["vm"]),
        },
        "vm": {"turnosVM": turnos_vm, "diasPacienteVM": len(vm_dias)},
        "eventos": {
            "intubaciones": intub, "extubaciones": ext, "extubProgramadas": ext_prog, "autoextubaciones": autoext,
            "reintubaciones": reintubs, "tasaReintubPct": _r1(reintubs / ext * 100) if ext > 0 else 0,
            "pveRealizadas": pve_si, "pveSuperadas": pve_sup, "pveSupSinExt": pve_sup_sin_ext,
            "pveFrustras": pve_frus,
            "pveExitoPct": _r1(pve_sup / (pve_sup + pve_frus) * 100) if (pve_sup + pve_frus) > 0 else 0,
            "decanulaciones": decan, "recanulaciones": recanul, "cambiosTOT": cambios_tot,
        },
        "pve": {
            "noRealizadas": pve_no,
            "motivosNo": pve_motivos_no,
            "otros": pve_lista,
            "sinDetalle": sum(0 if f["detalle"] else f["n"] for f in pve_lista),
            "sinMotivo": pve_sin_motivo,
        },
        "ktm": {
            "realizada": ktm_r, "contraindicada": ktm_c, "noRealizada": ktm_n,
            "realizadaPct": _r1(ktm_r / ktm_total * 100) if ktm_total > 0 else 0,
            "niveles": ktm_niveles, "motivosNo": ktm_motivos_no,
            "motivosContra": ktm_motivos_contra, "motivosNoReal": ktm_motivos_no_real,
            "otros": ktm_lista,
            "sinFundamento": sum(0 if f["fundamento"] else f["n"] for f in ktm_lista),
            "sinMotivo": ktm_sin_motivo,
            "tiempoPromMin": _r1(ktm_tiempo / ktm_tiempo_n) if ktm_tiempo_n > 0 else 0,
            "ktrSesiones": ktr_ses, "imtSesiones": imt_ses,
        },
        "procs": procs, "rem": rem, "catResp": cat_resp, "catMotor": cat_motor,
        "dauciActual": {
            "ingresados": ingresados_n, "evaluados": mrc_eval, "dauci": mrc_dauci, "severa": mrc_sev,
            "dauciPct": _r1(mrc_dauci / mrc_eval * 100) if mrc_eval > 0 else 0,
            "corte": _nulo(c_dauci), "corteSev": _nulo(c_sev),
        },
        "egresos": {
            "total": len(arch), "destinos": destinos, "motivos": motivos_egr,
            "diasEstadiaProm": _r1(dias_tot / dias_n) if dias_n > 0 else 0,
            "dauci": dauci, "dauciPct": _r1(dauci / len(arch) * 100) if arch else 0,
            "mrcProm": _r1(mrc_sum / mrc_n) if mrc_n > 0 else 0, "fssProm": _r1(fss_sum / fss_n) if fss_n > 0 else 0,
            "cpaxProm": _r1(cpax_sum / cpax_n) if cpax_n > 0 else 0,
            "mrcInterp": mrc_interp, "fssInterp": fss_interp,
        },
    })


def _tally_procs(procs: dict, texto_json) -> None:
    """`try { (JSON.parse(e.PROC_JSON) || []).forEach(p => tally(procs, p)); } catch (x) {}`."""
    try:
        lista = js.parse(js.texto(texto_json))
    except (ValueError, RecursionError):
        return
    if not js.verdad(lista):
        return
    if not isinstance(lista, list):   # un objeto, texto o número no tiene forEach: TypeError atrapado
        return
    for p in lista:
        _tally(procs, p)


# ---------------------------------------------------------------------------
# GET_PIVOT
# ---------------------------------------------------------------------------

def _fase(fase_json) -> object:
    """`(JSON.parse(e.FASE_JSON || '[]') || [])[0] || ''` (si el JSON no se puede leer, '')."""
    try:
        v = js.parse(js.texto(js.o(fase_json, "[]")))
    except (ValueError, RecursionError):
        return ""
    if not js.verdad(v):
        v = []
    if isinstance(v, (list, str)):
        x = v[0] if len(v) else None
    elif isinstance(v, dict):
        x = v.get("0")
    else:
        x = None
    return js.o(x, "")


def datos_pivot(desde, hasta, entregados: "list | None" = None) -> dict:
    """datosPivot: una fila por turno, SOLO la lista blanca (jamás nombre, RUT, código ni PATIENT_ID), ordenadas por
    TURNO_KEY y cortadas en PIVOT_TOPE. `entregados` recibe el PATIENT_ID de cada fila entregada (registro de
    accesos); no viaja en la respuesta."""
    d0 = js.texto(js.o(desde, ""))[:10]
    d1 = js.texto(js.o(hasta, ""))[:10]

    def en_rango(e) -> bool:
        f = stat_iso(e.get("FECHA"))
        return bool(f) and (not d0 or not js.menor(f, d0)) and (not d1 or not js.menor(d1, f))

    todas = [e for e in _leer_evos(CAMPOS_PIVOT) if en_rango(e)]
    # El turno se repite en muchas filas: su clave se calcula una vez. Solo dura esta llamada (no es una caché del proceso).
    turnos = [js.texto(e.get("TURNO_KEY")) for e in todas]
    claves = {t: _clave_locale(t) for t in set(turnos)}
    todas = [e for _, e in sorted(zip(turnos, todas), key=lambda par: claves[par[0]])]
    filas = []
    for e in todas[:PIVOT_TOPE]:
        f = stat_iso(e.get("FECHA"))
        ims = e.get("EVAL_IMS")
        fila = {
            "FECHA": f, "MES": f[:7], "TURNO": js.texto(js.o(e.get("TURNO"), "")),
            "CAMA": js.texto(js.o(e.get("ID_CAMA"), "")),
            "SEXO": js.texto(js.o(e.get("PAC_SEXO"), "")), "EDAD": js.o(e.get("PAC_EDAD"), ""),
            "DIAG_REM": js.texto(js.o(e.get("PAC_DIAG_REM"), "")),
            "FASE": _fase(e.get("FASE_JSON")), "VIA_AEREA": js.texto(js.o(e.get("VENT_VIA_AEREA"), "")),
            "SOPORTE": js.texto(js.o(e.get("VENT_SOPORTE"), "")),
            "MODO": js.texto(js.o(e.get("VENT_MODO"), "")), "DIA_ESTADIA": js.o(e.get("DIA_ESTADIA"), ""),
            "KTR": _entero_o(e.get("RESP_KTR_CANT"), 0),
            "KTM": "Sí" if _es_t(e.get("KTM_REALIZADA")) else ("Suspendida" if _es_t(e.get("KTM_SUSPENDIDA")) else "No"),
            "KTM_MOTIVO": ktm_motivo(e),
            "NIVEL_KTM": js.texto(js.o(e.get("KTM_NIVEL_KTR"), "")), "IMT": "Sí" if _es_t(e.get("KTM_IMT")) else "No",
            "EMS": "Sí" if _es_t(e.get("KTM_EMS")) else "No",
            "IMS": js.texto(ims) if ims != "" and ims is not None else "",
            "PVE": js.texto(js.o(e.get("PVE_VAL"), "")), "PVE_RESULTADO": js.texto(js.o(e.get("PVE_RESULTADO"), "")),
            "PVE_MOTIVO": pve_motivo(e), "PVE_DETALLE": js.texto(js.o(e.get("PVE_SC_DET"), "")),
            "EXTUBACION": js.texto(js.o(e.get("EXT_TIPO"), "sí")) if _es_t(e.get("EXT_OCURRIO")) else "",
            "CUFF": js.texto(js.o(e.get("VENT_CUFF_EST"), "")),
            "FIO2": js.o(e.get("VENT_FIO2"), ""), "PEEP": js.o(e.get("VENT_PEEP"), ""),
            "PAFI": js.o(e.get("VENT_PAFI"), ""),
            "MRC": js.o(e.get("EVAL_T_MRC"), ""), "CPAX": js.o(e.get("CPAX_TOTAL"), ""),
        }
        filas.append(fila)
        if entregados is not None:
            pid = js.texto(js.o(e.get("PATIENT_ID"), ""))
            entregados.append(pid or f"sin-pid:pivot:{fila['CAMA'] or '?'}")
    return ok({"filas": filas, "total": len(todas), "truncado": len(todas) > PIVOT_TOPE})


# ---------------------------------------------------------------------------
# GET_INDICADORES
# ---------------------------------------------------------------------------

def _horas_entre(f1, h1, f2, h2) -> float:
    """horasEntre de calcularIndicadores: horas reales si las dos traen hora; si no, días × 24."""
    dif = ms_fecha(f2) - ms_fecha(f1)
    dias = math.nan if math.isnan(dif) else redondear(dif / 864e5)

    def minutos(h):
        if not _HORA_JS.match(h):
            return None
        return js.entero(h) * 60 + js.entero(h.split(":")[1])

    m1, m2 = minutos(h1), minutos(h2)
    if m1 is not None and m2 is not None:
        return dias * 24 + (m2 - m1) / 60
    return dias * 24


def _mediana(lista: list):
    n = len(lista)
    if not n:
        return None
    return lista[(n - 1) // 2] if n % 2 else (lista[n // 2 - 1] + lista[n // 2]) / 2


def calcular_indicadores(desde, hasta, entregados: "list | None" = None) -> dict:
    """calcularIndicadores: tablero de indicadores centinela con numerador y denominador (al día con 0b22283, 7.31).

    Desde 7.28/7.29 (Diego, 10-dic-2026): fracaso a 24 h (`fracaso24`, el oficial del celular) y a 48 h (`fracaso48`;
    `fracaso`/`fracasoPct` siguen siendo el de 48 h), `reintubaciones`, `fuente` y `paralelo` (cifras de la evolución y
    del celular, avisos y diferencias por paciente y día). Con `fuente` CELULAR las cifras de arriba salen del celular
    (`indicadores_celular`). Las diferencias traen nombre (nunca RUT): su PATIENT_ID va a `entregados`."""
    desde = js.texto(js.o(desde, ""))[:10]
    hasta = js.texto(js.o(hasta, ""))[:10]
    if not _ISO_FECHA.match(desde) or not _ISO_FECHA.match(hasta) or js.menor(hasta, desde):
        return err("Rango de fechas inválido.", VALIDACION)

    def en_r(f) -> bool:
        s = stat_iso(f)
        return not js.menor(s, desde) and not js.menor(hasta, s)

    # Lo mismo por paciente y día, para la lista de diferencias con el celular (no cambia ninguna cifra).
    ek_: dict = {}

    def ek(cas, pid, fecha):
        k = js.texto(pid) + "|" + stat_iso(fecha)
        x = ek_.setdefault(cas, {}).setdefault(k, {"n": 0, "pid": js.texto(pid), "fecha": stat_iso(fecha)})
        x["n"] += 1

    todas_evos = _leer_evos(CAMPOS_INDICADORES)
    evos_r = [e for e in todas_evos if en_r(e.get("FECHA"))]
    archivo = _leer("ARCHIVO_PACIENTES", ("RUT", "FECHA_EGRESO", "MOTIVO_EGRESO"))
    camas = _leer("CAMAS_ESTADO", ("OCUPADA", "RUT"))
    es_v = config.es_verdadero

    def es_dia_vm(e) -> bool:
        return js.texto(e.get("VENT_SOPORTE")) == "VM" or js.texto(e.get("VENT_SOPORTE_FINAL")) == "VM"

    pac_dias, vm_dias = {}, {}
    for e in evos_r:
        k = js.texto(e.get("PATIENT_ID")) + "|" + stat_iso(e.get("FECHA"))
        pac_dias[k] = True
        if es_dia_vm(e):
            vm_dias[k] = True
    n_pac_dias, n_vm_dias = len(pac_dias), len(vm_dias)
    dif = ms_fecha(hasta) - ms_fecha(desde)
    dias_rango = math.nan if math.isnan(dif) else redondear(dif / 864e5) + 1

    programadas = ("protocolo", "sin_protocolo")
    fuera = ("sin_protocolo",)
    no_es_extubacion = ("sin_condiciones",)
    accidentales = ("autoextubacion", "accidental")
    ext_prog = []
    n_fuera = n_autoext = 0
    motivos_fuera: dict = {}
    for e in evos_r:
        if not es_v(e.get("EXT_OCURRIO")):
            continue
        tipo = js.texto(js.o(e.get("EXT_TIPO"), ""))
        es_noche = bool(_NOCHE.search(js.texto(js.o(e.get("TURNO_KEY"), ""))))
        if tipo in no_es_extubacion:
            continue
        if tipo in accidentales:
            n_autoext += 1
            ek("autoextubaciones", e.get("PATIENT_ID"), e.get("FECHA"))
            continue
        if tipo not in programadas:
            continue
        ext_prog.append({"pid": js.texto(e.get("PATIENT_ID")), "fecha": stat_iso(e.get("FECHA")),
                         "hora": js.texto(js.o(e.get("EXT_HORA"), ""))})
        ek("extubaciones", e.get("PATIENT_ID"), e.get("FECHA"))
        if tipo in fuera:
            n_fuera += 1
            ek("fueraProtocolo", e.get("PATIENT_ID"), e.get("FECHA"))
            mot = _trim(e.get("EXT_MOTIVO")) or "Sin motivo registrado"
            m = motivos_fuera.setdefault(mot, {"total": 0, "noche": 0})
            m["total"] += 1
            if es_noche:
                m["noche"] += 1

    reintubs = _leer("REINTUBACIONES", ("PATIENT_ID", "FECHA", "HORA_REINTUBACION"))
    reintub_por_pid: dict = {}
    for r in reintubs:
        pid = js.texto(js.o(r.get("PATIENT_ID"), ""))
        reintub_por_pid.setdefault(pid, []).append({"fecha": stat_iso(r.get("FECHA")),
                                                    "hora": js.texto(js.o(r.get("HORA_REINTUBACION"), ""))})

    n_precoz = n_tardio = 0
    por_mes: dict = {}
    for x in ext_prog:
        mes = por_mes.setdefault(x["fecha"][:7], {"ext": 0, "fra": 0})
        mes["ext"] += 1
        mejor = None
        for r in reintub_por_pid.get(x["pid"], []):
            if js.menor(r["fecha"], x["fecha"]):
                continue
            h = _horas_entre(x["fecha"], x["hora"], r["fecha"], r["hora"])
            if h >= 0 and h <= 48 and (mejor is None or h < mejor):
                mejor = h
        if mejor is None:
            continue
        mes["fra"] += 1
        ek("fracaso", x["pid"], x["fecha"])
        if mejor < 24:
            n_precoz += 1
            ek("fracaso24", x["pid"], x["fecha"])
        else:
            n_tardio += 1
    n_fracaso = n_precoz + n_tardio

    n_pve = sum(1 for e in evos_r if js.texto(e.get("PVE_VAL")) == "si")
    for e in evos_r:
        if js.texto(e.get("PVE_VAL")) == "si":
            ek("pve", e.get("PATIENT_ID"), e.get("FECHA"))
    reintubs_r = [r for r in reintubs if en_r(r.get("FECHA"))]
    for r in reintubs_r:
        ek("reintubaciones", r.get("PATIENT_ID"), r.get("FECHA"))

    vm_dias_episodio: dict = {}
    for e in todas_evos:
        if not es_dia_vm(e):
            continue
        vm_dias_episodio.setdefault(js.texto(e.get("PATIENT_ID")), {})[stat_iso(e.get("FECHA"))] = True
    dias_vm_pre_tqt = []
    for e in evos_r:
        if not es_v(e.get("TQT_OCURRIO")):
            continue
        ek("tqt", e.get("PATIENT_ID"), e.get("FECHA"))
        f = stat_iso(e.get("FECHA"))
        dias_vm_pre_tqt.append(sum(1 for d in vm_dias_episodio.get(js.texto(e.get("PATIENT_ID")), {})
                                   if not js.menor(f, d)))
    dias_vm_pre_tqt.sort()
    mediana_tqt = _mediana(dias_vm_pre_tqt)

    pids_vm = {}
    for k in vm_dias:
        pids_vm[k.split("|")[0]] = True
    n_ventilados = len(pids_vm)
    n_vm_prolongada = sum(1 for pid in pids_vm if len(vm_dias_episodio.get(pid, {})) > 7)

    atenciones = 0
    for e in evos_r:
        atenciones += max(0, _entero_o(e.get("RESP_KTR_CANT"), 0))
        if es_v(e.get("KTM_REALIZADA")):
            atenciones += min(9, max(1, _entero_o(e.get("KTM_CANT"), 1)))

    desvinc_n = desvinc_recon = 0
    desvinc_horas = 0.0
    desvinc_pacs, desvinc_dur = {}, []
    for e in evos_r:
        if not es_v(e.get("DESVINC_OCURRIO")):
            continue
        desvinc_n += 1
        desvinc_pacs[js.texto(e.get("PATIENT_ID"))] = True
        if es_v(e.get("DESVINC_RECONEXION")):
            desvinc_recon += 1
        h = flotante(js.texto(js.o(e.get("DESVINC_HORAS"), "")).replace(",", ".", 1))
        if not math.isnan(h) and h > 0:
            desvinc_horas += h
            desvinc_dur.append(h)
    desvinc_dur.sort()
    n = len(desvinc_dur)
    if not n:
        desvinc_mediana = None
    elif n % 2:
        desvinc_mediana = desvinc_dur[(n - 1) // 2]
    else:
        desvinc_mediana = redondear(((desvinc_dur[n // 2 - 1] + desvinc_dur[n // 2]) / 2) * 10) / 10

    vfon_turnos = vfon_min = 0
    for e in evos_r:
        if not es_v(e.get("VFON_USADA")):
            continue
        vfon_turnos += 1
        vfon_min += max(0, _entero_o(e.get("VFON_MIN"), 0))

    cuff_turnos = cuff_verif = cuff_ajuste = 0
    for e in evos_r:
        va = js.texto(js.o(e.get("VENT_VIA_AEREA"), ""))
        if va not in ("TOT", "TQT"):
            continue
        est = js.texto(js.o(e.get("VENT_CUFF_EST"), ""))
        if est == "desinflado":
            continue
        cuff_turnos += 1
        if est in ("rango", "ajuste"):
            cuff_verif += 1
        if est == "ajuste":
            cuff_ajuste += 1

    # Reingresos por RUT (histórico completo). Los RUT se leen descifrados solo para contar: no salen.
    episodios_por_rut: dict = {}
    for a in archivo:
        r = rut_normal(a.get("RUT"))
        if r:
            episodios_por_rut[r] = episodios_por_rut.get(r, 0) + 1
    for c in camas:
        if es_v(c.get("OCUPADA")):
            r = rut_normal(c.get("RUT"))
            if r:
                episodios_por_rut[r] = episodios_por_rut.get(r, 0) + 1
    n_reingresos = sum(1 for v in episodios_por_rut.values() if v > 1)

    egresos_r = [a for a in archivo if en_r(a.get("FECHA_EGRESO"))]
    n_fallecidos = sum(1 for a in egresos_r if _FALLEC.search(js.texto(js.o(a.get("MOTIVO_EGRESO"), ""))))

    tendencia = []
    for h in _leer("INDICADORES_HISTORICO", ("MES", "FUENTE", "EXTUBACIONES", "REINTUB_48H")):
        ext = _entero_o(h.get("EXTUBACIONES"), 0)
        tendencia.append({"mes": js.texto(js.o(h.get("MES"), "")), "fuente": js.texto(js.o(h.get("FUENTE"), "planilla")),
                          "fracasoPct": _nulo(redondear(1000 * _entero_o(h.get("REINTUB_48H"), 0) / ext) / 10)
                          if ext else None})
    for m in sorted(por_mes, key=lambda t: t.encode("utf-16-be", "surrogatepass")):
        tendencia.append({"mes": m, "fuente": "rce",
                          "fracasoPct": _nulo(redondear(1000 * por_mes[m]["fra"] / por_mes[m]["ext"]) / 10)
                          if por_mes[m]["ext"] else None})
    tendencia.sort(key=lambda t: _clave_locale(t["mes"]))

    n_ext = len(ext_prog)
    n_egr = len(egresos_r)

    def pct(num, den, escala=1000, div=10):
        return _nulo(redondear(escala * num / den) / div) if den else None

    # El celular en paralelo (o como fuente): svc_indicadores_celular.gs.
    fuente = rem.fuente_rango(desde, hasta)
    cel = None if fuente == "EVOLUCION" else indicadores_celular.desde_celular(desde, hasta)
    evo = {
        "pacienteDias": n_pac_dias, "diasVM": n_vm_dias,
        "extubaciones": n_ext, "fracaso": n_fracaso, "fracasoPrecoz": n_precoz, "fracasoTardio": n_tardio,
        "fracasoPct": pct(n_fracaso, n_ext),
        # Diego (10-dic-2026): «deja ambos a las 24 y 48 horas». ≤24 h es el oficial del celular; ≤48 h el de siempre.
        "fracaso24": n_precoz, "fracaso24Pct": pct(n_precoz, n_ext),
        "fracaso48": n_fracaso, "fracaso48Pct": pct(n_fracaso, n_ext),
        "autoextubaciones": n_autoext,
        "autoextPor100VM": pct(n_autoext, n_vm_dias, 100 * 100, 100),
        "fueraProtocolo": n_fuera,
        "fueraPct": pct(n_fuera, n_ext),
        "motivosFuera": motivos_fuera,
        "pve": n_pve, "pvePor100PacDia": pct(n_pve, n_pac_dias, 100 * 100, 100),
        "tqt": len(dias_vm_pre_tqt), "reintubaciones": len(reintubs_r),
    }
    of = cel["cifras"] if fuente == "CELULAR" else evo
    paralelo = None
    if cel is not None:
        nombres = cel["nombres"]
        paralelo = {"evolucion": evo, "celular": cel["cifras"], "avisos": cel["avisos"],
                    "diferencias": rem.diferencias(
                        ek_, cel["K"], lambda pid: js.texto(js.o(nombres.get(js.texto(pid)), "(sin nombre)")),
                        indicadores_celular.TOPE_DIFERENCIAS, entregados if entregados is not None else [],
                        casillas=indicadores_celular.CASILLAS, con_turno=False)}

    # Object.assign({…}, OF): primero lo que no depende de la fuente y al final las cifras de la fuente oficial.
    return ok({
        "desde": desde, "hasta": hasta, "diasRango": _nulo(dias_rango),
        "medianaVMpreTQT": _nulo(mediana_tqt),
        "ventilados": n_ventilados, "vmProlongada": n_vm_prolongada,
        "vmProlongadaPct": pct(n_vm_prolongada, n_ventilados),
        "atenciones": atenciones,
        "desvinculaciones": desvinc_n, "desvincPacientes": len(desvinc_pacs),
        "desvincReconexiones": desvinc_recon,
        "desvincHorasTotal": _nulo(redondear(desvinc_horas * 10) / 10), "desvincMedianaHoras": _nulo(desvinc_mediana),
        "vfonTurnos": vfon_turnos, "vfonMinutos": vfon_min,
        "cuffTurnos": cuff_turnos, "cuffVerificados": cuff_verif, "cuffAjustes": cuff_ajuste,
        "cuffAdherenciaPct": pct(cuff_verif, cuff_turnos, 100, 1),
        "atencionesPorPacDia": pct(atenciones, n_pac_dias, 100, 100),
        "ocupacionProm": (_nulo(redondear(10 * n_pac_dias / dias_rango) / 10)
                          if js.verdad(dias_rango) else None),
        "personasConRut": len(episodios_por_rut), "reingresos": n_reingresos,
        "egresos": n_egr, "fallecidos": n_fallecidos,
        "mortalidadPct": pct(n_fallecidos, n_egr),
        "tendencia": tendencia,
        "fuente": fuente,
        "paralelo": paralelo,
        **of,
    })
