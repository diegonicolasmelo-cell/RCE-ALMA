"""Bitácora de repuesto (`rce/logica/repuesto.py`): mirar si tiene líneas y devolverlas a la bitácora.

    python manage.py rce_bitacora_repuesto            (solo mira: cuántas hay por bitácora y desde cuándo)
    python manage.py rce_bitacora_repuesto --traspasar

El traspaso ya corre solo cada minuto (`kaptus_minuto`); a mano sirve para ver por qué no avanza. Repetirlo no duplica. Sin
datos: solo conteos, horas y tipos de error. Sale con código 1 si quedan líneas."""
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Min

from rce.logica import candado, repuesto
from rce.models import BitacoraRepuesto
from tens import reloj
from tens.formato import iso

from ._base import alias_clinico


class Command(BaseCommand):
    help = "Muestra lo que hay en la bitácora de repuesto y, con --traspasar, lo devuelve a la bitácora."

    def add_arguments(self, parser):
        parser.add_argument("--traspasar", action="store_true")

    def handle(self, *args, traspasar: bool, **opciones):
        tabla = BitacoraRepuesto.objects.using(alias_clinico())
        if traspasar:
            try:
                self.stdout.write(repuesto.frase(repuesto.traspasar(reloj.ahora())))
            except candado.Ocupado:
                raise CommandError("Otra escritura tiene el candado: repítelo en un momento.") from None
        grupos = list(tabla.order_by().values("destino").annotate(n=Count("pk"), desde=Min("creado")).order_by("destino"))
        for g in grupos:
            self.stdout.write(f"{g['destino']}: {g['n']} línea(s) en el repuesto, la primera de {iso(g['desde'])}")
        if grupos:
            raise CommandError("Quedan líneas en el repuesto.")
        self.stdout.write("Repuesto vacío: todo está en la bitácora.")
