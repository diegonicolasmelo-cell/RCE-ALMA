"""Fila de la planilla ({columna: celda}) ⇄ fila de la base, y las reglas que se aplican a un juego de filas
(huérfanas, evoluciones repetidas). Funciones puras sobre diccionarios: las usan la carga (leyendo de la base) y
las comprobaciones (leyendo de la exportación), así cada lado llega al resultado por su camino."""
from collections import Counter

from .. import esquema, identidad
from ..models import FilaHuerfana
from .conversion import a_base, a_celda, es_vacia, huella_de_fila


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
    extras = {nombre: celda for nombre, celda in celdas.items() if not hoja.tiene(nombre)}
    campos["x_crudo"] = crudo
    campos["x_extras"] = identidad.cifrar(extras) if extras else ""
    campos["x_huella"] = huella_de_fila(celdas)
    if hoja.columna_rut:
        campos["x_huella_rut"] = identidad.huella_rut(celdas.get(hoja.columna_rut, ""))
    return campos


def celdas_de(hoja: esquema.Hoja, objeto) -> dict:
    """La fila de la planilla que corresponde a una fila de la base: {columna: celda}, sin las vacías."""
    celdas = {}
    for columna in hoja.columnas:
        if columna.excluida:
            continue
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
