"""Crea una cuenta de coordinación con el permiso `tens.administrar` y segundo factor TOTP.

    manage.py kaptus_coordinacion_crear --correo X            pide la contraseña dos veces (getpass) e imprime
                                                              el QR del TOTP en la terminal, una vez.
    manage.py kaptus_coordinacion_crear --correo X --invitar  sin contraseña: imprime una vez un enlace de un solo
                                                              uso (24 h) para que la persona ponga su contraseña y
                                                              escanee su propio QR.

La contraseña nunca se acepta por argumento (quedaría en el historial). El QR, la clave manual y el enlace van solo
a la salida estándar; no se registran en logs ni en la auditoría. Del token de invitación se guarda solo su sha256.
"""
import getpass
import io
from base64 import b32encode

import segno
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice

from coordinacion import cuentas
from tens import reloj
from tens.servicio import config


class Command(BaseCommand):
    help = "Crea una cuenta de coordinación (permiso tens.administrar) con segundo factor TOTP."

    def add_arguments(self, parser):
        parser.add_argument("--correo", required=True)
        parser.add_argument("--invitar", action="store_true",
                            help="Sin contraseña: imprime un enlace de un solo uso que vence en 24 h.")
        # Se declaran solo para rechazarlas con un mensaje claro: la contraseña se pide con getpass.
        for opcion in ("--password", "--contrasena", "--contraseña", "--clave"):
            parser.add_argument(opcion, dest="contrasena_por_argumento", default=None, help="No se acepta.")

    def handle(self, *args, correo, invitar, contrasena_por_argumento, **opciones):
        if contrasena_por_argumento is not None:
            raise CommandError("La contraseña no se acepta por argumento: el comando la pide sin mostrarla.")
        correo = cuentas.normalizar(correo)
        try:
            validate_email(correo)
        except ValidationError:
            raise CommandError("El correo no es válido.") from None
        if cuentas.existe_cuenta(correo):
            raise CommandError("Ya existe una cuenta de coordinación con ese correo.")
        if invitar:
            self._invitar(correo)
        else:
            self._crear(correo)

    def _crear(self, correo):
        contrasena = getpass.getpass("Contraseña: ")
        if contrasena != getpass.getpass("Repite la contraseña: "):
            raise CommandError("Las contraseñas no coinciden; no se creó nada.")
        modelo = get_user_model()
        try:
            validate_password(contrasena, user=modelo(username=correo, email=correo))
        except ValidationError as e:
            raise CommandError("Contraseña rechazada: " + " ".join(e.messages)) from None
        ahora = reloj.ahora()
        with transaction.atomic():
            usuario = cuentas.crear_cuenta(correo, contrasena)
            dispositivo = TOTPDevice.objects.create(user=usuario, name="principal", confirmed=True)
            config.auditar(ahora, correo, "coord_cuenta", "cuenta creada por comando, con segundo factor")
        qr = io.StringIO()
        segno.make(dispositivo.config_url, error="m").terminal(out=qr, compact=True)
        self.stdout.write("Escanea este código con la aplicación de autenticación (se muestra una sola vez):")
        self.stdout.write(qr.getvalue())
        self.stdout.write("Clave para escribirla a mano: " + b32encode(dispositivo.bin_key).decode("ascii"))
        self.stdout.write("Cuenta creada. Limpia la terminal (clear) después de escanear.")

    def _invitar(self, correo):
        base = (getattr(settings, "KAPTUS_URL_PUBLICA", "") or "").strip().rstrip("/")
        if not base:
            raise CommandError("Falta KAPTUS_URL_PUBLICA en el .env (p. ej. https://kaptus.ejemplo.cl); "
                               "sin ella no se puede armar el enlace de invitación.")
        if not base.startswith("https://") or len(base) <= len("https://"):
            raise CommandError("KAPTUS_URL_PUBLICA debe empezar con https://.")
        ahora = reloj.ahora()
        with transaction.atomic():
            usuario = cuentas.crear_cuenta(correo, None)
            token = cuentas.crear_invitacion(usuario, ahora)
            config.auditar(ahora, correo, "coord_cuenta", "invitación emitida por comando (vence en 24 h)")
        self.stdout.write("Enlace de un solo uso (vence en 24 h; se muestra una sola vez):")
        self.stdout.write(f"{base}/coordinacion/invitacion/{token}")
