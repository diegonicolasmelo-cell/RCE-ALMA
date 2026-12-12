"""Gases del laboratorio (familia 2j): porte de `v2/svc_gsa.gs` (commit de Diego 0b22283).

Qué queda (1:1): el pegado desde la tarjeta de la cama (`gsaPegarCama`) y la lectura del día (`gsaDelDia`).

Diego retiró en la 7.29 (10-dic-2026) la importación de los PDF de Drive, su bandeja «sin emparejar» y el disparador
de las 06:30; aquí se retiró con ella el importador de Django (`POST /rce/gases`, su llave y el lector del texto del
informe). Las filas que ya se importaron siguen en GSA_IMPORTADAS y se leen igual.

🔒 Se guarda por PATIENT_ID; ni RUT ni nombre.

Convenciones del porte: las de `camas.py` (celdas de la planilla, `ok`/`err`, `con_candado` que deshace todo si algo
falla, mensajes de excepción con solo el tipo)."""
import math
import re
from datetime import date

from . import config, fechas, ids, js, repo
from .camas import INTERNO, VALIDACION, buscar_completa, completa, con_candado, err, leer_donde, ok, s
from .evoluciones_lectura import a_numero_js

HOJA = "GSA_IMPORTADAS"

# Los valores que se pegan desde la tarjeta (los de `gsaPegarCama`, en su orden).
VALORES_PEGAR = ("PH", "PACO2", "PAO2", "HCO3", "EB", "SATO2", "FIO2", "PAFI", "LACTATO", "HB", "HTO", "PLAQUETAS",
                 "INR", "K", "NA", "GLICEMIA", "PCR", "LEUCOCITOS")
_FECHA_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_HORA_HHMM = re.compile(r"[0-9]{2}:[0-9]{2}")


# ---------------------------------------------------------------------------
# Lecturas
# ---------------------------------------------------------------------------

def del_dia(fecha, pids, *, ahora, entregados: "list | None" = None) -> dict:
    """gsaDelDia: los gases «ok» de una FECHA de reloj, por PATIENT_ID (para la hoja impresa). `pids` vacío = todos.
    `entregados` recibe cada PATIENT_ID devuelto (la respuesta es historia clínica: registro de accesos)."""
    try:
        f = s(js.o(fecha, fechas.hoy(ahora)))[:10]
        quiero = {s(p) for p in (pids or []) if js.verdad(p)}
        out: dict = {}
        filas = [fila for fila, celda in repo.columna(HOJA, "FECHA") if s(celda)[:10] == f]
        for g in (completa(HOJA, c) for _, c in sorted(repo.leer_filas(HOJA, filas).items())):
            pid = s(g.get("PATIENT_ID"))
            if not pid or s(g.get("ESTADO")) != "ok":
                continue
            if quiero and pid not in quiero:
                continue
            out.setdefault(pid, []).append(g)
        for lista in out.values():
            lista.sort(key=lambda g: js.texto(g.get("HORA")))
        if entregados is not None:
            entregados.extend(out)
        return ok(out)
    except Exception as e:  # noqa: BLE001 — como Diego: la lectura responde err(), no lanza
        return err(f"gsaDelDia: {type(e).__name__}", INTERNO)


# ---------------------------------------------------------------------------
# Escrituras de la pantalla (bajo el candado; el paciente sale de la cama leída adentro)
# ---------------------------------------------------------------------------

def _fecha_real(f: str) -> bool:
    try:
        date.fromisoformat(f)
        return True
    except ValueError:
        return False


def _cama_con_paciente(id_cama: str, datos: dict) -> "tuple[dict | None, dict | None]":
    """(cama, None) si la cama existe y tiene un paciente hospitalizado; (None, rechazo) si no. Si la pantalla manda
    `patientId` y no es el de la cama (alguien la cambió mientras tanto), también es rechazo: el gas iría a otro."""
    cama = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama) if id_cama else None
    if not cama or not config.es_verdadero(cama.get("OCUPADA")) or not js.verdad(cama.get("PATIENT_ID")):
        return None, err("La cama " + (id_cama or "—") + " no tiene un paciente hospitalizado.", VALIDACION)
    pedido = datos.get("patientId")
    if js.verdad(pedido) and s(pedido) != s(cama["PATIENT_ID"]):
        return None, err("La cama " + id_cama + " cambió de paciente: recarga la pantalla antes de guardar el gas.",
                         VALIDACION)
    return cama, None


def _valores_pegados(v) -> "tuple[dict | None, dict | None]":
    """Los números del informe pegado (`Number(v[k])` finito), en el orden de Diego. Solo número o texto: un
    booleano, una lista o un objeto es rechazo (en Diego `Number(true)` es 1 y `Number([7])` es 7)."""
    if not isinstance(v, dict):
        return {}, None
    fila = {}
    for k in VALORES_PEGAR:
        x = v.get(k)
        if x is None or x == "":
            continue
        if isinstance(x, bool) or not isinstance(x, (int, float, str)):
            return None, err(f"El valor {k} del informe no es un número.", VALIDACION)
        n = a_numero_js(x)
        if math.isfinite(n):
            fila[k] = n
    return fila, None


def pegar(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """gsaPegarCama: el informe pegado en la tarjeta de la cama (el texto se lee en el navegador; aquí llegan solo
    los números). Va a GSA_IMPORTADAS como un gas emparejado. El MISMO informe pegado de nuevo no crea otra fila."""
    datos, ctx = datos or {}, ctx or {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        cama, rechazo = _cama_con_paciente(id_cama, datos)
        if rechazo:
            return rechazo
        f_pedida, h_pedida = s(datos.get("fecha")), s(datos.get("hora"))
        fecha = f_pedida if _FECHA_ISO.fullmatch(f_pedida) else fechas.hoy(ahora)
        if not _fecha_real(fecha):
            return err("La fecha del informe no es una fecha válida.", VALIDACION)
        hora = h_pedida if _HORA_HHMM.fullmatch(h_pedida) else fechas.hora(ahora)
        if not fechas.hora_valida(hora):
            return err("La hora del informe no es una hora válida.", VALIDACION)
        fila, rechazo = _valores_pegados(datos.get("valores"))
        if rechazo:
            return rechazo
        n = len(fila)
        if not n:
            return err("No llegó ningún valor del informe.", VALIDACION)
        pid = s(cama["PATIENT_ID"])
        for g in leer_donde(HOJA, "PATIENT_ID", pid):
            if (s(g.get("FECHA"))[:10] == fecha and s(g.get("HORA"))[:5] == hora and s(g.get("ESTADO")) == "ok"
                    and all(a_numero_js(g.get(k)) == x for k, x in fila.items())):
                return ok({"entidad": HOJA, "accion": "laboratorio ya guardado cama " + id_cama,
                           "id": js.texto(g.get("ID_GSA")), "n": n, "repetido": True})
        tl = fechas.turno_logico(fecha, hora)
        quien = ctx.get("firma") or "la unidad"
        id_gsa = "pegado-" + ids.nuevo_uuid()
        repo.insertar(HOJA, {"ID_GSA": id_gsa, "PATIENT_ID": pid, "ID_CAMA": id_cama, "FECHA": fecha, "HORA": hora,
                             "TURNO_KEY": tl["TURNO_KEY"], "ARCHIVO": "pegado en el RCE", "ARCHIVO_ID": "",
                             "PETICION": "", "TS_IMPORT": fechas.ahora_ts(ahora), "ESTADO": "ok",
                             "DETALLE": "pegado desde la tarjeta por " + quien, **fila})
        return ok({"entidad": HOJA, "accion": "laboratorio pegado cama " + id_cama, "id": id_gsa, "n": n,
                   "turnoKey": tl["TURNO_KEY"]})
    return con_candado("gsaPegarCama", hacer)
