"""La salida de una corrida de cifras: SOLO números, con claves que no pueden ser datos de una persona.

Lo mismo hace `scripts/rce-cifras.cjs` del lado Google (misma regla, mismo `claves.json`); si cambia una, cambia la otra.

Reglas (`sanear`):
- Se descartan enteras las claves de `claves.json["descartar"]` (`detalle`, `diferencias`, `avisos`, `textoREM`…: traen
  nombres o texto).
- Un texto se descarta, salvo las enumeraciones declaradas (`fuente`: EVOLUCION/PARALELO/CELULAR), que pasan a
  `{"PARALELO": 1}`. Un booleano pasa a 1/0; un número no finito, a null.
- Una lista pasa a objeto por posición (`"0"`, `"1"`…).
- Una clave que no está en `claves.json["permitidas"]` (ni es un número corto) se reemplaza por `h:` + 12 hex de
  sha256(sal + clave): las claves que salen de los datos (motivos, procedimientos, destinos) no viajan en claro. Con
  datos reales, la sal la da `RCE_CIFRAS_SAL` (la misma en los dos lados); con el juego inventado, la fija.

`afirmar_solo_cifras` lo comprueba antes de escribir: si encuentra un texto o una clave fuera de la regla, se niega."""
import datetime
import decimal
import hashlib
import json
import math
import os
import re

from . import CLAVES

FORMATO = "rce-cifras/1"
SAL_FIJA = "rce-cifras-inventado"
_NUMERO_CORTO = re.compile(r"^\d{1,4}$")
_HASH = re.compile(r"^h:[0-9a-f]{12}$")
_MES = re.compile(r"^\d{4}-\d{2}$")
_RANGO = re.compile(r"^\d{4}-\d{2}\.\.\d{4}-\d{2}$")
_CASILLA = re.compile(r"^\d{1,3},\d{1,3}$")
BLOQUES = ("rem28", "rem", "estadisticasRem", "indicadores", "stats")
_SIN = object()


class SalidaConTexto(Exception):
    """La salida trae algo que no es una cifra: no se escribe."""


def reglas() -> dict:
    return json.loads(CLAVES.read_text(encoding="utf-8"))


def sal() -> str:
    return os.environ.get("RCE_CIFRAS_SAL") or SAL_FIJA


def sello_sal() -> str:
    """Huella de una constante con la sal: deja ver si los dos lados usaron la misma sal, sin revelarla."""
    return huella("__sal__", sal())


def huella(clave: str, sal_: str) -> str:
    return "h:" + hashlib.sha256((sal_ + "\u0000" + clave).encode("utf-8")).hexdigest()[:12]


def sanear(valor, r: dict, sal_: str):
    permitidas = set(r["permitidas"])
    descartar = set(r["descartar"])
    enumeraciones = r["enumeraciones"]

    def ir(v, clave=None):
        if v is None:
            return None
        if isinstance(v, bool):
            return 1 if v else 0
        if isinstance(v, decimal.Decimal):
            v = float(v)
        if isinstance(v, (int, float)):
            return v if math.isfinite(v) else None
        if isinstance(v, (datetime.date, datetime.time)) or not isinstance(v, (str, list, tuple, dict)):
            return _SIN
        if isinstance(v, str):
            if clave in enumeraciones and v in enumeraciones[clave]:
                return {v: 1}
            return _SIN
        if isinstance(v, (list, tuple)):
            v = {str(i): x for i, x in enumerate(v)}
            nombres = None
        else:
            nombres = True
        out = {}
        for k, x in v.items():
            k = str(k)
            if k in descartar:
                continue
            y = ir(x, k)
            if y is _SIN:
                continue
            claro = nombres is None or k in permitidas or _NUMERO_CORTO.match(k) or _CASILLA.match(k) or _MES.match(k)
            out[k if claro else huella(k, sal_)] = y
        return out

    return ir(valor)


def _clave_valida(k: str, permitidas: set, enumerados: set) -> bool:
    return bool(k in permitidas or k in enumerados or k in BLOQUES or _NUMERO_CORTO.match(k) or _HASH.match(k)
                or _MES.match(k) or _RANGO.match(k) or _CASILLA.match(k))


def afirmar_solo_cifras(meses: dict, r: dict) -> None:
    """Falla si `meses` trae un texto (o algo que no sea número/null) o una clave que podría ser un dato."""
    permitidas = set(r["permitidas"])
    enumerados = {x for lista in r["enumeraciones"].values() for x in lista}

    def ir(v, ruta):
        if isinstance(v, dict):
            for k, x in v.items():
                if not isinstance(k, str) or not _clave_valida(k, permitidas, enumerados):
                    raise SalidaConTexto(f"clave no permitida en {ruta or 'la raíz'}")
                ir(x, f"{ruta}.{k}" if ruta else k)
            return
        if v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)):
            return
        raise SalidaConTexto(f"valor que no es una cifra en {ruta}")

    ir(meses, "")


def documento(meta: dict, meses: dict, r: dict) -> dict:
    afirmar_solo_cifras(meses, r)
    return {"formato": FORMATO, "meta": meta, "meses": meses}


def texto(doc: dict) -> str:
    """JSON estable: una cifra por línea dentro de cada bloque (diffs legibles en git)."""
    return json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
