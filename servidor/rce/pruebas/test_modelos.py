"""T4: una tabla por hoja y una columna por columna, con los nombres de Diego."""
import io

import pytest
from django.core.management import call_command
from django.db import connection, connections

from rce import esquema, models
from rce.enrutador import ALIAS
from rce.pruebas.conftest import con_base
from rce.traslado import filas

solo_mariadb = pytest.mark.skipif(connection.vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")


def test_un_modelo_por_hoja():
    assert set(models.MODELOS) == set(esquema.hojas())
    assert models.modelo("EVOLUCIONES") is models.Evoluciones
    assert models.CamasEstado._meta.db_table == "rce_camas_estado"
    assert models.MovilControles._meta.db_table == "rce_movil_controles"
    for hoja, modelo in models.MODELOS.items():
        assert modelo.HOJA == hoja and modelo._meta.pk.name == "fila"


@con_base
def test_la_migracion_esta_al_dia():
    salida = io.StringIO()
    call_command("makemigrations", "rce", check=True, dry_run=True, stdout=salida, stderr=salida)


@con_base
def test_cada_tabla_tiene_las_columnas_de_su_hoja_con_el_nombre_exacto():
    conexion = connections[ALIAS]
    with conexion.cursor() as cursor:
        for hoja in esquema.hojas().values():
            en_base = [c.name for c in conexion.introspection.get_table_description(cursor, hoja.tabla)]
            esperadas = [c.nombre for c in hoja.columnas]
            tecnicas = ["fila", "x_crudo", "x_extras", "x_huella"] + (["x_huella_rut"] if hoja.columna_rut else [])
            assert sorted(en_base) == sorted(esperadas + tecnicas), hoja.nombre


def test_tipos_de_los_campos():
    campos = {c.name: c.get_internal_type() for c in models.Evoluciones._meta.get_fields()}
    assert campos["PATIENT_ID"] == "TextField"      # uuid como texto: hay episodios provisorios
    assert campos["AUTOR_EMAIL"] == "TextField"
    assert campos["DIAS_VM"] == "BigIntegerField"
    assert campos["VENT_FR"] == "FloatField"
    assert campos["ES_INGRESO"] == "BooleanField"
    assert campos["FECHA"] == "DateField"
    assert campos["TIMESTAMP"] == "DateTimeField"
    assert campos["FASE_JSON"] == "JSONField"
    assert campos["PAC_NOMBRE"] == "TextField"      # identidad: guarda el texto cifrado
    assert {c.name for c in models.MovilControles._meta.get_fields()} >= {"id_hoja", "episodioId", "registradoEn", "json"}
    assert "x_huella_rut" in {c.name for c in models.CamasEstado._meta.get_fields()}
    assert "x_huella_rut" not in {c.name for c in models.Evoluciones._meta.get_fields()}


@con_base
def test_una_evolucion_con_sus_396_columnas_llenas_se_guarda_y_vuelve_igual():
    """La fila más ancha posible: todas las columnas con dato y los textos de 40 caracteres (el peor caso para el
    tamaño de fila de InnoDB: hasta 40 bytes un texto se guarda dentro de la fila)."""
    hoja = esquema.hoja("EVOLUCIONES")
    de_tipo = {"texto": "x" * 40, "uuid": "u" * 40, "email": "e" * 40, "entero": 123456, "decimal": 98.6, "bool": True,
               "fecha": "2026-08-01", "ts": "2026-08-01T14:30:00.123Z", "json": '{"a":"' + "j" * 30 + '"}'}
    celdas = {c.nombre: de_tipo[c.tipo] for c in hoja.columnas}
    models.Evoluciones.objects.create(fila=4, **filas.campos_de(hoja, celdas))
    guardada = models.Evoluciones.objects.get(fila=4)
    assert guardada.x_crudo == {}
    assert filas.celdas_de(hoja, guardada) == celdas


@con_base
def test_un_texto_muy_largo_cabe():
    hoja = esquema.hoja("EVOLUCIONES")
    largo = "Texto inventado con ñ y 🫁. " * 2000
    models.Evoluciones.objects.create(fila=4, **filas.campos_de(hoja, {"EX_MP": largo, "PAC_NOMBRE": largo}))
    assert filas.celdas_de(hoja, models.Evoluciones.objects.get(fila=4)) == {"EX_MP": largo, "PAC_NOMBRE": largo}


@con_base
def test_tablas_auxiliares():
    models.PropiedadScript.objects.create(clave="MOVIL_DATOS_EPOCA", valor="3")
    models.FilaHuerfana.objects.create(hoja="EVOLUCIONES", fila=4, motivo=models.FilaHuerfana.SIN_EPISODIO)
    with pytest.raises(Exception):
        models.FilaHuerfana.objects.create(hoja="EVOLUCIONES", fila=4, motivo=models.FilaHuerfana.SIN_EPISODIO)


@solo_mariadb
@con_base
def test_las_tablas_clinicas_comparan_texto_byte_a_byte():
    conexion = connections[ALIAS]
    with conexion.cursor() as cursor:
        cursor.execute(
            "SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE 'rce\\_%%'")
        colaciones = dict(cursor.fetchall())
    assert len(colaciones) == len(esquema.hojas()) + 4
    assert set(colaciones.values()) == {"utf8mb4_nopad_bin"}
    models.Config.objects.create(fila=2, CLAVE="a1")
    models.Config.objects.create(fila=3, CLAVE="A1")
    models.Config.objects.create(fila=4, CLAVE="a1 ")
    assert models.Config.objects.filter(CLAVE="a1").count() == 1
