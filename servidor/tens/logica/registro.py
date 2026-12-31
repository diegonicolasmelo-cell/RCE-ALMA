"""Validación de forma de un registro entrante (port de tensTextoCorto y tensNormalizarRegistro)."""
import math

from tens.formato import cortar_utf16, es_numero, iso, largo_utf16, leer_iso, numero_json, recortar_js
from tens.logica.pertenencias import parece_rut
from tens.logica.sumas import CLASES

DETALLE_MAX = 40

_INVALIDO = object()  # el `undefined` de Logica.gs: tipo equivocado


def texto_corto(v: object, maximo: int) -> object:
    """None si falta o queda vacío; _INVALIDO si no es texto; si no, recortado a `maximo` unidades UTF-16 (como JS)."""
    if v is None:
        return None
    if not isinstance(v, str):
        return _INVALIDO
    t = recortar_js(v)
    if t == "":
        return None
    return cortar_utf16(t, maximo)  # un sustituto suelto se conserva: sincronizar._cabe lo rechaza con FORMATO


def _redondear(t: object) -> "int | float | None":
    """Un decimal, como Math.round(x*10)/10. None si el resultado no es finito (JS daría Infinity)."""
    r = float(t) * 10 + 0.5
    if not math.isfinite(r):
        return None
    return numero_json(math.floor(r) / 10)


def normalizar(b: object) -> "dict | None":
    """Registro limpio con solo los campos de RegistroTens, o None si la forma no es válida."""
    if not isinstance(b, dict):
        return None
    pid = b.get("pid")
    if not isinstance(pid, str) or not pid or largo_utf16(pid) > 64:
        return None
    cama = b.get("cama")
    if not es_numero(cama):
        return None
    tipo = b.get("tipo")
    if tipo not in ("TEMPERATURA", "PERDIDA"):
        return None
    h = leer_iso(b.get("horaControl"))  # sin Z ni desfase → None (diferencia deliberada 5)
    if h is None:
        return None
    corrige = b.get("corrige")
    if corrige is not None and (not isinstance(corrige, str) or not corrige or largo_utf16(corrige) > 64):
        return None
    anulado = b.get("anulado") is True
    temp_c = b.get("tempC")
    if temp_c is not None and not es_numero(temp_c):
        return None
    clase = b.get("clase")
    temp_r = None
    if temp_c is not None:
        temp_r = _redondear(temp_c)
        if temp_r is None:
            return None  # Logica.gs guardaría Infinity, que no se puede serializar a JSON
    if clase is not None and clase not in CLASES:
        return None
    ml = b.get("ml")
    if ml is not None and (not es_numero(ml) or math.floor(ml) != ml or ml <= 0):
        return None
    detalle = texto_corto(b.get("detalle"), DETALLE_MAX)
    no_medida = texto_corto(b.get("noMedida"), 60)
    obs = texto_corto(b.get("obs"), 140)
    motivo = texto_corto(b.get("motivo"), 140)
    if _INVALIDO in (detalle, no_medida, obs, motivo):
        return None
    if detalle is not None:  # R6: también en una anulación
        if tipo != "PERDIDA" or clase != "OTRA":
            return None
        # Sobre el texto completo (el recorte puede partir un RUT y dejar la mitad guardada) y sobre lo que se guarda
        # (el recorte puede quitar justo lo que hacía que no pareciera un RUT).
        if parece_rut(b.get("detalle")) or parece_rut(detalle):
            return None
    if anulado and corrige is None:
        return None
    if not anulado:
        if tipo == "TEMPERATURA" and temp_c is None:
            return None
        if tipo == "PERDIDA" and (clase is None or (ml is None and no_medida is None)):
            return None
        if tipo == "PERDIDA" and clase == "OTRA" and (detalle is None or ml is None or no_medida is not None):
            return None  # R6: siempre medida y con nombre; Logica.gs la acepta sin detalle y con noMedida
    return {
        "id": b.get("id"), "pid": pid, "cama": numero_json(cama), "tipo": tipo, "horaControl": iso(h),
        "tempC": temp_r,
        "clase": clase, "ml": None if ml is None else numero_json(ml), "detalle": detalle,
        "noMedida": no_medida, "obs": obs, "autor": "", "corrige": corrige, "anulado": anulado, "motivo": motivo,
        "recibidoEn": None, "revisar": False,
    }
