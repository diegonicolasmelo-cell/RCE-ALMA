"""POST /rce/api: la pantalla del RCE manda `{accion, datos, token}` y recibe `{ok, data}` o `{ok:false, error, codigo}`
(el mismo sobre que `google.script.run.api`), siempre con HTTP 200, como Apps Script.

El cuerpo se lee como texto sea cual sea el Content-Type, sin CSRF ni cookie (la protege la sesión del cuerpo). Sin la
base clínica (alias `rce`) responde SIN_BASE_CLINICA. Una excepción responde INTERNO sin detalle; al log va solo el
tipo. Un número que no es finito (NaN de JS) sale como null, igual que con JSON.stringify."""
import logging
import math

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from movil import puerta
from tens import reloj
from tens.vistas import _leer_cuerpo, origen_de

from . import despachador

registro_log = logging.getLogger("rce")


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
