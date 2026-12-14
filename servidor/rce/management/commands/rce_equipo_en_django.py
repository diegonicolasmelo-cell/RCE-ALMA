"""La marca del corte: «el equipo ya trabaja en Django». Con ella `rce_trasladar` se niega para siempre.

    python manage.py rce_equipo_en_django            (solo mira; código 0 si está puesta, 1 si no)
    python manage.py rce_equipo_en_django --marcar   (la pone; si ya estaba, conserva la fecha)

No hay opción para quitarla: ver el GUION, «Trasladar otra vez cuando ya hay datos de Django»."""
from django.core.management.base import BaseCommand, CommandError

from rce.logica import candado
from rce.models import CorridaTraslado, EquipoEnDjango
from rce.traslado import bloqueo
from tens import reloj

from ._base import alias_clinico


class Command(BaseCommand):
    help = "Muestra o pone la marca que impide volver a trasladar la planilla sobre la base clínica."

    def add_arguments(self, parser):
        parser.add_argument("--marcar", action="store_true")

    def handle(self, *args, marcar: bool, **opciones):
        alias = alias_clinico()
        if marcar:
            # Con el candado de la carga: o el traslado terminó antes, o ve la marca.
            try:
                with candado.bajo_candado("movil", 30):
                    if not CorridaTraslado.objects.using(alias).exists():
                        raise CommandError("Esta base no tiene ningún traslado: no se marca. ¿Es la base correcta?")
                    EquipoEnDjango.objects.using(alias).get_or_create(pk=1, defaults={"desde": reloj.ahora()})
            except candado.Ocupado:
                raise CommandError("Otra escritura tiene el candado: no se marcó. Repítelo en un momento.") from None
        marca = EquipoEnDjango.objects.using(alias).first()
        motivo = bloqueo.motivo(alias)
        self.stdout.write(f"rce_trasladar: {'SE NIEGA, ' + motivo if motivo else 'permitido'}.")
        if marca is None:
            raise CommandError("Marca del corte: NO está puesta.")
        self.stdout.write(f"Marca del corte: PUESTA desde el {marca.desde:%Y-%m-%d %H:%M} UTC.")
