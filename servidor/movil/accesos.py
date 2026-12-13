"""Registro de accesos a datos con nombre o RUT (diseño 6.3) para la puerta del celular.

Cada petición cuya respuesta entrega nombre o RUT de un paciente en claro deja UNA fila en `rce.RegistroAcceso`:
quién (el correo de la sesión si la hay; si no, el `correo` declarado en el cuerpo, o ""), cuándo (`ahora`), desde
dónde (el origen de `tens.vistas.origen_de`, nada más), la acción y los episodios (`PATIENT_ID`) cuyos datos salieron.

Hoy entregan identidad solo `historias` (`pacientes[]` con nombre o RUT) e `ingresoRce` (`paciente{nombre, rut}`).
El bloque cifrado de `?recurso=referencia` no es identidad en claro y no se registra. Si escribir la fila falla, la
excepción sube y la vista responde ERROR_INTERNO: no se entrega identidad sin registro. En una escritura va en su misma
transacción: sin registro tampoco queda el cambio."""
from datetime import datetime

from rce.enrutador import ALIAS
from rce.logica import bitacora_estado, indivisible
from rce.models import RegistroAcceso

from . import dotacion, ingreso


def quien(cuerpo: dict, ahora: datetime) -> str:
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora) if isinstance(cuerpo, dict) else None
    if not correo:
        correo = dotacion.correo_normal(cuerpo.get("correo") if isinstance(cuerpo, dict) else "")
    return correo[:254]


def registrar(*, ahora: datetime, quien: str, desde: str, accion: str, episodios: list) -> None:
    """Una fila por petición. Sin episodios no hay fila (la respuesta no trajo nombre ni RUT)."""
    if not episodios:
        return
    try:
        RegistroAcceso.objects.using(ALIAS).create(en=ahora, quien=quien, desde=(desde or "")[:64], accion=accion,
                                                   episodios=list(dict.fromkeys(episodios)))
    except Exception as e:
        bitacora_estado.marcar()
        fallo = indivisible.BitacoraFallo("RegistroAcceso")
        indivisible.marcar_fallo(fallo)
        raise fallo from e
