"""Lecturas de evoluciones de la familia 2d (parte 1): porte de `_ubicarEvolucionDeTurno`, `obtenerEvolucion`,
`obtenerEvolucionPrevia`, `obtenerEvoTurno`, `obtenerEvolucionesRecientes`, `_pronoAbiertoTS` y
`contarReintubaciones` (v2/svc_evoluciones.gs, commit de Diego 499358a). GUARDAR_EVOLUCION y ANULAR_EVENTO son la
parte 2 de la familia y no viven aquí; `obtener_evolucion_previa` y `prono_abierto_ts` quedan expuestas para que la
parte 2 las reutilice (Diego las llama desde `guardarEvolucion` y `_pronoSellarCiclo`).

Diferencia con Diego en cómo se lee (no en lo que se responde): Apps Script baja una columna entera (o la hoja
entera, en `_ubicarEvolucionDeTurno`) y filtra en memoria; aquí la base adelanta el filtro con un superconjunto
exacto (`_filas_donde`: la celda contiene el valor buscado, o la columna quedó vacía porque la celda vive en
`x_crudo`/`x_desborde`) y después se aplica la comparación de Diego (`String(celda).trim() === valor`). Solo se bajan
enteras las filas que calzan."""
from django.db.models import Q

from rce import esquema

from . import config, js, kaptus_lote, repo
from .camas import INTERNO, VALIDACION, completa, err, ok

HOJAS_EVO = ("EVOLUCIONES", "EVOLUCIONES_ARCHIVO")
VALVULA = "Válvula de fonación"
# Infusiones: valen las del ÚLTIMO control del turno (si allí ya no está, se suspendió).
_INFUSIONES = ("HEMO_DVA", "HEMO_NUM_DVA", "KAP_DVA_DETALLE", "KAP_DVA_NIVEL", "SED_TIPO", "SED_FARMACOS",
               "KAP_SED_DETALLE", "KAP_OTRAS_DETALLE", "KAP_VIGILIA")
_EVENTOS_VA = ("INTUBACION", "EXTUBACION", "EXTUBACION_ACCIDENTAL", "AUTOEXTUBACION", "REINTUBACION", "TQT",
               "DECANULACION", "FALLA_POST_EXTUB")
_LOTE_IN = 500   # SQLite limita los parámetros de una consulta


class _Indefinido:
    """`undefined` de JS para un campo que no vino en `datos` (String(undefined) = 'undefined')."""


INDEFINIDO = _Indefinido()


def cadena(x) -> str:
    """String(x), con `undefined` para un campo ausente."""
    return "undefined" if x is INDEFINIDO else js.texto(x)


def _vacio(x) -> bool:
    """`x === '' || x === null || x === undefined`."""
    return x is None or x is INDEFINIDO or x == "" and isinstance(x, str)


# ---------------------------------------------------------------------------
# Lectura filtrada en la base
# ---------------------------------------------------------------------------

def _filtro(hoja: str, columna: str, buscado: str) -> Q:
    """Superconjunto exacto de las filas cuya celda, recortada, es `buscado`."""
    attr = esquema.hoja(hoja).columna(columna).atributo
    return Q(**{f"{attr}__contains": buscado}) | Q(**{attr: ""})


def _filas_donde(hoja: str, columna: str, valor) -> list:
    """repoLeerTodos(hoja, columna, valor): objetos completos de las filas cuya celda, como texto recortado, es igual
    a `valor` (también recortado), en el orden de la planilla."""
    buscado = js.recortar(cadena(valor))
    numeros = [f for f, c in repo.leer_columnas(hoja, (columna,), filtro=_filtro(hoja, columna, buscado))
               if js.recortar(js.texto(c.get(columna, ""))) == buscado]
    if not numeros:
        return []
    return [completa(hoja, celdas) for _, celdas in sorted(repo.leer_filas(hoja, numeros).items())]


def _filas_de_turno(hoja: str, columna: str, valor: str, tk: str) -> list:
    """[(fila, objeto completo)] con TURNO_KEY recortado == tk y `columna` recortada == valor (repoLeerTodosConFila +
    filter de `_ubicarEvolucionDeTurno`)."""
    filtro = _filtro(hoja, "TURNO_KEY", tk) & _filtro(hoja, columna, valor)
    numeros = [f for f, c in repo.leer_columnas(hoja, ("TURNO_KEY", columna), filtro=filtro)
               if js.recortar(js.texto(c.get("TURNO_KEY", ""))) == tk
               and js.recortar(js.texto(c.get(columna, ""))) == valor]
    if not numeros:
        return []
    return [(f, completa(hoja, celdas)) for f, celdas in sorted(repo.leer_filas(hoja, numeros).items())]


def evos_de_cama(id_cama) -> list:
    """repoLeerTodos('EVOLUCIONES', 'ID_CAMA', String(idCama))."""
    return _filas_donde("EVOLUCIONES", "ID_CAMA", cadena(id_cama))


def _kaptus(hoja: str, patient_id: str) -> list:
    return _filas_donde(hoja, "PATIENT_ID", patient_id)


def controles_de_episodio(patient_id) -> list:
    """kaptusControlesDeEpisodio, con el filtro en la base (el de kaptus_lote baja la hoja entera)."""
    if not js.verdad(patient_id):
        return []
    try:
        return kaptus_lote.controles_de_filas(_kaptus("KAPTUS_CONTROLES", js.texto(patient_id)))
    except Exception:  # noqa: BLE001 — como Diego: sin la hoja, sin controles
        return []


def eventos_de_episodio(patient_id) -> list:
    """kaptusEventosDeEpisodio, con el filtro en la base."""
    if not js.verdad(patient_id):
        return []
    try:
        return kaptus_lote.eventos_de_filas(_kaptus("KAPTUS_EVENTOS", js.texto(patient_id)))
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------------------
# Localizador por episodio
# ---------------------------------------------------------------------------

def ubicar_evolucion_de_turno(patient_id, turno_key, id_cama) -> "dict | None":
    """_ubicarEvolucionDeTurno: {hoja, fila, obj, vivo} | {ambigua: True} | None."""
    pid = js.recortar("" if patient_id is None or patient_id is INDEFINIDO else cadena(patient_id))
    tk = js.recortar("" if turno_key is None or turno_key is INDEFINIDO else cadena(turno_key))
    if not tk:
        return None
    if pid:
        for hoja in HOJAS_EVO:
            hit = _filas_de_turno(hoja, "PATIENT_ID", pid, tk)
            if len(hit) > 1:
                return {"ambigua": True}
            if len(hit) == 1:
                return {"hoja": hoja, "fila": hit[0][0], "obj": hit[0][1], "vivo": hoja == "EVOLUCIONES"}
        return None
    clave = "CAMA_" + cadena(id_cama) + "_" + tk
    halladas = []
    for hoja in HOJAS_EVO:
        for f, c in repo.leer_columnas(hoja, ("ID_EVOLUCION",), filtro=_filtro(hoja, "ID_EVOLUCION", clave)):
            if js.recortar(js.texto(c.get("ID_EVOLUCION", ""))) == clave:
                halladas.append((hoja, f))
    if not halladas:
        return None
    if len(halladas) > 1:
        return {"ambigua": True}
    hoja, fila = halladas[0]
    return {"hoja": hoja, "fila": fila, "obj": completa(hoja, repo.leer_fila(hoja, fila)), "vivo": hoja == "EVOLUCIONES"}


# ---------------------------------------------------------------------------
# Acciones
# ---------------------------------------------------------------------------

def obtener_evolucion(id_cama, turno_key, patient_id) -> dict:
    """obtenerEvolucion."""
    try:
        pid = "" if not js.verdad(patient_id) or patient_id is INDEFINIDO else js.texto(patient_id)
        ubic = ubicar_evolucion_de_turno(pid, turno_key, id_cama)
        if ubic and ubic.get("ambigua"):
            return err("La cama " + cadena(id_cama) + " tuvo dos pacientes en ese turno: hay que indicar de cuál "
                       "se está hablando.", VALIDACION)
        return ok(ubic["obj"] if ubic else None)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerEvolucion: {type(e).__name__}", INTERNO)


def _k(e) -> str:
    """String(e.TURNO_KEY || '')."""
    return js.texto(js.o(e.get("TURNO_KEY"), ""))


def obtener_evolucion_previa(id_cama, turno_key, evos=None) -> dict:
    """obtenerEvolucionPrevia: la más reciente estrictamente anterior a `turno_key` (orden de textos de JS), con
    `_PREVIA_DIA` (la última de Día si la inmediata no lo es) y `_VFON_HORAS` (racha de válvula de fonación).
    OJO, como Diego: muta el objeto elegido de `evos` (le agrega esas dos claves)."""
    try:
        if evos is None:
            evos = evos_de_cama(id_cama)
        objetivo = cadena(turno_key)
        mejor, mejor_key, mejor_dia, mejor_dia_key = None, "", None, ""
        for e in evos:
            k = _k(e)
            if not k or not js.menor(k, objetivo):
                continue
            if js.menor(mejor_key, k):
                mejor, mejor_key = e, k
            if k.endswith("-Dia") and js.menor(mejor_dia_key, k):
                mejor_dia, mejor_dia_key = e, k
        if mejor is not None and mejor_dia is not None and mejor_dia_key != mejor_key:
            mejor["_PREVIA_DIA"] = mejor_dia
        if mejor is not None:
            orden = sorted((k for k in (_k(e) for e in evos) if k and js.menor(k, objetivo)),
                           key=lambda t: t.encode("utf-16-be", "surrogatepass"), reverse=True)
            por_key = {_k(e): e for e in evos}
            racha = 0
            for k in orden:
                e2 = por_key.get(k)
                if e2 is not None and (js.texto(e2.get("VENT_MODO")) == VALVULA
                                       or js.texto(e2.get("VENT_MODO_FINAL")) == VALVULA
                                       or config.es_verdadero(e2.get("VFON_USADA"))):
                    racha += 1
                else:
                    break
            mejor["_VFON_HORAS"] = racha * 12
        return ok(mejor)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerEvolucionPrevia: {type(e).__name__}", INTERNO)


def prono_abierto_ts(id_cama, turno_key, evos=None) -> str:
    """_pronoAbiertoTS: el PRONO_INICIO_TS de la última pronación sin supinar antes de `turno_key` ('' si no hay).
    El orden de Diego es `localeCompare` de TURNO_KEY; con claves AAAA-MM-DD-Dia|Noche da lo mismo que el orden de
    textos, que es el que se usa aquí."""
    try:
        if evos is None:
            evos = evos_de_cama(id_cama)
        objetivo = js.texto(js.o(turno_key, "")) if turno_key is not INDEFINIDO else ""
        previas = [e for e in evos if _k(e) and (not objetivo or js.menor(_k(e), objetivo))]
        previas.sort(key=lambda e: js.texto(e.get("TURNO_KEY")).encode("utf-16-be", "surrogatepass"))
        abierto = ""
        for e in previas:
            if config.es_verdadero(e.get("RESP_PRONO_EVENTO")) and js.verdad(e.get("PRONO_INICIO_TS")):
                abierto = js.texto(e["PRONO_INICIO_TS"])
            if config.es_verdadero(e.get("RESP_SUPINO_EVENTO")):
                abierto = ""
        return abierto
    except Exception:  # noqa: BLE001
        return ""


def _hora(x) -> str:
    return js.texto(x)[11:16]


def _kaptus_del_turno(pid_k: str, tk: str):
    """El bloque `kaptus` de obtenerEvoTurno: el último control del turno (cada dato, el último que se anotó; las
    infusiones, las del último control), la serie de los 3 últimos controles y los eventos del turno."""
    kaptus = None
    controles = controles_de_episodio(pid_k)   # una lectura: entre las dos llamadas de Diego no hay escrituras
    del_turno = [k for k in controles if k["TURNO_KEY"] == tk and k["ESTADO"] != "anulado"]
    u = del_turno[-1] if del_turno else None
    datos_turno: dict = {}
    for k in del_turno:
        d = k["datos"] if isinstance(k["datos"], dict) else {}
        for c in js.claves(d):
            if not _vacio(d[c]):
                datos_turno[c] = d[c]
    ud = u["datos"] if u is not None and isinstance(u["datos"], dict) else {}
    for c in _INFUSIONES:
        if _vacio(ud.get(c, INDEFINIDO)):
            datos_turno.pop(c, None)
        else:
            datos_turno[c] = ud[c]
    if u is not None:
        kaptus = {"hora": _hora(u["HORA_TOMA"]), "firma": u["FIRMA"], "datos": datos_turno, "nControles": len(del_turno)}
    if kaptus is not None:
        hasta = [k for k in controles if k["ESTADO"] != "anulado"
                 and not js.menor(tk, js.texto(k["TURNO_KEY"]))]
        serie = []
        for k in hasta[-3:]:
            d = k["datos"] if isinstance(k["datos"], dict) else {}
            punto = {"hora": _hora(k["HORA_TOMA"])}
            for clave, campo in (("pas", "KAP_PAS"), ("pad", "KAP_PAD"), ("pam", "KAP_PAM")):
                if campo in d:   # JSON.stringify omite lo undefined
                    punto[clave] = d[campo]
            punto["dva"] = js.o(d.get("KAP_DVA_NIVEL"), "")
            serie.append(punto)
        kaptus["serie"] = serie
    todos = []
    for x in eventos_de_episodio(pid_k):
        if x["TURNO_KEY"] != tk:
            continue
        datos = x["datos"] if js.verdad(x["datos"]) else {}
        corregido = isinstance(x["datos"], dict) and js.verdad(x["datos"].get("_corregido"))
        todos.append({"id": x["ID_EVENTO"], "codigo": x["CODIGO"], "nombre": x["NOMBRE"], "hora": _hora(x["HORA"]),
                      "fecha": js.texto(x["HORA"])[:10], "corregido": corregido, "datos": datos})
    if todos:
        base = kaptus if kaptus is not None else {"hora": "", "firma": "", "datos": {}}
        base.update({"eventosVA": [x for x in todos if x["codigo"] in _EVENTOS_VA], "eventos": todos})
        kaptus = base
    return kaptus


def obtener_evo_turno(id_cama, turno_key, patient_id) -> dict:
    """obtenerEvoTurno: la evolución del turno (la del episodio de la cama si hay dos), la previa, la pronación
    abierta y lo que trajo el celular en el turno, en una sola bajada de las evoluciones de la cama."""
    try:
        pid_cama = js.texto(patient_id) if js.verdad(patient_id) and patient_id is not INDEFINIDO else ""
        evos = evos_de_cama(id_cama)
        tk = cadena(turno_key)
        actual = None
        for e in evos:
            if js.texto(js.o(e.get("TURNO_KEY"), "")) != tk:
                continue
            mia = bool(pid_cama) and js.texto(js.o(e.get("PATIENT_ID"), "")) == pid_cama
            if actual is None or mia:
                actual = e
            if mia:
                break
        rp = obtener_evolucion_previa(id_cama, turno_key, evos)
        previa = rp["data"] if rp.get("ok") and rp.get("data") else None
        pid_k = pid_cama or js.texto(js.o(actual.get("PATIENT_ID") if actual else "", ""))
        kaptus = _kaptus_del_turno(pid_k, tk) if pid_k else None
        return ok({"actual": actual, "previa": previa, "pronoAbierto": prono_abierto_ts(id_cama, turno_key, evos),
                   "kaptus": kaptus})
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerEvoTurno: {type(e).__name__}", INTERNO)


def a_numero_js(x) -> float:
    """ToNumber de JS para lo que acepta la entrada (texto o número)."""
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, (int, float)):
        return float(x)
    t = js.recortar(js.texto(x))
    if t == "":
        return 0.0
    try:
        if t.lower().startswith(("0x", "0o", "0b")):
            return float(int(t, 0))
        if t in ("Infinity", "+Infinity"):
            return float("inf")
        if t == "-Infinity":
            return float("-inf")
        if any(ch.isalpha() and ch not in "eE" for ch in t) or "_" in t or not t.isascii():
            return float("nan")   # Number() de JS solo lee dígitos ASCII (float() de Python acepta «٣»)
        return float(t)
    except ValueError:
        return float("nan")


def _corte(limite, n: int) -> int:
    """El `end` de Array.prototype.slice(0, limite) sobre n elementos."""
    x = a_numero_js(limite)
    if x != x:   # NaN
        return 0
    if x in (float("inf"), float("-inf")):
        return n if x > 0 else 0
    fin = int(x)  # trunca hacia 0
    return max(n + fin, 0) if fin < 0 else min(fin, n)


def obtener_evoluciones_recientes(id_cama, limite) -> dict:
    """obtenerEvolucionesRecientes: las evoluciones vivas de la cama, de la más nueva a la más vieja por TURNO_KEY
    (`localeCompare`; con claves AAAA-MM-DD-Dia|Noche, igual al orden de textos), las primeras `limite`."""
    try:
        evos = evos_de_cama(id_cama)
        evos.sort(key=lambda e: js.texto(e.get("TURNO_KEY")).encode("utf-16-be", "surrogatepass"), reverse=True)
        return ok(evos[:_corte(limite, len(evos))] if js.verdad(limite) else evos)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerEvolucionesRecientes: {type(e).__name__}", INTERNO)


def contar_reintubaciones(pids) -> dict:
    """contarReintubaciones: {PATIENT_ID: reintubaciones del episodio} de los pedidos (la base filtra por
    PATIENT_ID; luego se cuenta con la comparación exacta de Diego, sin recortar)."""
    try:
        lista = [js.texto(x) for x in (pids or [])]
        lista = [x for x in lista if x != ""]
        if not lista:
            return ok({})
        quiero = set(lista)
        attr = esquema.hoja("REINTUBACIONES").columna("PATIENT_ID").atributo
        unicos = sorted(quiero)
        filas = {}
        for i in range(0, len(unicos), _LOTE_IN):
            filtro = Q(**{f"{attr}__in": unicos[i:i + _LOTE_IN]}) | Q(**{attr: ""})
            for f, c in repo.leer_columnas("REINTUBACIONES", ("PATIENT_ID",), filtro=filtro):
                filas[f] = c
        conteo: dict = {}
        for _, c in sorted(filas.items()):
            pid = js.texto(js.o(c.get("PATIENT_ID"), ""))
            if pid and pid in quiero:
                conteo[pid] = conteo.get(pid, 0) + 1
        return ok(conteo)
    except Exception as e:  # noqa: BLE001
        return err(f"contarReintubaciones: {type(e).__name__}", INTERNO)
