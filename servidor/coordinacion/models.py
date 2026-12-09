from django.conf import settings
from django.db import models


class InvitacionCoordinacion(models.Model):
    """Enlace de un solo uso para que una cuenta de coordinación ponga su contraseña y su propio segundo factor.

    Solo se guarda la huella sha256 (hex en minúsculas) del token; el token sale una vez por la terminal del
    comando `kaptus_coordinacion_crear --invitar`. La huella se busca siempre en minúsculas, así no depende de la
    colación de la base. Vence a las 24 h; `usada_en` marca el único uso."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="invitaciones_coordinacion")
    huella = models.CharField(max_length=64, unique=True)
    vence = models.DateTimeField()
    usada_en = models.DateTimeField(null=True, blank=True)
