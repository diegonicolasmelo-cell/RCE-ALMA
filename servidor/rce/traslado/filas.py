"""Fila de la planilla ({columna: celda}) ⇄ fila de la base, y las reglas que se aplican a un juego de filas
(huérfanas, evoluciones repetidas). Funciones puras sobre diccionarios: las usan la carga (leyendo de la base) y
las comprobaciones (leyendo de la exportación), así cada lado llega al resultado por su camino."""
from collections import Counter

from .. import esquema, identidad
from ..models import FilaHuerfana
from .conversion import a_base, a_celda, es_vacia, huella_de_fila


# Tope de fila de InnoDB (MariaDB, páginas de 16 KB): 8.126 bytes. Un texto de hasta 40 bytes se guarda entero
# dentro de la fila; uno más largo deja solo un puntero de 20. Las columnas que no son texto de la hoja más ancha
# (EVOLUCIONES: 60 enteros, 90 decimales, 58 booleanos, fechas) más los campos técnicos ocupan unos 1.500 bytes:
# a los textos les quedan 6.000 con holgura. Se aplica igual en SQLite, para que las pruebas vean lo mismo.
PRESUPUESTO_DE_TEXTO = 6000
_EN_FILA = 40          # hasta aquí InnoDB guarda el texto dentro de la fila
_PUNTERO = 22          # lo que ocupa en la fila un texto más largo (puntero de 20 + largo)
_VACIO = 2
# Columnas por las que se cuenta y se busca: nunca se sacan de su columna.
_NO_DESBORDAN = (esquema.COLUMNA_EPISODIO, "ID_CAMA", "TURNO_KEY")
_TEXTUALES = ("texto", "uuid", "email", "json")


def _costo_en_fila(columna, valor, celda) -> int:
    """Bytes que el valor de una columna de texto ocupa dentro de la fila en InnoDB (estimación por arriba)."""
    if valor is None or valor == "":
        return _VACIO
    if columna.identidad:
        return _PUNTERO  # un cifrado siempre pasa de 40 bytes
    if columna.tipo == "json":
        # La base guarda el JSON vuelto a escribir (con espacios): se cuenta entero salvo que sea claramente largo.
        return _EN_FILA + _VACIO if len(str(celda).encode("utf-8")) <= 60 else _PUNTERO
    largo = len(valor.encode("utf-8"))
    return largo + _VACIO if largo <= _EN_FILA else _PUNTERO


def _desbordar(hoja: esquema.Hoja, celdas: dict, campos: dict, crudo: dict) -> dict:
    """Saca de sus columnas los textos cortos que no caben dentro de la fila y los devuelve como {columna: celda}."""
    costos = {}
    for columna in hoja.columnas:
        if not columna.excluida and (columna.identidad or columna.tipo in _TEXTUALES):
            costos[columna] = _costo_en_fila(columna, campos[columna.atributo], celdas.get(columna.nombre, ""))
    total = sum(costos.values())
    desborde = {}
    if total <= PRESUPUESTO_DE_TEXTO:
        return desborde
    movibles = [c for c, costo in costos.items()
                if costo > _PUNTERO and not c.identidad and c.nombre not in _NO_DESBORDAN]
    for columna in sorted(movibles, key=lambda c: (-costos[c], c.nombre)):
        if total <= PRESUPUESTO_DE_TEXTO:
            break
        desborde[columna.nombre] = celdas[columna.nombre]
        campos[columna.atributo] = None if columna.tipo == "json" else ""
        crudo.pop(columna.nombre, None)
        total -= costos[columna] - _VACIO
    return desborde


def campos_de(hoja: esquema.Hoja, celdas: dict) -> dict:
    """Los campos del modelo para una fila de la planilla."""
    campos, crudo = {}, {}
    for columna in hoja.columnas:
        if columna.excluida:
            continue
        valor, original = a_base(columna, celdas.get(columna.nombre, ""))
        campos[columna.atributo] = valor
        if original is not None:
            crudo[columna.nombre] = original
    campos["x_desborde"] = _desbordar(hoja, celdas, campos, crudo)
    extras = {nombre: celda for nombre, celda in celdas.items() if not hoja.tiene(nombre)}
    campos["x_crudo"] = crudo
    campos["x_extras"] = identidad.cifrar(extras) if extras else ""
    campos["x_huella"] = huella_de_fila(celdas, hoja.firma)
    if hoja.columna_rut:
        campos["x_huella_rut"] = identidad.huella_rut(celdas.get(hoja.columna_rut, ""))
    return campos


def celdas_de(hoja: esquema.Hoja, objeto) -> dict:
    """La fila de la planilla que corresponde a una fila de la base: {columna: celda}, sin las vacías."""
    celdas = {}
    for columna in hoja.columnas:
        if columna.excluida:
            continue
        if columna.nombre in objeto.x_desborde:
            celda = objeto.x_desborde[columna.nombre]
        else:
            celda = a_celda(columna, getattr(objeto, columna.atributo), objeto.x_crudo)
        if not es_vacia(celda):
            celdas[columna.nombre] = celda
    if objeto.x_extras:
        celdas.update(identidad.descifrar(objeto.x_extras))
    return celdas


def hojas_con_episodio() -> list:
    return [h.nombre for h in esquema.hojas().values() if h.tiene(esquema.COLUMNA_EPISODIO)]


def huerfanas(filas_por_hoja: dict) -> set:
    """{(hoja, fila, motivo)} de las filas que coordinación tiene que resolver (diseño, 6.2).

    `filas_por_hoja` es {hoja: [(fila, celdas)]}. Un episodio es «conocido» si está en CAMAS_ESTADO o en
    ARCHIVO_PACIENTES."""
    conocidos = set()
    for hoja in esquema.HOJAS_DE_PACIENTES:
        for _, celdas in filas_por_hoja.get(hoja, ()):
            episodio = celdas.get(esquema.COLUMNA_EPISODIO)
            if not es_vacia(episodio):
                conocidos.add(str(episodio))
    resultado = set()
    for hoja in hojas_con_episodio():
        for fila, celdas in filas_por_hoja.get(hoja, ()):
            episodio = celdas.get(esquema.COLUMNA_EPISODIO)
            if es_vacia(episodio):
                if hoja in esquema.HOJAS_EVOLUCION:
                    resultado.add((hoja, fila, FilaHuerfana.SIN_EPISODIO))
                continue
            episodio = str(episodio)
            if episodio.startswith("rce-"):
                resultado.add((hoja, fila, FilaHuerfana.EPISODIO_PROVISORIO))
            if episodio not in conocidos:
                resultado.add((hoja, fila, FilaHuerfana.EPISODIO_DESCONOCIDO))
    for hoja in esquema.HOJAS_DE_PACIENTES:
        for fila, celdas in filas_por_hoja.get(hoja, ()):
            nombre = celdas.get("NOMBRE")
            if isinstance(nombre, str) and nombre.strip().lower().startswith("sin nombre"):
                resultado.add((hoja, fila, FilaHuerfana.SIN_NOMBRE))
    return resultado


def evoluciones_repetidas(filas_por_hoja: dict) -> int:
    """Cuántas claves (episodio, TURNO_KEY) aparecen más de una vez entre la hoja viva y el archivo. Hoy la base
    no lo impide (D4 sin aprobar): se informa."""
    cuenta = Counter()
    for hoja in esquema.HOJAS_EVOLUCION:
        for _, celdas in filas_por_hoja.get(hoja, ()):
            episodio, turno = celdas.get(esquema.COLUMNA_EPISODIO), celdas.get("TURNO_KEY")
            if not es_vacia(episodio) and not es_vacia(turno):
                cuenta[(str(episodio), str(turno))] += 1
    return sum(1 for n in cuenta.values() if n > 1)
