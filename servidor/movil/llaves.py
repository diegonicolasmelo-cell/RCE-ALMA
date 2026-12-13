"""Llaves de la puerta del celular (diseño 6.6): la de la app (teléfonos y PC) y la de estación (solo PC, canal de
identidad). En el servidor solo está la huella SHA-256 de cada una, en el `.env` (MOVIL_LLAVE_HASH,
MOVIL_LLAVE_ESTACION_HASH); se compara en tiempo constante. Hoy (`mov_tokenValido`) se compara con `===` y las
huellas las registra el primer PC: aquí `registrarLlaves` está cerrado (decisión 3)."""
import hmac

from django.conf import settings

from rce.logica import js
from tens.servicio.acceso import sha256


def _vale(token, huella: str) -> bool:
    if not huella or not js.verdad(token):
        return False
    return hmac.compare_digest(sha256(js.texto(token)).encode(), huella.encode("utf-8", "surrogatepass"))


def de_app(token) -> bool:
    return _vale(token, getattr(settings, "MOVIL_LLAVE_HASH", ""))


def de_estacion(token) -> bool:
    return _vale(token, getattr(settings, "MOVIL_LLAVE_ESTACION_HASH", ""))


def modo_sin_llave() -> bool:
    """MOVIL_SIN_LLAVE: la app entra sin la llave del enlace, solo con correo y clave (apagado por defecto)."""
    return bool(getattr(settings, "MOVIL_SIN_LLAVE", False))


def atiende_app(token) -> bool:
    """¿La petición se atiende como de la app? Con su llave; o, con MOVIL_SIN_LLAVE, sin ninguna (ausente, nula o
    vacía). Una llave presente pero inválida no pasa nunca."""
    return de_app(token) or (modo_sin_llave() and (token is None or token == ""))


def puerta_configurada() -> bool:
    return modo_sin_llave() or bool(getattr(settings, "MOVIL_LLAVE_HASH", "") or getattr(settings, "MOVIL_LLAVE_ESTACION_HASH", ""))
