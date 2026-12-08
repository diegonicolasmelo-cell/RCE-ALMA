from django.urls import path

from tens import vistas

urlpatterns = [
    path("salud", vistas.salud),
]
