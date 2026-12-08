from django.urls import path

from tens import vistas

urlpatterns = [
    path("salud", vistas.salud),
    path("exec", vistas.entrada),
    path("", vistas.entrada),
]
