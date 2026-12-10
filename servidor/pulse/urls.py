from django.urls import path

from . import vistas

urlpatterns = [
    # Una sola dirección, como el doPost de Apps Script: todo va con el campo `accion` del cuerpo.
    path("exec", vistas.exec_),
]
