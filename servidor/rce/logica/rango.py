"""El rango de hospitalización: ningún dato clínico de un paciente puede quedar fuera de él (regla de Manuel, 14-dic-2026).

Una sola definición, para quien escribe y para quien lee. Todo se compara por turno, no por hora:
- Piso: el turno en que ingresó. Con TS_INGRESO, su turno lógico (a las 02:00 del 5 es la Noche del 4). Solo con
  FECHA_INGRESO, ese día y además la Noche del anterior, porque no se sabe si ingresó de madrugada.
- Techo: con FECHA_EGRESO, la Noche de ese día. Sigue ingresado: la tolerancia hacia el futuro que ya existe
  (`timeline.fecha_invalida`).
- Sin fecha de ingreso legible no hay piso y no se bloquea nada: no se inventa uno.

El espejo de la cama (ULT_* con fecha y TS_DATOS_VA) se lee con `espejo_vigente`: un valor fechado fuera del rango es de otro paciente y
cuenta como vacío. Leer no escribe; quien limpia es `rce_limpiar_espejo`."""
from datetime import date, timedelta

from . import config, fechas, js

ESPEJO = (("ULT_MRC", "ULT_MRC_FECHA", "ULT_MRC_FIRMA"), ("ULT_FSS", "ULT_FSS_FECHA", "ULT_FSS_FIRMA"),
          ("ULT_PIM", "ULT_PIM_FECHA", "ULT_PIM_FIRMA"), ("TS_DATOS_VA", "TS_DATOS_VA"))   # (valor, fecha, firma)
# Lo que deja un episodio en la cama: un ingreso en una cama libre no lo hereda.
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


def piso(episodio: dict) -> "tuple | None":
    """(fecha, 0 Día | 1 Noche) del primer turno del episodio (fila de CAMAS_ESTADO o ARCHIVO_PACIENTES), o None."""
    dia = _dia(episodio.get("FECHA_INGRESO"))
    ts = js.texto(js.o(episodio.get("TS_INGRESO"), ""))
    solo_fecha = _orden(fechas.restar_dias(dia, 1), "Noche") if dia else None
    if not _dia(ts) or fechas.ms_de_ts(ts) is None:
        return solo_fecha
    t = fechas.turno_logico(ts[:10], ts[11:16])
    con_hora = _orden(t["FECHA"], t["TURNO"])
    if not dia or dia in (ts[:10], t["FECHA"]):
        return con_hora
    return min(con_hora, solo_fecha)   # no calzan (p. ej. hora puesta al guardar mucho después): la más temprana


def fuera(episodio: dict, fecha, turno=None) -> str:
    """'antes', 'despues' o '' (dentro, o no se puede saber). Sin `turno` basta con que algún turno de ese día sirva."""
    dia = _dia(fecha)
    if not dia:
        return ""
    desde, egreso = piso(episodio), _dia(episodio.get("FECHA_EGRESO"))
    if desde and _orden(dia, turno or "Noche") < desde:
        return "antes"
    if egreso and dia > egreso:
        return "despues"
    return ""


def espejo_fuera(cama: dict, ahora=None) -> list:
    """Los campos del espejo con algo escrito cuya fecha cae fuera del rango del paciente que ocupa la cama."""
    if not config.es_verdadero(cama.get("OCUPADA")) or piso(cama) is None:
        return []
    manana = (date.fromisoformat(fechas.hoy(ahora)) + timedelta(days=1)).isoformat() if ahora else "9999-12-31"
    campos = []
    for grupo in ESPEJO:
        dia = _dia(cama.get(grupo[1]))
        if dia and (fuera(cama, dia) or dia > manana):
            campos += [c for c in dict.fromkeys(grupo) if cama.get(c) not in ("", None)]
    return campos


def espejo_vigente(cama: dict, ahora) -> dict:
    """La misma cama, con los ULT_* fuera del rango vacíos. Devuelve otra si cambia algo; nunca escribe."""
    campos = espejo_fuera(cama, ahora)
    return {**cama, **dict.fromkeys(campos, "")} if campos else cama


def evaluaciones_que_salen(pid, antes: dict, despues: dict) -> list:
    """Las mediciones vigentes del episodio que hoy están dentro del rango y con el cambio quedarían fuera."""
    if piso(antes) == piso(despues) and _dia(antes.get("FECHA_EGRESO")) == _dia(despues.get("FECHA_EGRESO")):
        return []
    from .evaluaciones import eval_del_episodio

    return [e for e in eval_del_episodio(pid) if fuera(despues, e.get("FECHA"), e.get("TURNO"))
            and not fuera(antes, e.get("FECHA"), e.get("TURNO"))]


def _dd(dia: str) -> str:
    return f"{dia[8:10]}-{dia[5:7]}-{dia[:4]}"


def motivo_fuera(episodio: dict, que: str, fecha, turno, cual: str) -> str:
    """El mensaje del rechazo, sin datos del paciente."""
    nombre = {"Dia": " (turno Día)", "Noche": " (turno Noche)"}.get(js.texto(turno or ""), "")
    cuando = _dd(_dia(fecha)) + nombre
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
