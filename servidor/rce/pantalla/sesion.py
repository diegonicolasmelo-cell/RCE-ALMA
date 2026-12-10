"""Sesión de persona de la pantalla del RCE (diseño 6.5; bloque 4a de la etapa 4).

- Se abre con correo + PIN (`movil.ingreso.login`: la misma tabla de PIN, bloqueo a los 5 fallos y límite de intentos
  que el celular) y solo si el correo tiene firma ACTIVA en KINESIOLOGOS.
- Vive en `movil.Sesion` con `pantalla=True`: en la base solo la huella SHA-256 del token; el token viaja SOLO en la
  cookie `rce_sesion` (HttpOnly, SameSite=Strict, Secure con HTTPS, ruta /rce/). Ninguna sesión de pantalla vale en
  el cuerpo de /rce/api ni en el celular, y ninguna del celular vale en la cookie.
- Vence en el corte de turno (09:00/21:00) y se CIERRA a los 15 minutos sin uso: `ultimo_uso` lo mueven el aviso de
  actividad de la pantalla (`POST /rce/uso`, a lo más uno por minuto mientras alguien toca el equipo) y las
  peticiones marcadas con uso. Las consultas de fondo (relojes, campana) no la mantienen viva."""
from datetime import datetime, timedelta

from movil.models import Sesion
from tens.servicio import acceso

COOKIE = "rce_sesion"
RUTA_COOKIE = "/rce/"
MINUTOS_SIN_USO = 15

SESION_NO_VALIDA = "SESION_NO_VALIDA"
SESION_INACTIVA = "SESION_INACTIVA"
MENSAJES = {
    SESION_NO_VALIDA: "Sesión no válida: entra con tu correo y tu PIN.",
    SESION_INACTIVA: f"La sesión se cerró tras {MINUTOS_SIN_USO} minutos sin uso: entra de nuevo con tu PIN.",
}


def error(codigo: str) -> dict:
    return {"ok": False, "error": MENSAJES[codigo], "codigo": codigo}


def _de(token, ahora: datetime) -> "Sesion | None":
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    return Sesion.objects.filter(huella=acceso.sha256(token), vence__gt=ahora, pantalla=True).first()


def marcar_de_pantalla(token: str, ahora: datetime) -> None:
    Sesion.objects.filter(huella=acceso.sha256(token)).update(pantalla=True, ultimo_uso=ahora)


def revisar(token, ahora: datetime, uso: bool) -> "tuple[str | None, str | None]":
    """(correo, None) si la sesión de pantalla vale; (None, código) si no. Pasados 15 minutos sin uso la cierra
    (borra la fila). Con `uso`, mueve `ultimo_uso`."""
    s = _de(token, ahora)
    if s is None:
        return None, SESION_NO_VALIDA
    if s.ultimo_uso is None or ahora - s.ultimo_uso > timedelta(minutes=MINUTOS_SIN_USO):
        s.delete()
        return None, SESION_INACTIVA
    if uso:
        Sesion.objects.filter(pk=s.pk).update(ultimo_uso=ahora)
    return s.correo.lower(), None


def es_de_pantalla(token) -> bool:
    """¿Es `token` una sesión de pantalla (vigente o no)? Para rechazarla si llega por el cuerpo."""
    return isinstance(token, str) and bool(token) and len(token) <= 200 and Sesion.objects.filter(
        huella=acceso.sha256(token), pantalla=True).exists()


def cerrar(token) -> None:
    if isinstance(token, str) and token and len(token) <= 200:
        Sesion.objects.filter(huella=acceso.sha256(token), pantalla=True).delete()


def poner_cookie(respuesta, token: str, vence: datetime, segura: bool) -> None:
    respuesta.set_cookie(COOKIE, token, expires=vence, path=RUTA_COOKIE, secure=segura, httponly=True,
                         samesite="Strict")


def borrar_cookie(respuesta) -> None:
    respuesta.delete_cookie(COOKIE, path=RUTA_COOKIE, samesite="Strict")
