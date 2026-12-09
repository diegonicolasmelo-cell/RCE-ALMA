"""MariaDB compara por defecto sin distinguir mayúsculas ni espacios finales: `a1`, `A1` y `a1 ` serían el mismo
`id`. Con utf8mb4_nopad_bin cada texto se compara byte a byte y el espacio final cuenta, como en SQLite.
Fuera de MariaDB/MySQL no hace nada. Reversa: no-op (volver a una colación que junta ids no se desea)."""
from django.db import migrations

COLACION = "utf8mb4_nopad_bin"


def convertir(schema_editor, tablas) -> None:
    """ALTER … CONVERT TO utf8mb4_nopad_bin de cada tabla dada (solo en MariaDB/MySQL). La usa también la 0005."""
    conexion = schema_editor.connection
    if conexion.vendor != "mysql":
        return
    nombre = conexion.ops.quote_name
    # Hoy ninguna llave foránea es de texto (Sesion.persona apunta a un entero), pero si alguna lo fuera, convertir
    # una tabla antes que la otra dejaría la llave con colaciones distintas y MariaDB rechazaría el ALTER.
    schema_editor.execute("SET FOREIGN_KEY_CHECKS = 0")
    try:
        for tabla in tablas:
            schema_editor.execute(
                f"ALTER TABLE {nombre(tabla)} CONVERT TO CHARACTER SET utf8mb4 COLLATE {COLACION}"
            )
    finally:
        schema_editor.execute("SET FOREIGN_KEY_CHECKS = 1")


def colacion_binaria(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    tablas = sorted(
        m._meta.db_table for m in apps.get_app_config("tens").get_models()
        if m._meta.managed and not m._meta.proxy
    )
    convertir(schema_editor, tablas)


class Migration(migrations.Migration):

    dependencies = [
        ("tens", "0003_paciente_orden"),
    ]

    operations = [
        # atomic=False: MariaDB no deshace DDL y Django prohíbe ejecutarlo dentro de una transacción
        # (TransactionManagementError). Cada ALTER es idempotente: si falla a medias, se puede repetir.
        migrations.RunPython(colacion_binaria, migrations.RunPython.noop, atomic=False),
    ]
