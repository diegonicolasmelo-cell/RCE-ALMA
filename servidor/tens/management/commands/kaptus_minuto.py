from django.core.management.base import BaseCommand, CommandError

from tens import ensayo


class Command(BaseCommand):
    help = "Tarea de cada minuto (cron): refresca el censo por el mismo camino que usa el modo de ensayo."

    def handle(self, *args, **opciones):
        r = ensayo.refrescar()
        if not r.get("ok"):
            raise CommandError(f"No se pudo refrescar el censo ({r.get('error', 'ERROR')}).")
