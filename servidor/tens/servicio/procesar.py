"""Despacho por acción: porta tensProcesar de Logica.gs.

Orden: LLAVE → acción (entrar, activar, sincronizar, salir; otra → ACCION). Cualquier excepción → INTERNO, con la
traza solo en el log del servidor (nunca en la respuesta). La búsqueda de la función es perezosa para que una
prueba pueda reemplazar una acción."""
import logging
from datetime import datetime

from tens.servicio import acceso, sincronizar

registro_log = logging.getLogger("tens")


def _acciones() -> dict:
    return {
        "entrar": acceso.entrar,
        "activar": acceso.activar,
        "sincronizar": sincronizar.sincronizar,
        "salir": acceso.salir,
    }


def procesar(cuerpo: object, ahora: datetime) -> dict:
    try:
        if not acceso.llave_valida(cuerpo):
            return acceso.error("LLAVE")
        nombre = cuerpo.get("accion")
        accion = _acciones().get(nombre) if isinstance(nombre, str) else None
        if accion is None:
            return acceso.error("ACCION")
        return accion(cuerpo, ahora)
    except Exception:  # noqa: BLE001 — como el try/catch de tensProcesar; la traza va solo al log
        registro_log.exception("Kaptus TENS: error interno al procesar una acción")
        return acceso.error("INTERNO")
