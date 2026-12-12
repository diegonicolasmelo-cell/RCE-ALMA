"""El lector de la planilla real (`rce_exportar_planilla`), probado sin red: un transporte falso hace de Google y la
llave de la cuenta de servicio se genera en la prueba. Todo con datos inventados (`rce.inventados`)."""
import base64
import json
import logging
import os
import stat
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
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

    def __init__(self, llave, hojas: dict, fechas: dict = None, fallas: dict = None, cambiar: dict = None,
                 tipos: dict = None):
        self.tipos = tipos or {}   # {HOJA: "OBJECT"|"DATA_SOURCE"}; por defecto GRID (una hoja de celdas)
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
            assert consulta["fields"] == ["sheets.properties(title,sheetType)"]
            return 200, json.dumps({"sheets": [{"properties": {"title": t, "sheetType": self.tipos.get(t, "GRID")}}
                                               for t in self.hojas]}).encode()
        rango = unquote(partes.path.split("/values/", 1)[1])
        assert rango.startswith("'") and rango.endswith("'")
        hoja = rango[1:-1].replace("''", "'")
        if self.tipos.get(hoja, "GRID") != "GRID":
            return 400, b'{"error": "no es una grilla"}'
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


def test_las_zonas_prohibidas_incluyen_el_codigo_desplegado(tmp_path, settings):
    """Sin depender de un repositorio al lado (debe valer en el paquete): BASE_DIR, la raíz de la app si BASE_DIR
    es `servidor/`, y siempre ~/kaptus-app."""
    raiz = tmp_path / "paquete"
    (raiz / "servidor").mkdir(parents=True)
    settings.BASE_DIR = raiz / "servidor"
    zonas = [p.resolve() for p in planilla.zonas_prohibidas()]
    assert settings.BASE_DIR.resolve() in zonas
    assert raiz.resolve() in zonas
    assert Path("~/kaptus-app").expanduser().resolve() in zonas


@pytest.mark.parametrize("componente", ["public", "public_html", "htdocs", "www"])
def test_se_niega_bajo_carpetas_servidas(tmp_path, llave, credencial, componente):
    destino = tmp_path / componente / "exp"
    with pytest.raises(planilla.ErrorDePlanilla, match="dentro del código"):
        planilla.exportar(destino, ID_PLANILLA, credencial, transporte=Google(llave, {}),
                          espera=lambda s: None, prohibidas=[])
    assert not destino.exists()


def test_kaptus_app_prohibida_aunque_base_dir_sea_un_subdirectorio(tmp_path, settings, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "casa"))
    settings.BASE_DIR = tmp_path / "casa" / "kaptus-app" / "otra" / "servidor"
    zonas = planilla.zonas_prohibidas()
    assert planilla._dentro((tmp_path / "casa" / "kaptus-app" / "tmp" / "exp").resolve(), zonas)


def test_en_el_servidor_kaptus_data_queda_permitido(tmp_path, settings, llave, credencial):
    """En el servidor BASE_DIR es ~/kaptus-app (sin .git al lado): su padre es el HOME y no se prohíbe."""
    casa = tmp_path / "casa"
    (casa / "kaptus-app").mkdir(parents=True)
    settings.BASE_DIR = casa / "kaptus-app"
    zonas = planilla.zonas_prohibidas()
    assert casa.resolve() not in [p.resolve() for p in zonas]
    destino = casa / "kaptus-data" / "tmp" / "exportacion-2026-12-12"
    destino.parent.mkdir(parents=True, mode=0o700)   # el padre debe existir (lo crea el 0.8 del guion)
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


def test_un_429_espera_mas_de_un_minuto_en_total(tmp_path, llave, credencial):
    """El cupo de Google es por minuto: las esperas ante 429 tienen que cruzar esa ventana (falló en el primer
    ensayo real, con 41 hojas y esperas de 1+2+4+8 s)."""
    google = Google(llave, {"A": [["X"], [1]]}, fallas={"A": [429, 429, 429, 429]})
    esperas = []
    _exportar(tmp_path / "exportacion", google, credencial, esperas)
    assert esperas == [15, 30, 60, 60] and sum(esperas) > 60


def test_un_5xx_sigue_con_esperas_cortas(tmp_path, llave, credencial):
    google = Google(llave, {"A": [["X"], [1]]}, fallas={"A": [500, 503]})
    esperas = []
    _exportar(tmp_path / "exportacion", google, credencial, esperas)
    assert esperas == [1, 2]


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


# --- Revisión del PR #90 --------------------------------------------------------------------------------------------

def _serie(dia: date) -> int:
    return (dia - date(1899, 12, 30)).days


def test_rango_de_fechas(tmp_path, llave, credencial):
    """Hora 00:00:00 (serie 0) y duración 24:00:00 (serie 1) no son fechas: quedan como número y se cuentan aparte.
    Una fecha de nacimiento antigua (1920) y una normal sí pasan a AAAA-MM-DD."""
    nacimiento, normal = _serie(date(1920, 5, 3)), _serie(date(2026, 12, 1))
    hojas = {"H": [["HORA", "DURACION", "NACIMIENTO", "FECHA", "ENORME"], [0, 1, nacimiento, normal, 10 ** 15]]}
    fechas = {("H", 1, 0): "0:00:00", ("H", 1, 1): "24:00:00", ("H", 1, 2): "03/05/1920",
              ("H", 1, 3): "01/12/2026", ("H", 1, 4): "1/1/99999"}
    destino = tmp_path / "exportacion"
    lineas = _exportar(destino, Google(llave, hojas, fechas), credencial)
    assert Exportacion(destino).valores("H")[1] == [0, 1, "1920-05-03", "2026-12-01", 10 ** 15]
    assert any(l.startswith("H: 2 filas") and "2 fechas pasadas a AAAA-MM-DD" in l
               and "3 celdas con formato de fecha fuera de rango, dejadas como número" in l for l in lineas)


def test_bordes_del_rango():
    assert planilla.FECHA_MIN == date(1900, 3, 1) and planilla.FECHA_MAX == date(2100, 12, 31)
    dentro = [[_serie(planilla.FECHA_MIN), _serie(planilla.FECHA_MAX)]]
    fuera = [[_serie(planilla.FECHA_MIN) - 1, _serie(planilla.FECHA_MAX) + 1]]
    assert planilla.juntar_lecturas("H", dentro, [["a", "b"]])[0] == [["1900-03-01", "2100-12-31"]]
    assert planilla.juntar_lecturas("H", fuera, [["a", "b"]])[0] == fuera


def test_desborde_de_fecha_sin_el_valor(monkeypatch):
    """Con el rango no debería pasar, pero si la suma de la fecha falla, el mensaje no trae el valor."""
    def desborda(days):
        raise OverflowError(f"days={days}; date value out of range")

    monkeypatch.setattr(planilla, "timedelta", desborda)
    enorme = _serie(date(2026, 8, 1))
    with pytest.raises(planilla.ErrorDePlanilla) as error:
        planilla.juntar_lecturas("H", [[1, enorme]], [[1, "x"]])
    mensaje = str(error.value)
    assert str(enorme) not in mensaje and "H" in mensaje and "fila 1" in mensaje and "columna 2" in mensaje
    assert error.value.__cause__ is None and error.value.__suppress_context__


def test_excepcion_inesperada_sale_sin_mensaje(tmp_path, monkeypatch, llave, credencial, capsys):
    def revienta(*args, **kwargs):
        raise RuntimeError(f"valor {CENTINELA}")

    monkeypatch.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setenv("RCE_PLANILLA_CREDENCIAL", str(credencial))
    monkeypatch.setattr(planilla, "transporte_por_defecto", Google(llave, {"A": [["X"], [CENTINELA]]}))
    monkeypatch.setattr(planilla, "juntar_lecturas", revienta)
    salida = StringIO()
    destino = tmp_path / "exportacion"
    with pytest.raises(CommandError) as error:
        call_command("rce_exportar_planilla", str(destino), stdout=salida, stderr=salida)
    assert "RuntimeError" in str(error.value)
    texto = str(error.value) + salida.getvalue() + "".join(capsys.readouterr())
    assert CENTINELA not in texto
    assert error.value.__cause__ is None and error.value.__suppress_context__
    assert not destino.exists()


def test_sin_redirecciones():
    """urllib seguiría un 3xx reenviando Authorization: el transporte no las sigue y el 3xx es un error limpio."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    vistas = []

    class Manejador(BaseHTTPRequestHandler):
        def do_GET(self):
            vistas.append((self.path, self.headers.get("Authorization")))
            if self.path == "/origen":
                self.send_response(302)
                self.send_header("Location", "/destino")
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), Manejador)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        url = f"http://127.0.0.1:{servidor.server_port}/origen"
        codigo, cuerpo = planilla.transporte_urllib("GET", url, None, {"Authorization": f"Bearer {TOKEN}"}, 5)
    finally:
        servidor.shutdown()
        servidor.server_close()
    assert codigo == 302 and cuerpo == b""
    assert [p for p, _ in vistas] == ["/origen"]


def test_un_3xx_es_error_limpio(tmp_path, llave, credencial):
    google = Google(llave, {"A": [["X"]]}, fallas={"A": [302]})
    esperas = []
    with pytest.raises(planilla.ErrorDePlanilla, match="HTTP 302.*A"):
        _exportar(tmp_path / "exportacion", google, credencial, esperas)
    assert esperas == []


def test_exige_que_el_padre_exista(tmp_path, llave, credencial):
    destino = tmp_path / "no-existe" / "exportacion"
    with pytest.raises(planilla.ErrorDePlanilla, match="carpeta padre"):
        _exportar(destino, Google(llave, {"A": [["X"]]}), credencial)
    assert not destino.parent.exists()


def test_no_borra_una_carpeta_que_creo_otro(tmp_path, monkeypatch, llave, credencial):
    """Carrera: otra cosa crea la carpeta entre la revisión y el mkdir. No se usa ni se borra."""
    destino = tmp_path / "exportacion"
    real = os.mkdir

    def otro_la_crea(ruta, modo=0o777, *args, **kwargs):
        if Path(ruta) == destino:
            real(ruta)
            (destino / "ajeno.txt").write_text("de otro")
            raise FileExistsError(ruta)
        return real(ruta, modo, *args, **kwargs)

    monkeypatch.setattr(planilla.os, "mkdir", otro_la_crea)
    with pytest.raises(planilla.ErrorDePlanilla, match="apareció"):
        _exportar(destino, Google(llave, {"A": [["X"]]}), credencial)
    assert (destino / "ajeno.txt").read_text() == "de otro"


def test_salta_las_hojas_que_no_son_de_celdas(tmp_path, llave, credencial):
    hojas = {"A": [["X"], [1]], "Gráfico 1": [], "Conector": [], "B": [["Y"]]}
    google = Google(llave, hojas, tipos={"Gráfico 1": "OBJECT", "Conector": "DATA_SOURCE"})
    destino = tmp_path / "exportacion"
    lineas = _exportar(destino, google, credencial)
    assert Exportacion(destino).nombres() == ["A", "B"]
    assert "Hojas saltadas (no son de celdas): Gráfico 1, Conector" in lineas
    assert not any("/values/" in url and ("Gr%C3%A1fico" in url or "Conector" in url) for _, url in google.llamadas)


def test_nombre_de_respaldo_no_choca(tmp_path, llave, credencial):
    hojas = {"hoja-002": [["A"]], "../x": [["B"]]}   # la 2.ª caería en hoja-002.json, que ya usa la 1.ª
    destino = tmp_path / "exportacion"
    _exportar(destino, Google(llave, hojas), credencial)
    exportacion = Exportacion(destino)
    archivos = [exportacion.manifiesto["hojas"][n]["archivo"] for n in hojas]
    assert len(set(archivos)) == 2
    for nombre, valores in hojas.items():
        assert exportacion.valores(nombre) == valores


def test_700_antes_de_la_primera_escritura(tmp_path, monkeypatch, llave, credencial):
    vistos = []
    real = planilla._escribir

    def mira(carpeta, archivo, texto):
        vistos.append(stat.S_IMODE(os.stat(carpeta).st_mode))
        return real(carpeta, archivo, texto)

    monkeypatch.setattr(planilla, "_escribir", mira)
    viejo = os.umask(0o002)
    try:
        _exportar(tmp_path / "exportacion", Google(llave, {"A": [["X"]], "B": [["Y"]]}), credencial)
        existente = tmp_path / "existente"
        existente.mkdir(mode=0o775)
        _exportar(existente, Google(llave, {"A": [["X"]]}), credencial)
    finally:
        os.umask(viejo)
    assert len(vistos) == 5 and all(modo == 0o700 for modo in vistos), vistos
