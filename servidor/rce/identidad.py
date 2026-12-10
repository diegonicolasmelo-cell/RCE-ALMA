"""Cifrado de la identidad del paciente y huellas con llave (diseño de la mudanza, 6.3).

- `cifrar` / `descifrar`: Fernet (AES-128-CBC + HMAC-SHA256, biblioteca `cryptography`) con `RCE_LLAVE_IDENTIDAD`.
  Se cifra la celda entera en JSON, así vuelve del mismo tipo que tenía (un RUT guardado como número sigue número).
- `huella_rut`: HMAC-SHA256 del RUT normalizado con `RCE_LLAVE_HUELLA_RUT`, otra llave. Sirve para encontrar
  reingresos sin abrir el RUT.
- `huella`: HMAC-SHA256 de un texto cualquiera con la llave de huellas (la huella de cada fila).

Las llaves se derivan con SHA-256 del valor del `.env`, así cualquier texto largo sirve de llave. Nada de aquí
escribe en el log ni devuelve el dato en un error."""
import base64
import hashlib
import hmac
import json
import re

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class ErrorDeIdentidad(Exception):
    """El dato cifrado no se pudo abrir (llave distinta o dato dañado). El mensaje nunca trae el dato."""


def _llave(nombre: str) -> bytes:
    valor = getattr(settings, nombre, "")
    if not valor:
        raise ImproperlyConfigured(f"Falta la variable de entorno {nombre}.")
    return hashlib.sha256(valor.encode("utf-8")).digest()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_llave("RCE_LLAVE_IDENTIDAD")))


def cifrar(valor) -> str:
    """Cifra un valor de celda (texto, número o booleano). Vacío queda vacío: no hay nada que proteger."""
    if valor is None or valor == "":
        return ""
    claro = json.dumps(valor, ensure_ascii=False).encode("utf-8")
    return _fernet().encrypt(claro).decode("ascii")


def descifrar(cifrado: str):
    if not cifrado:
        return ""
    try:
        return json.loads(_fernet().decrypt(cifrado.encode("ascii")).decode("utf-8"))
    except (InvalidToken, ValueError):
        raise ErrorDeIdentidad("Un dato de identidad no se pudo descifrar.") from None


def normalizar_rut(rut) -> str:
    """`12.345.678-5`, `12345678-5` y `0123456785` son el mismo RUT: solo dígitos y K, sin ceros a la izquierda."""
    texto = re.sub(r"[^0-9Kk]", "", str(rut if rut is not None else "")).upper()
    return texto.lstrip("0")


def huella(texto: str) -> str:
    return hmac.new(_llave("RCE_LLAVE_HUELLA_RUT"), texto.encode("utf-8"), hashlib.sha256).hexdigest()


def huella_rut(rut) -> str:
    """Huella del RUT normalizado; vacía si no hay RUT."""
    normal = normalizar_rut(rut)
    return huella("rut:" + normal) if normal else ""
