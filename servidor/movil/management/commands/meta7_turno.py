"""Lado Django del guion de la meta 7: `node scripts/meta7-guion.cjs django` (o directo, con DEBUG=true).

    DEBUG=true python manage.py meta7_turno            informe por faceta; sale con error si hay fallas
    DEBUG=true python manage.py meta7_turno --json     la lista completa de diferencias, en JSON

Dos bases SQLite temporales nuevas (la de siempre y la clínica `rce`), migradas; siembra el turno inventado de
`servidor/paridad/meta7/escenarios/turno.json`, lo repite contra /movil/exec y /rce/api y lo compara con lo que grabó el
Apps Script de Diego (`movil/pruebas/meta7.py`). Se niega sin DEBUG: no es para un servidor de verdad. Borra sus bases."""
import json
import shutil
import tempfile

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from .movil_ensayo import Command as MovilEnsayo


class Command(BaseCommand):
    help = "Meta 7: el turno inventado contra Django, comparado con la grabación del Apps Script de Diego."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", help="Imprime la lista de diferencias en JSON.")

    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError("meta7_turno solo corre con DEBUG=true (datos inventados, bases temporales).")
        from django.test import Client
        from django.test.utils import setup_test_environment

        from movil.pruebas import meta7

        carpeta = tempfile.mkdtemp(prefix="meta7-")
        try:
            MovilEnsayo()._configurar(carpeta)
            call_command("migrate", verbosity=0, interactive=False)
            call_command("migrate", database="rce", verbosity=0, interactive=False)
            setup_test_environment()
            esc, grab, obtenidas, final = meta7.correr(Client(), settings)
            lista = meta7.comparar(esc, grab, obtenidas, final)
        finally:
            connections.close_all()
            shutil.rmtree(carpeta, ignore_errors=True)
        if opciones["json"]:
            self.stdout.write(json.dumps(lista, ensure_ascii=False, indent=1))
        else:
            self.stdout.write(f"(b) Django contra el Apps Script de Diego (RCE-KINE {grab['oraculo']['commit'][:10]}), "
                              f"{len(esc['pasos'])} pasos:")
            for linea in meta7.informe(lista, esc):
                self.stdout.write("    " + linea)
        if meta7.fallas(lista):
            raise CommandError(f"Meta 7: {len(meta7.fallas(lista))} diferencias no declaradas.")
