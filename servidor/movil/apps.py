from django.apps import AppConfig


class MovilConfig(AppConfig):
    """Puerta del celular de kinesiología (app Kaptus Kine): el contrato de `svc_movil.gs` sobre la base clínica."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "movil"
