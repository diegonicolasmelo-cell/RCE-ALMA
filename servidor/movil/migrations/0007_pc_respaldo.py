import importlib

from django.db import migrations, models


def colacion_binaria(apps, schema_editor):
    """Como la 0006: la huella se compara byte a byte en MariaDB (no-op en SQLite)."""
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, ["movil_pcrespaldo"])


class Migration(migrations.Migration):

    dependencies = [
        ('movil', '0006_huella'),
    ]

    operations = [
        migrations.CreateModel(
            name='PcRespaldo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('huella', models.CharField(max_length=64, unique=True)),
                ('nombre', models.CharField(max_length=40)),
                ('dado_por', models.CharField(max_length=254)),
                ('creado', models.DateTimeField()),
                ('ultimo_uso', models.DateTimeField()),
                ('quitado_en', models.DateTimeField(blank=True, null=True)),
                ('rastro', models.CharField(blank=True, default='', max_length=600)),
            ],
        ),
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
