from django.urls import path

from coordinacion import vistas

urlpatterns = [
    path("", vistas.inicio),
    path("entrar", vistas.entrar),
    path("segundo-factor", vistas.segundo_factor),
    path("salir", vistas.salir),
    path("invitacion/<str:token>", vistas.invitacion),
]
