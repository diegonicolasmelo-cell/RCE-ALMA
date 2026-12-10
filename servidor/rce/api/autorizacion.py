"""`autorizar(token, firmaDeclarada)` de la pantalla (infra_auth.gs, commit de Diego 499358a), con la entrada de Django.

Diego verifica un ID token de Google (tokeninfo) o, con CONFIG AUTH_DEV_MODE=TRUE, deja entrar a cualquiera como
`dev@local`. Aquí (decisiones del bloque 2a, en servidor/LEEME.md):
- el `token` es una sesión de persona emitida tras correo + PIN (la misma tabla `movil.Sesion` del celular: diseño 6.5,
  dotación unificada); se guarda solo su huella y vence en el corte de turno. El ingreso con PIN en la pantalla llega
  con el bloque 4.
- AUTH_DEV_MODE no abre la puerta nunca: la puerta abierta de la marcha blanca no se porta (diseño 6.5).
- La firma sale de KINESIOLOGOS (correo ACTIVO) en cada petición, sin el caché de 5 minutos de Diego.
Los mensajes son los de Diego: la pantalla reabre el ingreso cuando el error dice «Sesión no válida»."""
from datetime import datetime

from movil.models import Sesion
from rce.logica import js
from rce.logica.kinesiologos import firma_de_email
from tens.servicio import acceso

NO_AUTORIZADO = "NO_AUTORIZADO"
SESION_NO_VALIDA = "Sesión no válida. Inicia sesión con Google."


def correo_de_sesion(token, ahora: datetime) -> "str | None":
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    s = Sesion.objects.filter(huella=acceso.sha256(token), vence__gt=ahora).first()
    return s.correo.lower() if s else None


def autorizar(token, firma_declarada, ahora: datetime) -> dict:
    correo = correo_de_sesion(token, ahora)
    if not correo:
        return {"ok": False, "error": SESION_NO_VALIDA, "codigo": NO_AUTORIZADO}
    firma = firma_de_email(correo)
    if not firma:
        return {"ok": False, "error": f"Tu correo ({correo}) no está registrado como kinesiólogo.", "codigo": NO_AUTORIZADO}
    decl = js.recortar(js.texto(firma_declarada)) if js.verdad(firma_declarada) else ""
    if decl and decl != firma:
        return {"ok": False, "error": f"No puedes firmar como {decl}: tu firma es {firma}.", "codigo": NO_AUTORIZADO}
    return {"ok": True, "email": correo, "firma": firma, "dev": False}
