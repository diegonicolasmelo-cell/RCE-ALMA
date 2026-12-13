"""GET|POST /movil/exec: la puerta del celular de kinesiología, con el transporte de `tens/vistas.py`.

El cuerpo se lee como texto sea cual sea el Content-Type (la app manda text/plain para evitar el preflight), sin
CSRF ni cookie, siempre HTTP 200 con JSON y las mismas cabeceras CORS que TENS (la app vive en GitHub Pages). Sin la
base clínica (alias `rce`, que hoy producción no tiene) responde SIN_BASE_CLINICA y nada más. Una excepción
responde ERROR_INTERNO sin detalle y deja en el log solo su tipo y la acción (nunca datos del pedido)."""
import logging

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from tens import reloj
from tens.vistas import _con_cors, _leer_cuerpo, origen_de

from . import llaves, puerta

registro_log = logging.getLogger("movil")


def _json(request, cuerpo: dict) -> JsonResponse:
    return _con_cors(request, JsonResponse(cuerpo))


@csrf_exempt  # la app manda text/plain sin cookies; la protegen la llave (y la sesión) del cuerpo
def exec_(request):
    if request.method == "OPTIONS":
        r = _con_cors(request, HttpResponse(status=204))
        r["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        r["Access-Control-Allow-Headers"] = "Content-Type"
        r["Access-Control-Max-Age"] = "86400"
        return r
    if request.method not in ("GET", "POST"):
        return _con_cors(request, HttpResponse(status=405, headers={"Allow": "GET, POST, OPTIONS"}))
    if not puerta.hay_base_clinica():
        # Revisión m3: solo quien trae una llave válida (o, con MOVIL_SIN_LLAVE, la app sin llave) sabe que falta la
        # base clínica.
        cuerpo = request.GET if request.method == "GET" else _leer_cuerpo(request)
        token = cuerpo.get("token") if hasattr(cuerpo, "get") else False   # un cuerpo ilegible no es «sin llave»
        con_llave = llaves.atiende_app(token) or llaves.de_estacion(token)
        return _json(request, {"ok": False, "error": "SIN_BASE_CLINICA" if con_llave else "PUERTA_CERRADA"})
    accion = "GET"
    try:
        ahora = reloj.ahora()
        origen = origen_de(request) or "?"
        cortada = puerta.limite_por_origen(origen, ahora)
        if cortada:
            return _json(request, cortada)
        if request.method == "GET":
            return _json(request, puerta.procesar_get(request.GET.dict(), ahora))
        cuerpo = _leer_cuerpo(request)
        if isinstance(cuerpo, dict):
            accion = cuerpo.get("accion") if cuerpo.get("accion") in puerta.ACCIONES else "otra"
        # Sin IP conocida se cuenta igual, bajo un origen común: el límite nunca se apaga por falta de origen.
        return _json(request, puerta.procesar_post(cuerpo, ahora, origen=origen))
    except Exception as e:  # noqa: BLE001 — ni traza ni datos a la respuesta; al log, solo el tipo y la acción
        registro_log.error("movil: error interno en %s (%s)", accion, type(e).__name__)
        return _json(request, {"ok": False, "error": "ERROR_INTERNO"})
