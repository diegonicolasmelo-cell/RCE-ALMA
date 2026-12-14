"""La marca del corte («el equipo ya trabaja en Django»), con la colación de las clínicas. Solo crea una tabla vacía."""
import importlib

from django.db import migrations, models


def colacion_binaria(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, ["rce_x_equipo_en_django"])


class Migration(migrations.Migration):

    dependencies = [
        ("rce", "0010_bitacora_repuesto"),
    ]

    operations = [
        migrations.CreateModel(
            name="EquipoEnDjango",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("desde", models.DateTimeField()),
            ],
            options={"db_table": "rce_x_equipo_en_django"},
        ),
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
