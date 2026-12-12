"""Espejo hacia la planilla: copia a Google lo que Django escribió (cola `rce_x_tarea_espejo`). Para el cron de cada
minuto, después del corte.

    python manage.py rce_espejo                      copia lo pendiente (nada si RCE_ESPEJO está apagado)
    python manage.py rce_espejo --ahora              ídem, sin esperar el turno de las filas que fallaron
    python manage.py rce_espejo --estado             cuántas quedan y hace cuánto; no llama a Google
    python manage.py rce_espejo --comprobar          compara toda la base con toda la planilla (solo lectura)
    python manage.py rce_espejo --pisar HOJA FILA    escribe una fila que salió FILA_AJENA, tras decidirlo una persona

Código de salida de `--estado`: 0 = cola vacía; 1 = quedan filas; 2 = espejo apagado (una cola vacía no prueba nada).
La salida solo trae hoja, fila, columna, cuentas y códigos. Ver servidor/LEEME.md, «Espejo hacia la planilla»."""
import os

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from rce import esquema
from rce.espejo import cola, trabajador
from rce.espejo.google import Libro
from rce.traslado.planilla import ErrorDePlanilla

from ._base import alias_clinico

LISTADAS = 50


class Command(BaseCommand):
    help = "Espejo hacia la planilla del RCE: copia las filas pendientes, informa el atraso o compara."

    def add_arguments(self, parser):
        modos = parser.add_mutually_exclusive_group()
        modos.add_argument("--estado", action="store_true", help="Filas pendientes y antigüedad; no llama a Google.")
        modos.add_argument("--comprobar", action="store_true", help="Compara base y planilla (solo lectura).")
        modos.add_argument("--ahora", action="store_true", help="Reintenta también las filas que esperan su turno.")
        modos.add_argument("--pisar", nargs=2, metavar=("HOJA", "FILA"),
                           help="Escribe esa fila aunque la planilla traiga otra cosa en ella.")

    def handle(self, *args, estado, comprobar, ahora, pisar, **opciones):
        alias_clinico()
        try:
            if estado:
                return self._estado()
            if comprobar:
                return self._comprobar()
            return self._copiar(ahora, pisar)
        except (CommandError, ErrorDePlanilla) as error:
            if isinstance(error, CommandError):
                raise
            raise CommandError(str(error)) from None
        except Exception as error:
            # El mensaje de otra excepción podría traer un valor de celda: sale solo el nombre de su clase.
            nombre = type(error).__name__
            del error
            raise CommandError(f"El espejo falló por un error inesperado ({nombre}); no se muestra su mensaje porque "
                               "podría traer datos. Las tareas siguen en la cola.") from None

    def _listar(self, lineas) -> None:
        for linea in lineas[:LISTADAS]:
            self.stdout.write(f"  {linea}")
        if len(lineas) > LISTADAS:
            self.stdout.write(f"  … y {len(lineas) - LISTADAS} más")

    def _estado(self) -> None:
        e = trabajador.estado()
        self.stdout.write(f"Espejo: {'encendido' if cola.encendido() else 'APAGADO'}")
        self.stdout.write(f"Pendientes: {e.filas} fila(s), {e.tareas} tarea(s)")
        if e.mas_vieja is not None:
            self.stdout.write(f"La más antigua espera hace {int((timezone.now() - e.mas_vieja).total_seconds())} s")
        if e.con_error:
            self.stdout.write(f"Con error: {len(e.con_error)} fila(s)")
            self._listar([f"{hoja} fila {fila}: {codigo} ({n} intento(s))" for hoja, fila, codigo, n in e.con_error])
        if e.filas:
            raise CommandError("La cola del espejo NO está vacía.", returncode=1)
        if not cola.encendido():
            raise CommandError("El espejo está apagado: la cola vacía no prueba que la planilla esté al día.",
                               returncode=2)
        self.stdout.write("Cola vacía.")

    def _comprobar(self) -> None:
        cliente, planilla_id, _ = trabajador.abrir(os.environ, lectura=True)
        pendientes = trabajador.estado().filas
        diferencias, filas = trabajador.comparar(cliente, planilla_id)
        if pendientes:
            self.stdout.write(f"Aviso: {pendientes} fila(s) siguen en la cola; saldrán como diferencias.")
        if diferencias:
            self._listar(diferencias)
            raise CommandError(f"{len(diferencias)} diferencia(s) entre la base y la planilla.")
        self.stdout.write(f"Base y planilla iguales: {filas} fila(s), celda por celda (sin las columnas de PIN).")

    def _copiar(self, ahora, pisar) -> None:
        if not cola.encendido():
            if trabajador.estado().filas:
                raise CommandError("El espejo está apagado (RCE_ESPEJO) y quedan filas en la cola.")
            self.stdout.write("Espejo apagado (RCE_ESPEJO): no se hace nada.")
            return
        if pisar is not None:
            pisar = self._fila_a_pisar(pisar)
        cliente, planilla_id, ruta = trabajador.abrir(os.environ)
        try:
            with trabajador.candado(ruta):
                resumen = trabajador.copiar(Libro(cliente, planilla_id), timezone.now(), todas=ahora, pisar=pisar)
        except trabajador.EspejoOcupado:
            self.stdout.write("Otra corrida del espejo está en curso: esta no hace nada.")
            return
        if resumen.copiadas or resumen.errores:   # sin nada que hacer no escribe: corre cada minuto
            self.stdout.write(f"{timezone.now():%Y-%m-%dT%H:%M:%SZ} espejo: {resumen.copiadas} fila(s) al día, "
                              f"{resumen.quedan} en la cola")
        if resumen.errores:
            self._listar([f"{hoja} fila {fila}: {codigo}" for (hoja, fila), codigo in sorted(resumen.errores.items())])
            raise CommandError(f"{len(resumen.errores)} fila(s) con error ({trabajador.por_codigo(resumen.errores)}); "
                               "siguen en la cola.")

    def _fila_a_pisar(self, pisar) -> tuple:
        hoja, numero = pisar
        if hoja not in esquema.hojas() or not numero.isdigit():
            raise CommandError("--pisar lleva una hoja del esquema y un número de fila.")
        if (hoja, int(numero)) not in {(h, f) for h, f, *_ in trabajador.estado().con_error}:
            raise CommandError("Esa fila no está en la cola con error: no hay nada que pisar.")
        return hoja, int(numero)
