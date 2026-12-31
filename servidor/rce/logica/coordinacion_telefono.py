"""Entrar a Coordinación confirmando en el teléfono (Manuel, 17-dic-2026; diferencia deliberada de la familia 2b).

La entrada de siempre (cuenta, contraseña y código TOTP, COORD_ENTRAR) sigue igual, como respaldo. Esta es otra puerta:
1. La pantalla del RCE pide entrar (COORD_SOLICITAR), sin usuario ni clave: la cuenta es la de Coordinación cuyo
   correo es el de la sesión de persona de la pantalla (`ctx["email"]`), activa, con `tens.administrar` y con firma en
   KINESIOLOGOS, las mismas condiciones que `coordinacion.entrar`. La respuesta es la misma exista o no esa cuenta:
   un secreto, un número de dos cifras y los segundos que dura (120). Del secreto queda solo su huella sha256.
2. La pantalla consulta con el secreto (COORD_SOLICITUD): pendiente, aprobada, rechazada o vencida. Solo la persona que
   la pidió; a cualquier otra se le responde «vencida» y nada cambia. Al verla aprobada se abre ahí la sesión de
   Coordinación (la misma de `coordinacion.abrir_sesion`, de esa persona) y la solicitud queda gastada: un solo uso.
3. El celular (`movil/coord_telefono.py`), con la sesión de ESE mismo correo, ve la solicitud con tres números y elige
   el que muestra la pantalla y confirma SOLO con su huella o Face ID (Manuel, 18-dic-2026): una firma WebAuthn de una
   llave viva suya, sobre el desafío de esa solicitud. Sin MOVIL_HUELLA o sin llave, entra en el PC con clave + código. Un número equivocado o «No fui yo» la deja rechazada y cuentan como fallo en el mismo contador de
   COORD_ENTRAR (persona + cuenta: 3 → 15 min; y el tope de la cuenta). Con esa espera vigente, pedir responde como
   COORD_ENTRAR («Demasiados intentos…»).
Una sola pendiente por persona: pedir otra anula la anterior. Nada de esto va al log; a la auditoría, la entrada y los
fallos con su motivo, sin números ni secretos."""
import math
import secrets
from datetime import datetime, timedelta

from django.db import transaction

from . import coordinacion as coord
from .camas import err, ok

SEGUNDOS = 120
HORAS_PURGA = 24
PENDIENTE, APROBADA, RECHAZADA, VENCIDA = "pendiente", "aprobada", "rechazada", "vencida"
MOTIVO_NUMERO = "número equivocado al confirmar en el teléfono"
MOTIVO_NO_FUI_YO = "«No fui yo» en el teléfono"
MAX_PEDIDOS = 5            # solicitudes por persona en VENTANA_PEDIDOS_MIN, se respondan o no (que no se gane por cansancio)
VENTANA_PEDIDOS_MIN = 15
SIN_TELEFONO = ("Confirmar en el teléfono no está disponible: entra con tu clave y el código de tu aplicación de "
                "autenticación.")


def _modelo():
    from coordinacion.models import SolicitudTelefono
    return SolicitudTelefono


def _numeros() -> tuple:
    """(el número de la pantalla, «NN,NN,NN»: ese y dos distintos, en orden al azar)."""
    elegidos: list = []
    while len(elegidos) < 3:
        n = f"{10 + secrets.randbelow(90):02d}"
        if n not in elegidos:
            elegidos.append(n)
    orden = list(elegidos)
    secrets.SystemRandom().shuffle(orden)
    return elegidos[0], ",".join(orden)


def _cuenta_de(persona: str):
    """(cuenta, firma) de Coordinación de esa persona, con las condiciones de `entrar` (activa, `tens.administrar`, firma
    en KINESIOLOGOS y un segundo factor TOTP confirmado: una invitación a medias no entra por aquí); si no, (None, "")."""
    from django_otp.plugins.otp_totp.models import TOTPDevice
    cuenta = coord._cuenta(persona)
    firma = coord._firma(cuenta) if cuenta is not None else ""
    if not firma or not TOTPDevice.objects.filter(user=cuenta, confirmed=True).exists():
        return None, ""
    return cuenta, firma


def huella_encendida() -> bool:
    """Confirmar en el teléfono es SOLO con huella o Face ID verificada por el servidor (Manuel, 18-dic-2026)."""
    from movil import huella
    return huella.activo()


def _pedidas_recientes(persona: str, ahora: datetime) -> list:
    return list(_modelo().objects.filter(persona=persona, creada__gt=ahora - timedelta(minutes=VENTANA_PEDIDOS_MIN))
                .order_by("creada").values_list("creada", flat=True))


def _restantes(fila, ahora: datetime) -> int:
    return max(0, math.ceil((fila.vence - ahora).total_seconds()))


# ---------------------------------------------------------------------------
# La pantalla del RCE
# ---------------------------------------------------------------------------

def solicitar(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """COORD_SOLICITAR. Con la huella del servidor apagada responde SIN_TELEFONO sin mirar ninguna cuenta ni crear nada (es
    un ajuste de la instalación, no un dato de la persona). Encendida, la misma respuesta exista o no la cuenta, tenga o no
    TOTP y llave: lo que no califica queda sin cuenta y el teléfono no lo ve (vence a los 120 s). La espera es la del
    contador de `entrar`, y además a lo más MAX_PEDIDOS por persona en VENTANA_PEDIDOS_MIN."""
    S = _modelo()
    if not huella_encendida():
        return err(SIN_TELEFONO, coord.NO_AUTORIZADO)
    persona = coord._persona(quien)
    cuenta, _ = _cuenta_de(persona)
    espera = coord.espera_restante(quien, cuenta.username if cuenta is not None else persona, ahora)
    if espera > 0:
        return coord._demasiados(espera)
    recientes = _pedidas_recientes(persona, ahora)
    if len(recientes) >= MAX_PEDIDOS:
        falta = recientes[-MAX_PEDIDOS] + timedelta(minutes=VENTANA_PEDIDOS_MIN) - ahora
        return coord._demasiados(max(1, math.ceil(falta.total_seconds() / 60)))
    secreto = secrets.token_hex(32)
    numero, opciones = _numeros()
    with transaction.atomic():
        viejas = list(S.objects.filter(vence__lte=ahora - timedelta(hours=HORAS_PURGA)).values_list("pk", flat=True)[:500])
        if viejas:
            S.objects.filter(pk__in=viejas).delete()
        S.objects.filter(persona=persona, estado__in=(S.PENDIENTE, S.APROBADA)).update(estado=S.ANULADA)
        S.objects.create(huella=coord._huella(secreto), persona=persona, cuenta=cuenta, numero=numero,
                         opciones=opciones, creada=ahora, vence=ahora + timedelta(seconds=SEGUNDOS))
    return ok({"solicitud": secreto, "numero": numero, "segundos": SEGUNDOS})


def consultar(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """COORD_SOLICITUD. Aprobada, entrega la sesión de Coordinación UNA vez (como `entrar`) y la deja gastada."""
    S = _modelo()
    secreto, persona = coord.s(datos.get("solicitud")), coord._persona(quien)
    if not secreto or len(secreto) > 200 or not persona:
        return ok({"estado": VENCIDA})
    fila = S.objects.filter(huella=coord._huella(secreto), persona=persona).first()
    if fila is None or fila.estado in (S.ANULADA, S.GASTADA):
        return ok({"estado": VENCIDA})
    if fila.estado == S.RECHAZADA:
        return ok({"estado": RECHAZADA})
    if fila.vence <= ahora:
        return ok({"estado": VENCIDA})
    if fila.estado == S.PENDIENTE:
        return ok({"estado": PENDIENTE, "segundos": _restantes(fila, ahora)})
    with transaction.atomic():   # aprobada: de dos consultas a la vez, gana una
        if not S.objects.filter(pk=fila.pk, estado=S.APROBADA).update(estado=S.GASTADA):
            return ok({"estado": VENCIDA})
        cuenta, firma = _cuenta_de(persona)
        if cuenta is None or cuenta.pk != fila.cuenta_id:   # la cuenta cambió entre aprobar y retirar
            return ok({"estado": VENCIDA})
        coord._limpiar_fallos_persona(quien, cuenta.username)
        token = coord.abrir_sesion(cuenta, firma, ahora, quien)
    coord._auditar(ahora, quien, firma, "COORD_ENTRADA", cuenta.username,
                   f"entró al modo coordinación confirmando en el teléfono ({fila.metodo or 'huella'})", tolerante=True)
    return ok({"estado": APROBADA, "token": token, "firma": firma, "minutos": coord.MINUTOS_SESION,
               "debeCambiarClave": coord._temporal(cuenta)})


# ---------------------------------------------------------------------------
# El celular (`movil/coord_telefono.py` revisa la sesión y la huella)
# ---------------------------------------------------------------------------

def pendiente_de(correo: str, ahora: datetime):
    """La solicitud pendiente y viva de esa persona (la más nueva), solo si tiene cuenta de Coordinación; o None."""
    persona = coord._persona(correo)
    if not persona:
        return None
    return (_modelo().objects.filter(persona=persona, estado=_modelo().PENDIENTE, vence__gt=ahora, cuenta__isnull=False)
            .order_by("-creada", "-pk").first())


def para_el_telefono(fila, ahora: datetime) -> dict:
    return {"id": fila.pk, "numeros": fila.opciones.split(","), "segundos": _restantes(fila, ahora)}


def numero_correcto(fila, numero) -> bool:
    return isinstance(numero, str) and secrets.compare_digest(numero.strip().encode(), fila.numero.encode())


def atar_desafio(fila, flujo_sha: str) -> None:
    """La firma de la huella vale solo para esta solicitud: se guarda la huella de su flujo."""
    _modelo().objects.filter(pk=fila.pk, estado=_modelo().PENDIENTE).update(desafio=flujo_sha)


def aprobar(fila, correo: str, ahora: datetime, metodo: str) -> bool:
    """Pendiente → aprobada, si sigue viva, es de `correo` y su cuenta sigue en condiciones. True si quedó aprobada."""
    S = _modelo()
    persona = coord._persona(correo)
    cuenta, _ = _cuenta_de(persona)
    if cuenta is None or cuenta.pk != fila.cuenta_id:
        return False
    return bool(S.objects.filter(pk=fila.pk, persona=persona, estado=S.PENDIENTE, vence__gt=ahora)
                .update(estado=S.APROBADA, metodo=metodo))


def rechazar(fila, correo: str, ahora: datetime, motivo: str) -> bool:
    """Pendiente → rechazada y un fallo en el contador de `entrar` (persona + cuenta), con su línea. True si la rechazó."""
    S = _modelo()
    persona = coord._persona(correo)
    if not S.objects.filter(pk=fila.pk, persona=persona, estado=S.PENDIENTE, vence__gt=ahora).update(estado=S.RECHAZADA):
        return False
    cuenta = fila.cuenta
    usuario = cuenta.username if cuenta is not None else persona
    bloqueos = coord._sumar_fallido(persona, usuario, ahora)
    firma = coord._firma(cuenta) if cuenta is not None else ""
    if firma:
        coord._auditar_fallo(ahora, persona, firma, usuario, motivo, bloqueos)
    return True
