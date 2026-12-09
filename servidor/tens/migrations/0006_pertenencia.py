"""Pertenencias (R27–R35): tabla Pertenencia, la hoja PERTENENCIAS de Logica.gs.

Como `tens_intento` en la 0005, `tens_pertenencia` nacería en MariaDB con la colación por defecto de la base, que
junta mayúsculas y espacios finales: `id`, `pid` y `previo` («p1», «P1» y «p1 ») serían el mismo. Aquí se convierte
a utf8mb4_nopad_bin con la misma función de la 0004. Fuera de MariaDB/MySQL no hace nada."""
import importlib

from django.db import migrations, models


def colacion_pertenencia(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(
        schema_editor, [apps.get_model("tens", "Pertenencia")._meta.db_table]
    )


class Migration(migrations.Migration):

    dependencies = [
        ('tens', '0005_intento_y_permiso'),
    ]

    operations = [
        migrations.CreateModel(
            name='Pertenencia',
            fields=[
                ('id', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('pid', models.CharField(max_length=64)),
                ('cama', models.FloatField()),
                ('version', models.IntegerField()),
                ('tipo', models.CharField(max_length=16)),
                ('texto', models.TextField(blank=True, default='')),
                ('entrega', models.TextField(blank=True, default='')),
                ('recibe', models.CharField(blank=True, default='', max_length=40)),
                ('anticipada', models.BooleanField(default=False)),
                ('cerrada', models.BooleanField(default=False)),
                ('previo', models.CharField(blank=True, max_length=64, null=True)),
                ('autor', models.CharField(blank=True, default='', max_length=254)),
                ('correo', models.CharField(blank=True, default='', max_length=254)),
                ('escrito_en', models.DateTimeField()),
                ('en', models.DateTimeField()),
                ('orden', models.BigIntegerField(unique=True)),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('pid', 'version'), name='tens_pertenencia_pid_version')],
            },
        ),
        # atomic=False, como la 0004 y la 0005: MariaDB no deshace DDL y Django no deja ejecutarlo dentro de un atomic.
        migrations.RunPython(colacion_pertenencia, migrations.RunPython.noop, atomic=False),
    ]
