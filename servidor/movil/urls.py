from django.urls import path

from . import vistas

urlpatterns = [
    # Una sola dirección (decisión 6 del plan): la app manda todo a una URL con el campo `accion` (POST) o con
    # `token`/`recurso`/`desde` (GET), como al /exec de Apps Script.
    path("exec", vistas.exec_),
]
