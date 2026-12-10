"""REM 28 mensual de Kinesiología UCI: porte de `generarREM` (v2/svc_rem.gs, commit de Diego 499358a).

Cuenta EVOLUCIONES + EVOLUCIONES_ARCHIVO + ARCHIVO_PACIENTES + CAMAS_ESTADO + REINTUBACIONES del mes con las reglas
acordadas con la coordinación (ver el encabezado de svc_rem.gs) y deja la fila del mes en ESTADISTICAS_REM (upsert por
MES: generar dos veces el mismo mes reescribe la misma fila, como Diego).

Diferencias deliberadas (servidor/LEEME.md, «Familia 2i, parte 2»):
- La hoja visual `REM_28` (copia del formulario oficial con formato de Sheets, svc_rem_plantilla.gs) no se escribe:
  aquí no hay planilla. Sus cifras vuelven en `data.rem28` (por sección) y `celdas_rem28` las ubica en las mismas
  filas y columnas de la plantilla; la prueba las compara con lo que escribió el código de Diego en el oráculo.
  `data.hoja` vale "" y la última línea de `textoREM` dice que la hoja no se genera, en vez de «✅ Hoja «REM_28»
  actualizada…».
- El cálculo corre fuera del candado y solo el upsert de ESTADISTICAS_REM (con anio/mes validados de nuevo) va bajo
  `con_candado` (Diego no lo tomaba). `mes` tiene que ser 1..12 (Diego aceptaba 0, 13…99 y escribía una fila
  «2026-13») y `anio` 2020..2100 (Diego aceptaba 0000..9999).
- `GENERADO_POR` es el correo de la sesión.

Los `Object.keys` de Diego se recorren en el orden de JS (`js.claves`) y las comparaciones de texto son las de JS
(`js.menor`); `localeCompare` sobre fechas ISO y TURNO_KEY se porta como orden de texto (iguales para esos formatos).
La conciliación (`detalle`) trae el nombre del paciente (nunca el RUT), como Diego: la acción deja registro de acceso.

`_statISO` (svc_stats.gs) es `camas.stat_iso`. Nada de svc_stats.gs se duplica aquí."""
import re

from . import config, fechas, js, repo
from .camas import (INTERNO, VALIDACION, con_candado, err, leer_todos, numero_js, ok, redondear, registro_log, s,
                    stat_iso, v)

RANGOS = ("15-19", "20-24", "25-29", "30-34", "35-39", "40-44", "45-49", "50-54", "55-59", "60-64", "65-69",
          "70-74", "75-79", "80+")
DIAGS = ("ACV", "TEC", "LM", "ENM agudas", "ENM crónicas", "Otras neurológicas", "Sd. Post-UCI", "COVID-19",
         "Enfermedades respiratorias", "Enfermedades cardíacas", "Otras reumatológicas", "Traumatológicos",
         "Otros pre y post quirúrgicos", "Oncológicos", "Genitourinarias", "Quemados", "Otros")
EVAL_CAMPOS = ("EVAL_T_MRC", "EVAL_T_FSS", "CPAX_TOTAL", "EVAL_T_DINAMO", "EVAL_T_CUAD_D", "EVAL_T_CUAD_I",
               "EVAL_T_FED_D", "EVAL_T_FED_I", "EVAL_T_EXC_D", "EVAL_T_EXC_I", "EVAL_T_PIM", "EVAL_T_PEM",
               "EVAL_T_FEM", "EVAL_T_GROSOR", "EVAL_T_HECKMATT")
CODIGOS = ("601101", "601104", "601024", "601030", "102501", "1010922", "601171")
# `/[óo]bito|deceso|muerte|difunt|paro cardio|\bpcr\b|falleci/i` (\b de JS: solo letras y dígitos ASCII).
_EGRESO_DUDOSO = re.compile(r"[óo]bito|deceso|muerte|difunt|paro cardio|(?<![A-Za-z0-9_])pcr(?![A-Za-z0-9_])|falleci",
                            re.IGNORECASE)
_FALLEC = re.compile("fallec", re.IGNORECASE)
_ANIO = re.compile(r"^\d{4}$", re.ASCII)
_MES = re.compile(r"^\d{1,2}$", re.ASCII)
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")
TOPE_DETALLE = 300
ANIO_MIN, ANIO_MAX = 2020, 2100   # año del REM aceptado (decisión 2i-2; Diego: 0000..9999)

# _REM_POS de svc_rem_plantilla.gs: fila de la plantilla (numeración del formulario original) de cada casilla.
POS = {"totalIng": 27, "pti": 28, "egAlta": 57, "egFallece": 59, "b2Kine": 67, "b2Total": 74, "b3Kine": 79,
       "b3Total": 85, "b4Kine": 90, "b4Total": 94, "b6Fisio": 98, "b6Ejerc": 100, "b6Educ": 116, "b6Resp": 120,
       "b6Total": 123,
       "diag": {"ACV": 29, "TEC": 30, "LM": 31, "ENM agudas": 32, "ENM crónicas": 33, "Otras neurológicas": 35,
                "Sd. Post-UCI": 39, "COVID-19": 40, "Enfermedades respiratorias": 41, "Enfermedades cardíacas": 42,
                "Otras reumatológicas": 45, "Traumatológicos": 46, "Otros pre y post quirúrgicos": 47,
                "Oncológicos": 48, "Genitourinarias": 49, "Quemados": 51, "Otros": 55},
       "cod": {"601101": 129, "601104": 131, "601024": 165, "601030": 168, "102501": 174, "1010922": 177,
               "601171": 170}}


def rango(edad) -> str:
    """_remRango."""
    e = js.entero(edad)
    if e is None or not e >= 15:
        return ""
    if e >= 80:
        return "80+"
    for i in range(13):
        lo = 15 + i * 5
        if e <= lo + 4:
            return f"{lo}-{lo + 4}"
    return "80+"


def sexo(x) -> str:
    """_remSexo: M(asculino) → H(ombre), F(emenino) → M(ujer)."""
    c = js.recortar(s(x)).upper()[:1]
    return "H" if c == "M" else ("M" if c == "F" else "")


def _cero() -> dict:
    o = {"T": 0, "H": 0, "M": 0}
    for r in RANGOS:
        o[r + "H"] = 0
        o[r + "M"] = 0
    return o


def _sumar(o: dict, rg: str, sx: str, n: int = 1) -> None:
    o["T"] += n
    if sx:
        o[sx] += n
    if rg and sx:
        o[rg + sx] += n


class _Detalle:
    """_remDetalle: de qué está hecha cada casilla. Guarda además el PATIENT_ID de cada fila (no sale en la respuesta)
    para el registro de accesos."""

    def __init__(self):
        self.d = {}

    def add(self, casilla: str, fila: dict, pid) -> None:
        self.d.setdefault(casilla, []).append((fila, pid))

    def cerrar(self, tope: int, entregados: list) -> dict:
        out = {}
        for k in self.d:
            filas = sorted(self.d[k], key=lambda x: js.texto(x[0]["fecha"]).encode("utf-16-be", "surrogatepass"))
            visibles = filas[:tope]
            for fila, pid in visibles:
                if fila["nombre"] != "(sin nombre)":
                    entregados.append(js.texto(pid) if js.verdad(pid) else f"sin-pid:rem:{js.texto(fila['cama'])}")
            out[k] = {"n": len(filas), "filas": [f for f, _ in visibles], "recortada": len(filas) > tope}
        return out


def nombre_mes(anio: str, mm: str) -> str:
    """`new Date(anio, mm - 1, 1).toLocaleString('es-CL', {month: 'long', year: 'numeric'})`."""
    a = int(anio)
    if 0 <= a <= 99:   # new Date(y, …) con y de 0 a 99 es 1900 + y
        a += 1900
    total = a * 12 + int(mm) - 1
    return f"{_MESES[total % 12]} de {total // 12}"


def _calcular(anio: str, mm: str, prefijo: str) -> dict:
    def en_mes(f) -> bool:
        return stat_iso(f).startswith(prefijo)

    todas = leer_todos("EVOLUCIONES") + leer_todos("EVOLUCIONES_ARCHIVO")
    evo_mes = [e for e in todas if en_mes(e["FECHA"])]
    archivo = leer_todos("ARCHIVO_PACIENTES")
    camas = leer_todos("CAMAS_ESTADO")

    # Atributos por paciente (edad/sexo/diagnóstico REM): evolución → cama → archivo.
    pac = {}

    def attr(pid: str) -> dict:
        return pac.setdefault(pid, {"edad": "", "sexo": "", "diag": ""})

    for fila in archivo + camas:
        if js.verdad(v(fila, "PATIENT_ID")):
            p = attr(js.texto(fila["PATIENT_ID"]))
            p["edad"] = v(fila, "EDAD")
            p["sexo"] = sexo(v(fila, "SEXO"))
            p["diag"] = js.o(v(fila, "DIAG_REM"), p["diag"])
    for e in todas:
        p = attr(s(e["PATIENT_ID"]))
        if js.verdad(v(e, "PAC_EDAD")):
            p["edad"] = e["PAC_EDAD"]
        if js.verdad(v(e, "PAC_SEXO")):
            p["sexo"] = sexo(e["PAC_SEXO"])
        if js.verdad(v(e, "PAC_DIAG_REM")):
            p["diag"] = e["PAC_DIAG_REM"]

    def attrs(pid: str) -> tuple:
        p = pac.get(pid) or {}
        return rango(p.get("edad")), p.get("sexo") or ""

    # Fecha de ingreso real del episodio: ficha del archivo → cama.
    f_ingreso = {}
    for fila in archivo + camas:
        if js.verdad(v(fila, "PATIENT_ID")) and js.verdad(v(fila, "FECHA_INGRESO")):
            f_ingreso[js.texto(fila["PATIENT_ID"])] = fila["FECHA_INGRESO"]

    # Nombre por paciente, solo para la conciliación (nunca RUT).
    nombres = {}
    for fila in archivo + camas:
        if js.verdad(v(fila, "PATIENT_ID")) and js.verdad(v(fila, "NOMBRE")):
            nombres[js.texto(fila["PATIENT_ID"])] = fila["NOMBRE"]
    for e in todas:
        pid = v(e, "PATIENT_ID")
        if js.verdad(pid) and js.verdad(v(e, "PAC_NOMBRE")) and not js.verdad(nombres.get(js.texto(pid))):
            nombres[js.texto(pid)] = e["PAC_NOMBRE"]

    def nom(pid) -> str:
        return js.texto(js.o(nombres.get(js.texto(pid)), "(sin nombre)"))

    det = _Detalle()

    # ── Sección A: ingresos del mes (el episodio tiene que empezar dentro del mes; sin fecha conocida cuenta) ──
    ingresos, fuera = {}, {}
    for e in evo_mes:
        if not config.es_verdadero(e["ES_INGRESO"]) or not js.verdad(v(e, "PATIENT_ID")):
            continue
        pid = js.texto(e["PATIENT_ID"])
        f_ing = f_ingreso.get(pid)
        if js.verdad(f_ing) and not en_mes(f_ing):
            fuera[pid] = stat_iso(f_ing)
            continue
        ingresos[pid] = True
    for pid in js.claves(ingresos):
        con_fecha = js.verdad(f_ingreso.get(pid))
        det.add("ingresos", {"cama": "", "nombre": nom(pid), "fecha": stat_iso(f_ingreso.get(pid, "")),
                             "porque": "ingresó en el mes" if con_fecha
                             else "sin fecha de ingreso en ficha: se cuenta igual"}, pid)
    for pid in js.claves(fuera):
        det.add("ingresosExcluidos", {"cama": "", "nombre": nom(pid), "fecha": fuera[pid],
                                      "porque": "marcado como ingreso, pero su episodio empezó antes del mes"}, pid)
    n_ingresos = len(ingresos)

    ing_diag = {d: _cero() for d in DIAGS}
    ing_total = _cero()
    for pid in js.claves(ingresos):
        p = pac.get(pid) or {}
        dg = p.get("diag") if p.get("diag") in DIAGS and isinstance(p.get("diag"), str) else "Otros"
        rg, sx = attrs(pid)
        for o in (ing_diag[dg], ing_total):
            _sumar(o, rg, sx)

    # ── Sección A: egresos del mes (alta incluye traslados; fallecimiento = el motivo dice «fallec…») ──
    eg_alta, eg_fallece = _cero(), _cero()
    for a in archivo:
        if not en_mes(a["FECHA_EGRESO"]):
            continue
        motivo = s(a["MOTIVO_EGRESO"])
        fallece = bool(_FALLEC.search(motivo))
        _sumar(eg_fallece if fallece else eg_alta, rango(a["EDAD"]), sexo(a["SEXO"]))
        con_motivo = js.recortar(motivo) != ""
        dudoso = not fallece and (not con_motivo or bool(_EGRESO_DUDOSO.search(motivo)))
        det.add("egresosFallecimiento" if fallece else "egresosAlta", {
            "cama": s(v(a, "ID_CAMA")),   # ARCHIVO_PACIENTES no tiene ID_CAMA: en Apps Script sale ''
            "nombre": js.texto(js.o(v(a, "NOMBRE"), nom(v(a, "PATIENT_ID")))),
            "fecha": stat_iso(a["FECHA_EGRESO"]),
            "porque": "motivo: " + motivo if con_motivo else "sin motivo escrito",
            "revisar": ("el motivo no dice «fallec…», así que cuenta como ALTA" if con_motivo
                        else "sin motivo: cuenta como ALTA") if dudoso else ""}, v(a, "PATIENT_ID"))

    # ── B.2 eval inicial (= ingresos) y B.3 eval intermedia (1 por día evaluado, sin el día del ingreso) ──
    eval_ini = _cero()
    for pid in js.claves(ingresos):
        rg, sx = attrs(pid)
        _sumar(eval_ini, rg, sx)
    dia_ingreso = set()
    for e in todas:
        pid = js.texto(e["PATIENT_ID"])
        if config.es_verdadero(e["ES_INGRESO"]) and pid in ingresos:
            dia_ingreso.add(pid + "|" + stat_iso(e["FECHA"]))

    def cuales(e) -> list:
        return [c for c in EVAL_CAMPOS if js.recortar(js.texto(v(e, c))) != ""]

    def etiquetas(cs) -> str:
        return ", ".join(re.sub(r"^EVAL_T_", "", c).replace("CPAX_TOTAL", "CPAx", 1) for c in cs)

    eval_int, evaluados = _cero(), set()
    for e in evo_mes:
        pid, dia = s(e["PATIENT_ID"]), stat_iso(e["FECHA"])
        clave = pid + "|" + dia
        if clave in dia_ingreso or clave in evaluados:
            continue
        cs = cuales(e)
        if not cs:
            continue
        evaluados.add(clave)
        rg, sx = attrs(pid)
        _sumar(eval_int, rg, sx)
        det.add("evalIntermedia", {"cama": s(e["ID_CAMA"]), "nombre": nom(pid), "fecha": dia,
                                   "porque": "turno " + s(e["TURNO"]) + " · " + etiquetas(cs)}, pid)
    for e in evo_mes:
        pid, dia = s(e["PATIENT_ID"]), stat_iso(e["FECHA"])
        if pid + "|" + dia not in dia_ingreso or not cuales(e):
            continue
        det.add("evalIntermediaExcluida", {
            "cama": s(e["ID_CAMA"]), "nombre": nom(pid), "fecha": dia,
            "porque": "es el día del ingreso: su evaluación ya se contó en B.2 (inicial)",
            "revisar": "si en el papel la cuentas también como intermedia, aquí está la diferencia"}, pid)

    # ── B.4 sesiones (KTR cantidad + KTM cantidad) y B.6 procedimientos ──
    sesiones = _cero()
    sum_ktr = sum_ktm = t_imt = t_ems = t_edu = t_vm = t_ktm = t_ktmc = 0
    pac_imt = {}
    for e in evo_mes:
        pid = s(e["PATIENT_ID"])
        ktr = max(0, js.entero(v(e, "RESP_KTR_CANT")) or 0)
        ktm = min(9, max(1, js.entero(v(e, "KTM_CANT")) or 1)) if config.es_verdadero(e["KTM_REALIZADA"]) else 0
        if e["VENT_SOPORTE"] == "VM":
            t_vm += 1
        if config.es_verdadero(e["KTM_REALIZADA"]):
            t_ktm += 1
        if config.es_verdadero(e["KTM_SUSPENDIDA"]):
            t_ktmc += 1
        if config.es_verdadero(e["KTM_IMT"]):
            t_imt += 1
            pac_imt[pid] = True
        if config.es_verdadero(e["KTM_EMS"]):
            t_ems += 1
        if config.es_verdadero(e["EDU_REALIZADA"]):
            t_edu += 1
        sum_ktr += ktr
        sum_ktm += ktm
        if ktr + ktm > 0:
            rg, sx = attrs(pid)
            _sumar(sesiones, rg, sx, ktr + ktm)

    # ── Códigos: PTO (primera bipedestación del episodio, KTM nivel 4-5, dentro del mes) ──
    primera = {}
    for e in todas:
        nivel = js.entero(v(e, "KTM_NIVEL_KTR"))
        if not config.es_verdadero(e["KTM_REALIZADA"]) or nivel is None or not nivel >= 4:
            continue
        pid, f = s(e["PATIENT_ID"]), stat_iso(e["FECHA"])
        if not js.verdad(primera.get(pid)) or js.menor(f, primera[pid]):
            primera[pid] = f
    n_pto = sum(1 for pid in primera if primera[pid].startswith(prefijo))

    # ── Códigos: 601171 asistencias de vía aérea (intubaciones + reintubaciones + inicios de VNI + cánulas) ──
    n_intub = sum(1 for e in evo_mes if config.es_verdadero(e["INTUB_OCURRIO"]))
    reintub = [r for r in leer_todos("REINTUBACIONES") if en_mes(r["FECHA"])]
    n_canula = sum(1 for e in evo_mes if config.es_verdadero(e["TQT_CAMBIO"]))
    for e in evo_mes:
        pid = s(e["PATIENT_ID"])
        if config.es_verdadero(e["INTUB_OCURRIO"]):
            hora = v(e, "INTUB_HORA")
            det.add("asistenciasVA", {"cama": s(e["ID_CAMA"]), "nombre": nom(pid), "fecha": stat_iso(e["FECHA"]),
                                      "porque": "intubación" + (" " + js.texto(hora) if js.verdad(hora) else "")}, pid)
        if config.es_verdadero(e["TQT_CAMBIO"]):
            det.add("asistenciasVA", {"cama": s(e["ID_CAMA"]), "nombre": nom(pid), "fecha": stat_iso(e["FECHA"]),
                                      "porque": "cambio de cánula de TQT"}, pid)
    for r in reintub:
        hora = v(r, "HORA")
        det.add("asistenciasVA", {"cama": s(v(r, "ID_CAMA")), "nombre": nom(v(r, "PATIENT_ID")),
                                  "fecha": stat_iso(r["FECHA"]),
                                  "porque": "reintubación" + (" " + js.texto(hora) if js.verdad(hora) else "")},
                v(r, "PATIENT_ID"))
    # Inicios de VNI: turno en VNI cuyo turno previo del episodio no lo estaba ('VMNI' por registros viejos).
    por_pac = {}
    for e in todas:
        por_pac.setdefault(s(e["PATIENT_ID"]), []).append(e)
    n_vni = 0
    for pid in js.claves(por_pac):
        previo = ""
        for e in sorted(por_pac[pid], key=lambda x: js.texto(x["TURNO_KEY"]).encode("utf-16-be", "surrogatepass")):
            sop = s(e["VENT_SOPORTE"])
            if sop in ("VNI", "VMNI") and previo not in ("VNI", "VMNI") and en_mes(e["FECHA"]):
                n_vni += 1
                det.add("asistenciasVA", {"cama": s(e["ID_CAMA"]), "nombre": nom(pid),
                                          "fecha": stat_iso(e["FECHA"]), "porque": "inicio de VNI"}, pid)
            previo = sop
    n_asist = n_intub + len(reintub) + n_vni + n_canula

    # ── Fuera del REM, pedido en la misma conversación: extubaciones («sin condiciones» no cuenta) y PVE ──
    for e in evo_mes:
        pid, f, cama = s(e["PATIENT_ID"]), stat_iso(e["FECHA"]), s(e["ID_CAMA"])
        tipo = s(e["EXT_TIPO"])
        if config.es_verdadero(e["EXT_OCURRIO"]):
            hora = v(e, "EXT_HORA")
            det.add("extubaciones", {"cama": cama, "nombre": nom(pid), "fecha": f,
                                     "porque": (tipo or "sin tipo declarado")
                                     + (" · " + js.texto(hora) if js.verdad(hora) else "")}, pid)
        elif tipo == "sin_condiciones":
            det.add("extubacionesNoContadas", {"cama": cama, "nombre": nom(pid), "fecha": f,
                                               "porque": "marcada «sin condiciones»",
                                               "revisar": "por decisión clínica de jul-2026 NO cuenta como extubación"},
                    pid)
        if js.texto(e["PVE_VAL"]) == "si":
            res = v(e, "PVE_RESULTADO")
            det.add("pve", {"cama": cama, "nombre": nom(pid), "fecha": f,
                            "porque": "PVE realizada" + (" · " + js.texto(res) if js.verdad(res) else "")}, pid)

    b6 = {"fisioterapia": t_ems, "ejercicios": sum_ktm, "educacion": t_edu, "respiratoria": sum_ktr + t_imt,
          "total": t_ems + sum_ktm + t_edu + sum_ktr + t_imt}
    codigos = {c: {"actividades": n_ingresos, "beneficiarios": n_ingresos} for c in ("601101", "601104", "601024",
                                                                                     "601030")}
    codigos["102501"] = {"actividades": t_imt, "beneficiarios": len(pac_imt)}
    codigos["1010922"] = {"actividades": n_pto, "beneficiarios": n_pto}
    codigos["601171"] = {"actividades": n_asist, "beneficiarios": n_asist}
    diag_count = {d: ing_diag[d]["T"] for d in DIAGS if ing_diag[d]["T"]}
    return {
        "det": det, "n_ingresos": n_ingresos, "ing_total": ing_total, "eg_alta": eg_alta, "eg_fallece": eg_fallece,
        "eval_ini": eval_ini, "eval_int": eval_int, "sesiones": sesiones, "sum_ktr": sum_ktr, "sum_ktm": sum_ktm,
        "t_imt": t_imt, "t_ems": t_ems, "t_edu": t_edu, "n_pto": n_pto, "n_intub": n_intub,
        "n_reintub": len(reintub), "n_vni": n_vni, "n_canula": n_canula, "n_asist": n_asist, "dias_cama": len(evo_mes),
        "t_vm": t_vm, "t_ktm": t_ktm, "t_ktmc": t_ktmc, "diag_count": diag_count,
        "rem28": {"A": {"ingresos": ing_total, "pti": ing_total, "porDiagnostico": ing_diag, "egresosAlta": eg_alta,
                        "egresosFallecimiento": eg_fallece},
                  "B2": eval_ini, "B3": eval_int, "B4": sesiones, "B6": b6, "codigos": codigos},
    }


def _texto(c: dict, mes_largo: str) -> str:
    lineas = [
        "REM 28 · " + mes_largo.upper(),
        "════════════════════════════════════════",
        f"Ingresos (todos con PTI):        {c['n_ingresos']}  (H {c['ing_total']['H']} · M {c['ing_total']['M']})",
        f"Egresos por alta:                {c['eg_alta']['T']}   · fallecimiento: {c['eg_fallece']['T']}",
        f"B.2 Eval. inicial (kine):        {c['eval_ini']['T']}",
        f"B.3 Eval. intermedia (días):     {c['eval_int']['T']}",
        f"B.4 Sesiones (KTR+KTM):          {c['sesiones']['T']}  (KTR {c['sum_ktr']} + KTM {c['sum_ktm']})",
        f"B.6 Fisioterapia (EMS):          {c['t_ems']}",
        f"B.6 Ejercicios terapéuticos:     {c['sum_ktm']}",
        f"B.6 Educación usuario/cuidador:  {c['t_edu']}",
        f"B.6 Terapia respiratoria:        {c['sum_ktr'] + c['t_imt']}  (KTR {c['sum_ktr']} + IMT {c['t_imt']})",
        f"102501 Reeducación tos (IMT):    {c['t_imt']}",
        f"1010922 PTO (1ª bipedestación):  {c['n_pto']}",
        f"601171 Asistencias vía aérea:    {c['n_asist']}  ({c['n_intub']} IOT · {c['n_reintub']} reintub · "
        f"{c['n_vni']} VNI · {c['n_canula']} cánula)",
        "",
        # Diferencia deliberada: Diego escribe «✅ Hoja «REM_28» actualizada en la planilla…»; aquí no hay hoja.
        "ℹ️ La hoja «REM_28» (formato del formulario) no se genera en este servidor: el detalle por sexo, edad y "
        "diagnóstico va en los datos del informe.",
    ]
    return "\n".join(lineas)


def validar(anio, mes):
    """(anio, mm) si `anio`/`mes` sirven; si no, None. Año de 4 dígitos entre ANIO_MIN y ANIO_MAX (Diego aceptaba
    0000..9999) y mes 1..12 (Diego aceptaba 0 y 13..99)."""
    a = js.recortar(s(anio))
    m = js.recortar(s(mes))
    if not _ANIO.match(a) or not _MES.match(m) or not 1 <= int(m) <= 12 or not ANIO_MIN <= int(a) <= ANIO_MAX:
        return None
    return a, ("0" + m if len(m) == 1 else m)


def generar_rem(anio, mes, *, email: str, ahora, entregados: list) -> dict:
    """generarREM(anio, mes, ctx). `entregados` recibe los PATIENT_ID cuyos nombres salen en `detalle`.

    El cálculo (lectura de las 5 hojas y conteo) corre FUERA del candado de escrituras de la unidad, para que un REM
    lento no deje a un kine que guarda un turno esperando LOCK_TIMEOUT; el candado se toma solo para validar de nuevo
    y escribir la fila de ESTADISTICAS_REM. Un fallo del cálculo responde como uno de escritura (`generarREM: <tipo>`,
    INTERNO, sin escribir)."""
    am = validar(anio, mes)
    if am is None:
        return err("Indica año y mes válidos.", VALIDACION)
    a, mm = am
    prefijo = a + "-" + mm
    try:
        c = _calcular(a, mm, prefijo)
        texto_rem = _texto(c, nombre_mes(a, mm))
    except Exception as e:  # noqa: BLE001 — como con_candado: la función responde err(), no lanza
        registro_log.warning("generarREM: %s", type(e).__name__)
        return err(f"generarREM: {type(e).__name__}", INTERNO)

    def hacer():
        if validar(anio, mes) != am:   # las validaciones, también dentro del candado
            return err("Indica año y mes válidos.", VALIDACION)
        n = c["dias_cama"]
        repo.upsert("ESTADISTICAS_REM", "MES", {
            "MES": prefijo, "INGRESOS": c["n_ingresos"], "DIAS_CAMA": n, "TURNOS_VM": c["t_vm"],
            "TURNOS_KTM": c["t_ktm"], "TURNOS_KTMC": c["t_ktmc"], "SUM_KTR": c["sum_ktr"],
            "KTR_PROM": numero_js(redondear((c["sum_ktr"] / n) * 100) / 100) if n else 0,
            "DIAG_JSON": js.stringify(c["diag_count"]), "TEXTO_REM": texto_rem,
            "GENERADO_TS": fechas.ahora_ts(ahora), "GENERADO_POR": email or "",
        })
        return ok({
            "mesKey": prefijo, "textoREM": texto_rem, "hoja": "",
            "detalle": c["det"].cerrar(TOPE_DETALLE, entregados),
            "ingresos": c["n_ingresos"], "egresosAlta": c["eg_alta"]["T"], "egresosFallecimiento": c["eg_fallece"]["T"],
            "evalInicial": c["eval_ini"]["T"], "evalIntermedia": c["eval_int"]["T"], "sesiones": c["sesiones"]["T"],
            "sumKTR": c["sum_ktr"], "sumKTM": c["sum_ktm"], "turnosIMT": c["t_imt"], "turnosEMS": c["t_ems"],
            "turnosEdu": c["t_edu"], "pto": c["n_pto"], "asistenciasVA": c["n_asist"],
            "rem28": c["rem28"],
        })
    return con_candado("generarREM", hacer)


def celdas_rem28(rem28: dict) -> dict:
    """{(fila de la plantilla, columna 1-based): cifra}: dónde escribe generarREM cada número en la hoja REM_28
    (filaA, filaB, B.6 y filaCod de svc_rem.gs). Para comparar con el oráculo y, después, armar un XLSX."""
    out = {}

    def fila_a(fila, o):
        out[(fila, 4)], out[(fila, 5)], out[(fila, 6)] = o["T"], o["H"], o["M"]
        for i, r in enumerate(RANGOS):
            out[(fila, 7 + i * 2)] = o[r + "H"]
            out[(fila, 8 + i * 2)] = o[r + "M"]
        out[(fila, 36)] = o["T"]

    def fila_b(fila, o):
        out[(fila, 4)] = o["T"]
        for i, r in enumerate(RANGOS):
            out[(fila, 8 + i)] = o[r + "H"] + o[r + "M"]
        out[(fila, 25)] = o["T"]

    a = rem28["A"]
    fila_a(POS["totalIng"], a["ingresos"])
    fila_a(POS["pti"], a["pti"])
    for d, fila in POS["diag"].items():
        fila_a(fila, a["porDiagnostico"][d])
    fila_a(POS["egAlta"], a["egresosAlta"])
    fila_a(POS["egFallece"], a["egresosFallecimiento"])
    for clave, b in (("b2", "B2"), ("b3", "B3"), ("b4", "B4")):
        fila_b(POS[clave + "Kine"], rem28[b])
        fila_b(POS[clave + "Total"], rem28[b])
    b6 = rem28["B6"]
    for clave, k in (("b6Fisio", "fisioterapia"), ("b6Ejerc", "ejercicios"), ("b6Educ", "educacion"),
                     ("b6Resp", "respiratoria"), ("b6Total", "total")):
        out[(POS[clave], 4)] = b6[k]
    for cod, fila in POS["cod"].items():
        x = rem28["codigos"][cod]
        out[(fila, 5)], out[(fila, 6)], out[(fila, 7)], out[(fila, 10)] = (
            x["actividades"], x["beneficiarios"], x["beneficiarios"], x["actividades"])
    return out
