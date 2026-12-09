from django.core.management.base import BaseCommand

from tens.servicio import respaldo


class Command(BaseCommand):
    help = ("Imprime en JSON la huella de la base (por tabla de tens: filas y sha256 de los pk), la misma que sube "
            "con cada respaldo; sirve para comparar una restauración con diff. Sin datos de pacientes.")

    def handle(self, *args, **opciones):
        self.stdout.write(respaldo.huella_json(respaldo.huella()), ending="")
