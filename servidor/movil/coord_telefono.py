"""El lado del celular de «Entrar a Coordinación confirmando en el teléfono» (Manuel, 17-dic-2026; la lógica común está en
`rce/logica/coordinacion_telefono.py`).

SOLO con huella o Face ID verificada por el servidor (Manuel, 18-dic-2026; revisión B1): no hay camino por PIN, y lo que
decide es el servidor, nunca lo que declara el teléfono. Aprobar exige SIEMPRE una firma WebAuthn válida de una llave viva
de la MISMA persona (`huella._vigentes`, la llave se busca por el id que viene DENTRO de la firma) sobre el desafío atado a
esa solicitud. Sin MOVIL_HUELLA o sin llave viva no se aprueba: hay que entrar en el PC con clave + código.

Las cuatro acciones exigen la sesión del celular (aunque MOVIL_EXIGIR_SESION esté apagado) y solo ven la solicitud
pendiente de ESE correo: la de otra persona no existe para este teléfono (SOLICITUD_VENCIDA, igual que una vencida).
- `coordPendiente`: la solicitud viva, con tres números (el de la pantalla y dos más, en orden al azar) y las llaves vivas
  de la persona (`llaves`, ids base64url) para que el teléfono sepa si tiene una. Si la persona tiene una solicitud pero
  ninguna llave viva (o la huella está apagada), `solicitud` es null y `aviso` es SIN_HUELLA: entrar en el PC con clave.
- `coordOpcionesHuella`: un desafío de WebAuthn atado a esa solicitud (`movil/huella.py`: dura 5 minutos, se gasta
  antes de verificar y su flujo queda solo como huella), con las llaves vivas de la persona como permitidas.
- `coordAprobar`: el número elegido y la firma. Un número equivocado rechaza la solicitud y cuenta como fallo de
  Coordinación. Un `pin` que llegue se ignora.
- `coordRechazar`: «No fui yo». Rechaza y cuenta como fallo.
La sesión de Coordinación no se abre aquí: la retira la pantalla que la pidió (COORD_SOLICITUD)."""
from datetime import datetime

from django.db import transaction

from rce.logica import coordinacion_telefono as tel
from tens.servicio import acceso

from . import auditoria, huella, ingreso
from .models import Credencial, LlaveHuella

TIPO_DESAFIO = "coord"   # DesafioHuella.tipo: ni registro ni ingreso, sirve solo para aprobar una solicitud
VENCIDA = "SOLICITUD_VENCIDA"
SIN_HUELLA = "SIN_HUELLA"


def _correo(cuerpo: dict, ahora: datetime) -> "str | None":
    return ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)


def _fila(cuerpo: dict, correo: str, ahora: datetime):
    """La pendiente de esta persona, solo si es la que el teléfono nombra (`id`)."""
    pk = cuerpo.get("id")
    if not isinstance(pk, int) or isinstance(pk, bool) or not 0 < pk < 2 ** 63:
        return None
    fila = tel.pendiente_de(correo, ahora)
    return fila if fila is not None and fila.pk == pk else None


def _vigentes(correo: str):
    """Las llaves vivas de esta persona; ninguna si la huella está apagada."""
    if not huella.activo():
        return LlaveHuella.objects.none()
    return huella._vigentes(Credencial.objects.filter(correo=correo).first())


def pendiente(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _correo(cuerpo, ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    fila = tel.pendiente_de(correo, ahora)
    if fila is None:
        return {"ok": True, "solicitud": None}
    llaves = [x.credencial_id for x in _vigentes(correo)]
    if not llaves:
        return {"ok": True, "solicitud": None, "aviso": SIN_HUELLA}
    return {"ok": True, "solicitud": {**tel.para_el_telefono(fila, ahora), "llaves": llaves}}


@huella._reintentable
def opciones_huella(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _correo(cuerpo, ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    fila = _fila(cuerpo, correo, ahora)
    if fila is None:
        return acceso.error(VENCIDA)
    llaves = [x.credencial_id for x in _vigentes(correo)]
    if not llaves:
        return acceso.error(SIN_HUELLA)
    flujo, desafio = huella._crear_desafio(TIPO_DESAFIO, ahora, correo)
    tel.atar_desafio(fila, acceso.sha256(flujo))
    return {"ok": True, "flujo": flujo, "opciones": {
        "challenge": desafio, "rpId": huella.rp_id(), "userVerification": "required", "timeout": huella.ESPERA_TELEFONO_MS,
        "allowCredentials": [{"type": "public-key", "id": x} for x in llaves]}}


def _firma_valida(cuerpo: dict, correo: str, fila, ahora: datetime) -> bool:
    """La firma de una llave viva de esta persona sobre el desafío de ESTA solicitud. El desafío se gasta antes."""
    flujo, respuesta = cuerpo.get("flujo"), cuerpo.get("respuesta")
    desafio = huella._gastar_desafio(flujo, TIPO_DESAFIO, ahora, correo)
    if desafio is None or not fila.desafio or acceso.sha256(flujo) != fila.desafio or not isinstance(respuesta, dict):
        return False
    llave = _vigentes(correo).filter(credencial_sha=huella._sha_credencial(respuesta.get("id"))).first()
    if llave is None:
        return False
    contador = huella._verificar_ingreso(desafio, llave, respuesta)
    if contador is None:
        auditoria.registrar(ahora, correo, "huella_rechazada", "coordinación: firma")
        return False
    with transaction.atomic():
        hoy = LlaveHuella.objects.select_for_update().filter(pk=llave.pk, correo=correo).first()
        if hoy is None or ((hoy.contador or contador) and contador <= hoy.contador):   # como `huella._abrir`
            auditoria.registrar(ahora, correo, "huella_rechazada", "coordinación: contador")
            return False
        LlaveHuella.objects.filter(pk=hoy.pk).update(contador=contador, ultimo_uso=ahora)
    return True


@huella._reintentable
def aprobar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _correo(cuerpo, ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    fila = _fila(cuerpo, correo, ahora)
    if fila is None:
        return acceso.error(VENCIDA)
    if not tel.numero_correcto(fila, cuerpo.get("numero")):
        tel.rechazar(fila, correo, ahora, tel.MOTIVO_NUMERO)
        return acceso.error("NUMERO_EQUIVOCADO")
    if not _vigentes(correo).exists():
        return acceso.error(SIN_HUELLA)
    if not _firma_valida(cuerpo, correo, fila, ahora):
        return acceso.error(huella.NO_RECONOCIDA)
    if not tel.aprobar(fila, correo, ahora, "huella"):
        return acceso.error(VENCIDA)
    auditoria.registrar(ahora, correo, "coordinacion_aprobada", "huella")
    return {"ok": True}


def rechazar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _correo(cuerpo, ahora)
    if correo is None:
        return acceso.error("SESION_INVALIDA")
    fila = _fila(cuerpo, correo, ahora)
    if fila is None or not tel.rechazar(fila, correo, ahora, tel.MOTIVO_NO_FUI_YO):
        return acceso.error(VENCIDA)
    return {"ok": True}
