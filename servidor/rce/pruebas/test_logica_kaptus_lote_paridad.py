"""Paridad de rce.logica.kaptus_lote con el código real de Diego: siembra cada escenario grabado del oráculo
(`servidor/paridad/movil/escenarios`, con `_comun`), repite el `paraRce` de cada `sincronizar` contra
`desde_servidor` (con la firma por iniciales que pone `mov_conFirmaRce_` y la deduplicación de `mov_reenviarAlRce_`) y
compara con la grabación: conteos y motivos de rechazo de cada paso, `KAPTUS_CONTROLES`, `KAPTUS_EVENTOS`, la
auditoría del enlace, las columnas de cama que escribe el lote y `final.vistaRce`.

Mientras `rce.logica.camas` y `rce.logica.equipos` no existan, sus funciones se reemplazan con los dobles de
`test_logica_kaptus_lote` (mueven y egresan lo mínimo); con los módulos reales se comparan además las hojas que ellos
escriben (cama entera, ventiladores, movimientos, rondas, archivo).

No se reproduce `11_cola_pendientes`: la cola `MOVIL_PENDIENTES_RCE` es de la puerta del celular (`movil/`)."""
import importlib.util
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from rce.logica import kaptus_lote as kl, repo
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_kaptus_lote import Dobles

SCL = ZoneInfo("America/Santiago")
PARIDAD = Path(__file__).resolve().parents[2] / "paridad" / "movil"
ESCENARIOS = ["05_sincronizar_enlace", "06_efectos_via_metas_filtros", "07_efectos_equipos", "08_efectos_traslado",
              "09_efectos_egreso", "10_efectos_anulacion_correccion"]
# Columnas de CAMAS_ESTADO que escribe el propio lote (modo, metas, vía aérea).
COLUMNAS_DEL_LOTE = ["ID_CAMA", "PATIENT_ID", "OCUPADA", "VIA_AEREA", "SOPORTE", "MODO", "FECHA_INICIO_VA",
                     "TS_INICIO_VA", "FECHA_INICIO_SOPORTE", "TS_INICIO_SOPORTE", "TOT_NUMERO", "TOT_CM_LABIO",
                     "TQT_CALIBRE", "METAS_JSON", "TS_METAS", "FASE_JSON", "VA_KAPTUS_JSON"]
HOJAS_DE_OTROS = ["CAMAS_ESTADO", "VENTILADORES", "MOVIMIENTOS_VM", "CHECK_EQUIPOS", "ARCHIVO_PACIENTES"]


def _modulos_reales() -> bool:
    return all(importlib.util.find_spec(f"rce.logica.{m}") is not None for m in ("camas", "equipos"))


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


def comparar_filas(hoja, grabadas, obtenidas, columnas=None) -> list:
    """Diferencias fila por fila (celdas vacías = ausentes; «id» calza con cualquier id)."""
    def limpia(f):
        return {k: v for k, v in f.items() if v != "" and v is not None and (columnas is None or k in columnas)}

    errores = []
    if len(grabadas) != len(obtenidas):
        errores.append(f"{hoja}: {len(grabadas)} filas grabadas, {len(obtenidas)} obtenidas")
    for i, (g, o) in enumerate(zip(grabadas, obtenidas)):
        g, o = limpia(g), limpia(o)
        for k in sorted(set(g) | set(o)):
            if not _calza(g.get(k), o.get(k)):
                errores.append(f"{hoja}[{i}].{k}: grabado {g.get(k)!r}, obtenido {o.get(k)!r}")
    return errores


class DoblesParidad(Dobles):
    def mover_a_cama_vacia(self, desde, hasta, ctx, *, ahora):
        if repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", hasta) is None:
            return {"ok": False, "error": "No existe la cama", "codigo": "NO_ENCONTRADO"}
        return super().mover_a_cama_vacia(desde, hasta, ctx, ahora=ahora)


@pytest.fixture
def modulos(monkeypatch):
    """Los módulos reales si ya existen; si no, los dobles."""
    if _modulos_reales():
        return True
    d = DoblesParidad()
    monkeypatch.setattr(kl, "_camas", lambda: d.camas)
    monkeypatch.setattr(kl, "_equipos", lambda: d.equipos)
    return False


@con_base
@pytest.mark.parametrize("nombre", ESCENARIOS)
def test_escenario_grabado(nombre, modulos):
    e = escenario(nombre)
    grabacion = json.loads((PARIDAD / "grabaciones" / f"{nombre}.json").read_text(encoding="utf-8"))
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
        if r.get("rechazados"):
            rechazos.append(json.dumps(r["rechazados"], ensure_ascii=False, separators=(",", ":"))[:4000])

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
    if auditoria(hojas["AUDIT_LOG"]) != auditoria(repo.leer("AUDIT_LOG")):
        errores.append(f"AUDIT_LOG: grabado {auditoria(hojas['AUDIT_LOG'])}, "
                       f"obtenido {auditoria(repo.leer('AUDIT_LOG'))}")

    if modulos:
        for hoja in HOJAS_DE_OTROS:
            errores += comparar_filas(hoja, hojas.get(hoja) or [], repo.leer(hoja))
    elif nombre not in ("08_efectos_traslado", "09_efectos_egreso"):
        errores += comparar_filas("CAMAS_ESTADO", hojas["CAMAS_ESTADO"], repo.leer("CAMAS_ESTADO"),
                                  COLUMNAS_DEL_LOTE)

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
