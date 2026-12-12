"""Exporta la planilla REAL del RCE (API de Google Sheets, solo lectura) al formato `rce-exportacion/1`.

    RCE_PLANILLA_ID=… RCE_PLANILLA_CREDENCIAL=~/ruta/cuenta.json python manage.py rce_exportar_planilla <carpeta>

La carpeta debe ser nueva (o vacía), privada y fuera del código desplegado; nace 700 y cada archivo 600. La salida
solo trae nombres de hoja, filas y totales. Después: `rce_ensayo_traslado <carpeta>` y borrar la carpeta. Ver
`rce/traslado/planilla.py` y servidor/LEEME.md."""
import os

from django.core.management.base import BaseCommand, CommandError

from rce.traslado import planilla


class Command(BaseCommand):
    help = "Exporta la planilla real del RCE (Google Sheets, solo lectura) al formato rce-exportacion/1."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("carpeta", help="Carpeta nueva o vacía, privada y fuera del código (p. ej. ~/kaptus-data/tmp/exportacion-AAAA-MM-DD).")

    def handle(self, *args, carpeta, **opciones):
        planilla_id = os.environ.get("RCE_PLANILLA_ID", "").strip()
        credencial = os.environ.get("RCE_PLANILLA_CREDENCIAL", "").strip()
        if not planilla_id:
            raise CommandError("Falta RCE_PLANILLA_ID (el id de la planilla del RCE).")
        if not credencial:
            raise CommandError("Falta RCE_PLANILLA_CREDENCIAL (la ruta del JSON de la cuenta de servicio, permisos 600).")
        if not planilla.id_valido(planilla_id):
            raise CommandError("RCE_PLANILLA_ID no tiene la forma de un id de planilla de Google.")
        try:
            lineas = planilla.exportar(carpeta, planilla_id, credencial)
        except planilla.ErrorDePlanilla as e:
            raise CommandError(str(e)) from None
        except Exception as e:
            # Cualquier otra excepción podría traer un valor de celda en su mensaje o en el traceback: sale solo el
            # nombre de su clase (la carpeta ya la borró `exportar`).
            nombre = type(e).__name__
            del e
            raise CommandError(f"La exportación falló por un error inesperado ({nombre}); no se muestra su "
                               "mensaje porque podría traer datos. Lo escrito se borró.") from None
        self.stdout.write("\n".join(lineas))
        self.stdout.write("Exportación escrita. Siguiente paso: rce_ensayo_traslado <carpeta>; después, borrar la carpeta.")
