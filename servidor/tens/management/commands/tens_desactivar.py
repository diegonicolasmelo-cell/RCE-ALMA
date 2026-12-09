from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import coordinacion


class Command(BaseCommand):
    help = "Desactiva a una persona y cierra sus sesiones; lo que anotó se conserva."

    def add_arguments(self, parser):
        parser.add_argument("correo")

    def handle(self, *args, correo, **opciones):
        if not coordinacion.desactivar(correo, reloj.ahora()):
            raise CommandError("No hay una persona con ese correo.")
        self.stdout.write("Persona desactivada.")
