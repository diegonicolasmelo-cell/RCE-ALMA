"""Reloj del servidor: UTC truncado a milisegundos (como un Date de JS) más un desfase de ensayo.

`fijar(iso)` hace lo mismo que POST /_ensayo/reloj del servidor de ensayo: guarda la diferencia con el reloj real,
así la hora fijada sigue corriendo. `fijar(None)` vuelve al reloj real; un texto que no es fecha se ignora."""
from datetime import datetime, timedelta, timezone

from tens.formato import leer_iso

_desfase = timedelta(0)


def _real() -> datetime:
    return datetime.now(timezone.utc)


def ahora() -> datetime:
    t = _real() + _desfase
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


def fijar(iso: "str | None") -> bool:
    """Fija la hora de ensayo. Devuelve False (sin cambiar nada) si `iso` no es una fecha con zona."""
    global _desfase
    if iso is None:
        _desfase = timedelta(0)
        return True
    t = leer_iso(iso)
    if t is None:
        return False
    _desfase = t - _real()
    return True
