from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from movil import codigo
from tens import reloj
from tens.servicio import archivo, limite


class Command(BaseCommand):
    help = "Tarea de cada noche (cron): archiva registros, borra intentos viejos y sesiones vencidas."

    def handle(self, *args, **opciones):
        ahora = reloj.ahora()
        self._codigos_por_correo(ahora)
        r = archivo.archivar(ahora)
        if not r.get("ok"):
            raise CommandError("No se pudo archivar: la base está ocupada; reintenta en un momento.")
        intentos = limite.limpiar(ahora)
        call_command("clearsessions")
        self.stdout.write(f"Noche: {r['movidos']} archivados, {intentos} intentos borrados, sesiones vencidas limpiadas.")

    def _codigos_por_correo(self, ahora):
        """Purga los pedidos de más de 24 h y, si hubo códigos que no salieron, avisa por stderr (llega al correo del
        cron). Un error aquí no frena el resto de la noche."""
        try:
            codigo.purgar(ahora)
            fallidos = codigo.fallidos(ahora)
        except Exception as e:  # noqa: BLE001
            self.stderr.write(f"Códigos por correo: no se pudo revisar ({type(e).__name__}).")
            return
        if fallidos:
            self.stderr.write(f"Códigos por correo: {fallidos} código(s) sin enviar en las últimas 24 horas. "
                              "Revisar la casilla (MOVIL_SMTP_*) y ~/kaptus-data/cron.log.")
