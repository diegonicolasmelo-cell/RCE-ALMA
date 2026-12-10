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


class SesionRce(models.Model):
    """Sesión del modo Coordinación de la pantalla del RCE (`COORD_ENTRAR`, familia 2b de la etapa 4).

    Reemplaza la sesión en CacheService de Diego (`coordses_<token>`, svc_coordinacion.gs): la abre una cuenta de
    coordinación de Django (contraseña + segundo factor), queda solo la huella sha256 (hex en minúsculas) del token
    y vence por INACTIVIDAD: cada uso corre `vence` 30 minutos. `firma` es la de KINESIOLOGOS para el correo de la
    cuenta, la que queda en cada corrección y en AUDIT_LOG."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sesiones_rce")
    huella = models.CharField(max_length=64, unique=True)
    firma = models.CharField(max_length=40)
    vence = models.DateTimeField(db_index=True)


class FallosCoordRce(models.Model):
    """Intentos fallidos de `COORD_ENTRAR` por cuenta, como `coord_fallidos_<usuario>` de Diego (Propiedades): al
    tercero se espera 15 minutos y la cuenta vuelve a cero; entrar bien los borra. `temporal` es `coord_temp_<usuario>`:
    la clave la puso COORD_RESTABLECER y hay que cambiarla al entrar."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fallos_rce")
    n = models.PositiveSmallIntegerField(default=0)
    hasta = models.DateTimeField(null=True, blank=True)
    temporal = models.BooleanField(default=False)
