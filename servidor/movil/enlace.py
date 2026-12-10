"""El enlace del celular con el RCE: lo que en Apps Script hace `svc_kaptus.gs` cuando `svc_movil.gs` le entrega un
pedido en memoria (`mov_UrlFetchLocal` → `pulseAtender`). En Django es una llamada directa entre módulos: la llave
`KAPTUS_SERVIDOR_TOKEN` desaparece y el enlace está encendido o apagado solo según CONFIG `KAPTUS_ENLACE_ACTIVO`.

Contrato de cada función de este módulo (lo usa `movil/acciones.py`, que ya porta el lado de `svc_movil`):
- devuelve el dict que respondería la acción de `svc_kaptus` (`{"ok": True, …}` o `{"ok": False, "error": …}`), o
  `None` si no hubo respuesta válida (la puerta responde entonces RCE_SIN_RESPUESTA);
- recibe la hora por parámetro (`ahora`) y no toma candados de `movil`: si necesita uno, el suyo (`rce.logica.candado`).

PENDIENTE (tareas 1.4 y 1.5, otro agente): portar `kaptusDesdeServidor`, `mov_reenviarAlRce_` con la cola
`MOVIL_PENDIENTES_RCE`, `kaptusCorreccionesEventos` + `mov_traerCorreccionesRce_`, y las acciones sueltas. Hasta
entonces cada acción responde `ENLACE_APAGADO` (lo que responde `svc_kaptus` con el enlace apagado), la puerta lo
traduce a `RCE_ENLACE_APAGADO`, y `sincronizar` informa `rce: {estado: "apagado"}`."""
from datetime import datetime

from rce.logica import config

_APAGADO = {"ok": False, "error": "ENLACE_APAGADO"}


def activo() -> bool:
    """kaptusEnlaceActivo(): CONFIG KAPTUS_ENLACE_ACTIVO = TRUE (por defecto FALSE)."""
    return config.valor("KAPTUS_ENLACE_ACTIVO", "FALSE").strip().upper() == "TRUE"


# ---------------------------------------------------------------------------
# Lo que llaman sincronizar y la lectura incremental
# ---------------------------------------------------------------------------

def reenviar_al_rce(para_rce: list, ahora: datetime) -> dict:
    """mov_reenviarAlRce_(paraRce): manda al RCE lo nuevo más lo que espera en MOVIL_PENDIENTES_RCE y devuelve el
    campo `rce` de la respuesta de `sincronizar`: `{estado: "apagado"|"nada"|"entregado"|"en_espera", …}`.

    Se llama DESPUÉS de confirmar el guardado de `sincronizar` y fuera de su candado: si lanza, `sincronizar`
    responde igual con `rce: {estado: "error"}`. Hoy solo el caso apagado (pendiente: tarea 1.4)."""
    return {"estado": "apagado"}


def traer_correcciones_rce(ahora: datetime) -> int:
    """mov_traerCorreccionesRce_(): al inicio de cada lectura incremental, trae las correcciones y anulaciones
    hechas en el RCE (`kaptusCorreccionesEventos`) y las agrega a MOVIL_EVENTOS; devuelve cuántas agregó. Si lanza,
    la lectura sigue igual. Hoy no hace nada (pendiente: tarea 1.5)."""
    return 0


# ---------------------------------------------------------------------------
# Acciones sueltas del enlace (svc_kaptus.gs). Cada una recibe el cuerpo que hoy arma svc_movil, sin `token`.
# ---------------------------------------------------------------------------

def historias_entrega(camas: list, ahora: datetime) -> "dict | None":
    """kaptusHistoriasEntrega({camas}) → {ok, historias, pacientes, censo, enlaces?}."""
    return dict(_APAGADO)


def inventario_equipos(ahora: datetime) -> "dict | None":
    """kaptusInventarioEquipos() → {ok, equipos}."""
    return dict(_APAGADO)


def ubicar_equipos(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusUbicarEquipos({autor, firma, movimientos}) → {ok, movidos, avisos}."""
    return dict(_APAGADO)


def ingreso_kaptus(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusIngreso({autor, cama, ts, via, …, firma?}) → {ok, estado, pid, paciente, avisos}."""
    return dict(_APAGADO)


def egreso_kaptus(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusEgreso({autor, cama, pid, destino, firma?}) → {ok, estado}."""
    return dict(_APAGADO)


def alta_equipo(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusAltaEquipo({autor, nombre, categoria, modelo, firma?}) → {ok, estado, equipo, ubicacion}."""
    return dict(_APAGADO)


def ficha_equipo(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusFichaEquipo({autor, equipo, confirmar, serie?, firma?}) → {ok, equipo, serie, confirmado}."""
    return dict(_APAGADO)


def mis_camas(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusMisCamas({autor, firma, camas}) → {ok, firma, turno, camas}."""
    return dict(_APAGADO)


def guardar_historia(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusGuardarHistoria({autor, firma, cama, texto}) → {ok, cama, texto, firma, fecha}."""
    return dict(_APAGADO)
