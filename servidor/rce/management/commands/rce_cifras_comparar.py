"""Compara la salida de cifras de Google (`scripts/rce-cifras.cjs`) con la de Django (`manage.py rce_cifras`):

    python manage.py rce_cifras_comparar google.json django.json [--diferencias paridad/rce/cifras/diferencias.json]

Imprime una tabla mes · bloque · casilla/indicador · Google · Django · (deliberada: motivo | SIN CLASIFICAR) y sale con
error si queda alguna SIN CLASIFICAR. Solo totales: las salidas de cifras no traen nombres, RUT ni códigos."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from rce.cifras import DIFERENCIAS, comparar, salida


def _leer(ruta: str) -> dict:
    doc = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if doc.get("formato") != salida.FORMATO:
        raise CommandError(f"{Path(ruta).name} no es una salida {salida.FORMATO}.")
    salida.afirmar_solo_cifras(doc["meses"], salida.reglas())
    return doc


class Command(BaseCommand):
    help = "Compara dos salidas de cifras (Google y Django) casilla a casilla."

    def add_arguments(self, parser):
        parser.add_argument("google")
        parser.add_argument("django")
        parser.add_argument("--diferencias", default=str(DIFERENCIAS))

    def handle(self, *args, google, django, diferencias, **opciones):
        lineas, sin, _ = comparar.informe(_leer(google), _leer(django), comparar.leer_declaradas(diferencias))
        self.stdout.write("\n".join(lineas))
        if sin:
            raise CommandError(f"{sin} diferencia(s) SIN CLASIFICAR.")
