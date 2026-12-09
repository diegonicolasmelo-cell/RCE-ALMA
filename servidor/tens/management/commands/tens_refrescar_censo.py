from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import censo


class Command(BaseCommand):
    help = "Refresca la copia del censo desde la fuente de ensayo (CensoEnsayo)."

    def handle(self, *args, **opciones):
        r = censo.refrescar(reloj.ahora(), censo.filas_de_ensayo())
        if not r.get("ok"):
            if r.get("error") == "OCUPADO_REINTENTAR":
                raise CommandError("No se pudo refrescar el censo: la base está ocupada; reintenta en un momento.")
            raise CommandError("No se pudo refrescar el censo: la fuente de ensayo tiene un formato inválido.")
        self.stdout.write(f"Censo refrescado: {r['ocupadas']} camas ocupadas.")
