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
import re
from datetime import datetime
from zoneinfo import ZoneInfo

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
    responde igual con `rce: {estado: "error"}`. Hoy solo el caso apagado.

    PENDIENTE (tarea 1.4): portar la cola MOVIL_PENDIENTES_RCE (hoy sin tabla: el esquema la exige vacía al
    trasladar; hace falta decidir dónde vive) y `mov_conFirmaRce_` (firma = `dotacion.iniciales_rce` del autor), y
    llamar a `rce.logica.kaptus_lote.desde_servidor(items, ahora=ahora)` bajo el mismo flujo de dos candados."""
    return {"estado": "apagado"}


def _kaptus():
    """rce.logica.kaptus_acciones (tarea 1.5, otro agente), o None mientras no exista: importación perezosa."""
    try:
        from rce.logica import kaptus_acciones
    except ImportError:
        return None
    return kaptus_acciones


_MARCA_CORRECCIONES = "movil:rce_corr_reciente"  # CacheService «rce_corr_reciente» (60 s): no es dato clínico


def traer_correcciones_rce(ahora: datetime) -> int:
    """mov_traerCorreccionesRce_(): al inicio de cada lectura incremental, trae las correcciones y anulaciones
    hechas en el RCE (`kaptusCorreccionesEventos`) y las agrega a MOVIL_EVENTOS; devuelve cuántas agregó. Como mucho
    una vez por minuto (la marca se pone ANTES de preguntar); el cursor es la propiedad MOVIL_RCE_CORR_DESDE y avanza
    aunque la corrección se descarte. Si lanza, la lectura sigue igual."""
    ka = _kaptus()
    if ka is None or not activo():
        return 0
    from django.core.cache import cache

    from rce.logica import js, repo
    from rce.logica.candado import Ocupado, bajo_candado
    from tens.formato import iso

    from . import registros

    if cache.get(_MARCA_CORRECCIONES):
        return 0
    cache.set(_MARCA_CORRECCIONES, "1", 60)
    desde = config.propiedad("MOVIL_RCE_CORR_DESDE") or ""
    try:
        resp = ka.correcciones_eventos({"desde": desde}, ahora=ahora)
    except Exception:  # noqa: BLE001 — si el RCE no responde no pasa nada: se pregunta al minuto siguiente
        return 0
    if not isinstance(resp, dict) or resp.get("ok") is not True:
        return 0
    lista = js.o(resp.get("correcciones"), [])
    if not isinstance(lista, list) or not lista:
        return 0
    episodio_de = {js.texto(c.get("id", "")): js.texto(c.get("episodioId", "")) for c in repo.leer("MOVIL_EVENTOS")}
    momento = iso(ahora)
    nuevos, cursor = [], desde
    for c in lista[:100]:
        c = c if isinstance(c, dict) else {}
        recibido = js.texto(js.o(c.get("recibido"), ""))
        if js.menor(cursor, recibido):
            cursor = recibido
        ep = episodio_de.get(js.texto(js.o(c.get("corrige"), "")))
        en = js.texto(js.o(c.get("en"), ""))
        if not ep or not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", en):
            continue
        base = re.sub(r"[^A-Za-z0-9_-]", "", js.texto(c.get("id")))[:60]
        comunes = {"motivo": js.texto(js.o(c.get("motivo"), ""))[:200], "origen": "RCE", "hora": en[11:16],
                   "registradoEn": momento, "rutAutor": "rce:" + js.texto(js.o(c.get("firma"), ""))[:8], "comentario": ""}
        if c.get("anula") is True:
            nuevos.append({"id": "anul-rce-" + base, "episodioId": ep, "tipo": "ANULACION_EVENTO",
                           "anulaId": js.texto(c.get("corrige")), **comunes})
            continue
        local = datetime.strptime(en, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/Santiago"))
        nuevos.append({"id": "corr-rce-" + base, "episodioId": ep, "tipo": "CORRECCION_EVENTO",
                       "corrigeId": js.texto(c.get("corrige")), "en": iso(local), **comunes})
    try:
        with bajo_candado("movil", 10):
            if nuevos:
                registros.agregar_registros("MOVIL_EVENTOS", nuevos)
            if cursor:
                config.fijar_propiedad("MOVIL_RCE_CORR_DESDE", cursor, ahora)
    except Ocupado:
        return 0
    return len(nuevos)


# ---------------------------------------------------------------------------
# Acciones sueltas del enlace (svc_kaptus.gs → rce.logica.kaptus_acciones). Cada una recibe el cuerpo que hoy arma
# svc_movil, sin `token`. Mientras kaptus_acciones no exista, responden ENLACE_APAGADO.
# ---------------------------------------------------------------------------

def _llamar(nombre: str, cuerpo: dict, ahora: datetime) -> "dict | None":
    ka = _kaptus()
    if ka is None:
        return dict(_APAGADO)
    return getattr(ka, nombre)(cuerpo, ahora=ahora)


def historias_entrega(camas: list, ahora: datetime) -> "dict | None":
    """kaptusHistoriasEntrega({camas}) → {ok, historias, pacientes, censo, enlaces?}."""
    return _llamar("historias_entrega", {"camas": camas}, ahora)


def inventario_equipos(ahora: datetime) -> "dict | None":
    """kaptusInventarioEquipos() → {ok, equipos}."""
    return _llamar("inventario_equipos", {}, ahora)


def ubicar_equipos(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusUbicarEquipos({autor, firma, movimientos}) → {ok, movidos, avisos}."""
    return _llamar("ubicar_equipos", cuerpo, ahora)


def ingreso_kaptus(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusIngreso({autor, cama, ts, via, …, firma?}) → {ok, estado, pid, paciente, avisos}."""
    return _llamar("ingreso", cuerpo, ahora)


def egreso_kaptus(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusEgreso({autor, cama, pid, destino, firma?}) → {ok, estado}."""
    return _llamar("egreso", cuerpo, ahora)


def alta_equipo(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusAltaEquipo({autor, nombre, categoria, modelo, firma?}) → {ok, estado, equipo, ubicacion}."""
    return _llamar("alta_equipo", cuerpo, ahora)


def ficha_equipo(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusFichaEquipo({autor, equipo, confirmar, serie?, firma?}) → {ok, equipo, serie, confirmado}."""
    return _llamar("ficha_equipo", cuerpo, ahora)


def mis_camas(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusMisCamas({autor, firma, camas}) → {ok, firma, turno, camas}."""
    return _llamar("mis_camas", cuerpo, ahora)


def guardar_historia(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusGuardarHistoria({autor, firma, cama, texto}) → {ok, cama, texto, firma, fecha}."""
    return _llamar("guardar_historia", cuerpo, ahora)
