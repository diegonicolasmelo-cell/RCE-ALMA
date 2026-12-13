"""El PASE del login (svc_pautas.gs `pau_crearPase`, `pau_sesion`, `pau_exigir`, `pau_revocarPases`, y
svc_movil_auditoria.gs `mau_sesion`; RCE-KINE 0b22283).

- Quién lo recibe (`mov_login`, svc_movil.gs l. 412-417): con el PIN correcto, quien en la dotación tiene rol
  SUPERV…/COORD… (`pau_esRolPautas`) o la marca «admin» (`mov_esSi_` de la columna I). La respuesta del login trae
  además `pase` y `paseVence` (ISO).
- Vigencia (`pau_HORAS_PASE`, l. 19-21): 90 días desde el login. Se guarda solo la huella (SHA-256) del pase; el
  pase viaja al teléfono y no se vuelve a ver. Al crear uno se borran los vencidos.
- Uso en pautas (`pau_sesion`, l. 97-108): un pase que no es texto de al menos 20 caracteres, que no existe o que
  venció no sirve; y el rol se vuelve a mirar en la dotación EN ESE MOMENTO: si ya no es SUPERV…/COORD…, no sirve
  (aunque siga siendo admin). Rechazo: SESION_PAUTAS.
- Uso en la auditoría (`mau_sesion`, l. 27-36): pase vigente y la fila del usuario dice «admin» EN ESE MOMENTO.
  Rechazo: NO_AUTORIZADO.

Diferencias deliberadas (más estrictas, servidor/LEEME.md): el pase vive en `movil.Pase` (base default), no en
Propiedades del script; un pase de más de 200 caracteres no se busca; cambiar el PIN o emitir un PIN temporal de
coordinación borra los pases del correo (en Diego solo los borra `supervisionCrearUsuarios`); con
MOVIL_EXIGIR_SESION el pase tiene que ser de la misma persona que la sesión (lo revisa la puerta)."""
import logging
import secrets
from datetime import datetime, timedelta, timezone

from django.db import OperationalError, transaction

from tens.formato import iso
from tens.servicio import acceso

from . import dotacion
from .models import Pase

DIAS_PASE = 90
registro_log = logging.getLogger("movil")
SESION_PAUTAS = {"ok": False, "error": "SESION_PAUTAS"}
NO_AUTORIZADO = {"ok": False, "error": "NO_AUTORIZADO"}


def es_rol_pautas(rol) -> bool:
    """pau_esRolPautas: el rol (en mayúsculas) empieza con SUPERV o COORD."""
    r = ("" if rol is None else str(rol)).upper()
    return r.startswith("SUPERV") or r.startswith("COORD")


def recibe_pase(ficha: dict) -> bool:
    """mov_login: `pau_esRolPautas(u.rol) || u.admin`."""
    return es_rol_pautas(ficha["rol"]) or bool(ficha["admin"])


def limpiar(ahora: datetime) -> None:
    """Borra los pases vencidos, de cualquiera. Como Diego, en un `try`: la limpieza no bloquea el ingreso."""
    try:
        with transaction.atomic():
            Pase.objects.filter(vence__lte=ahora).delete()
    except Exception as e:  # noqa: BLE001
        registro_log.warning("movil: no se pudieron limpiar los pases vencidos (%s)", type(e).__name__)


def crear(ficha: dict, ahora: datetime) -> dict:
    """pau_crearPase: {pase, paseVence}. Los vencidos se borran antes, en `limpiar`. Como Diego, NO revoca los pases vigentes anteriores de la misma persona: cada
    login deja uno más vivo hasta su vencimiento. Rol y nombre se recortan al largo del modelo (son informativos: en
    cada uso se releen de la dotación)."""
    pase = secrets.token_hex(32)
    vence = ahora.astimezone(timezone.utc) + timedelta(hours=24 * DIAS_PASE)   # ms exactos, como Date.now() + …
    Pase.objects.create(huella=acceso.sha256(pase), correo=ficha["correo"][:254], rol=ficha["rol"].upper()[:100],
                        nombre=(ficha["nombre"] or "")[:200], creado=ahora, vence=vence)
    return {"pase": pase, "paseVence": iso(vence)}


def emitir(ficha: dict, ahora: datetime) -> dict:
    """La emisión del pase en el login: si falla (tabla sin migrar, base caída, dato que no cabe), el login sigue sin
    pase, en su propio punto de guardado para no romper la transacción de quien llama (la sesión ya abierta queda).
    Al log va solo el tipo de excepción: nunca el pase, el PIN ni el correo.
    Un interbloqueo o una espera vencida sí se relanza: en MariaDB deshace también lo de quien llama (la sesión)."""
    try:
        with transaction.atomic():
            return crear(ficha, ahora)
    except OperationalError as e:
        if acceso.base_ocupada(e):
            raise
        registro_log.warning("movil: no se pudo emitir el pase (%s)", type(e).__name__)
        return {}
    except Exception as e:  # noqa: BLE001 — el pase no debe romper el ingreso
        registro_log.warning("movil: no se pudo emitir el pase (%s)", type(e).__name__)
        return {}


def revocar(correo: str) -> None:
    """pau_revocarPases: borra los pases de ese correo."""
    Pase.objects.filter(correo=dotacion.correo_normal(correo)).delete()


def _vigente(pase, ahora: datetime) -> "Pase | None":
    if not isinstance(pase, str) or len(pase) < 20 or len(pase) > 200:
        return None
    return Pase.objects.filter(huella=acceso.sha256(pase), vence__gt=ahora).first()


def correo_de(pase, ahora: datetime) -> "str | None":
    """El correo dueño de un pase vigente (sin mirar el rol), o None. Lo usa la puerta con MOVIL_EXIGIR_SESION."""
    p = _vigente(pase, ahora)
    return p.correo if p else None


def sesion_pautas(pase, ahora: datetime) -> "dict | None":
    """pau_sesion: {correo, rol, nombre} con el rol de HOY en la dotación, o None."""
    p = _vigente(pase, ahora)
    if p is None:
        return None
    u = dotacion.ficha(p.correo)
    if u is None or not es_rol_pautas(u["rol"]):
        return None
    return {"correo": p.correo, "rol": u["rol"].upper(), "nombre": u["nombre"] or p.nombre}


def sesion_admin(pase, ahora: datetime) -> "dict | None":
    """mau_sesion: {correo, nombre} si el dueño del pase tiene HOY la marca «admin», o None."""
    p = _vigente(pase, ahora)
    if p is None:
        return None
    u = dotacion.ficha(p.correo)
    if u is None or not u["admin"]:
        return None
    return {"correo": u["correo"], "nombre": u["nombre"]}
