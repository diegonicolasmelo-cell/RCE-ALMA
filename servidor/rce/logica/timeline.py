"""Línea de tiempo, historial y procedimientos de la familia 2e: porte de `obtenerTimeline`, `agregarHito`,
`_hitoAnexoPrefijo` y `_procClaveHito` (v2/svc_timeline.gs), `obtenerProcedimientos` (svc_procedimientos.gs),
`obtenerHistorialPaciente` y `obtenerHistorialUnidad` (svc_evoluciones.gs) y `gsaDeEpisodio` (svc_gsa.gs).
Commit de Diego 499358a.

Cómo se lee: como en 2d-1, la base adelanta un superconjunto exacto de las filas (`_filas_donde` de
`evoluciones_lectura`: la celda contiene el valor buscado, o la columna quedó vacía porque la celda vive en
`x_crudo`) y después se aplica la comparación de Diego (`String(celda).trim() === valor`); solo se bajan enteras las
filas que calzan. GET_HISTORIAL_UNIDAD filtra en la base por los PATIENT_ID de las camas ocupadas (Diego baja la
columna PATIENT_ID entera de cada hoja y filtra en memoria).

Un filtro que no vino (`datos.idCama` ausente) se compara con el texto «undefined», como el simulador de Diego
(`String(undefined)`); el `repoLeerTodos` de producción devolvería la hoja entera (ver servidor/LEEME.md, 2e)."""
import re
from datetime import date, timedelta

from django.db.models import Q

from rce import esquema

from . import camas, config, fechas, js, repo
from .camas import INTERNO, VALIDACION, completa, err, ok, s
from .evoluciones_lectura import (HOJAS_EVO, INDEFINIDO, _filas_donde, cadena, controles_de_episodio,
                                  eventos_de_episodio)
from .kaptus_lote import controles_de_filas, eventos_de_filas


def _utf16(x) -> bytes:
    """Clave de orden: `localeCompare` entre textos de fechas y claves de turno (dígitos, guiones, espacios y letras
    ASCII) da lo mismo que el orden de unidades UTF-16."""
    return js.texto(x).encode("utf-16-be", "surrogatepass")


def hito_anexo_prefijo(nombre_proc) -> str:
    """_hitoAnexoPrefijo: el prefijo del texto del hito de un procedimiento anexado con el ➕."""
    return "🔧 " + js.texto(js.o(nombre_proc, ""))


def proc_clave_hito(proc) -> str:
    """_procClaveHito: la clave de hito de un procedimiento (sin la hora ni los ciclos pegados)."""
    k = js.recortar(js.texto(js.o(proc, ""))).upper()
    k = re.sub(r"\s+\d{1,2}:\d{2}\s*HRS?$", "", k)
    k = re.sub(r"\s+\d+\s+CICLOS?$", "", k)
    if k in ("SUPINACIÓN", "SUPINACION"):
        k = "SUPINO"
    return k


def _por_timestamp_desc(hitos: list) -> list:
    """hitos.sort((a, b) => String(b.TIMESTAMP).localeCompare(String(a.TIMESTAMP))), estable."""
    return sorted(hitos, key=lambda h: _utf16(h.get("TIMESTAMP")), reverse=True)


def _por_turno(evos: list) -> list:
    """evos.sort((a, b) => String(a.TURNO_KEY).localeCompare(String(b.TURNO_KEY))), estable."""
    return sorted(evos, key=lambda e: _utf16(e.get("TURNO_KEY")))


# ---------------------------------------------------------------------------
# Lecturas
# ---------------------------------------------------------------------------

def _falta(x) -> bool:
    """`!String(x == null ? '' : x).trim()` (Diego 0b22283, falla 5); `x` puede venir como INDEFINIDO (no vino)."""
    return x is None or x is INDEFINIDO or js.recortar(js.texto(x)) == ""


def obtener_timeline(id_cama) -> dict:
    """obtenerTimeline(idCama): los hitos de la cama (todos sus episodios, como Diego), del más nuevo al más viejo.
    Sin cama, error (Diego 0b22283: antes repoLeerTodos no filtraba y devolvía la hoja entera)."""
    if _falta(id_cama):
        return err("Falta la cama.", VALIDACION)
    try:
        return ok(_por_timestamp_desc(_filas_donde("TIMELINE", "ID_CAMA", cadena(id_cama))))
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerTimeline: {type(e).__name__}", INTERNO)


def obtener_procedimientos(id_evolucion) -> dict:
    """obtenerProcedimientos(idEvolucion): las filas de PROCEDIMIENTOS de esa evolución (sin evolución, error)."""
    if _falta(id_evolucion):
        return err("Falta la evolución.", VALIDACION)
    try:
        return ok(_filas_donde("PROCEDIMIENTOS", "ID_EVOLUCION", cadena(id_evolucion)))
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerProcedimientos: {type(e).__name__}", INTERNO)


def gsa_de_episodio(patient_id) -> list:
    """gsaDeEpisodio: los gases importados (ESTADO 'ok') de un episodio, por FECHA + HORA."""
    pid = js.texto(js.o(patient_id, ""))
    if not pid:
        return []
    try:
        filas = [g for g in _filas_donde("GSA_IMPORTADAS", "PATIENT_ID", pid) if js.texto(g.get("ESTADO")) == "ok"]
        return sorted(filas, key=lambda g: _utf16(js.texto(g.get("FECHA")) + js.texto(g.get("HORA"))))
    except Exception:  # noqa: BLE001 — como Diego: sin hoja de gases, sin gases
        return []


def obtener_historial_paciente(id_cama, patient_id, *, ahora) -> dict:
    """obtenerHistorialPaciente(idCama, patientId): hitos, evoluciones (vivas y archivadas), gases y lo del celular de
    un episodio. Sin `patientId` lo toma de la cama; sin episodio, lee por cama."""
    try:
        pid = patient_id
        if not js.verdad(pid):
            rc = camas.obtener_cama(cadena(id_cama), ahora=ahora)
            if rc.get("ok") and js.verdad(rc["data"].get("PATIENT_ID")):
                pid = rc["data"]["PATIENT_ID"]
        if js.verdad(pid):
            hitos = _filas_donde("TIMELINE", "PATIENT_ID", pid)
            evos = _filas_donde("EVOLUCIONES", "PATIENT_ID", pid) + _filas_donde("EVOLUCIONES_ARCHIVO", "PATIENT_ID", pid)
        else:
            hitos = _filas_donde("TIMELINE", "ID_CAMA", cadena(id_cama))
            evos = _filas_donde("EVOLUCIONES", "ID_CAMA", cadena(id_cama))
        return ok({"hitos": _por_timestamp_desc(hitos), "evoluciones": _por_turno(evos), "gsa": gsa_de_episodio(pid),
                   "kaptus": controles_de_episodio(pid), "kaptusEventos": eventos_de_episodio(pid)})
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerHistorialPaciente: {type(e).__name__}", INTERNO)


def _filas_de_pids(hoja: str, pids: list) -> list:
    """repoLeerFiltrado(hoja, 'PATIENT_ID', enPids): objetos completos de las filas cuyo PATIENT_ID recortado es uno de
    `pids` (ya recortados), en el orden de la planilla. La base adelanta el superconjunto."""
    attr = esquema.hoja(hoja).columna("PATIENT_ID").atributo
    filtro = Q(**{attr: ""})
    for p in pids:
        filtro |= Q(**{f"{attr}__contains": p})
    buscados = set(pids)
    numeros = [f for f, c in repo.leer_columnas(hoja, ("PATIENT_ID",), filtro=filtro)
               if js.recortar(js.texto(c.get("PATIENT_ID", ""))) in buscados]
    if not numeros:
        return []
    return [completa(hoja, celdas) for _, celdas in sorted(repo.leer_filas(hoja, numeros).items())]


def obtener_historial_unidad(*, ahora) -> dict:
    """obtenerHistorialUnidad(): el historial de todos los pacientes en cama en un viaje. Las evoluciones viajan en
    columnas (`evoCols` una vez + una lista de valores por evolución)."""
    try:
        ocupadas = [c for c in camas.leer_todos("CAMAS_ESTADO")
                    if config.es_verdadero(c.get("OCUPADA")) and js.verdad(c.get("PATIENT_ID"))]
        por_pid: dict = {}
        for c in ocupadas:
            por_pid.setdefault(js.texto(c["PATIENT_ID"]),
                               {"hitos": [], "evoluciones": [], "gsa": [], "kaptus": [], "kaptusEventos": []})
        leido_en = fechas.ts(ahora)
        if not por_pid:
            return ok({"porPid": {}, "evoCols": [], "leidoEn": leido_en})
        claves = js.claves(por_pid)
        buscados = sorted({js.recortar(p) for p in claves})

        def meter(lista, campo):
            for f in lista:
                b = por_pid.get(js.recortar(js.texto(f.get("PATIENT_ID"))))
                if b is not None:
                    b[campo].append(f)

        meter(_filas_de_pids("TIMELINE", buscados), "hitos")
        for hoja in HOJAS_EVO:
            meter(_filas_de_pids(hoja, buscados), "evoluciones")
        try:
            meter([g for g in _filas_de_pids("GSA_IMPORTADAS", buscados) if js.texto(g.get("ESTADO")) == "ok"], "gsa")
        except Exception:  # noqa: BLE001 — sin hoja de gases
            pass
        try:
            kc = _filas_de_pids("KAPTUS_CONTROLES", buscados)
        except Exception:  # noqa: BLE001 — sin enlace
            kc = []
        try:
            ke = _filas_de_pids("KAPTUS_EVENTOS", buscados)
        except Exception:  # noqa: BLE001
            ke = []
        evo_cols, visto = [], set()
        for pid in claves:
            for e in por_pid[pid]["evoluciones"]:
                for k in e:
                    if k not in visto:
                        visto.add(k)
                        evo_cols.append(k)
        for pid in claves:
            b = por_pid[pid]
            b["hitos"] = _por_timestamp_desc(b["hitos"])
            b["evoluciones"] = [[e.get(k, "") for k in evo_cols] for e in _por_turno(b["evoluciones"])]
            b["gsa"] = sorted(b["gsa"], key=lambda g: _utf16(js.texto(g.get("FECHA")) + js.texto(g.get("HORA"))))
            b["kaptus"] = controles_de_filas([f for f in kc if js.recortar(js.texto(f.get("PATIENT_ID"))) == pid])
            b["kaptusEventos"] = eventos_de_filas([f for f in ke if js.recortar(js.texto(f.get("PATIENT_ID"))) == pid])
        return ok({"porPid": por_pid, "evoCols": evo_cols, "leidoEn": leido_en})
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerHistorialUnidad: {type(e).__name__}", INTERNO)


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------

# Revisión de seguridad del PR #52 (diferencias deliberadas con Diego, en servidor/LEEME.md, 2e).
# Un hito a mano solo puede ser de estos tipos: la pantalla de Diego (499358a) no llama AGREGAR_HITO, y en la línea de
# tiempo los únicos tipos «de persona» son 'general' (el que Diego pone si no viene) y 'nota'. Los demás los genera el
# sistema (anexo, evaluacion, via_aerea, procedimiento, kine, cultivo, evento…) y uno falso confundiría al ➕ y al
# historial.
TIPOS_HITO_MANUAL = ("general", "nota")
# Una fecha clínica puede ser de hoy o de antes (correcciones retroactivas) y, como mucho, de mañana (el turno Noche
# que se registra pasada la medianoche fecha el día en que empezó; el margen cubre un reloj algo corrido).
MARGEN_FUTURO_DIAS = 1
_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}\Z", re.ASCII)


def exigir_escrito(hecho: bool, que: str) -> None:
    """Una escritura que no encontró su fila (`repo.actualizar` → False) no puede pasar como hecha: lanza, y el candado
    deshace todo y responde INTERNO."""
    if not hecho:
        raise RuntimeError("no se encontró " + que)


def fecha_invalida(fecha, ahora) -> "str | None":
    """El motivo del rechazo de una fecha que manda el cliente, o None: AAAA-MM-DD, que exista, y no más allá de
    MARGEN_FUTURO_DIAS después de hoy."""
    f = fecha if isinstance(fecha, str) else js.texto(fecha)
    if not _FECHA.match(f):
        return "La fecha debe venir como AAAA-MM-DD."
    try:
        d = date.fromisoformat(f)
    except ValueError:
        return "La fecha " + f + " no existe."
    if d > date.fromisoformat(fechas.hoy(ahora)) + timedelta(days=MARGEN_FUTURO_DIAS):
        return "La fecha " + f + " está en el futuro."
    return None


def paciente_de_la_cama(id_cama: str, pid_cliente, sin_paciente: str, otro_paciente: "str | None" = None):
    """(cama, pid) de una cama ocupada, o el rechazo err(): la cama no existe, está vacía (mensaje `sin_paciente`) o el
    cliente dice otro paciente (una pestaña vieja tras un alta y un ingreso en la misma cama). Se llama bajo el
    candado: el paciente sale siempre de la cama, nunca del cliente. `otro_paciente`: el mensaje de ese rechazo, si la
    acción de Diego tiene uno propio (EVAL_REGISTRAR, 0b22283)."""
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
    if not cama:
        return None, err("No existe la cama " + id_cama + ".", VALIDACION)
    pid = s(cama.get("PATIENT_ID"))
    if not pid or not config.es_verdadero(cama.get("OCUPADA")):
        return None, err(sin_paciente, VALIDACION)
    if js.verdad(pid_cliente) and js.recortar(js.texto(pid_cliente)) != pid:
        return None, err(otro_paciente or ("La cama " + id_cama + " ya tiene a otro paciente: actualiza con 🔄 y vuelve a "
                                           "intentarlo. No se guardó nada."), VALIDACION)
    return (cama, pid), None


def agregar_hito(datos: dict, ctx: dict, *, ahora) -> dict:
    """agregarHito(hito): un hito a mano, bajo el candado (conLock de Diego). Además de Diego: cama obligatoria y
    ocupada, paciente de la cama, autor y correo de la sesión, tipo de TIPOS_HITO_MANUAL, fecha validada y turno
    Dia o Noche."""
    datos = datos if isinstance(datos, dict) else {}
    id_cama = js.recortar(s(datos.get("idCama")))
    if not id_cama:
        return err("Falta la cama del hito.", VALIDACION)
    tipo = js.texto(js.o(datos.get("tipo"), "general"))
    if tipo not in TIPOS_HITO_MANUAL:
        return err('Un hito a mano no puede ser de tipo "' + tipo + '" (solo ' + " o ".join(TIPOS_HITO_MANUAL) + ").",
                   VALIDACION)
    if js.verdad(datos.get("fecha")):
        motivo = fecha_invalida(datos["fecha"], ahora)
        if motivo:
            return err(motivo, VALIDACION)
    if js.verdad(datos.get("turno")) and datos.get("turno") not in ("Dia", "Noche"):   # 2ª revisión del PR #52
        return err('El turno del hito debe ser "Dia" o "Noche".', VALIDACION)

    def hacer():
        hallado, rechazo = paciente_de_la_cama(id_cama, datos.get("patientId"),
                                               "La cama " + id_cama + " no tiene paciente ingresado.")
        if rechazo:
            return rechazo
        pid = hallado[1]
        hito = {**datos, "idCama": id_cama, "patientId": pid, "tipo": tipo,
                "autor": js.o(ctx.get("firma"), ""), "autorEmail": js.o(ctx.get("email"), "")}
        r = ok(camas.agregar_hito_interno(hito, ahora=ahora))
        r["_auditoria"] = {"idCama": id_cama, "patientId": pid}
        return r

    return camas.con_candado("agregarHito", hacer)

