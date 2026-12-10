"""Ensayo de traslado del RCE: el comando único de la etapa 2 de la mudanza.

    python manage.py rce_ensayo_traslado <carpeta de la exportación>
    python manage.py rce_ensayo_traslado --inventados          (genera y usa los datos inventados)

Carga la exportación en una base de ensayo vacía, comprueba, repite la carga, informa las diferencias y borra la
base de ensayo. Sale con error si el resultado no es LIMPIO. Ver `rce/traslado/ensayo.py`."""
import shutil
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from rce import inventados as datos_inventados
from rce.traslado import ensayo


class Command(BaseCommand):
    help = "Ensayo de traslado del RCE: carga, comprueba, informa diferencias y borra la base de ensayo."

    def add_arguments(self, parser):
        parser.add_argument("carpeta", nargs="?", help="Carpeta de la exportación (formato rce-exportacion/1).")
        parser.add_argument("--inventados", action="store_true", help="Usar el juego de datos inventados.")
        parser.add_argument("--ignorar-hoja", action="append", default=[], metavar="HOJA",
                            help="Hoja de la exportación que no se traslada (se puede repetir).")
        parser.add_argument("--muestra", type=int, help="Comparar celda por celda solo N filas por hoja (por defecto, todas).")
        parser.add_argument("--semilla", type=int, default=0, help="Semilla de la muestra.")
        parser.add_argument("--informe", help="Archivo donde guardar el informe (no trae valores de celdas).")

    def handle(self, *args, carpeta, inventados: bool, ignorar_hoja, muestra, semilla, informe, **opciones):
        if bool(carpeta) == bool(inventados):
            raise CommandError("Indica la carpeta de la exportación o --inventados (una de las dos).")
        temporal = None
        try:
            if inventados:
                temporal = Path(tempfile.mkdtemp(prefix="rce-inventados-"))
                carpeta = datos_inventados.escribir(temporal)
            limpio, lineas = ensayo.ensayar(carpeta, ignorar_hoja, muestra, semilla)
        finally:
            if temporal is not None:
                shutil.rmtree(temporal, ignore_errors=True)
        texto = "\n".join(lineas)
        self.stdout.write(texto)
        if informe:
            Path(informe).write_text(texto + "\n", encoding="utf-8")
        if not limpio:
            raise CommandError("El ensayo de traslado NO quedó limpio.")

