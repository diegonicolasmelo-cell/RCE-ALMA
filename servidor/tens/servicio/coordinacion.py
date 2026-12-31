"""Operaciones de coordinación (porta tensCodigoActivacion, tensDesbloquear y tensDesactivar de Logica.gs) y las
que suma la pantalla de coordinación (alta y edición de personas, escritura, censo de ensayo, auditoría).

Corren bajo el mismo candado que el servicio. Auditan con `quien` (por defecto «coordinacion», como los comandos de
manage.py; la pantalla pasa el correo de la cuenta) y con detalle = el correo de la persona: nunca el código, el
PIN ni el nombre."""
import secrets
from datetime import datetime

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from tens import reloj
from tens.models import Ajuste, Auditoria, Persona
from tens.servicio import config
from tens.servicio.acceso import buscar_persona, candado, cerrar_sesiones, desactivada, huella_codigo, normalizar_correo

QUIEN = "coordinacion"
ROLES = ("TENS", "COORDINACION")  # diferencia 8
TURNOS = ("T1", "T2", "T3", "T4")  # los 4 turnos de la dotación (PLAN-MAESTRO §9)
LARGO_NOMBRE = 120


def codigo_activacion(correo: object, ahora: "datetime | None" = None, quien: str = QUIEN) -> "str | None":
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
        config.auditar(cuando, quien, "codigo_emitido", c)
    return codigo


def desbloquear(correo: object, ahora: "datetime | None" = None, quien: str = QUIEN) -> bool:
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
        config.auditar(cuando, quien, "desbloquear", c)
    return True


def desactivar(correo: object, ahora: "datetime | None" = None, quien: str = QUIEN) -> bool:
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
        config.auditar(cuando, quien, "desactivar", c)
    return True


# ---------------------------------------------------------------------------
# Pantalla de coordinación
# ---------------------------------------------------------------------------

def _nombre_valido(nombre: object) -> "str | None":
    n = nombre.strip() if isinstance(nombre, str) else ""
    return n if n and len(n) <= LARGO_NOMBRE and "\x00" not in n else None


def alta_persona(correo: object, nombre: object, turno: object, rol: object, quien: str,
                 ahora: "datetime | None" = None) -> "Persona | str":
    """Da de alta a una persona (sin PIN: se activa con un código). Devuelve la Persona o un código de error:
    FORMATO (correo o nombre inválidos), ROL, TURNO, CORREO_REPETIDO."""
    cuando = ahora or reloj.ahora()
    c = normalizar_correo(correo)
    n = _nombre_valido(nombre)
    try:
        if not c or len(c) > 254 or not c.isascii():
            raise ValidationError("correo")
        validate_email(c)
    except ValidationError:
        return "FORMATO"
    if n is None:
        return "FORMATO"
    if rol not in ROLES:
        return "ROL"
    if turno not in TURNOS:
        return "TURNO"
    try:
        with candado():
            if Persona.objects.filter(correo=c).exists():
                return "CORREO_REPETIDO"
            with transaction.atomic():
                p = Persona.objects.create(correo=c, nombre=n, turno=turno, rol=rol, estado="ACTIVA")
            config.auditar(cuando, quien, "alta_persona", f"{c}; {rol}; {turno}")
    except IntegrityError:
        return "CORREO_REPETIDO"
    return p


def editar_persona(id: int, nombre: object, turno: object, rol: object, quien: str,
                   ahora: "datetime | None" = None) -> "bool | str":
    """Cambia nombre, turno y rol. False si no existe; True si quedó; o el código FORMATO / ROL / TURNO."""
    cuando = ahora or reloj.ahora()
    n = _nombre_valido(nombre)
    if n is None:
        return "FORMATO"
    if rol not in ROLES:
        return "ROL"
    if turno not in TURNOS:
        return "TURNO"
    with candado():
        p = Persona.objects.filter(pk=id).first()
        if p is None:
            return False
        p.nombre, p.turno, p.rol = n, turno, rol
        p.save(update_fields=["nombre", "turno", "rol"])
        config.auditar(cuando, quien, "editar_persona", f"{p.correo}; {rol}; {turno}")
    return True


def poner_escritura(activa: bool, quien: str, ahora: "datetime | None" = None) -> None:
    """Interruptor «Solo lectura»: con activa=False, sincronizar responde SOLO_LECTURA a quien intente anotar."""
    cuando = ahora or reloj.ahora()
    with candado():
        Ajuste.objects.update_or_create(clave="escritura", defaults={"valor": "true" if activa else "false"})
        config.auditar(cuando, quien, "escritura", "activada" if activa else "solo lectura")


def guardar_censo_ensayo(filas: list, quien: str, ahora: "datetime | None" = None) -> dict:
    """Reemplaza el censo de ensayo (solo datos ficticios) y refresca la copia. Mismo resultado que
    ensayo.reemplazar_censo; si una fila no calza, {ok: False, error: FORMATO_CENSO} y nada cambia. Con el censo
    real (origenCenso=RCE) no se guarda: sacaría a los pacientes reales hasta el refresco siguiente."""
    from tens import ensayo  # import tardío: tens.ensayo importa este módulo

    cuando = ahora or reloj.ahora()
    if config.leer()["origenCenso"] == "RCE":
        return {"ok": False, "error": "CENSO_APAGADO"}
    r = ensayo.reemplazar_censo(filas)
    if r.get("ok"):
        config.auditar(cuando, quien, "censo_ensayo", f"{len(filas)} filas")
    return r


# Acciones cuyo detalle es solo un correo de la dotación, un conteo o una palabra fija: las únicas que la pantalla
# de auditoría muestra completas. Las demás (fallos, límite con su origen, ids de registros…) salen sin detalle.
DETALLE_VISIBLE = frozenset({"codigo_emitido", "desbloquear", "desactivar", "alta_persona", "editar_persona",
                             "escritura", "censo_ensayo", "archivar"})


def auditoria_reciente(n: int = 200) -> list:
    return list(Auditoria.objects.order_by("-en", "-id")[:max(1, int(n))])
