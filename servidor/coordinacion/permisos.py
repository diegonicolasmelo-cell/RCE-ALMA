"""`@coordinacion_requerida`: la pantalla de coordinación exige sesión, segundo factor verificado y el permiso
`tens.administrar` (diferencia 8). Sin sesión → /coordinacion/entrar; sin segundo factor →
/coordinacion/segundo-factor; sin permiso → 403. Las respuestas no se guardan en caché."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

ENTRAR = "/coordinacion/entrar"
SEGUNDO_FACTOR = "/coordinacion/segundo-factor"


def verificado(usuario) -> bool:
    return bool(usuario.is_authenticated and getattr(usuario, "is_verified", lambda: False)())


def coordinacion_requerida(vista):
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        usuario = request.user
        if not usuario.is_authenticated:
            return redirect(ENTRAR)
        if not verificado(usuario):
            return redirect(SEGUNDO_FACTOR)
        if not usuario.has_perm("tens.administrar"):
            raise PermissionDenied
        respuesta = vista(request, *args, **kwargs)
        respuesta["Cache-Control"] = "no-store"
        return respuesta

    return envuelta
