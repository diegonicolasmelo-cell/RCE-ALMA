from django.urls import path

from rce.pantalla import vistas as pantalla

from . import vistas

urlpatterns = [
    # Una sola dirección, como el `api(accion, datos, token)` de Apps Script (plan de la etapa 4, bloque 2).
    path("api", vistas.api),
    # Pantalla del RCE servida por Django, con ingreso por correo + PIN (bloque 4a; diseño 6.5).
    path("", pantalla.pagina_rce),
    path("ingreso", pantalla.ingreso_rce),
    path("pin", pantalla.pin_rce),
    path("codigo", pantalla.codigo_rce),
    path("clave", pantalla.clave_rce),
    path("salir", pantalla.salir_rce),
    path("uso", pantalla.uso_rce),
]
