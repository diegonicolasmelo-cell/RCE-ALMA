"""Escribe el juego clínico INVENTADO de la comparación de cifras como exportación `rce-exportacion/1`:

    python manage.py rce_cifras_juego <carpeta>

Sale de `servidor/paridad/rce/cifras/datos/siembra.json` (casos en servidor/paridad/rce/LEEME.md, «Cifras mes a mes»)."""
from django.core.management.base import BaseCommand

from rce.cifras import juego


class Command(BaseCommand):
    help = "Exporta el juego inventado de cifras (siembra.json) como rce-exportacion/1."

    def add_arguments(self, parser):
        parser.add_argument("carpeta")

    def handle(self, *args, carpeta, **opciones):
        self.stdout.write(f"Escrita la exportación inventada en {juego.escribir_exportacion(carpeta)}")
