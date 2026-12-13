"""Quién subió cada ítem de la cola, y si lo respaldaba su sesión. Admiten vacío: el código anterior sigue insertando."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("rce", "0008_egreso_aplicado"),
    ]

    operations = [
        migrations.AddField("pendienterce", "subio", models.CharField(max_length=254, null=True)),
        migrations.AddField("pendienterce", "con_sesion", models.BooleanField(null=True)),
    ]
