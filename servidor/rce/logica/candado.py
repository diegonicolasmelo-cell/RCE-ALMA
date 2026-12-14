"""Candados con nombre sobre la base clínica: reemplazan a `LockService.getScriptLock().tryLock(ms)`.

`with bajo_candado("movil", 30):` abre una transacción en el alias `rce` y toma la fila `Candado(nombre)` con
SELECT … FOR UPDATE: lo que corre adentro queda serializado con todo otro bloque del mismo nombre y se confirma
o se deshace entero. Si el candado no llega a tiempo lanza `Ocupado` (la puerta responde OCUPADO_REINTENTAR).

- MariaDB: espera a lo más `espera_s` segundos (innodb_lock_wait_timeout de la sesión, que se restaura apenas se
  obtiene la fila); error 1205/1213 → `Ocupado`.
- SQLite: ignora FOR UPDATE, pero la base está en modo IMMEDIATE (settings): la transacción toma el candado de
  escritura de toda la base al empezar y espera el `timeout` de la conexión (10 s), no `espera_s`.
Dentro de una escritura indivisible (`rce.logica.indivisible`) que ya tiene ese candado no se vuelve a pedir: sigue
tomado hasta que ella confirme.
Misma idea que `tens.servicio.acceso.bajo_candado`, para otro alias y con nombre."""
from contextlib import contextmanager

from django.db import OperationalError, connections, transaction

from rce.enrutador import ALIAS
from rce.models import Candado
from tens.servicio.acceso import base_ocupada

from . import indivisible


class Ocupado(Exception):
    """No se obtuvo el candado a tiempo."""


def _tomar(nombre: str, espera_s: int, alias: str = ALIAS) -> None:
    conexion = connections[alias]
    if conexion.vendor != "mysql":
        Candado.objects.using(alias).select_for_update().get_or_create(nombre=nombre)
        return
    with conexion.cursor() as c:
        c.execute("SELECT @@SESSION.innodb_lock_wait_timeout")
        anterior = c.fetchone()[0]
        c.execute("SET SESSION innodb_lock_wait_timeout = %s", [max(1, int(espera_s))])
    try:
        Candado.objects.using(alias).select_for_update().get_or_create(nombre=nombre)
    finally:
        with conexion.cursor() as c:
            c.execute("SET SESSION innodb_lock_wait_timeout = %s", [anterior])


def tomar(nombre: str, espera_s: int) -> None:
    """Toma el candado en la transacción abierta, una sola vez por escritura indivisible."""
    if indivisible.tiene_candado(nombre):
        return
    _tomar(nombre, espera_s)
    indivisible.anotar_candado(nombre)


def tomar_en(alias: str, nombre: str, espera_s: int) -> None:
    """El mismo candado en otra base clínica (la de un ensayo), en la transacción abierta en ella."""
    try:
        _tomar(nombre, espera_s, alias)
    except OperationalError as e:
        if base_ocupada(e):
            raise Ocupado(nombre) from e
        raise


@contextmanager
def bajo_candado(nombre: str, espera_s: int = 30):
    try:
        with transaction.atomic(using=ALIAS):
            tomar(nombre, espera_s)
            yield
    except OperationalError as e:
        if base_ocupada(e):
            raise Ocupado(nombre) from e
        raise
