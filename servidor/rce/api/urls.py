from django.urls import path

from . import vistas

urlpatterns = [
    # Una sola dirección, como el `api(accion, datos, token)` de Apps Script (plan de la etapa 4, bloque 2).
    path("api", vistas.api),
]
