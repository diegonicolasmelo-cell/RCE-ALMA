"""Comprobaciones del traslado: la exportación contra la base clínica (alias `rce`).

    python manage.py rce_comprobar <carpeta de la exportación> [--muestra N --semilla S]

Sale con error si hay una diferencia no declarada. No muestra valores de celdas."""
from django.core.management.base import BaseCommand, CommandError

from rce.traslado import carga, comprobaciones
from rce.traslado.lector import ErrorDeExportacion, Exportacion

from ._base import alias_clinico


class Command(BaseCommand):
    help = "Compara una exportación de la planilla del RCE con la base clínica."

    def add_arguments(self, parser):
        parser.add_argument("carpeta")
        parser.add_argument("--ignorar-hoja", action="append", default=[], metavar="HOJA")
        parser.add_argument("--muestra", type=int)
        parser.add_argument("--semilla", type=int, default=0)

    def handle(self, *args, carpeta, ignorar_hoja, muestra, semilla, **opciones):
        alias = alias_clinico()
        try:
            informe = comprobaciones.comprobar(Exportacion(carpeta), alias, ignorar_hoja, muestra, semilla)
        except (ErrorDeExportacion, carga.ErrorDeTraslado) as error:
            raise CommandError(str(error)) from None
        self.stdout.write("\n".join(informe.lineas()))
        if not informe.limpio:
            raise CommandError("Hay diferencias entre la exportación y la base.")
