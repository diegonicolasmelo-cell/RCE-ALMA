"""La sesión de Coordinación queda atada a la persona que la abrió. Solo agrega una columna que admite NULL: las filas que
había quedan sin persona y valen como vencidas, y el código anterior sigue funcionando con la columna puesta."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('coordinacion', '0003_intentos_rce'),
    ]

    operations = [
        migrations.AddField(
            model_name='sesionrce',
            name='persona',
            field=models.CharField(blank=True, max_length=254, null=True),
        ),
    ]
