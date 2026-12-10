"""Fechas y turnos como los escribe el RCE (porte de infra_fechas.gs).

Las fechas son texto `yyyy-MM-dd` y los momentos `yyyy-MM-dd HH:mm` en la zona de CONFIG `TIMEZONE`
(America/Santiago); se comparan como texto. Nada lee el reloj: quien llama pasa `ahora` (un datetime con zona,
de `tens.reloj.ahora()` en la vista)."""
import math
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import config, js

# Zona del proyecto de Apps Script (appsscript.json): la que usa `new Date('…T00:00:00')` en diasEntre.
ZONA_SCRIPT = ZoneInfo("America/Santiago")
_TS = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})")
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def zona() -> ZoneInfo:
    """_tz(): CONFIG TIMEZONE (America/Santiago por defecto)."""
    try:
        return ZoneInfo(config.valor("TIMEZONE", "America/Santiago") or "America/Santiago")
    except (ValueError, KeyError):
        return ZoneInfo("America/Santiago")


def _local(ahora: datetime, z: "ZoneInfo | None") -> datetime:
    return ahora.astimezone(z or zona())


def hoy(ahora: datetime, z: "ZoneInfo | None" = None) -> str:
    """hoyISO()."""
    return _local(ahora, z).strftime("%Y-%m-%d")


def ahora_ts(ahora: datetime, z: "ZoneInfo | None" = None) -> str:
    """ahoraTS(): 'yyyy-MM-dd HH:mm:ss'."""
    return _local(ahora, z).strftime("%Y-%m-%d %H:%M:%S")


def hora(ahora: datetime, z: "ZoneInfo | None" = None) -> str:
    """_horaAhora(): 'HH:mm'."""
    return _local(ahora, z).strftime("%H:%M")


def ts(ahora: datetime, z: "ZoneInfo | None" = None) -> str:
    """_tsAhora(): 'yyyy-MM-dd HH:mm'."""
    return _local(ahora, z).strftime("%Y-%m-%d %H:%M")


def hora_valida(h) -> str:
    """_horaValida: 'HH:mm' recortado a 5 caracteres, o '' si no es una hora."""
    s = js.recortar("" if h is None else js.texto(h))[:5]
    return s if _HORA.match(s) else ""


def _fecha(texto) -> "date | None":
    s = js.texto(texto)[:10]
    if not _FECHA.match(s):
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def restar_dias(fecha_iso, n) -> str:
    """_restarDias: fecha menos n días (n negativo suma). Si la fecha no se puede leer, la devuelve tal cual."""
    d = _fecha(fecha_iso)
    if d is None:
        return fecha_iso
    return (d - timedelta(days=js.entero(n) or 0)).isoformat()


def turno_logico(fecha, hora_) -> dict:
    """turnoLogicoServidor: el turno al que pertenece un momento. Cortes de CONFIG TURNO_DIA_INICIO (9) y
    TURNO_NOCHE_INICIO (21): la madrugada antes del inicio del día es la Noche del día anterior."""
    dia = js.entero(config.valor("TURNO_DIA_INICIO", "9")) or 9
    noche = js.entero(config.valor("TURNO_NOCHE_INICIO", "21")) or 21
    h = js.entero(js.texto(js.o(hora_, "00:00"))[:2]) or 0
    f = js.texto(js.o(fecha, ""))[:10]
    if dia <= h < noche:
        turno = "Dia"
    else:
        turno = "Noche"
        if h < dia:
            f = restar_dias(f, 1)
    return {"FECHA": f, "TURNO": turno, "TURNO_KEY": f + "-" + turno}


def ts_inicio_turno(fecha_iso, turno) -> str:
    """_tsInicioTurno: 'yyyy-MM-dd HH:00' de la hora en que parte ese turno ('' sin fecha)."""
    f = js.texto(js.o(fecha_iso, ""))[:10]
    if not f:
        return ""
    dia = js.entero(config.valor("TURNO_DIA_INICIO", "9")) or 9
    noche = js.entero(config.valor("TURNO_NOCHE_INICIO", "21")) or 21
    h = noche if js.texto(turno) == "Noche" else dia
    return f"{f} {h:02d}:00"


def fin_del_turno(ahora: datetime) -> datetime:
    """Cuándo termina el turno en curso (próximo corte; como `_pulseTurnoVigente`): un datetime con zona."""
    z = zona()
    t = turno_logico(hoy(ahora, z), hora(ahora, z))
    if t["TURNO"] == "Dia":
        vence = ts_inicio_turno(t["FECHA"], "Noche")
    else:
        vence = ts_inicio_turno(restar_dias(t["FECHA"], -1), "Dia")
    return datetime.strptime(vence, "%Y-%m-%d %H:%M").replace(tzinfo=z)


def ms_de_ts(texto) -> "int | None":
    """_msDeTS: 'yyyy-MM-dd HH:mm' (o con T) → milisegundos tomando la hora como UTC; None si no calza."""
    m = _TS.match(js.texto(js.o(texto, "")))
    if not m:
        return None
    a, me, d, h, mi = (int(x) for x in m.groups())
    try:
        momento = datetime(a, me, d, tzinfo=timezone.utc) + timedelta(hours=h, minutes=mi)
    except ValueError:
        return None
    return int(momento.timestamp() * 1000)


def horas_entre_ts(desde, hasta):
    """_horasEntreTS: horas entre dos momentos, con un decimal; '' si no se puede o si `hasta` es anterior."""
    a, b = ms_de_ts(desde), ms_de_ts(hasta)
    if a is None or b is None or b < a:
        return ""
    horas = math.floor((b - a) / 36e5 * 10 + 0.5) / 10  # Math.round de JS: .5 sube
    return int(horas) if horas.is_integer() else horas


def dias_entre(desde_iso, hasta_iso):
    """diasEntre: días completos entre dos fechas (0 si alguna falta o si la segunda es anterior). Como en JS, cada
    fecha es la medianoche en la zona del proyecto y una fecha que no se puede leer da NaN."""
    if not js.verdad(desde_iso) or not js.verdad(hasta_iso):
        return 0
    d1, d2 = _fecha(desde_iso), _fecha(hasta_iso)
    if d1 is None or d2 is None:
        return math.nan
    ms = (datetime(d2.year, d2.month, d2.day, tzinfo=ZONA_SCRIPT).timestamp()
          - datetime(d1.year, d1.month, d1.day, tzinfo=ZONA_SCRIPT).timestamp()) * 1000
    return 0 if ms < 0 else math.floor(ms / 86400000)
