"""Ingreso con PIN, sesiones y bloqueo.

Porta de Logica.gs: tensNormalizarCorreo, tensBuscarPersona, tensHuellaCodigo, tensCerrarSesiones, tensFallo,
tensLlaveValida, tensAbrirSesion, tensEntrar, tensActivar, tensSesionVigente y tensSalir, con la diferencia
deliberada 3: el PIN se guarda con make_password(pin + KAPTUS_PIMIENTA) de Django, no con sha256 y sal.

Nunca se guarda ni se registra un PIN, un código de activación, un token de sesión ni la llave en claro.
Las escrituras corren bajo el candado global (como el LockService de Codigo.gs); el hash del PIN, que es lento a
propósito, se calcula fuera del candado.
"""
import hashlib
import hmac
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import OperationalError, transaction

from tens.formato import iso, recortar_js
from tens.models import Candado, Persona, Sesion
from tens.servicio import config

HORAS_SESION = 13
HORAS_PURGA = 24  # se olvidan las sesiones vencidas hace más de un día
MAX_FALLOS = 5
LARGO_EQUIPO = 60  # unidades UTF-16, como equipo.slice(0, 60)
_PIN = re.compile(r"[0-9]{4,8}")


def error(codigo: str) -> dict:
    return {"ok": False, "error": codigo}


# ---------------------------------------------------------------------------
# Candado
# ---------------------------------------------------------------------------

@contextmanager
def candado():
    """Transacción que toma primero la fila Candado(pk=1): serializa las escrituras del servicio.
    (Si la fila no está, p. ej. tras una prueba transaccional, se crea.)"""
    with transaction.atomic():
        Candado.objects.select_for_update().get_or_create(pk=1)
        yield


def base_ocupada(e: OperationalError) -> bool:
    """La base no entregó el candado a tiempo (SQLite: «database is locked»; PostgreSQL: «lock timeout»)."""
    texto = str(e).lower()
    return "locked" in texto or "lock timeout" in texto


def bajo_candado(hacer):
    try:
        with candado():
            return hacer()
    except OperationalError as e:
        if base_ocupada(e):
            return error("OCUPADO_REINTENTAR")
        raise


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def sha256(texto: str) -> str:
    """sha256 hex del texto en UTF-8 (un sustituto suelto no hace caer la petición)."""
    return hashlib.sha256(texto.encode("utf-8", "surrogatepass")).hexdigest()


def _cabe_en_la_base(texto: str) -> bool:
    """Un texto con NUL o con un sustituto suelto no puede ir en una consulta (PostgreSQL / UTF-8)."""
    if "\x00" in texto:
        return False
    try:
        texto.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _pimienta() -> str:
    return settings.KAPTUS_PIMIENTA or ""


def a_ms(ahora: datetime) -> datetime:
    return ahora.replace(microsecond=ahora.microsecond // 1000 * 1000)


def normalizar_correo(c: object) -> str:
    """tensNormalizarCorreo: trim + minúsculas; lo que no es texto queda vacío."""
    return recortar_js(c).lower() if isinstance(c, str) else ""


def buscar_persona(correo: str) -> "Persona | None":
    """tensBuscarPersona: por correo ya normalizado; un correo vacío no encuentra a nadie."""
    if not correo or not _cabe_en_la_base(correo):
        return None
    return Persona.objects.filter(correo=correo).first()


def desactivada(p: Persona) -> bool:
    return recortar_js(p.estado or "").upper() == "DESACTIVADA"


def huella_codigo(codigo: str) -> str:
    """tensHuellaCodigo: sha256("codigo:" + código recortado en mayúsculas + pimienta)."""
    return sha256("codigo:" + recortar_js(str(codigo)).upper() + _pimienta())


def _codigo_correcto(codigo: object, huella: str) -> bool:
    return bool(huella) and isinstance(codigo, str) and hmac.compare_digest(
        huella_codigo(codigo).encode(), huella.encode("utf-8", "surrogatepass"))


def _pin_correcto(pin: object, codificado: str) -> bool:
    if not codificado or not isinstance(pin, str):
        return False
    try:
        (pin + _pimienta()).encode("utf-8")
    except UnicodeEncodeError:
        return False
    return check_password(pin + _pimienta(), codificado)


def _equipo(equipo: object) -> str:
    """typeof equipo === "string" ? equipo.slice(0, 60) : "" — sin dejar medio par sustituto ni NUL."""
    if not isinstance(equipo, str):
        return ""
    corto = equipo.encode("utf-16-le", "surrogatepass")[: LARGO_EQUIPO * 2].decode("utf-16-le", "ignore")
    return corto.replace("\x00", "")


def cerrar_sesiones(persona: Persona, cuando: datetime) -> None:
    """tensCerrarSesiones: cierra todas las sesiones abiertas de una persona (R21)."""
    Sesion.objects.filter(persona=persona, cerrada__isnull=True).update(cerrada=cuando)


def fallo(p: Persona, ahora: datetime, motivo: str) -> dict:
    """tensFallo: suma un fallo; al quinto bloquea, cierra sus sesiones y audita «bloqueo» (R14, R21)."""
    p.fallos = (p.fallos or 0) + 1
    if p.fallos >= MAX_FALLOS:
        p.bloqueada = True
        p.save(update_fields=["fallos", "bloqueada"])
        cerrar_sesiones(p, ahora)
        config.auditar(ahora, p.correo, "bloqueo", f"{MAX_FALLOS} intentos fallidos")
        return error("BLOQUEADA")
    p.save(update_fields=["fallos"])
    config.auditar(ahora, p.correo, "fallo", motivo)
    return error(motivo)


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------

def llave_valida(cuerpo: object) -> bool:
    """tensLlaveValida: sha256(cuerpo["llave"]) == KAPTUS_LLAVE_HASH, en tiempo constante."""
    huella = getattr(settings, "KAPTUS_LLAVE_HASH", "") or ""
    if not huella or not isinstance(cuerpo, dict):
        return False
    llave = cuerpo.get("llave")
    if not isinstance(llave, str) or llave == "":
        return False
    return hmac.compare_digest(sha256(llave).encode(), huella.encode("utf-8", "surrogatepass"))


# ---------------------------------------------------------------------------
# Ingreso y sesiones
# ---------------------------------------------------------------------------

def _abrir_sesion(p: Persona, ahora: datetime, equipo: object) -> dict:
    """tensAbrirSesion (dentro del candado): token de 64 hex, se guarda solo su sha256; vence en 13 horas."""
    token = secrets.token_hex(32)
    vence = ahora + timedelta(hours=HORAS_SESION)
    Sesion.objects.filter(vence__lte=ahora - timedelta(hours=HORAS_PURGA)).delete()
    Sesion.objects.create(huella=sha256(token), persona=p, abierta=ahora, vence=vence, equipo=_equipo(equipo),
                          cerrada=None)
    config.auditar(ahora, p.correo, "entrar", "")
    return {
        "ok": True,
        "sesion": token,
        "vence": iso(vence),
        "persona": {"nombre": str(p.nombre or ""), "rol": str(p.rol or "TENS")},
        "config": config.leer()["config"],
        "servidorEn": iso(ahora),
    }


def entrar(cuerpo: dict, ahora: datetime) -> dict:
    """tensEntrar: correo desconocido → PIN (no revela si existe); DESACTIVADA; BLOQUEADA; SIN_ACTIVAR; PIN."""
    ahora = a_ms(ahora)
    correo = normalizar_correo(cuerpo.get("correo"))
    pin = cuerpo.get("pin")
    previa = buscar_persona(correo)
    if previa is None:
        return error("PIN")
    # El hash del PIN es lento a propósito: se calcula fuera del candado.
    revisado = (previa.pin, _pin_correcto(pin, previa.pin))

    def dentro():
        p = buscar_persona(correo)
        if p is None:
            return error("PIN")
        if desactivada(p):
            return error("DESACTIVADA")
        if p.bloqueada:
            return error("BLOQUEADA")
        if not p.pin:
            return error("SIN_ACTIVAR")
        correcto = revisado[1] if p.pin == revisado[0] else _pin_correcto(pin, p.pin)
        if not correcto:
            return fallo(p, ahora, "PIN")
        if (p.fallos or 0) > 0:
            p.fallos = 0
            p.save(update_fields=["fallos"])
        return _abrir_sesion(p, ahora, cuerpo.get("equipo"))

    return bajo_candado(dentro)


def activar(cuerpo: dict, ahora: datetime) -> dict:
    """tensActivar: primer PIN (o PIN nuevo) con el código de un solo uso que entrega coordinación (R15).
    Orden: correo desconocido → CODIGO; DESACTIVADA; BLOQUEADA; código malo → fallo CODIGO; PIN mal formado → PIN."""
    ahora = a_ms(ahora)
    correo = normalizar_correo(cuerpo.get("correo"))
    codigo = cuerpo.get("codigo")
    pin = cuerpo.get("pin")
    pin_bien_formado = isinstance(pin, str) and _PIN.fullmatch(pin) is not None
    previa = buscar_persona(correo)
    nuevo = None
    if previa is not None and pin_bien_formado and _codigo_correcto(codigo, previa.codigo_huella):
        nuevo = make_password(pin + _pimienta())  # fuera del candado

    def dentro():
        p = buscar_persona(correo)
        if p is None:
            return error("CODIGO")
        if desactivada(p):
            return error("DESACTIVADA")
        if p.bloqueada:
            return error("BLOQUEADA")
        if not _codigo_correcto(codigo, p.codigo_huella):
            return fallo(p, ahora, "CODIGO")
        if not pin_bien_formado:
            return error("PIN")
        p.pin = nuevo or make_password(pin + _pimienta())
        p.codigo_huella = ""  # un solo uso
        p.fallos = 0
        p.save(update_fields=["pin", "codigo_huella", "fallos"])
        config.auditar(ahora, p.correo, "activar", "")
        return _abrir_sesion(p, ahora, cuerpo.get("equipo"))

    return bajo_candado(dentro)


def sesion_vigente(token: object, ahora: datetime) -> "Persona | None":
    """tensSesionVigente: persona dueña de una sesión abierta, no vencida, ni bloqueada ni desactivada; o None."""
    if not isinstance(token, str) or not token:
        return None
    s = Sesion.objects.select_related("persona").filter(huella=sha256(token)).first()
    if s is None or s.cerrada is not None or not (s.vence > ahora):
        return None
    p = s.persona
    if desactivada(p) or p.bloqueada:
        return None
    return p


def salir(cuerpo: dict, ahora: datetime) -> dict:
    """tensSalir: cierra la sesión si está abierta; una sesión inventada o ya cerrada también responde ok."""
    ahora = a_ms(ahora)
    token = cuerpo.get("sesion")
    if not isinstance(token, str) or not token:
        return error("SESION")
    huella = sha256(token)

    def dentro():
        s = Sesion.objects.select_related("persona").filter(huella=huella, cerrada__isnull=True).first()
        if s is not None:
            s.cerrada = ahora
            s.save(update_fields=["cerrada"])
            config.auditar(ahora, s.persona.correo, "salir", "")
        return {"ok": True}

    return bajo_candado(dentro)
