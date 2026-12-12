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
primera, texto en la segunda) son las que Google guarda con formato de fecha, hora o duración. Si el número de serie
cae entre FECHA_MIN y FECHA_MAX y es un día entero se escribe `AAAA-MM-DD` (lo que espera `conversion.py` para el
tipo `fecha` y lo que da el Apps Script con `formatDate`); si trae hora se deja el número de serie tal cual; fuera
del rango (una hora «00:00:00», una duración «24:00:00») también queda el número y se cuenta aparte. Nada se pierde:
el traslado guarda lo que no es del tipo en `x_crudo` y lo cuenta. Si cualquier otra celda difiere entre las dos
lecturas, la planilla cambió mientras se leía y la exportación se niega."""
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
_ESPERA_MAX = 60
_ESPERA_CUPO = 15      # base ante un 429: el cupo de lecturas de Google es por minuto, y una planilla de 40 hojas
#                        (dos lecturas por hoja) lo supera; 15+30+60+60 s cruza la ventana con holgura
_ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")
_EPOCA_SHEETS = date(1899, 12, 30)
# Rango en que un número de serie con formato de fecha se toma por fecha (revisión del PR #90). Abajo, 1900-03-01
# (serie 61): deja fuera horas (0 ≤ serie < 1, «00:00:00» es 0) y duraciones de hasta 60 días («24:00:00» es 1),
# que no son fechas, y entra holgada la fecha de nacimiento del paciente más antiguo (1920 o antes). Es además el
# primer día en que Sheets y Excel numeran igual (Excel cuenta un 29-feb-1900 que no existió). Arriba, 2100-12-31:
# ninguna fecha clínica cae después. Fuera del rango el número queda tal cual y se cuenta aparte.
FECHA_MIN = date(1900, 3, 1)
FECHA_MAX = date(2100, 12, 31)
_SERVIDAS = {"public", "public_html", "htdocs", "www"}   # un componente así en la ruta: lo sirve un sitio


class ErrorDePlanilla(Exception):
    """No se pudo exportar. El mensaje nunca trae valores de celdas, el token ni la credencial. `codigo` es el código
    HTTP con que respondió Google, si hubo respuesta."""

    def __init__(self, mensaje: str, codigo: "int | None" = None):
        super().__init__(mensaje)
        self.codigo = codigo


class ErrorDeRed(Exception):
    """El transporte no obtuvo respuesta (sin detalles: podrían traer la URL)."""


# --- Transporte -----------------------------------------------------------------------------------------------------

class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    """urllib seguiría un 3xx reenviando `Authorization` a otra dirección: aquí no se sigue ninguno (el 3xx vuelve
    como su código y la exportación falla limpia)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_abridor = urllib.request.build_opener(_SinRedirecciones())


def transporte_urllib(metodo: str, url: str, cuerpo, cabeceras: dict, tiempo: float):
    """(código HTTP, bytes del cuerpo). Un error de red sale como `ErrorDeRed`, sin la causa (puede traer la URL).
    No sigue redirecciones."""
    peticion = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method=metodo)
    try:
        with _abridor.open(peticion, timeout=tiempo) as respuesta:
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
    """Donde nunca se escribe la exportación (además de toda ruta con un componente `public`, `public_html`, `htdocs`
    o `www`, ver `_dentro`):
    - BASE_DIR, y la raíz de la app si BASE_DIR es la carpeta `servidor/` (el repositorio en el Mac): se deduce por
      el nombre, sin mirar si hay un repositorio al lado, para que valga igual en el paquete;
    - todo `~/kaptus-app` (la app en el servidor, que se extrae con --strip-components=1), aunque BASE_DIR sea otro;
    - lo que sirve el sitio (`~/domains`, `~/public_html`) y las carpetas de estáticos o subidas si existen.
    El padre de `~/kaptus-app` es el HOME, que no se prohíbe: ahí vive `~/kaptus-data`."""
    from django.conf import settings

    base = Path(settings.BASE_DIR)
    zonas = [base, Path("~/kaptus-app").expanduser(), Path("~/domains").expanduser(),
             Path("~/public_html").expanduser()]
    if base.name == "servidor":
        zonas.append(base.parent)
    for nombre in ("STATIC_ROOT", "MEDIA_ROOT"):
        valor = getattr(settings, nombre, None)
        if valor:
            zonas.append(Path(valor))
    return zonas


def _dentro(ruta: Path, zonas) -> bool:
    if any(parte.lower() in _SERVIDAS for parte in ruta.parts):
        return True
    for zona in zonas:
        zona = Path(os.path.expanduser(str(zona))).resolve()
        if ruta == zona or zona in ruta.parents:
            return True
    return False


def leer_credencial(ruta, zonas, variable: str = "RCE_PLANILLA_CREDENCIAL") -> dict:
    ruta = Path(os.path.expanduser(str(ruta)))
    try:
        info = os.stat(ruta)
    except FileNotFoundError:
        raise ErrorDePlanilla(f"El archivo de la credencial ({variable}) no existe.") from None
    except OSError:
        raise ErrorDePlanilla(f"No se pudo leer el archivo de la credencial ({variable}).") from None
    if not stat.S_ISREG(info.st_mode):
        raise ErrorDePlanilla(f"La credencial ({variable}) no es un archivo.")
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


def jwt_firmado(credencial: dict, ahora: float, alcance: str = ALCANCE) -> str:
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
    carga = _b64url(json.dumps({"iss": credencial["client_email"], "scope": alcance, "aud": URL_TOKEN,
                                "iat": iat, "exp": iat + 3600}, separators=(",", ":")).encode())
    firma = llave.sign(f"{cabeza}.{carga}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{cabeza}.{carga}.{_b64url(firma)}"


# --- Cliente de la API ----------------------------------------------------------------------------------------------

class _Cliente:
    alcance = ALCANCE   # solo lectura; el único que pide más es el espejo (rce/espejo/google.py), en su propia clase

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
                base = _ESPERA_CUPO if codigo == 429 else 1
                self.espera(min(_ESPERA_MAX, base * 2 ** intento))
                continue
            raise ErrorDePlanilla(f"Google respondió HTTP {codigo} {que}.", codigo)
        raise AssertionError("inalcanzable")

    def _json(self, respuesta: bytes, que: str):
        try:
            return json.loads(respuesta.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ErrorDePlanilla(f"Google entregó una respuesta que no es JSON {que}.") from None

    def token(self) -> str:
        if self._token is None:
            cuerpo = urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                "assertion": jwt_firmado(self.credencial, self.reloj(), self.alcance)}).encode()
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


def _titulos(cliente, planilla_id) -> tuple:
    """(hojas de celdas, hojas saltadas). Una hoja que no es GRID (gráfico, conector de datos) no tiene valores:
    pedírselos da 400 y abortaría todo, así que se salta y se informa por nombre."""
    que = "al listar las hojas"
    datos = cliente.get(URL_API + planilla_id + "?" + urlencode({"fields": "sheets.properties(title,sheetType)"}),
                        que)
    hojas = datos.get("sheets") if isinstance(datos, dict) else None
    if not isinstance(hojas, list):
        raise ErrorDePlanilla(f"Google no entregó la lista de hojas {que}.")
    titulos, saltadas = [], []
    for hoja in hojas:
        propiedades = (hoja.get("properties") or {}) if isinstance(hoja, dict) else {}
        titulo = propiedades.get("title")
        if not isinstance(titulo, str) or not titulo:
            raise ErrorDePlanilla(f"Google entregó una hoja sin título {que}.")
        (titulos if propiedades.get("sheetType", "GRID") == "GRID" else saltadas).append(titulo)
    return titulos, saltadas


def filas_validas(valores, que: str) -> list:
    """Lo que Google entregó, si es una lista de filas con celdas de texto, número o booleano."""
    if not isinstance(valores, list) or not all(isinstance(fila, list) for fila in valores):
        raise ErrorDePlanilla(f"Google no entregó una lista de filas {que}.")
    for fila in valores:
        for celda in fila:
            if not isinstance(celda, (str, int, float, bool)):
                raise ErrorDePlanilla(f"Google entregó una celda que no es texto, número ni booleano {que}.")
    return valores


def _valores(cliente, planilla_id, hoja: str, fechas: str) -> list:
    rango = quote("'" + hoja.replace("'", "''") + "'", safe="")
    consulta = urlencode({"valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": fechas,
                          "majorDimension": "ROWS"})
    que = f"al leer la hoja {hoja}"
    datos = cliente.get(f"{URL_API}{planilla_id}/values/{rango}?{consulta}", que)
    valores = datos.get("values", []) if isinstance(datos, dict) else None
    return filas_validas(valores, que)


def _es_numero(celda) -> bool:
    return isinstance(celda, (int, float)) and not isinstance(celda, bool)


def _misma(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if _es_numero(a) and _es_numero(b):
        return a == b
    return type(a) is type(b) and a == b


def _fecha_de_serie(hoja: str, fila: int, columna: int, serie) -> str:
    try:
        return (_EPOCA_SHEETS + timedelta(days=int(serie))).isoformat()
    except (OverflowError, ValueError):
        # El mensaje de Python trae el valor: se cambia por uno que solo nombra hoja, fila y columna.
        raise ErrorDePlanilla(f"La hoja {hoja} trae en la fila {fila}, columna {columna}, una fecha que no se puede "
                              "convertir.") from None


def juntar_lecturas(hoja: str, serie: list, texto: list):
    """(valores, fechas pasadas a AAAA-MM-DD, fecha-hora dejadas como serie, celdas con formato de fecha fuera de
    rango dejadas como número). Ver la nota de fechas del módulo y FECHA_MIN/FECHA_MAX."""
    cambio = ErrorDePlanilla(f"La hoja {hoja} cambió entre las dos lecturas: repite la exportación.")
    if len(serie) != len(texto):
        raise cambio
    minimo, maximo = (FECHA_MIN - _EPOCA_SHEETS).days, (FECHA_MAX - _EPOCA_SHEETS).days
    valores, dias, con_hora, fuera = [], 0, 0, 0
    for numero_fila, (fila_s, fila_t) in enumerate(zip(serie, texto), start=1):
        if len(fila_s) != len(fila_t):
            raise cambio
        fila = []
        for numero_columna, (a, b) in enumerate(zip(fila_s, fila_t), start=1):
            if _misma(a, b):
                fila.append(a)
            elif _es_numero(a) and isinstance(b, str):
                if not (minimo <= a < maximo + 1):
                    fila.append(a)
                    fuera += 1
                elif float(a).is_integer():
                    fila.append(_fecha_de_serie(hoja, numero_fila, numero_columna, a))
                    dias += 1
                else:
                    fila.append(a)
                    con_hora += 1
            else:
                raise cambio
        valores.append(fila)
    return valores, dias, con_hora, fuera


# --- Escritura ------------------------------------------------------------------------------------------------------

def _archivo_seguro(nombre: str, indice: int, usados: set) -> str:
    """El archivo de la hoja; si el nombre no sirve (o choca), `hoja-NNN.json` con el primer NNN libre. `usados` va
    en minúsculas: el disco del Mac no distingue mayúsculas."""
    archivo = formato.archivo_de_hoja(nombre)
    usados.update({formato.MANIFIESTO.lower(), formato.PROPIEDADES.lower()})
    if (Path(archivo).name != archivo or archivo.startswith(".") or "\\" in archivo or "\0" in archivo
            or archivo.lower() in usados or len(archivo.encode()) > 200):
        numero = indice
        while f"hoja-{numero:03d}.json" in usados:
            numero += 1
        archivo = f"hoja-{numero:03d}.json"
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
    destino, hay_que_crearla = _preparar_destino(carpeta, zonas)
    credencial = leer_credencial(ruta_credencial, zonas)
    cliente = _Cliente(credencial, transporte, espera, reloj)
    escritos = []
    la_cree = False   # solo si el os.mkdir de este proceso tuvo éxito: nunca se borra una carpeta ajena
    try:
        if hay_que_crearla:
            try:
                os.mkdir(destino, 0o700)   # sin parents: el padre debe existir (y ser privado)
            except FileNotFoundError:
                raise ErrorDePlanilla("La carpeta padre de la salida no existe: créala primero "
                                      "(p. ej. ~/kaptus-data/tmp, con permisos 700).") from None
            except FileExistsError:
                raise ErrorDePlanilla("La carpeta de salida apareció mientras se preparaba (la creó otro): "
                                      "no se usa ni se borra; usa una nueva.") from None
            la_cree = True
        os.chmod(destino, 0o700)   # antes de la primera escritura (el mkdir respeta la umask; el chmod no)
        titulos, saltadas = _titulos(cliente, planilla_id)
        generado = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        manifiesto = formato.manifiesto_nuevo("API de Google Sheets (cuenta de servicio, solo lectura)", generado)
        lineas, usados = [], set()
        total_filas = total_dias = total_hora = total_fuera = 0
        for indice, hoja in enumerate(titulos, start=1):
            serie = _valores(cliente, planilla_id, hoja, "SERIAL_NUMBER")
            texto = _valores(cliente, planilla_id, hoja, "FORMATTED_STRING")
            valores, dias, con_hora, fuera = juntar_lecturas(hoja, serie, texto)
            archivo = _archivo_seguro(hoja, indice, usados)
            escritos.append(archivo)
            _escribir(destino, archivo, formato.texto_de_hoja(hoja, valores))
            formato.anotar_hoja(manifiesto, hoja, archivo, valores)
            linea = f"{hoja}: {len(valores)} filas"
            if dias or con_hora or fuera:
                linea += (f" ({dias} fechas pasadas a AAAA-MM-DD, {con_hora} fecha-hora dejadas como número de serie, "
                          f"{fuera} celdas con formato de fecha fuera de rango, dejadas como número)")
            lineas.append(linea)
            total_filas += len(valores)
            total_dias += dias
            total_hora += con_hora
            total_fuera += fuera
        escritos.append(formato.MANIFIESTO)
        _escribir(destino, formato.MANIFIESTO, formato.texto_de_manifiesto(manifiesto))
    except BaseException:
        _deshacer(destino, la_cree, escritos)
        raise
    if saltadas:
        lineas.append("Hojas saltadas (no son de celdas): " + ", ".join(saltadas))
    lineas.append(f"Total: {len(titulos)} hojas, {total_filas} filas (con las de encabezado); "
                  f"{total_dias} fechas pasadas a AAAA-MM-DD, {total_hora} fecha-hora dejadas como número de serie, "
                  f"{total_fuera} celdas con formato de fecha fuera de rango, dejadas como número.")
    lineas.append("PROPIEDADES.json no se escribe: la API de Sheets no entrega las Propiedades del script "
                  "(el ensayo las da por vacías).")
    return lineas


def _deshacer(destino: Path, la_cree: bool, escritos: list) -> None:
    """Borra lo que escribió este comando: la carpeta entera si la creó este proceso, o solo sus archivos si ya
    existía vacía. Un SIGKILL no pasa por aquí: por eso el guion borra la carpeta con `rm -rf` y lo comprueba
    siempre, salga como salga."""
    if la_cree:
        shutil.rmtree(destino, ignore_errors=True)
        return
    for archivo in escritos:
        try:
            os.unlink(destino / archivo)
        except OSError:
            pass
