"""El libro de Google que escribe el espejo. Reutiliza el cliente del lector (`rce/traslado/planilla.py`: JWT,
reintentos, sin redirecciones, credencial 600 fuera del código) y le agrega lo que el lector no puede hacer: el
alcance de edición y `spreadsheets.batchUpdate`. El lector sigue pidiendo solo lectura.

Cómo se escribe (decisión, ver servidor/LEEME.md «Espejo hacia la planilla»): con `updateCells`, que lleva el tipo de
cada celda (`stringValue`, `numberValue`, `boolValue`). Google no interpreta nada: `=1+1`, `+56 9…`, `007` y
`2026-12-01` quedan como texto, igual que con las celdas en formato `@` de `_forzarTexto` de Diego. `fields` nombra
solo el valor, así el formato de la celda no se toca. Cada `batchUpdate` entra entero o no entra."""
import json
from dataclasses import dataclass
from urllib.parse import urlencode

from rce import esquema
from rce.traslado import planilla
from rce.traslado.conversion import es_vacia
from rce.traslado.planilla import ErrorDePlanilla

ALCANCE_EDICION = "https://www.googleapis.com/auth/spreadsheets"
TOPE_PETICIONES = 50      # por corrida: Google da 60 lecturas y 60 escrituras por minuto a cada cuenta
FILAS_NUEVAS = 20         # cuando la hoja se queda sin filas físicas, como `_repoAsegurarFilas` de Diego


class SinCupo(Exception):
    """La corrida llegó a su tope de peticiones: lo que falta queda en la cola para la siguiente."""


class ClienteDeEdicion(planilla._Cliente):
    alcance = ALCANCE_EDICION

    def post(self, url: str, cuerpo: bytes, que: str):
        cabeceras = {"Authorization": f"Bearer {self.token()}", "Accept": "application/json",
                     "Content-Type": "application/json; charset=utf-8"}
        return self._json(self._pedir("POST", url, cuerpo, cabeceras, que), que)


@dataclass
class HojaDelLibro:
    nombre: str
    id: int
    filas_fisicas: int


def _rango(hoja: str, desde: int, hasta: int) -> str:
    return "'" + hoja.replace("'", "''") + f"'!{desde}:{hasta}"


def _celda(valor) -> dict:
    """CellData con el tipo explícito. Vacía = `{}`, que borra el valor."""
    if es_vacia(valor):
        return {}
    if isinstance(valor, bool):
        return {"userEnteredValue": {"boolValue": valor}}
    if isinstance(valor, (int, float)):
        return {"userEnteredValue": {"numberValue": valor}}
    return {"userEnteredValue": {"stringValue": valor}}


class Encabezado:
    """Dónde está cada columna en la hoja real. `calza` si los nombres son los del esquema y en su orden, que es como
    lee Diego (por posición); después de ellas puede haber columnas que el esquema no conoce."""

    def __init__(self, definicion: esquema.Hoja, celdas: list):
        self.nombres = [c if isinstance(c, str) else "" for c in celdas]
        propias = [c.nombre for c in definicion.columnas]
        comunes = min(len(propias), len(self.nombres))
        con_nombre = [n for n in self.nombres if n]
        self.calza = (comunes > 0 and self.nombres[:comunes] == propias[:comunes]
                      and len(set(con_nombre)) == len(con_nombre))
        self.del_esquema = len(propias)
        self.excluidas = {c.nombre for c in definicion.columnas if c.excluida}

    def leer(self, celdas: list) -> tuple:
        """(celdas con dato {columna: celda} de las columnas del esquema sin las excluidas, ¿hay PIN?, ¿hay un
        apunte en una columna que el esquema no conoce?, ¿hay datos en una columna sin nombre?)."""
        fila, con_pin, con_apunte, sin_nombre = {}, False, False, False
        for posicion, celda in enumerate(celdas):
            if es_vacia(celda):
                continue
            nombre = self.nombres[posicion] if posicion < len(self.nombres) else ""
            if not nombre:
                sin_nombre = True
            elif nombre in self.excluidas:
                con_pin = True
            elif posicion >= self.del_esquema:
                con_apunte = True
            else:
                fila[nombre] = celda
        return fila, con_pin, con_apunte, sin_nombre

    def tramos(self, con_apuntes: bool) -> list:
        """[(primera columna, columna siguiente a la última)] de lo que se escribe: nunca una columna excluida (PIN) ni
        una sin nombre. Las que el esquema no conoce, solo `con_apuntes` (la fila se eliminó: ver `cuerpo`)."""
        tramos, inicio = [], None
        for posicion, nombre in enumerate(self.nombres + [""]):
            propia = (bool(nombre) and nombre not in self.excluidas
                      and (con_apuntes or posicion < self.del_esquema))
            if propia and inicio is None:
                inicio = posicion
            elif not propia and inicio is not None:
                tramos.append((inicio, posicion))
                inicio = None
        return tramos


class Libro:
    def __init__(self, cliente: ClienteDeEdicion, planilla_id: str):
        self.cliente = cliente
        self.planilla_id = planilla_id
        self.titulo = ""      # lo trae `hojas()`
        self.url = planilla.URL_API + planilla_id
        self.peticiones = 0

    def _gastar(self) -> None:
        if self.peticiones >= TOPE_PETICIONES:
            raise SinCupo()
        self.peticiones += 1

    def hojas(self) -> dict:
        """{título: HojaDelLibro} de las hojas de celdas. Deja además el título de la planilla en `titulo`."""
        self._gastar()
        que = "al listar las hojas"
        campos = "properties.title,sheets.properties(sheetId,title,sheetType,gridProperties.rowCount)"
        datos = self.cliente.get(self.url + "?" + urlencode({"fields": campos}), que)
        resultado = {}
        try:
            self.titulo = str(datos["properties"]["title"])
            for hoja in datos["sheets"]:
                p = hoja["properties"]
                if p.get("sheetType", "GRID") == "GRID":
                    resultado[p["title"]] = HojaDelLibro(p["title"], int(p.get("sheetId", 0)),
                                                         int(p["gridProperties"]["rowCount"]))
        except (KeyError, TypeError, ValueError):
            raise ErrorDePlanilla(f"Google no entregó la lista de hojas {que}.") from None
        return resultado

    def _lectura(self, rangos: list, fechas: str) -> list:
        self._gastar()
        que = "al leer filas"
        consulta = urlencode([("ranges", _rango(*r)) for r in rangos]
                             + [("valueRenderOption", "UNFORMATTED_VALUE"), ("dateTimeRenderOption", fechas),
                                ("majorDimension", "ROWS")])
        datos = self.cliente.get(f"{self.url}/values:batchGet?{consulta}", que)
        partes = datos.get("valueRanges") if isinstance(datos, dict) else None
        if not isinstance(partes, list) or len(partes) != len(rangos):
            raise ErrorDePlanilla(f"Google no entregó los rangos pedidos {que}.")
        return [planilla.filas_validas(p.get("values", []) if isinstance(p, dict) else None, que) for p in partes]

    def leer_filas(self, pedidas) -> dict:
        """{(hoja, fila): celdas} de filas enteras, con las dos lecturas del lector (una celda con formato de fecha
        vuelve como AAAA-MM-DD). Las filas seguidas viajan en un solo rango."""
        rangos = []
        for hoja, fila in sorted(set(pedidas)):
            if rangos and rangos[-1][0] == hoja and rangos[-1][2] == fila - 1:
                rangos[-1][2] = fila
            else:
                rangos.append([hoja, fila, fila])
        if not rangos:
            return {}
        series, textos = self._lectura(rangos, "SERIAL_NUMBER"), self._lectura(rangos, "FORMATTED_STRING")
        resultado = {}
        for (hoja, desde, hasta), serie, texto in zip(rangos, series, textos):
            valores, *_ = planilla.juntar_lecturas(hoja, serie, texto)
            for n, fila in enumerate(range(desde, hasta + 1)):
                resultado[(hoja, fila)] = valores[n] if n < len(valores) else []
        return resultado

    def cuerpo(self, filas: list) -> tuple:
        """(cuerpo JSON del batchUpdate, {hoja: filas físicas que va a tener}). `filas` es
        [(HojaDelLibro, Encabezado, número de fila, celdas, ¿borrar también los apuntes?)]. Las columnas que el esquema
        no conoce no se tocan, igual que en Diego, salvo cuando la fila se eliminó: su deleteRow se lleva el apunte, y
        dejarlo lo pegaría al registro que reutilice ese número. Las peticiones de un batchUpdate corren en orden: primero
        se agregan las filas físicas que falten."""
        necesarias = {}
        for hoja, _, fila, *_ in filas:
            if fila > necesarias.get(hoja.nombre, (hoja, hoja.filas_fisicas))[1]:
                necesarias[hoja.nombre] = (hoja, fila)
        peticiones, quedan = [], {}
        for hoja, ultima in necesarias.values():
            faltan = max(ultima - hoja.filas_fisicas, FILAS_NUEVAS)
            quedan[hoja.nombre] = hoja.filas_fisicas + faltan
            peticiones.append({"appendDimension": {"sheetId": hoja.id, "dimension": "ROWS", "length": faltan}})
            if hoja.filas_fisicas > esquema.hoja(hoja.nombre).filas_encabezado:
                # insertRowsAfter (lo que usa Diego) hereda el formato de la fila anterior; appendDimension no lo
                # promete. Sin el formato de texto, el Apps Script de vuelta convertiría «08:00» en una hora.
                peticiones.append({"copyPaste": {
                    "source": {"sheetId": hoja.id, "startRowIndex": hoja.filas_fisicas - 1,
                               "endRowIndex": hoja.filas_fisicas},
                    "destination": {"sheetId": hoja.id, "startRowIndex": hoja.filas_fisicas,
                                    "endRowIndex": quedan[hoja.nombre]},
                    "pasteType": "PASTE_FORMAT"}})
        for hoja, encabezado, fila, celdas, con_apuntes in filas:
            for desde, hasta in encabezado.tramos(con_apuntes):
                peticiones.append({"updateCells": {
                    "range": {"sheetId": hoja.id, "startRowIndex": fila - 1, "endRowIndex": fila,
                              "startColumnIndex": desde, "endColumnIndex": hasta},
                    "rows": [{"values": [_celda(celdas.get(n)) if i < encabezado.del_esquema else {}
                                         for i, n in enumerate(encabezado.nombres[desde:hasta], desde)]}],
                    "fields": "userEnteredValue"}})
        return json.dumps({"requests": peticiones}, ensure_ascii=False).encode("utf-8"), quedan

    def enviar(self, cuerpo: bytes) -> None:
        self._gastar()
        self.cliente.post(self.url + ":batchUpdate", cuerpo, "al escribir filas")
