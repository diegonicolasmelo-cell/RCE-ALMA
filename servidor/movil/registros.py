"""Lo que el celular guarda y baja: hojas MOVIL_EPISODIOS / CONTROLES / EVENTOS / APK (`id | episodioId |
registradoEn | json`, de solo agregar e idempotentes por id) y el canal de identidad MOVIL_REFERENCIA (bloques
cifrados en el PC; solo con la llave de estación). Porta `mov_validarSinIdentidad`, `mov_agregarRegistros`,
`mov_sincronizar`, `mov_leerHoja`, `mov_leer`, `mov_guardarReferencia` y `mov_purgarReferencia`.

Diferencia deliberada: cada escritura va en UNA transacción bajo el candado `movil` (`rce.logica.candado`). Hoy un
lote de más de 200 registros, un registro sin id o una referencia sin cifrar a mitad del lote dejan escrito lo
anterior; aquí no queda nada (ver DIFERENCIAS en `movil/puerta.py`)."""
import json
import logging
import re
from datetime import datetime

from rce.logica import autoria, config, indivisible, js, repo
from rce.logica.candado import Ocupado, bajo_candado
from tens.formato import iso, sin_sustitutos

from . import auditoria, dotacion, enlace, rastro

registro_log = logging.getLogger("movil")

HOJAS = {"episodios": "MOVIL_EPISODIOS", "controles": "MOVIL_CONTROLES", "eventos": "MOVIL_EVENTOS",
         "apk": "MOVIL_APK"}
REFERENCIA = "MOVIL_REFERENCIA"
MAX_REGISTROS_POR_LOTE = 200
ESPERA_CANDADO_S = 30
# Espejo de LLAVES_PROHIBIDAS de la app (src/core/sanitizar.ts).
LLAVES_PROHIBIDAS = ("nombre", "nombrepaciente", "apellido", "apellidos", "iniciales", "rut", "run", "ficha",
                     "nficha", "numeroficha", "fechanacimiento", "fechadenacimiento", "direccion", "telefono",
                     "prevision", "identidad", "edad", "diagnostico")
LLAVES_PERMITIDAS = ("rutautor", "ruttitular")
_BLOQUE_CIFRADO = re.compile(r"^v1\.[A-Za-z0-9+/=]+\.[A-Za-z0-9+/=]+$")
OCUPADO = {"ok": False, "error": "OCUPADO_REINTENTAR"}


class LoteInvalido(Exception):
    """Lo que hoy es un `throw` dentro del guardado: la puerta responde ERROR_INTERNO (sin detalle)."""


class _Rechazo(Exception):
    """Respuesta de error que además deshace lo escrito en la transacción."""

    def __init__(self, respuesta: dict):
        super().__init__(respuesta.get("error"))
        self.respuesta = respuesta


# ---------------------------------------------------------------------------
# Identidad: ninguna llave identificable, a ninguna profundidad
# ---------------------------------------------------------------------------

def validar_sin_identidad(obj, ruta: str = "") -> list:
    """Las rutas (`episodios[0].datos.nombre`) de toda llave prohibida, en el orden en que JS las recorre."""
    hallazgos = []
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            hallazgos += validar_sin_identidad(v, f"{ruta}[{i}]")
        return hallazgos
    if not isinstance(obj, dict):
        return hallazgos
    for llave in js.claves(obj):
        norm = llave.lower()
        actual = llave if ruta == "" else ruta + "." + llave
        if norm in LLAVES_PROHIBIDAS and norm not in LLAVES_PERMITIDAS:
            hallazgos.append(actual)
        hallazgos += validar_sin_identidad(obj[llave], actual)
    return hallazgos


# ---------------------------------------------------------------------------
# Escritura de solo agregar
# ---------------------------------------------------------------------------

def _celda(v):
    """Lo que Sheets guardaría de un valor del registro: texto, número o booleano tal cual."""
    return v if isinstance(v, (str, int, float, bool)) else js.texto(v)


def ids_existentes(hoja: str) -> set:
    """mov_idsExistentes: String(id) de todas las filas."""
    return {js.texto(celda) for _, celda in repo.columna(hoja, "id")}


CLAVE_REASIGNADOS = "MOVIL_REASIGNADOS"  # la escribe COORD_MOVIL_UNIR (rce.logica.coordinacion_movil)


def mapa_reasignados() -> dict:
    """movilMapaReasignados_ (svc_movil_unir.gs l. 23-35, 0b22283): {origen: destino} de las estadías unidas desde
    Coordinación, siguiendo la cadena (A→B y luego B→C deja A→C). Una Propiedad ilegible vale lista vacía."""
    try:
        lista = json.loads(config.propiedad(CLAVE_REASIGNADOS) or "[]")
    except ValueError:
        lista = []
    mapa = {}
    for x in (lista if isinstance(lista, list) else []):
        if isinstance(x, dict) and js.verdad(x.get("de")) and js.verdad(x.get("a")):
            mapa[js.texto(x["de"])] = js.texto(x["a"])
    for k in js.claves(mapa):
        a, vistos = mapa[k], set()
        while a in mapa and a not in vistos:
            vistos.add(a)
            a = mapa[a]
        mapa[k] = a
    return mapa


def lista_reasignados() -> list:
    """movilListaReasignados_ (l. 37-40): [{de, a}] para los celulares (mov_leer)."""
    mapa = mapa_reasignados()
    return [{"de": k, "a": mapa[k]} for k in js.claves(mapa)]


def reasignar(hoja: str, registros: list) -> list:
    """movilReasignar_ (l. 46-56): lo que sube un celular atrasado con una estadía ya unida va a la que quedó. Las
    versiones del episodio origen no se vuelven a guardar; controles, eventos y APK pasan con `episodioId` = destino."""
    if not registros:
        return registros
    mapa = mapa_reasignados()
    if not mapa:
        return registros
    if hoja == HOJAS["episodios"]:
        return [r for r in registros
                if not (isinstance(r, dict) and js.texto(js.o(r.get("episodioId"), "")) in mapa)]
    salida = []
    for r in registros:
        a = mapa.get(js.texto(js.o(r.get("episodioId"), ""))) if isinstance(r, dict) else None
        salida.append({**r, "episodioId": a} if a else r)
    return salida


def agregar_registros(hoja: str, registros, agregados: "list | None" = None) -> dict:
    """mov_agregarRegistros: agrega los que no están (el primero gana, también dentro del lote). `agregados`, si se pasa,
    recibe los que entraron (para la bitácora).
    Lanza LoteInvalido con más de 200 registros o con un registro sin id."""
    if not js.verdad(registros) or (isinstance(registros, list) and len(registros) == 0):
        return {"insertados": 0, "duplicados": 0}
    if isinstance(registros, str):
        registros = list(registros)
    if not isinstance(registros, list):
        return {"insertados": 0, "duplicados": 0}  # `.length` de un objeto o número es undefined: no recorre nada
    if len(registros) > MAX_REGISTROS_POR_LOTE:
        raise LoteInvalido("Lote demasiado grande para " + hoja)
    registros = reasignar(hoja, registros)  # 7-dic-2026: estadías unidas desde Coordinación
    existentes = ids_existentes(hoja)
    filas, duplicados = [], 0
    for r in registros:
        if not js.verdad(r) or not isinstance(r, dict) or not js.verdad(r.get("id")):
            raise LoteInvalido("Registro sin id en " + hoja)
        clave = js.texto(r["id"])
        if clave in existentes:
            duplicados += 1
            continue
        existentes.add(clave)
        if agregados is not None:
            agregados.append(r)
        filas.append({"id": _celda(r["id"]), "episodioId": _celda(js.o(r.get("episodioId"), "")),
                      "registradoEn": _celda(js.o(r.get("registradoEn"), "")), "json": js.stringify(r)})
    for celdas in filas:
        repo.insertar(hoja, celdas)
    return {"insertados": len(filas), "duplicados": duplicados}


def sincronizar(cuerpo: dict, ahora: datetime) -> dict:
    """mov_sincronizar: identidad → Supervisión → médico → candado → las 4 hojas en orden → reenvío al RCE (fuera
    del candado)."""
    # Las cinco listas, no solo `paraRce`: el mismo texto cortado viaja también en el registro.
    cuerpo = {**cuerpo, **{k: sin_sustitutos(cuerpo[k]) for k in (*HOJAS, "paraRce") if k in cuerpo}}
    hallazgos = validar_sin_identidad({"episodios": cuerpo.get("episodios"), "controles": cuerpo.get("controles"),
                                       "eventos": cuerpo.get("eventos"), "apk": cuerpo.get("apk"),
                                       "paraRce": cuerpo.get("paraRce")})
    if hallazgos:
        auditoria.registrar(ahora, js.o(cuerpo.get("rutAutor"), ""), "rechazo_identidad", ",".join(hallazgos))
        return {"ok": False, "error": "PAYLOAD_CON_IDENTIDAD", "llaves": hallazgos}
    # Qué sube cada perfil (mov_rechazoPorPerfil_, 0b22283): Supervisión nada clínico; el médico solo su historia y
    # sus tres escalas, que a su vez solo sube él (SOLO_MEDICO). El rol sale de MOVIL_USUARIOS del servidor (con
    # MOVIL_EXIGIR_SESION, el autor es la sesión).
    perfil = dotacion.rechazo_por_perfil(cuerpo)
    if perfil:
        accion = "rechazo_solo_medico" if perfil["error"] == "SOLO_MEDICO" else "rechazo_solo_lectura"
        auditoria.registrar(ahora, perfil["autor"], accion, perfil["detalle"])
        return {"ok": False, "error": perfil["error"]}

    def guardar() -> dict:
        with bajo_candado("movil", ESPERA_CANDADO_S):
            resultado, guardados = {"ok": True}, {}
            for llave, hoja in HOJAS.items():
                resultado[llave] = agregar_registros(hoja, cuerpo.get(llave), guardados.setdefault(llave, []))
            rastro.anotar(ahora, rastro.GUARDADOS, guardados)
            # El celular borra su cola con este ok: lo que va al RCE queda en la del servidor en la misma transacción,
            # antes de intentar la entrega. Lo entregado sale de ahí; lo que falle, espera.
            enlace.encolar(cuerpo.get("paraRce"), ahora)
            resultado["servidorEn"] = iso(ahora)
            return resultado

    try:
        resultado = indivisible.todo_o_nada(guardar, espera_s=ESPERA_CANDADO_S, con_candado=False)
    except Ocupado:
        return dict(OCUPADO)
    try:
        resultado["rce"] = enlace.reenviar_al_rce(js.o(cuerpo.get("paraRce"), []), ahora)
    except Exception as e:  # noqa: BLE001 — el guardado nunca falla por el RCE
        registro_log.warning("movil: el reenvío al RCE falló (%s)", type(e).__name__)
        resultado["rce"] = {"estado": "error"}
    return resultado


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

def leer_hoja(hoja: str, desde: str) -> list:
    """mov_leerHoja: el JSON de cada fila; con `desde`, se omiten las de `registradoEn < desde` comparando TEXTO
    (las que no tienen registradoEn entran siempre). Un JSON ilegible se omite."""
    salida = []
    columna_json = "dato" if hoja == REFERENCIA else "json"
    for celdas in repo.leer(hoja):
        registrado = js.texto(celdas.get("registradoEn", ""))
        if desde and registrado and js.menor(registrado, desde):
            continue
        try:
            salida.append(js.parse(js.texto(celdas.get(columna_json, ""))))
        except ValueError:
            continue  # una celda editada a mano no tumba la lectura
    return salida


def leer(desde: str, ahora: datetime) -> dict:
    """mov_leer: correcciones del RCE (si el enlace las trae), época, borrados y las 4 hojas desde `desde`."""
    try:
        enlace.traer_correcciones_rce(ahora)
    except Exception as e:  # noqa: BLE001 — el RCE no frena la descarga
        registro_log.warning("movil: traer correcciones del RCE falló (%s)", type(e).__name__)
    try:
        borrados = json.loads(config.propiedad("MOVIL_EPISODIOS_BORRADOS") or "[]")
    except ValueError:
        borrados = []
    respuesta = {"ok": True, "epoca": config.propiedad("MOVIL_DATOS_EPOCA") or "", "borrados": borrados,
                 "reasignados": lista_reasignados()}
    for llave, hoja in HOJAS.items():
        respuesta[llave] = leer_hoja(hoja, desde)
    respuesta["servidorEn"] = iso(ahora)
    return respuesta


# ---------------------------------------------------------------------------
# Canal de identidad (llave de estación)
# ---------------------------------------------------------------------------

def _filas_por_episodio() -> dict:
    """mov_filasPorEpisodio: String(id) → número de fila (si se repite, gana la última)."""
    return {js.texto(celda): fila for fila, celda in repo.columna(REFERENCIA, "id")}


def _anotar_referencia(ahora: datetime, accion: str, cuantas: int, episodios: list) -> None:
    """Diego anota solo el conteo, sin nadie. La llave de estación es del equipo, no de una persona: si el pedido no dice
    quién es, la línea lo dice así."""
    auditoria.registrar(ahora, autoria.marca(autoria.quien_sube()) or "estacion", accion, " · ".join(
        x for x in (js.texto(cuantas), autoria.lista_de_ids([autoria.id_seguro(e) for e in episodios])) if x))


def guardar_referencia(referencias, ahora: datetime) -> dict:
    """mov_guardarReferencia: upsert por episodioId, solo bloques `v1.<iv>.<datos>`; tope 200."""
    if not js.verdad(referencias) or (isinstance(referencias, list) and len(referencias) == 0):
        return {"ok": True, "guardadas": 0}
    lista = list(referencias) if isinstance(referencias, str) else referencias
    if not isinstance(lista, list):
        lista = []
    if len(lista) > MAX_REGISTROS_POR_LOTE:
        raise LoteInvalido("Lote demasiado grande")
    try:
        with bajo_candado("movil", ESPERA_CANDADO_S):
            filas = _filas_por_episodio()
            nuevas = []
            for d in lista:
                if not isinstance(d, dict) or not js.verdad(d.get("episodioId")):
                    raise LoteInvalido("Referencia sin episodioId")
                dato = d.get("dato")
                if not isinstance(dato, str) or not _BLOQUE_CIFRADO.match(dato):
                    raise _Rechazo({"ok": False, "error": "DATO_NO_CIFRADO"})
                episodio = js.texto(d["episodioId"])
                limpio = {"episodioId": episodio, "registradoEn": js.texto(js.o(d.get("registradoEn"), "")),
                          "dato": dato}
                celdas = {"id": episodio, "episodioId": episodio, "registradoEn": limpio["registradoEn"],
                          "dato": js.stringify(limpio)}
                if episodio in filas:
                    repo.escribir_fila(REFERENCIA, filas[episodio], celdas)
                else:
                    nuevas.append(celdas)
            for celdas in nuevas:
                repo.insertar(REFERENCIA, celdas)
            _anotar_referencia(ahora, "referencia_guardada", len(lista), [d["episodioId"] for d in lista])
    except Ocupado:
        return dict(OCUPADO)
    except _Rechazo as r:
        return r.respuesta
    return {"ok": True, "guardadas": len(lista)}


def purgar_referencia(episodio_ids, ahora: datetime) -> dict:
    """mov_purgarReferencia: borra la referencia de esos episodios (al alta): todas sus filas, aunque la planilla
    trajera duplicadas (revisión m6), y ninguna otra (un id repetido en el pedido no borra de más)."""
    if not js.verdad(episodio_ids) or (isinstance(episodio_ids, list) and len(episodio_ids) == 0):
        return {"ok": True, "purgadas": 0}
    lista = episodio_ids if isinstance(episodio_ids, list) else []
    try:
        with bajo_candado("movil", ESPERA_CANDADO_S):
            ids = {js.texto(e) for e in lista}
            a_borrar = {fila for fila, celda in repo.columna(REFERENCIA, "id") if js.texto(celda) in ids}
            repo.borrar_filas(REFERENCIA, a_borrar)
            _anotar_referencia(ahora, "referencia_purgada", len(a_borrar), sorted(ids))
    except Ocupado:
        return dict(OCUPADO)
    return {"ok": True, "purgadas": len(a_borrar)}


def leer_referencias() -> list:
    """GET recurso=referencia: todas, sin `desde`."""
    return leer_hoja(REFERENCIA, "")
