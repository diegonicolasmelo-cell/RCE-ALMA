"""La hoja KINESIOLOGOS para la pantalla: porte de `firmaDeEmail` (infra_auth.gs), `cumpleanosDeHoy` y
`equipoDeLaHoja` (api.gs). Commit de Diego 499358a.

Diferencia deliberada: Diego guarda 5 minutos en CacheService la firma encontrada para un correo (desactivar a alguien
tarda hasta 5 minutos en cerrar su escritura); aquí se lee la hoja en cada petición y la baja rige al instante."""
import re

from . import config, js
from .camas import leer_donde, leer_todos

_CUMPLE = re.compile(r"^(\d{1,2})[-/.](\d{1,2})")


def firma_de_email(email) -> "str | None":
    """firmaDeEmail: la firma de la primera fila ACTIVA con ese correo (en minúsculas), o None."""
    if not js.verdad(email):
        return None
    filas = [k for k in leer_donde("KINESIOLOGOS", "EMAIL", js.texto(email).lower()) if config.es_verdadero(k.get("ACTIVO"))]
    if not filas:
        return None
    firma = js.texto(filas[0].get("FIRMA"))
    return firma or None   # Diego: una firma vacía no se cachea y `!firma` rechaza


def _inactivo(k) -> bool:
    return k.get("ACTIVO") is False or js.texto(k.get("ACTIVO")) == "false"


def cumpleanos_de_hoy(fecha_iso) -> list:
    """cumpleanosDeHoy: [{firma, nombre}] de los ACTIVOS cuyo CUMPLE (dd-mm, dd/mm o dd.mm; el año se ignora) es hoy."""
    try:
        f = js.texto(fecha_iso)[:10]
        hoy = f[8:10] + "-" + f[5:7]
        salida = []
        for k in leer_todos("KINESIOLOGOS"):
            if _inactivo(k):
                continue
            c = js.recortar(js.texto(js.o(k.get("CUMPLE"), "")))
            m = _CUMPLE.match(c) if c else None
            if m and f"{int(m[1]):02d}"[-2:] + "-" + f"{int(m[2]):02d}"[-2:] == hoy:
                salida.append({"firma": js.texto(js.o(k.get("FIRMA"), "")), "nombre": js.texto(js.o(k.get("NOMBRE"), ""))})
        return salida
    except Exception:  # noqa: BLE001 — como Diego: sin la columna, la mascota sigue como siempre
        return []


def equipo_de_la_hoja() -> list:
    """equipoDeLaHoja: firma (6 letras, mayúsculas), nombre (60), tratamiento (8), apoyo y activo de cada fila con firma
    y nombre. Sin correos ni cumpleaños."""
    try:
        salida = []
        for k in leer_todos("KINESIOLOGOS"):
            firma = js.recortar(js.texto(js.o(k.get("FIRMA"), "")))
            nombre = js.recortar(js.texto(js.o(k.get("NOMBRE"), "")))
            if not firma or not nombre:
                continue
            salida.append({"f": firma.upper()[:6], "n": nombre[:60],
                           "t": js.recortar(js.texto(js.o(k.get("TRATAMIENTO"), "")))[:8],
                           "aux": config.es_verdadero(k.get("APOYO")),
                           "activo": not (k.get("ACTIVO") is False or js.texto(k.get("ACTIVO")).upper() == "FALSE")})
        return salida
    except Exception:  # noqa: BLE001
        return []
