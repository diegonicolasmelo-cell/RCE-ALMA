from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import coordinacion


class Command(BaseCommand):
    help = "Desbloquea a una persona y pone sus fallos en cero."

    def add_arguments(self, parser):
        parser.add_argument("correo")

    def handle(self, *args, correo, **opciones):
        if not coordinacion.desbloquear(correo, reloj.ahora()):
            raise CommandError("No hay una persona con ese correo.")
        self.stdout.write("Persona desbloqueada.")
