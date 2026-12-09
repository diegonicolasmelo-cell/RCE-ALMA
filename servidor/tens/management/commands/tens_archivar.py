from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import archivo


class Command(BaseCommand):
    help = "Archiva los registros de pacientes que ya no ocupan cama (más de 7 días)."

    def handle(self, *args, **opciones):
        r = archivo.archivar(reloj.ahora())
        if not r.get("ok"):
            raise CommandError("No se pudo archivar: la base está ocupada; reintenta en un momento.")
        self.stdout.write(f"Registros archivados: {r['movidos']}.")
