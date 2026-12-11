"""Revisión de la entrada de una acción antes de leer o escribir nada (reglas de la casa, revisiones de los PR #46 y
#48): todo texto tiene largo máximo y un campo que espera texto no acepta otra cosa.

- `topes`: {campo: largo máximo en unidades UTF-16}; un campo que no está usa `TOPE_GENERAL`. Se aplica a los alias
  (`NOMBRE`, `PAC_NOMBRE`, `ID_CAMA`…) si se declaran, y a todo texto anidado (objetos y listas, a cualquier
  profundidad), con el tope de su propia clave o, si no tiene, el del campo de primer nivel.
- `solo_texto`: campos que tienen que ser texto si vienen (o null): un número, un booleano, un objeto o una lista
  ahí es VALIDACION. Diego los pasaría por `String()`; es una diferencia deliberada.
- `ids`: campos de identificador (cama, archivo…) que aceptan texto o número, pero no booleano, objeto ni lista.

Un número que no es finito (Infinity o 1e400 en el cuerpo: JSON.stringify de la pantalla nunca los manda) es
VALIDACION en cualquier campo y a cualquier profundidad (revisión de seguridad del PR #51: antes respondía INTERNO).
`profundidad_json` mide el anidamiento de un JSON que viene como texto (las columnas `*_JSON`) sin parsearlo.

El mensaje nombra solo el campo de primer nivel (cortado a 40), nunca el valor."""
import math
import re

from tens.formato import cortar_utf16, largo_utf16

TOPE_GENERAL = 2000
TOPE_CLAVE = 200        # el nombre de una clave anidada
PROFUNDIDAD_MAX = 20
VALIDACION = "VALIDACION"
# Foto de una falla de ventilador (REGISTRAR_FALLA_VM, familia 2g). Diego la guardaba en Drive revisando solo que el
# tipo empiece con «image/»; aquí va al disco del servidor y se revisa: tipo permitido, tamaño ya decodificado y que
# los bytes sean de ese tipo. El cliente la reduce a 1280 px en JPEG 0,8 (≈0,2–1 MB) y el cuerpo de la petición ya
# está acotado a 3 MB (RCE_API_MAX_BYTES): el texto base64 no puede pasar de ~2,9 millones de caracteres.
FOTO_B64_MAX = 2_950_000
FOTO_MAX_BYTES = 2_200_000
FOTO_MIMES = ("image/jpeg", "image/png", "image/webp")


def _err(msg: str) -> dict:
    return {"ok": False, "error": msg, "codigo": VALIDACION}


def _excede(valor, tope: int, topes: dict, profundidad: int = 0) -> "str | None":
    """'largo' si algún texto pasa su tope, 'profundo' si el anidamiento pasa PROFUNDIDAD_MAX; None si está bien."""
    if isinstance(valor, str):
        return "largo" if largo_utf16(valor) > tope else None
    if isinstance(valor, float) and not math.isfinite(valor):
        return "infinito"
    if isinstance(valor, (dict, list)) and profundidad >= PROFUNDIDAD_MAX:
        return "profundo"
    if isinstance(valor, dict):
        for k, v in valor.items():
            if largo_utf16(str(k)) > TOPE_CLAVE:
                return "largo"
            motivo = _excede(v, topes.get(k, tope), topes, profundidad + 1)
            if motivo:
                return motivo
    elif isinstance(valor, list):
        for v in valor:
            motivo = _excede(v, tope, topes, profundidad + 1)
            if motivo:
                return motivo
    return None


def revisar(datos: dict, topes: dict, solo_texto=frozenset(), ids=frozenset()) -> "dict | None":
    """El rechazo VALIDACION del primer campo que no pasa la revisión, o None si todo está bien."""
    if not isinstance(datos, dict):
        return None
    for clave, valor in datos.items():
        nombre = cortar_utf16(str(clave), 40)
        if clave in solo_texto and valor is not None and not isinstance(valor, str):
            return _err(f"El campo «{nombre}» debe ser texto.")
        if clave in ids and valor is not None and (isinstance(valor, (bool, dict, list))
                                                   or not isinstance(valor, (str, int, float))):
            return _err(f"El campo «{nombre}» debe ser texto o número.")
        tope = topes.get(clave, TOPE_GENERAL)
        motivo = _excede(valor, tope, topes)
        if motivo == "largo":
            if isinstance(valor, str):
                return _err(f"El campo «{nombre}» pasa de {tope} caracteres.")
            return _err(f"El campo «{nombre}» trae un texto demasiado largo.")
        if motivo == "profundo":
            return _err(f"El campo «{nombre}» está anidado demasiado hondo.")
        if motivo == "infinito":
            return _err(f"El campo «{nombre}» trae un número que no es finito.")
    return None


def profundidad_json(texto: str) -> int:
    """El anidamiento máximo de corchetes y llaves de un texto JSON (lo que va dentro de comillas no cuenta)."""
    hondo = maximo = 0
    en_texto = escapado = False
    for ch in texto:
        if en_texto:
            if escapado:
                escapado = False
            elif ch == "\\":
                escapado = True
            elif ch == '"':
                en_texto = False
        elif ch == '"':
            en_texto = True
        elif ch in "[{":
            hondo += 1
            maximo = max(maximo, hondo)
        elif ch in "]}":
            hondo -= 1
    return maximo


# --- Identificadores (revisión de seguridad del PR #64, GRAVE 1: defensa en profundidad) -----------------------------
# La pantalla de Diego mete los ids dentro de onclick="f('…')" sin escapar. Aquí, antes de cualquier acción, un campo
# de identificador solo acepta letras (con tildes), dígitos, espacio, tabulación y `_ . : / # @ + ~ -` (`~` va en
# ID_EVOLUCION: `CAMA_3_<turno>~<pid>`): sin comillas, barra invertida, `&`, `<`, `;`, paréntesis ni saltos de línea. El texto libre lo cubre el filtro de la pantalla (filtro.js).
CAMPOS_ID = frozenset((
    "idCama", "ID_CAMA", "idCamaA", "idCamaB", "idCamas", "patientId", "PATIENT_ID", "pids", "id", "idEvolucion",
    "ID_EVOLUCION", "idVm", "turnoKey", "TURNO_KEY", "idGsa", "anulaId", "idProc", "idOrigen", "idEvento", "idDestino",
    "idA", "idB", "idArchivo", "patientIdA", "patientIdB",
    # Coordinación 0b22283 (revisión del PR #76): el control a anular o corregir, el paciente de COORD_ANULADOS y las
    # dos estadías del celular a unir (episodioId), que la respuesta devuelve y la pantalla mete en onclick.
    "idControl", "pid", "origen", "destino",
))
_ID_PERMITIDO = re.compile(r"[\w \t.:/#@+~\-]*")   # tabulación: un pid «en blanco» que la acción recorta (PR #53)


def _id_malo(valor) -> bool:
    if isinstance(valor, str):
        return _ID_PERMITIDO.fullmatch(valor) is None
    if isinstance(valor, list):
        return any(_id_malo(v) for v in valor)
    return False   # números, null y lo demás: lo revisa `revisar` con los `ids` de cada acción


def ids_seguros(datos) -> "dict | None":
    """VALIDACION del primer campo de identificador con caracteres no permitidos, o None. Nombra el campo, nunca el
    valor."""
    if not isinstance(datos, dict):
        return None
    for clave in sorted(CAMPOS_ID):
        if clave in datos and _id_malo(datos[clave]):
            return _err(f"El campo «{clave}» trae caracteres que un identificador no lleva.")
    return None


# --- Texto libre que el servidor guarda y otra pantalla pinta (revisión de seguridad del PR #76, MEDIO 2) -------------
# El motivo de Coordinación (anular o restaurar un control, un evento o un gas) se guarda en KAPTUS_EVENTOS.DATOS_JSON y
# en GSA_IMPORTADAS.DETALLE, y GET_GSA_DIA lo devuelve. No se confía en que el front lo escape: un texto libre así no
# lleva `< > " ' ` \` ni caracteres de control (C0, DEL ni C1). Ningún motivo tipificado los usa.
_TEXTO_LIBRE_PROHIBIDO = re.compile(r"[<>\"'`\\\x00-\x1f\x7f-\x9f]")


def texto_libre_malo(valor) -> bool:
    """True si `valor` es texto con algún carácter de `_TEXTO_LIBRE_PROHIBIDO`."""
    return isinstance(valor, str) and _TEXTO_LIBRE_PROHIBIDO.search(valor) is not None


def texto_libre_seguro(datos, campos) -> "dict | None":
    """VALIDACION del primer campo de texto libre que no es texto o trae caracteres prohibidos, o None. Nombra el campo,
    nunca el valor. Ausente o null es «sin texto». Lo que no es str (lista, objeto, número, booleano) se rechaza: la
    lógica lo pasa por `js.texto` (String() de JS), que convierte ["<img…>"] en «<img…>» y se saltaba el filtro
    (2ª revisión del PR #76)."""
    if not isinstance(datos, dict):
        return None
    for clave in campos:
        valor = datos.get(clave)
        if valor is not None and not isinstance(valor, str):
            return _err(f"El campo «{clave}» debe ser texto.")
        if texto_libre_malo(valor):
            return _err(f"El campo «{clave}» no acepta < > comillas, acento grave, barra invertida ni saltos de línea.")
    return None
