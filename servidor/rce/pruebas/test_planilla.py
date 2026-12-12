"""El lector de la planilla real (`rce_exportar_planilla`), probado sin red: un transporte falso hace de Google y la
llave de la cuenta de servicio se genera en la prueba. Todo con datos inventados (`rce.inventados`)."""
import base64
import json
import logging
import os
import stat
from datetime import date, timedelta
from io import StringIO
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.core.management import call_command
from django.core.management.base import CommandError

from rce import inventados
from rce.traslado import ensayo, planilla
from rce.traslado.lector import Exportacion

TOKEN = "TOKEN-SECRETO-ya29-no-debe-salir"
CENTINELA = "CENTINELA-paciente-9f3a1c"
ID_PLANILLA = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-"
CORREO = "lector@proyecto-inventado.iam.gserviceaccount.com"


@pytest.fixture(scope="module")
def llave():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def credencial(tmp_path, llave):
    pem = llave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode()
    ruta = tmp_path / "secretos" / "cuenta.json"
    ruta.parent.mkdir()
    ruta.write_text(json.dumps({"type": "service_account", "client_email": CORREO, "private_key": pem,
                                "private_key_id": "inventada", "token_uri": "https://ejemplo.invalid/token"}))
    os.chmod(ruta, 0o600)
    return ruta


def _b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


class Google:
    """Hace de Google: entrega el token si el JWT está bien firmado y sirve las hojas. `fechas` son las celdas que
    Google guarda como fecha: {(hoja, fila, columna): texto formateado} (en la pasada de serie va el número)."""

    def __init__(self, llave, hojas: dict, fechas: dict = None, fallas: dict = None, cambiar: dict = None):
        self.publica = llave.public_key()
        self.hojas = hojas
        self.fechas = fechas or {}
        self.fallas = {k: list(v) for k, v in (fallas or {}).items()}   # {"token"|"hojas"|HOJA: [códigos]}
        self.cambiar = cambiar or {}   # {HOJA: valores distintos en la segunda pasada}
        self.llamadas = []

    def _falla(self, clave):
        cola = self.fallas.get(clave)
        if cola:
            codigo = cola.pop(0)
            return codigo, json.dumps({"error": {"message": f"cuerpo con {CENTINELA} y {TOKEN}"}}).encode()
        return None

    def __call__(self, metodo, url, cuerpo, cabeceras, tiempo):
        assert tiempo and tiempo > 0
        self.llamadas.append((metodo, url))
        partes = urlsplit(url)
        if url == planilla.URL_TOKEN:
            assert metodo == "POST"
            falla = self._falla("token")
            if falla:
                return falla
            datos = parse_qs(cuerpo.decode())
            assert datos["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
            cabeza, carga, firma = datos["assertion"][0].split(".")
            self.publica.verify(_b64(firma), f"{cabeza}.{carga}".encode(), padding.PKCS1v15(), hashes.SHA256())
            assert json.loads(_b64(cabeza)) == {"alg": "RS256", "typ": "JWT"}
            reclamos = json.loads(_b64(carga))
            assert reclamos["scope"] == "https://www.googleapis.com/auth/spreadsheets.readonly"
            assert reclamos["iss"] == CORREO and reclamos["aud"] == planilla.URL_TOKEN
            assert 0 < reclamos["exp"] - reclamos["iat"] <= 3600
            return 200, json.dumps({"access_token": TOKEN, "expires_in": 3599, "token_type": "Bearer"}).encode()
        assert metodo == "GET" and cabeceras["Authorization"] == f"Bearer {TOKEN}"
        assert partes.netloc == "sheets.googleapis.com" and f"/v4/spreadsheets/{ID_PLANILLA}" in partes.path
        consulta = parse_qs(partes.query)
        if "/values/" not in partes.path:
            falla = self._falla("hojas")
            if falla:
                return falla
            assert consulta["fields"] == ["sheets.properties.title"]
            return 200, json.dumps({"sheets": [{"properties": {"title": t}} for t in self.hojas]}).encode()
        rango = unquote(partes.path.split("/values/", 1)[1])
        assert rango.startswith("'") and rango.endswith("'")
        hoja = rango[1:-1].replace("''", "'")
        falla = self._falla(hoja)
        if falla:
            return falla
        assert consulta["valueRenderOption"] == ["UNFORMATTED_VALUE"]
        opcion = consulta["dateTimeRenderOption"][0]
        valores = json.loads(json.dumps(self.hojas[hoja]))
        if opcion == "FORMATTED_STRING" and hoja in self.cambiar:
            valores = json.loads(json.dumps(self.cambiar[hoja]))
        for (h, f, c), texto in self.fechas.items():
            if h == hoja and opcion == "FORMATTED_STRING":
                valores[f][c] = texto
        respuesta = {"range": f"{rango}!A1:Z9", "majorDimension": "ROWS"}
        if valores:
            respuesta["values"] = valores
        return 200, json.dumps(respuesta).encode()


def _exportar(destino, google, credencial, esperas=None):
    return planilla.exportar(destino, ID_PLANILLA, credencial, transporte=google,
                             espera=(esperas.append if esperas is not None else lambda s: None), prohibidas=[])


def _hojas_inventadas():
    hojas, _propiedades = inventados.generar()
    return hojas


# --- Formato: ida y vuelta con el lector existente ------------------------------------------------------------------

def test_ida_y_vuelta_con_el_lector(tmp_path, llave, credencial):
    hojas = _hojas_inventadas()
    destino = tmp_path / "exportacion"
    lineas = _exportar(destino, Google(llave, hojas), credencial)
    exportacion = Exportacion(destino)
    assert exportacion.nombres() == list(hojas)
    for nombre, valores in hojas.items():
        assert exportacion.valores(nombre) == valores
        assert (destino / f"{nombre}.json").exists()
    assert exportacion.propiedades() == {}
    assert not (destino / "PROPIEDADES.json").exists()
    assert exportacion.manifiesto["formato"] == "rce-exportacion/1"
    assert any("PROPIEDADES.json no se escribe" in linea for linea in lineas)
    assert any(linea.startswith(f"Total: {len(hojas)} hojas") for linea in lineas)


@pytest.mark.django_db
def test_la_exportacion_pasa_el_ensayo_de_traslado(tmp_path, llave, credencial, settings, monkeypatch,
                                                   django_db_blocker):
    from django.db.backends.base.base import BaseDatabaseWrapper

    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", django_db_blocker._real_ensure_connection)
    settings.RCE_BASE_ENSAYO_URL = ""
    destino = tmp_path / "exportacion"
    _exportar(destino, Google(llave, _hojas_inventadas()), credencial)
    limpio, lineas = ensayo.ensayar(destino)
    assert limpio, "\n".join(lineas)


def test_hoja_vacia(tmp_path, llave, credencial):
    destino = tmp_path / "exportacion"
    lineas = _exportar(destino, Google(llave, {"VACIA": [], "OTRA": [["A"], [1]]}), credencial)
    exportacion = Exportacion(destino)
    assert exportacion.valores("VACIA") == [] and exportacion.manifiesto["hojas"]["VACIA"]["filas"] == 0
    assert "VACIA: 0 filas" in lineas


def test_nombre_de_hoja_que_no_sirve_de_archivo(tmp_path, llave, credencial):
    hojas = {"../afuera": [["A"], ["x"]], "manifiesto": [["B"]], ".oculta": [["C"]], "Con 'comilla'": [["D"]]}
    destino = tmp_path / "exportacion"
    _exportar(destino, Google(llave, hojas), credencial)
    assert not (tmp_path / "afuera.json").exists()
    exportacion = Exportacion(destino)
    for nombre, valores in hojas.items():
        archivo = exportacion.manifiesto["hojas"][nombre]["archivo"]
        assert "/" not in archivo and not archivo.startswith(".") and archivo != "manifiesto.json"
        assert exportacion.valores(nombre) == valores


# --- Fechas ---------------------------------------------------------------------------------------------------------

def test_fechas_de_google_pasan_a_aaaa_mm_dd_y_la_fecha_hora_queda_como_serie(tmp_path, llave, credencial):
    serie = (date(2026, 8, 1) - date(1899, 12, 30)).days
    hojas = {"H": [["FECHA", "TS", "N"], [serie, serie + 0.5, 7]]}
    fechas = {("H", 1, 0): "01/08/2026", ("H", 1, 1): "01/08/2026 12:00:00"}
    destino = tmp_path / "exportacion"
    lineas = _exportar(destino, Google(llave, hojas, fechas), credencial)
    assert Exportacion(destino).valores("H") == [["FECHA", "TS", "N"], ["2026-08-01", serie + 0.5, 7]]
    assert any("1 fechas pasadas a AAAA-MM-DD" in l and "1 fecha-hora dejadas como número de serie" in l
               for l in lineas)
    assert date(1899, 12, 30) + timedelta(days=serie) == date(2026, 8, 1)


def test_si_la_hoja_cambia_entre_las_dos_lecturas_se_niega(tmp_path, llave, credencial):
    google = Google(llave, {"H": [["A"], [1]]}, cambiar={"H": [["A"], [2]]})
    destino = tmp_path / "exportacion"
    with pytest.raises(planilla.ErrorDePlanilla, match="H cambió"):
        _exportar(destino, google, credencial)
    assert not destino.exists()


# --- Permisos y carpeta ---------------------------------------------------------------------------------------------

def test_permisos_700_y_600(tmp_path, llave, credencial):
    destino = tmp_path / "exportacion"
    _exportar(destino, Google(llave, {"A": [["X"], [1]], "B": [["Y"]]}), credencial)
    assert stat.S_IMODE(os.stat(destino).st_mode) == 0o700
    archivos = list(destino.iterdir())
    assert len(archivos) == 3
    for archivo in archivos:
        assert stat.S_IMODE(os.stat(archivo).st_mode) == 0o600, archivo.name


def test_carpeta_vacia_existente_se_usa_y_queda_700(tmp_path, llave, credencial):
    destino = tmp_path / "exportacion"
    destino.mkdir(mode=0o755)
    _exportar(destino, Google(llave, {"A": [["X"]]}), credencial)
    assert stat.S_IMODE(os.stat(destino).st_mode) == 0o700


def test_se_niega_con_carpeta_no_vacia(tmp_path, llave, credencial):
    destino = tmp_path / "exportacion"
    destino.mkdir()
    (destino / "algo.txt").write_text("de antes")
    google = Google(llave, {"A": [["X"]]})
    with pytest.raises(planilla.ErrorDePlanilla, match="no está vacía"):
        _exportar(destino, google, credencial)
    assert google.llamadas == []   # no llegó a pedir nada
    assert (destino / "algo.txt").read_text() == "de antes"


def test_se_niega_dentro_del_codigo_o_de_lo_servido(tmp_path, llave, credencial):
    codigo = tmp_path / "kaptus-app"
    codigo.mkdir()
    for destino in (codigo / "servidor" / "exportacion", tmp_path / "domains" / "x" / "public_html" / "exp"):
        with pytest.raises(planilla.ErrorDePlanilla, match="dentro del código"):
            planilla.exportar(destino, ID_PLANILLA, credencial, transporte=Google(llave, {}),
                              espera=lambda s: None, prohibidas=[codigo])
        assert not destino.exists()


def test_las_zonas_prohibidas_incluyen_el_codigo_desplegado(settings):
    zonas = [p.resolve() for p in planilla.zonas_prohibidas()]
    assert settings.BASE_DIR.resolve() in zonas
    assert settings.BASE_DIR.resolve().parent in zonas   # en el Mac, el repositorio entero (trae .git)


def test_en_el_servidor_kaptus_data_queda_permitido(tmp_path, settings, llave, credencial):
    """En el servidor BASE_DIR es ~/kaptus-app (sin .git al lado): su padre es el HOME y no se prohíbe."""
    casa = tmp_path / "casa"
    (casa / "kaptus-app").mkdir(parents=True)
    settings.BASE_DIR = casa / "kaptus-app"
    zonas = planilla.zonas_prohibidas()
    assert casa.resolve() not in [p.resolve() for p in zonas]
    destino = casa / "kaptus-data" / "tmp" / "exportacion-2026-12-12"
    planilla.exportar(destino, ID_PLANILLA, credencial, transporte=Google(llave, {"A": [["X"]]}),
                      espera=lambda s: None, prohibidas=zonas)
    assert (destino / "manifiesto.json").exists()
    with pytest.raises(planilla.ErrorDePlanilla, match="dentro del código"):
        planilla.exportar(casa / "kaptus-app" / "exp", ID_PLANILLA, credencial, transporte=Google(llave, {}),
                          espera=lambda s: None, prohibidas=zonas)


# --- Credencial y variables -----------------------------------------------------------------------------------------

def test_credencial_con_permisos_abiertos(tmp_path, llave, credencial):
    os.chmod(credencial, 0o644)
    with pytest.raises(planilla.ErrorDePlanilla, match="permisos"):
        _exportar(tmp_path / "exportacion", Google(llave, {}), credencial)
    assert not (tmp_path / "exportacion").exists()


def test_credencial_que_no_existe(tmp_path, llave):
    with pytest.raises(planilla.ErrorDePlanilla, match="no existe"):
        _exportar(tmp_path / "exportacion", Google(llave, {}), tmp_path / "no-hay.json")


def test_credencial_que_no_es_de_cuenta_de_servicio(tmp_path, llave, credencial):
    credencial.write_text(json.dumps({"type": "authorized_user", "secreto": CENTINELA}))
    with pytest.raises(planilla.ErrorDePlanilla) as error:
        _exportar(tmp_path / "exportacion", Google(llave, {}), credencial)
    assert CENTINELA not in str(error.value)


@pytest.mark.parametrize("falta", ["RCE_PLANILLA_ID", "RCE_PLANILLA_CREDENCIAL"])
def test_el_comando_se_niega_sin_variables(tmp_path, monkeypatch, credencial, falta):
    monkeypatch.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setenv("RCE_PLANILLA_CREDENCIAL", str(credencial))
    monkeypatch.delenv(falta)
    with pytest.raises(CommandError, match=falta):
        call_command("rce_exportar_planilla", str(tmp_path / "exportacion"))
    assert not (tmp_path / "exportacion").exists()


def test_el_comando_se_niega_con_id_raro(tmp_path, monkeypatch, credencial):
    monkeypatch.setenv("RCE_PLANILLA_ID", "abc/../../otra?x=1")
    monkeypatch.setenv("RCE_PLANILLA_CREDENCIAL", str(credencial))
    with pytest.raises(CommandError, match="RCE_PLANILLA_ID"):
        call_command("rce_exportar_planilla", str(tmp_path / "exportacion"))


# --- Lo que sale por pantalla y al registro -------------------------------------------------------------------------

def _con_centinela():
    hojas = _hojas_inventadas()
    hojas["PACIENTES_PRUEBA"] = [["NOMBRE", "RUT"], [CENTINELA, "11.111.111-1"]]
    return hojas


def test_la_salida_no_trae_valores_ni_token(tmp_path, monkeypatch, llave, credencial, caplog):
    caplog.set_level(logging.DEBUG)
    google = Google(llave, _con_centinela())
    monkeypatch.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setenv("RCE_PLANILLA_CREDENCIAL", str(credencial))
    monkeypatch.setattr(planilla, "transporte_por_defecto", google)
    monkeypatch.setattr(planilla, "esperar", lambda s: None)
    salida, errores = StringIO(), StringIO()
    destino = tmp_path / "exportacion"
    call_command("rce_exportar_planilla", str(destino), stdout=salida, stderr=errores)
    texto = salida.getvalue() + errores.getvalue() + caplog.text
    assert "PACIENTES_PRUEBA: 2 filas" in texto
    for prohibido in (CENTINELA, "11.111.111-1", TOKEN, "PRIVATE KEY", CORREO, ID_PLANILLA):
        assert prohibido not in texto, prohibido
    assert CENTINELA in (destino / "PACIENTES_PRUEBA.json").read_text()   # el dato sí quedó en el archivo


@pytest.mark.parametrize("codigo", [403, 404])
def test_fallo_limpio_en_403_y_404(tmp_path, monkeypatch, llave, credencial, caplog, codigo):
    caplog.set_level(logging.DEBUG)
    google = Google(llave, _con_centinela(), fallas={"PACIENTES_PRUEBA": [codigo]})
    monkeypatch.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setenv("RCE_PLANILLA_CREDENCIAL", str(credencial))
    monkeypatch.setattr(planilla, "transporte_por_defecto", google)
    esperas = []
    monkeypatch.setattr(planilla, "esperar", esperas.append)
    salida = StringIO()
    destino = tmp_path / "exportacion"
    with pytest.raises(CommandError) as error:
        call_command("rce_exportar_planilla", str(destino), stdout=salida, stderr=salida)
    mensaje = str(error.value)
    assert f"HTTP {codigo}" in mensaje and "PACIENTES_PRUEBA" in mensaje
    texto = mensaje + salida.getvalue() + caplog.text
    for prohibido in (CENTINELA, TOKEN, "error", ID_PLANILLA):
        assert prohibido not in texto.replace("ErrorDePlanilla", ""), prohibido
    assert esperas == []          # 403/404 no se reintentan
    assert not destino.exists()   # lo escrito a medias se borra


def test_reintenta_en_429_y_5xx(tmp_path, llave, credencial):
    google = Google(llave, {"A": [["X"], [1]]}, fallas={"token": [503], "hojas": [429], "A": [429, 500]})
    esperas = []
    destino = tmp_path / "exportacion"
    _exportar(destino, google, credencial, esperas)
    assert Exportacion(destino).valores("A") == [["X"], [1]]
    assert len(esperas) == 4 and all(0 < s <= 60 for s in esperas)


def test_reintentos_acotados(tmp_path, llave, credencial):
    google = Google(llave, {"A": [["X"]]}, fallas={"A": [503] * 50})
    esperas = []
    destino = tmp_path / "exportacion"
    with pytest.raises(planilla.ErrorDePlanilla, match="HTTP 503.*A"):
        _exportar(destino, google, credencial, esperas)
    assert len(esperas) == planilla.REINTENTOS
    assert not destino.exists()


def test_falla_del_token_no_trae_cuerpo(tmp_path, llave, credencial):
    google = Google(llave, {"A": [["X"]]}, fallas={"token": [400]})
    with pytest.raises(planilla.ErrorDePlanilla) as error:
        _exportar(tmp_path / "exportacion", google, credencial)
    assert "HTTP 400" in str(error.value) and CENTINELA not in str(error.value) and TOKEN not in str(error.value)


def test_error_de_red_sin_detalles(tmp_path, llave, credencial):
    def transporte(metodo, url, cuerpo, cabeceras, tiempo):
        raise planilla.ErrorDeRed()

    with pytest.raises(planilla.ErrorDePlanilla, match="red"):
        planilla.exportar(tmp_path / "exportacion", ID_PLANILLA, credencial, transporte=transporte,
                          espera=lambda s: None, prohibidas=[])
    assert not (tmp_path / "exportacion").exists()
