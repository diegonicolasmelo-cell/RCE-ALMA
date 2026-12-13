"""Paridad de rce.logica.kaptus_lote con el código real de Diego: siembra cada escenario grabado del oráculo
(`servidor/paridad/movil/escenarios`, con `_comun`), repite el `paraRce` de cada `sincronizar` contra
`desde_servidor` (con la firma por iniciales que pone `mov_conFirmaRce_` y la deduplicación de `mov_reenviarAlRce_`) y
compara con la grabación: conteos y motivos de rechazo de cada paso, `KAPTUS_CONTROLES`, `KAPTUS_EVENTOS`, la
auditoría del enlace, las columnas de cama que escribe el lote y `final.vistaRce`.

Corre siempre con `rce.logica.camas` y `rce.logica.equipos` reales (importación directa: si falta uno, la prueba
falla al importar, nunca cae a dobles) y compara además las hojas que ellos escriben (cama entera, ventiladores,
movimientos, rondas, archivo).

No se reproduce `11_cola_pendientes`: la cola `MOVIL_PENDIENTES_RCE` es de la puerta del celular (`movil/`)."""
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from movil import enlace
from movil.pruebas.paridad import lineas_como_diego
from rce.logica import camas, equipos, kaptus_lote as kl, repo
from rce.pruebas.conftest import con_base

SCL = ZoneInfo("America/Santiago")
PARIDAD = Path(__file__).resolve().parents[2] / "paridad" / "movil"
ESCENARIOS = ["05_sincronizar_enlace", "06_efectos_via_metas_filtros", "07_efectos_equipos", "08_efectos_traslado",
              "09_efectos_egreso", "10_efectos_anulacion_correccion"]
HOJAS_DE_OTROS = ["CAMAS_ESTADO", "VENTILADORES", "MOVIMIENTOS_VM", "CHECK_EQUIPOS", "ARCHIVO_PACIENTES"]


def _leer(nombre):
    return json.loads((PARIDAD / "escenarios" / f"{nombre}.json").read_text(encoding="utf-8"))


def escenario(nombre) -> dict:
    """El escenario con su herencia (config por clave; siembra concatenada por hoja; pasos de la base primero)."""
    e = _leer(nombre)
    if not e.get("hereda"):
        return e
    b = escenario(e["hereda"])
    siembra = {h: list(f) for h, f in b.get("siembra", {}).items()}
    for h, filas in e.get("siembra", {}).items():
        siembra.setdefault(h, []).extend(filas)
    return {**b, **e, "config": {**b.get("config", {}), **e.get("config", {})}, "siembra": siembra,
            "pasos": b.get("pasos", []) + e.get("pasos", [])}


def _momento(reloj, antes=None) -> datetime:
    fecha = reloj.get("fecha") or antes.strftime("%Y-%m-%d")
    hora = reloj.get("hora", "00:00").strip()
    return datetime.strptime(f"{fecha} {hora[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=SCL)


def _iniciales(nombre: str) -> str:
    """mov_inicialesRce_ (svc_movil.gs:613)."""
    p = nombre.strip().split()
    sel = [p[0], p[-2], p[-1]] if len(p) >= 3 else p
    t = unicodedata.normalize("NFD", "".join(x[0] for x in sel))
    return re.sub("[̀-ͯ]", "", t).upper()


def _marcadores(v):
    if isinstance(v, str) and v.startswith("@largo:"):
        return "x" * int(v.split(":", 1)[1])
    if isinstance(v, dict):
        return {k: _marcadores(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_marcadores(x) for x in v]
    return v


def _sembrar_filas(hoja, filas):
    for f in filas:
        if hoja == "CAMAS_ESTADO" and repo.buscar_fila(hoja, "ID_CAMA", f["ID_CAMA"]) is not None:
            repo.actualizar(hoja, "ID_CAMA", f["ID_CAMA"], f)
        elif not hoja.startswith("MOVIL_"):
            repo.insertar(hoja, f)


def sembrar(e) -> dict:
    """Siembra la base como el oráculo; devuelve las firmas por iniciales de la dotación (correo → iniciales)."""
    for clave, valor in e.get("config", {}).items():
        repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor})
    for n in range(1, int(e.get("camas") or e["config"].get("NUM_CAMAS", 18)) + 1):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(n), "OCUPADA": False})
    for hoja, filas in e.get("siembra", {}).items():
        _sembrar_filas(hoja, filas)
    return {u["correo"].strip().lower(): _iniciales(u["nombre"]) for u in e["siembra"].get("MOVIL_USUARIOS", [])
            if u.get("nombre")}


def items_para_rce(para_rce, iniciales) -> list:
    """mov_reenviarAlRce_ (deduplica por id, sin id no viaja) + mov_conFirmaRce_ (firma por iniciales)."""
    vistos, items = set(), []
    for it in _marcadores(para_rce):
        if isinstance(it, dict) and it.get("id") and it["id"] not in vistos:
            vistos.add(it["id"])
            f = iniciales.get(str(it.get("autor") or "").strip().lower())
            items.append({**it, "firma": f} if f else it)
    return items


def _sin_vacios(v):
    if isinstance(v, dict):
        return {k: _sin_vacios(x) for k, x in v.items() if x != ""}
    if isinstance(v, list):
        return [_sin_vacios(x) for x in v]
    return v


def _json(texto):
    try:
        return json.loads(texto) if isinstance(texto, str) and texto[:1] in "{[" else None
    except ValueError:
        return None


def _calza(grabado, obtenido) -> bool:
    """«id» calza con cualquier id. Un JSON guardado se compara sin sus celdas vacías: las filas del simulador de Diego
    son objetos ralos (solo las columnas sembradas, en el orden sembrado): una foto de la fila (`DESEGRESO_JSON`) sale
    sin las vacías y en otro orden."""
    gj, oj = _json(grabado), _json(obtenido)
    if gj is not None and oj is not None:
        g, o = (json.dumps(_sin_vacios(x), ensure_ascii=False, sort_keys=True) for x in (gj, oj))
        return _calza_id(g, o)
    return _calza_id(grabado, obtenido)


def _calza_id(grabado, obtenido) -> bool:
    if isinstance(grabado, str) and "«id»" in grabado:
        patron = ".+".join(re.escape(p) for p in grabado.split("«id»"))
        return isinstance(obtenido, str) and re.fullmatch(patron, obtenido) is not None
    return grabado == obtenido


def declaradas_finales(nombre) -> dict:
    """Las diferencias declaradas de lo final de un escenario del celular (`paridad/movil/diferencias.json` y
    `diferencias_0b22283.json`, las mismas que usa movil/pruebas/test_paridad.py) con ruta `hojas.HOJA[i].COLUMNA`:
    {(hoja, i, columna): esperadoDjango}."""
    salida = {}
    lista = []
    for archivo in (PARIDAD / "diferencias.json", PARIDAD / "diferencias_0b22283.json"):
        if archivo.exists():
            lista += json.loads(archivo.read_text(encoding="utf-8")).get(nombre, [])
    for d in lista:
        m = re.fullmatch(r"hojas\.([A-Z_]+)\[(\d+)\]\.([A-Z_0-9]+)", d.get("ruta", ""))
        if d.get("paso") == "final" and m and "esperadoDjango" in d:
            salida[(m.group(1), int(m.group(2)), m.group(3))] = d["esperadoDjango"]
    return salida


def comparar_filas(hoja, grabadas, obtenidas, columnas=None, declaradas=None) -> list:
    """Diferencias fila por fila (celdas vacías = ausentes; «id» calza con cualquier id). Una celda declarada
    (`declaradas_finales`) calza solo si Django da exactamente su `esperadoDjango`."""
    def limpia(f):
        return {k: v for k, v in f.items() if v != "" and v is not None and (columnas is None or k in columnas)}

    declaradas = declaradas or {}
    errores = []
    if len(grabadas) != len(obtenidas):
        errores.append(f"{hoja}: {len(grabadas)} filas grabadas, {len(obtenidas)} obtenidas")
    for i, (g, o) in enumerate(zip(grabadas, obtenidas)):
        g, o = limpia(g), limpia(o)
        for k in sorted(set(g) | set(o)):
            if (hoja, i, k) in declaradas:
                if o.get(k) != declaradas[(hoja, i, k)]:
                    errores.append(f"{hoja}[{i}].{k}: declarado {declaradas[(hoja, i, k)]!r}, obtenido {o.get(k)!r}")
                continue
            if not _calza(g.get(k), o.get(k)):
                errores.append(f"{hoja}[{i}].{k}: grabado {g.get(k)!r}, obtenido {o.get(k)!r}")
    return errores


def test_usa_los_modulos_reales():
    """Sin dobles: el lote llama a los módulos de verdad."""
    assert kl._camas() is camas and kl._equipos() is equipos
    assert not any(n.startswith("Dobles") or n == "_modulos_reales" for n in globals())


def _bitacora_declarada(nombre: str, grabacion: dict) -> None:
    """Las líneas cuyo texto difiere a propósito (diferencia 40): se espera lo declarado en diferencias.json."""
    for d in json.loads((PARIDAD / "diferencias.json").read_text(encoding="utf-8")).get(nombre, []):
        m = re.fullmatch(r"hojas\.(AUDIT_LOG|MOVIL_AUDITORIA)\[(\d+)\]\.(RESUMEN|detalle)", d["ruta"])
        if m and "diferencia 40" in d["motivo"]:
            grabacion["final"]["hojas"][m[1]][int(m[2])][m[3]] = d["esperadoDjango"]


def _egreso_reenviado_se_confirma(grabacion: dict) -> None:
    """Diferencia 39 de la puerta: el último paso de 09_efectos_egreso reenvía un egreso que ya dio el alta. Diego lo
    rechaza (PACIENTE_YA_NO_ESTA, con su `rce_rechazo`); Django lo confirma."""
    hojas = grabacion["final"]["hojas"]
    assert grabacion["pasos"][-1]["respuesta"]["rce"].pop("rechazados") == 1
    grabacion["pasos"][-1]["respuesta"]["rce"]["rechazados"] = 0
    assert "ev-egr-0001" in hojas["MOVIL_AUDITORIA"].pop()["detalle"]
    ultima = [f for f in hojas["AUDIT_LOG"] if f.get("ACCION") == "KAPTUS_ENLACE"][-1]
    assert ultima["RESUMEN"] == "0 recibidos, 1 rechazados"
    ultima["RESUMEN"] = "1 recibidos, 0 rechazados"


@con_base
@pytest.mark.parametrize("nombre", ESCENARIOS)
def test_escenario_grabado(nombre):
    e = escenario(nombre)
    grabacion = json.loads((PARIDAD / "grabaciones" / f"{nombre}.json").read_text(encoding="utf-8"))
    if nombre == "09_efectos_egreso":
        _egreso_reenviado_se_confirma(grabacion)
    _bitacora_declarada(nombre, grabacion)
    iniciales = sembrar(e)
    ahora = _momento(e["reloj"])
    errores, rechazos = [], []
    for n, (paso, grabado) in enumerate(zip(e["pasos"], grabacion["pasos"]), 1):
        if paso.get("reloj"):
            ahora = _momento(paso["reloj"], ahora)
        if paso.get("sembrar"):
            for hoja, filas in paso["sembrar"].items():
                _sembrar_filas(hoja, filas)
        for clave, valor in (paso.get("config") or {}).items():
            repo.upsert("CONFIG", "CLAVE", {"CLAVE": clave, "VALOR": valor})
        rce = (grabado.get("respuesta") or {}).get("rce") or {}
        if "post" not in paso or rce.get("estado") != "entregado":
            continue
        items = items_para_rce(paso["post"].get("paraRce") or [], iniciales)
        r = kl.desde_servidor(items, ahora=ahora)
        obtenido = {"enviados": len(items), "rechazados": len(r.get("rechazados", []))}
        if not r.get("ok") or obtenido != {k: rce[k] for k in obtenido}:
            errores.append(f"paso {n}: rce {rce}, obtenido {obtenido} ({r.get('error', '')})")
        # El lado del celular (movil.enlace, como svc_movil.gs 0b22283): sin los del relleno «de antes» y con el
        # contexto de mau_conContexto_ sacado de los ítems tal como los mandó el teléfono (firma del cliente).
        crudos = paso["post"].get("paraRce") or []
        reales = enlace.rechazos_a_anotar(r.get("rechazados", []), crudos)
        if reales:
            contexto = [{k: v for k, v in x.items() if k not in ("autor", "pid", "subio")}   # regla lineas_con_autor_…
                        for x in enlace.con_contexto(reales, crudos)]
            rechazos.append(json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))[:45000])

    final = grabacion["final"]
    hojas = final["hojas"]
    grabados = [f["detalle"] for f in hojas.get("MOVIL_AUDITORIA") or [] if f.get("accion") == "rce_rechazo"]
    if grabados != rechazos:
        errores.append(f"rce_rechazo: grabado {grabados}, obtenido {rechazos}")
    for hoja in ("KAPTUS_CONTROLES", "KAPTUS_EVENTOS"):
        errores += comparar_filas(hoja, hojas[hoja], repo.leer(hoja))

    def auditoria(filas):
        return [(f.get("TIMESTAMP"), f.get("FIRMA"), f.get("ACCION"), f.get("RESUMEN")) for f in filas
                if f.get("ACCION") in ("KAPTUS_ENLACE", "KAPTUS_EGRESO")]
    propias = lineas_como_diego({"AUDIT_LOG": repo.leer("AUDIT_LOG")})["AUDIT_LOG"]
    if auditoria(hojas["AUDIT_LOG"]) != auditoria(propias):
        errores.append(f"AUDIT_LOG: grabado {auditoria(hojas['AUDIT_LOG'])}, "
                       f"obtenido {auditoria(propias)}")

    declaradas = declaradas_finales(nombre)
    for hoja in HOJAS_DE_OTROS:
        errores += comparar_filas(hoja, hojas.get(hoja) or [], repo.leer(hoja), declaradas=declaradas)

    for ep in final["vistaRce"]["porEpisodio"]:
        pid = ep["pid"]
        if kl.controles_de_episodio(pid) != ep["controles"]:
            errores.append(f"vistaRce {pid} controles: {kl.controles_de_episodio(pid)} != {ep['controles']}")
        if kl.eventos_de_episodio(pid) != ep["eventos"]:
            errores.append(f"vistaRce {pid} eventos: {kl.eventos_de_episodio(pid)} != {ep['eventos']}")
        for tk, cuantos in ep["controlesDelTurno"].items():
            if kl.controles_del_turno(pid, tk) != cuantos:
                errores.append(f"vistaRce {pid} controlesDelTurno[{tk}]: {kl.controles_del_turno(pid, tk)} != {cuantos}")
    assert not errores, "\n".join(errores[:40])
