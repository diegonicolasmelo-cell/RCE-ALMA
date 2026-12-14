"""El cuaderno de repuesto de la bitácora, con la colación binaria de las clínicas. Solo crea una tabla vacía."""
import importlib

from django.db import migrations, models


def colacion_binaria(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, ["rce_x_bitacora_repuesto"])


class Migration(migrations.Migration):

    dependencies = [
        ("rce", "0009_pendiente_quien_sube"),
    ]

    operations = [
        migrations.CreateModel(
            name="BitacoraRepuesto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("destino", models.CharField(max_length=20)),
                ("creado", models.DateTimeField()),
                ("linea", models.TextField()),
                ("traspasada_a", models.BigIntegerField(null=True)),
                ("intentos", models.PositiveIntegerField(default=0)),
            ],
            options={"db_table": "rce_x_bitacora_repuesto", "ordering": ["id"]},
        ),
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
