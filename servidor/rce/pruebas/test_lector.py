"""T6: lectura de la carpeta de exportación (formato rce-exportacion/1)."""
import json

import pytest

from rce import inventados
from rce.traslado.lector import ErrorDeExportacion, Exportacion


def _exportacion(tmp_path, hojas, manifiesto=None):
    datos = {"formato": "rce-exportacion/1", "generado_en": "2026-12-10T12:00:00.000Z", "origen": "prueba", "hojas": {}}
    for nombre, valores in hojas.items():
        (tmp_path / f"{nombre}.json").write_text(json.dumps({"hoja": nombre, "valores": valores}), encoding="utf-8")
        datos["hojas"][nombre] = {"archivo": f"{nombre}.json", "filas": len(valores)}
    datos.update(manifiesto or {})
    (tmp_path / "manifiesto.json").write_text(json.dumps(datos), encoding="utf-8")
    return Exportacion(tmp_path)


def _sin_filas(carpeta):
    """Deja la hoja CONFIG sin ninguna fila (ni la de encabezados), con el manifiesto de acuerdo."""
    (carpeta / "CONFIG.json").write_text('{"hoja": "CONFIG", "valores": []}')
    manifiesto = json.loads((carpeta / "manifiesto.json").read_text())
    manifiesto["hojas"]["CONFIG"]["filas"] = 0
    (carpeta / "manifiesto.json").write_text(json.dumps(manifiesto))


def test_lee_por_nombre_de_encabezado_y_salta_encabezados(tmp_path):
    exportacion = _exportacion(tmp_path, {
        # Columnas en otro orden que el esquema: manda el nombre.
        "CONFIG": [["VALOR", "CLAVE"], ["1", "FREC_HME_DIAS"], [], ["TRUE", "PULSE_ACTIVO"]],
        # Dos filas de encabezado: título y nombres.
        "CAMAS_ESTADO": [["CAMAS_ESTADO"], ["ID_CAMA", "OCUPADA"], ["1", True], ["2"]],
        # Tres filas de encabezado: título, nombres y una vacía.
        "EVOLUCIONES": [["EVOLUCIONES"], ["ID_EVOLUCION", "ID_CAMA"], [], ["e1", "1"]],
    })
    config = exportacion.hoja("CONFIG")
    assert config.filas == [(2, {"VALOR": "1", "CLAVE": "FREC_HME_DIAS"}), (4, {"VALOR": "TRUE", "CLAVE": "PULSE_ACTIVO"})]
    assert config.filas_vacias == 1
    assert exportacion.hoja("CAMAS_ESTADO").filas == [(3, {"ID_CAMA": "1", "OCUPADA": True}), (4, {"ID_CAMA": "2"})]
    assert exportacion.hoja("EVOLUCIONES").filas == [(4, {"ID_EVOLUCION": "e1", "ID_CAMA": "1"})]
    assert "PATIENT_ID" in exportacion.hoja("EVOLUCIONES").faltantes


def test_columnas_desconocidas_y_excluidas(tmp_path):
    exportacion = _exportacion(tmp_path, {
        "KINESIOLOGOS": [["FIRMA", "PIN_SAL", "PIN_HUELLA", "NUEVA"], ["F1", "sal", "huella", "x"], ["", "sal", "huella"]],
    })
    hoja = exportacion.hoja("KINESIOLOGOS")
    assert hoja.desconocidas == ["NUEVA"]
    assert hoja.filas == [(2, {"FIRMA": "F1", "NUEVA": "x"})]  # los PIN no se leen
    assert hoja.filas_vacias == 1                              # una fila que solo traía PIN queda vacía


@pytest.mark.parametrize("romper, mensaje", [
    (lambda c: (c / "manifiesto.json").unlink(), "Falta el archivo manifiesto.json"),
    (lambda c: (c / "manifiesto.json").write_text("{no json"), "no es JSON válido"),
    (lambda c: (c / "manifiesto.json").write_text('{"formato": "otro/9", "hojas": {}}'), "formato"),
    (lambda c: (c / "CONFIG.json").unlink(), "Falta el archivo CONFIG.json"),
    (lambda c: (c / "CONFIG.json").write_text('{"hoja": "OTRA", "valores": []}'), "no corresponde"),
    (lambda c: (c / "CONFIG.json").write_text('{"hoja": "CONFIG", "valores": [["CLAVE"], [{"a": 1}]]}'), "celda"),
    (lambda c: (c / "CONFIG.json").write_text('{"hoja": "CONFIG", "valores": [["CLAVE", "CLAVE"], []]}'), "repetido"),
    (lambda c: (c / "CONFIG.json").write_text('{"hoja": "CONFIG", "valores": [["CLAVE"], ["a", "b"]]}'), "sin encabezado"),
    (lambda c: _sin_filas(c), "encabezados"),
])
def test_exportacion_invalida_se_rechaza_sin_mostrar_datos(tmp_path, romper, mensaje):
    _exportacion(tmp_path, {"CONFIG": [["CLAVE", "VALOR"], ["DATO-SECRETO-DE-PRUEBA", "x"]]})
    romper(tmp_path)
    with pytest.raises(ErrorDeExportacion, match=mensaje) as error:
        exportacion = Exportacion(tmp_path)
        exportacion.hoja("CONFIG")
    assert "DATO-SECRETO-DE-PRUEBA" not in str(error.value)


def test_la_cuenta_del_manifiesto_tiene_que_calzar(tmp_path):
    exportacion = _exportacion(tmp_path, {"CONFIG": [["CLAVE", "VALOR"], ["a", "b"]]},
                               {"hojas": {"CONFIG": {"archivo": "CONFIG.json", "filas": 5}}})
    with pytest.raises(ErrorDeExportacion, match="manifiesto"):
        exportacion.hoja("CONFIG")


def test_el_archivo_de_una_hoja_no_puede_salir_de_la_carpeta(tmp_path):
    with pytest.raises(ErrorDeExportacion, match="archivo inválido"):
        _exportacion(tmp_path, {}, {"hojas": {"CONFIG": {"archivo": "../CONFIG.json"}}})


def test_carpeta_que_no_existe(tmp_path):
    with pytest.raises(ErrorDeExportacion, match="no existe"):
        Exportacion(tmp_path / "no-esta")


def test_propiedades(tmp_path):
    exportacion = _exportacion(tmp_path, {})
    assert exportacion.propiedades() == {}
    (tmp_path / "PROPIEDADES.json").write_text('{"propiedades": {"A": "1"}}')
    assert exportacion.propiedades() == {"A": "1"}
    (tmp_path / "PROPIEDADES.json").write_text('{"propiedades": {"A": 1}}')
    with pytest.raises(ErrorDeExportacion):
        exportacion.propiedades()


def test_lee_la_exportacion_inventada_completa(exportacion):
    assert exportacion.origen.startswith("datos INVENTADOS")
    for nombre in exportacion.nombres():
        exportacion.valores(nombre)
    assert exportacion.hoja(inventados.HOJA_CON_COLUMNA_DESCONOCIDA).desconocidas == [inventados.COLUMNA_DESCONOCIDA]
    assert not exportacion.tiene_datos("MOVIL_PENDIENTES_RCE")
    assert exportacion.tiene_datos("CONFIG")
