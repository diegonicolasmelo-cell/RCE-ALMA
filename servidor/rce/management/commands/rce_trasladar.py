"""Programa de traslado: carga una exportación de la planilla del RCE en la base clínica (alias `rce`).

    python manage.py rce_trasladar <carpeta de la exportación>

Repetible: la base queda como espejo de la exportación. Antes de usarlo con datos reales corre el ensayo
(`rce_ensayo_traslado`); si el ensayo falla, esto no se corre (regla de Manuel).

Se niega si el equipo ya trabaja en Django: con la marca del corte, con el espejo encendido o con cola, o si algo cambió en
la base después del último traslado (`rce/traslado/bloqueo.py`). Cargar la planilla encima lo borraría."""
from django.core.management.base import BaseCommand, CommandError
from django.db import Error

from rce.traslado import carga
from rce.traslado.lector import ErrorDeExportacion, Exportacion

from ._base import alias_clinico, error_de_la_base


class Command(BaseCommand):
    help = "Carga una exportación de la planilla del RCE en la base clínica (repetible)."

    def add_arguments(self, parser):
        parser.add_argument("carpeta")
        parser.add_argument("--ignorar-hoja", action="append", default=[], metavar="HOJA")

    def handle(self, *args, carpeta, ignorar_hoja, **opciones):
        alias = alias_clinico()
        try:
            resumen = carga.trasladar(Exportacion(carpeta), alias, ignorar_hoja)
        except Error as error:
            raise CommandError(error_de_la_base(
                "no se trasladó nada", error, "no se sabe si el traslado alcanzó a quedar (entero o nada): corre rce_comprobar")) from None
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
