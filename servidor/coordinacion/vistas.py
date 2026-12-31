"""Pantalla de coordinación: inicio de sesión en dos pasos (correo + contraseña, luego código TOTP) e invitación.

Sin JavaScript; toda acción es POST con CSRF. Las páginas llevan `Cache-Control: no-store`. Nunca se registra ni
se audita una contraseña ni un código (ver coordinacion/cuentas.py)."""
import re
from base64 import b32encode

import segno
from django.conf import settings
from django.contrib.auth import authenticate, login as auth_login, logout
from django.contrib import messages
from django.db import Error as ErrorDeBase
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_http_methods, require_POST
from django_otp import login as otp_login, verify_token
from django_otp.plugins.otp_totp.models import TOTPDevice

from coordinacion import cuentas, usuarios as servicio_usuarios
from coordinacion.formularios import (AltaFormulario, CodigoFormulario, EdicionFormulario, EntrarFormulario,
                                      EscrituraFormulario, InvitacionFormulario, MAX_TEXTO_CENSO, UsuarioFormulario,
                                      filas_de_texto)
from coordinacion.permisos import ENTRAR, SEGUNDO_FACTOR, coordinacion_requerida, verificado
from movil import codigo as codigo_correo
from tens import reloj
from tens.models import Paciente, Persona
from tens.servicio import config, coordinacion
from tens.vistas import origen_de

INICIO = "/coordinacion/"
TOKEN = re.compile(r"[A-Za-z0-9_-]{20,100}")
DEMASIADOS = "Demasiados intentos. Espera 15 minutos antes de volver a intentar."
OCUPADO = "El servicio está ocupado. Intenta de nuevo en unos segundos."


def _pagina(request, plantilla, contexto, status=200):
    r = render(request, plantilla, contexto, status=status)
    r["Cache-Control"] = "no-store"
    return r


def _origen(request) -> str:
    return origen_de(request) or "?"


@require_http_methods(["GET", "POST"])
def entrar(request):
    if verificado(request.user):
        return redirect(INICIO)
    formulario = EntrarFormulario(request.POST or None)
    error = ""
    if request.method == "POST":
        error = "Correo o contraseña incorrectos."
        if formulario.is_valid():
            correo = cuentas.normalizar(formulario.cleaned_data["correo"])
            origen, ahora = _origen(request), reloj.ahora()
            try:
                if cuentas.cortado(correo, origen, ahora):
                    error = DEMASIADOS
                else:
                    usuario = authenticate(request, username=correo,
                                           password=formulario.cleaned_data["contrasena"])
                    if usuario is None:
                        cuentas.fallo(correo, origen, ahora, "contraseña")
                    else:
                        auth_login(request, usuario)
                        return redirect(SEGUNDO_FACTOR)
            except cuentas.Ocupado:
                error = OCUPADO
        formulario = EntrarFormulario(initial={"correo": request.POST.get("correo", "")[:254]})
    return _pagina(request, "coordinacion/entrar.html", {"formulario": formulario, "error": error})


@require_http_methods(["GET", "POST"])
def segundo_factor(request):
    usuario = request.user
    if not usuario.is_authenticated:
        return redirect(ENTRAR)
    if verificado(usuario):
        return redirect(INICIO)
    dispositivo = TOTPDevice.objects.filter(user=usuario, confirmed=True).order_by("id").first()
    formulario = CodigoFormulario(request.POST or None)
    error = ""
    if dispositivo is None:
        error = "Esta cuenta no tiene segundo factor. Pide una invitación nueva."
    elif request.method == "POST":
        error = "Código incorrecto."
        correo, origen, ahora = usuario.get_username(), _origen(request), reloj.ahora()
        try:
            if cuentas.cortado(correo, origen, ahora):
                error = DEMASIADOS
            elif formulario.is_valid() and (d := verify_token(usuario, dispositivo.persistent_id,
                                                              formulario.cleaned_data["codigo"])):
                otp_login(request, d)
                request.session.cycle_key()
                cuentas.entro(correo, origen, ahora)
                return redirect(INICIO)
            else:
                cuentas.fallo(correo, origen, ahora, "código")
        except cuentas.Ocupado:
            error = OCUPADO
        formulario = CodigoFormulario()
    return _pagina(request, "coordinacion/segundo_factor.html",
                   {"formulario": formulario, "error": error, "con_dispositivo": dispositivo is not None})


@require_POST
def salir(request):
    logout(request)
    return redirect(ENTRAR)


ERRORES_PERSONA = {
    "CORREO_REPETIDO": "Ya existe una persona con ese correo.",
    "ROL": "El rol debe ser TENS o COORDINACION.",
    "TURNO": "El turno debe ser T1, T2, T3 o T4.",
    "FORMATO": "Revisa el correo y el nombre (el nombre no puede quedar vacío).",
}


def _quien(request) -> str:
    return request.user.get_username()


def _persona_o_404(id) -> Persona:
    return get_object_or_404(Persona, pk=id)


@coordinacion_requerida
@require_http_methods(["GET", "POST"])
def inicio(request):
    """Dotación: lista (sin PIN, huellas ni códigos) y alta de personas."""
    formulario = AltaFormulario(request.POST or None) if request.method == "POST" else AltaFormulario()
    if request.method == "POST":
        if formulario.is_valid():
            d = formulario.cleaned_data
            r = coordinacion.alta_persona(d["correo"], d["nombre"], d["turno"], d["rol"], _quien(request))
            if isinstance(r, str):
                messages.error(request, ERRORES_PERSONA.get(r, "No se pudo dar de alta."))
            else:
                messages.success(request, "Persona dada de alta. Emite su código de activación para que defina su PIN.")
                return redirect(f"/coordinacion/persona/{r.pk}")
        else:
            messages.error(request, ERRORES_PERSONA["FORMATO"])
    personas = Persona.objects.order_by("nombre", "correo")
    filas = [{"p": p, "con_pin": bool(p.pin), "desactivada": p.estado == "DESACTIVADA"} for p in personas]
    return _pagina(request, "coordinacion/dotacion.html",
                   {"filas": filas, "formulario": formulario, "seccion": "dotacion"})


ERRORES_USUARIO = {
    "CORREO": "Revisa el correo: no parece válido.",
    "NOMBRE": "Escribe nombre y apellido, sin números ni símbolos.",
    "ROL": "Elige un rol de la lista.",
    "TURNO": "Elige un turno de la lista.",
    "CORREO_REPETIDO": "Ya existe un usuario con ese correo.",
    "FIRMA_USADA": "Esa firma ya la usa otra persona. Agrega el segundo apellido.",
    "OCUPADO": OCUPADO,
    "NO_GUARDADO": "No se guardó nada. Intenta de nuevo; si se repite, avísale a Manuel.",
}


def _mensaje_usuario(alta) -> str:
    """El texto que se le envía a la persona. Sin claves: la contraseña la crea ella con el código por correo."""
    base = (settings.KAPTUS_URL_PUBLICA or "").rstrip("/")
    texto = (f"Hola {alta.nombre}. Ya tienes cuenta en Kaptus. Entra a {base}/app/, toca «Es mi primera vez» y escribe este "
             f"correo: {alta.correo}. Te llegará un código para crear tu contraseña. Si no lo ves, revisa el spam.")
    if alta.rol == servicio_usuarios.KINE:
        texto += f" Con la misma contraseña entras en el PC: {base}/rce/"
    return texto


@coordinacion_requerida
@require_http_methods(["GET", "POST"])
def usuarios(request):
    """Usuarios de Kaptus: lista y alta en dos pasos. «Revisar» no guarda; «Crear usuario» vuelve a validar todo."""
    contexto = {"seccion": "usuarios", "roles": servicio_usuarios.ROLES.items(), "turnos": servicio_usuarios.TURNOS,
                "datos": {}}
    if request.method == "POST":
        formulario = UsuarioFormulario(request.POST)
        formulario.is_valid()   # un campo demasiado largo falta en `cleaned_data` y lo rechaza el servicio
        datos = {k: formulario.cleaned_data.get(k, "") for k in ("correo", "nombre", "rol", "turno")}
        paso = request.POST.get("paso")
        contexto["datos"] = datos
        if paso != "corregir":
            try:
                r = (servicio_usuarios.crear(**datos, quien=_quien(request), ahora=reloj.ahora()) if paso == "crear"
                     else servicio_usuarios.revisar(**datos))
            except ErrorDeBase:
                r = "OCUPADO"
            if isinstance(r, str):
                contexto["error"] = ERRORES_USUARIO.get(r, ERRORES_USUARIO["NO_GUARDADO"])
            elif paso == "crear":
                contexto.update(creado=r, datos={}, mensaje=_mensaje_usuario(r) if codigo_correo.activo() else "")
            else:
                contexto.update(revision=r, rol_visible=servicio_usuarios.ROLES[r.rol])
    try:
        contexto["filas"] = servicio_usuarios.listar()
    except ErrorDeBase:
        contexto.setdefault("error", OCUPADO)
    return _pagina(request, "coordinacion/usuarios.html", contexto)


@coordinacion_requerida
@require_http_methods(["GET", "POST"])
def persona(request, id):
    p = _persona_o_404(id)
    if request.method == "POST":
        formulario = EdicionFormulario(request.POST)
        if formulario.is_valid():
            d = formulario.cleaned_data
            r = coordinacion.editar_persona(p.pk, d["nombre"], d["turno"], d["rol"], _quien(request))
            if r is True:
                messages.success(request, "Cambios guardados.")
                return redirect(f"/coordinacion/persona/{p.pk}")
            messages.error(request, ERRORES_PERSONA.get(r, "No se pudo guardar.") if isinstance(r, str)
                           else "La persona ya no existe.")
        else:
            messages.error(request, ERRORES_PERSONA["FORMATO"])
    else:
        formulario = EdicionFormulario(initial={"nombre": p.nombre, "turno": p.turno, "rol": p.rol})
    return _pagina(request, "coordinacion/persona.html",
                   {"p": p, "formulario": formulario, "con_pin": bool(p.pin), "desactivada": p.estado == "DESACTIVADA",
                    "seccion": "dotacion"})


@coordinacion_requerida
@require_POST
def codigo(request, id):
    """Emite el código y lo muestra una sola vez, en esta misma respuesta (nada en sesión ni en mensajes)."""
    p = _persona_o_404(id)
    c = coordinacion.codigo_activacion(p.correo, quien=_quien(request))
    if c is None:
        messages.error(request, "No se puede emitir un código: la persona está desactivada.")
        return redirect(f"/coordinacion/persona/{p.pk}")
    return _pagina(request, "coordinacion/codigo.html", {"p": p, "codigo": c, "seccion": "dotacion"})


@coordinacion_requerida
@require_POST
def desbloquear(request, id):
    p = _persona_o_404(id)
    coordinacion.desbloquear(p.correo, quien=_quien(request))
    messages.success(request, "Persona desbloqueada.")
    return redirect(f"/coordinacion/persona/{p.pk}")


@coordinacion_requerida
@require_POST
def desactivar(request, id):
    p = _persona_o_404(id)
    coordinacion.desactivar(p.correo, quien=_quien(request))
    messages.success(request, "Persona desactivada. Sus sesiones se cerraron.")
    return redirect(f"/coordinacion/persona/{p.pk}")


@coordinacion_requerida
@require_http_methods(["GET", "POST"])
def configuracion(request):
    if request.method == "POST":
        formulario = EscrituraFormulario(request.POST)
        if formulario.is_valid():
            activa = formulario.cleaned_data["escritura"] == "si"
            coordinacion.poner_escritura(activa, _quien(request))
            messages.success(request, "Escritura activada." if activa else "Quedó en solo lectura.")
        else:
            messages.error(request, "Valor no válido.")
        return redirect("/coordinacion/configuracion")
    cfg = config.leer()
    return _pagina(request, "coordinacion/configuracion.html",
                   {"escritura": cfg["escritura"], "origen": cfg["origenCenso"], "seccion": "configuracion"})


@coordinacion_requerida
@require_http_methods(["GET", "POST"])
def censo_ensayo(request):
    """Solo censo de ensayo (datos ficticios). Lo escrito no se devuelve en la página: ni siquiera si hay un error,
    para que ninguna respuesta repita una edad."""
    if request.method == "POST":
        texto = request.POST.get("filas", "")
        filas = None if len(texto) > MAX_TEXTO_CENSO else filas_de_texto(texto)
        if len(texto) > MAX_TEXTO_CENSO:
            messages.error(request, f"No se guardó nada: el texto supera los {MAX_TEXTO_CENSO:,} caracteres.".replace(",", "."))
        elif filas is None:
            messages.error(request, "No se guardó nada: cada línea debe ser pid;cama;ingreso;sexo;edad y debe haber al menos una.")
        else:
            r = coordinacion.guardar_censo_ensayo(filas, _quien(request))
            if r.get("ok"):
                messages.success(request, f"Censo de ensayo guardado: {r['ocupadas']} camas ocupadas.")
            elif r.get("error") == "FORMATO_CENSO":
                messages.error(request, "No se guardó nada: alguna fila tiene un formato inválido o repite un pid.")
            else:
                messages.error(request, "No se guardó: el censo de ensayo está apagado o el servicio está ocupado.")
        return redirect("/coordinacion/censo-ensayo")
    camas = Paciente.objects.filter(ocupando=True).order_by("cama", "pid")
    return _pagina(request, "coordinacion/censo_ensayo.html", {"camas": camas, "seccion": "censo"})


@coordinacion_requerida
def auditoria(request):
    eventos = [{"a": a, "detalle": a.detalle[:200] if a.accion in coordinacion.DETALLE_VISIBLE else ""}
               for a in coordinacion.auditoria_reciente(200)]
    return _pagina(request, "coordinacion/auditoria.html", {"eventos": eventos, "seccion": "auditoria"})


def _qr(dispositivo) -> dict:
    url = dispositivo.config_url
    return {"qr": mark_safe(segno.make(url, error="m").svg_inline(scale=5, dark="#000", light="#fff")),
            "clave_manual": b32encode(dispositivo.bin_key).decode("ascii")}


@require_http_methods(["GET", "POST"])
def invitacion(request, token):
    """GET muestra el QR propio de la persona invitada (se crea una vez); POST pone la contraseña y confirma el
    dispositivo con un código TOTP válido. Invitación desconocida, vencida o usada → 404."""
    if not TOKEN.fullmatch(token):
        raise Http404()
    ahora = reloj.ahora()
    inv = cuentas.invitacion_vigente(token, ahora)
    if inv is None:
        raise Http404()
    usuario = inv.usuario
    formulario = InvitacionFormulario(request.POST or None, usuario=usuario)
    error = ""
    if request.method == "POST":
        correo, origen = usuario.get_username(), _origen(request)
        try:
            if cuentas.cortado(correo, origen, ahora):
                error = DEMASIADOS
            elif formulario.is_valid():
                try:
                    d = cuentas.usar_invitacion(token, formulario.cleaned_data["contrasena"],
                                                formulario.cleaned_data["codigo"], ahora)
                except LookupError:
                    raise Http404() from None
                if d is not None:
                    usuario.refresh_from_db()  # con la contraseña nueva: la sesión guarda su huella
                    auth_login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
                    otp_login(request, d)
                    cuentas.entro(correo, origen, ahora, "invitación confirmada")
                    return redirect(INICIO)
                cuentas.fallo(correo, origen, ahora, "código de invitación")
                error = "Código incorrecto. Revisa que escaneaste este QR y vuelve a intentar."
            else:
                error = " ".join(m for lista in formulario.errors.values() for m in lista)
        except cuentas.Ocupado:
            error = OCUPADO
        formulario = InvitacionFormulario(usuario=usuario)  # vacío: ni la contraseña ni el código vuelven
    dispositivo = cuentas.dispositivo_por_confirmar(token, ahora)
    if dispositivo is None:  # la invitación se usó o venció entre medio
        raise Http404()
    # Sin Referrer-Policy propia: rige la global same-origin (con no-referrer el POST llegaría con Origin: null y
    # CSRF lo rechazaría en HTTPS). La página no carga nada externo, así que el token no sale a terceros.
    return _pagina(request, "coordinacion/invitacion.html",
                   {"formulario": formulario, "error": error, "correo": usuario.get_username(), **_qr(dispositivo)})
