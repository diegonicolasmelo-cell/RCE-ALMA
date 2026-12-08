from django.db import migrations


def crear_candado(apps, schema_editor):
    apps.get_model("tens", "Candado").objects.get_or_create(pk=1)


class Migration(migrations.Migration):

    dependencies = [
        ("tens", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(crear_candado, migrations.RunPython.noop),
    ]
