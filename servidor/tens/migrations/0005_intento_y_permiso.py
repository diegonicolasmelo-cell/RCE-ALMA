"""Tarea 3 de la etapa 2: tabla Intento (límite de intentos, diferencia 6) y permiso `tens.administrar`.

La 0004 convirtió a utf8mb4_nopad_bin solo las tablas que existían; `tens_intento` nacería en MariaDB con la
colación por defecto de la base, que junta mayúsculas y espacios finales. Como su `clave` lleva correos y orígenes,
aquí se convierte también (la misma función de la 0004). Fuera de MariaDB/MySQL no hace nada."""
import importlib

from django.db import migrations, models


def colacion_intento(apps, schema_editor):
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(
        schema_editor, [apps.get_model("tens", "Intento")._meta.db_table]
    )


class Migration(migrations.Migration):

    dependencies = [
        ("tens", "0004_colacion_mariadb"),
    ]

    operations = [
        migrations.CreateModel(
            name="Intento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("clave", models.CharField(db_index=True, max_length=200)),
                ("en", models.DateTimeField(db_index=True)),
            ],
            options={
                "indexes": [models.Index(fields=["clave", "en"], name="tens_intento_clave_en")],
            },
        ),
        migrations.AlterModelOptions(
            name="persona",
            options={"permissions": [("administrar", "Administrar dotación, códigos y configuración")]},
        ),
        # atomic=False, como la 0004: MariaDB no deshace DDL y Django no deja ejecutarlo dentro de un atomic.
        migrations.RunPython(colacion_intento, migrations.RunPython.noop, atomic=False),
    ]
