"""La marca del corte: «el equipo ya trabaja en Django». Con ella `rce_trasladar` se niega para siempre.

    python manage.py rce_equipo_en_django            (solo mira; código 0 si está puesta, 1 si no)
    python manage.py rce_equipo_en_django --marcar   (la pone; si ya estaba, conserva la fecha)

No hay opción para quitarla: ver el GUION, «Trasladar otra vez cuando ya hay datos de Django»."""
from django.core.management.base import BaseCommand, CommandError
from django.db import Error, connections

from rce.logica import candado
from rce.models import CorridaTraslado, EquipoEnDjango
from rce.traslado import bloqueo
from tens import reloj

from ._base import alias_clinico, error_de_la_base


class Command(BaseCommand):
    help = "Muestra o pone la marca que impide volver a trasladar la planilla sobre la base clínica."

    def add_arguments(self, parser):
        parser.add_argument("--marcar", action="store_true")

    def handle(self, *args, marcar: bool, **opciones):
        alias = alias_clinico()
        que, duda = "no se marcó nada", "no se sabe si la marca quedó puesta: córrelo sin --marcar y mira"
        try:
            if marcar:
                self._marcar(alias)
                que = duda = "la marca SÍ quedó puesta, pero no se pudo mirar el resto"
            self._mirar(alias)
        except Error as error:
            raise CommandError(error_de_la_base(que, error, duda if marcar else "no se pudo mirar")) from None

    def _marcar(self, alias: str):
        # Con el candado de la carga: o el traslado terminó antes, o ve la marca.
        try:
            with candado.bajo_candado("movil", 30):
                if not CorridaTraslado.objects.using(alias).exists():
                    raise CommandError("Esta base no tiene ningún traslado: no se marca. ¿Es la base correcta?")
                EquipoEnDjango.objects.using(alias).get_or_create(pk=1, defaults={"desde": reloj.ahora()})
        except candado.Ocupado:
            raise CommandError("Otra escritura tiene el candado: no se marcó. Repítelo en un momento.") from None

    def _mirar(self, alias: str):
        self.stdout.write(f"Base: {connections[alias].settings_dict['NAME']}")
        marca = EquipoEnDjango.objects.using(alias).first()
        motivos = bloqueo.motivos(alias)
        self.stdout.write("rce_trasladar: " + ("SE NIEGA:" if motivos else "permitido."))
        for m in motivos:
            self.stdout.write(f"- {m}")
        if marca is None:
            raise CommandError("Marca del corte: NO está puesta.")
        self.stdout.write(f"Marca del corte: PUESTA desde el {marca.desde:%Y-%m-%d %H:%M} UTC.")
