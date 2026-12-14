"""REM 28 mensual de Kinesiología UCI: porte de `generarREM` (v2/svc_rem.gs, commit de Diego 499358a; al día con
0b22283, versión 7.31: REM desde el celular de 7.27 y 7.30).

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

`_statISO` (svc_stats.gs) es `camas.stat_iso`. Nada de svc_stats.gs se duplica aquí.

REM desde el celular (Diego 7.27, 10-dic-2026; PRD_REM_DESDE_EL_CELULAR): CONFIG.FUENTE_REM = EVOLUCION | PARALELO |
CELULAR (nace PARALELO) y CONFIG.FUENTE_REM_DESDE = '2026-12' (los meses anteriores salen SIEMPRE de la evolución).
En PARALELO el REM oficial sigue saliendo de la evolución y la respuesta trae `paralelo` = {evolucion, celular,
avisos, diferencias} (fila por fila, con nombre y sin RUT: va al registro de accesos); en CELULAR lo oficial (cifras,
texto, ESTADISTICAS_REM y `rem28`) sale de KAPTUS_CONTROLES / KAPTUS_EVENTOS (`_desde_celular` = `_remDesdeCelular`).
Desde 7.30, B.3 desde el celular cuenta solo las escalas formales del celular. Los `localeCompare` de Diego se portan
con `pacientes._clave_locale`."""
import re

from . import config, fechas, js, repo
from .pacientes import _clave_locale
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


class _Claves:
    """_remClaves: «casilla → llave → cuántas», con paciente, cama, fecha y turno (gana el primero no vacío) y por qué."""

    def __init__(self):
        self.d = {}

    def add(self, casilla: str, llave: str, n, info: "dict | None" = None) -> None:
        if not n > 0:
            return
        x = self.d.setdefault(casilla, {}).setdefault(llave, {"n": 0, "pid": "", "cama": "", "fecha": "", "turno": "",
                                                               "porque": []})
        x["n"] += n
        if info:
            for k in ("pid", "cama", "fecha", "turno"):
                if js.verdad(info.get(k)) and not x[k]:
                    x[k] = js.texto(info[k])
            p = info.get("porque")
            if js.verdad(p) and p not in x["porque"]:
                x["porque"].append(p)


# _REM_PARALELO_CASILLAS: las casillas que se comparan, con su nombre de pantalla.
CASILLAS_PARALELO = (
    ("ingresos", "Ingresos"), ("evalIntermedia", "B.3 Evaluación intermedia"), ("ktr", "KTR (terapia respiratoria)"),
    ("ktm", "KTM (ejercicios terapéuticos)"), ("ems", "EMS (fisioterapia)"), ("imt", "IMT (102501)"),
    ("educacion", "Educación"), ("pto", "PTO (1010922)"), ("asistenciasVA", "Asistencias vía aérea (601171)"),
)
_ESCALAS_FORMALES = frozenset(("MRC", "MRCSS", "FSS", "FSSICU", "CPAX", "DINAMO", "DINAMOMETRIA"))
_NO_A_Z = re.compile("[^A-Z]")
_VNI = ("VNI", "VMNI")


def escala_formal(x) -> bool:
    """_remEscalaFormal: solo las escalas formales cuentan como evaluación intermedia (Diego, 10-dic)."""
    return _NO_A_Z.sub("", s(x).upper()) in _ESCALAS_FORMALES


def datos_json(x) -> dict:
    """`parse` de _remDesdeCelular: un objeto tal cual; un texto JSON; lo demás (o lo que no es objeto), {}."""
    if isinstance(x, dict):
        return x
    try:
        d = js.parse(s(x))
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def leer_o_nada(hoja: str) -> list:
    """`leer` de Diego: una hoja que no se puede leer cuenta como vacía."""
    try:
        return leer_todos(hoja)
    except Exception:  # noqa: BLE001 — como el try/catch de Diego
        return []


def _interruptor() -> tuple:
    """El `cfg` de _remFuente y de _indFuente: (CONFIG.FUENTE_REM en mayúsculas, CONFIG.FUENTE_REM_DESDE cortado a 7)."""
    f = js.recortar(js.texto(js.o(config.valor("FUENTE_REM", "PARALELO"), "PARALELO"))).upper()
    desde = js.recortar(js.texto(js.o(config.valor("FUENTE_REM_DESDE", "2026-12"), "2026-12")))[:7]
    return f, desde


def fuente(prefijo: str) -> str:
    """_remFuente: qué fuente manda en ese mes."""
    f, desde = _interruptor()
    if js.menor(prefijo, desde):
        return "EVOLUCION"
    return f if f in ("CELULAR", "EVOLUCION") else "PARALELO"


def fuente_rango(desde: str, hasta: str) -> str:
    """_indFuente (svc_indicadores_celular.gs, 7.28): qué fuente manda para un rango del tablero de indicadores. Mismo
    interruptor que el REM; un rango que termina antes del corte sale de la evolución y el tablero pasa al celular solo
    si el rango ENTERO cae desde el corte (si no, PARALELO)."""
    f, mes_desde = _interruptor()
    if js.menor(js.texto(hasta)[:7], mes_desde) or f == "EVOLUCION":
        return "EVOLUCION"
    if f == "CELULAR" and not js.menor(js.texto(desde)[:7], mes_desde):
        return "CELULAR"
    return "PARALELO"


def _desde_celular(en_mes, f_ingreso: dict, pac: dict) -> dict:
    """_remDesdeCelular: las cifras del REM leídas de KAPTUS_CONTROLES / KAPTUS_EVENTOS y del episodio.
    Devuelve {of, K, avisos}; `of` tiene el mismo forro que las cifras de la evolución."""
    k_, avisos = _Claves(), []

    def sumar(o, pid, n):
        p = pac.get(pid) or {}
        _sumar(o, rango(p.get("edad")), p.get("sexo") or "", n)

    conocido = set(f_ingreso) | {pid for pid in pac if pid}
    sin_ficha = [0]

    def vale(f) -> bool:
        if s(f.get("ESTADO")) == "anulado":
            return False
        pid = s(f.get("PATIENT_ID"))
        if not pid:
            return False
        if pid not in conocido:
            if en_mes(f.get("FECHA")):
                sin_ficha[0] += 1
            return False
        return True

    controles = [f for f in leer_o_nada("KAPTUS_CONTROLES") if vale(f)]
    eventos = [f for f in leer_o_nada("KAPTUS_EVENTOS") if vale(f)]

    def pid_de(f) -> str:
        return js.texto(f["PATIENT_ID"])

    def inf(f, porque):
        return {"pid": pid_de(f), "cama": s(f.get("ID_CAMA")), "fecha": stat_iso(f.get("FECHA")),
                "turno": s(f.get("TURNO")), "porque": porque}

    def llave_t(f):
        return pid_de(f) + "|" + s(f.get("TURNO_KEY"))

    def llave_d(f):
        return pid_de(f) + "|" + stat_iso(f.get("FECHA"))

    # Ingresos = episodios con fecha de ingreso en el mes (1 por paciente) · evaluación inicial = ingresos.
    ing_total, ing_diag, eval_ini, dia_ingreso = _cero(), {d: _cero() for d in DIAGS}, _cero(), set()
    for pid in js.claves(f_ingreso):
        f = stat_iso(f_ingreso[pid])
        if not en_mes(f):
            continue
        p = pac.get(pid) or {}
        dg = p.get("diag") if isinstance(p.get("diag"), str) and p.get("diag") in DIAGS else "Otros"
        for o in (ing_total, ing_diag[dg], eval_ini):
            sumar(o, pid, 1)
        dia_ingreso.add(pid + "|" + f)
        k_.add("ingresos", pid, 1, {"pid": pid, "fecha": f, "porque": "fecha de ingreso del episodio"})

    # Sesiones: cada control vigente = 1 KTR.
    sesiones, pac_imt = _cero(), {}
    sum_ktr = sum_ktm = t_imt = t_ems = t_edu = 0
    for f in controles:
        if not en_mes(f.get("FECHA")):
            continue
        sum_ktr += 1
        sumar(sesiones, pid_de(f), 1)
        k_.add("ktr", llave_t(f), 1, inf(f, "control " + s(f.get("HORA_TOMA"))[11:16]))

    # Eventos del mes: KTM realizada = 1 sesión; EMS, IMT y educación, 1 por turno.
    ya_imt, ya_ems, ya_edu = set(), set(), set()
    ev_mes = [f for f in eventos if en_mes(f.get("FECHA"))]
    for f in ev_mes:
        cod, d, pid, lt = s(f.get("CODIGO")), datos_json(f.get("DATOS_JSON")), pid_de(f), llave_t(f)
        hora = s(f.get("HORA"))[11:16]
        if cod == "KTM":
            if d.get("realizada") is False:
                continue
            sum_ktm += 1
            sumar(sesiones, pid, 1)
            nivel = d.get("nivel")
            k_.add("ktm", lt, 1, inf(f, "terapia física " + hora + (" nivel " + js.texto(nivel) if js.verdad(nivel)
                                                                     else "")))
            if d.get("ems") is True and lt not in ya_ems:
                ya_ems.add(lt)
                t_ems += 1
                k_.add("ems", lt, 1, inf(f, "terapia física con EMS " + hora))
        elif cod == "IMT":
            if d.get("realizada") is False or lt in ya_imt:
                continue
            ya_imt.add(lt)
            t_imt += 1
            pac_imt[pid] = True
            k_.add("imt", lt, 1, inf(f, "IMT " + hora))
        elif cod == "EDUCACION":
            if d.get("realizada") is False or lt in ya_edu:
                continue
            ya_edu.add(lt)
            t_edu += 1
            k_.add("educacion", lt, 1, inf(f, "educación " + hora))

    # B.3: solo escalas formales medidas en el celular, 1 por paciente y día, sin el día del ingreso (7.30).
    eval_int, dias_eval = _cero(), set()
    for f in ev_mes:
        if s(f.get("CODIGO")) != "EVALUACION":
            continue
        d = datos_json(f.get("DATOS_JSON"))
        if not escala_formal(d.get("escala")):
            continue
        pid, dia = pid_de(f), stat_iso(f.get("FECHA"))
        key = pid + "|" + dia
        if key in dia_ingreso or key in dias_eval:
            continue
        dias_eval.add(key)
        sumar(eval_int, pid, 1)
        k_.add("evalIntermedia", key, 1, {"pid": pid, "cama": s(f.get("ID_CAMA")), "fecha": dia,
                                          "porque": "escala " + js.texto(d.get("escala"))})

    # PTO: primera terapia física nivel ≥ 4 del episodio (todos los meses), si cae en este.
    primera = {}
    for f in eventos:
        if s(f.get("CODIGO")) != "KTM":
            continue
        d = datos_json(f.get("DATOS_JSON"))
        nivel = js.entero(d.get("nivel")) if d.get("nivel") is not None else None
        if d.get("realizada") is False or nivel is None or not nivel >= 4:
            continue
        pid, h = pid_de(f), s(f.get("HORA"))
        if pid not in primera or js.menor(h, js.texto(primera[pid].get("HORA"))):
            primera[pid] = f
    n_pto = 0
    for pid in js.claves(primera):
        f = primera[pid]
        if not en_mes(f.get("FECHA")):
            continue
        n_pto += 1
        nivel = js.texto(datos_json(f.get("DATOS_JSON")).get("nivel"))
        k_.add("pto", pid, 1, inf(f, "primera terapia física nivel " + nivel))

    # 601171: intubación + reintubación + cambio de cánula + inicio de VNI (desvinculación y reconexión no cuentan).
    va = {"intub": 0, "reintub": 0, "vni": 0, "canula": 0}
    nombre_va = {"INTUBACION": ("intub", "intubación"), "REINTUBACION": ("reintub", "reintubación"),
                 "CAMBIO_CANULA": ("canula", "cambio de cánula")}
    for f in ev_mes:
        x = nombre_va.get(s(f.get("CODIGO")))
        if x:
            va[x[0]] += 1
            k_.add("asistenciasVA", llave_d(f), 1, inf(f, x[1] + " " + s(f.get("HORA"))[11:16]))
    # Inicio de VNI: control en VNI cuyo control anterior del episodio no lo estaba; sin soporte anotado no corta.
    por_pac = {}
    for f in controles:
        por_pac.setdefault(pid_de(f), []).append(f)
    for pid in js.claves(por_pac):
        previo = ""
        for f in sorted(por_pac[pid], key=lambda c: _clave_locale(js.texto(c.get("HORA_TOMA")))):
            sop = s(datos_json(f.get("DATOS_JSON")).get("VENT_SOPORTE"))
            if not sop:
                continue
            if sop in _VNI and previo not in _VNI and en_mes(f.get("FECHA")):
                va["vni"] += 1
                k_.add("asistenciasVA", llave_d(f), 1, inf(f, "inicio de VNI " + s(f.get("HORA_TOMA"))[11:16]))
            previo = sop

    if sin_ficha[0]:
        avisos.append(f"{sin_ficha[0]} registro(s) del celular sin ficha en el RCE (camas de prueba u otro episodio): "
                      "no cuentan.")
    return {"of": {"ingTotal": ing_total, "ingPorDiag": ing_diag, "evalIni": eval_ini, "evalInt": eval_int,
                   "sesiones": sesiones, "sumKTR": sum_ktr, "sumKTM": sum_ktm, "turnosIMT": t_imt, "turnosEMS": t_ems,
                   "turnosEdu": t_edu, "nPTO": n_pto, "nAsistVA": va["intub"] + va["reintub"] + va["vni"] + va["canula"],
                   "nIngresos": ing_total["T"], "benefIMT": len(pac_imt), "va": va},
            "K": k_, "avisos": avisos}


def diferencias(pc: dict, cel: dict, nom, tope: int, entregados: list, *, casillas=CASILLAS_PARALELO,
                 con_turno: bool = True) -> dict:
    """_remDiferencias: fila por fila, dónde la evolución y el celular no cuentan lo mismo. Sin RUT; el PATIENT_ID de
    cada fila que sale con nombre va a `entregados` (registro de accesos).

    Con `con_turno=False` y las casillas del tablero es _indDiferencias (svc_indicadores_celular.gs): la fila no lleva
    `turno` y se ordena solo por fecha (el sort de JS es estable: a igual fecha queda el orden de llegada)."""
    out = {}
    for cas, titulo in casillas:
        a, b = pc.get(cas) or {}, cel.get(cas) or {}
        filas = []
        for k in js.claves(dict.fromkeys(list(a) + list(b))):
            x, y = a.get(k) or {"n": 0}, b.get(k) or {"n": 0}
            if x["n"] == y["n"]:
                continue
            ref = y if y["n"] else x
            pid = js.o(ref.get("pid"), x.get("pid"), "")
            fila = {"cama": js.o(ref.get("cama"), x.get("cama"), ""), "nombre": nom(pid),
                    "fecha": js.o(ref.get("fecha"), x.get("fecha"), "")}
            if con_turno:
                fila["turno"] = js.o(ref.get("turno"), x.get("turno"), "")
            fila.update({"evolucion": x["n"], "celular": y["n"],
                         "porque": " · ".join(y.get("porque") or []) or "nada en el celular"})
            filas.append((fila, pid))
        if con_turno:
            filas.sort(key=lambda fp: (_clave_locale(fp[0]["fecha"]), _clave_locale(fp[0]["cama"])))
        else:
            filas.sort(key=lambda fp: _clave_locale(fp[0]["fecha"]))
        visibles = filas[:tope]
        entregados += [js.texto(pid) for fila, pid in visibles if fila["nombre"] != "(sin nombre)"]
        out[cas] = {"titulo": titulo, "n": len(filas), "filas": [f for f, _ in visibles], "recortada": len(filas) > tope}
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
    # Lo mismo, casilla por casilla y con su llave (paciente|turno o paciente|día), para la lista de diferencias del
    # REM en paralelo (7.27). No cambia ninguna cifra.
    pck = _Claves()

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
    for pid in js.claves(ingresos):
        pck.add("ingresos", pid, 1, {"pid": pid, "fecha": stat_iso(js.o(f_ingreso.get(pid), ""))})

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
        pck.add("evalIntermedia", clave, 1, {"pid": pid, "cama": s(e["ID_CAMA"]), "fecha": dia})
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
        k = pid + "|" + s(e["TURNO_KEY"])
        info = {"pid": pid, "cama": s(e["ID_CAMA"]), "fecha": stat_iso(e["FECHA"]), "turno": s(e["TURNO"])}
        pck.add("ktr", k, ktr, info)
        pck.add("ktm", k, ktm, info)
        for casilla, campo in (("imt", "KTM_IMT"), ("ems", "KTM_EMS"), ("educacion", "EDU_REALIZADA")):
            pck.add(casilla, k, 1 if config.es_verdadero(e[campo]) else 0, info)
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
    for pid in js.claves(primera):
        if primera[pid].startswith(prefijo):
            pck.add("pto", pid, 1, {"pid": pid, "fecha": primera[pid]})

    # ── Códigos: 601171 asistencias de vía aérea (intubaciones + reintubaciones + inicios de VNI + cánulas) ──
    n_intub = sum(1 for e in evo_mes if config.es_verdadero(e["INTUB_OCURRIO"]))
    reintub = [r for r in leer_todos("REINTUBACIONES") if en_mes(r["FECHA"])]
    n_canula = sum(1 for e in evo_mes if config.es_verdadero(e["TQT_CAMBIO"]))
    for e in evo_mes:
        pid = s(e["PATIENT_ID"])
        info = {"pid": pid, "cama": s(e["ID_CAMA"]), "fecha": stat_iso(e["FECHA"])}
        for campo in ("INTUB_OCURRIO", "TQT_CAMBIO"):
            if config.es_verdadero(e[campo]):
                pck.add("asistenciasVA", pid + "|" + info["fecha"], 1, info)
        if config.es_verdadero(e["INTUB_OCURRIO"]):
            hora = v(e, "INTUB_HORA")
            det.add("asistenciasVA", {"cama": s(e["ID_CAMA"]), "nombre": nom(pid), "fecha": stat_iso(e["FECHA"]),
                                      "porque": "intubación" + (" " + js.texto(hora) if js.verdad(hora) else "")}, pid)
        if config.es_verdadero(e["TQT_CAMBIO"]):
            det.add("asistenciasVA", {"cama": s(e["ID_CAMA"]), "nombre": nom(pid), "fecha": stat_iso(e["FECHA"]),
                                      "porque": "cambio de cánula de TQT"}, pid)
    for r in reintub:
        pid_r, f_r = s(v(r, "PATIENT_ID")), stat_iso(r["FECHA"])
        pck.add("asistenciasVA", pid_r + "|" + f_r, 1, {"pid": pid_r, "cama": s(v(r, "ID_CAMA")), "fecha": f_r})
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
                pck.add("asistenciasVA", pid + "|" + stat_iso(e["FECHA"]), 1,
                        {"pid": pid, "cama": s(e["ID_CAMA"]), "fecha": stat_iso(e["FECHA"])})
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

    evo = {"ingTotal": ing_total, "ingPorDiag": ing_diag, "evalIni": eval_ini, "evalInt": eval_int,
           "sesiones": sesiones, "sumKTR": sum_ktr, "sumKTM": sum_ktm, "turnosIMT": t_imt, "turnosEMS": t_ems,
           "turnosEdu": t_edu, "nPTO": n_pto, "nAsistVA": n_asist, "nIngresos": n_ingresos,
           "benefIMT": len(pac_imt), "va": {"intub": n_intub, "reintub": len(reintub), "vni": n_vni,
                                            "canula": n_canula}}
    return {
        "det": det, "pck": pck, "evo": evo, "eg_alta": eg_alta, "eg_fallece": eg_fallece, "dias_cama": len(evo_mes),
        "t_vm": t_vm, "t_ktm": t_ktm, "t_ktmc": t_ktmc, "en_mes": en_mes, "f_ingreso": f_ingreso, "pac": pac,
        "nom": nom,
    }


def _rem28(o: dict, eg_alta: dict, eg_fallece: dict) -> dict:
    """Lo que generarREM escribe en la hoja REM_28 (desde `OF`, la fuente oficial; los egresos, del archivo)."""
    b6 = {"fisioterapia": o["turnosEMS"], "ejercicios": o["sumKTM"], "educacion": o["turnosEdu"],
          "respiratoria": o["sumKTR"] + o["turnosIMT"],
          "total": o["turnosEMS"] + o["sumKTM"] + o["turnosEdu"] + o["sumKTR"] + o["turnosIMT"]}
    n = o["nIngresos"]
    codigos = {c: {"actividades": n, "beneficiarios": n} for c in ("601101", "601104", "601024", "601030")}
    codigos["102501"] = {"actividades": o["turnosIMT"], "beneficiarios": o["benefIMT"]}
    codigos["1010922"] = {"actividades": o["nPTO"], "beneficiarios": o["nPTO"]}
    codigos["601171"] = {"actividades": o["nAsistVA"], "beneficiarios": o["nAsistVA"]}
    return {"A": {"ingresos": o["ingTotal"], "pti": o["ingTotal"], "porDiagnostico": o["ingPorDiag"],
                  "egresosAlta": eg_alta, "egresosFallecimiento": eg_fallece},
            "B2": o["evalIni"], "B3": o["evalInt"], "B4": o["sesiones"], "B6": b6, "codigos": codigos}


def _lineas(o: dict, eg_alta: dict, eg_fallece: dict) -> list:
    """`lineas(O)` del resumen de pantalla de generarREM."""
    va = o["va"]
    return [
        f"Ingresos (todos con PTI):        {o['nIngresos']}  (H {o['ingTotal']['H']} · M {o['ingTotal']['M']})",
        f"Egresos por alta:                {eg_alta['T']}   · fallecimiento: {eg_fallece['T']}",
        f"B.2 Eval. inicial (kine):        {o['evalIni']['T']}",
        f"B.3 Eval. intermedia (días):     {o['evalInt']['T']}",
        f"B.4 Sesiones (KTR+KTM):          {o['sesiones']['T']}  (KTR {o['sumKTR']} + KTM {o['sumKTM']})",
        f"B.6 Fisioterapia (EMS):          {o['turnosEMS']}",
        f"B.6 Ejercicios terapéuticos:     {o['sumKTM']}",
        f"B.6 Educación usuario/cuidador:  {o['turnosEdu']}",
        f"B.6 Terapia respiratoria:        {o['sumKTR'] + o['turnosIMT']}  (KTR {o['sumKTR']} + IMT {o['turnosIMT']})",
        f"102501 Reeducación tos (IMT):    {o['turnosIMT']}",
        f"1010922 PTO (1ª bipedestación):  {o['nPTO']}",
        f"601171 Asistencias vía aérea:    {o['nAsistVA']}  ({va['intub']} IOT · {va['reintub']} reintub · "
        f"{va['vni']} VNI · {va['canula']} cánula)",
    ]


def _texto(c: dict, mes_largo: str, fuente_: str, of: dict, cel: "dict | None") -> str:
    eg = (c["eg_alta"], c["eg_fallece"])
    lineas = ["REM 28 · " + mes_largo.upper() + (" · desde el celular 📱" if fuente_ == "CELULAR" else ""),
              "════════════════════════════════════════", *_lineas(of, *eg)]
    if fuente_ == "PARALELO":
        lineas += ["", "📱 EN PARALELO · lo mismo contado desde el CELULAR", "────────────────────────────────────────",
                   *_lineas(cel["of"], *eg),
                   "(El REM oficial de este mes sigue saliendo de la evolución; abajo, fila por fila, dónde no "
                   "cuadran.)"]
    if cel:
        lineas += ["⚠️ " + a for a in cel["avisos"]]
    lineas += [
        "",
        # Diferencia deliberada: Diego escribe «✅ Hoja «REM_28» actualizada en la planilla…»; aquí no hay hoja.
        "ℹ️ La hoja «REM_28» (formato del formulario) no se genera en este servidor: el detalle por sexo, edad y "
        "diagnóstico va en los datos del informe.",
    ]
    return "\n".join(lineas)


def _cifras(o: dict, eg_alta: dict, eg_fallece: dict) -> dict:
    """`cifras(O)` de la respuesta de generarREM."""
    return {"ingresos": o["nIngresos"], "egresosAlta": eg_alta["T"], "egresosFallecimiento": eg_fallece["T"],
            "evalInicial": o["evalIni"]["T"], "evalIntermedia": o["evalInt"]["T"], "sesiones": o["sesiones"]["T"],
            "sumKTR": o["sumKTR"], "sumKTM": o["sumKTM"], "turnosIMT": o["turnosIMT"], "turnosEMS": o["turnosEMS"],
            "turnosEdu": o["turnosEdu"], "pto": o["nPTO"], "asistenciasVA": o["nAsistVA"]}


def validar(anio, mes):
    """(anio, mm) si `anio`/`mes` sirven; si no, None. Año de 4 dígitos entre ANIO_MIN y ANIO_MAX (Diego aceptaba
    0000..9999) y mes 1..12 (Diego aceptaba 0 y 13..99)."""
    a = js.recortar(s(anio))
    m = js.recortar(s(mes))
    if not _ANIO.match(a) or not _MES.match(m) or not 1 <= int(m) <= 12 or not ANIO_MIN <= int(a) <= ANIO_MAX:
        return None
    return a, ("0" + m if len(m) == 1 else m)


def generar_rem(anio, mes, *, email: str, ahora, entregados: list, guardar: bool = True) -> dict:
    """generarREM(anio, mes, ctx). `entregados` recibe los PATIENT_ID cuyos nombres salen en `detalle`.

    El cálculo (lectura de las 5 hojas y conteo) corre FUERA del candado de escrituras de la unidad, para que un REM
    lento no deje a un kine que guarda un turno esperando LOCK_TIMEOUT; el candado se toma solo para validar de nuevo
    y escribir la fila de ESTADISTICAS_REM. Un fallo del cálculo responde como uno de escritura (`generarREM: <tipo>`,
    INTERNO, sin escribir). Con `guardar=False` (escrituras cerradas) responde el mismo informe sin dejar la fila del
    mes: se rehace al pedirlo otra vez."""
    am = validar(anio, mes)
    if am is None:
        return err("Indica año y mes válidos.", VALIDACION)
    a, mm = am
    prefijo = a + "-" + mm
    try:
        c = _calcular(a, mm, prefijo)
        fuente_ = fuente(prefijo)
        cel = None if fuente_ == "EVOLUCION" else _desde_celular(c["en_mes"], c["f_ingreso"], c["pac"])
        of = cel["of"] if fuente_ == "CELULAR" else c["evo"]   # OF: lo que va a la hoja, al texto y a ESTADISTICAS_REM
        texto_rem = _texto(c, nombre_mes(a, mm), fuente_, of, cel)
    except Exception as e:  # noqa: BLE001 — como con_candado: la función responde err(), no lanza
        registro_log.warning("generarREM: %s", type(e).__name__)
        return err(f"generarREM: {type(e).__name__}", INTERNO)
    eg = (c["eg_alta"], c["eg_fallece"])

    def hacer():
        if validar(anio, mes) != am:   # las validaciones, también dentro del candado
            return err("Indica año y mes válidos.", VALIDACION)
        n = c["dias_cama"]
        diag_count = {d: of["ingPorDiag"][d]["T"] for d in DIAGS if of["ingPorDiag"][d]["T"]}
        fila = {
            "MES": prefijo, "INGRESOS": of["nIngresos"], "DIAS_CAMA": n, "TURNOS_VM": c["t_vm"],
            "TURNOS_KTM": c["t_ktm"], "TURNOS_KTMC": c["t_ktmc"], "SUM_KTR": of["sumKTR"],
            "KTR_PROM": numero_js(redondear((of["sumKTR"] / n) * 100) / 100) if n else 0,
            "DIAG_JSON": js.stringify(diag_count), "TEXTO_REM": texto_rem,
            "GENERADO_TS": fechas.ahora_ts(ahora), "GENERADO_POR": email or "",
        }
        if guardar:
            repo.upsert("ESTADISTICAS_REM", "MES", fila)
        paralelo = None
        if cel is not None:
            paralelo = {"evolucion": _cifras(c["evo"], *eg), "celular": _cifras(cel["of"], *eg),
                        "avisos": cel["avisos"],
                        "diferencias": diferencias(c["pck"].d, cel["K"].d, c["nom"], TOPE_DETALLE, entregados)}
        return ok({
            "mesKey": prefijo, "textoREM": texto_rem, "hoja": "", "fuente": fuente_,
            "detalle": c["det"].cerrar(TOPE_DETALLE, entregados),
            "paralelo": paralelo,
            **_cifras(of, *eg),
            "rem28": _rem28(of, *eg),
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
