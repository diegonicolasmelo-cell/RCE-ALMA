"""Control de calidad del registro (solo lectura): porte de `auditoriaCalidad` (v2/svc_auditoria.gs, commit de Diego
499358a) y de `_turnoCandidatoPve` (svc_entrega.gs), que usa.

Recorre las camas ocupadas y sus evoluciones (solo EVOLUCIONES) y marca huecos de registro, transiciones de vía
aérea/soporte sin evento, evaluaciones faltantes o viejas, candidatos a PVE que insisten, mediciones clonadas y textos
retocados a mano. No escribe nada.

Cada fila con hallazgos trae `nombre` y `cod` (código del paciente) como en Diego: la acción deja registro de acceso
con el PATIENT_ID de esas camas (`entregados`). `localeCompare` sobre TURNO_KEY se porta como orden de texto (igual
para `AAAA-MM-DD-Dia|Noche`). (No confundir con `rce.logica.auditoria`, que escribe AUDIT_LOG.)"""
import re
from datetime import date, timedelta

from . import config, fechas, js, rango
from .camas import flotante, leer_todos, ok, s

HUELLA = ("VENT_FIO2", "VENT_PEEP", "VENT_VT", "VENT_FR", "VENT_SPO2", "VENT_PS", "VENT_IPAP", "VENT_EPAP", "SED_TIPO",
          "SED_SAS", "HEMO_ESTADO", "HEMO_DVA")
_DVA_BAJA = re.compile("sin requerimientos|dosis bajas", re.IGNORECASE)
_DESVINC = re.compile("DESVINCULACI", re.IGNORECASE)
_COOPERADOR = re.compile("^cooperador$", re.IGNORECASE)


def _parte(p: list, i: int) -> str:
    """`p[i]` de JS concatenado a un texto: 'undefined' si no existe."""
    return p[i] if i < len(p) else "undefined"


def _pad(n) -> str:
    return ("0" + ("NaN" if n is None else str(n)))[-2:]


def turno_siguiente(key) -> str:
    """_audTurnoSiguiente: Dia → Noche del mismo día; Noche → Dia del día siguiente (`new Date(y, m-1, d+1)`)."""
    p = js.texto(key).split("-")
    fecha = _parte(p, 0) + "-" + _parte(p, 1) + "-" + _parte(p, 2)
    if _parte(p, 3) == "Dia":
        return fecha + "-Noche"
    y, m, d = (js.entero(_parte(p, i)) for i in range(3))
    if y is None or m is None or d is None:
        return "NaN-aN-aN-Dia"
    if 0 <= y <= 99:
        y += 1900
    total = y * 12 + m - 1
    try:
        dia = date(total // 12, total % 12 + 1, 1) + timedelta(days=d)   # día d+1 del mes, con desborde como JS
    except (ValueError, OverflowError):
        return "NaN-aN-aN-Dia"
    return f"{dia.year}-{_pad(dia.month)}-{_pad(dia.day)}-Dia"


def _fin(e: dict, base: str, fin: str):
    """_audFin: el *_FINAL si el evento lo dejó; si no, el estado registrado."""
    f = e.get(fin, "")
    return f if f is not None and f != "" else js.o(e.get(base, ""), "")


def turno_candidato_pve(e: dict) -> bool:
    """_turnoCandidatoPve (svc_entrega.gs)."""
    if js.texto(e.get("VENT_SOPORTE", "")) != "VM" or e.get("PVE_VAL") in ("si", "nc"):
        return False
    fio2, peep, spo2 = flotante(e.get("VENT_FIO2", "")), flotante(e.get("VENT_PEEP", "")), flotante(e.get("VENT_SPO2", ""))
    dva = s(e.get("HEMO_DVA", ""))
    return (fio2 > 0 and fio2 <= 50 and peep > 0 and peep <= 8 and spo2 >= 90
            and e.get("HEMO_ESTADO", "") != "Inestable"
            and (dva == "" or bool(_DVA_BAJA.search(dva)))
            and not config.es_verdadero(e.get("SED_BNM", "")))


def _huella(e: dict) -> str:
    vals = "|".join("" if e.get(k) is None else js.texto(e.get(k, "")) for k in HUELLA)
    return "" if vals == "|" * (len(HUELLA) - 1) else vals


def _etiqueta(tk: str) -> str:
    return tk[8:10] + "-" + tk[5:7] + " " + ("🌙" if "Noche" in tk else "☀️")


def _clave_turno(e) -> bytes:
    return js.texto(e.get("TURNO_KEY", "")).encode("utf-16-be", "surrogatepass")


def auditoria_calidad(*, ahora, entregados: list) -> dict:
    hoy = fechas.hoy(ahora)
    cut_eval = js.entero(config.valor("EVAL_DIAS_ALERTA", "5")) or 5
    cut_pve = js.entero(config.valor("PVE_TURNOS_ALERTA", "2")) or 2

    def inv(x) -> bool:
        return x in ("TOT", "TQT")

    camas = rango.espejos_vigentes([c for c in leer_todos("CAMAS_ESTADO") if config.es_verdadero(c["OCUPADA"])], ahora)
    por_pid = {}
    for e in leer_todos("EVOLUCIONES"):
        if js.verdad(e["PATIENT_ID"]):
            por_pid.setdefault(js.texto(e["PATIENT_ID"]), []).append(e)

    resumen = {"huecos": 0, "transicion": 0, "evaluacion": 0, "pve": 0, "clones": 0, "texto": 0}
    filas = []
    for c in camas:
        h = []

        def add(tipo, sev, texto):
            h.append({"tipo": tipo, "sev": sev, "texto": texto})
            resumen[tipo] += 1

        evos = sorted(por_pid.get(js.texto(c["PATIENT_ID"]), []), key=_clave_turno)

        # 1) Huecos: turnos faltantes ENTRE registros + atraso del último.
        if not evos:
            if js.verdad(c["FECHA_INGRESO"]) and fechas.dias_entre(c["FECHA_INGRESO"], hoy) >= 1:
                add("huecos", "rojo", "Ingresado el " + js.texto(c["FECHA_INGRESO"])[:10]
                    + " sin ninguna evolución del episodio")
        else:
            faltantes = []
            for i in range(1, len(evos)):
                k, tope = turno_siguiente(evos[i - 1]["TURNO_KEY"]), 0
                while js.menor(k, js.texto(evos[i]["TURNO_KEY"])) and tope < 90:
                    faltantes.append(k)
                    k = turno_siguiente(k)
                    tope += 1
            if faltantes:
                det = ", ".join(_parte(p, 2) + "-" + _parte(p, 1) + " " + ("☀️" if _parte(p, 3) == "Dia" else "🌙")
                                for p in (k.split("-") for k in faltantes[:6]))
                add("huecos", "rojo", f"{len(faltantes)} turno(s) sin evolución dentro del episodio: {det}"
                    + ("…" if len(faltantes) > 6 else ""))
            ult = js.texto(evos[-1]["TURNO_KEY"])[:10]
            atraso = fechas.dias_entre(ult, hoy)
            if atraso >= 1:
                add("huecos", "rojo" if atraso >= 2 else "ambar",
                    f"Última evolución hace {js.numero(atraso)} día(s) ({ult})")

        # 2) Transiciones sin evento (entre turnos consecutivos registrados).
        for i in range(1, len(evos)):
            prev, cur = evos[i - 1], evos[i]
            va_prev = _fin(prev, "VENT_VIA_AEREA", "VENT_VIA_AEREA_FINAL")
            sop_prev = _fin(prev, "VENT_SOPORTE", "VENT_SOPORTE_FINAL")
            va_cur = js.o(cur["VENT_VIA_AEREA"], "")
            sop_cur = js.o(cur["VENT_SOPORTE"], "")
            if not js.verdad(va_prev) or not js.verdad(va_cur):
                continue
            et = _etiqueta(js.texto(cur["TURNO_KEY"]))
            ver = config.es_verdadero
            if va_prev == "TOT" and not inv(va_cur) and not ver(cur["EXT_OCURRIO"]):
                add("transicion", "rojo", f"Salió de TOT (→ {js.texto(va_cur)}) sin extubación registrada — turno {et}")
            if va_prev == "TQT" and va_cur == "Natural" and not ver(cur["DECAN_OCURRIO"]):
                add("transicion", "rojo", "Salió de TQT (→ Natural) sin decanulación registrada — turno " + et)
            if (not inv(va_prev) and inv(va_cur) and not ver(cur["INTUB_OCURRIO"]) and not ver(cur["EXT_REINTUB"])
                    and not ver(cur["TQT_OCURRIO"])):
                add("transicion", "rojo", f"Pasó de {js.texto(va_prev)} a {js.texto(va_cur)} sin "
                                          f"intubación/reintubación registrada — turno {et}")
            if va_prev == "TOT" and va_cur == "TQT" and not ver(cur["TQT_OCURRIO"]):
                add("transicion", "ambar", "Pasó de TOT a TQT sin traqueostomía registrada — turno " + et)
            if (sop_prev == "VM" and js.verdad(sop_cur) and sop_cur != "VM" and va_prev == "TQT" and va_cur == "TQT"
                    and not _DESVINC.search(s(cur["PROC_RESUMEN"])) and not ver(cur["DECAN_OCURRIO"])):
                add("transicion", "ambar", f"Salió de VM con TQT (→ {js.texto(sop_cur)}) sin desvinculación "
                                           f"registrada — turno {et}")

        # 3) Evaluaciones: cooperador sin MRC/FSS o envejecidas.
        if _COOPERADOR.match(js.recortar(s(c["ULT_COOP"]))):
            def edad(f):
                iso = js.texto(f)[:10] if js.verdad(f) else ""
                return fechas.dias_entre(iso, hoy) if iso else None

            for campo, sigla in (("MRC", "MRC-SS"), ("FSS", "FSS-ICU")):
                if c["ULT_" + campo] == "" or c["ULT_" + campo] is None:
                    add("evaluacion", "ambar", f"Cooperador sin {sigla} del episodio")
                else:
                    e1 = edad(c["ULT_" + campo + "_FECHA"])
                    if e1 is not None and e1 > cut_eval:
                        add("evaluacion", "ambar", f"{sigla} hace {js.numero(e1)} días (corte {cut_eval})")

        # 4) Candidato a PVE que insiste (misma racha que la entrega).
        if js.texto(c["SOPORTE"]) == "VM" and config.es_verdadero(c["WEAN_CAND_PVE"]):
            racha = 0
            for e in reversed(evos):
                if not turno_candidato_pve(e):
                    break
                racha += 1
            if racha >= cut_pve:
                add("pve", "ambar", f"Candidato a PVE hace {racha} turnos sin PVE registrada")

        # 5) Clones: mediciones idénticas N turnos seguidos.
        if len(evos) >= 3:
            fp = _huella(evos[-1])
            if fp:
                n = 1
                for e in reversed(evos[:-1]):
                    if _huella(e) != fp:
                        break
                    n += 1
                if n >= 3:
                    add("clones", "ambar", "Mediciones idénticas (FiO₂/PEEP/VT/FR/SpO₂/sedación/HDN) en los últimos "
                        f"{n} turnos — revisar si se están re-midiendo")

        # 6) Textos editados a mano (informativo).
        editados = [e for e in evos if config.es_verdadero(e["TEXTO_MANUAL"])]
        if editados:
            dets = ", ".join(_etiqueta(js.texto(e["TURNO_KEY"])) for e in editados[-4:])
            add("texto", "info", f"Texto retocado a mano en {len(editados)} turno(s): {dets}"
                + ("…" if len(editados) > 4 else "") + " — compara con el texto del motor para ver qué frases afinar")

        if h:
            fila = {"cama": js.texto(c["ID_CAMA"]), "nombre": js.o(c["NOMBRE"], ""), "cod": js.o(c["COD_PACIENTE"], ""),
                    "hallazgos": h}
            filas.append(fila)
            if js.verdad(fila["nombre"]) or js.verdad(fila["cod"]):
                entregados.append(js.texto(c["PATIENT_ID"]) if js.verdad(c["PATIENT_ID"])
                                  else f"sin-pid:cama:{fila['cama']}")

    filas.sort(key=lambda f: js.entero(f["cama"]) or 0)
    return ok({"generado": fechas.ahora_ts(ahora), "fecha": hoy, "camasRevisadas": len(camas),
               "camasConHallazgos": len(filas), "cortes": {"evalDias": cut_eval, "pveTurnos": cut_pve},
               "resumen": resumen, "filas": filas})

