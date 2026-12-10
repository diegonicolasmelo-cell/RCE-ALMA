"""Las tablas clínicas comparan texto byte a byte, como la planilla y como SQLite (`a1`, `A1` y `a1 ` son
distintos): utf8mb4_nopad_bin, igual que las de `tens` (su migración 0004). Fuera de MariaDB/MySQL no hace nada."""
import importlib

from django.db import migrations


def colacion_binaria(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    tablas = sorted(
        m._meta.db_table for m in apps.get_app_config("rce").get_models()
        if m._meta.managed and not m._meta.proxy
    )
    importlib.import_module("tens.migrations.0004_colacion_mariadb").convertir(schema_editor, tablas)


class Migration(migrations.Migration):

    dependencies = [
        ("rce", "0001_initial"),
    ]

    operations = [
        # atomic=False: MariaDB no deshace DDL y Django prohíbe ejecutarlo dentro de una transacción.
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
