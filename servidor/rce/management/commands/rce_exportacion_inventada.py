"""Escribe una exportación con datos INVENTADOS (ningún dato real) para probar el traslado.

    python manage.py rce_exportacion_inventada <carpeta> [--semilla N]"""
from django.core.management.base import BaseCommand

from rce import inventados


class Command(BaseCommand):
    help = "Escribe una exportación de la planilla del RCE con datos inventados."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("carpeta")
        parser.add_argument("--semilla", type=int, default=inventados.SEMILLA)

    def handle(self, *args, carpeta, semilla, **opciones):
        destino = inventados.escribir(carpeta, semilla)
        self.stdout.write(f"Exportación inventada escrita en {destino} (semilla {semilla}).")
