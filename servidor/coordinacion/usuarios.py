"""Usuarios de Kaptus desde Coordinación: ver la dotación (MOVIL_USUARIOS) y agregar a una persona. En Diego no existe:
allí se escribía la fila en la planilla.

- Un kinesiólogo recibe además su firma ACTIVA en KINESIOLOGOS, que es lo que abre el RCE del PC. Los demás roles no.
- La firma son las iniciales de siempre (`dotacion.iniciales_rce`) y no puede repetirse con nadie, sea cual sea el rol:
  `kaptus_lote.firma_de` busca por iniciales, y un médico con las de un kinesiólogo firmaría como él.
- Las dos filas y la línea de auditoría van en una sola transacción bajo el candado `movil`: o todo o nada.
- `admin`, `museo` y `tester` no se escriben desde aquí, y ningún PIN se genera ni se muestra: la persona crea su
  contraseña con el código por correo.
Los errores son códigos; los textos están en la vista. El log no lleva correos ni nombres."""
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from django.db import Error as ErrorDeBase, transaction

from movil import auditoria, codigo, dotacion
from movil.models import CodigoCorreo, Credencial, LlaveHuella, Pase, Sesion
from rce.logica import candado, indivisible, repo

registro_log = logging.getLogger("coordinacion")

KINE = "KINE_CLINICO"
ROLES = {KINE: "Kinesiólogo", "MEDICO": "Médico", "INTERNO": "Interno", "SUPERVISION": "Supervisión",
         "COORDINACION": "Coordinación", "TENS": "TENS"}
TURNOS = ("", "T1", "T2", "T3", "T4", "24 HRS", "SUBROGANCIA", "REEMPLAZO")
LARGO_NOMBRE = 120
ESPERA_CANDADO_S = 10   # hay una persona esperando la página
_TITULO = re.compile(r"^(?:(?:dr|dra|klgo|klga)(?:\.\s*|\s+|$))+", re.IGNORECASE)
_FIRMA = re.compile(r"[A-Z]{2,3}")   # una «А» cirílica daría una firma igual a la vista y distinta para el sistema
_ACCESOS = (Credencial, Sesion, Pase, CodigoCorreo, LlaveHuella)


@dataclass(frozen=True)
class Alta:
    correo: str
    nombre: str
    rol: str
    turno: str
    firma: str


class _Rechazo(Exception):
    """Deshace las dos transacciones cuando la revisión bajo el candado dice que no."""


def _nombre(x) -> str:
    """Nombre y apellido, sin el título (cambiaría la firma). Solo letras, espacio, guion, apóstrofo y punto: así
    ninguna celda de la planilla puede empezar como una fórmula."""
    n = unicodedata.normalize("NFC", " ".join(x.split())) if isinstance(x, str) else ""
    n = _TITULO.sub("", n)
    palabras = n.split()
    if len(palabras) < 2 or len(n) > LARGO_NOMBRE or not all(p[0].isalpha() for p in palabras):
        return ""
    return n if all(c.isalpha() or c in " '-." for c in n) else ""


def _firma_norm(x) -> str:
    texto = unicodedata.normalize("NFD", str(x or "").strip().upper())
    return "".join(c for c in texto if not unicodedata.combining(c))


def revisar(correo, nombre, rol, turno) -> "Alta | str":
    """Los datos tal como quedarían, o el código del primer problema. No escribe."""
    c = codigo.correo_valido(correo)   # el mismo filtro con que después pide su código
    if not c:
        return "CORREO"
    n = _nombre(nombre)
    firma = dotacion.iniciales_rce(n)
    if not _FIRMA.fullmatch(firma):
        return "NOMBRE"
    if rol not in ROLES:
        return "ROL"
    if turno not in TURNOS:
        return "TURNO"
    kines = repo.leer("KINESIOLOGOS")
    # `leer_dotacion` omite filas sin nombre; `correos` las trae todas.
    if c in dotacion.correos() or any(dotacion.correo_normal(k.get("EMAIL")) == c for k in kines):
        return "CORREO_REPETIDO"
    usadas = {_firma_norm(k.get("FIRMA")) for k in kines}
    usadas |= {dotacion.iniciales_rce(u["nombre"]) for u in dotacion.leer_dotacion()}
    if firma in usadas:
        return "FIRMA_USADA"
    return Alta(c, n, rol, turno, firma)


def crear(correo, nombre, rol, turno, quien: str, ahora: datetime) -> "Alta | str":
    """Revisa de nuevo bajo el candado y guarda. Si el correo tuvo acceso antes, esa clave, sesiones, pases, códigos y
    huellas se borran: una persona nueva no hereda un acceso viejo."""
    try:
        # Los accesos viejos (base `default`, adentro) se confirman ANTES que la base clínica. Al revés, si fallara ese
        # commit quedaría el usuario creado con la clave vieja viva. Así, lo peor es borrar un acceso de quien no está en la
        # dotación (no abre nada), y se puede reintentar.
        with candado.bajo_candado("movil", ESPERA_CANDADO_S), transaction.atomic():
            r = revisar(correo, nombre, rol, turno)
            if isinstance(r, str):
                raise _Rechazo(r)
            for modelo in _ACCESOS:
                modelo.objects.filter(correo=r.correo).delete()
            repo.insertar(dotacion.HOJA, {"correo": r.correo, "nombre": r.nombre, "turno": r.turno, "rol": r.rol})
            if r.rol == KINE:
                repo.insertar("KINESIOLOGOS", {"FIRMA": r.firma, "NOMBRE": r.nombre, "EMAIL": r.correo, "APOYO": False,
                                               "ACTIVO": True})
            auditoria.registrar(ahora, quien, "alta_usuario", f"{r.correo}; {r.rol}; {r.turno or 'sin turno'}",
                                obligatoria=True)
        return r
    except _Rechazo as e:
        return e.args[0]
    except candado.Ocupado:
        return "OCUPADO"
    except (indivisible.BitacoraFallo, ErrorDeBase) as e:
        registro_log.error("ALTA_USUARIO_FALLO: %s", type(e).__name__)
        return "NO_GUARDADO"


def listar() -> list:
    """[{nombre, correo, rol, turno, firma}] por nombre. La firma es la de KINESIOLOGOS; si no tiene, sus iniciales."""
    firmas = {dotacion.correo_normal(k.get("EMAIL")): str(k.get("FIRMA") or "").strip() for k in repo.leer("KINESIOLOGOS")}
    return sorted(({"nombre": u["nombre"], "correo": u["correo"], "rol": ROLES.get(u["rol"], u["rol"]), "turno": u["turno"],
                    "firma": firmas.get(u["correo"]) or dotacion.iniciales_rce(u["nombre"])}
                   for u in dotacion.leer_dotacion()), key=lambda u: u["nombre"].casefold())
