from django.urls import include, path

from tens import ensayo, vistas

urlpatterns = [
    path("salud", vistas.salud),
    path("exec", vistas.entrada),
    # Pantalla de coordinación (sesión, CSRF y segundo factor); la API del teléfono sigue sin CSRF ni cookie.
    path("coordinacion/", include("coordinacion.urls")),
    # Puerta del celular de kinesiología (mudanza etapa 4); responde SIN_BASE_CLINICA si no hay alias `rce`.
    path("movil/", include("movil.urls")),
    # Pantalla del RCE (mudanza etapa 4, bloque 2): POST /rce/api; SIN_BASE_CLINICA si no hay alias `rce`.
    path("rce/", include("rce.api.urls")),
    # Pulse retirado (Manuel, 10-dic-2026): /pulse/exec responde siempre PUERTA_CERRADA, sin leer el cuerpo.
    path("pulse/", include("pulse.urls")),
    path("", vistas.entrada),
    # Modo de ensayo: responden 404 si KAPTUS_ENSAYO está apagado (lo decide la vista en cada petición).
    path("_ensayo/censo", ensayo.vista_censo),
    path("_ensayo/reloj", ensayo.vista_reloj),
    path("_ensayo/apagar-censo", ensayo.vista_apagar_censo),
    path("_ensayo/registros", ensayo.vista_registros),
    path("_ensayo/pertenencias", ensayo.vista_pertenencias),
]
