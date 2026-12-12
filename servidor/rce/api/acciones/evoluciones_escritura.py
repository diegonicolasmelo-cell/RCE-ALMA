"""Familia 2d, parte 2: GUARDAR_EVOLUCION y ANULAR_EVENTO (v2/api.gs → svc_evoluciones.gs; commit de Diego 499358a).

Las dos pasan por `_auditar` (como en Diego) y escriben bajo `con_candado`: evolución, cama, procedimientos,
timeline, evaluaciones, reintubación y notificación se guardan todas o ninguna. La lógica vive en
`rce/logica/evolucion_escritura.py` (con `evolucion_comun.py`, `evolucion_efectos.py` y `texto_clinico.py`).

Además de Diego (decisiones 2d-2, en servidor/LEEME.md):
- Topes de entrada (`rce.api.topes`) que no rechazan lo que manda la pantalla: el formulario envía ~400 llaves de
  texto, número, booleano y JSON en texto, y sus cuadros de texto no tienen `maxlength`. Cada texto tiene a lo más
  `TOPE_CAMPO`; el texto clínico, sus bloques y toda llave `*_JSON`, a lo más `TOPE_TEXTO` (el límite de una celda de
  Sheets: lo que Apps Script tampoco podría guardar). Solo los identificadores (cama, turno) y la firma tienen tipo.
- La firma: `autorizar` ya exige que PLAN_FIRMA_KINE sea la del kinesiólogo de la sesión (como Diego); si falta,
  Diego rechaza («Falta firma del kinesiólogo») y la auditoría registra al kine de `ctx`.
- Ninguna de las dos entrega nombre ni RUT (la respuesta trae ids y el texto clínico, que no los lleva).
- Revisión de seguridad del PR #51: un JSON en texto (`*_JSON`, TEXTO_BLOQUES) anidado más de
  `topes.PROFUNDIDAD_MAX` niveles, y un número que no es finito, pasa de `NUMERO_MAX` en valor absoluto o trae
  dígitos que no son ASCII en un campo numérico (toda llave que no sea una columna de texto de EVOLUCIONES ni un
  texto de paso conocido), son VALIDACION antes de escribir nada (antes respondían INTERNO: RecursionError,
  OverflowError o el desborde de una columna entera). PATIENT_ID solo texto."""
import math
import re
from functools import lru_cache

from rce import esquema
from rce.logica import evolucion_escritura as escritura
from rce.logica import kaptus_lote

from .. import topes
from ..registro import accion

TOPE_CAMPO = 5000
TOPE_TEXTO = 50000
_LARGOS = ("TEXTO_GENERADO", "TEXTO_AUTO", "TEXTO_BLOQUES", "PLAN_PLANES", "PLAN_NOTA_TURNO")
_IDS = frozenset(("ID_CAMA", "idCama", "TURNO_KEY", "turnoKey"))
NUMERO_MAX = 1e15       # bajo 2**53 (enteros exactos de JS) y bajo el tope de una columna BIGINT
_NUMERO = re.compile(r"\s*[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\s*")
_TEXTOS_DE_PASO = frozenset(("PAC_NOMBRE", "PAC_RUT", "PAC_COD_HOSPITAL", "PAC_RESIDENTE", "PAC_COD", "PAC_FECHA_INGRESO",
                             "PAC_HORA_INGRESO", "TRANS_MOTIVO", "PATIENT_ID", "patientId", "tipo"))
_SOLO_TEXTO = frozenset(("PLAN_FIRMA_KINE", "TEXTO_GENERADO", "TEXTO_AUTO", "TEXTO_BLOQUES", "tipo", "patientId",
                         "PATIENT_ID"))


def _revisar(datos) -> "dict | None":
    if not isinstance(datos, dict):
        return None
    t = {k: (TOPE_TEXTO if (k in _LARGOS or str(k).endswith("_JSON")) else TOPE_CAMPO) for k in datos}
    t.update({k: 40 for k in _IDS}, PLAN_FIRMA_KINE=200, tipo=40, patientId=80, PATIENT_ID=80)
    return topes.revisar(datos, t, _SOLO_TEXTO, _IDS) or _revisar_numeros_y_json(datos)


def _es_texto_libre(clave) -> bool:
    if clave in _SOLO_TEXTO or clave in _LARGOS or clave in _IDS or clave in _TEXTOS_DE_PASO:
        return True
    if str(clave).endswith("_JSON"):
        return True
    tipo = _tipos_evo().get(clave)
    return tipo is not None and tipo not in esquema.TIPOS_NUMERICOS and tipo != "bool"


@lru_cache(maxsize=1)
def _tipos_evo() -> dict:
    return {c.nombre: c.tipo for c in esquema.hoja("EVOLUCIONES").columnas}


def _revisar_numeros_y_json(datos: dict) -> "dict | None":
    for clave, valor in datos.items():
        nombre = str(clave)[:40]
        if isinstance(valor, str) and (str(clave).endswith("_JSON") or clave == "TEXTO_BLOQUES"):
            if topes.profundidad_json(valor) > topes.PROFUNDIDAD_MAX:
                return topes._err(f"El campo «{nombre}» está anidado demasiado hondo.")
            continue
        if _es_texto_libre(clave):
            continue
        if isinstance(valor, bool) or valor is None:
            continue
        if isinstance(valor, (int, float)):
            n = float(valor) if not isinstance(valor, int) or abs(valor) < 10 ** 300 else math.inf
        elif isinstance(valor, str):
            if any(ch.isdigit() and not ch.isascii() for ch in valor):
                return topes._err(f"El campo «{nombre}» solo acepta dígitos 0-9.")
            if not _NUMERO.fullmatch(valor):
                continue
            n = math.inf if "Infinity" in valor else float(valor)
        else:
            continue
        if not math.isfinite(n) or abs(n) > NUMERO_MAX:
            return topes._err(f"El campo «{nombre}» trae un número fuera de rango.")
    return None


_DETALLES = ("KAP_SED_DETALLE", "KAP_DVA_DETALLE", "KAP_OTRAS_DETALLE")


def _revisar_detalles(datos) -> "dict | None":
    """Revisión del PR #77: el detalle de las bombas (Diego 7.23) se narra en el texto que otra pantalla pinta. Desde
    la pantalla viene sin pasar por el filtro del lote del celular: texto, sin caracteres de código ni RUT, o
    VALIDACION sin escribir (Diego lo narra tal cual)."""
    if not isinstance(datos, dict):
        return None
    malo = topes.texto_libre_seguro(datos, _DETALLES)
    if malo:
        return malo
    for clave in _DETALLES:
        if isinstance(datos.get(clave), str) and kaptus_lote.PULSE_RE_RUT.search(datos[clave]):
            return topes._err(f"El campo «{clave}» no acepta un RUT.")
    return None


@accion("GUARDAR_EVOLUCION", auditada=True)
def guardar_evolucion(datos, ctx, ahora):
    return _revisar(datos) or _revisar_detalles(datos) or escritura.guardar_evolucion(datos, ctx, ahora=ahora)


@accion("ANULAR_EVENTO", auditada=True)
def anular_evento(datos, ctx, ahora):
    return _revisar(datos) or escritura.anular_evento(datos, ctx, ahora=ahora)
