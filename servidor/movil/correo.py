"""El correo con el código (`movil/codigo.py`), por la casilla MOVIL_SMTP_* del `.env`. Siempre cifrado: SSL en el 465,
STARTTLS en los demás puertos. Diez segundos de espera, para no dejar colgado el cron del minuto."""
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMessage
from django.core.mail.backends.smtp import EmailBackend

ASUNTO = "Tu código para entrar a Kaptus"   # sin el código: el asunto se ve en la pantalla bloqueada
TEXTO = """Tu código de Kaptus es:

{codigo}

Escríbelo donde lo pediste (la app o la pantalla del RCE) para crear tu contraseña. Dura 30 minutos y sirve una sola vez. Si pediste varios, vale el último.

Si no lo pediste, no hagas nada: tu contraseña no cambió. No le des este código a nadie, tampoco a Coordinación.
"""


def preparar() -> EmailBackend:
    ssl = settings.MOVIL_SMTP_PUERTO == 465
    return EmailBackend(host=settings.MOVIL_SMTP_HOST, port=settings.MOVIL_SMTP_PUERTO,
                        username=settings.MOVIL_SMTP_USUARIO, password=settings.MOVIL_SMTP_CLAVE,
                        use_ssl=ssl, use_tls=not ssl, timeout=10, fail_silently=False)


def mensaje(para: str, codigo: str, conexion) -> EmailMessage:
    return EmailMessage(ASUNTO, TEXTO.format(codigo=codigo), formataddr(("Kaptus", settings.MOVIL_CORREO_REMITENTE)),
                        [para], connection=conexion, headers={"Auto-Submitted": "auto-generated"})


class Conexion:
    """Una conexión abierta, para toda la tanda. Si no se puede abrir o enviar, lanza la excepción de smtplib."""

    def __init__(self):
        self._smtp = preparar()
        self._smtp.open()

    def enviar(self, para: str, codigo: str) -> None:
        self._smtp.send_messages([mensaje(para, codigo, self._smtp)])

    def viva(self) -> bool:
        """¿Sigue atendiendo? Tras un 421 o un corte, smtplib queda sin conexión."""
        try:
            return self._smtp.connection.noop()[0] == 250
        except Exception:  # noqa: BLE001 — sin conexión
            return False

    def cerrar(self) -> None:
        try:
            self._smtp.close()
        except Exception:  # noqa: BLE001 — lo enviado ya salió; una despedida fallida no es un error
            pass
