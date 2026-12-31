"""Servidor de ensayo de la puerta del celular de kinesiología (`/movil/exec`), para la e2e de la app Kaptus.

    DEBUG=1 python manage.py movil_ensayo        (escucha en HOST=127.0.0.1, PUERTO=8792)

Dos bases SQLite temporales nuevas (la de siempre y la clínica `rce`), migradas y sembradas: llave de la app
«ensayo-movil», dotación inventada (kine.uno@ensayo.test con PIN 1234; kine.dos@ensayo.test sin PIN) y orígenes "*".
`MOVIL_EXIGIR_SESION` y `MOVIL_SIN_LLAVE` se toman del entorno, como en producción. Con MOVIL_SIN_LLAVE=1 (exige una
MOVIL_PIMIENTA cualquiera en el entorno) kine.uno entra con «clave-ensayo-1» y kine.dos trae un PIN temporal de
coordinación, que se imprime al arrancar. Con MOVIL_CODIGO_CORREO=1 (y MOVIL_SMTP_* inventadas) los códigos por correo
NO salen: la tanda del cron corre cada segundo y el código se imprime aquí en vez de enviarse. Con MOVIL_HUELLA=1 y
MOVIL_HUELLA_ORIGEN=http://localhost:<puerto de la app> se prueba la huella (WebAuthn no acepta 127.0.0.1). Solo datos ficticios; se apaga limpio con SIGTERM o
SIGINT y borra sus bases. SIGUSR1 adelanta su reloj 13 horas: vence el turno de verdad. Con MOVIL_ENSAYO_TENS=1 suma dos
TENS (tens.uno y tens.dos, el mismo PIN), dos camas ocupadas con pacientes inventados y el censo de TENS desde
CAMAS_ESTADO; ahí SIGUSR1 cierra todas las sesiones y SIGUSR2 apaga o enciende KAPTUS_NOMBRES_CELULAR. Se niega sin DEBUG: no es para un servidor de verdad.
"""
import hashlib
import os
import shutil
import signal
import tempfile
import threading
import time
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

LLAVE_ENSAYO = "ensayo-movil"
PIN_ENSAYO = "1234"
CLAVE_ENSAYO = "clave-ensayo-1"   # con MOVIL_SIN_LLAVE la clave lleva 8 caracteres
DOTACION_ENSAYO = (
    {"correo": "kine.uno@ensayo.test", "nombre": "Kine Uno Ensayo", "turno": "T1", "rol": "KINE_CLINICO"},
    {"correo": "kine.dos@ensayo.test", "nombre": "Kine Dos Ensayo", "turno": "T2", "rol": "KINE_CLINICO"},
)

DOTACION_TENS = (
    {"correo": "tens.uno@ensayo.test", "nombre": "Tens Uno Ensayo", "turno": "", "rol": "TENS"},
    {"correo": "tens.dos@ensayo.test", "nombre": "Tens Dos Ensayo", "turno": "", "rol": "TENS"},
)
CAMAS_TENS = (
    {"ID_CAMA": "1", "PATIENT_ID": "pid-inventado-0001", "NOMBRE": "Paciente Inventado Uno", "SEXO": "M", "EDAD": 61},
    {"ID_CAMA": "2", "PATIENT_ID": "pid-inventado-0002", "NOMBRE": "Paciente Inventada Dos", "SEXO": "F", "EDAD": 47},
)
PEDIDOS_TENS = {"sesiones": threading.Event(), "nombres": threading.Event()}   # los atiende `_minuto_tens`


class _Silencioso(WSGIRequestHandler):
    def log_message(self, *args):  # sin una línea por petición
        pass


class _Servidor(WSGIServer):
    allow_reuse_address = True


def _apagar(numero, marco):
    raise SystemExit(0)


def _adelantar(numero, marco):
    """El reloj del servidor pasa al turno siguiente: las sesiones abiertas vencen como a las 09:00 o a las 21:00."""
    from datetime import timedelta

    from tens import reloj
    from tens.formato import iso
    reloj.fijar(iso(reloj.ahora() + timedelta(hours=13)))


class Command(BaseCommand):
    help = "Levanta /movil/exec de ensayo (bases temporales, datos ficticios) para la e2e de la app Kaptus."
    requires_system_checks = []

    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError("movil_ensayo solo corre con DEBUG=1 (datos inventados, bases temporales).")
        host = os.environ.get("HOST") or "127.0.0.1"
        puerto = int(os.environ.get("PUERTO") or 8792)
        carpeta = tempfile.mkdtemp(prefix="movil-ensayo-")
        servidor = None
        con_tens = os.environ.get("MOVIL_ENSAYO_TENS") == "1"
        signal.signal(signal.SIGTERM, _apagar)
        if hasattr(signal, "SIGUSR1"):   # Windows no la tiene
            signal.signal(signal.SIGUSR1, _adelantar)
            if con_tens:
                signal.signal(signal.SIGUSR1, lambda n, m: PEDIDOS_TENS["sesiones"].set())
                signal.signal(signal.SIGUSR2, lambda n, m: PEDIDOS_TENS["nombres"].set())
        try:
            self._configurar(carpeta)
            call_command("migrate", verbosity=0, interactive=False)
            call_command("migrate", database="rce", verbosity=0, interactive=False)
            from movil import codigo, ingreso
            temporal = self._sembrar()
            if con_tens:
                self._sembrar_tens()
            connections.close_all()

            from django.core.wsgi import get_wsgi_application

            servidor = make_server(host, puerto, get_wsgi_application(), server_class=_Servidor,
                                   handler_class=_Silencioso)
            if codigo.activo():
                threading.Thread(target=self._cartero, daemon=True).start()
            if con_tens:
                threading.Thread(target=self._minuto_tens, daemon=True).start()
            exigida = "exigida" if ingreso.sesion_exigida() else "no exigida"
            self.stdout.write(f"[movil-ensayo] http://{host}:{puerto}/movil/exec  llave «{LLAVE_ENSAYO}» · "
                              f"kine.uno@ensayo.test PIN {CLAVE_ENSAYO if settings.MOVIL_SIN_LLAVE else PIN_ENSAYO} · sesión {exigida}")
            if temporal:
                self.stdout.write(f"[movil-ensayo] PIN temporal de kine.dos@ensayo.test: {temporal}")
            self.stdout.flush()
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if servidor is not None:
                servidor.server_close()
            connections.close_all()
            shutil.rmtree(carpeta, ignore_errors=True)

    def _cartero(self) -> None:
        """Hace de cron y de casilla: nunca abre una conexión de correo."""
        from movil import codigo, correo
        from tens import reloj
        salida = self.stdout

        class Simulada:
            def enviar(self, para, clave):
                salida.write(f"[movil-ensayo] correo simulado para {para}: código {clave}")
                salida.flush()

            def cerrar(self):
                pass

        correo.Conexion = Simulada
        while True:
            try:
                codigo.despachar(reloj.ahora())
            except Exception as e:  # noqa: BLE001 — la base temporal ocupada: al segundo siguiente
                salida.write(f"[movil-ensayo] cartero: {type(e).__name__}")
            time.sleep(1)

    def _sembrar_tens(self) -> None:
        from datetime import timedelta

        from movil import ingreso
        from rce.logica import repo
        from tens import reloj
        from tens.formato import iso
        from tens.models import Ajuste
        from tens.servicio import censo
        ahora = reloj.ahora()
        for fila in DOTACION_TENS:
            repo.insertar("MOVIL_USUARIOS", dict(fila))
            if not ingreso.definir_pin({"correo": fila["correo"], "pinActual": "", "pinNuevo": PIN_ENSAYO}, ahora).get("ok"):
                raise CommandError("No se pudo sembrar el PIN de ensayo de TENS.")
        for clave in ("KAPTUS_ENLACE_ACTIVO", "KAPTUS_NOMBRES_CELULAR"):
            repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": "TRUE"})
        for fila in CAMAS_TENS:
            repo.insertar("CAMAS_ESTADO", {**fila, "OCUPADA": True, "TS_INGRESO": iso(ahora - timedelta(days=2))})
        Ajuste.objects.create(clave="origenCenso", valor="RCE")
        if not censo.refrescar_desde_origen(ahora).get("ok"):
            raise CommandError("No se pudo sembrar el censo de TENS.")

    def _minuto_tens(self) -> None:
        """Hace de cron del censo (cada segundo) y atiende las señales fuera del hilo que responde."""
        from movil.models import Sesion
        from rce.logica import repo
        from tens import reloj
        from tens.servicio import censo
        nombres = True
        while True:
            try:
                censo.refrescar_desde_origen(reloj.ahora())
                if PEDIDOS_TENS["sesiones"].is_set():
                    Sesion.objects.all().delete()
                    PEDIDOS_TENS["sesiones"].clear()
                if PEDIDOS_TENS["nombres"].is_set():
                    repo.actualizar("CONFIG", "CLAVE", "KAPTUS_NOMBRES_CELULAR", {"VALOR": "FALSE" if nombres else "TRUE"})
                    nombres = not nombres
                    PEDIDOS_TENS["nombres"].clear()
            except Exception as e:  # noqa: BLE001 — la base temporal ocupada: al segundo siguiente
                self.stdout.write(f"[movil-ensayo] minuto de TENS: {type(e).__name__}")
            time.sleep(1)

    def _configurar(self, carpeta: str) -> None:
        """Ajustes de ensayo en tiempo de ejecución; las bases pasan a las temporales antes de abrir conexión."""
        settings.KAPTUS_ORIGENES = ["*"]
        settings.MOVIL_LLAVE_HASH = hashlib.sha256(LLAVE_ENSAYO.encode()).hexdigest()
        settings.MOVIL_LLAVE_ESTACION_HASH = hashlib.sha256(b"ensayo-movil-estacion").hexdigest()
        settings.MOVIL_PIMIENTA = "pimienta-de-ensayo-movil"
        settings.MOVIL_PRIMER_PIN = "temporal" if settings.MOVIL_SIN_LLAVE else "libre"
        connections.close_all()
        for alias, nombre in (("default", "ensayo.sqlite3"), ("rce", "ensayo_rce.sqlite3")):
            base = connections.settings.get(alias)
            if base is None:  # sin el alias `rce` (DEBUG sin DATABASE_RCE_URL siempre lo trae; por si acaso)
                base = connections.settings["default"].copy()
                connections.settings[alias] = base
                settings.DATABASES[alias] = base
            if base["ENGINE"] != "django.db.backends.sqlite3":
                raise CommandError("movil_ensayo usa solo SQLite.")
            base["NAME"] = os.path.join(carpeta, nombre)
            base.setdefault("OPTIONS", {})["transaction_mode"] = "IMMEDIATE"
            connections[alias].settings_dict["NAME"] = base["NAME"]

    def _sembrar(self) -> "str | None":
        """Dotación y PIN de kine.uno. Con MOVIL_SIN_LLAVE devuelve el PIN temporal de kine.dos."""
        from movil import ingreso
        from rce.logica import repo
        from tens import reloj

        for fila in DOTACION_ENSAYO:
            repo.insertar("MOVIL_USUARIOS", dict(fila))
        if settings.MOVIL_PC_RESPALDO:   # kine.uno lo puede dar, y hay un egresado reciente con su RUT inventado
            repo.actualizar("MOVIL_USUARIOS", "correo", DOTACION_ENSAYO[0]["correo"], {"admin": "SI"})
            repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "archivo-ensayo", "PATIENT_ID": "pid-egresado-ensayo",
                                                "NOMBRE": "Paciente Inventada", "RUT": "12.345.678-5",
                                                "FECHA_EGRESO": reloj.ahora().date().isoformat()})
        uno, dos = (f["correo"] for f in DOTACION_ENSAYO)
        sin_llave = settings.MOVIL_SIN_LLAVE
        r = ingreso.definir_pin({"correo": uno,
                                 "pinActual": ingreso.emitir_pin_temporal(uno, reloj.ahora()) if sin_llave else "",
                                 "pinNuevo": CLAVE_ENSAYO if sin_llave else PIN_ENSAYO}, reloj.ahora())
        if not r.get("ok"):
            raise CommandError("No se pudo sembrar el PIN de ensayo.")
        return ingreso.emitir_pin_temporal(dos, reloj.ahora()) if sin_llave else None
