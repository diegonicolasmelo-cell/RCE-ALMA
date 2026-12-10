"""Identificadores al azar, con un generador inyectable (como `tens/reloj.py` con la hora).

Porta `uid(prefix)` de infra_util.gs (`PREFIJO_<ms>_<5 al azar>`) y `Utilities.getUuid()`. Las pruebas y el
corredor de paridad fijan un generador determinista (`fijar(Secuencia())`); `fijar(None)` vuelve al azar."""
import secrets
import uuid
from datetime import datetime

_BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class Azar:
    """El generador de verdad."""

    def uuid(self) -> str:
        return str(uuid.uuid4())

    def letras(self, n: int) -> str:
        return "".join(secrets.choice(_BASE36) for _ in range(n))


class Secuencia(Azar):
    """Determinista: cada pedido usa el siguiente número de un contador común."""

    def __init__(self):
        self.n = 0

    def _siguiente(self) -> int:
        self.n += 1
        return self.n

    def uuid(self) -> str:
        return f"00000000-0000-4000-8000-{self._siguiente():012d}"

    def letras(self, n: int) -> str:
        return f"{self._siguiente():0{n}d}"[-n:]


_generador = Azar()


def fijar(generador: "Azar | None") -> None:
    global _generador
    _generador = generador if generador is not None else Azar()


def nuevo_uuid() -> str:
    """Utilities.getUuid()."""
    return _generador.uuid()


def nuevo_uid(prefijo: str, ahora: datetime) -> str:
    """uid(prefix) de infra_util.gs: `(prefix || 'ID') + '_' + Date.now() + '_' + 5 letras al azar en mayúsculas`."""
    ms = int(ahora.timestamp() * 1000)
    return f"{prefijo or 'ID'}_{ms}_{_generador.letras(5)}"
