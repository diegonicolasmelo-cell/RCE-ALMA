from django.core.management.base import BaseCommand, CommandError

from movil import codigo
from tens import ensayo, reloj


class Command(BaseCommand):
    help = ("Tarea de cada minuto (cron): refresca el censo por el mismo camino que usa el modo de ensayo y envía los "
            "códigos por correo pendientes (MOVIL_CODIGO_CORREO).")

    def handle(self, *args, **opciones):
        try:
            r = ensayo.refrescar()
            if not r.get("ok"):
                raise CommandError(f"No se pudo refrescar el censo ({r.get('error', 'ERROR')}).")
        finally:   # quien espera su código no depende de que el censo ande
            self._enviar_codigos()

    def _enviar_codigos(self):
        """Solo conteos y tipos de error: el texto de una excepción de correo trae la dirección."""
        try:
            r = codigo.despachar(reloj.ahora())
        except Exception as e:  # noqa: BLE001 — no tapa el error del censo
            self.stderr.write(f"Códigos por correo: error ({type(e).__name__}).")
            return
        if r and (r["enviados"] or r["errores"]):
            detalle = f" ({', '.join(sorted(r['errores']))})" if r["errores"] else ""
            self.stdout.write(f"Códigos por correo: {r['enviados']} enviados, {r['fallidos']} sin enviar{detalle}.")
