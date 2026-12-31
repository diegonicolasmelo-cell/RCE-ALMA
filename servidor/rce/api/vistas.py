"""POST /rce/api: la pantalla del RCE manda `{accion, datos, token}` y recibe `{ok, data}` o `{ok:false, error, codigo}`
(el mismo sobre que `google.script.run.api`), siempre con HTTP 200, como Apps Script.

El cuerpo se lee como texto sea cual sea el Content-Type. La sesión llega en la cookie HttpOnly de la pantalla servida
por Django (con CSRF; bloque 4a) o, en convivencia, como `token` del cuerpo (`token_de_la_peticion`). Sin la
base clínica (alias `rce`) responde SIN_BASE_CLINICA. Una excepción responde INTERNO sin detalle; al log va solo el
tipo. Un número que no es finito (NaN de JS) sale como null, igual que con JSON.stringify.

Revisión de seguridad del PR #44: antes de leer el cuerpo y de autenticar, (1) toda petición cuenta por origen con
la clave propia `rce:o:` y el umbral RCE_LIMITE_PETICIONES_ORIGEN (pasado, OCUPADO_REINTENTAR, como /movil/exec), y
(2) un cuerpo declarado de más de RCE_API_MAX_BYTES se rechaza sin leerlo (Django, por sí solo, leía hasta 20 MB).

Toda respuesta lleva `Cache-Control: no-store` (never_cache), como la página `/rce/`, y sale sin el correo de quien
escribió (`sin_correo_de_autor`)."""
import logging
import math

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from movil import puerta
from tens import reloj
from tens.vistas import _leer_cuerpo, origen_de

from rce.pantalla import sesion

from . import despachador, registro, solo_lectura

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


CORREO_DE_AUTOR = ("AUTOR_EMAIL", "autorEmail")


def sin_correo_de_autor(v):
    """Quita el correo de quien escribió de todo lo que va a la pantalla: la pantalla de Diego (v2/index.html, d15a990)
    no lo lee en ninguna parte (muestra la firma) y las escrituras lo toman de la sesión, nunca del cliente. Saca las
    claves CORREO_DE_AUTOR de todo objeto, y la columna AUTOR_EMAIL de las evoluciones en columnas de
    GET_HISTORIAL_UNIDAD (`evoCols` + una lista de valores por evolución; la pantalla las rearma por nombre). El correo
    propio de la sesión (`yo.email`, WHOAMI) va con otra clave y no se toca."""
    if isinstance(v, dict):
        cols = v.get("evoCols")
        if isinstance(cols, list) and "AUTOR_EMAIL" in cols and isinstance(v.get("porPid"), dict):
            i = cols.index("AUTOR_EMAIL")
            v = {**v, "evoCols": cols[:i] + cols[i + 1:], "porPid": {
                pid: ({**b, "evoluciones": [f[:i] + f[i + 1:] if isinstance(f, list) else f
                                            for f in b.get("evoluciones", [])]} if isinstance(b, dict) else b)
                for pid, b in v["porPid"].items()}}
        return {k: sin_correo_de_autor(x) for k, x in v.items() if k not in CORREO_DE_AUTOR}
    if isinstance(v, (list, tuple)):
        return [sin_correo_de_autor(x) for x in v]
    return v


def csrf_rechazado(request) -> bool:
    """La revisión CSRF de Django (cookie `csrftoken` + cabecera X-CSRFToken + Origin/Referer) sobre una vista exenta:
    solo se exige cuando la persona viene con la cookie de sesión de pantalla (bloque 4a)."""
    return CsrfViewMiddleware(lambda r: None).process_view(request, None, (), {}) is not None


PERSONA_DISTINTA = {"ok": False, "codigo": "PERSONA_DISTINTA",
                    "error": "Otra persona entró en este equipo desde otra pestaña: esta pestaña ya no es tuya. "
                             "Vuelve a ingresar tu PIN para seguir. No se guardó nada."}


def persona_distinta(request, correo: str, accion) -> bool:
    """Dos pestañas en el mismo equipo (arreglo A4; Ingreso m3 de la revisión del PR #64): la cookie es una sola por
    navegador, así que la pestaña A (de X) sigue abierta cuando en la pestaña B entra Y. La pantalla manda en
    `X-RCE-Persona` el correo de quien cree tener (codificado con encodeURIComponent); si no es el de la sesión, nada
    sale firmado por Y desde la pestaña de X. Sin la cabecera solo pasa una lectura (LECTURAS del interruptor)."""
    from urllib.parse import unquote
    cabecera = request.headers.get("X-RCE-Persona")
    if cabecera is None:
        return not solo_lectura.es_lectura(accion)
    return unquote(cabecera).strip().lower() != (correo or "").lower()


def token_de_la_peticion(request, cuerpo: dict, ahora) -> tuple:
    """(token, rechazo) de una petición a /rce/api (bloque 4a, «Pantalla del RCE servida por Django»):
    - con la cookie de pantalla: exige CSRF y que la sesión siga viva (15 minutos sin uso la cierran; la cabecera
      `X-RCE-Uso: 1` dice que hubo uso); el `token` del cuerpo se ignora;
    - sin cookie: el `token` del cuerpo (sesión del celular), solo con RCE_API_TOKEN_CUERPO encendido (apagado por
      defecto: revisión del PR #64, M1) y nunca una sesión de pantalla. Una acción pública (GET_LOGIN_INFO) pasa sin sesión."""
    cookie = request.COOKIES.get(sesion.COOKIE)
    if cookie:
        if csrf_rechazado(request):
            return None, {"ok": False, "error": "Falta la protección CSRF: recarga la página.", "codigo": "NO_AUTORIZADO"}
        correo, codigo = sesion.revisar(cookie, ahora, uso=request.headers.get("X-RCE-Uso") == "1")
        hallada = registro.buscar(cuerpo.get("accion"))
        if codigo is None:
            if not (hallada is not None and hallada.publica) and persona_distinta(request, correo, cuerpo.get("accion")):
                return None, PERSONA_DISTINTA
            return cookie, None
        return None, (None if hallada is not None and hallada.publica else sesion.error(codigo))
    token = cuerpo.get("token")
    if not getattr(settings, "RCE_API_TOKEN_CUERPO", False) or sesion.es_de_pantalla(token):
        token = None
    return token, None


@csrf_exempt
@never_cache   # datos clínicos: ninguna respuesta queda guardada en el navegador ni en un proxy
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
    ahora = reloj.ahora()
    token, rechazo = token_de_la_peticion(request, cuerpo, ahora)
    if rechazo:
        return JsonResponse(rechazo)
    de_pantalla = token is not None and token == request.COOKIES.get(sesion.COOKIE)
    try:
        r = despachador.api(cuerpo.get("accion"), cuerpo.get("datos"), token, ahora, origen=origen_de(request) or "?",
                            pantalla=de_pantalla)
    except Exception as e:  # noqa: BLE001 — ni traza ni datos a la respuesta
        registro_log.error("rce.api: error interno (%s)", type(e).__name__)
        r = {"ok": False, "error": "Error interno del servidor.", "codigo": "INTERNO"}
    return JsonResponse(a_json(sin_correo_de_autor(r)), json_dumps_params={"ensure_ascii": False, "allow_nan": False})
