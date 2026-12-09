"""Pertenencias (R27–R35): porta tensPertenenciasRecibir y tensPertenenciasVisibles de Logica.gs.

`recibir` corre dentro de `sincronizar` (bajo el mismo candado y en la misma transacción, después de los
registros, como en tensSincronizar). Idempotente por `id`. Los rechazos y su orden son los de Logica.gs:
FORMATO, PACIENTE, CERRADA, VERSION, LARGO, RUT, EGRESADO, SIN_LISTA, EN_CENSO, LISTA_DISTINTA.

Diferencias de borde (ver servidor/LEEME.md, «Discrepancias plan vs Logica.gs», viñeta «Pertenencias»):
- `escritoEn` se lee con `leer_iso` (ISO con zona); lo que `Date.parse` aceptaría en otra forma es FORMATO.
- Un texto, `recibe` o `a` con NUL o un sustituto UTF-16 suelto, que Logica.gs guardaría, es FORMATO (como en
  los registros); el `id` igual (sincronizar._id_valido).
- `autor` se corta a 60 unidades UTF-16 sin dejar medio par sustituto.
- `ids` y `porPid` son diccionarios de Python: un id como «constructor» no choca con el prototipo de un objeto JS.

Privacidad: la respuesta a los teléfonos nunca lleva `correo`; el texto libre se rechaza con RUT exactamente como
tensPareceRut, ni más ni menos.
"""
import json
from datetime import datetime

from django.db.models import Max

from tens.formato import cabe_en_la_base, cortar_utf16, iso, largo_utf16, leer_iso, numero_json, recortar_js
from tens.logica import pertenencias as reglas
from tens.models import Auditoria, Pertenencia
from tens.servicio import acceso

LARGO_ID = 64
LARGO_AUTOR = 60


def _como_hoja(f: Pertenencia) -> dict:
    """La fila como la tiene tensPertEstado (las claves que usa)."""
    return {"id": f.id, "pid": f.pid, "version": f.version, "tipo": f.tipo, "texto": f.texto, "cerrada": f.cerrada}


def _id_valido(b: object) -> "str | None":
    from tens.servicio.sincronizar import _id_valido
    return _id_valido(b)


def _id_rechazado(b: object) -> str:
    from tens.servicio.sincronizar import _id_rechazado
    return _id_rechazado(b)


def _texto_corto(v: object) -> bool:
    """typeof v === "string" && v && v.length <= 64"""
    return isinstance(v, str) and bool(v) and largo_utf16(v) <= LARGO_ID


def recibir(entrantes: list, persona, censo_por_pid: dict, ahora: datetime) -> dict:
    """tensPertenenciasRecibir. `censo_por_pid`: {pid: Paciente} (toda la copia del censo, como en Logica.gs).
    Debe llamarse dentro del candado. → {aceptados: [id], rechazados: [{id, motivo}]}."""
    pedidos = [i for i in (_id_valido(b) for b in entrantes) if i is not None]
    ids = set(Pertenencia.objects.filter(id__in=pedidos).values_list("id", flat=True)) if pedidos else set()
    pids = {b["pid"] for b in entrantes
            if isinstance(b, dict) and isinstance(b.get("pid"), str) and b["pid"] in censo_por_pid}
    por_pid: dict = {}
    for f in Pertenencia.objects.filter(pid__in=pids).order_by("orden") if pids else []:
        por_pid.setdefault(f.pid, []).append(_como_hoja(f))

    correo = acceso.normalizar_correo(persona.correo)
    autor = cortar_utf16(recortar_js(str(persona.nombre or "")), LARGO_AUTOR) or correo
    aceptados, rechazados, nuevas = [], [], []

    for b in entrantes:
        id = _id_valido(b)
        if id is None:
            rechazados.append({"id": _id_rechazado(b), "motivo": "FORMATO"})
            continue
        if id in ids:
            aceptados.append(id)
            continue

        def rechazar(motivo):
            rechazados.append({"id": id, "motivo": motivo})

        pid = b.get("pid")
        tipo = b.get("tipo")
        if not _texto_corto(pid) or tipo not in ("VERSION", "ENTREGA"):
            rechazar("FORMATO")
            continue
        escrito = leer_iso(b.get("escritoEn")) if isinstance(b.get("escritoEn"), str) else None
        previo = b.get("previo")
        if escrito is None or (previo is not None and (not isinstance(previo, str) or largo_utf16(previo) > LARGO_ID)):
            rechazar("FORMATO")
            continue
        escrito = acceso.a_ms(escrito)  # Date.parse da milisegundos
        pac = censo_por_pid.get(pid)
        if pac is None or not reglas.en_vista(pac.ocupando, pac.visto_en, ahora):
            rechazar("PACIENTE")
            continue
        estado = reglas.estado(por_pid.get(pid))
        if estado["cerrada"]:
            rechazar("CERRADA")
            continue
        if previo != (estado["ultimo"]["id"] if estado["ultimo"] else None):
            rechazar("VERSION")
            continue

        fila = {"id": id, "pid": pid, "cama": pac.cama, "version": estado["version"] + 1, "tipo": tipo, "texto": "",
                "entrega": "", "recibe": "", "anticipada": False, "cerrada": False, "previo": previo,
                "autor": autor, "correo": correo, "escrito_en": escrito, "en": ahora}
        if tipo == "VERSION":
            if not isinstance(b.get("texto"), str):
                rechazar("FORMATO")
                continue
            texto = reglas.limpiar_texto(b["texto"])
            if largo_utf16(texto) > reglas.TEXTO_MAX or reglas.lineas(texto) > reglas.LINEAS_MAX:
                rechazar("LARGO")
                continue
            if reglas.parece_rut(texto):
                rechazar("RUT")
                continue
            # Se escribe mientras el paciente está; una versión escrita después de su salida no entra (R30).
            if not pac.ocupando and escrito > pac.visto_en:
                rechazar("EGRESADO")
                continue
            if not cabe_en_la_base(texto):
                rechazar("FORMATO")
                continue
            fila["texto"] = texto
        else:
            if estado["vigente"] is None:
                rechazar("SIN_LISTA")
                continue
            anticipada = b.get("anticipada") is True
            if pac.ocupando and not anticipada:
                rechazar("EN_CENSO")
                continue
            e = reglas.entrega(b, estado["vigente"]["texto"])
            if "error" in e:
                rechazar(e["error"])
                continue
            if not cabe_en_la_base(e["recibe"]) or not all(cabe_en_la_base(x["a"]) for x in e["items"]):
                rechazar("FORMATO")
                continue
            fila["texto"] = estado["vigente"]["texto"]
            fila["entrega"] = reglas.entrega_json(e["items"])
            fila["recibe"] = e["recibe"]
            fila["anticipada"] = anticipada and bool(pac.ocupando)
            fila["cerrada"] = True
        nuevas.append(fila)
        ids.add(id)
        por_pid.setdefault(pid, []).append(fila)
        aceptados.append(id)

    if nuevas:
        base = (Pertenencia.objects.aggregate(m=Max("orden"))["m"] or 0) + 1
        Pertenencia.objects.bulk_create([Pertenencia(orden=base + i, **f) for i, f in enumerate(nuevas)])
        Auditoria.objects.bulk_create([
            Auditoria(en=ahora, quien=correo,
                      accion="pertenencias_entrega" if f["tipo"] == "ENTREGA" else "pertenencias_version",
                      detalle=f'{f["pid"]} v{f["version"]}')
            for f in nuevas])
    return {"aceptados": aceptados, "rechazados": rechazados}


def _clave_js(texto: str) -> bytes:
    """Orden de `<` entre textos en JS: por unidades UTF-16."""
    return texto.encode("utf-16-be", "surrogatepass")


def _entrega(f: Pertenencia) -> list:
    if not f.entrega:
        return []
    try:
        lista = json.loads(f.entrega)
    except ValueError:
        return []
    return lista if isinstance(lista, list) else []


def visibles(pacientes: list) -> list:
    """tensPertenenciasVisibles: filas de los pacientes visibles (los de `sincronizar`), sin el correo del autor,
    ordenadas por pid (como `<` de JS) y luego por versión."""
    pids = {p["pid"] for p in pacientes}
    filas = list(Pertenencia.objects.filter(pid__in=pids).order_by("orden")) if pids else []
    salida = [{
        "id": f.id, "pid": f.pid, "cama": numero_json(f.cama), "version": f.version or 0, "tipo": f.tipo,
        "texto": f.texto or "", "entrega": _entrega(f), "recibe": f.recibe or None, "anticipada": f.anticipada is True,
        "cerrada": f.cerrada is True, "previo": f.previo or None, "autor": f.autor or "", "escritoEn": iso(f.escrito_en),
        "en": iso(f.en),
    } for f in filas]
    salida.sort(key=lambda x: (_clave_js(x["pid"]), x["version"]))  # estable: a igual versión, orden de la hoja
    return salida


def fila_hoja(f: Pertenencia) -> dict:
    """Las 15 columnas de tensColumnas().PERTENENCIAS, en ese orden y con el correo (solo para ensayo/coordinación,
    nunca para los teléfonos)."""
    return {
        "id": f.id, "pid": f.pid, "cama": numero_json(f.cama), "version": f.version, "tipo": f.tipo, "texto": f.texto,
        "entrega": f.entrega, "recibe": f.recibe, "anticipada": f.anticipada, "cerrada": f.cerrada,
        "previo": f.previo, "autor": f.autor, "correo": f.correo, "escritoEn": iso(f.escrito_en), "en": iso(f.en),
    }


def todas() -> list:
    """Todas las filas de PERTENENCIAS en orden de llegada (como la hoja), con correo. Para GET /_ensayo/pertenencias."""
    return [fila_hoja(f) for f in Pertenencia.objects.order_by("orden")]
