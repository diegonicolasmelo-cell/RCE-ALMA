"""Tarea 4 de la etapa 2: invitación de un solo uso para las cuentas de coordinación.

Sin colación binaria: `huella` es el sha256 en hex que se guarda y se busca siempre en minúsculas, así una base
que no distingue mayúsculas no cambia nada."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='InvitacionCoordinacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('huella', models.CharField(max_length=64, unique=True)),
                ('vence', models.DateTimeField()),
                ('usada_en', models.DateTimeField(blank=True, null=True)),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='invitaciones_coordinacion', to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
