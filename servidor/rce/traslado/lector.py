"""Lee una exportación de la planilla del RCE: una carpeta con `manifiesto.json` y un JSON por hoja.

Formato `rce-exportacion/1` (lo define la etapa 2 de la mudanza):

- `manifiesto.json`: {"formato": "rce-exportacion/1", "generado_en": ISO, "origen": texto,
  "hojas": {HOJA: {"archivo": "HOJA.json", "filas": n}}}
- `HOJA.json`: {"hoja": HOJA, "valores": [[…], …]} donde `valores` es lo que entrega la API de Google Sheets
  (`values.get`, `UNFORMATTED_VALUE`): todas las filas con las de encabezado, celdas de texto, número o booleano,
  y cada fila recortada a la derecha.
- `PROPIEDADES.json` (opcional): {"propiedades": {clave: valor}}

Las columnas se ubican por el **nombre** del encabezado. Los errores nombran hoja y archivo, nunca un valor."""
import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import esquema
from .conversion import es_vacia

FORMATO = "rce-exportacion/1"
MANIFIESTO = "manifiesto.json"
PROPIEDADES = "PROPIEDADES.json"


# --- Escritura del formato: la usan el exportador inventado y el de la planilla real -------------------------------

def archivo_de_hoja(nombre: str) -> str:
    return f"{nombre}.json"


def texto_de_hoja(nombre: str, valores: list) -> str:
    return json.dumps({"hoja": nombre, "valores": valores}, ensure_ascii=False)


def manifiesto_nuevo(origen: str, generado_en: str) -> dict:
    return {"formato": FORMATO, "generado_en": generado_en, "origen": origen, "hojas": {}}


def anotar_hoja(manifiesto: dict, nombre: str, archivo: str, valores: list) -> None:
    manifiesto["hojas"][nombre] = {"archivo": archivo, "filas": len(valores)}


def texto_de_manifiesto(manifiesto: dict) -> str:
    return json.dumps(manifiesto, ensure_ascii=False, indent=2)


def texto_de_propiedades(propiedades: dict) -> str:
    return json.dumps({"propiedades": propiedades}, ensure_ascii=False)


class ErrorDeExportacion(Exception):
    """La carpeta no es una exportación válida. El mensaje no trae datos de la planilla."""


@dataclass
class HojaLeida:
    nombre: str
    encabezados: list                      # nombres tal como vienen, por posición ("" si la celda está vacía)
    filas: list                            # [(número de fila en la planilla, {columna: celda no vacía})]
    desconocidas: list = field(default_factory=list)   # columnas que el esquema no conoce
    faltantes: list = field(default_factory=list)      # columnas del esquema que la hoja no trae
    filas_vacias: int = 0


def _json(ruta: Path):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ErrorDeExportacion(f"Falta el archivo {ruta.name}.") from None
    except ValueError:
        raise ErrorDeExportacion(f"El archivo {ruta.name} no es JSON válido.") from None


def interpretar(nombre: str, valores: list) -> HojaLeida:
    """Las filas crudas de una hoja del esquema (con encabezados), cada una como {columna: celda}. Las columnas
    excluidas no se leen."""
    definicion = esquema.hoja(nombre)
    if len(valores) <= definicion.fila_nombres:
        raise ErrorDeExportacion(f"La hoja {nombre} no trae su fila de encabezados.")
    encabezados = [c if isinstance(c, str) else "" for c in valores[definicion.fila_nombres]]
    con_nombre = [e for e in encabezados if e]
    if len(set(con_nombre)) != len(con_nombre):
        raise ErrorDeExportacion(f"La hoja {nombre} trae un encabezado repetido.")
    excluidas = {c.nombre for c in definicion.columnas if c.excluida}
    conocidas = {c.nombre for c in definicion.columnas}
    leida = HojaLeida(
        nombre=nombre, encabezados=encabezados, filas=[],
        desconocidas=[e for e in con_nombre if e not in conocidas],
        faltantes=[c.nombre for c in definicion.columnas if c.nombre not in con_nombre],
    )
    for indice in range(definicion.filas_encabezado, len(valores)):
        celdas = {}
        for posicion, celda in enumerate(valores[indice]):
            if es_vacia(celda):
                continue
            columna = encabezados[posicion] if posicion < len(encabezados) else ""
            if not columna:
                raise ErrorDeExportacion(f"La hoja {nombre} trae datos en una columna sin encabezado.")
            if columna not in excluidas:
                celdas[columna] = celda
        if celdas:
            leida.filas.append((indice + 1, celdas))
        else:
            leida.filas_vacias += 1
    return leida


class Exportacion:
    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)
        if not self.carpeta.is_dir():
            raise ErrorDeExportacion("La carpeta de la exportación no existe.")
        self.manifiesto = _json(self.carpeta / MANIFIESTO)
        if not isinstance(self.manifiesto, dict) or self.manifiesto.get("formato") != FORMATO:
            raise ErrorDeExportacion(f"El manifiesto no es del formato {FORMATO}.")
        hojas = self.manifiesto.get("hojas")
        if not isinstance(hojas, dict):
            raise ErrorDeExportacion("El manifiesto no trae la lista de hojas.")
        for nombre, datos in hojas.items():
            archivo = datos.get("archivo") if isinstance(datos, dict) else None
            if not isinstance(archivo, str) or Path(archivo).name != archivo:
                raise ErrorDeExportacion(f"El manifiesto trae un archivo inválido para la hoja {nombre}.")
        self._hojas = hojas
        self._leidas = {}

    @property
    def origen(self) -> str:
        return str(self.manifiesto.get("origen") or "")[:200]

    @property
    def generado_en(self) -> str:
        return str(self.manifiesto.get("generado_en") or "")[:40]

    def nombres(self) -> list:
        return list(self._hojas)

    def valores(self, nombre: str) -> list:
        """Las filas crudas de una hoja (con encabezados), comprobando forma y la cuenta del manifiesto."""
        datos = self._hojas[nombre]
        contenido = _json(self.carpeta / datos["archivo"])
        if not isinstance(contenido, dict) or contenido.get("hoja") != nombre:
            raise ErrorDeExportacion(f"El archivo de la hoja {nombre} no corresponde a esa hoja.")
        valores = contenido.get("valores")
        if not isinstance(valores, list) or not all(isinstance(fila, list) for fila in valores):
            raise ErrorDeExportacion(f"La hoja {nombre} no trae una lista de filas.")
        for fila in valores:
            for celda in fila:
                if celda is not None and not isinstance(celda, (str, int, float, bool)):
                    raise ErrorDeExportacion(f"La hoja {nombre} trae una celda que no es texto, número ni booleano.")
        if "filas" in datos and datos["filas"] != len(valores):
            raise ErrorDeExportacion(f"La hoja {nombre} no trae las filas que dice el manifiesto.")
        return valores

    def tiene_datos(self, nombre: str, filas_encabezado: int = 1) -> bool:
        return any(not es_vacia(c) for fila in self.valores(nombre)[filas_encabezado:] for c in fila)

    def hoja(self, nombre: str) -> HojaLeida:
        """Una hoja del esquema, con cada fila como {columna: celda}. Las columnas excluidas no se leen."""
        if nombre in self._leidas:
            return self._leidas[nombre]
        leida = interpretar(nombre, self.valores(nombre))
        self._leidas[nombre] = leida
        return leida

    def propiedades(self) -> dict:
        ruta = self.carpeta / PROPIEDADES
        if not ruta.exists():
            return {}
        propiedades = _json(ruta).get("propiedades")
        if not isinstance(propiedades, dict) or not all(isinstance(v, str) for v in propiedades.values()):
            raise ErrorDeExportacion("PROPIEDADES.json no trae un diccionario de textos.")
        return propiedades
