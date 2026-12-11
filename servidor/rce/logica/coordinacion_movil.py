"""Unir estadías partidas del celular desde Coordinación (familia 2b, acciones nuevas de la 7.17 de Diego, `27520c7`;
svc_movil_unir.gs de 0b22283): COORD_MOVIL_DUPLICADOS y COORD_MOVIL_UNIR.

Con la mudanza al backend único algunos pacientes quedaron con dos episodios ACTIVOS en el celular (el original y un
`rce-<pid>`) y los registros se repartieron. Unir ORIGEN → DESTINO pasa cada control, evento y APK del origen al
destino (se reescribe su episodio; nada se borra salvo las versiones de la ficha del origen), deja una versión nueva
del destino con el estado clínico más reciente de las dos y anota {de, a} en la Propiedad MOVIL_REASIGNADOS. Siempre
simulacro primero (`confirmar` distinto de true no escribe) y con la sesión de coordinación exigida AQUÍ.

Diferencias con Diego (declaradas en paridad/rce/2b/diferencias.json):
- La unión confirmada va entera en UNA transacción bajo el candado `movil` (el mismo de las escrituras del celular):
  Diego reescribe hoja por hoja y una caída a mitad deja la unión partida.
- La auditoría registra en USUARIO_EMAIL el correo de la sesión de persona (el kine que actuó), no «coordinacion».
- COORD_MOVIL_DUPLICADOS entrega el nombre de la cama: deja una fila en el registro de accesos con esos episodios.
- COORD_MOVIL_UNIR solo une dos estadías ACTIVAS (`activo` distinto de false, el mismo criterio con que DUPLICADOS las
  lista), y lo vuelve a revisar dentro del candado (revisión de seguridad del PR #76): Diego acepta una egresada, y
  como dos estadías sin vínculo con el RCE pasan por «misma cama», fusionaba al paciente anterior de esa cama con el
  actual (mezcla controles de dos personas y la fusión le borra el egreso). Si otra unión ganó la carrera entre la
  revisión y el candado, responde NO_ENCONTRADO sin escribir. Las dos auditorías van dentro de la transacción (con el
  mismo candado y la misma hora que la unión), pero por diseño se tragan sus propios errores de base
  (`auditoria.auditar` y `movil.auditoria.registrar` solo dejan una línea en el log): un AUDIT_LOG que no se pudo
  escribir NO deshace la unión. Solo una excepción que escape de ellas (un error de programación) la deshace.
Pendiente (PR D, servidor del celular): que `mov_leer` mande `reasignados` a los teléfonos y que un lote atrasado del
episodio origen se reasigne al llegar (`movilReasignar_`)."""
import json
import re
from datetime import datetime

from . import camas, js, repo
from .camas import err, ok
from .candado import Ocupado, bajo_candado
from .coordinacion import NO_ENCONTRADO, VALIDACION, _auditar, exigir_sesion, s

CLAVE_REASIGNADOS = "MOVIL_REASIGNADOS"
EPISODIOS = "MOVIL_EPISODIOS"
HOJAS_REGISTROS = (("controles", "MOVIL_CONTROLES"), ("eventos", "MOVIL_EVENTOS"), ("apk", "MOVIL_APK"))
OCUPADO = "El servidor del celular está ocupado: reintenta en un minuto."
ESPERA_CANDADO_S = 30   # tryLock(30000)
_NO_DIGITO = re.compile(r"\D")
_TROZOS = re.compile(r"(\d+)")


def _json(texto):
    try:
        return js.parse(js.texto(texto))
    except (ValueError, TypeError, RecursionError):
        return None


def episodios_con_json() -> list:
    """movilEpisodiosConJson_: la última versión de cada episodio del celular, con su JSON."""
    por_id = {}
    for celdas in repo.leer(EPISODIOS):
        j = _json(celdas.get("json", ""))
        if j is None:
            continue
        j_obj = j if isinstance(j, dict) else {}
        id_ = js.texto(js.o(celdas.get("episodioId"), j_obj.get("episodioId"), ""))
        if not id_:
            continue
        en = s(celdas.get("registradoEn"))
        if id_ not in por_id or not js.menor(en, por_id[id_]["en"]):
            por_id[id_] = {"id": id_, "en": en, "j": j_obj}
    return list(por_id.values())


def _conteos() -> dict:
    """movilConteos_: cuántos registros tiene cada episodio en cada hoja, y la hora del último control."""
    c = {}
    for llave, hoja in HOJAS_REGISTROS:
        for celdas in repo.leer(hoja):
            ep = s(celdas.get("episodioId"))
            if not ep:
                continue
            x = c.setdefault(ep, {"controles": 0, "eventos": 0, "apk": 0, "ultimoControl": ""})
            x[llave] += 1
            if llave == "controles" and js.menor(x["ultimoControl"], s(celdas.get("registradoEn"))):
                x["ultimoControl"] = s(celdas.get("registradoEn"))
    return c


def pid_de(e: dict) -> str:
    """movilPidDe_: el vínculo con el RCE (pidRce), o el pid de un `rce-<pid>`."""
    p = s(e["j"].get("pidRce"))
    if p:
        return p
    return e["id"][4:] if e["id"].startswith("rce-") else ""


def _natural(t: str) -> list:
    """`localeCompare(b, 'es', {numeric: true})` para nombres de cama: las cifras por su valor."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in _TROZOS.split(t) if p != ""]


def duplicados(datos: dict, ahora: datetime, entregados: list) -> dict:
    """coordMovilDuplicados: pacientes con más de un episodio ACTIVO en el celular (mismo vínculo, o la misma cama)."""
    g = exigir_sesion(datos.get("token"), ahora)
    if not g["ok"]:
        return g
    activos = [e for e in episodios_con_json() if e["j"].get("activo") is not False]
    cont = _conteos()
    grupos = {}
    for e in activos:
        pid = pid_de(e)
        llave = "pid:" + pid if pid else "cama:" + s(e["j"].get("cama"))
        grupos.setdefault(llave, []).append(e)
    # Un episodio sin vínculo en la cama de un grupo con vínculo, también es del grupo.
    for k in list(grupos):
        if not k.startswith("cama:") or k not in grupos:
            continue
        cama = k[5:]
        dueno = next((o for o in grupos if o.startswith("pid:")
                      and any(s(e["j"].get("cama")) == cama for e in grupos[o])), None)
        if dueno:
            grupos[dueno] = grupos[dueno] + grupos.pop(k)
    salida = []
    for k, eps in grupos.items():
        if len(eps) < 2:
            continue
        pid = k[4:] if k.startswith("pid:") else ""
        cama_txt = s(eps[0]["j"].get("cama"))
        n = js.entero(_NO_DIGITO.sub("", cama_txt))
        nombre = ""
        ce = repo.buscar("CAMAS_ESTADO", "ID_CAMA", str(n)) if n is not None else None
        if ce and (not pid or s(ce.get("PATIENT_ID")) == pid):
            nombre = s(ce.get("NOMBRE"))
            if nombre:
                entregados.append(s(ce.get("PATIENT_ID")) or f"sin-pid:cama:{n}")
        lista = []
        for e in eps:
            x = cont.get(e["id"]) or {"controles": 0, "eventos": 0, "apk": 0, "ultimoControl": ""}
            lista.append({"id": e["id"], "cama": s(e["j"].get("cama")), "ingreso": s(e["j"].get("ingresadoEn")),
                          "via": s(e["j"].get("viaAereaActual")), "vinculado": bool(pid_de(e)),
                          "controles": x["controles"], "eventos": x["eventos"], "apk": x["apk"],
                          "ultimoControl": x["ultimoControl"]})
        lista.sort(key=lambda a: (-(a["controles"] + a["eventos"] + a["apk"]), a["ingreso"]))
        salida.append({"pid": pid, "cama": cama_txt, "nombre": nombre, "episodios": lista})
    salida.sort(key=lambda a: _natural(a["cama"]))
    return ok({"grupos": salida})


_VIA = ("viaAereaActual", "calibreVia", "fijacionCm", "viaDesde", "tipoCanula", "diasViaPrevios", "diasVM")
_FICHA = ("cama", "equipos", "metas", "faseClinica", "monitoreo", "pendienteEntrega")


def fusionar(d: dict, o: dict) -> dict:
    """movilFusionarEpisodio_: la ficha que queda (d) con lo más nuevo de la que se va (o)."""
    f = json.loads(json.dumps(d["j"] or {}))
    oj = o["j"] or {}
    via_o = s(js.o(oj.get("viaDesde"), oj.get("ingresadoEn"), ""))
    via_d = s(js.o(f.get("viaDesde"), f.get("ingresadoEn"), ""))
    if js.menor(via_d, via_o):
        for k in _VIA:
            if k in oj:
                f[k] = oj[k]
            else:
                f.pop(k, None)
    if js.menor(s(d["en"]), s(o["en"])):
        for k in _FICHA:
            if k in oj:
                f[k] = oj[k]
    if js.verdad(oj.get("ingresadoEn")) and (not js.verdad(f.get("ingresadoEn"))
                                            or js.menor(s(oj["ingresadoEn"]), s(f["ingresadoEn"]))):
        f["ingresadoEn"] = oj["ingresadoEn"]
    if not js.verdad(f.get("pidRce")) and pid_de(o):
        f["pidRce"] = pid_de(o)
    f["activo"] = True
    f.pop("egreso", None)
    return f


def _mover(origen: str, destino: str, confirmar: bool, resumen: dict, ahora: datetime, firma: str,
           o: "dict | None" = None, d: "dict | None" = None) -> None:
    """El `trabajo` de coordMovilUnir: cuenta (y si confirma, mueve) lo del origen al destino. Al confirmar, `o` y `d`
    son las dos estadías leídas y revisadas DENTRO del candado."""
    from tens.formato import iso
    for llave, hoja in HOJAS_REGISTROS:
        for fila, celdas in repo.leer_con_fila(hoja):
            if s(celdas.get("episodioId")) != origen:
                continue
            resumen[llave] += 1
            if not confirmar:
                continue
            nuevas = {**celdas, "episodioId": destino}
            j = _json(celdas.get("json", ""))
            if isinstance(j, dict):   # celda rota: se deja el texto, la columna ya cambió
                j["episodioId"] = destino
                nuevas["json"] = js.stringify(j)
            repo.escribir_fila(hoja, fila, nuevas)
    a_borrar = [fila for fila, celdas in repo.leer_con_fila(EPISODIOS) if s(celdas.get("episodioId")) == origen]
    resumen["versionesOrigen"] = len(a_borrar)
    if not confirmar:
        return
    repo.borrar_filas(EPISODIOS, a_borrar)
    # La que queda toma el estado clínico MÁS RECIENTE de las dos: si la extubación quedó en la otra, la paciente no
    # puede seguir figurando intubada. Va como versión nueva, así cada celular la baja sola.
    f = fusionar(d, o)
    ahora_iso = iso(ahora)
    f["episodioId"] = destino
    f["registradoEn"] = ahora_iso
    repo.insertar(EPISODIOS, {"id": destino + "#u" + str(int(ahora.timestamp() * 1000)), "episodioId": destino,
                              "registradoEn": ahora_iso, "json": js.stringify(f)})
    from . import config
    try:
        lista = json.loads(config.propiedad(CLAVE_REASIGNADOS) or "[]")
    except ValueError:
        lista = []
    lista = lista if isinstance(lista, list) else []
    lista.append({"de": origen, "a": destino, "en": ahora_iso, "firma": firma})
    config.fijar_propiedad(CLAVE_REASIGNADOS, js.stringify(lista[-400:]), ahora)
    resumen["escrito"] = True


def unir(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordMovilUnir: simulacro (sin `confirmar: true`) o unión, bajo el candado `movil` y en una transacción."""
    from movil import auditoria as movil_auditoria
    g = exigir_sesion(datos.get("token"), ahora)
    if not g["ok"]:
        return g
    origen, destino = s(datos.get("origen")), s(datos.get("destino"))
    if not origen or not destino or origen == destino:
        return err("Elige dos estadías distintas.", VALIDACION)
    rechazo, _, _ = _revisar_par(origen, destino)
    if rechazo:
        return rechazo
    confirmar = datos.get("confirmar") is True
    resumen = {"origen": origen, "destino": destino, "controles": 0, "eventos": 0, "apk": 0, "versionesOrigen": 0,
               "escrito": False}
    if not confirmar:
        _mover(origen, destino, False, resumen, ahora, g["firma"])
        return ok(resumen)
    try:
        with bajo_candado("movil", ESPERA_CANDADO_S):
            # Otra unión pudo correr entre la revisión de arriba y el candado: se revisa de nuevo con lo que hay ahora.
            rechazo, o, d = _revisar_par(origen, destino)
            if rechazo:
                return rechazo
            _mover(origen, destino, True, resumen, ahora, g["firma"], o, d)
            po, pd = pid_de(o), pid_de(d)
            movil_auditoria.registrar(ahora, "", "union_estadias", js.stringify(resumen))
            _auditar(ahora, quien, g["firma"], "COORD_MOVIL_UNIR", destino,
                     f"{g['firma']} unió la estadía {origen} en {destino} ({resumen['controles']} controles, "
                     f"{resumen['eventos']} eventos, {resumen['apk']} APK)", entidad="MOVIL",
                     patient_id=pd or po or "")
    except Ocupado:
        return err(OCUPADO, camas.INTERNO)
    return ok(resumen)


def _revisar_par(origen: str, destino: str):
    """(rechazo, o, d): las dos estadías tienen que existir, estar ACTIVAS y ser del mismo paciente (mismo vínculo
    con el RCE o, si alguna no lo tiene, la misma cama)."""
    eps = {e["id"]: e for e in episodios_con_json()}
    o, d = eps.get(origen), eps.get(destino)
    if not o or not d:
        return err("Una de las dos estadías ya no está en el celular (¿ya se unió?).", NO_ENCONTRADO), None, None
    if o["j"].get("activo") is False or d["j"].get("activo") is False:
        return err("Solo se unen dos estadías activas: una de las dos ya egresó del celular. No se unen.",
                   VALIDACION), None, None
    po, pd = pid_de(o), pid_de(d)
    mismo = (po and pd and po == pd) or ((not po or not pd) and s(o["j"].get("cama")) == s(d["j"].get("cama")))
    if not mismo:
        return err("Esas dos estadías no son del mismo paciente (distinto vínculo con el RCE y distinta cama). "
                   "No se unen.", VALIDACION), None, None
    return None, o, d
