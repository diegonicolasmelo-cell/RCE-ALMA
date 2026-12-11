"""Indicadores centinela contados desde el celular (porte de v2/svc_indicadores_celular.gs, Diego 7.28/7.29, commit
0b22283; PRD_REM_DESDE_EL_CELULAR, etapa 3).

Mismo interruptor que el REM (CONFIG.FUENTE_REM / FUENTE_REM_DESDE): `rem.fuente_rango` es `_indFuente`. Mientras dure
la marcha en paralelo el tablero muestra lo de la evolución y al lado lo mismo leído de KAPTUS_EVENTOS /
KAPTUS_CONTROLES, con la lista de diferencias por paciente y día (`rem.diferencias` con las casillas del tablero; trae
el NOMBRE del paciente, nunca el RUT, así que GET_INDICADORES deja registro de accesos).

Definiciones (las de Diego, traducidas a eventos): extubación programada = EXTUBACION (fuera de protocolo = la que trae
`sinPve`); autoextubación = AUTOEXTUBACION + EXTUBACION_ACCIDENTAL; fracaso = primera REINTUBACION del paciente
después de la extubación con la hora exacta del celular, ≤ 24 h (precoz, el oficial) y ≤ 48 h (precoz + tardío); PVE,
TQT y reintubaciones = sus eventos; paciente-días y días-VM = días con al menos un control (con soporte VM). Lo anulado
no cuenta; un registro sin ficha en el RCE tampoco (y se avisa cuántos hubo en el rango).

Lo que se reusa del REM: `leer_o_nada` (`leer`), `datos_json` (`parse`) y `diferencias`. El acumulador `add` no es
`rem._Claves`: aquí la cama la fija el PRIMER registro de la llave aunque venga vacía (como Diego)."""
from datetime import date

from . import js
from .camas import numero_js, redondear, s, stat_iso
from .pacientes import _clave_locale
from .rem import datos_json, leer_o_nada

# _IND_PARALELO_CASILLAS: las casillas que se comparan, con su nombre de pantalla.
CASILLAS = (
    ("extubaciones", "Extubaciones programadas"), ("fueraProtocolo", "Fuera de protocolo (sin PVE)"),
    ("fracaso24", "Fracaso (reintubación ≤ 24 h)"), ("fracaso", "Fracaso (reintubación ≤ 48 h)"),
    ("autoextubaciones", "Autoextubaciones"),
    ("reintubaciones", "Reintubaciones"), ("pve", "PVE"), ("tqt", "Traqueostomías"),
)
TOPE_DIFERENCIAS = 200

_EPOCA = date(1970, 1, 1).toordinal()


def minutos(ts):
    """_indMin: minutos desde «AAAA-MM-DD HH:MM» (o con T), con la aritmética de Date.UTC (un mes 13 pasa al año
    siguiente, un día 32 al mes siguiente, un año 0..99 es 1900+). Sin ese formato, o pasado el año 9999, None."""
    t = js.texto(js.o(ts, ""))
    if len(t) < 16 or t[10] not in " T" or t[4] != "-" or t[7] != "-" or t[13] != ":":
        return None
    partes = (t[0:4], t[5:7], t[8:10], t[11:13], t[14:16])
    if not all(p.isascii() and p.isdigit() for p in partes):
        return None
    a, m, d, h, mi = (int(p) for p in partes)
    if 0 <= a <= 99:
        a += 1900
    a += (m - 1) // 12
    m = (m - 1) % 12 + 1
    if a > 9999:
        # Date.UTC llega hasta el año 275760, `date` solo hasta 9999. Una HORA así (9999 con mes ≥ 13) es un dato
        # inválido: se ignora como sin hora, en vez de tumbar GET_INDICADORES para todos (diferencia mínima con Diego).
        return None
    dias = date(a, m, 1).toordinal() - _EPOCA + d - 1
    return dias * 1440 + h * 60 + mi


def _redondeo1(x) -> str:
    """String(Math.round(x * 10) / 10)."""
    return js.texto(redondear(x * 10) / 10)


def _pct(num, den, escala, div):
    return numero_js(redondear(escala * num / den) / div) if den else None


def desde_celular(desde: str, hasta: str) -> dict:
    """_indicadoresDesdeCelular(desde, hasta) → {cifras, K, avisos, nombres}."""
    def en_r(f) -> bool:
        x = stat_iso(f)
        return not js.menor(x, desde) and not js.menor(hasta, x)

    conocido, nombres = set(), {}
    for a in leer_o_nada("ARCHIVO_PACIENTES") + leer_o_nada("CAMAS_ESTADO"):
        pid = s(a.get("PATIENT_ID"))
        if not pid:
            continue
        conocido.add(pid)
        if js.verdad(a.get("NOMBRE")):
            nombres[pid] = js.texto(a["NOMBRE"])
    sin_ficha = [0]

    def vale(f) -> bool:
        pid = s(f.get("PATIENT_ID"))
        if s(f.get("ESTADO")) == "anulado" or not pid:
            return False
        if pid not in conocido:
            if en_r(f.get("FECHA")):
                sin_ficha[0] += 1
            return False
        return True

    eventos = sorted((f for f in leer_o_nada("KAPTUS_EVENTOS") if vale(f)),
                     key=lambda f: _clave_locale(js.texto(f.get("HORA"))))
    controles = [f for f in leer_o_nada("KAPTUS_CONTROLES") if vale(f)]

    K: dict = {}

    def add(cas, f, porque=None):
        pid, fecha = js.texto(f.get("PATIENT_ID")), stat_iso(f.get("FECHA"))
        x = K.setdefault(cas, {}).setdefault(pid + "|" + fecha, {"n": 0, "pid": pid, "cama": s(f.get("ID_CAMA")),
                                                                   "fecha": fecha, "porque": []})
        x["n"] += 1
        if porque and porque not in x["porque"]:
            x["porque"].append(porque)

    def hh(f) -> str:
        return s(f.get("HORA"))[11:16]

    # Denominadores: días con control.
    pac_dias, vm_dias = {}, {}
    for f in controles:
        if not en_r(f.get("FECHA")):
            continue
        k = js.texto(f.get("PATIENT_ID")) + "|" + stat_iso(f.get("FECHA"))
        pac_dias[k] = True
        if s(datos_json(f.get("DATOS_JSON")).get("VENT_SOPORTE")) == "VM":
            vm_dias[k] = True
    n_pac_dias, n_vm_dias = len(pac_dias), len(vm_dias)

    # Eventos del rango.
    n_ext = n_fuera = n_autoext = n_pve = n_tqt = n_reint = n_precoz = n_tardio = 0
    motivos_fuera: dict = {}
    reint_por_pid: dict = {}
    for f in eventos:
        if js.texto(f.get("CODIGO")) == "REINTUBACION":
            reint_por_pid.setdefault(js.texto(f.get("PATIENT_ID")), []).append(f)
    for f in eventos:
        if not en_r(f.get("FECHA")):
            continue
        cod, d = s(f.get("CODIGO")), datos_json(f.get("DATOS_JSON"))
        if cod == "EXTUBACION":
            n_ext += 1
            add("extubaciones", f, "extubación " + hh(f))
            if js.verdad(d.get("sinPve")):
                n_fuera += 1
                add("fueraProtocolo", f, "sin PVE: " + js.texto(d["sinPve"]))
                mot = js.recortar(js.texto(d["sinPve"])) or "Sin motivo registrado"
                m = motivos_fuera.setdefault(mot, {"total": 0, "noche": 0})
                m["total"] += 1
                if s(f.get("TURNO_KEY")).lower().endswith("noche"):
                    m["noche"] += 1
            # Fracaso: la primera reintubación del paciente después de la extubación, si cae en 48 h.
            t0 = minutos(f.get("HORA"))
            hora = js.texto(f.get("HORA"))
            r = next((x for x in reint_por_pid.get(js.texto(f.get("PATIENT_ID")), [])
                      if js.menor(hora, js.texto(x.get("HORA")))), None)
            t1 = minutos(r.get("HORA")) if r is not None else None
            if t0 is not None and t1 is not None:
                h = (t1 - t0) / 60
                if 0 <= h <= 48:
                    if h < 24:
                        n_precoz += 1
                    else:
                        n_tardio += 1
                    add("fracaso", f, "reintubado a las " + _redondeo1(h) + " h (" + ("precoz" if h < 24 else "tardío")
                        + ")")
                    if h < 24:
                        add("fracaso24", f, "reintubado a las " + _redondeo1(h) + " h")
        elif cod in ("AUTOEXTUBACION", "EXTUBACION_ACCIDENTAL"):
            n_autoext += 1
            add("autoextubaciones", f,
                ("autoextubación " if cod == "AUTOEXTUBACION" else "extubación accidental ") + hh(f))
        elif cod == "PVE":
            n_pve += 1
            add("pve", f, "PVE " + hh(f))
        elif cod == "TQT":
            n_tqt += 1
            add("tqt", f, "traqueostomía " + hh(f))
        elif cod == "REINTUBACION":
            n_reint += 1
            add("reintubaciones", f, "reintubación " + hh(f))
    n_fracaso = n_precoz + n_tardio
    avisos = []
    if sin_ficha[0]:
        avisos.append(f"{sin_ficha[0]} registro(s) del celular sin ficha en el RCE (camas de prueba u otro episodio): "
                      "no cuentan.")
    return {
        "cifras": {
            "pacienteDias": n_pac_dias, "diasVM": n_vm_dias,
            "extubaciones": n_ext, "fracaso": n_fracaso, "fracasoPrecoz": n_precoz, "fracasoTardio": n_tardio,
            "fracasoPct": _pct(n_fracaso, n_ext, 1000, 10),
            "fracaso24": n_precoz, "fracaso24Pct": _pct(n_precoz, n_ext, 1000, 10),
            "fracaso48": n_fracaso, "fracaso48Pct": _pct(n_fracaso, n_ext, 1000, 10),
            "autoextubaciones": n_autoext,
            "autoextPor100VM": _pct(n_autoext, n_vm_dias, 100 * 100, 100),
            "fueraProtocolo": n_fuera, "fueraPct": _pct(n_fuera, n_ext, 1000, 10),
            "motivosFuera": motivos_fuera,
            "pve": n_pve, "pvePor100PacDia": _pct(n_pve, n_pac_dias, 100 * 100, 100),
            "tqt": n_tqt, "reintubaciones": n_reint,
        },
        "K": K, "avisos": avisos, "nombres": nombres,
    }
