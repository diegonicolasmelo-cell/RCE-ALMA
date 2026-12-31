"""Estadías por cama (R5): tabla Estadia, quién ocupó cada cama y desde cuándo.

Como `tens_pertenencia` en la 0006, `tens_estadia` nacería en MariaDB con la colación por defecto de la base, que
junta mayúsculas y espacios finales: los pids «p1», «P1» y «p1 » serían el mismo. Aquí se convierte a
utf8mb4_nopad_bin con la misma función de la 0004. Fuera de MariaDB/MySQL no hace nada."""
import importlib

from django.db import migrations, models


def colacion_estadia(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(
        schema_editor, [apps.get_model("tens", "Estadia")._meta.db_table]
    )


class Migration(migrations.Migration):

    dependencies = [
        ('tens', '0006_pertenencia'),
    ]

    operations = [
        migrations.CreateModel(
            name='Estadia',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('pid', models.CharField(max_length=64)),
                ('cama', models.FloatField()),
                ('desde', models.DateTimeField()),
                ('hasta', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'indexes': [models.Index(fields=['cama', 'desde'], name='tens_estadia_cama_desde')],
            },
        ),
        # atomic=False, como la 0004, la 0005 y la 0006: MariaDB no deshace DDL y Django no deja ejecutarlo dentro de
        # un atomic.
        migrations.RunPython(colacion_estadia, migrations.RunPython.noop, atomic=False),
    ]
