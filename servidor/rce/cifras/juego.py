"""Siembra inventada (`{hojas: {HOJA: [filas]}}`) → carpeta `rce-exportacion/1`, como la entrega `planilla.py`.

Escribe TODAS las hojas del esquema (las que la siembra no trae, solo con sus encabezados), con las filas de título que
cada una tiene en la planilla (`filas_encabezado`). Un objeto en una celda va como texto JSON (en la planilla lo es);
fechas y horas ya vienen como texto. Solo para datos inventados: el juego de `paridad/rce/cifras/datos/`."""
import json
from pathlib import Path

from .. import esquema
from ..traslado import lector as formato
from . import SIEMBRA


def _celda(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    return v


def valores_de_hoja(nombre: str, filas: list) -> list:
    definicion = esquema.hoja(nombre)
    encabezados = [c.nombre for c in definicion.columnas]
    valores = [encabezados] if definicion.filas_encabezado == 1 else [[nombre], encabezados]
    valores += [[] for _ in range(definicion.filas_encabezado - len(valores))]
    for celdas in filas:
        desconocidas = [c for c in celdas if c not in encabezados]
        if desconocidas:
            raise ValueError(f"{nombre}: columnas que el esquema no tiene: {desconocidas}")
        fila = [_celda(celdas.get(c, "")) for c in encabezados]
        while fila and fila[-1] == "":
            fila.pop()
        valores.append(fila)
    return valores


def leer_siembra(ruta=SIEMBRA) -> dict:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if datos.get("formato") != "siembra-cifras/1":
        raise ValueError("La siembra no tiene el formato siembra-cifras/1.")
    return datos["hojas"]


def escribir_exportacion(carpeta, siembra=SIEMBRA) -> Path:
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    hojas = leer_siembra(siembra)
    desconocidas = [h for h in hojas if h not in esquema.hojas()]
    if desconocidas:
        raise ValueError(f"Hojas que el esquema no tiene: {desconocidas}")
    manifiesto = formato.manifiesto_nuevo("juego de cifras INVENTADO (paridad/rce/cifras)", "2027-02-01T12:00:00.000Z")
    for nombre in esquema.hojas():
        valores = valores_de_hoja(nombre, hojas.get(nombre, []))
        archivo = formato.archivo_de_hoja(nombre)
        (carpeta / archivo).write_text(formato.texto_de_hoja(nombre, valores), encoding="utf-8")
        formato.anotar_hoja(manifiesto, nombre, archivo, valores)
    (carpeta / formato.PROPIEDADES).write_text(formato.texto_de_propiedades({}), encoding="utf-8")
    (carpeta / formato.MANIFIESTO).write_text(formato.texto_de_manifiesto(manifiesto), encoding="utf-8")
    return carpeta
