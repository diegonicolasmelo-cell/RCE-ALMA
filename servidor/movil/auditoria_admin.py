"""🛡️ Auditoría en Kaptus para administradores: porta `mau_leer` de svc_movil_auditoria.gs (RCE-KINE 0b22283,
l. 104-174) con sus ayudantes (`mau_ts_`, `mau_ms_`, `mau_ultimas_`, `mau_resumenItem_`, `mau_listaDe_`,
`mau_detalleCorto_`).

Solo LEE (y deja `auditoria_vista` en MOVIL_AUDITORIA, como Diego). Candado: el PASE del login y la marca «admin»
vigente en la dotación (`movil.pases.sesion_admin`); si no, NO_AUTORIZADO. Junta, de los últimos 7 días:
lo del celular que no llegó al RCE y lo que espera (cola), los rechazos por vínculo cama ↔ paciente, las
desvinculaciones y reconexiones de VM que sí llegaron, claves mal escritas, cambios de Coordinación, limpiezas y llaves,
y el registro completo (celular + RCE, a lo más 1500). Topes de Diego: 6000 filas desde el final de cada hoja (3000 de
KAPTUS_EVENTOS).

Diferencia deliberada (servidor/LEEME.md): en las filas del RCE (AUDIT_LOG) `detalle` va vacío. Diego entrega los
primeros 160 caracteres de RESUMEN, y RESUMEN es columna de identidad (se guarda cifrada entera: Diego deja ahí el
nombre y el RUT en LIMPIAR_CAMA_ARCHIVA y COORD_CORRIGE_FICHA, entre otras). Las demás columnas son las de Diego."""
import re
from datetime import datetime, timedelta, timezone

from django.db.models import Q

from rce import esquema
from rce.enrutador import ALIAS
from rce.logica import fechas, js, repo
from tens.formato import cortar_utf16, iso, leer_iso

from . import auditoria, pases, rastro

DIAS = 7
MAX_FILAS = 6000
MAX_EVENTOS = 3000
MAX_REGISTRO = 1500
MOTIVOS_VINCULO = frozenset(("PACIENTE_YA_NO_ESTA", "CAMA_VACIA", "ANTES_DEL_INGRESO", "CAMA_INVALIDA"))
EVENTOS_VM = frozenset(("DESVINCULACION", "RECONEXION"))
_CAMBIOS = re.compile(r"^limpieza|^llaves|^referencia_purgada")
RUTINA_RCE = ("KAPTUS_REGISTROS", "KAPTUS_UBICAR_DETALLE")
RUTINA = frozenset((*rastro.RUTINA, *RUTINA_RCE))
_LISTAS = ("rce_rechazo", "rce_perdido", "rce_sin_candado")
_SOLO_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")
_LOCAL = re.compile(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3})\d*)?)?")


def _ts(x) -> str:
    """mau_ts_: una celda Date como ISO; si no, el texto recortado."""
    if isinstance(x, datetime):
        return iso(x if x.tzinfo else x.replace(tzinfo=timezone.utc))
    return js.recortar(js.texto("" if x is None else x))


def _momento(t) -> "datetime | None":
    """mau_ms_: ISO con zona; si no, «yyyy-MM-dd» (UTC, como Date.parse) o «yyyy-MM-dd[ T]HH:mm[:ss]» en hora de
    Santiago. None donde Date.parse da NaN."""
    s = js.texto(js.o(t, ""))
    if not s:
        return None
    if re.search(r"[zZ]$|[+-]\d\d:?\d\d$", s):
        return leer_iso(s)
    s = s.replace(" ", "T", 1)
    try:
        if _SOLO_FECHA.fullmatch(s):
            return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
        m = _LOCAL.fullmatch(s)
        if not m:
            return None
        a, me, d, h, mi, se, ms = m.groups()
        return datetime(int(a), int(me), int(d), int(h), int(mi), int(se or 0), int((ms or "0").ljust(3, "0")) * 1000,
                        tzinfo=fechas.zona())
    except ValueError:
        return None


def _vigente(t, corte: datetime) -> bool:
    """`!(mau_ms_(t) >= corte)` descarta: NaN también."""
    m = _momento(t)
    return m is not None and m >= corte


def _s(v) -> str:
    return js.texto(js.o(v, ""))


def resumen_item(it, id_, motivo=None) -> dict:
    """mau_resumenItem_: lo mínimo para ubicar un registro del celular (nada clínico)."""
    it = it if isinstance(it, dict) else {}
    o = {"id": _s(js.o(id_, it.get("id"), "")), "cama": js.texto(it["cama"]) if "cama" in it else "",
         "tipo": _s(it.get("tipo")), "evento": _s(it.get("evento")), "hora": _s(it.get("horaToma")),
         "firma": _s(it.get("firma"))}
    if js.verdad(motivo):
        o["motivo"] = js.texto(motivo)
    if js.verdad(it.get("relleno")):
        o["relleno"] = True
    return o


def lista_de(texto) -> "list | None":
    """mau_listaDe_: la lista JSON desde el primer «[» del detalle; [] si no hay; None si no se puede leer."""
    s = js.texto(js.o(texto, ""))
    i = s.find("[")
    if i < 0:
        return []
    try:
        v = js.parse(s[i:])
    except (ValueError, TypeError, RecursionError):
        return None
    return v if isinstance(v, list) else []


def detalle_corto(accion: str, detalle) -> str:
    """mau_detalleCorto_."""
    s = js.texto(js.o(detalle, ""))
    if accion in _LISTAS:
        lista = lista_de(s)
        if lista is None:
            return "(detalle demasiado largo)"
        return f"{len(lista)} registro" + ("" if len(lista) == 1 else "s")
    return cortar_utf16(s, 160)


def _ultimas(hoja: str, columna: str, rutina: tuple) -> list:
    """Las últimas filas de la hoja; las líneas de rutina (Django; Diego no las tiene) tienen su propio tope, para que no
    saquen de la ventana un rechazo o un cambio de Coordinación."""
    es_rutina = Q(**{esquema.hoja(hoja).columna(columna).atributo + "__in": rutina})
    return repo.ultimas(hoja, MAX_FILAS, filtro=~es_rutina) + repo.ultimas(hoja, MAX_REGISTRO, filtro=es_rutina)


def _de(x, clave):
    """`x && x[clave]`."""
    if not js.verdad(x):
        return x
    return x.get(clave) if isinstance(x, dict) else None


def leer(pase, ahora: datetime) -> dict:
    ses = pases.sesion_admin(pase, ahora)
    if ses is None:
        return dict(pases.NO_AUTORIZADO)
    auditoria.registrar(ahora, ses["correo"], "auditoria_vista", "")
    corte = ahora.astimezone(timezone.utc) - timedelta(days=DIAS)   # Date.now() - 7 × 86 400 000 ms
    no_llego, vinculo, en_espera, identidad, claves, cambios, vm, registro = [], [], [], [], [], [], [], []

    # 1 · Auditoría del celular
    for f in _ultimas("MOVIL_AUDITORIA", "accion", rastro.RUTINA):
        ts = _ts(f.get("registradoEn", ""))
        if not _vigente(ts, corte):
            continue
        quien = _s(js.o(f.get("usuario"), f.get("rut"), ""))
        accion = _s(f.get("accion"))
        detalle = _s(f.get("detalle"))
        registro.append({"ts": ts, "fuente": "celular", "quien": quien, "accion": accion,
                         "detalle": detalle_corto(accion, detalle)})
        if accion in ("rce_rechazo", "rce_perdido"):
            perdido = accion == "rce_perdido"
            lista = lista_de(detalle)
            if lista is None:
                no_llego.append({"ts": ts, "motivo": "VENCIDO" if perdido else "RECHAZADO", "cama": "", "tipo": "",
                                 "evento": "", "hora": "", "firma": "", "id": "", "incompleto": True})
                continue
            for x in lista:
                r = resumen_item(x, _de(x, "id"), "VENCIDO" if perdido else js.o(_de(x, "motivo"), "RECHAZADO"))
                r["ts"] = ts
                (vinculo if r.get("motivo") in MOTIVOS_VINCULO else no_llego).append(r)
        elif accion == "rechazo_identidad":
            identidad.append({"ts": ts, "quien": quien, "campos": cortar_utf16(detalle, 200)})
        elif accion == "login_fallido":
            claves.append({"ts": ts, "quien": quien})
        elif _CAMBIOS.search(accion):
            cambios.append({"ts": ts, "fuente": "celular", "quien": quien, "accion": accion,
                            "detalle": cortar_utf16(detalle, 200)})

    # 2 · Lo que espera entrega al RCE (la cola MOVIL_PENDIENTES_RCE vive en rce.PendienteRce)
    from rce.models import PendienteRce
    cola = list(PendienteRce.objects.using(ALIAS).order_by("-id").values_list("id_item", "creado", "json")[:MAX_FILAS])
    for id_item, creado, texto in reversed(cola):
        try:
            it = js.parse(js.texto(js.o(texto, "null")))
        except (ValueError, TypeError, RecursionError):
            it = None
        r = resumen_item(it, id_item)
        r["creado"] = _ts(creado)
        en_espera.append(r)

    # 3 · Registro del RCE (PC): cambios de Coordinación. RESUMEN no sale (identidad): ver el docstring.
    for f in _ultimas("AUDIT_LOG", "ACCION", RUTINA_RCE):
        ts = _ts(f.get("TIMESTAMP"))
        if not _vigente(ts, corte):
            continue
        accion = _s(f.get("ACCION"))
        fila = {"ts": ts, "fuente": "rce", "quien": _s(js.o(f.get("FIRMA"), f.get("USUARIO_EMAIL"), "")),
                "accion": accion, "detalle": "", "entidad": _s(f.get("ID_ENTIDAD"))}
        registro.append(fila)
        if accion.startswith("COORD_"):
            cambios.append(fila)

    # 4 · Desvinculaciones y reconexiones de VM que llegaron del celular
    for f in repo.ultimas("KAPTUS_EVENTOS", MAX_EVENTOS):
        cod = _s(f.get("CODIGO")).upper()
        if cod not in EVENTOS_VM:
            continue
        rec = _ts(f.get("RECIBIDO_EN"))
        fecha = cortar_utf16(_ts(f.get("FECHA")), 10)
        if not _vigente(js.o(rec, fecha), corte):
            continue
        vm.append({"cama": _s(f.get("ID_CAMA")), "episodio": _s(f.get("PATIENT_ID")), "codigo": cod, "fecha": fecha,
                   "hora": _s(f.get("HORA")), "firma": _s(f.get("FIRMA")), "estado": _s(f.get("ESTADO")),
                   "recibido": rec})

    def clave(x):
        return js.texto(js.o(x.get("ts"), x.get("creado"), x.get("recibido"), "")).encode("utf-16-be", "surrogatepass")

    # La rutina ocupa solo lo que dejan libre las demás: no acorta los días que se alcanzan a ver.
    registro.sort(key=clave, reverse=True)
    rutina = [f for f in registro if f["accion"] in RUTINA]
    otras = [f for f in registro if f["accion"] not in RUTINA][:MAX_REGISTRO]
    registro = otras + rutina[:MAX_REGISTRO - len(otras)]
    for lista in (no_llego, vinculo, en_espera, identidad, claves, cambios, vm, registro):
        lista.sort(key=clave, reverse=True)   # lo más nuevo primero; estable, como Array.prototype.sort
    return {"ok": True, "dias": DIAS, "generado": iso(ahora), "noLlego": no_llego, "vinculo": vinculo,
            "enEspera": en_espera, "identidad": identidad, "claves": claves, "cambios": cambios, "vm": vm,
            "registro": registro}

