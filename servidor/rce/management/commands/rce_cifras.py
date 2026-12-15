"""Lado Django de la comparación de cifras (REM 28, indicadores y estadísticas mes a mes):

    python manage.py rce_cifras <carpeta rce-exportacion/1> --desde 2026-10 --hasta 2027-01 \
        [--fuente PARALELO|CELULAR|EVOLUCION] --salida archivo.json

Carga la exportación en una base SQLite NUEVA en una carpeta temporal que crea el propio comando, usada como alias
`rce` solo dentro de este proceso (las funciones de lógica leen siempre el alias `rce`), con llaves de cifrado de un
solo uso; calcula (`rce.cifras.calculo`) y BORRA la carpeta al terminar, también si falla.

Guardia: antes de crear tablas comprueba que el alias `rce` es SQLite, que su archivo está dentro de la carpeta
temporal recién creada y que no existía; si no, aborta sin tocar nada. Además, mientras corre, cualquier consulta a
otra base (la de TENS o la clínica configurada en el .env) se corta con error: este comando no lee ni escribe en las
bases del servidor. En el servidor el .env define DATABASE_RCE_URL (MariaDB de producción): el comando NO la usa,
reemplaza el alias en memoria antes de abrir ninguna conexión (ver «Cifras mes a mes» en servidor/paridad/rce/LEEME.md).

La salida trae solo números (`rce.cifras.salida`). Con datos reales va fuera del repositorio y se borra al terminar."""
import secrets
import shutil
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.test.utils import override_settings

from rce.cifras import FUENTES, calculo, salida
from rce.enrutador import ALIAS
from rce.traslado import carga
from rce.traslado.lector import Exportacion


class Guardia(CommandError):
    """La base `rce` de esta corrida no es la temporal nueva: no se toca nada."""


def _soltar(alias: str) -> None:
    if alias in connections.settings:
        try:
            connections[alias].close()
        except Exception:  # noqa: BLE001 — una conexión que nunca se abrió
            pass
        try:
            del connections[alias]
        except AttributeError:
            pass


@contextmanager
def base_temporal(archivo: Path):
    """El alias `rce` apunta, solo en este proceso y mientras dure el bloque, a un SQLite nuevo en `archivo`."""
    from kaptus.settings import _base_de_datos

    anterior = connections.settings.get(ALIAS)
    _soltar(ALIAS)
    bases = dict(connections.settings)
    bases[ALIAS] = _base_de_datos("sqlite:///" + str(archivo))
    connections.settings = connections.configure_settings(bases)
    try:
        yield
    finally:
        _soltar(ALIAS)
        bases = dict(connections.settings)
        if anterior is None:
            bases.pop(ALIAS, None)
        else:
            bases[ALIAS] = anterior
        connections.settings = connections.configure_settings(bases)


def guardia(archivo: Path, carpeta: Path) -> None:
    """Aborta si el alias `rce` no es el SQLite nuevo de la carpeta temporal de esta corrida."""
    conexion = connections[ALIAS]
    ajustes = conexion.settings_dict
    if conexion.vendor != "sqlite" or not str(ajustes.get("ENGINE", "")).endswith("sqlite3"):
        raise Guardia("La base «rce» de esta corrida no es SQLite: no se toca nada.")
    nombre = Path(str(ajustes.get("NAME", ""))).resolve()
    if nombre != archivo.resolve() or nombre.parent != carpeta.resolve():
        raise Guardia("La base «rce» de esta corrida no es el archivo temporal nuevo: no se toca nada.")
    if archivo.exists():
        raise Guardia("El archivo temporal ya existía: no se toca nada.")


def _sin_otras_bases():
    def cortar(execute, sql, params, many, context):
        raise Guardia("rce_cifras no consulta otras bases del servidor (solo la temporal).")
    pila = ExitStack()
    for alias in list(connections.settings):
        if alias != ALIAS:
            pila.enter_context(connections[alias].execute_wrapper(cortar))
    return pila


def _mes(valor: str) -> str:
    import re
    if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", valor or ""):
        raise CommandError("Mes inválido: usa AAAA-MM.")
    return valor


class Command(BaseCommand):
    help = "Cifras de REM 28, indicadores y estadísticas mes a mes sobre una exportación, en una base temporal."

    def add_arguments(self, parser):
        parser.add_argument("carpeta")
        parser.add_argument("--desde", required=True, type=_mes)
        parser.add_argument("--hasta", required=True, type=_mes)
        parser.add_argument("--fuente", choices=FUENTES)
        parser.add_argument("--salida", required=True, dest="archivo_salida")
        parser.add_argument("--ignorar-hoja", action="append", default=[], dest="ignorar",
                            help="Hoja de la exportación que el esquema no conoce y no se carga (como rce_trasladar).")

    def handle(self, *args, carpeta, desde, hasta, fuente, archivo_salida, ignorar, **opciones):
        exportacion = Exportacion(carpeta)
        destino = Path(archivo_salida).resolve()
        temporal = Path(tempfile.mkdtemp(prefix="rce-cifras-"))
        archivo = temporal / "rce.sqlite3"
        llaves = override_settings(RCE_LLAVE_IDENTIDAD=secrets.token_hex(32), RCE_LLAVE_HUELLA_RUT=secrets.token_hex(32))
        try:
            with base_temporal(archivo):
                guardia(archivo, temporal)
                with llaves, _sin_otras_bases():
                    call_command("migrate", database=ALIAS, verbosity=0, interactive=False)
                    carga.trasladar(exportacion, ALIAS, ignorar)
                    meses = calculo.calcular(desde, hasta, fuente)
            doc = salida.documento(calculo.meta(desde, hasta, fuente), meses, salida.reglas())
        finally:
            shutil.rmtree(temporal, ignore_errors=True)
        destino.write_text(salida.texto(doc), encoding="utf-8")
        self.stdout.write(f"Escrito {destino} ({len(meses)} períodos). Base temporal borrada: "
                          f"{'sí' if not temporal.exists() else 'NO'}.")

