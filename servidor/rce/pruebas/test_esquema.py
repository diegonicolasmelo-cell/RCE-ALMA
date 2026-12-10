"""T1: el esquema del RCE como datos (generado desde el `esquema.gs` de Diego)."""
import re

from rce import esquema


def test_hojas_y_columnas_del_esquema_de_diego():
    hojas = esquema.hojas()
    del_rce = [h for h in hojas if not h.startswith("MOVIL_") and h != "PAUTAS_APLICADAS"]
    assert len(del_rce) == 30
    assert sum(len(hojas[h].columnas) for h in del_rce) == 1216
    assert len(hojas["EVOLUCIONES"].columnas) == len(hojas["EVOLUCIONES_ARCHIVO"].columnas) == 396
    assert [c.nombre for c in hojas["EVOLUCIONES"].columnas] == [c.nombre for c in hojas["EVOLUCIONES_ARCHIVO"].columnas]
    assert len(hojas["CAMAS_ESTADO"].columnas) == 93
    assert len(hojas["ARCHIVO_PACIENTES"].columnas) == 44


def test_hojas_fuera_del_esquema_de_diego():
    hojas = esquema.hojas()
    extra = sorted(h for h in hojas if h.startswith("MOVIL_") or h == "PAUTAS_APLICADAS")
    assert extra == ["MOVIL_APK", "MOVIL_AUDITORIA", "MOVIL_CONTROLES", "MOVIL_EPISODIOS", "MOVIL_EVENTOS",
                     "MOVIL_REFERENCIA", "MOVIL_USUARIOS", "PAUTAS_APLICADAS"]
    assert len(hojas["PAUTAS_APLICADAS"].columnas) == 18
    assert [c.nombre for c in hojas["MOVIL_CONTROLES"].columnas] == ["id", "episodioId", "registradoEn", "json"]
    # La cola de reenvío no tiene tabla: no se muda (tiene que llegar vacía).
    assert "MOVIL_PENDIENTES_RCE" not in hojas
    assert "REM_28" not in hojas


def test_filas_de_encabezado():
    hojas = esquema.hojas()
    assert hojas["CAMAS_ESTADO"].filas_encabezado == 2 and hojas["CAMAS_ESTADO"].fila_nombres == 1
    assert hojas["EVOLUCIONES"].filas_encabezado == 3 and hojas["EVOLUCIONES"].fila_nombres == 1
    assert hojas["TIMELINE"].filas_encabezado == 1 and hojas["TIMELINE"].fila_nombres == 0


def test_tipos_y_nombres_validos():
    for hoja in esquema.hojas().values():
        nombres = [c.nombre for c in hoja.columnas]
        assert len(set(nombres)) == len(nombres), hoja.nombre
        atributos = [c.atributo for c in hoja.columnas]
        assert len(set(atributos)) == len(atributos), hoja.nombre
        for columna in hoja.columnas:
            assert columna.tipo in esquema.TIPOS
            # Un nombre de campo de Django: identificador, sin «__», sin guion bajo final y sin chocar con lo técnico.
            assert re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", columna.atributo), columna.nombre
            assert "__" not in columna.atributo and not columna.atributo.endswith("_")
            assert columna.atributo not in ("fila", "pk", "id") and not columna.atributo.startswith("x_")


def test_identidad_y_excluidas_existen_en_el_esquema():
    for tabla in (esquema.IDENTIDAD, esquema.EXCLUIDAS):
        for hoja, columnas in tabla.items():
            for columna in columnas:
                assert esquema.hoja(hoja).tiene(columna), f"{hoja}.{columna}"
    for hoja, columna in esquema.RUT.items():
        assert esquema.hoja(hoja).columna(columna).identidad
    assert esquema.hoja("EVOLUCIONES").columna("PAC_NOMBRE").identidad
    assert not esquema.hoja("KINESIOLOGOS").columna("NOMBRE").identidad  # nombre del personal, no del paciente
    assert esquema.hoja("KINESIOLOGOS").columna("PIN_HUELLA").excluida


def test_toda_columna_con_nombre_de_paciente_o_rut_esta_clasificada():
    """Si Diego agrega una columna NOMBRE o RUT en una hoja nueva, esta prueba obliga a decidir si es identidad."""
    del_personal_o_equipos = {
        ("KINESIOLOGOS", "NOMBRE"), ("VENTILADORES", "NOMBRE"), ("STOCK_EQUIPOS", "NOMBRE"),
        ("MOVIMIENTOS_STOCK", "NOMBRE"), ("PLANTILLAS_EVOLUCION", "NOMBRE"), ("MOVIL_USUARIOS", "nombre"),
    }
    for hoja in esquema.hojas().values():
        for columna in hoja.columnas:
            if columna.nombre.upper() in ("NOMBRE", "PAC_NOMBRE", "RUT", "COD_HOSPITAL", "DATO"):
                assert columna.identidad or (hoja.nombre, columna.nombre) in del_personal_o_equipos, \
                    f"{hoja.nombre}.{columna.nombre} sin clasificar"


def test_origen_y_propiedades():
    assert set(esquema.origen()) == {"esquema_rce.json", "esquema_extra.json"}
    assert esquema.propiedad_se_traslada("ASIG_TURNO_2026-12-01_D")
    assert esquema.propiedad_se_traslada("MOVIL_DATOS_EPOCA")
    for secreta in ("KAPTUS_SERVIDOR_TOKEN", "MOVIL_PIN_PEPPER", "MOVIL_PASE_abc", "coord_hash_x", "BACKUP_FOLDER_ID",
                    "MOVIL_APP_TOKEN_HASH", "RCE_TOKEN"):
        assert not esquema.propiedad_se_traslada(secreta)
