from django.urls import path

from . import importador, vistas

urlpatterns = [
    # Una sola dirección, como el `api(accion, datos, token)` de Apps Script (plan de la etapa 4, bloque 2).
    path("api", vistas.api),
    # Importador de gases del laboratorio, con su llave propia (diseño 6.6 y 6.8; familia 2j).
    path("gases", importador.importar),
]
