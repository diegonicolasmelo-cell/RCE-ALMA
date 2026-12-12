"""Una planilla de Google en memoria: lo que el espejo y el lector usan de la API, sin red. Datos inventados.

Lo que imita es lo que documenta la API de Sheets; contra Google de verdad el espejo NO está probado."""
import copy
import json
from urllib.parse import parse_qs, unquote, urlsplit

from rce.traslado import planilla
from rce.traslado.planilla import ErrorDeRed

TOKEN = "TOKEN-INVENTADO-no-debe-salir"
CENTINELA = "cuerpo-de-google-no-debe-salir"
ID_PLANILLA = "1EspejoInventado0123456789_-abcdef"


class PlanillaFalsa:
    def __init__(self, hojas: dict, filas_extra: int = 0):
        self.ids = {titulo: n * 7 for n, titulo in enumerate(hojas)}      # la primera hoja es la 0, como en Google
        self.filas = {t: [list(f) for f in v] + [[] for _ in range(filas_extra)] for t, v in hojas.items()}
        self.formato = {t: ["texto"] * len(v) for t, v in self.filas.items()}
        self.fechas = {}             # {(hoja, fila, columna): texto} celdas con FORMATO de fecha: escribir no lo quita
        self.titulo = "Planilla inventada"
        self.fallas = []             # [(«leer»|«escribir»|«listar»|«token», código HTTP o «red»)], en orden
        self.antes_de = {}           # {«leer»|«escribir»: función que corre una vez antes de atender}
        self.despues_de_escribir = None
        self.rechazar = None         # función(texto) → ¿Google no acepta esta celda?
        self.alterar = None          # función(valor) → lo que Google guarda en su lugar
        self.llamadas = []
        self.alcances = []
        self.celdas_tocadas = set()  # {(hoja, fila, columna)} de todos los updateCells

    # ── lo que miran las pruebas ──
    def fila(self, hoja, numero) -> list:
        filas = self.filas[hoja]
        return list(filas[numero - 1]) if numero <= len(filas) else []

    def cuantas(self, tipo) -> int:
        return sum(1 for t in self.llamadas if t == tipo)

    # ── la API ──
    def __call__(self, metodo, url, cuerpo, cabeceras, tiempo):
        tipo, atender = self._ruta(metodo, url, cuerpo)
        self.llamadas.append(tipo)
        accion = self.antes_de.pop(tipo, None)
        if accion:
            accion()
        if self.fallas and self.fallas[0][0] == tipo:
            codigo = self.fallas.pop(0)[1]
            if codigo == "red":
                raise ErrorDeRed()
            return codigo, CENTINELA.encode()
        if tipo != "token":
            assert cabeceras["Authorization"] == f"Bearer {TOKEN}"
        respuesta = atender()
        if isinstance(respuesta, int):
            return respuesta, CENTINELA.encode()
        return 200, json.dumps(respuesta).encode()

    def _ruta(self, metodo, url, cuerpo):
        if url == planilla.URL_TOKEN:
            return "token", lambda: self._token(cuerpo)
        partes = urlsplit(url)
        assert partes.netloc == "sheets.googleapis.com"
        base = f"/v4/spreadsheets/{ID_PLANILLA}"
        consulta = parse_qs(partes.query)
        if partes.path == base + ":batchUpdate":
            assert metodo == "POST"
            return "escribir", lambda: self._actualizar(json.loads(cuerpo.decode("utf-8")))
        assert metodo == "GET"
        if partes.path == base:
            return "listar", self._listar
        if partes.path == base + "/values:batchGet":
            return "leer", lambda: self._rangos(consulta)
        assert partes.path.startswith(base + "/values/")
        hoja = unquote(partes.path.split("/values/", 1)[1])[1:-1]
        return "leer_hoja", lambda: self._valores(hoja, 1, len(self.filas[hoja]), consulta)

    def _token(self, cuerpo):
        import base64
        carga = parse_qs(cuerpo.decode())["assertion"][0].split(".")[1]
        self.alcances.append(json.loads(base64.urlsafe_b64decode(carga + "=" * (-len(carga) % 4)))["scope"])
        return {"access_token": TOKEN}

    def _listar(self):
        return {"properties": {"title": self.titulo}, "sheets": [{"properties": {"sheetId": self.ids[t], "title": t, "sheetType": "GRID",
                                           "gridProperties": {"rowCount": len(self.filas[t])}}} for t in self.filas]}

    def _valores(self, hoja, desde, hasta, consulta):
        assert consulta["valueRenderOption"] == ["UNFORMATTED_VALUE"]
        con_texto = consulta["dateTimeRenderOption"] == ["FORMATTED_STRING"]
        filas = []
        for numero in range(desde, hasta + 1):
            fila = self.fila(hoja, numero)
            for columna in range(len(fila)):
                es_numero = isinstance(fila[columna], (int, float)) and not isinstance(fila[columna], bool)
                if con_texto and es_numero and (hoja, numero, columna) in self.fechas:
                    fila[columna] = self.fechas[(hoja, numero, columna)]
            while fila and fila[-1] in ("", None):
                fila.pop()
            filas.append(fila)
        while filas and not filas[-1]:
            filas.pop()
        return {"range": "x", "majorDimension": "ROWS", **({"values": filas} if filas else {})}

    def _rangos(self, consulta):
        partes = []
        for rango in consulta["ranges"]:
            hoja, filas = rango.rsplit("!", 1)
            desde, hasta = (int(n) for n in filas.split(":"))
            hoja = hoja[1:-1].replace("''", "'")
            if hoja not in self.filas or hasta > len(self.filas[hoja]):
                return 400   # «exceeds grid limits»
            partes.append(self._valores(hoja, desde, hasta, consulta))
        return {"valueRanges": partes}

    def _actualizar(self, pedido):
        """Todo o nada, como un batchUpdate."""
        antes = copy.deepcopy((self.filas, self.formato, self.celdas_tocadas, self.fechas))
        titulos = {i: t for t, i in self.ids.items()}
        for peticion in pedido["requests"]:
            (tipo, datos), = peticion.items()
            if not getattr(self, "_" + tipo)(datos, titulos):
                self.filas, self.formato, self.celdas_tocadas, self.fechas = antes
                return 400
        if self.despues_de_escribir:
            self.despues_de_escribir()
        return {"replies": []}

    def _appendDimension(self, datos, titulos):
        assert datos["dimension"] == "ROWS"
        hoja = titulos[datos["sheetId"]]
        self.filas[hoja] += [[] for _ in range(datos["length"])]
        self.formato[hoja] += ["general"] * datos["length"]
        return True

    def _copyPaste(self, datos, titulos):
        assert datos["pasteType"] == "PASTE_FORMAT"
        hoja, de, a = titulos[datos["source"]["sheetId"]], datos["source"], datos["destination"]
        assert de["endRowIndex"] == de["startRowIndex"] + 1 and a["endRowIndex"] <= len(self.filas[hoja])
        for n in range(a["startRowIndex"], a["endRowIndex"]):
            self.formato[hoja][n] = self.formato[hoja][de["startRowIndex"]]
            for (h, fila, columna), texto in list(self.fechas.items()):
                if h == hoja and fila == de["endRowIndex"]:
                    self.fechas[(hoja, n + 1, columna)] = texto
        return True

    def _updateCells(self, datos, titulos):
        assert datos["fields"] == "userEnteredValue"   # el formato no se toca
        r = datos["range"]
        hoja, numero = titulos[r["sheetId"]], r["startRowIndex"] + 1
        if r["endRowIndex"] > len(self.filas[hoja]):
            return False
        (renglon,) = datos["rows"]
        assert len(renglon["values"]) == r["endColumnIndex"] - r["startColumnIndex"]
        fila = self.filas[hoja][numero - 1]
        fila += [""] * (r["endColumnIndex"] - len(fila))
        for n, celda in enumerate(renglon["values"]):
            valor = self._valor(celda)
            if isinstance(valor, str) and (len(valor) > 50_000 or (self.rechazar and self.rechazar(valor))):
                return False
            columna = r["startColumnIndex"] + n
            fila[columna] = self.alterar(valor) if self.alterar else valor
            self.celdas_tocadas.add((hoja, numero, columna))
        return True

    @staticmethod
    def _valor(celda):
        if celda == {}:
            return ""
        (tipo, valor), = celda["userEnteredValue"].items()
        esperado = {"stringValue": str, "numberValue": (int, float), "boolValue": bool}[tipo]   # nunca formulaValue
        assert isinstance(valor, esperado) and (tipo == "boolValue" or not isinstance(valor, bool))
        return valor
