from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import archivo, limite


class Command(BaseCommand):
    help = "Tarea de cada noche (cron): archiva registros, borra intentos viejos y sesiones vencidas."

    def handle(self, *args, **opciones):
        ahora = reloj.ahora()
        r = archivo.archivar(ahora)
        if not r.get("ok"):
            raise CommandError("No se pudo archivar: la base está ocupada; reintenta en un momento.")
        intentos = limite.limpiar(ahora)
        call_command("clearsessions")
        self.stdout.write(f"Noche: {r['movidos']} archivados, {intentos} intentos borrados, sesiones vencidas limpiadas.")
