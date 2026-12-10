"""POST /rce/api: la pantalla del RCE manda `{accion, datos, token}` y recibe `{ok, data}` o `{ok:false, error, codigo}`
(el mismo sobre que `google.script.run.api`), siempre con HTTP 200, como Apps Script.

El cuerpo se lee como texto sea cual sea el Content-Type, sin CSRF ni cookie (la protege la sesión del cuerpo). Sin la
base clínica (alias `rce`) responde SIN_BASE_CLINICA. Una excepción responde INTERNO sin detalle; al log va solo el
tipo. Un número que no es finito (NaN de JS) sale como null, igual que con JSON.stringify.

Revisión de seguridad del PR #44: antes de leer el cuerpo y de autenticar, (1) toda petición cuenta por origen con
la clave propia `rce:o:` y el umbral RCE_LIMITE_PETICIONES_ORIGEN (pasado, OCUPADO_REINTENTAR, como /movil/exec), y
(2) un cuerpo declarado de más de RCE_API_MAX_BYTES se rechaza sin leerlo (Django, por sí solo, leía hasta 20 MB)."""
import logging
import math

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from movil import puerta
from tens import reloj
from tens.vistas import _leer_cuerpo, origen_de

from . import despachador

registro_log = logging.getLogger("rce")

OCUPADO = {"ok": False, "error": "Hay muchas peticiones desde esta red: reintenta en un minuto.", "codigo": "OCUPADO_REINTENTAR"}
DEMASIADO_GRANDE = {"ok": False, "error": "La petición es demasiado grande.", "codigo": "VALIDACION"}


def limite_por_origen(origen: str, ahora) -> bool:
    """¿Se pasó este origen de RCE_LIMITE_PETICIONES_ORIGEN? Cuenta la petición también cuando la corta (como
    `movil.puerta.limite_por_origen`). Con la base ocupada no corta: el límite no debe tumbar la pantalla."""
    from tens.servicio import acceso, limite
    ahora = acceso.a_ms(ahora)

    def dentro():
        limite.limpiar(ahora)
        clave = limite.clave("rce:o:", origen)
        maximo, ventana = settings.RCE_LIMITE_PETICIONES_ORIGEN
        cortar = limite.excedido(clave, ahora, maximo, ventana)
        limite.anotar(clave, ahora)
        return cortar

    return acceso.bajo_candado(dentro) is True


def _largo_declarado(request) -> int:
    try:
        return int(request.META.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        return -1


def a_json(v):
    """Lo que haría JSON.stringify: NaN e Infinity → null."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: a_json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [a_json(x) for x in v]
    return v


@csrf_exempt
def api(request):
    if request.method != "POST":
        return HttpResponse(status=405, headers={"Allow": "POST"})
    if not puerta.hay_base_clinica():
        return JsonResponse({"ok": False, "error": "SIN_BASE_CLINICA", "codigo": "INTERNO"})
    if limite_por_origen(origen_de(request) or "?", reloj.ahora()):
        return JsonResponse(OCUPADO)
    largo = _largo_declarado(request)
    if largo < 0 or largo > settings.RCE_API_MAX_BYTES:
        return JsonResponse(DEMASIADO_GRANDE)
    cuerpo = _leer_cuerpo(request)
    if not isinstance(cuerpo, dict):
        return JsonResponse({"ok": False, "error": "Petición inválida.", "codigo": "VALIDACION"})
    try:
        r = despachador.api(cuerpo.get("accion"), cuerpo.get("datos"), cuerpo.get("token"), reloj.ahora(),
                            origen=origen_de(request) or "?")
    except Exception as e:  # noqa: BLE001 — ni traza ni datos a la respuesta
        registro_log.error("rce.api: error interno (%s)", type(e).__name__)
        r = {"ok": False, "error": "Error interno del servidor.", "codigo": "INTERNO"}
    return JsonResponse(a_json(r), json_dumps_params={"ensure_ascii": False, "allow_nan": False})
