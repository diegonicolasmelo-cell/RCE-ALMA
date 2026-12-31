"""Servidor de ensayo de Kaptus TENS en Django: el par de scripts/tens-servidor-ensayo.cjs.

    python manage.py tens_ensayo        (escucha en HOST=127.0.0.1, PUERTO=8791)
    RELOJ_INICIAL=<ISO con zona>        arranca con esa hora (censo inicial y siembra), como el servidor de Node

Base SQLite temporal nueva (se borra al salir), migrada y sembrada como preparar(): llave «ensayo»,
tens1@ensayo.cl, tens2@ensayo.cl y tens3@ensayo.cl activadas con PIN 1234, seis camas pid-01…pid-06. Modo de ensayo encendido
(rutas /_ensayo/*) y orígenes "*". Solo datos ficticios; se apaga limpio con SIGTERM o SIGINT."""
import hashlib
import os
import shutil
import signal
import tempfile
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

LLAVE_ENSAYO = "ensayo"
PIMIENTA_ENSAYO = "pimienta-de-ensayo"


class _Silencioso(WSGIRequestHandler):
    def log_message(self, *args):  # sin una línea por petición
        pass


class _Servidor(WSGIServer):
    allow_reuse_address = True


def _apagar(numero, marco):
    raise SystemExit(0)


class Command(BaseCommand):
    help = "Levanta el servidor de ensayo (base temporal, datos ficticios, rutas /_ensayo/*)."
    requires_system_checks = []

    def handle(self, *args, **opciones):
        host = os.environ.get("HOST") or "127.0.0.1"
        puerto = int(os.environ.get("PUERTO") or 8791)
        carpeta = tempfile.mkdtemp(prefix="kaptus-ensayo-")
        servidor = None
        signal.signal(signal.SIGTERM, _apagar)
        try:
            self._configurar(os.path.join(carpeta, "ensayo.sqlite3"))
            call_command("migrate", verbosity=0, interactive=False)
            from tens import ensayo, reloj

            if not reloj.fijar(os.environ.get("RELOJ_INICIAL") or None):
                raise CommandError("RELOJ_INICIAL no es una fecha con zona.")
            ensayo.reiniciar()
            ensayo.sembrar()
            connections.close_all()

            from django.core.wsgi import get_wsgi_application

            servidor = make_server(host, puerto, get_wsgi_application(), server_class=_Servidor,
                                   handler_class=_Silencioso)
            self.stdout.write(f"[tens-ensayo-django] http://{host}:{puerto}  llave «ensayo» · tens1@ensayo.cl / "
                              "tens2@ensayo.cl / tens3@ensayo.cl, PIN 1234 · 6 camas")
            self.stdout.flush()
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if servidor is not None:
                servidor.server_close()
            connections.close_all()
            shutil.rmtree(carpeta, ignore_errors=True)

    def _configurar(self, nombre_base: str) -> None:
        """Ajustes de ensayo en tiempo de ejecución; la base pasa a la temporal antes de abrir conexión alguna."""
        settings.KAPTUS_ENSAYO = True
        settings.KAPTUS_ORIGENES = ["*"]
        settings.KAPTUS_LLAVE_HASH = hashlib.sha256(LLAVE_ENSAYO.encode()).hexdigest()
        settings.KAPTUS_PIMIENTA = PIMIENTA_ENSAYO
        connections.close_all()
        base = connections.settings["default"]
        if base["ENGINE"] != "django.db.backends.sqlite3":
            raise RuntimeError("El servidor de ensayo usa solo SQLite.")
        base["NAME"] = nombre_base
        base.setdefault("OPTIONS", {})["transaction_mode"] = "IMMEDIATE"
        connections["default"].settings_dict["NAME"] = nombre_base
