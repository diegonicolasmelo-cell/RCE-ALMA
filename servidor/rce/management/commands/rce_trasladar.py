"""Programa de traslado: carga una exportación de la planilla del RCE en la base clínica (alias `rce`).

    python manage.py rce_trasladar <carpeta de la exportación>

Repetible: la base queda como espejo de la exportación. Antes de usarlo con datos reales corre el ensayo
(`rce_ensayo_traslado`); si el ensayo falla, esto no se corre (regla de Manuel).

Con el espejo encendido (`RCE_ESPEJO`) o con tareas en su cola se niega: Django ya recibe escrituras y cargar la
planilla encima borraría lo que todavía no llegó a ella."""
from django.core.management.base import BaseCommand, CommandError

from rce.espejo import cola
from rce.models import TareaEspejo
from rce.traslado import carga
from rce.traslado.lector import ErrorDeExportacion, Exportacion

from ._base import alias_clinico


class Command(BaseCommand):
    help = "Carga una exportación de la planilla del RCE en la base clínica (repetible)."

    def add_arguments(self, parser):
        parser.add_argument("carpeta")
        parser.add_argument("--ignorar-hoja", action="append", default=[], metavar="HOJA")

    def handle(self, *args, carpeta, ignorar_hoja, **opciones):
        alias = alias_clinico()
        if cola.encendido() or TareaEspejo.objects.using(alias).exists():
            raise CommandError("El espejo hacia la planilla está encendido o tiene tareas en la cola: el traslado "
                               "borraría lo que Django escribió y aún no llegó a la planilla.")
        try:
            resumen = carga.trasladar(Exportacion(carpeta), alias, ignorar_hoja)
        except (ErrorDeExportacion, carga.ErrorDeTraslado) as error:
            raise CommandError(str(error)) from None
        for nombre, hoja in resumen["hojas"].items():
            self.stdout.write(f"{nombre}: {hoja['filas']} filas (creadas {hoja['creadas']}, cambiadas "
                              f"{hoja['cambiadas']}, borradas {hoja['borradas']}, sin cambio {hoja['iguales']})")
        for clave in ("hojas_ignoradas", "hojas_desconocidas", "hojas_faltantes"):
            if resumen[clave]:
                self.stdout.write(f"{clave.replace('_', ' ')}: {', '.join(resumen[clave])}")
        self.stdout.write(f"propiedades: {resumen['propiedades']['trasladadas']} trasladadas, "
                          f"{resumen['propiedades']['no_trasladadas']} no")
        self.stdout.write("Traslado terminado. Corre `rce_comprobar` con la misma carpeta.")
