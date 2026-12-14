"""Entrar con huella o Face ID, verificado por el servidor (WebAuthn; MOVIL_HUELLA, apagado por defecto; además exige
MOVIL_SIN_LLAVE). Es otra forma de abrir la sesión del turno: la clave siempre sigue sirviendo.

- El teléfono crea una llave y guarda la parte privada; aquí queda solo la pública. La huella y la cara no salen de él.
- Activar exige sesión Y la clave: un teléfono que quedó abierto no deja a otro agregar su llave.
- Cada llave va amarrada a la clave con que se activó (`clave_marca`). Al definirla, recuperarla o emitir un PIN temporal,
  por cualquier vía y aunque la función esté apagada, las llaves de esa persona dejan de valer solas.
- Entrar no pide el correo y toda negativa es HUELLA_NO_RECONOCIDA: nada dice si alguien es de la unidad. Al log no va nada;
  a la auditoría, solo el motivo, y solo si la llave es conocida.
- El desafío dura 5 minutos y se gasta ANTES de verificar. Sin su línea de auditoría (en la bitácora
  o, si está dañada, en la de repuesto) no hay sesión, ni llave nueva ni borrada.
- El teléfono confirma que lo desbloqueó alguien registrado EN ESE teléfono, no quién: por eso es solo para teléfonos propios.

`fido2` se importa recién al verificar: el código se puede desplegar sin ella mientras esto siga apagado."""
import functools
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db import IntegrityError, OperationalError, transaction

from rce.logica import indivisible
from tens.formato import iso
from tens.servicio import acceso, limite

from . import auditoria, dotacion, ingreso, llaves, pases
from .models import Credencial, DesafioHuella, LlaveHuella, Sesion

registro_log = logging.getLogger("movil")
MAX_LLAVES = 5
MINUTOS_DESAFIO = 5
ESPERA_TELEFONO_MS = 60_000
ALGORITMOS = (-7, -257)   # ES256 y RS256: los que usan iPhone, Android y Windows
MAX_ID = 1023             # bytes; el tope de la norma
MAX_PUBLICA = 4096
EQUIPOS = ("iPhone", "Teléfono Android")
OPCIONES, FALLOS = "mh:o:", "mh:f:"
NO_RECONOCIDA = "HUELLA_NO_RECONOCIDA"


def activo() -> bool:
    return bool(getattr(settings, "MOVIL_HUELLA", False)) and llaves.modo_sin_llave()


def rp_id() -> str:
    """El dominio al que quedan atadas las llaves: el del origen configurado. Si cambia, se activan de nuevo."""
    return urlsplit(settings.MOVIL_HUELLA_ORIGEN).hostname or ""


def _marca(cred: Credencial) -> str:
    return acceso.sha256(cred.pin_hash)


def _clave_vigente(cred: "Credencial | None") -> bool:
    return cred is not None and bool(cred.pin_hash) and not cred.temporal


def _reintentable(accion):
    """Base ocupada o sin línea de auditoría: no quedó nada hecho y se puede repetir. Un interbloqueo se reintenta aquí
    solo dentro de `_todo_junto`."""
    @functools.wraps(accion)
    def envuelta(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
        try:
            return accion(cuerpo, ahora, origen)
        except indivisible.BitacoraFallo:
            return acceso.error("OCUPADO_REINTENTAR")
        except OperationalError as e:
            if acceso.base_ocupada(e):
                return acceso.error("OCUPADO_REINTENTAR")
            raise
    return envuelta


def _todo_junto(hacer):
    """`hacer()` en una transacción, repetida si fue víctima de un interbloqueo (la base ya la deshizo entera)."""
    for intento in range(1, ingreso.INTENTOS_ABRIR + 1):
        try:
            with transaction.atomic():
                return hacer()
        except OperationalError as e:
            if intento == ingreso.INTENTOS_ABRIR or not e.args or e.args[0] != ingreso._INTERBLOQUEO:
                raise
    raise AssertionError("inalcanzable")


# ---------------------------------------------------------------------------
# Desafíos
# ---------------------------------------------------------------------------

def _crear_desafio(tipo: str, ahora: datetime, correo: str = "", marca: str = "") -> tuple:
    """(flujo, desafío en base64url). De los dos, el flujo se guarda solo como huella."""
    # Por llave primaria: un borrado por rango cruzaría candados con los que se están creando.
    vencidos = list(DesafioHuella.objects.filter(vence__lte=ahora).values_list("pk", flat=True)[:500])
    if vencidos:
        DesafioHuella.objects.filter(pk__in=vencidos).delete()
    flujo, desafio = secrets.token_hex(32), secrets.token_urlsafe(32)
    DesafioHuella.objects.create(flujo_sha=acceso.sha256(flujo), tipo=tipo, correo=correo, desafio=desafio,
                                 clave_marca=marca, vence=ahora + timedelta(minutes=MINUTOS_DESAFIO))
    return flujo, desafio


def _gastar_desafio(flujo, tipo: str, ahora: datetime, correo: str = "") -> "DesafioHuella | None":
    """El desafío, ya gastado; None si no existe, venció, es de otra persona o se usó. De dos a la vez, gana uno."""
    if not isinstance(flujo, str) or len(flujo) != 64:
        return None
    vivo = DesafioHuella.objects.filter(flujo_sha=acceso.sha256(flujo), tipo=tipo, correo=correo, usado_en=None,
                                        vence__gt=ahora)
    fila = vivo.first()
    return fila if fila and vivo.filter(pk=fila.pk).update(usado_en=ahora) else None


# ---------------------------------------------------------------------------
# Verificación (lo único que usa fido2)
# ---------------------------------------------------------------------------

def _servidor():
    from fido2.server import Fido2Server, reject_cross_origin
    from fido2.webauthn import PublicKeyCredentialRpEntity
    logging.getLogger("fido2").setLevel(logging.WARNING)   # en INFO anota el id de cada llave
    origen = settings.MOVIL_HUELLA_ORIGEN
    # Origen exacto: por defecto la librería acepta cualquier subdominio y que otra página la muestre en un marco.
    return Fido2Server(PublicKeyCredentialRpEntity(id=rp_id(), name="Kaptus"), attestation="none",
                       allowed_algorithms=ALGORITMOS, verify_origin=lambda o: o == origen,
                       verify_top_origin=reject_cross_origin)


def _estado(desafio: DesafioHuella) -> dict:
    return {"challenge": desafio.desafio, "user_verification": "required", "allowed_algorithms": list(ALGORITMOS)}


def _verificar_registro(desafio: DesafioHuella, respuesta):
    """Los datos del teléfono ya verificados, o None. La respuesta es ajena: cualquier error al leerla es un rechazo."""
    from fido2.webauthn import RegistrationResponse
    try:
        datos = _servidor().register_complete(_estado(desafio), RegistrationResponse.from_dict(respuesta))
    except Exception:  # noqa: BLE001
        return None
    nueva = datos.credential_data
    return datos if 0 < len(nueva.credential_id) <= MAX_ID and len(bytes(nueva)) <= MAX_PUBLICA else None


def _verificar_ingreso(desafio: DesafioHuella, llave: LlaveHuella, respuesta) -> "int | None":
    """El contador que trae la firma, o None si no vale."""
    from fido2.webauthn import AttestedCredentialData, AuthenticationResponse
    try:
        r = AuthenticationResponse.from_dict(respuesta)
        _servidor().authenticate_complete(_estado(desafio), [AttestedCredentialData(bytes(llave.publica))], r)
        if r.response.user_handle and not hmac.compare_digest(bytes(r.response.user_handle), _id_usuario(llave.correo)):
            return None
        return int(r.response.authenticator_data.counter)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Piezas
# ---------------------------------------------------------------------------

def _b64u(b: bytes) -> str:
    from base64 import urlsafe_b64encode
    return urlsafe_b64encode(b).rstrip(b"=").decode()


def _id_usuario(correo: str) -> bytes:
    """Identificador estable de la persona para el teléfono, sin su correo. Al reactivar, la llave nueva reemplaza a la
    anterior en vez de acumularse."""
    return hmac.new(ingreso._pimienta().encode(), b"huella:" + correo.encode(), hashlib.sha256).digest()


def _sha_credencial(b64u) -> str:
    return acceso.sha256(b64u) if isinstance(b64u, str) and 0 < len(b64u) <= 1400 else "-"


def _vigentes(cred: "Credencial | None"):
    """Las llaves de esta persona que hoy abren: de este dominio y activadas con la clave de ahora."""
    if not _clave_vigente(cred):
        return LlaveHuella.objects.none()
    return LlaveHuella.objects.filter(correo=cred.correo, rp_id=rp_id(), clave_marca=_marca(cred)).order_by("id")


def _publica(llave: LlaveHuella) -> dict:
    return {"id": llave.pk, "credencial": llave.credencial_id, "equipo": llave.equipo, "copiable": llave.copiable,
            "creada": iso(llave.creada), "ultimoUso": iso(llave.ultimo_uso) if llave.ultimo_uso else ""}


def _lista(correo: str) -> list:
    return [_publica(x) for x in _vigentes(Credencial.objects.filter(correo=correo).first())]


def para_el_ingreso(correo: str) -> dict:
    """Lo que `login` agrega con la función encendida: le dice a la app si ofrecer activarla y si la llave que recuerda
    este teléfono sigue viva. Apagada, nada (ni una consulta)."""
    if not activo():
        return {}
    try:
        return {"huella": {"rpId": rp_id(), "llaves": _lista(correo)}}
    except Exception as e:  # noqa: BLE001 — la sesión ya está abierta: sin esto se entra igual
        registro_log.warning("movil: no se pudieron leer las huellas (%s)", type(e).__name__)
        return {}


def _bloquear(correo: str) -> "Credencial | None":
    """La fila de la clave, tomada: ordena esto con cualquier cambio de clave de la misma persona."""
    return Credencial.objects.select_for_update().filter(correo=correo).first()


def _con_pase(r: dict, ficha: "dict | None", ahora: datetime) -> None:
    """Agrega el pase a quien le corresponde. Si falla, se sigue sin pase; pero si ese fallo se llevó la transacción entera,
    nada de lo hecho va a quedar: se dice, y antes de anotarlo."""
    if ficha is not None and pases.recibe_pase(ficha):
        r.update(pases.emitir(ficha, ahora))
        if transaction.get_rollback():
            raise OperationalError(ingreso._INTERBLOQUEO, "deadlock")


# ---------------------------------------------------------------------------
# Activar (con sesión; la puerta ya la revisó)
# ---------------------------------------------------------------------------

@_reintentable
def opciones_registro(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    cred, rechazo = ingreso.probar_clave(correo, cuerpo.get("pin"), ahora, origen)
    if rechazo:
        return rechazo
    vigentes = list(_vigentes(cred))
    if len(vigentes) >= MAX_LLAVES:
        return acceso.error("HUELLA_TOPE")
    flujo, desafio = _crear_desafio(DesafioHuella.REGISTRO, ahora, correo, _marca(cred))
    ficha = dotacion.ficha(correo)
    return {"ok": True, "flujo": flujo, "opciones": {
        "challenge": desafio, "rp": {"id": rp_id(), "name": "Kaptus"},
        "user": {"id": _b64u(_id_usuario(correo)), "name": correo, "displayName": (ficha and ficha["nombre"]) or correo},
        "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in ALGORITMOS],
        "excludeCredentials": [{"type": "public-key", "id": x.credencial_id} for x in vigentes],
        "authenticatorSelection": {"authenticatorAttachment": "platform", "userVerification": "required",
                                   "residentKey": "discouraged"},
        "attestation": "none", "timeout": ESPERA_TELEFONO_MS}}


@_reintentable
def registrar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    desafio = _gastar_desafio(cuerpo.get("flujo"), DesafioHuella.REGISTRO, ahora, correo)
    if desafio is None:
        return acceso.error("HUELLA_VENCIDA")
    datos = _verificar_registro(desafio, cuerpo.get("respuesta"))
    if datos is None:
        return acceso.error("HUELLA_NO_VALIDA")
    equipo = cuerpo.get("equipo")
    equipo = equipo if isinstance(equipo, str) and equipo in EQUIPOS else "Teléfono"
    nueva = datos.credential_data
    credencial = _b64u(nueva.credential_id)

    def guardar() -> dict:
        cred = _bloquear(correo)
        if ingreso.sesion_vigente(cuerpo["sesion"], ahora) != correo:   # la cerraron desde otro teléfono («Quitar»)
            return acceso.error("SESION_INVALIDA")
        if not _clave_vigente(cred) or _marca(cred) != desafio.clave_marca:   # cambió mientras el teléfono la creaba
            return acceso.error("HUELLA_VENCIDA")
        vigentes = [x.pk for x in _vigentes(cred)]
        # Las que ya no abren (clave anterior, otro dominio) se van recién aquí: una puede ser esta misma llave.
        LlaveHuella.objects.filter(correo=correo).exclude(pk__in=vigentes).delete()
        if len(vigentes) >= MAX_LLAVES:
            return acceso.error("HUELLA_TOPE")
        llave = LlaveHuella.objects.create(
            correo=correo, credencial_sha=_sha_credencial(credencial), credencial_id=credencial, publica=bytes(nueva),
            contador=datos.counter, copiable=datos.is_backup_eligible(), rp_id=rp_id(), equipo=equipo,
            clave_marca=desafio.clave_marca, creada=ahora)
        # La línea vive en la base clínica y se confirma antes que la llave: sin ella no hay llave.
        auditoria.registrar(ahora, correo, "huella_activada", equipo, obligatoria=True)
        return {"ok": True, "llave": _publica(llave)}

    try:
        return _todo_junto(guardar)
    except IntegrityError:   # esa llave ya es de alguien
        return acceso.error("HUELLA_NO_VALIDA")


# ---------------------------------------------------------------------------
# Entrar (sin sesión)
# ---------------------------------------------------------------------------

@_reintentable
def opciones_ingreso(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    """No mira nada del cuerpo: el teléfono elige la llave con el id que guardó."""
    clave = limite.clave(OPCIONES, origen)
    if limite.excedido(clave, acceso.a_ms(ahora), *settings.MOVIL_HUELLA_LIMITE_OPCIONES):
        return acceso.error("OCUPADO_REINTENTAR")
    limite.anotar(clave, acceso.a_ms(ahora))
    flujo, desafio = _crear_desafio(DesafioHuella.INGRESO, ahora)
    return {"ok": True, "flujo": flujo, "opciones": {"challenge": desafio, "rpId": rp_id(), "userVerification": "required",
                                                     "timeout": ESPERA_TELEFONO_MS}}


@_reintentable
def ingresar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    """La misma sesión que `login`. No mira ni limpia el bloqueo por claves erradas: si lo mirara, cualquiera dejaría fuera a
    otro errando su clave."""
    fallos = limite.clave(FALLOS, origen)
    if limite.excedido(fallos, acceso.a_ms(ahora), *settings.MOVIL_HUELLA_LIMITE_FALLOS):
        return acceso.error("OCUPADO_REINTENTAR")

    def rechazo(llave: "LlaveHuella | None" = None, motivo: str = "") -> dict:
        limite.anotar(fallos, acceso.a_ms(ahora))
        if llave is not None:
            auditoria.registrar(ahora, llave.correo, "huella_rechazada", motivo)
        return acceso.error(NO_RECONOCIDA)

    respuesta = cuerpo.get("respuesta")
    desafio = _gastar_desafio(cuerpo.get("flujo"), DesafioHuella.INGRESO, ahora)
    if desafio is None or not isinstance(respuesta, dict):
        return rechazo()
    llave = LlaveHuella.objects.filter(credencial_sha=_sha_credencial(respuesta.get("id")), rp_id=rp_id()).first()
    if llave is None:
        return rechazo()
    contador = _verificar_ingreso(desafio, llave, respuesta)
    if contador is None:
        return rechazo(llave, "firma")
    ingreso.purgar_sesiones(ahora)   # como en `login`: antes de bloquear
    pases.limpiar(ahora)
    r = _todo_junto(lambda: _abrir(llave, contador, ahora))
    return rechazo(llave, r) if isinstance(r, str) else {**r, **para_el_ingreso(llave.correo)}


def _abrir(llave: LlaveHuella, contador: int, ahora: datetime) -> "dict | str":
    """La sesión (y el pase), o el motivo del rechazo. Entre la firma y esto pudo cambiar la clave, quitarse la llave,
    usarse una copia o salir la persona de la dotación: todo se vuelve a mirar con su fila tomada."""
    correo = llave.correo
    cred = _bloquear(correo)
    hoy = LlaveHuella.objects.select_for_update().filter(pk=llave.pk, correo=correo).first()
    if hoy is None or not _clave_vigente(cred) or hoy.clave_marca != _marca(cred):
        return "clave cambiada o huella quitada"
    if (hoy.contador or contador) and contador <= hoy.contador:   # si el teléfono cuenta, siempre sube; iCloud manda 0
        return "contador"
    ficha = dotacion.ficha(correo)
    if ficha is None:
        return "fuera de la dotación"
    LlaveHuella.objects.filter(pk=hoy.pk).update(contador=contador, ultimo_uso=ahora)
    token, vence = ingreso.abrir_sesion(correo, ahora)
    r = {"ok": True, "correo": correo, "sesion": token, "vence": iso(vence)}
    _con_pase(r, ficha, ahora)
    auditoria.registrar(ahora, correo, "login_huella", "servidor", obligatoria=True)   # al final: sin línea, nada
    return r


# ---------------------------------------------------------------------------
# Mi cuenta (con sesión)
# ---------------------------------------------------------------------------

def listar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    return {"ok": True, "rpId": rp_id(), "llaves": _lista(correo)}


@_reintentable
def quitar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    """Para un teléfono perdido: borra su llave y además cierra las otras sesiones y todos los pases (duran 90 días), que
    ese teléfono puede tener guardados. Quien lo pide sigue adentro, con un pase nuevo si le corresponde."""
    correo, pk = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora), cuerpo.get("id")
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    if not isinstance(pk, int) or isinstance(pk, bool) or not 0 < pk < 2 ** 63:
        return acceso.error("HUELLA_NO_EXISTE")
    ficha = dotacion.ficha(correo)

    def borrar() -> dict:
        _bloquear(correo)
        # Mientras se esperaba la fila pudo cambiar la clave, y con eso cerrarse esta sesión: ya no manda sobre las demás.
        if ingreso.sesion_vigente(cuerpo["sesion"], ahora) != correo:
            return acceso.error("SESION_INVALIDA")
        llave = LlaveHuella.objects.filter(pk=pk, correo=correo).first()
        if llave is None:
            return acceso.error("HUELLA_NO_EXISTE")
        llave.delete()
        Sesion.objects.filter(correo=correo).exclude(huella=acceso.sha256(cuerpo["sesion"])).delete()
        pases.revocar(correo)
        r = {"ok": True, "llaves": _lista(correo)}
        _con_pase(r, ficha, ahora)
        auditoria.registrar(ahora, correo, "huella_quitada", llave.equipo, obligatoria=True)
        return r

    return _todo_junto(borrar)
