"""Operaciones de coordinación (porta tensCodigoActivacion, tensDesbloquear y tensDesactivar de Logica.gs).

En esta etapa se llaman desde comandos de manage.py (Tarea 7). Corren bajo el mismo candado que el servicio.
Auditan con quien = "coordinacion" y detalle = el correo de la persona (nunca el código)."""
import secrets
from datetime import datetime

from tens import reloj
from tens.servicio import config
from tens.servicio.acceso import buscar_persona, candado, cerrar_sesiones, desactivada, huella_codigo, normalizar_correo


def codigo_activacion(correo: object, ahora: "datetime | None" = None) -> "str | None":
    """Emite un código de un solo uso (8 hex en mayúsculas). Se guarda solo su huella; el código en claro se
    devuelve esta única vez. None si la persona no existe o está desactivada. Un código nuevo reemplaza al anterior."""
    cuando = ahora or reloj.ahora()
    c = normalizar_correo(correo)
    with candado():
        p = buscar_persona(c)
        if p is None or desactivada(p):
            return None
        codigo = secrets.token_hex(4).upper()
        p.codigo_huella = huella_codigo(codigo)
        p.save(update_fields=["codigo_huella"])
        config.auditar(cuando, "coordinacion", "codigo_emitido", c)
    return codigo


def desbloquear(correo: object, ahora: "datetime | None" = None) -> bool:
    """Quita el bloqueo y pone los fallos en cero. False si la persona no existe."""
    cuando = ahora or reloj.ahora()
    c = normalizar_correo(correo)
    with candado():
        p = buscar_persona(c)
        if p is None:
            return False
        p.bloqueada = False
        p.fallos = 0
        p.save(update_fields=["bloqueada", "fallos"])
        config.auditar(cuando, "coordinacion", "desbloquear", c)
    return True


def desactivar(correo: object, ahora: "datetime | None" = None) -> bool:
    """Desactiva a una persona y cierra sus sesiones (R21). Lo que anotó no se toca. False si no existe."""
    cuando = ahora or reloj.ahora()
    c = normalizar_correo(correo)
    with candado():
        p = buscar_persona(c)
        if p is None:
            return False
        p.estado = "DESACTIVADA"
        p.save(update_fields=["estado"])
        cerrar_sesiones(p, cuando)
        config.auditar(cuando, "coordinacion", "desactivar", c)
    return True
