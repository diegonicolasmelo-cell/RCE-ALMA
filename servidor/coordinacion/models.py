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
    cuenta, la que queda en cada corrección y en AUDIT_LOG. `persona` es el correo (en minúsculas) de la sesión de la
    pantalla que la abrió: en manos de otra persona no vale. Vacío en las abiertas antes de la 0004, que no valen."""
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sesiones_rce")
    huella = models.CharField(max_length=64, unique=True)
    firma = models.CharField(max_length=40)
    vence = models.DateTimeField(db_index=True)
    persona = models.CharField(max_length=254, null=True, blank=True)   # admite NULL: el código anterior no la escribe


class FallosCoordRce(models.Model):
    """Estado de una cuenta de coordinación en el RCE: `temporal` es `coord_temp_<usuario>` de Diego (la clave la puso
    COORD_RESTABLECER y hay que cambiarla antes de hacer otra cosa). Los intentos fallidos ya no viven aquí sino en
    `IntentosCoordRce` (revisión de seguridad del PR #46)."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fallos_rce")
    temporal = models.BooleanField(default=False)


class IntentosCoordRce(models.Model):
    """Contadores de intentos fallidos del modo Coordinación (COORD_ENTRAR y la clave actual de COORD_CAMBIAR_CLAVE).

    `clave` es la huella sha256 de lo que se cuenta, nunca el texto: `par|<correo de la persona>|<usuario tecleado>`
    (3 fallos → 15 min, como `coord_fallidos_*` de Diego pero por persona y cuenta) o `cuenta|<usuario tecleado>` (el
    tope global holgado de la cuenta, en una ventana de 60 min). Se cuenta por el texto tecleado, exista o no la cuenta:
    así el bloqueo no revela qué cuentas existen. `n` sube con `F()` dentro de una transacción con `select_for_update`."""
    clave = models.CharField(max_length=64, unique=True)
    n = models.PositiveIntegerField(default=0)
    desde = models.DateTimeField(null=True, blank=True)
    hasta = models.DateTimeField(null=True, blank=True)
