"""Cola del espejo hacia la planilla y su destino, con la colación binaria de las clínicas."""
import importlib

from django.db import migrations, models


def colacion_binaria(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, [
        "rce_x_tarea_espejo", "rce_x_destino_espejo"])


class Migration(migrations.Migration):

    dependencies = [
        ("rce", "0006_2h_cifrar_entregas_turno"),
    ]

    operations = [
        migrations.CreateModel(
            name="TareaEspejo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("hoja", models.CharField(max_length=40)),
                ("fila", models.PositiveIntegerField()),
                ("operacion", models.CharField(max_length=10)),
                ("creado", models.DateTimeField()),
                ("huella_previa", models.CharField(blank=True, default="", max_length=64)),
                ("intentos", models.PositiveIntegerField(default=0)),
                ("proximo", models.DateTimeField(blank=True, null=True)),
                ("error", models.CharField(blank=True, default="", max_length=32)),
            ],
            options={
                "db_table": "rce_x_tarea_espejo",
                "ordering": ["id"],
                "indexes": [models.Index(fields=["hoja", "fila"], name="rce_espejo_hoja_fila")],
            },
        ),
        migrations.CreateModel(
            name="DestinoEspejo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("planilla_id", models.CharField(max_length=200)),
                ("titulo", models.CharField(blank=True, default="", max_length=200)),
                ("confirmado", models.DateTimeField()),
            ],
            options={"db_table": "rce_x_destino_espejo"},
        ),
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
