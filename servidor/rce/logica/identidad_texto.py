"""¿Trae este texto libre la identidad de un paciente? (revisión de seguridad del PR #54, familia 2f).

Lo usan COORD_AVISO (NOTIFICACIONES.DETALLE) y las sugerencias (SUGERENCIAS.TEXTO y NOTA_COORD): textos que se leen en
claro por cualquiera del equipo, así que lo que parezca identidad se rechaza sin escribir. Es un filtro de MEJOR
ESFUERZO, no una garantía: un nombre mal escrito, un apodo, solo el primer nombre o un apellido suelto, o un RUT
deletreado pasan. Lo que sí atrapa:

- RUT (antes se normaliza con NFKC, se pasan a ASCII los dígitos de otras escrituras, se quitan los invisibles —U+200B
  y otros—, todo guion de la categoría Unicode Pd —U+2011, –, —…— y el signo menos U+2212 pasan a «-», y todo espacio,
  saltos de línea incluidos, a « »):
  - 7 a 9 dígitos seguidos (con o sin DV), o 7-8 dígitos + K;
  - 1-2 + 3 + 3 dígitos separados por 1 a 4 caracteres de entre espacio, guion, guion bajo, apóstrofo, punto medio,
    punto, coma, «/» y «:» («12 - 345 - 678», «12/345/678», «12:345:678»), con o sin DV (también K);
  - barrido: grupos de dígitos unidos solo por 1 a 4 separadores (cualquier carácter que no sea letra, dígito ni «%»),
    que no empiezan pegados a una letra y suman 7 a 9 dígitos («1234 5678», «1 2 3 4 5 6 7 8», «12 3456 78-k»). Antes
    del barrido se tapan las horas válidas («13:45», que no sean parte de «12:34:56») y las fechas válidas aisladas
    («10/12», «10-12-2026», «2026-12-10»), para que «08:00-20:00» o «10/12/2026» no sumen.
- Nombre: dos o más palabras del nombre de un paciente (en cualquier orden, sin importar acentos ni mayúsculas; se
  ignoran «de», «la», «del»…) de una cama ocupada o de un egreso de los últimos `DIAS_EGRESO` días. Si el nombre tiene
  una sola palabra (de 3 letras o más), basta esa.
- Código del paciente (COD_PACIENTE) de esos mismos pacientes, como palabra entera.

Falsos positivos conocidos (lado seguro): un número de 7 a 9 cifras seguidas (un teléfono sin espacios, un folio);
tres grupos «1-2 + 3 + 3» separados por espacios («5 100 200»); y toda lista de números unida solo por signos que sume
7 a 9 dígitos («camas 1, 2, 3, 4, 5, 6, 7», «PA 120/80 - 85», «BH 1.250/2.300», un celular «9 1234 5678» sin prefijo).

No atrapa (sigue siendo de mejor esfuerzo): un RUT deletreado o con letras entre los dígitos; separado por 5 o más
caracteres; rellenado hasta 10 dígitos o más («00 1234 5678»); o cuyos dígitos formen horas o fechas válidas
(«12:34 56:78» tapa «12:34»; «12-11-5678» es una fecha)."""
import re
import unicodedata
from datetime import date, timedelta

from django.db.models import Q

from . import config, fechas, js, repo
from .camas import leer_todos, s

DIAS_EGRESO = 30
_PARTICULAS = frozenset(("de", "del", "la", "las", "los", "el", "y", "e", "da", "do", "dos", "das", "van", "von",
                         "der", "di", "mc", "mac", "san", "santa"))
# Tras _normal todo espacio (saltos de línea incluidos) es « » y todo guion (Pd y U+2212) es «-». Cuantificadores
# acotados y clases de separador sin dígitos: ningún patrón puede retroceder de forma catastrófica.
_SEP = r"(?:[ \-_'’·•∙⋅‧.,/:]{1,4})"
_RE_RUT = re.compile(
    r"(?<![0-9])(?:"
    r"[0-9]{7,9}"                                          # seguidos: 7-8 dígitos, o 8-9 con el DV pegado
    r"|[0-9]{7,8}" + _SEP + r"?k"                           # DV K
    r"|[0-9]{1,2}" + _SEP + r"[0-9]{3}" + _SEP + r"[0-9]{3}"  # 12.345.678, 12 - 345 - 678, 12/345/678, 12:345:678…
    r")(?![0-9])", re.ASCII)
# Barrido: grupos de dígitos unidos solo por 1 a 4 separadores (cualquier cosa que no sea letra, dígito ni «%»), que
# no empiezan pegados a una letra («FiO2») y suman 7 a 9 dígitos en total: «1234 5678», «1 2 3 4 5 6 7 8»,
# «12 3456 78-5». Una corrida de 10 dígitos o más (un teléfono con prefijo) no cuenta. Antes se tapan horas y fechas.
_RE_BARRIDO = re.compile(r"(?<![^\W_])[0-9]{1,9}(?:(?:[^\w%]|_){1,4}[0-9]{1,9}){0,8}(?![0-9])")
# Hora «h:mm»/«hh:mm» que no es parte de una cadena «12:34:56» (así «12:34:56:78» no se tapa).
_RE_HORA = re.compile(r"(?<![0-9])(?<![0-9]:)(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?![0-9])(?!:[0-9])", re.ASCII)
# Fecha «d/m», «d/m/aa», «d/m/aaaa» (con / - .) o «aaaa-mm-dd», aislada: sin otro grupo de dígitos pegado por / - .
# (así «1-2-3-4-5-6-7-8» o «1.2.3.4.5.6.7.8» no se tapan).
_DIA, _MES = r"(?:0?[1-9]|[12][0-9]|3[01])", r"(?:0?[1-9]|1[0-2])"
_RE_FECHA = re.compile(
    r"(?<![0-9])(?<![0-9][/.\-])(?:"
    + _DIA + r"([/.\-])" + _MES + r"(?:\1(?:[0-9]{4}|[0-9]{2}))?"
    r"|[0-9]{4}-" + _MES + r"-" + _DIA +
    r")(?![0-9])(?![/.\-][0-9])", re.ASCII)


def _normal(texto: str) -> str:
    """NFKC, dígitos de cualquier escritura a ASCII, sin invisibles (categoría Cf), guiones (Pd y U+2212) a «-» y
    espacios de toda clase (saltos de línea incluidos) a « », en minúsculas."""
    t = unicodedata.normalize("NFKC", texto)
    salida = []
    for ch in t:
        cat = unicodedata.category(ch)
        if cat == "Cf":
            continue
        if cat == "Pd" or ch == "−":
            salida.append("-")
            continue
        if ch.isspace():
            salida.append(" ")
            continue
        d = unicodedata.decimal(ch, None)
        salida.append(str(d) if d is not None and not ch.isascii() else ch)
    return "".join(salida).lower()


def _sin_acentos(texto: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", texto) if unicodedata.category(ch) != "Mn")


def _palabras(texto: str) -> list:
    return re.findall(r"[a-z0-9]+", _sin_acentos(_normal(texto)))


def tiene_rut(texto: str) -> bool:
    t = _normal(texto)
    if _RE_RUT.search(t):
        return True
    t = _RE_FECHA.sub("x", _RE_HORA.sub("x", t))
    return any(7 <= sum(ch.isdigit() for ch in m.group()) <= 9 for m in _RE_BARRIDO.finditer(t))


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
