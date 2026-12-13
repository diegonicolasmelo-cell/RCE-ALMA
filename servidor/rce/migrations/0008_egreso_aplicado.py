"""Los egresos del celular que ya dieron el alta, con la colación binaria de las clínicas."""
import importlib

from django.db import migrations, models


def colacion_binaria(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, ["rce_x_egreso_aplicado"])


class Migration(migrations.Migration):

    dependencies = [
        ("rce", "0007_tarea_espejo"),
    ]

    operations = [
        migrations.CreateModel(
            name="EgresoAplicado",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("id_item", models.CharField(max_length=64)),
                ("hora_toma", models.CharField(max_length=16)),
                ("patient_id", models.CharField(max_length=200)),
                ("en", models.DateTimeField()),
            ],
            options={
                "db_table": "rce_x_egreso_aplicado",
                "constraints": [models.UniqueConstraint(fields=("id_item", "hora_toma"), name="rce_egreso_id_hora")],
            },
        ),
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
