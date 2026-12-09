from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import coordinacion


class Command(BaseCommand):
    help = "Emite el código de activación de una persona (8 caracteres hex en mayúsculas) y lo imprime solo."

    def add_arguments(self, parser):
        parser.add_argument("correo")

    def handle(self, *args, correo, **opciones):
        codigo = coordinacion.codigo_activacion(correo, reloj.ahora())
        if codigo is None:
            raise CommandError("No hay una persona activa con ese correo.")
        self.stdout.write(codigo)
