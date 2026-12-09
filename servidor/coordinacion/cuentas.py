"""Cuentas de coordinación (etapa 2, Tarea 4): alta, invitación de un solo uso, límite de intentos y auditoría.

Lo usan el comando `kaptus_coordinacion_crear` y las vistas de la pantalla. Nunca se guarda ni se audita una
contraseña, un código TOTP, la semilla ni el token de invitación; del token solo queda su sha256.

Límite (con `tens.servicio.limite`, filas en Intento, bajo el candado global):
- `c:c:#<sha256 del correo normalizado>`: contraseñas o códigos errados de una cuenta (5 en 15 min).
- `c:o:<origen>`: lo mismo por origen (20 en 15 min).
Son claves distintas de las del teléfono (`f:…`): un fallo en la app no corta la pantalla ni al revés."""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice

from coordinacion.models import InvitacionCoordinacion
from tens.servicio import acceso, config, limite

HORAS_INVITACION = 24
VENTANA_AUDITORIA = timedelta(minutes=1)  # un mismo corte se audita a lo más una vez por minuto


class Ocupado(Exception):
    """La base no entregó el candado a tiempo (OCUPADO_REINTENTAR)."""


def normalizar(correo: object) -> str:
    return acceso.normalizar_correo(correo)


def huella(token: str) -> str:
    """sha256 del token en hex (hexdigest ya es minúscula: no depende de la colación de la base)."""
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def clave_cuenta(correo: str) -> str:
    return "c:c:#" + acceso.sha256(correo)


def clave_origen(origen: str) -> str:
    return limite.clave("c:o:", origen)


def permiso_administrar() -> Permission:
    return Permission.objects.get(content_type__app_label="tens", codename="administrar")


def existe_cuenta(correo: str) -> bool:
    return bool(correo) and get_user_model().objects.filter(username=correo).exists()


# ---------------------------------------------------------------------------
# Alta e invitación
# ---------------------------------------------------------------------------

def crear_cuenta(correo: str, contrasena: "str | None"):
    """Crea el usuario con el permiso `tens.administrar`. Sin contraseña queda «no utilizable» (invitación)."""
    usuario = get_user_model()(username=correo, email=correo)
    if contrasena is None:
        usuario.set_unusable_password()
    else:
        usuario.set_password(contrasena)
    usuario.save()
    usuario.user_permissions.add(permiso_administrar())
    return usuario


def crear_invitacion(usuario, ahora) -> str:
    """Devuelve el token (se muestra una vez); en la base queda solo su huella y el vencimiento a 24 h."""
    token = secrets.token_urlsafe(32)
    InvitacionCoordinacion.objects.create(usuario=usuario, huella=huella(token),
                                          vence=ahora + timedelta(hours=HORAS_INVITACION))
    return token


def invitacion_vigente(token: str, ahora, bloquear: bool = False) -> "InvitacionCoordinacion | None":
    """La invitación sin usar cuyo vencimiento no pasó (ahora <= vence), o None."""
    filas = InvitacionCoordinacion.objects.select_related("usuario")
    if bloquear:
        filas = filas.select_for_update()
    return filas.filter(huella=huella(token), usada_en__isnull=True, vence__gte=ahora).first()


def dispositivo_por_confirmar(token: str, ahora) -> "TOTPDevice | None":
    """El TOTP sin confirmar de la invitación; se crea la primera vez (recargar la página no cambia el QR).
    Serializado con la fila de la invitación bloqueada: dos visitas simultáneas no crean dos dispositivos, y se
    vuelve a comprobar dentro de la transacción que siga sin usar y vigente (None si no)."""
    with transaction.atomic():
        inv = invitacion_vigente(token, ahora, bloquear=True)
        if inv is None:
            return None
        d = TOTPDevice.objects.filter(user=inv.usuario, confirmed=False).order_by("id").first()
        return d or TOTPDevice.objects.create(user=inv.usuario, name="invitacion", confirmed=False)


def usar_invitacion(token: str, contrasena: str, codigo: str, ahora):
    """Confirma la invitación: el código TOTP debe ser válido para el dispositivo sin confirmar. Devuelve el
    dispositivo confirmado, None si el código no sirve, o lanza LookupError si la invitación ya no vale.
    Todo en una transacción: invitación usada, contraseña puesta y dispositivo confirmado, o nada."""
    with transaction.atomic():
        inv = invitacion_vigente(token, ahora, bloquear=True)
        if inv is None:
            raise LookupError("invitación")
        usuario = inv.usuario
        d = TOTPDevice.objects.select_for_update().filter(user=usuario, confirmed=False).order_by("id").first()
        if d is None or not d.verify_token(codigo):
            return None
        d.confirmed = True
        d.name = "principal"
        d.save()
        TOTPDevice.objects.filter(user=usuario, confirmed=False).delete()
        usuario.set_password(contrasena)
        usuario.save()
        inv.usada_en = ahora
        inv.save(update_fields=["usada_en"])
        return d


# ---------------------------------------------------------------------------
# Límite de intentos y auditoría
# ---------------------------------------------------------------------------

def _bajo_candado(hacer):
    r = acceso.bajo_candado(hacer)
    if isinstance(r, dict) and r.get("error") == "OCUPADO_REINTENTAR":
        raise Ocupado()
    return r


def _detalle(motivo: str, origen: str) -> str:
    return f"{motivo}; origen {limite.clave('', origen)[:80]}"


def _quien(correo: str) -> str:
    """El correo solo si hay una cuenta con él (como el límite del teléfono): uno desconocido no se anota."""
    return correo if existe_cuenta(correo) else ""


def cortado(correo: str, origen: str, ahora) -> bool:
    """¿La cuenta o el origen pasaron su límite? Si sí, audita `coord_fallo` (a lo más una vez por minuto)."""
    ahora = acceso.a_ms(ahora)

    def dentro():
        limite.limpiar(ahora)
        motivo = None
        maximo, ventana = settings.KAPTUS_LIMITE_COORD_ORIGEN
        if limite.excedido(clave_origen(origen), ahora, maximo, ventana):
            motivo = "corte por origen"
        else:
            maximo, ventana = settings.KAPTUS_LIMITE_COORD_CUENTA
            if correo and limite.excedido(clave_cuenta(correo), ahora, maximo, ventana):
                motivo = "corte por cuenta"
        if motivo is None:
            return False
        marca = limite.clave("a:", f"coord {motivo}|{origen}")
        if not limite.excedido(marca, ahora, 1, VENTANA_AUDITORIA):
            limite.anotar(marca, ahora)
            config.auditar(ahora, _quien(correo), "coord_fallo", _detalle(motivo, origen))
        return True

    return _bajo_candado(dentro)


def fallo(correo: str, origen: str, ahora, motivo: str) -> None:
    """Suma un fallo a la cuenta y al origen y audita `coord_fallo` (sin contraseña ni código)."""
    ahora = acceso.a_ms(ahora)

    def dentro():
        limite.anotar(clave_origen(origen), ahora)
        if correo:
            limite.anotar(clave_cuenta(correo), ahora)
        config.auditar(ahora, _quien(correo), "coord_fallo", _detalle(motivo, origen))

    _bajo_candado(dentro)


def entro(correo: str, origen: str, ahora, detalle: str = "contraseña y segundo factor") -> None:
    """Audita `coord_entrar`. Los fallos de la cuenta no se borran: la ventana de 15 min sigue corriendo."""
    ahora = acceso.a_ms(ahora)
    _bajo_candado(lambda: config.auditar(ahora, correo, "coord_entrar", _detalle(detalle, origen)))
