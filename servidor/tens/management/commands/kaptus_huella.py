import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from tens.servicio import respaldo


class Command(BaseCommand):
    help = ("Imprime en JSON la huella de la base (por tabla de tens, o de rce con --base rce: filas y sha256 de los pk), la misma que sube "
            "con cada respaldo; sirve para comparar una restauración con diff. Sin datos de pacientes.")

    def add_arguments(self, parser):
        parser.add_argument("--base", choices=[b.alias for b in (respaldo.TENS, respaldo.CLINICA)], default="default",
                            help="rce = la base clínica (por defecto, la de TENS).")
        parser.add_argument("--comparar", metavar="ARCHIVO",
                            help="La compara con una .huella.json guardada; dice HUELLA IGUAL o sale con error.")

    def handle(self, *args, **opciones):
        if opciones["base"] not in [b.alias for b in respaldo.bases()]:
            raise CommandError("No hay base clínica configurada (DATABASE_RCE_URL).")
        if opciones["comparar"]:
            return self._comparar(opciones["comparar"], respaldo.huella(opciones["base"]))
        self.stdout.write(respaldo.huella_json(respaldo.huella(opciones["base"])), ending="")

    def _comparar(self, archivo, ahora):
        try:
            guardada = json.loads(Path(archivo).read_text(encoding="utf-8"))
            diferencias, avisos = respaldo.comparar(guardada, ahora)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise CommandError(f"No se pudo leer {archivo} como una .huella.json.") from None
        for aviso in avisos:
            self.stdout.write(aviso)
        if diferencias:
            raise CommandError("HUELLA DISTINTA en: " + "; ".join(diferencias))
        self.stdout.write("HUELLA IGUAL")
