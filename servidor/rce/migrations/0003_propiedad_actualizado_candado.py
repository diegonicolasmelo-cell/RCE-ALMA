"""Etapa 4: `actualizado` en las propiedades protegidas y la tabla de candados con nombre (rce.logica.candado).
La tabla nueva queda con la colación binaria, como las demás clínicas (0002)."""
import importlib

from django.db import migrations, models


def colacion_binaria(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, ["rce_x_candado"])


class Migration(migrations.Migration):

    dependencies = [
        ('rce', '0002_colacion_mariadb'),
    ]

    operations = [
        migrations.CreateModel(
            name='Candado',
            fields=[
                ('nombre', models.CharField(max_length=100, primary_key=True, serialize=False)),
            ],
            options={
                'db_table': 'rce_x_candado',
            },
        ),
        migrations.AddField(
            model_name='propiedadscript',
            name='actualizado',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
