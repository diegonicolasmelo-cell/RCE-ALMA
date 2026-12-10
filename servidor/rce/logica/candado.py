"""Candados con nombre sobre la base clínica: reemplazan a `LockService.getScriptLock().tryLock(ms)`.

`with bajo_candado("movil", 30):` abre una transacción en el alias `rce` y toma la fila `Candado(nombre)` con
SELECT … FOR UPDATE: lo que corre adentro queda serializado con todo otro bloque del mismo nombre y se confirma
o se deshace entero. Si el candado no llega a tiempo lanza `Ocupado` (la puerta responde OCUPADO_REINTENTAR).

- MariaDB: espera a lo más `espera_s` segundos (innodb_lock_wait_timeout de la sesión, que se restaura apenas se
  obtiene la fila); error 1205/1213 → `Ocupado`.
- SQLite: ignora FOR UPDATE, pero la base está en modo IMMEDIATE (settings): la transacción toma el candado de
  escritura de toda la base al empezar y espera el `timeout` de la conexión (10 s), no `espera_s`.
Misma idea que `tens.servicio.acceso.bajo_candado`, para otro alias y con nombre."""
from contextlib import contextmanager

from django.db import OperationalError, connections, transaction

from rce.enrutador import ALIAS
from rce.models import Candado
from tens.servicio.acceso import base_ocupada


class Ocupado(Exception):
    """No se obtuvo el candado a tiempo."""


def _tomar(nombre: str, espera_s: int) -> None:
    conexion = connections[ALIAS]
    if conexion.vendor != "mysql":
        Candado.objects.using(ALIAS).select_for_update().get_or_create(nombre=nombre)
        return
    with conexion.cursor() as c:
        c.execute("SELECT @@SESSION.innodb_lock_wait_timeout")
        anterior = c.fetchone()[0]
        c.execute("SET SESSION innodb_lock_wait_timeout = %s", [max(1, int(espera_s))])
    try:
        Candado.objects.using(ALIAS).select_for_update().get_or_create(nombre=nombre)
    finally:
        with conexion.cursor() as c:
            c.execute("SET SESSION innodb_lock_wait_timeout = %s", [anterior])


@contextmanager
def bajo_candado(nombre: str, espera_s: int = 30):
    try:
        with transaction.atomic(using=ALIAS):
            _tomar(nombre, espera_s)
            yield
    except OperationalError as e:
        if base_ocupada(e):
            raise Ocupado(nombre) from e
        raise
