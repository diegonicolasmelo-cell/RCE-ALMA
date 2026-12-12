"""Lee la planilla real del RCE con la API de Google Sheets (solo lectura) y escribe la exportación `rce-exportacion/1`
que consume `lector.py`. Sin dependencias nuevas: el JWT de la cuenta de servicio se firma con `cryptography` y las
peticiones van con `urllib.request`.

Son datos clínicos con nombre y RUT. Por eso:
- la carpeta de salida nace 700 y cada archivo 600 (`os.open` con O_EXCL|O_NOFOLLOW); se niega si la carpeta ya trae
  algo o si cae dentro del código desplegado o de lo que sirve el sitio; si algo falla, lo escrito se borra;
- nada de lo que sale (líneas del informe, errores) trae valores de celdas, el token, la credencial ni la URL con
  token: solo nombre de hoja, filas y totales; un error de Google se informa con su código HTTP y la hoja, sin cuerpo;
- la credencial debe existir, ser un archivo con permisos 600 (o más cerrados) y estar fuera del código.

Fechas (decisión tomada sin preguntar, ver servidor/LEEME.md): cada hoja se lee dos veces con `UNFORMATTED_VALUE`,
una con `dateTimeRenderOption=SERIAL_NUMBER` y otra con `FORMATTED_STRING`. Las celdas que difieren (número en la
primera, texto en la segunda) son las que Google guarda como fecha: si el número de serie es un día entero se escribe
`AAAA-MM-DD` (lo que espera `conversion.py` para el tipo `fecha` y lo que da el Apps Script con `formatDate`); si trae
hora se deja el número de serie tal cual (no se pierde nada: el traslado lo guarda en `x_crudo` y lo cuenta). Si
cualquier otra celda difiere entre las dos lecturas, la planilla cambió mientras se leía y la exportación se niega."""
import base64
import json
import os
import re
import shutil
import stat
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from . import lector as formato

ALCANCE = "https://www.googleapis.com/auth/spreadsheets.readonly"
URL_TOKEN = "https://oauth2.googleapis.com/token"   # fijo: nunca el `token_uri` que traiga la credencial
URL_API = "https://sheets.googleapis.com/v4/spreadsheets/"
TIEMPO = 60            # segundos por petición
REINTENTOS = 4         # solo para 429 y 5xx
_ESPERA_MAX = 30
_ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")
_EPOCA_SHEETS = date(1899, 12, 30)


class ErrorDePlanilla(Exception):
    """No se pudo exportar. El mensaje nunca trae valores de celdas, el token ni la credencial."""


class ErrorDeRed(Exception):
    """El transporte no obtuvo respuesta (sin detalles: podrían traer la URL)."""


# --- Transporte -----------------------------------------------------------------------------------------------------

def transporte_urllib(metodo: str, url: str, cuerpo, cabeceras: dict, tiempo: float):
    """(código HTTP, bytes del cuerpo). Un error de red sale como `ErrorDeRed`, sin la causa (puede traer la URL)."""
    peticion = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(peticion, timeout=tiempo) as respuesta:
            return respuesta.status, respuesta.read()
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""
    except (urllib.error.URLError, OSError, ValueError):
        raise ErrorDeRed() from None


# Se leen al llamar (las pruebas los reemplazan).
transporte_por_defecto = transporte_urllib
esperar = time.sleep


# --- Configuración y credencial -------------------------------------------------------------------------------------

def id_valido(planilla_id: str) -> bool:
    return bool(_ID.match(planilla_id or ""))


def zonas_prohibidas() -> list:
    """Donde nunca se escribe la exportación: el código desplegado (BASE_DIR: `~/kaptus-app` en el servidor, que se
    extrae con --strip-components=1), el repositorio entero si BASE_DIR vive en uno (en el Mac), lo que sirve el
    sitio (`~/domains`, `~/public_html`) y las carpetas de estáticos o subidas si están configuradas. El padre de
    BASE_DIR en el servidor es el HOME, que no se prohíbe: ahí vive `~/kaptus-data`."""
    from django.conf import settings

    base = Path(settings.BASE_DIR)
    zonas = [base, Path("~/domains").expanduser(), Path("~/public_html").expanduser()]
    if (base.parent / ".git").exists():
        zonas.append(base.parent)
    for nombre in ("STATIC_ROOT", "MEDIA_ROOT"):
        valor = getattr(settings, nombre, None)
        if valor:
            zonas.append(Path(valor))
    return zonas


def _dentro(ruta: Path, zonas) -> bool:
    if "public_html" in ruta.parts:
        return True
    for zona in zonas:
        zona = Path(os.path.expanduser(str(zona))).resolve()
        if ruta == zona or zona in ruta.parents:
            return True
    return False


def leer_credencial(ruta, zonas) -> dict:
    ruta = Path(os.path.expanduser(str(ruta)))
    try:
        info = os.stat(ruta)
    except FileNotFoundError:
        raise ErrorDePlanilla("El archivo de la credencial (RCE_PLANILLA_CREDENCIAL) no existe.") from None
    except OSError:
        raise ErrorDePlanilla("No se pudo leer el archivo de la credencial (RCE_PLANILLA_CREDENCIAL).") from None
    if not stat.S_ISREG(info.st_mode):
        raise ErrorDePlanilla("La credencial (RCE_PLANILLA_CREDENCIAL) no es un archivo.")
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise ErrorDePlanilla(f"La credencial tiene permisos {stat.S_IMODE(info.st_mode):o}, más abiertos que 600: "
                              "corrígelo con chmod 600.")
    if _dentro(ruta.resolve(), zonas):
        raise ErrorDePlanilla("La credencial está dentro del código o de lo que sirve el sitio: muévela afuera.")
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ErrorDePlanilla("La credencial no es un JSON legible.") from None
    if not isinstance(datos, dict) or datos.get("type") != "service_account" or \
            not isinstance(datos.get("client_email"), str) or not isinstance(datos.get("private_key"), str):
        raise ErrorDePlanilla("La credencial no es la de una cuenta de servicio de Google.")
    return {"client_email": datos["client_email"], "private_key": datos["private_key"]}


def _b64url(crudo: bytes) -> str:
    return base64.urlsafe_b64encode(crudo).rstrip(b"=").decode("ascii")


def jwt_firmado(credencial: dict, ahora: float) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    try:
        llave = serialization.load_pem_private_key(credencial["private_key"].encode(), password=None)
    except (ValueError, TypeError):
        raise ErrorDePlanilla("La llave privada de la credencial no se pudo leer.") from None
    if not isinstance(llave, rsa.RSAPrivateKey):
        raise ErrorDePlanilla("La llave privada de la credencial no es RSA.")
    iat = int(ahora)
    cabeza = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    carga = _b64url(json.dumps({"iss": credencial["client_email"], "scope": ALCANCE, "aud": URL_TOKEN,
                                "iat": iat, "exp": iat + 3600}, separators=(",", ":")).encode())
    firma = llave.sign(f"{cabeza}.{carga}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{cabeza}.{carga}.{_b64url(firma)}"


# --- Cliente de la API ----------------------------------------------------------------------------------------------

class _Cliente:
    def __init__(self, credencial, transporte, espera, reloj=time.time):
        self.credencial = credencial
        self.transporte = transporte
        self.espera = espera
        self.reloj = reloj
        self._token = None

    def _pedir(self, metodo, url, cuerpo, cabeceras, que: str) -> bytes:
        """Con reintentos acotados para 429 y 5xx. `que` nombra lo que se pedía (nunca la URL)."""
        for intento in range(REINTENTOS + 1):
            try:
                codigo, respuesta = self.transporte(metodo, url, cuerpo, cabeceras, TIEMPO)
            except ErrorDeRed:
                raise ErrorDePlanilla(f"Sin respuesta de la red {que}.") from None
            if 200 <= codigo < 300:
                return respuesta
            if (codigo == 429 or 500 <= codigo < 600) and intento < REINTENTOS:
                self.espera(min(_ESPERA_MAX, 2 ** intento))
                continue
            raise ErrorDePlanilla(f"Google respondió HTTP {codigo} {que}.")
        raise AssertionError("inalcanzable")

    def _json(self, respuesta: bytes, que: str):
        try:
            return json.loads(respuesta.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ErrorDePlanilla(f"Google entregó una respuesta que no es JSON {que}.") from None

    def token(self) -> str:
        if self._token is None:
            cuerpo = urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                "assertion": jwt_firmado(self.credencial, self.reloj())}).encode()
            que = "al pedir el token de la cuenta de servicio"
            datos = self._json(self._pedir("POST", URL_TOKEN, cuerpo,
                                           {"Content-Type": "application/x-www-form-urlencoded"}, que), que)
            token = datos.get("access_token") if isinstance(datos, dict) else None
            if not isinstance(token, str) or not token:
                raise ErrorDePlanilla(f"Google no entregó el token {que}.")
            self._token = token
        return self._token

    def get(self, url: str, que: str):
        cabeceras = {"Authorization": f"Bearer {self.token()}", "Accept": "application/json"}
        return self._json(self._pedir("GET", url, None, cabeceras, que), que)


def _titulos(cliente, planilla_id) -> list:
    que = "al listar las hojas"
    datos = cliente.get(URL_API + planilla_id + "?" + urlencode({"fields": "sheets.properties.title"}), que)
    hojas = datos.get("sheets") if isinstance(datos, dict) else None
    if not isinstance(hojas, list):
        raise ErrorDePlanilla(f"Google no entregó la lista de hojas {que}.")
    titulos = []
    for hoja in hojas:
        titulo = (hoja.get("properties") or {}).get("title") if isinstance(hoja, dict) else None
        if not isinstance(titulo, str) or not titulo:
            raise ErrorDePlanilla(f"Google entregó una hoja sin título {que}.")
        titulos.append(titulo)
    return titulos


def _valores(cliente, planilla_id, hoja: str, fechas: str) -> list:
    rango = quote("'" + hoja.replace("'", "''") + "'", safe="")
    consulta = urlencode({"valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": fechas,
                          "majorDimension": "ROWS"})
    que = f"al leer la hoja {hoja}"
    datos = cliente.get(f"{URL_API}{planilla_id}/values/{rango}?{consulta}", que)
    valores = datos.get("values", []) if isinstance(datos, dict) else None
    if not isinstance(valores, list) or not all(isinstance(fila, list) for fila in valores):
        raise ErrorDePlanilla(f"Google no entregó una lista de filas {que}.")
    for fila in valores:
        for celda in fila:
            if not isinstance(celda, (str, int, float, bool)):
                raise ErrorDePlanilla(f"Google entregó una celda que no es texto, número ni booleano {que}.")
    return valores


def _es_numero(celda) -> bool:
    return isinstance(celda, (int, float)) and not isinstance(celda, bool)


def _misma(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if _es_numero(a) and _es_numero(b):
        return a == b
    return type(a) is type(b) and a == b


def juntar_lecturas(hoja: str, serie: list, texto: list):
    """(valores, fechas pasadas a AAAA-MM-DD, fecha-hora dejadas como serie). Ver la nota de fechas del módulo."""
    cambio = ErrorDePlanilla(f"La hoja {hoja} cambió entre las dos lecturas: repite la exportación.")
    if len(serie) != len(texto):
        raise cambio
    valores, dias, con_hora = [], 0, 0
    for fila_s, fila_t in zip(serie, texto):
        if len(fila_s) != len(fila_t):
            raise cambio
        fila = []
        for a, b in zip(fila_s, fila_t):
            if _misma(a, b):
                fila.append(a)
            elif _es_numero(a) and isinstance(b, str):
                if float(a).is_integer():
                    fila.append((_EPOCA_SHEETS + timedelta(days=int(a))).isoformat())
                    dias += 1
                else:
                    fila.append(a)
                    con_hora += 1
            else:
                raise cambio
        valores.append(fila)
    return valores, dias, con_hora


# --- Escritura ------------------------------------------------------------------------------------------------------

def _archivo_seguro(nombre: str, indice: int, usados: set) -> str:
    archivo = formato.archivo_de_hoja(nombre)
    reservados = {formato.MANIFIESTO.lower(), formato.PROPIEDADES.lower()}
    if (Path(archivo).name != archivo or archivo.startswith(".") or "\\" in archivo or "\0" in archivo
            or archivo.lower() in reservados or archivo.lower() in usados or len(archivo.encode()) > 200):
        archivo = f"hoja-{indice:03d}.json"
    usados.add(archivo.lower())
    return archivo


def _escribir(carpeta: Path, archivo: str, texto: str) -> None:
    fd = os.open(carpeta / archivo, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as salida:
        os.fchmod(salida.fileno(), 0o600)
        salida.write(texto)


def _preparar_destino(carpeta, zonas) -> tuple:
    """(ruta absoluta, ¿la crea el comando?). Se niega si cae en zona prohibida o si ya trae algo."""
    ruta = Path(os.path.abspath(os.path.expanduser(str(carpeta))))
    if _dentro(ruta.resolve(), zonas):
        raise ErrorDePlanilla("La carpeta de salida cae dentro del código desplegado o de lo que sirve el sitio: "
                              "usa una carpeta privada, p. ej. ~/kaptus-data/tmp/exportacion-<fecha>.")
    if os.path.lexists(ruta):
        info = os.lstat(ruta)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ErrorDePlanilla("La salida existe y no es una carpeta propia.")
        if any(ruta.iterdir()):
            raise ErrorDePlanilla("La carpeta de salida ya existe y no está vacía: usa una nueva.")
        return ruta, False
    return ruta, True


def exportar(carpeta, planilla_id: str, ruta_credencial, transporte=None, espera=None, prohibidas=None,
             reloj=time.time) -> list:
    """Escribe la exportación en `carpeta` y devuelve las líneas del informe (sin valores de celdas)."""
    if not id_valido(planilla_id):
        raise ErrorDePlanilla("RCE_PLANILLA_ID no tiene la forma de un id de planilla de Google.")
    transporte = transporte or transporte_por_defecto
    espera = espera or esperar
    zonas = zonas_prohibidas() if prohibidas is None else prohibidas
    destino, la_crea = _preparar_destino(carpeta, zonas)
    credencial = leer_credencial(ruta_credencial, zonas)
    cliente = _Cliente(credencial, transporte, espera, reloj)
    escritos = []
    try:
        if la_crea:
            destino.mkdir(mode=0o700, parents=True)
        os.chmod(destino, 0o700)
        titulos = _titulos(cliente, planilla_id)
        generado = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        manifiesto = formato.manifiesto_nuevo("API de Google Sheets (cuenta de servicio, solo lectura)", generado)
        lineas, usados, total_filas, total_dias, total_hora = [], set(), 0, 0, 0
        for indice, hoja in enumerate(titulos, start=1):
            serie = _valores(cliente, planilla_id, hoja, "SERIAL_NUMBER")
            texto = _valores(cliente, planilla_id, hoja, "FORMATTED_STRING")
            valores, dias, con_hora = juntar_lecturas(hoja, serie, texto)
            archivo = _archivo_seguro(hoja, indice, usados)
            escritos.append(archivo)
            _escribir(destino, archivo, formato.texto_de_hoja(hoja, valores))
            formato.anotar_hoja(manifiesto, hoja, archivo, valores)
            linea = f"{hoja}: {len(valores)} filas"
            if dias or con_hora:
                linea += f" ({dias} fechas pasadas a AAAA-MM-DD, {con_hora} fecha-hora dejadas como número de serie)"
            lineas.append(linea)
            total_filas += len(valores)
            total_dias += dias
            total_hora += con_hora
        escritos.append(formato.MANIFIESTO)
        _escribir(destino, formato.MANIFIESTO, formato.texto_de_manifiesto(manifiesto))
    except BaseException:
        _deshacer(destino, la_crea, escritos)
        raise
    lineas.append(f"Total: {len(titulos)} hojas, {total_filas} filas (con las de encabezado); "
                  f"{total_dias} fechas pasadas a AAAA-MM-DD, {total_hora} fecha-hora dejadas como número de serie.")
    lineas.append("PROPIEDADES.json no se escribe: la API de Sheets no entrega las Propiedades del script "
                  "(el ensayo las da por vacías).")
    return lineas


def _deshacer(destino: Path, la_crea: bool, escritos: list) -> None:
    """Borra lo que escribió este comando: la carpeta entera si la creó, o solo sus archivos si ya existía vacía."""
    if la_crea:
        shutil.rmtree(destino, ignore_errors=True)
        return
    for archivo in escritos:
        try:
            os.unlink(destino / archivo)
        except OSError:
            pass
