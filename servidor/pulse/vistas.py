"""/pulse/exec: Pulse está retirado (decisión de Manuel, 10-dic-2026). La dirección existe solo para que un cliente
viejo reciba un error claro: toda petición, con cualquier método, responde HTTP 200 con
{"ok": false, "error": "PUERTA_CERRADA"} sin leer el cuerpo, sin tocar la base y sin registrar nada."""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

PUERTA_CERRADA = {"ok": False, "error": "PUERTA_CERRADA"}


@csrf_exempt  # no hay cookie ni sesión que proteger: la respuesta es siempre la misma
def exec_(request):
    return JsonResponse(dict(PUERTA_CERRADA))
