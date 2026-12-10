"""¿Trae este texto libre la identidad de un paciente? (revisión de seguridad del PR #54, familia 2f).

Lo usan COORD_AVISO (NOTIFICACIONES.DETALLE) y las sugerencias (SUGERENCIAS.TEXTO y NOTA_COORD): textos que se leen en
claro por cualquiera del equipo, así que lo que parezca identidad se rechaza sin escribir. Es un filtro de MEJOR
ESFUERZO, no una garantía: un nombre mal escrito, un apodo, solo el primer nombre o un apellido suelto, o un RUT
deletreado pasan. Lo que sí atrapa:

- RUT: 7 a 9 dígitos seguidos (con o sin DV), o 1-2 + 3 + 3 dígitos separados por puntos, espacios, guiones, guiones
  bajos, apóstrofos o puntos medios (con o sin DV, que puede ser K). Antes se normaliza con NFKC (dígitos de ancho
  completo), se pasan a ASCII los dígitos de otras escrituras y se quitan los caracteres invisibles (U+200B y otros).
- Nombre: dos o más palabras del nombre de un paciente (en cualquier orden, sin importar acentos ni mayúsculas; se
  ignoran «de», «la», «del»…) de una cama ocupada o de un egreso de los últimos `DIAS_EGRESO` días. Si el nombre tiene
  una sola palabra (de 3 letras o más), basta esa.
- Código del paciente (COD_PACIENTE) de esos mismos pacientes, como palabra entera.

Falsos positivos conocidos (lado seguro): un número de 7 a 9 cifras seguidas (un teléfono sin espacios, un folio) y
tres grupos «1-2 + 3 + 3» separados por espacios («5 100 200»)."""
import re
import unicodedata
from datetime import date, timedelta

from django.db.models import Q

from . import config, fechas, js, repo
from .camas import leer_todos, s

DIAS_EGRESO = 30
_PARTICULAS = frozenset(("de", "del", "la", "las", "los", "el", "y", "e", "da", "do", "dos", "das", "van", "von",
                         "der", "di", "mc", "mac", "san", "santa"))
_SEP = r"(?:[ .\-_'’·•∙⋅‧]{1,2})"   # tras NFKC y sin invisibles; NBSP ya es espacio
_RE_RUT = re.compile(
    r"(?<![0-9])(?:"
    r"[0-9]{7,9}"                                          # seguidos: 7-8 dígitos, o 8-9 con el DV pegado
    r"|[0-9]{7,8}" + _SEP + r"?k"                           # DV K
    r"|[0-9]{1,2}" + _SEP + r"[0-9]{3}" + _SEP + r"[0-9]{3}"  # 12.345.678, 12 345 678, 12·345·678…
    r")(?![0-9])", re.ASCII)


def _normal(texto: str) -> str:
    """NFKC, dígitos de cualquier escritura a ASCII, sin invisibles (categoría Cf), en minúsculas."""
    t = unicodedata.normalize("NFKC", texto)
    salida = []
    for ch in t:
        if unicodedata.category(ch) == "Cf":
            continue
        d = unicodedata.decimal(ch, None)
        salida.append(str(d) if d is not None and not ch.isascii() else ch)
    return "".join(salida).lower()


def _sin_acentos(texto: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", texto) if unicodedata.category(ch) != "Mn")


def _palabras(texto: str) -> list:
    return re.findall(r"[a-z0-9]+", _sin_acentos(_normal(texto)))


def tiene_rut(texto: str) -> bool:
    return bool(_RE_RUT.search(_normal(texto)))


def _pacientes(ahora) -> list:
    """(NOMBRE, COD_PACIENTE) de las camas ocupadas y de los egresos recientes (solo esas dos columnas del archivo)."""
    salida = [(s(c.get("NOMBRE")), s(c.get("COD_PACIENTE"))) for c in leer_todos("CAMAS_ESTADO")
              if config.es_verdadero(c.get("OCUPADA"))]
    desde = date.fromisoformat(fechas.hoy(ahora)) - timedelta(days=DIAS_EGRESO)
    for _, a in repo.leer_columnas("ARCHIVO_PACIENTES", ("NOMBRE", "COD_PACIENTE"), filtro=Q(FECHA_EGRESO__gte=desde)):
        salida.append((s(a.get("NOMBRE")), s(a.get("COD_PACIENTE"))))
    return salida


def tiene_identidad(texto: str, ahora) -> bool:
    """Leer bajo el candado de quien escribe: los pacientes son los de ese momento."""
    if tiene_rut(texto):
        return True
    palabras = set(_palabras(texto))
    seguidas = " ".join(_palabras(texto))
    for nombre, cod in _pacientes(ahora):
        partes = {p for p in _palabras(nombre) if p not in _PARTICULAS and len(p) >= 2}
        if partes:
            necesarias = 2 if len(partes) >= 2 else (1 if len(next(iter(partes))) >= 3 else 99)
            if len(partes & palabras) >= necesarias:
                return True
        cod_p = _palabras(js.recortar(cod))
        if cod_p and "".join(cod_p) in palabras:   # «PIU01»
            return True
        if cod_p and re.search(r"(?<![a-z0-9])" + re.escape(" ".join(cod_p)) + r"(?![a-z0-9])", seguidas):
            return True
    return False
