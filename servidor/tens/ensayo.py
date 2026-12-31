"""Modo de ensayo: lo mismo que scripts/tens-servidor-ensayo.cjs, para comparar este servidor con Logica.gs.

Solo con KAPTUS_ENSAYO encendido (si no, las rutas responden 404). Rutas de control:
  POST /_ensayo/censo         {filas:[{pid,cama,ingreso,sexo,edad}]}  reemplaza el censo de origen (CensoEnsayo)
  POST /_ensayo/reloj         {iso:"..."} fija la hora del servidor (sigue corriendo desde ahí); {iso:null} la real
  POST /_ensayo/apagar-censo  {apagado?:boolean} simula el RCE caído (por defecto true)
  GET  /_ensayo/registros     los registros guardados (sin archivados), como la hoja REGISTROS
  GET  /_ensayo/pertenencias  la hoja PERTENENCIAS (con el correo del autor, que no va a los teléfonos)

Como el disparador de un minuto, el censo se refresca desde CensoEnsayo al atender una petición si pasaron más
de 60 s (de reloj real, como setInterval) desde el último refresco y no está apagado.
Solo datos ficticios: tres personas de ensayo y seis camas pid-01…pid-06.
"""
import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from tens import reloj
from tens.formato import es_numero, iso, leer_iso
from tens.logica.censo import paciente_desde_fila
from tens.models import CensoEnsayo, Persona, Registro
from tens.servicio import acceso, censo, coordinacion

PIN_ENSAYO = "1234"
CADA_SEGUNDOS = 60
PERSONAS = [
    {"correo": "tens1@ensayo.cl", "nombre": "TENS Uno (ensayo)", "turno": "T1", "rol": "TENS", "estado": "ACTIVA"},
    {"correo": "tens2@ensayo.cl", "nombre": "TENS Dos (ensayo)", "turno": "T2", "rol": "TENS", "estado": "ACTIVA"},
    {"correo": "tens3@ensayo.cl", "nombre": "TENS Tres (ensayo)", "turno": "T3", "rol": "TENS", "estado": "ACTIVA"},
]
# (pid, cama, días antes, hora local, sexo, edad), como censoInicial() del servidor de ensayo.
CAMAS = [("pid-01", 1, 3, 10, "F", 67), ("pid-02", 2, 2, 15, "M", 54), ("pid-03", 3, 5, 9, "M", 71),
         ("pid-04", 4, 1, 22, "F", 38), ("pid-05", 5, 7, 11, "F", 82), ("pid-06", 6, 0, 3, "M", 45)]

_monotono = time.monotonic
_apagado = False
_ultimo_refresco: "float | None" = None


def activo() -> bool:
    return bool(getattr(settings, "KAPTUS_ENSAYO", False))


def reiniciar() -> None:
    """Estado inicial del modo de ensayo (censo encendido, sin refresco registrado)."""
    global _apagado, _ultimo_refresco
    _apagado = False
    _ultimo_refresco = None


def marcar_refresco() -> None:
    global _ultimo_refresco
    _ultimo_refresco = _monotono()


# ---------------------------------------------------------------------------
# Censo de origen
# ---------------------------------------------------------------------------

def censo_inicial(ahora: datetime, zona: str) -> list:
    """censoInicial(): ingreso = día local de `ahora` menos n días, a la hora h (new Date(y, m, d - n, h))."""
    z = ZoneInfo(zona)
    local = ahora.astimezone(z)

    def dia(n, h):  # la resta de días respeta la hora de pared, como el constructor de Date
        return iso(datetime(local.year, local.month, local.day, h, tzinfo=z) - timedelta(days=n))

    return [{"pid": pid, "cama": cama, "ingreso": dia(n, h), "sexo": sexo, "edad": edad}
            for pid, cama, n, h, sexo, edad in CAMAS]


def _origen_guardable(filas: object) -> "list | None":
    """Las filas como CensoEnsayo, o None si alguna no tiene la forma que tensRefrescarCenso acepta (o repite pid).
    El servidor de Node guarda el origen tal cual; aquí la tabla tiene tipos, así que un origen malo no se guarda."""
    if not isinstance(filas, list):
        return None
    salida, vistos = [], set()
    for f in filas:
        p = paciente_desde_fila(f, "")
        if p is None or p["pid"] in vistos:
            return None
        vistos.add(p["pid"])
        edad = f.get("edad")
        salida.append(CensoEnsayo(pid=p["pid"], cama=p["cama"], ingreso=leer_iso(p["ingreso"]), sexo=p["sexo"],
                                  edad=edad if es_numero(edad) else None))
    return salida


def _guardar_origen(filas: list) -> None:
    with transaction.atomic():
        CensoEnsayo.objects.all().delete()
        CensoEnsayo.objects.bulk_create(filas)


def refrescar() -> dict:
    """refrescarCenso() del servidor de ensayo: CENSO_APAGADO, o censo.refrescar desde el origen de `origenCenso`
    (CensoEnsayo por defecto; CAMAS_ESTADO con origenCenso=RCE)."""
    if _apagado:
        return {"ok": False, "error": "CENSO_APAGADO"}
    marcar_refresco()
    return censo.refrescar_desde_origen(reloj.ahora())


def refrescar_si_toca() -> None:
    """Al atender una petición: refresca si pasaron más de 60 s desde el último refresco y no está apagado."""
    if not activo() or _apagado:
        return
    if _ultimo_refresco is None:
        marcar_refresco()
        return
    if _monotono() - _ultimo_refresco > CADA_SEGUNDOS:
        refrescar()


def reemplazar_censo(filas: list) -> dict:
    """POST /_ensayo/censo: reemplaza el origen y refresca (o CENSO_APAGADO, con el origen ya cambiado)."""
    guardable = _origen_guardable(filas)
    if _apagado:
        if guardable is not None:
            _guardar_origen(guardable)
        return {"ok": False, "error": "CENSO_APAGADO"}
    marcar_refresco()
    r = censo.refrescar(reloj.ahora(), filas)
    if r.get("ok") and guardable is not None:
        _guardar_origen(guardable)
    return r


# ---------------------------------------------------------------------------
# Siembra (preparar() del servidor de ensayo)
# ---------------------------------------------------------------------------

def sembrar() -> None:
    """Tres personas activadas con PIN 1234 y seis camas, como preparar(). Requiere una base vacía."""
    ahora = reloj.ahora()
    for datos in PERSONAS:
        Persona.objects.create(**datos)
    _guardar_origen(_origen_guardable(censo_inicial(ahora, settings.KAPTUS_ZONA)))
    r = refrescar()
    if not r.get("ok"):
        raise RuntimeError("No se pudo sembrar el censo de ensayo.")
    for datos in PERSONAS:
        codigo = coordinacion.codigo_activacion(datos["correo"], ahora)
        r = acceso.activar({"accion": "activar", "correo": datos["correo"], "codigo": codigo, "pin": PIN_ENSAYO},
                           ahora)
        if not r.get("ok"):
            raise RuntimeError("No se pudo activar una persona de ensayo.")


# ---------------------------------------------------------------------------
# Vistas de control
# ---------------------------------------------------------------------------

def _responder(estado: int, cuerpo: "dict | None") -> HttpResponse:
    r = HttpResponse(status=estado) if cuerpo is None else JsonResponse(cuerpo, status=estado)
    r["Access-Control-Allow-Origin"] = "*"
    r["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    r["Access-Control-Allow-Headers"] = "Content-Type"
    return r


def _ruta() -> HttpResponse:
    return _responder(404, {"ok": False, "error": "RUTA"})


def _cuerpo(request) -> object:
    """Como json() del servidor de ensayo: vacío → {}; texto roto → None."""
    texto = request.body.decode("utf-8", errors="replace")
    if not texto:
        return {}
    try:
        return json.loads(texto)
    except (ValueError, RecursionError):
        return None


def _control(hacer, metodo="POST"):
    @csrf_exempt
    def vista(request):
        if not activo():
            raise Http404()
        try:
            if request.method == "OPTIONS":
                return _responder(204, None)
            if request.method != metodo:
                return _ruta()
            if metodo == "GET":
                return hacer(None)
            cuerpo = _cuerpo(request)
            if not isinstance(cuerpo, dict):
                return _responder(200, {"ok": False, "error": "FORMATO"})
            return hacer(cuerpo)
        except Exception:  # noqa: BLE001 — como el catch del servidor de ensayo
            return _responder(200, {"ok": False, "error": "INTERNO"})

    return vista


def _censo(cuerpo):
    if not isinstance(cuerpo.get("filas"), list):
        return _responder(400, {"ok": False, "error": "FORMATO"})
    return _responder(200, reemplazar_censo(cuerpo["filas"]))


def _reloj(cuerpo):
    if not reloj.fijar(cuerpo.get("iso")):
        return _responder(400, {"ok": False, "error": "FORMATO"})
    return _responder(200, {"ok": True, "servidorEn": iso(reloj.ahora())})


def _apagar(cuerpo):
    global _apagado
    _apagado = cuerpo.get("apagado") is not False
    if not _apagado:
        refrescar()
    return _responder(200, {"ok": True, "apagado": _apagado})


def _registros(_):
    from tens.formato import registro_a_json

    filas = Registro.objects.filter(archivado_en__isnull=True).order_by("cursor_en", "id")
    return _responder(200, {"ok": True, "registros": [registro_a_json(f) for f in filas]})


def _pertenencias(_):
    from tens.servicio import pertenencias

    return _responder(200, {"ok": True, "pertenencias": pertenencias.todas()})


vista_censo = _control(_censo)
vista_reloj = _control(_reloj)
vista_apagar_censo = _control(_apagar)
vista_registros = _control(_registros, metodo="GET")
vista_pertenencias = _control(_pertenencias, metodo="GET")
