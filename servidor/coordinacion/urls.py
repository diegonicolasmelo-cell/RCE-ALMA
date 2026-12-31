from django.urls import path

from coordinacion import vistas

urlpatterns = [
    path("", vistas.inicio),
    path("usuarios", vistas.usuarios),
    path("persona/<int:id>", vistas.persona),
    path("persona/<int:id>/codigo", vistas.codigo),
    path("persona/<int:id>/desbloquear", vistas.desbloquear),
    path("persona/<int:id>/desactivar", vistas.desactivar),
    path("configuracion", vistas.configuracion),
    path("censo-ensayo", vistas.censo_ensayo),
    path("auditoria", vistas.auditoria),
    path("entrar", vistas.entrar),
    path("segundo-factor", vistas.segundo_factor),
    path("salir", vistas.salir),
    path("invitacion/<str:token>", vistas.invitacion),
]
