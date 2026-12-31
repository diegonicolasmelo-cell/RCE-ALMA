"""Despacho por acción: porta tensProcesar de Logica.gs.

Orden: LLAVE → acción (entrar, activar, sincronizar, salir; otra → ACCION). Cualquier excepción → INTERNO, con la
traza solo en el log del servidor (nunca en la respuesta). La búsqueda de la función es perezosa para que una
prueba pueda reemplazar una acción.

Con el censo real (`origenCenso=RCE`) esta entrada queda cerrada: responde LLAVE a todos (P02 del PRD de TENS en RCE
Kaptus). Los TENS entran por /app/ (movil), con cuenta de Kaptus; aquí bastaba una llave común para ver camas reales.

Con `origen` (lo pasa la vista, etapa 2, diferencia 6) antes del despacho se aplica el límite de intentos
(tens.servicio.limite) y después se cuentan los fallos de entrar/activar. Sin origen todo sigue como la etapa 1."""
import logging
from datetime import datetime

from tens.servicio import acceso, config, limite, sincronizar

registro_log = logging.getLogger("tens")


def _acciones() -> dict:
    return {
        "entrar": acceso.entrar,
        "activar": acceso.activar,
        "sincronizar": sincronizar.sincronizar,
        "salir": acceso.salir,
    }


def procesar(cuerpo: object, ahora: datetime, origen: str = "") -> dict:
    try:
        llave_ok = acceso.llave_valida(cuerpo) and config.leer()["origenCenso"] != "RCE"
        if origen:
            corte = limite.revisar(cuerpo, ahora, origen, llave_ok)
            if corte is not None:
                return corte
        if not llave_ok:
            return acceso.error("LLAVE")
        nombre = cuerpo.get("accion")
        accion = _acciones().get(nombre) if isinstance(nombre, str) else None
        if accion is None:
            return acceso.error("ACCION")
        respuesta = accion(cuerpo, ahora)
        if origen and nombre in limite.ACCIONES_CON_FALLO:
            limite.contar_fallo(respuesta, cuerpo, ahora, origen)
        return respuesta
    except Exception:  # noqa: BLE001 — como el try/catch de tensProcesar; la traza va solo al log
        registro_log.exception("Kaptus TENS: error interno al procesar una acción")
        return acceso.error("INTERNO")
