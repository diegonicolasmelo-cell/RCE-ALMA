"""POST /rce/gases: la puerta del importador de gases del laboratorio (diseño 6.6 y 6.8; familia 2j).

Reemplaza a `gsaImportarPendientes` + el disparador de las 06:30 de `svc_gsa.gs`: los PDF siguen llegando a la carpeta
de Drive y un Apps Script chico de la cuenta de Diego (no está en este repo) les saca el texto como hoy y lo manda
aquí con la llave del importador. Esta llave solo sirve para esta puerta y esta puerta solo escribe gases
(GSA_IMPORTADAS, su aviso en NOTIFICACIONES y su fila de AUDIT_LOG).

Petición (JSON, cualquier Content-Type, siempre HTTP 200 como Apps Script):
  {"llave": "…", "informes": [{"archivo": "gsa7.pdf", "archivoId": "<id de Drive>", "texto": "…"}
                               | {"archivo": …, "archivoId": …, "error": "Drive no pudo convertir el PDF (…)"}]}
  primero los de la carpeta de entrada y después los de «sin emparejar», a lo más 40, como la cola de Diego.
Respuesta: la de Diego (`importados`, `sinEmparejar`, `repetidos`, `errores`, `reintentados`) más
  `archivos: [{archivoId, destino}]`, con `destino` = «copiados», «sin emparejar» o '' (dejarlo donde está): lo que
  Diego hacía con `moveTo`; el importador mueve el PDF si no está ya en esa carpeta.

Sin RCE_GASES_LLAVE_HASH la puerta responde PUERTA_CERRADA. La llave se compara por su huella SHA-256 en tiempo
constante. El texto del informe trae nombre y RUT: no se guarda ni va al log; al log solo va el tipo de un error."""
import hmac
import logging

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from movil import puerta
from rce.logica import auditoria, gases, js
from tens import reloj
from tens.formato import largo_utf16
from tens.servicio.acceso import sha256
from tens.vistas import _leer_cuerpo, origen_de

from . import solo_lectura
from .vistas import DEMASIADO_GRANDE, OCUPADO, _largo_declarado, a_json, limite_por_origen

registro_log = logging.getLogger("rce")

EMAIL_IMPORTADOR = "importador-gases"
TOPE_TEXTO = 50_000        # un informe del laboratorio pesa unos pocos KB (revisión PR #59: antes 200_000)
TOPE_NOMBRE = 300
TOPE_ERROR = 300


def _err(msg: str, codigo: str) -> dict:
    return {"ok": False, "error": msg, "codigo": codigo}


def llave_valida(llave) -> bool:
    huella = getattr(settings, "RCE_GASES_LLAVE_HASH", "") or ""
    if not huella or not isinstance(llave, str) or not llave:
        return False
    return hmac.compare_digest(sha256(llave).encode(), huella.encode("utf-8", "surrogatepass"))


def revisar_informes(informes) -> "dict | None":
    """El rechazo VALIDACION de una lista de informes mal formada, o None."""
    if not isinstance(informes, list) or not informes:
        return _err("Faltan los informes.", "VALIDACION")
    if len(informes) > gases.MAX_POR_CORRIDA:
        return _err(f"A lo más {gases.MAX_POR_CORRIDA} informes por envío.", "VALIDACION")
    for i, item in enumerate(informes):
        if not isinstance(item, dict):
            return _err(f"El informe {i + 1} no es un objeto.", "VALIDACION")
        for campo, tope in (("archivo", TOPE_NOMBRE), ("archivoId", TOPE_NOMBRE), ("texto", TOPE_TEXTO),
                            ("error", TOPE_ERROR)):
            v = item.get(campo)
            if v is not None and not isinstance(v, str):
                return _err(f"El campo «{campo}» del informe {i + 1} debe ser texto.", "VALIDACION")
            if isinstance(v, str) and largo_utf16(v) > tope:
                return _err(f"El campo «{campo}» del informe {i + 1} pasa de {tope} caracteres.", "VALIDACION")
        if not js.recortar(item.get("archivoId") or ""):
            return _err(f"Al informe {i + 1} le falta archivoId.", "VALIDACION")
    return None


def _auditar(r: dict, ahora) -> None:
    """Como `gsaImportarDesdeTrigger`: una fila por corrida, con el resumen (sin nombres de archivo ni datos)."""
    d = r.get("data") if r.get("ok") and isinstance(r.get("data"), dict) else None
    resumen = (f"{len(d['importados'])} importados, {len(d['sinEmparejar'])} sin emparejar" if d
               else "ERROR " + js.texto(r.get("error")))
    auditoria.auditar(ahora, email=EMAIL_IMPORTADOR, accion="GSA_IMPORTAR", entidad=gases.HOJA, resumen=resumen)


@csrf_exempt
def importar(request):
    if request.method != "POST":
        return HttpResponse(status=405, headers={"Allow": "POST"})
    if not puerta.hay_base_clinica():
        return JsonResponse(_err("SIN_BASE_CLINICA", "INTERNO"))
    ahora = reloj.ahora()
    if limite_por_origen(origen_de(request) or "?", ahora):
        return JsonResponse(OCUPADO)
    largo = _largo_declarado(request)
    if largo < 0 or largo > settings.RCE_API_MAX_BYTES:
        return JsonResponse(DEMASIADO_GRANDE)
    if not getattr(settings, "RCE_GASES_LLAVE_HASH", ""):
        return JsonResponse(_err("PUERTA_CERRADA", "NO_AUTORIZADO"))
    cuerpo = _leer_cuerpo(request)
    if not isinstance(cuerpo, dict):
        return JsonResponse(_err("Petición inválida.", "VALIDACION"))
    if not llave_valida(cuerpo.get("llave")):
        return JsonResponse(_err("Llave no válida.", "NO_AUTORIZADO"))
    if solo_lectura.activo():   # interruptor de solo lectura (bloque 4a): el robot reintenta en su próxima corrida
        return JsonResponse(solo_lectura.respuesta())
    rechazo = revisar_informes(cuerpo.get("informes"))
    if rechazo:
        return JsonResponse(rechazo)
    try:
        r = gases.importar(cuerpo["informes"], ahora)
        _auditar(r, ahora)
    except Exception as e:  # noqa: BLE001 — ni traza ni datos a la respuesta
        registro_log.error("rce.gases: error interno (%s)", type(e).__name__)
        r = _err("Error interno del servidor.", "INTERNO")
    return JsonResponse(a_json(r), json_dumps_params={"ensure_ascii": False, "allow_nan": False})
