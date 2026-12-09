"""Punto de entrada HTTP: porta el doPost de Codigo.gs.

POST / y POST /exec (misma vista, sin CSRF): el cuerpo se lee como texto sea cual sea el Content-Type (la app
manda text/plain para evitar el preflight), siempre HTTP 200 con JSON. No se envuelve en transaction.atomic: el
candado vive en acceso.bajo_candado, que traduce «database is locked» en OCUPADO_REINTENTAR."""
import json
import logging

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from tens import ensayo, reloj
from tens.formato import largo_utf16
from tens.servicio import acceso
from tens.servicio import salud as salud_servicio
from tens.servicio.procesar import procesar

MAX_CARACTERES = 5_000_000
registro_log = logging.getLogger("tens")


def salud(request):
    estado = salud_servicio.estado(reloj.ahora())
    return JsonResponse(estado, status=200 if estado["ok"] else 503)


def origen_de(request) -> str:
    """IP del cliente para el límite de intentos (foco 3): con KAPTUS_IP_CABECERA vacío, REMOTE_ADDR; si no, el
    último valor de esa cabecera (el que añadió el proxy de confianza; los anteriores los puede falsear el
    cliente). Si la cabecera falta o viene vacía, REMOTE_ADDR."""
    cabecera = getattr(settings, "KAPTUS_IP_CABECERA", "") or ""
    if cabecera:
        valores = [v.strip() for v in str(request.META.get(cabecera, "")).split(",")]
        valores = [v for v in valores if v]
        if valores:
            return valores[-1]
    return str(request.META.get("REMOTE_ADDR") or "")


def _origen_permitido(request) -> "str | None":
    origenes = list(getattr(settings, "KAPTUS_ORIGENES", []) or [])
    if origenes == ["*"]:
        return "*"
    origen = request.headers.get("Origin")
    return origen if origen and origen in origenes else None


def _con_cors(request, respuesta):
    origen = _origen_permitido(request)
    if origen:
        respuesta["Access-Control-Allow-Origin"] = origen
        if origen != "*":
            respuesta["Vary"] = "Origin"
    return respuesta


def _json(request, cuerpo: dict) -> JsonResponse:
    return _con_cors(request, JsonResponse(cuerpo))


def _leer_cuerpo(request) -> object:
    """El cuerpo como objeto JSON, o None si no es un objeto (o pasa de 5 000 000 de unidades UTF-16, como .length de JS)."""
    try:
        crudo = request.body
    except RequestDataTooBig:
        return None
    if len(crudo) > MAX_CARACTERES * 4:  # un carácter UTF-8 pesa a lo más 4 bytes: ni se decodifica
        return None
    texto = crudo.decode("utf-8", errors="replace")
    if largo_utf16(texto) > MAX_CARACTERES:  # como .length de JS
        return None
    try:
        cuerpo = json.loads(texto)
    except (ValueError, RecursionError):  # texto roto o anidado sin fin
        return None
    return cuerpo if isinstance(cuerpo, dict) else None


@csrf_exempt  # foco 2: la app manda text/plain sin cookies; la protegen la llave y la sesión del cuerpo
def entrada(request):
    if request.method == "OPTIONS":
        r = _con_cors(request, HttpResponse(status=204))
        r["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        r["Access-Control-Allow-Headers"] = "Content-Type"
        r["Access-Control-Max-Age"] = "86400"
        return r
    if request.method != "POST":
        return _con_cors(request, HttpResponse(status=405, headers={"Allow": "POST, OPTIONS"}))
    try:
        cuerpo = _leer_cuerpo(request)
        if cuerpo is None:
            return _json(request, acceso.error("FORMATO"))
        ensayo.refrescar_si_toca()  # solo en modo de ensayo, como el disparador de un minuto
        # Sin IP conocida se cuenta igual, bajo un origen común: el límite nunca se apaga por falta de origen.
        return _json(request, procesar(cuerpo, reloj.ahora(), origen=origen_de(request) or "?"))
    except Exception:  # noqa: BLE001 — la traza va al log, nunca a la respuesta
        registro_log.exception("Kaptus TENS: error interno en el punto de entrada")
        return _json(request, acceso.error("INTERNO"))
