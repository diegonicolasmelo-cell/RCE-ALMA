"""Emite el PIN temporal con que una persona de la dotación del celular define su primer PIN (o uno olvidado)."""
from django.core.management.base import BaseCommand, CommandError

from movil import ingreso
from tens import reloj


class Command(BaseCommand):
    help = ("Emite un PIN temporal de 6 dígitos (vale 24 h, solo para definir el PIN) y lo imprime UNA vez. "
            "Necesita la base clínica.")

    def add_arguments(self, parser):
        parser.add_argument("correo")

    def handle(self, *args, correo, **opciones):
        pin = ingreso.emitir_pin_temporal(correo, reloj.ahora())
        if pin is None:
            raise CommandError("No hay una persona en la dotación del celular con ese correo.")
        self.stdout.write(pin)
