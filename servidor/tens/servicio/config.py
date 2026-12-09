"""Configuración, propiedades y auditoría sobre la tabla Ajuste (porta tensLeerConfig, prop/ponerProp, tensAuditar)."""
import math
import re

from tens.formato import numero_json, recortar_js
from tens.logica.tiempo import CONFIG_POR_DEFECTO
from tens.models import Ajuste, Auditoria

PREFIJO_PROP = "prop:"

_DECIMAL = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", re.ASCII)
_BASES = (("0x", 16, re.compile(r"0[xX][0-9a-fA-F]+")), ("0o", 8, re.compile(r"0[oO][0-7]+")),
          ("0b", 2, re.compile(r"0[bB][01]+")))


def _numero_js(texto: str) -> "float | None":
    """Number(texto) para un texto ya recortado y no vacío, y solo si es finito (isFinite); si no, None."""
    try:
        if _DECIMAL.fullmatch(texto):
            n = float(texto)
        else:
            for _, base, patron in _BASES:
                if patron.fullmatch(texto):
                    n = float(int(texto[2:], base))
                    break
            else:
                return None
    except (ValueError, OverflowError):
        return None
    return n if math.isfinite(n) else None


def leer() -> dict:
    """{"config", "escritura", "origenCenso"}: valores por defecto y lo que diga la tabla Ajuste."""
    config = dict(CONFIG_POR_DEFECTO)
    escritura = True
    origen_censo = "ENSAYO"
    for fila in Ajuste.objects.order_by("clave"):
        clave = recortar_js(fila.clave)
        texto = recortar_js(fila.valor or "")
        if clave in config:
            n = _numero_js(texto) if texto != "" else None
            if n is not None:
                config[clave] = numero_json(n)
        elif clave == "escritura":
            escritura = not re.fullmatch(r"(false|no|0)", texto, re.IGNORECASE)
        elif clave == "origenCenso" and texto:
            origen_censo = texto.upper()
    return {"config": config, "escritura": escritura, "origenCenso": origen_censo}


def prop(clave: str) -> "str | None":
    fila = Ajuste.objects.filter(clave=PREFIJO_PROP + clave).first()
    return None if fila is None else fila.valor


def poner_prop(clave: str, valor: object) -> None:
    Ajuste.objects.update_or_create(clave=PREFIJO_PROP + clave, defaults={"valor": str(valor)})


def auditar(ahora, quien, accion, detalle) -> None:
    Auditoria.objects.create(en=ahora, quien=quien or "", accion=accion, detalle=detalle or "")
