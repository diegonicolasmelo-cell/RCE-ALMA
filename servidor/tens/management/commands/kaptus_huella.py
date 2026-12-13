from django.core.management.base import BaseCommand, CommandError

from tens.servicio import respaldo


class Command(BaseCommand):
    help = ("Imprime en JSON la huella de la base (por tabla de tens, o de rce con --base rce: filas y sha256 de los pk), la misma que sube "
            "con cada respaldo; sirve para comparar una restauración con diff. Sin datos de pacientes.")

    def add_arguments(self, parser):
        parser.add_argument("--base", choices=[b.alias for b in (respaldo.TENS, respaldo.CLINICA)], default="default",
                            help="rce = la base clínica (por defecto, la de TENS).")

    def handle(self, *args, **opciones):
        if opciones["base"] not in [b.alias for b in respaldo.bases()]:
            raise CommandError("No hay base clínica configurada (DATABASE_RCE_URL).")
        self.stdout.write(respaldo.huella_json(respaldo.huella(opciones["base"])), ending="")
