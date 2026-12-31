"""Vistas de la pantalla del RCE servida por Django (bloque 4a de la etapa 4; diseño 6.5).

GET  /rce/          la página de Diego + adaptador (CSP, X-Frame-Options, nosniff, no-store; deja la cookie CSRF)
POST /rce/ingreso   {correo, pin} → abre la sesión de pantalla (cookie HttpOnly) → {ok, correo, firma}
POST /rce/pin       {correo, pinTemporal, pinNuevo} → define el PIN con el PIN temporal de coordinación
POST /rce/codigo    {correo} → pide un código por correo para crear o recuperar la clave (MOVIL_CODIGO_CORREO)
POST /rce/clave     {correo, codigo, pinNuevo} → guarda la clave con ese código; no abre sesión
POST /rce/salir     cierra la sesión de este equipo («Cambiar de persona»)
POST /rce/uso       aviso de actividad (a lo más uno por minuto): mantiene viva la sesión mientras alguien toca

Las POST llevan CSRF (cabecera X-CSRFToken con el valor que trae la página), cuentan en el límite por origen de
/rce/api y nunca devuelven ni registran el PIN ni el token."""
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from movil import codigo, ingreso, puerta
from rce.api.vistas import OCUPADO, limite_por_origen
from rce.logica.kinesiologos import firma_de_email
from tens import reloj
from tens.vistas import _leer_cuerpo, origen_de

from . import pagina, sesion

MAX_CUERPO = 4096
SIN_CODIGO = "El código por correo no está disponible: pide un PIN temporal a Coordinación."
CREDENCIALES = "Correo o PIN incorrecto. Si nunca definiste tu PIN, pide uno temporal a coordinación."


def _err(mensaje: str, codigo: str, **extra) -> JsonResponse:
    return JsonResponse({"ok": False, "error": mensaje, "codigo": codigo, **extra})


def _no_instalada(motivo: str) -> HttpResponse:
    r = HttpResponse(f"La pantalla del RCE no está disponible en este servidor ({motivo}).", status=503,
                     content_type="text/plain; charset=utf-8")
    pagina.cabeceras(r)
    return r


def _segura(request) -> bool:
    return bool(getattr(settings, "SESSION_COOKIE_SECURE", False)) or request.is_secure()


@require_GET
@ensure_csrf_cookie
def pagina_rce(request):
    if not puerta.hay_base_clinica():
        return _no_instalada("sin base clínica")
    ahora = reloj.ahora()
    quien = None
    token = request.COOKIES.get(sesion.COOKIE)
    if token:
        correo, _ = sesion.revisar(token, ahora, uso=True)   # recargar la página es usarla
        firma = firma_de_email(correo) if correo else None
        quien = {"correo": correo, "firma": firma} if firma else None
    config = {"csrf": get_token(request), "sesion": quien, "minutosSinUso": sesion.MINUTOS_SIN_USO,
              "largoPin": ingreso.largo_minimo(),
              "soloLectura": bool(getattr(settings, "RCE_SOLO_LECTURA", False))}
    if codigo.activo():
        config["codigoCorreo"] = True   # apagado, la página sale igual que sin esto: la pantalla no ofrece la opción
    try:
        html = pagina.armar(config)
    except pagina.PantallaNoInstalada as e:
        return _no_instalada(str(e))
    r = HttpResponse(html, content_type="text/html; charset=utf-8")
    pagina.cabeceras(r)
    if token and quien is None:
        sesion.borrar_cookie(r)
    return r


def _entrada(request):
    """(cuerpo, ahora, origen) o la respuesta de rechazo."""
    if not puerta.hay_base_clinica():
        return None, _err("SIN_BASE_CLINICA", "INTERNO")
    ahora = reloj.ahora()
    origen = origen_de(request) or "?"
    if limite_por_origen(origen, ahora):
        return None, JsonResponse(OCUPADO)
    try:
        largo = int(request.META.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        largo = -1
    if largo < 0 or largo > MAX_CUERPO:
        return None, _err("La petición es demasiado grande.", "VALIDACION")
    cuerpo = _leer_cuerpo(request)
    if not isinstance(cuerpo, dict):
        return None, _err("Petición inválida.", "VALIDACION")
    return (cuerpo, ahora, origen), None


def _rechazo_de_ingreso(r: dict) -> JsonResponse:
    codigo = r.get("error")
    if codigo == "USUARIO_BLOQUEADO":
        return _err(f"Demasiados intentos fallidos: espera {r.get('minutos')} minutos.", "USUARIO_BLOQUEADO",
                    minutos=r.get("minutos"))
    if codigo == "OCUPADO_REINTENTAR":
        return _err("Demasiados intentos desde esta red: espera unos minutos.", "OCUPADO_REINTENTAR")
    if codigo == "PIN_DEMASIADO_CORTO":
        return _err(f"El PIN nuevo tiene que tener al menos {ingreso.largo_minimo()} caracteres.", "VALIDACION")
    # USUARIO_NO_ENCONTRADO, PIN_INCORRECTO, PIN_NO_DEFINIDO y PIN_ACTUAL_INCORRECTO dicen lo mismo: la pantalla no
    # revela qué correos existen ni cuáles tienen PIN.
    return _err(CREDENCIALES, "CREDENCIALES")


@require_POST
def ingreso_rce(request):
    entrada, rechazo = _entrada(request)
    if rechazo:
        return rechazo
    cuerpo, ahora, origen = entrada
    # Ingreso m4: la firma ACTIVA se exige antes de abrir la sesión, y la sesión nace ya marcada como de pantalla.
    r = ingreso.login({"correo": cuerpo.get("correo"), "pin": cuerpo.get("pin")}, ahora, origen=origen,
                      pantalla=True, admitir=firma_de_email)
    if r.get("error") == ingreso.SIN_PERMISO:
        return _err("Tu correo no está registrado como kinesiólogo activo del RCE.", "NO_AUTORIZADO")
    if not r.get("ok"):
        return _rechazo_de_ingreso(r)
    # Menor 3 de la revisión del PR #69: la firma que se entrega es la que `admitir` validó (una sola consulta).
    token, correo, firma = r["sesion"], r["correo"], r["admitido"]
    anterior = request.COOKIES.get(sesion.COOKIE)
    if anterior and anterior != token:
        sesion.cerrar(anterior)   # quien entra en este equipo cierra la sesión de quien estaba
    respuesta = JsonResponse({"ok": True, "correo": correo, "firma": firma})
    sesion.poner_cookie(respuesta, token, ingreso.fechas.fin_del_turno(ahora), _segura(request))
    return respuesta


@require_POST
def pin_rce(request):
    entrada, rechazo = _entrada(request)
    if rechazo:
        return rechazo
    cuerpo, ahora, origen = entrada
    r = ingreso.definir_pin({"correo": cuerpo.get("correo"), "pinActual": cuerpo.get("pinTemporal"),
                             "pinNuevo": cuerpo.get("pinNuevo")}, ahora, origen=origen, exigir_temporal=True)
    return JsonResponse({"ok": True}) if r.get("ok") else _rechazo_de_ingreso(r)


# «Olvidé mi contraseña»: las mismas acciones que usa la app (`movil/codigo.py`), con sus topes y sus rechazos.

def _rechazo_de_codigo(r: dict) -> JsonResponse:
    error = r.get("error")
    if error == "CORREO_INVALIDO":
        return _err("Escribe tu correo completo.", "VALIDACION")
    if error == "PIN_DEMASIADO_CORTO":
        return _err(f"La contraseña debe tener al menos {ingreso.largo_minimo()} caracteres.", "VALIDACION")
    if error == "CODIGO_INCORRECTO":
        return _err("El código no es correcto o ya venció. Pide otro.", "CODIGO_INCORRECTO")
    return _err("El servidor está ocupado o hubo demasiados intentos desde esta red: espera unos minutos.",
                "OCUPADO_REINTENTAR")


def _con_codigo(request, accion, campos: tuple) -> JsonResponse:
    if not codigo.activo():   # una página abierta desde antes de apagarlo
        return _err(SIN_CODIGO, "NO_DISPONIBLE")
    entrada, rechazo = _entrada(request)
    if rechazo:
        return rechazo
    cuerpo, ahora, origen = entrada
    r = accion({campo: cuerpo.get(campo) for campo in campos}, ahora, origen=origen)
    return JsonResponse({"ok": True}) if r.get("ok") else _rechazo_de_codigo(r)


@require_POST
def codigo_rce(request):
    return _con_codigo(request, codigo.pedir_codigo, ("correo",))


@require_POST
def clave_rce(request):
    return _con_codigo(request, codigo.definir_con_codigo, ("correo", "codigo", "pinNuevo"))


@require_POST
def salir_rce(request):
    sesion.cerrar(request.COOKIES.get(sesion.COOKIE))
    r = JsonResponse({"ok": True})
    sesion.borrar_cookie(r)
    return r


@require_POST
def uso_rce(request):
    ahora = reloj.ahora()
    if limite_por_origen(origen_de(request) or "?", ahora):
        return JsonResponse(OCUPADO)
    _, codigo = sesion.revisar(request.COOKIES.get(sesion.COOKIE), ahora, uso=True)
    return JsonResponse({"ok": True}) if codigo is None else JsonResponse(sesion.error(codigo))
