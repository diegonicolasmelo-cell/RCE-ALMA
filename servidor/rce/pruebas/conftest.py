"""Fixtures de las pruebas de `rce`. Todo con datos inventados (`rce.inventados`): ningún dato real."""
import json
import shutil

import pytest
from django.test.utils import override_settings

from rce import inventados
from rce.enrutador import ALIAS
from rce.traslado import carga
from rce.traslado.lector import Exportacion

# Las pruebas que tocan la base clínica piden las dos bases (pytest-django bloquea la que no se declara).
con_base = pytest.mark.django_db(databases=["default", ALIAS])


@pytest.fixture(scope="session")
def carpeta_inventada(tmp_path_factory):
    """La exportación inventada, escrita una vez por sesión. No se modifica: quien la quiera dañar usa `copia`."""
    return inventados.escribir(tmp_path_factory.mktemp("exportacion-inventada"))


@pytest.fixture
def exportacion(carpeta_inventada):
    return Exportacion(carpeta_inventada)


@pytest.fixture
def copia(carpeta_inventada, tmp_path):
    """Una copia de la exportación que la prueba puede cambiar, con ayudas para hacerlo."""
    destino = tmp_path / "copia"
    shutil.copytree(carpeta_inventada, destino)
    return _Copia(destino)


class _Copia:
    def __init__(self, carpeta):
        self.carpeta = carpeta

    def valores(self, hoja):
        return json.loads((self.carpeta / f"{hoja}.json").read_text(encoding="utf-8"))["valores"]

    def guardar(self, hoja, valores):
        (self.carpeta / f"{hoja}.json").write_text(json.dumps({"hoja": hoja, "valores": valores}, ensure_ascii=False),
                                                   encoding="utf-8")
        manifiesto = json.loads((self.carpeta / "manifiesto.json").read_text(encoding="utf-8"))
        manifiesto["hojas"][hoja] = {"archivo": f"{hoja}.json", "filas": len(valores)}
        (self.carpeta / "manifiesto.json").write_text(json.dumps(manifiesto), encoding="utf-8")

    def quitar_hoja(self, hoja):
        manifiesto = json.loads((self.carpeta / "manifiesto.json").read_text(encoding="utf-8"))
        del manifiesto["hojas"][hoja]
        (self.carpeta / "manifiesto.json").write_text(json.dumps(manifiesto), encoding="utf-8")

    def columna(self, hoja, nombre):
        """Posición de una columna en la hoja (por su encabezado)."""
        from rce import esquema
        return self.valores(hoja)[esquema.hoja(hoja).fila_nombres].index(nombre)

    def poner(self, hoja, fila, nombre, celda):
        """Cambia una celda: `fila` es el número de fila en la planilla (desde 1)."""
        valores = self.valores(hoja)
        posicion = self.columna(hoja, nombre)
        renglon = valores[fila - 1]
        renglon += [""] * (posicion + 1 - len(renglon))
        renglon[posicion] = celda
        self.guardar(hoja, valores)

    def exportacion(self):
        return Exportacion(self.carpeta)


@pytest.fixture
def cargada(db, exportacion):
    """La base clínica con la exportación inventada ya trasladada. Devuelve el resumen de la carga."""
    with override_settings(RCE_ESPEJO=False):   # como en el corte: el espejo se enciende después del traslado
        return carga.trasladar(exportacion, ALIAS)
