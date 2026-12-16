"""El rango de hospitalización: ningún dato clínico de un paciente puede quedar fuera de él (regla de Manuel, 14-dic-2026).

Una sola definición, para quien escribe y para quien lee. Todo se compara por turno, no por hora:
- Piso: el turno en que ingresó. Con TS_INGRESO, su turno lógico (a las 02:00 del 5 es la Noche del 4). Solo con
  FECHA_INGRESO, ese día y además la Noche del anterior, porque no se sabe si ingresó de madrugada. Un TS_INGRESO futuro
  no sirve. Si la evolución de ingreso es del turno inmediatamente anterior a la hora escrita (se escribió tarde, con la
  hora sugerida), ese turno también vale, salvo que Coordinación haya fijado el ingreso.
- Techo: con FECHA_EGRESO, la Noche de ese día. Sigue ingresado, la Noche de hoy: un turno de mañana queda fuera (como en
  la 7.32 de Diego; Manuel, 15-dic-2026). El día de margen de `timeline.fecha_invalida` sigue para las demás fechas.
- Sin fecha de ingreso legible no hay piso y no se bloquea nada: no se inventa uno.

El espejo de la cama (ULT_* con fecha y TS_DATOS_VA) se lee con `espejo_vigente`: un valor fechado fuera del rango es de otro paciente y
cuenta como vacío, y uno sin fecha (ULT_DINAMO, ULT_COOP, ULT_PS) solo vale si el paciente tiene un registro propio. Sin fecha de ingreso,
ULT_COOP y ULT_PS solo valen si la cama tiene ULTIMO_TURNO_KEY y ese turno no es posterior a hoy (la regla de la 7.32 de
Diego para ese caso; Manuel, 15-dic-2026). Leer no escribe; quien limpia es `rce_limpiar_espejo`."""
import re
from datetime import date, timedelta

from . import config, fechas, js

ESPEJO = (("ULT_MRC", "ULT_MRC_FECHA", "ULT_MRC_FIRMA"), ("ULT_FSS", "ULT_FSS_FECHA", "ULT_FSS_FIRMA"),
          ("ULT_PIM", "ULT_PIM_FECHA", "ULT_PIM_FIRMA"), ("TS_DATOS_VA", "TS_DATOS_VA"))   # (valor, fecha, firma)
# Lo que deja un episodio en la cama: un ingreso en una cama libre no lo hereda.
# ULTIMO_TURNO_KEY como lo lee Diego (`_espejoFueraDeRango_`): fecha y turno.
_TURNO_KEY = re.compile(r"^(\d{4}-\d{2}-\d{2})-(\w+)\Z", re.ASCII)
ESPEJO_VACIO = {**{campo: "" for grupo in ESPEJO for campo in grupo}, "ULT_DINAMO": "", "ULT_PS": "", "ULT_COOP": ""}


def _dia(x) -> str:
    """AAAA-MM-DD si la celda trae una fecha que existe; si no, ''."""
    if isinstance(x, date):   # también datetime
        return x.strftime("%Y-%m-%d")
    texto = js.texto(x)[:10] if js.verdad(x) else ""
    try:
        return texto if len(texto) == 10 and date.fromisoformat(texto).isoformat() == texto else ""
    except ValueError:
        return ""


def _orden(fecha: str, turno) -> tuple:
    return fecha, 1 if js.texto(turno) == "Noche" else 0


def piso(episodio: dict, ahora=None) -> "tuple | None":
    """(fecha, 0 Día | 1 Noche) del primer turno del episodio (fila de CAMAS_ESTADO o ARCHIVO_PACIENTES), o None."""
    dia = _dia(episodio.get("FECHA_INGRESO"))
    ts = js.texto(js.o(episodio.get("TS_INGRESO"), ""))
    solo_fecha = _orden(fechas.restar_dias(dia, 1), "Noche") if dia else None
    if not _dia(ts) or fechas.ms_de_ts(ts) is None or (
            ahora and fechas.ms_de_ts(ts) > fechas.ms_de_ts(fechas.ts(ahora)) and dia):
        return solo_fecha
    t = fechas.turno_logico(ts[:10], ts[11:16])
    con_hora = _orden(t["FECHA"], t["TURNO"])
    if not dia or dia in (ts[:10], t["FECHA"]):
        return con_hora
    return min(con_hora, solo_fecha)   # no calzan (p. ej. hora puesta al guardar mucho después): la más temprana


def _turno_de_ingreso(episodio: dict, turno: tuple, desde: tuple, de_ingreso: bool) -> bool:
    """¿Ese turno es el inmediatamente anterior al piso y lo cubre la evolución de ingreso (`de_ingreso`: es la que se está
    guardando)? Solo consulta la base en ese turno justo. Si Coordinación fijó el ingreso, manda su hora."""
    previo = (desde[0], 0) if desde[1] else (fechas.restar_dias(desde[0], 1), 1)
    pid = js.texto(js.o(episodio.get("PATIENT_ID"), ""))
    if turno != previo or ingreso_de_coordinacion(episodio):
        return False
    return de_ingreso or bool(pid) and any(
        config.es_verdadero(e.get("ES_INGRESO")) and _orden(_dia(e.get("FECHA")), e.get("TURNO")) == previo
        for hoja in ("EVOLUCIONES", "EVOLUCIONES_ARCHIVO") for e in _propios(hoja, {pid}, ("ES_INGRESO", "FECHA", "TURNO")))


def ingreso_de_coordinacion(episodio: dict) -> bool:
    """¿La fecha u hora de ingreso la fijó Coordinación? (La marca CELULAR la pone sola el ingreso desde el celular.)"""
    from .coordinacion import correcciones
    return any(isinstance(x, dict) and x.get("c") == "FECHA_INGRESO" and x.get("f") != "CELULAR" for x in correcciones(episodio))


def _propios(hoja: str, pids: set, columnas: tuple) -> list:
    """Esas columnas de las filas de esos pacientes, con un filtro en la base."""
    from functools import reduce
    from operator import or_

    from . import repo
    from .evoluciones_lectura import _filtro

    filtro = reduce(or_, (_filtro(hoja, "PATIENT_ID", p) for p in sorted(pids)))
    return [c for _, c in repo.leer_columnas(hoja, ("PATIENT_ID", *columnas), filtro=filtro)
            if js.texto(c.get("PATIENT_ID", "")) in pids]


def fuera(episodio: dict, fecha, turno=None, ahora=None, de_ingreso=False) -> str:
    """'antes', 'despues' o '' (dentro, o no se puede saber). Sin `turno` basta con que algún turno de ese día sirva.
    `de_ingreso`: la fecha es la de la evolución de ingreso que se está guardando."""
    dia = _dia(fecha)
    if not dia:
        return ""
    desde, egreso = piso(episodio, ahora), _dia(episodio.get("FECHA_EGRESO"))
    este = _orden(dia, turno or "Noche")
    if desde and este < desde and not _turno_de_ingreso(episodio, este, desde, de_ingreso):
        return "antes"
    if egreso and dia > egreso:
        return "despues"
    if not egreso and ahora is not None and dia > fechas.hoy(ahora):
        return "despues"   # techo de quien sigue ingresado: la Noche de hoy
    return ""


def espejo_fuera(cama: dict, ahora=None) -> list:
    """Los campos del espejo con algo escrito cuya fecha cae fuera del rango del paciente que ocupa la cama."""
    if not config.es_verdadero(cama.get("OCUPADA")) or piso(cama, ahora) is None:
        return []
    manana = (date.fromisoformat(fechas.hoy(ahora)) + timedelta(days=1)).isoformat() if ahora else "9999-12-31"
    campos = []
    for grupo in ESPEJO:
        dia, turno = _dia(cama.get(grupo[1])), None
        if dia and grupo[1] == "TS_DATOS_VA" and fechas.ms_de_ts(ts := js.texto(cama[grupo[1]])) is not None:
            t = fechas.turno_logico(ts[:10], ts[11:16])   # este sí lleva hora
            dia, turno = t["FECHA"], t["TURNO"]
        if dia and (fuera(cama, dia, turno, ahora) or dia > manana):
            campos += [c for c in dict.fromkeys(grupo) if cama.get(c) not in ("", None)]
    return campos


def espejo_vigente(cama: dict, ahora) -> dict:
    """La misma cama, con el espejo ajeno vacío. Devuelve otra si cambia algo; nunca escribe."""
    return espejos_vigentes([cama], ahora)[0]


SIN_FECHA = {"ULT_DINAMO": "EVAL_T_DINAMO", "ULT_COOP": "SED_COOPERACION", "ULT_PS": "VENT_PS"}


def _escala_del_celular(evento: dict) -> str:
    """La escala de un evento EVALUACION vigente del celular; '' si no lo es."""
    from .evaluaciones import eval_escala
    if evento.get("CODIGO") != "EVALUACION" or evento.get("ESTADO") == "anulado":
        return ""
    d = evento.get("DATOS_JSON")
    try:
        d = js.parse(js.texto(d)) if not isinstance(d, dict) else d
    except ValueError:
        return ""
    return js.texto(js.o(eval_escala(d.get("escala")), "")) if isinstance(d, dict) else ""


def _sin_turno_propio(cama: dict, ahora) -> list:
    """Cama ocupada sin fecha de ingreso: ULT_COOP y ULT_PS (solo los escribe una evolución) son ajenos si la cama no tiene
    ULTIMO_TURNO_KEY o es de un turno posterior a hoy. Es lo que hace Diego (7.32) en ese caso; con fecha de ingreso
    manda el respaldo por evolución de `campos_ajenos`."""
    m = _TURNO_KEY.match(js.texto(js.o(cama.get("ULTIMO_TURNO_KEY"), "")).strip())
    if m and not (ahora is not None and (m.group(1) > fechas.hoy(ahora) or fuera(cama, m.group(1), m.group(2), ahora))):
        return []
    return [k for k in ("ULT_COOP", "ULT_PS") if cama.get(k) not in ("", None)]


@config.una_lectura()
def campos_ajenos(camas: list, ahora=None) -> list:
    """Por cada cama, los campos del espejo que no son de quien la ocupa: los fechados fuera del rango y los que no llevan
    fecha si el paciente no tiene ningún registro propio en rango que los respalde. A lo más tres consultas en total."""
    salida = [espejo_fuera(c, ahora) for c in camas]
    dudas = {}   # pid -> [(índice, campo)]
    for i, c in enumerate(camas):
        pid = js.texto(js.o(c.get("PATIENT_ID"), ""))
        if config.es_verdadero(c.get("OCUPADA")) and piso(c, ahora) is None:   # como Diego: con o sin PATIENT_ID
            salida[i] += _sin_turno_propio(c, ahora)
        elif pid and config.es_verdadero(c.get("OCUPADA")):
            for campo in SIN_FECHA:
                if c.get(campo) not in ("", None):
                    dudas.setdefault(pid, []).append((i, campo))
    if not dudas:
        return salida

    def respaldados(filas, campo_de) -> None:
        for f in filas:
            pid = js.texto(f["PATIENT_ID"])
            if pid in dudas:
                dudas[pid] = [(i, campo) for i, campo in dudas[pid]
                              if not campo_de(f, campo) or fuera(camas[i], f.get("FECHA"), f.get("TURNO"), ahora)]

    def es_dinamo(f, campo) -> bool:
        if campo != "ULT_DINAMO":
            return False
        if "DATOS_JSON" in f:
            return _escala_del_celular(f) == "DINAMO"
        return f.get("ESCALA") == "DINAMO" and not config.es_verdadero(f.get("ANULADA"))

    respaldados(_propios("EVOLUCIONES", set(dudas), ("FECHA", "TURNO", *SIN_FECHA.values())),
                lambda f, campo: f.get(SIN_FECHA[campo]) not in ("", None))
    for hoja, columnas in (("EVALUACIONES", ("FECHA", "TURNO", "ESCALA", "ANULADA")),
                           ("KAPTUS_EVENTOS", ("FECHA", "TURNO", "CODIGO", "ESTADO", "DATOS_JSON"))):
        con_dinamo = {p for p, d in dudas.items() if any(campo == "ULT_DINAMO" for _, campo in d)}
        if con_dinamo:
            respaldados(_propios(hoja, con_dinamo, columnas), es_dinamo)
    for faltan in dudas.values():
        for i, campo in faltan:
            salida[i].append(campo)
    return salida


def espejos_vigentes(camas: list, ahora=None) -> list:
    return [{**c, **dict.fromkeys(campos, "")} if campos else c for c, campos in zip(camas, campos_ajenos(camas, ahora))]


@config.una_lectura()
def espejo_propio(cama: dict, pid, ahora) -> dict:
    """Los campos del espejo que cambian al rehacerlo desde lo propio en rango: las mediciones (EVALUACIONES) y, para
    cooperación y PS, las evoluciones. Lo que no tiene registro propio no se toca (de lo ajeno se ocupa la lectura) y un
    valor vigente más nuevo no retrocede. Se usa al corregir el ingreso."""
    from .evaluaciones import EVAL_SERIE, eval_del_episodio
    from .timeline import fecha_invalida
    cambios, vigente = {}, espejo_vigente({**cama, "OCUPADA": True}, ahora)
    for e in eval_del_episodio(pid):   # en orden: la última gana
        d = EVAL_SERIE.get(e.get("ESCALA"), {})
        if "ult" in d and not fuera(cama, e.get("FECHA"), e.get("TURNO"), ahora) and not fecha_invalida(_dia(e.get("FECHA")), ahora) \
                and not ("fecha" in d and _dia(vigente.get(d["fecha"])) > _dia(e.get("FECHA"))):
            cambios.update({d[k]: js.o(e.get(c), "") for k, c in (("ult", "TOTAL"), ("fecha", "FECHA"), ("firma", "FIRMA"))
                            if k in d})
    evos = _propios("EVOLUCIONES", {js.texto(pid)}, ("FECHA", "TURNO", "SED_COOPERACION", "VENT_PS")) if pid else []
    for e in sorted(evos, key=lambda e: _orden(_dia(e.get("FECHA")), e.get("TURNO"))):
        if not fuera(cama, e.get("FECHA"), e.get("TURNO"), ahora) and not fecha_invalida(_dia(e.get("FECHA")), ahora):
            cambios.update({k: e[SIN_FECHA[k]] for k in ("ULT_COOP", "ULT_PS") if e.get(SIN_FECHA[k]) not in ("", None)})
    return {k: v for k, v in cambios.items() if js.texto(js.o(cama.get(k), "")) != js.texto(v)}


@config.una_lectura()
def evaluaciones_que_salen(pid, antes: dict, despues: dict, ahora=None) -> list:
    """Las mediciones vigentes del episodio (del PC y del celular) que hoy están dentro y con el cambio quedarían fuera."""
    if piso(antes, ahora) == piso(despues, ahora) and _dia(antes.get("FECHA_EGRESO")) == _dia(despues.get("FECHA_EGRESO")) \
            and ingreso_de_coordinacion(antes) == ingreso_de_coordinacion(despues):
        return []
    from .evaluaciones import eval_del_episodio

    celular = [{**e, "ESCALA": _escala_del_celular(e)} for e in
               (_propios("KAPTUS_EVENTOS", {js.texto(pid)}, ("FECHA", "TURNO", "CODIGO", "ESTADO", "DATOS_JSON")) if pid else [])]
    return [e for e in eval_del_episodio(pid) + [e for e in celular if e["ESCALA"]] if fuera(despues, e.get("FECHA"), e.get("TURNO"), ahora)
            and not fuera(antes, e.get("FECHA"), e.get("TURNO"), ahora)]


def _dd(dia: str) -> str:
    return f"{dia[8:10]}-{dia[5:7]}-{dia[:4]}"


def motivo_fuera(episodio: dict, que: str, fecha, turno, cual: str) -> str:
    """El mensaje del rechazo, sin datos del paciente."""
    nombre = {"Dia": " (turno Día)", "Noche": " (turno Noche)"}.get(js.texto(turno or ""), "")
    cuando = _dd(_dia(fecha)) + nombre
    if cual == "despues" and not _dia(episodio.get("FECHA_EGRESO")):
        return f"{que} es del {cuando}, posterior al día de hoy. No se guardó nada: revisa la fecha del turno."
    if cual == "despues":
        return f"{que} es del {cuando}, posterior al egreso del paciente. No se guardó nada: revisa la fecha."
    desde = piso(episodio)
    return (f"{que} es del {cuando}, anterior al ingreso de este paciente (turno {'Noche' if desde[1] else 'Día'} del "
            f"{_dd(desde[0])}). No se guardó nada: revisa la fecha de la medición o la de ingreso.")


def motivo_que_salen(filas: list) -> str:
    lista = ", ".join(f"{js.texto(e.get('ESCALA'))} del {_dd(_dia(e.get('FECHA')))}" for e in filas[:5])
    resto = f" y {len(filas) - 5} más" if len(filas) > 5 else ""
    return (f"Con esa hora de ingreso, {len(filas)} evaluación(es) de este paciente quedarían fuera de su hospitalización: {lista}"
            f"{resto}. No se guardó nada: revisa la hora o corrige antes esas evaluaciones.")
