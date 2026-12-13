"""Una escritura y su línea de bitácora, juntas o ninguna (decisión de Manuel, 13-dic-2026).

Diferencia deliberada con Diego: su `auditar` nunca rompe la operación, así que un cambio podía quedar guardado sin su
línea. Aquí `todo_o_nada(hacer)` corre la acción, su registro de accesos, su tarea del espejo y su línea en UNA
transacción de la base clínica. Se confirma solo si todo salió bien; si no, no queda nada y quien llama responde error.

- Candado: se toma `movil` (el único de las escrituras) AL EMPEZAR y se suelta al confirmar. Los `bajo_candado("movil")`
  de adentro no lo vuelven a pedir. Con un solo orden (candado → filas → bitácora) dos escrituras no se cruzan.
- Una respuesta `{"ok": False}` deshace lo que la acción hubiera alcanzado a escribir: nunca «Error» con el cambio.
- Errores tragados: mucho código portado sigue después de un error, «como Diego». Si lo que falló fue la bitácora, o si
  MariaDB eligió la transacción como víctima de un interbloqueo (1213: ya la deshizo entera, y lo que siga correría en
  una nueva), la vuelta queda marcada y no se confirma aunque nadie haya dejado subir el error.
- Interbloqueo: se repite la vuelta completa, hasta INTENTOS veces; después, `Ocupado` (reintentable).
- `al_deshacer(fn)` limpia lo que no vive en la base (la foto de una falla) si la vuelta no se confirmó."""
import logging
import random
import threading
import time

from django.db import OperationalError, connections, transaction

from rce.enrutador import ALIAS
from tens.servicio.acceso import base_ocupada

registro_log = logging.getLogger("rce")

CANDADO = "movil"
ESPERA_CANDADO_S = 10
INTENTOS = 3
PAUSA_S = 0.1          # tope de la pausa al azar antes de repetir (por el número de intento)
_INTERBLOQUEO = 1213

_hilo = threading.local()


class BitacoraFallo(Exception):
    """La línea de bitácora o el registro de accesos no se pudo escribir: el cambio que la acompaña no se guarda."""


class _Interbloqueo(Exception):
    pass


class _Rechazo(Exception):
    """Lleva una respuesta `ok: false` hacia afuera de la transacción, para deshacerla."""

    def __init__(self, respuesta):
        super().__init__()
        self.respuesta = respuesta


class _Vuelta:
    def __init__(self):
        self.candados: set = set()
        self.fallo: "Exception | None" = None
        self.limpieza: list = []

    def vigilar(self, execute, sql, params, many, context):
        try:
            return execute(sql, params, many, context)
        except OperationalError as e:
            if e.args and e.args[0] == _INTERBLOQUEO:
                self.fallo = _Interbloqueo()   # manda sobre cualquier otro: la transacción ya no existe
            raise


def _vuelta() -> "_Vuelta | None":
    return getattr(_hilo, "vuelta", None)


def abierta() -> bool:
    """¿Hay una escritura indivisible en curso en este hilo?"""
    return _vuelta() is not None


def tiene_candado(nombre: str) -> bool:
    v = _vuelta()
    return v is not None and nombre in v.candados


def anotar_candado(nombre: str) -> None:
    v = _vuelta()
    if v is not None:
        v.candados.add(nombre)


def marcar_fallo(error: Exception) -> None:
    """La escritura en curso no se puede confirmar, aunque el error se trague más arriba."""
    v = _vuelta()
    if v is not None and v.fallo is None:
        v.fallo = error


def al_deshacer(fn) -> None:
    """`fn()` corre después de deshacer, si la escritura en curso no se confirma. Sin ninguna en curso, no hace nada."""
    v = _vuelta()
    if v is not None:
        v.limpieza.append(fn)


def todo_o_nada(hacer, *, con_candado: bool = True, espera_s: int = ESPERA_CANDADO_S):
    """`hacer()` en una transacción de la base clínica. Dentro de otra ya abierta, es parte de ella
    (con su punto de guardado).

    Lanza `candado.Ocupado` (no se obtuvo el candado, o el interbloqueo no cedió) o `BitacoraFallo`; cualquier otra
    excepción de `hacer` sube tal cual. En todos esos casos no queda nada escrito."""
    from .candado import Ocupado
    if abierta():
        return _dentro(hacer)
    for intento in range(1, INTENTOS + 1):
        try:
            return _una_vuelta(hacer, con_candado, espera_s)
        except _Interbloqueo:
            registro_log.warning("interbloqueo en una escritura (intento %d de %d)", intento, INTENTOS)
            if intento < INTENTOS:
                time.sleep(random.uniform(0, PAUSA_S * intento))
    raise Ocupado(CANDADO)


def _dentro(hacer):
    """Parte de una escritura ya abierta: si lanza o dice que no, lo suyo se deshace y la de afuera decide."""
    try:
        with transaction.atomic(using=ALIAS):
            r = hacer()
            if isinstance(r, dict) and r.get("ok") is False:
                raise _Rechazo(r)
            return r
    except _Rechazo as e:
        return e.respuesta


def _una_vuelta(hacer, con_candado: bool, espera_s: int):
    from . import candado
    vuelta = _hilo.vuelta = _Vuelta()
    confirmada = False
    try:
        with connections[ALIAS].execute_wrapper(vuelta.vigilar), transaction.atomic(using=ALIAS):
            if con_candado:
                candado.tomar(CANDADO, espera_s)
            r = hacer()
            if vuelta.fallo is not None:
                raise vuelta.fallo
            if isinstance(r, dict) and r.get("ok") is False:
                raise _Rechazo(r)
            if transaction.get_rollback(using=ALIAS):
                # Un error de la base quedó tragado: Django desharía en silencio al salir y la respuesta diría ok.
                registro_log.error("escritura marcada para deshacer: no se confirma")
                raise candado.Ocupado(CANDADO)
        confirmada = True
        return r
    except _Rechazo as e:
        return e.respuesta
    except Exception as e:
        if vuelta.fallo is not None and e is not vuelta.fallo:
            raise vuelta.fallo from e
        if isinstance(e, OperationalError) and base_ocupada(e):
            raise candado.Ocupado(CANDADO) from e
        raise
    finally:
        _hilo.vuelta = None
        if not confirmada:
            for fn in vuelta.limpieza:
                fn()
