"""Las acciones del celular que pasan al RCE, del lado de `svc_movil.gs`: enlace apagado, validación previa, armado
del pedido, traducción de errores (`RCE_<error>`) y filtro de lo que vuelve al teléfono. El lado del RCE está en
`movil/enlace.py` (hoy apagado). Porta `mov_historiasDesdeRce`, `mov_inventarioDesdeRce`, `mov_ubicarEquiposEnRce`,
`mov_ingresoHaciaRce`, `mov_egresoHaciaRce`, `mov_altaEquipoEnRce`, `mov_fichaEquipoEnRce`, `mov_misCamasEnRce` y
`mov_historiaHaciaRce`, en el mismo orden de chequeos (por eso «enlace apagado» va antes que todo)."""
import re
from datetime import datetime

from rce.logica import js
from tens.formato import cortar_utf16, largo_utf16

from . import dotacion, enlace

_RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\b", re.ASCII)
_SOLO_RUT = re.compile(r"^\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\Z", re.ASCII)
_PID = re.compile(r"^[A-Za-z0-9-]{8,64}\Z")
_TS = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}\Z", re.ASCII)
_DIA = re.compile(r"^\d{4}-\d{2}-\d{2}\Z", re.ASCII)
_HORA = re.compile(r"^\d{2}:\d{2}\Z", re.ASCII)
_URL = re.compile(r"^https?://[^\s\"'<>]{3,300}\Z")
_EXAMENES = ("ph", "paco2", "pao2", "hco3", "eb", "sao2", "fio2", "pafi", "lact", "hb", "hto", "leuco", "plaq", "pcr",
             "inr", "k", "na", "glic")
_RESIDENTE = re.compile(r"^R\d\Z", re.ASCII)
_RESIDENTE_CENSO = re.compile(r"^R\d{1,2}\Z", re.ASCII)
APAGADO = {"ok": False, "error": "RCE_ENLACE_APAGADO"}
SIN_NOMBRE = "Sin nombre · cama "  # nombre provisorio del RCE (KAPTUS_SIN_NOMBRE): no es identidad


def _g(d, llave):
    return d.get(llave) if isinstance(d, dict) else None


def _corte(x, n: int) -> str:
    """String(x).slice(0, n)."""
    return cortar_utf16(js.texto(x), n)


def _t(x, n: int) -> str:
    """String(x || "").slice(0, n)."""
    return _corte(js.o(x, ""), n)


def _numero(x):
    """Number(x) de JS; None donde JS da NaN (JSON.stringify lo escribe null)."""
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, (int, float)):
        return x
    if x is None:
        return None  # Number(undefined) es NaN (Number(null) sería 0: la app no manda null aquí)
    if isinstance(x, str):
        s = js.recortar(x)
        if s == "":
            return 0
        try:
            v = float(s) if not s.lower().startswith(("0x", "0b", "0o")) else int(s, 0)
        except ValueError:
            return None
        if v != v or v in (float("inf"), float("-inf")):
            return None
        return int(v) if isinstance(v, float) and v.is_integer() else v
    return None


def _cama(x) -> "int | None":
    n = js.entero(x)
    return n if n is not None and 1 <= n <= 40 else None


def _respuesta_rce(resp) -> "dict | None":
    """El error de una respuesta del RCE como lo devuelve svc_movil, o None si vino bien."""
    if not isinstance(resp, dict):
        return {"ok": False, "error": "RCE_SIN_RESPUESTA"}
    if resp.get("ok") is not True:
        return {"ok": False, "error": "RCE_" + js.texto(js.o(resp.get("error"), "ERROR"))}
    return None


def _lista(x) -> list:
    if isinstance(x, list):
        return x
    if isinstance(x, str):
        return list(x)  # `.length` y `[i]` de un texto recorren sus letras
    return []


# ---------------------------------------------------------------------------

def _pid_por_cama(censo) -> dict:
    """cama → PATIENT_ID según el censo que devolvió el RCE (sin filtrar), para el registro de accesos."""
    out = {}
    for c in _lista(js.o(censo, [])):
        if isinstance(c, dict) and c.get("ocupada") is True and js.verdad(c.get("pid")):
            out.setdefault(_cama(c.get("cama")), js.texto(c.get("pid")))
    return out


def examenes(pid, ahora: datetime) -> dict:
    """mov_examenesDesdeRce: gases y laboratorio de UN episodio, por su pid y nunca por cama. Sin nombre ni RUT."""
    if not enlace.activo():
        return {"ok": True, "tomas": [], "estado": "apagado"}
    pid = js.texto(js.o(pid, ""))
    if not _PID.match(pid):
        return {"ok": False, "error": "SIN_VINCULO"}
    resp = enlace.examenes(pid, ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    tomas = []
    for t in _lista(js.o(resp.get("tomas"), [])):
        if _DIA.match(js.texto(js.o(_g(t, "fecha"), ""))):
            hora, origen = js.texto(js.o(_g(t, "hora"), "")), _g(t, "origen")
            tomas.append({"fecha": t["fecha"], "hora": hora if _HORA.match(hora) else "",
                          "origen": origen if origen in ("lab", "pegado", "evolucion") else "lab",
                          "v": {k: t["v"][k] for k in _EXAMENES if k in t["v"]}})
    return {"ok": True, "tomas": tomas}


def historias(camas, ahora: datetime, entregados: "list | None" = None) -> dict:
    """`entregados`, si se pasa, recibe los episodios cuyo nombre o RUT salen en la respuesta (registro de accesos,
    diseño 6.3); una cama sin episodio en el censo del RCE queda como «cama:N»."""
    if not enlace.activo():
        return {"ok": True, "historias": [], "estado": "apagado"}
    lista = []
    if isinstance(camas, list):
        for c in camas:
            if len(lista) >= 20:
                break
            n = _cama(c)
            if n is not None:
                lista.append(n)
    if not lista:
        return {"ok": True, "historias": []}
    resp = enlace.historias_entrega(lista, ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    out = []
    for h in _lista(js.o(resp.get("historias"), [])):
        h = h if js.verdad(h) else {}
        texto = _t(_g(h, "texto"), 6000)
        if _RUT.search(texto):
            texto = ""
        pend = []
        for p in _lista(js.o(_g(h, "pendientes"), [])):
            if len(pend) >= 8:
                break
            t = _t(p, 140)
            if t and not _RUT.search(t):
                pend.append(t)
        plan = _t(_g(h, "plan"), 400)
        if _RUT.search(plan):
            plan = ""
        if not texto and not pend and not plan:
            continue
        out.append({"cama": _numero(_g(h, "cama")), "texto": texto, "firma": js.texto(js.o(_g(h, "firma"), "")),
                    "fecha": js.texto(js.o(_g(h, "fecha"), "")), "pendientes": pend, "plan": plan})
    pacientes, pid_de = [], (_pid_por_cama(resp.get("censo")) if entregados is not None else {})
    for p in _lista(js.o(resp.get("pacientes"), [])):
        if len(pacientes) >= 20:
            break
        p = p if js.verdad(p) else {}
        nombre = _t(_g(p, "nombre"), 80)
        if _RUT.search(nombre):
            nombre = ""
        rut = js.recortar(js.texto(js.o(_g(p, "rut"), "")))
        if not _SOLO_RUT.match(rut):
            rut = ""
        if not nombre and not rut:
            continue
        edad = js.entero(_g(p, "edad"))
        fila = {"cama": _numero(_g(p, "cama")), "nombre": nombre,
                "edad": edad if edad is not None and 0 <= edad <= 120 else None}
        if rut:
            fila["rut"] = rut
        dx = _t(_g(p, "diagnostico"), 160)
        if dx and not _RUT.search(dx):
            fila["diagnostico"] = dx   # la puerta (`_historias`) lo deja solo a Supervisión
        pacientes.append(fila)
        if entregados is not None:
            entregados.append(pid_de.get(_cama(_g(p, "cama"))) or f"cama:{js.texto(_g(p, 'cama'))}")
    res = {"ok": True, "historias": out}
    if pacientes:
        res["pacientes"] = pacientes
    censo = []

    def ts_ok(x):
        x = js.texto(js.o(x, ""))
        return x if _TS.match(x) else ""

    def dia(x):
        x = js.texto(js.o(x, ""))
        return x if _DIA.match(x) else ""

    for c in _lista(js.o(resp.get("censo"), [])):
        if len(censo) >= 40:
            break
        c = c if js.verdad(c) else {}
        nc = _cama(_g(c, "cama"))
        if nc is None:
            continue
        if _g(c, "ocupada") is not True:
            censo.append({"cama": nc, "ocupada": False})
            continue
        pid = js.texto(js.o(_g(c, "pid"), ""))
        if not _PID.match(pid):
            continue
        edad, talla = js.entero(_g(c, "edad")), js.entero(_g(c, "talla"))
        residente = js.texto(js.o(_g(c, "residente"), ""))
        filtros = _g(c, "filtros") if js.verdad(_g(c, "filtros")) else {}
        censo.append({
            "cama": nc, "ocupada": True, "pid": pid, "ingreso": ts_ok(_g(c, "ingreso")), "va": _t(_g(c, "va"), 12),
            "calibre": _t(_g(c, "calibre"), 6), "cm": _t(_g(c, "cm"), 6), "vaDesde": ts_ok(_g(c, "vaDesde")),
            "sexo": _g(c, "sexo") if _g(c, "sexo") in ("M", "F") else "",
            "talla": talla if talla is not None and 100 <= talla <= 230 else None,
            "edad": edad if edad is not None and 0 <= edad <= 120 else None,
            "filtros": {"hme": dia(_g(filtros, "hme")), "tc": dia(_g(filtros, "tc")), "hepa": dia(_g(filtros, "hepa"))},
            # svc_movil.gs l. 1160-1161 (0b22283): residente a cargo del episodio, o "".
            "residente": residente if _RESIDENTE_CENSO.match(residente) else "",
            **({"faltaRut": True} if _g(c, "faltaRut") is True else {}),   # Django: el aviso «Falta RUT», nunca el RUT
        })
    if censo:
        res["censo"] = censo
    en = resp.get("enlaces") if js.verdad(resp.get("enlaces")) else {}

    def url(u):
        u = js.recortar(js.texto(js.o(u, "")))
        return u if _URL.match(u) else ""

    if url(_g(en, "synapse")) or url(_g(en, "lis")):
        res["enlaces"] = {"synapse": url(_g(en, "synapse")), "lis": url(_g(en, "lis"))}
    return res


def inventario(ahora: datetime) -> dict:
    if not enlace.activo():
        return {"ok": True, "equipos": [], "estado": "apagado"}
    resp = enlace.inventario_equipos(ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    out = []
    for e in _lista(js.o(resp.get("equipos"), [])):
        if len(out) >= 200:
            break
        e = e if js.verdad(e) else {}
        if not js.verdad(_g(e, "nombre")):
            continue
        cama = _g(e, "cama")
        out.append({
            "nombre": _corte(_g(e, "nombre"), 40), "categoria": js.texto(js.o(_g(e, "categoria"), "VM")),
            "ubicacion": js.texto(js.o(_g(e, "ubicacion"), "BODEGA")), "cama": None if cama is None else _numero(cama),
            "enUso": _g(e, "enUso") is True, "estado": js.texto(js.o(_g(e, "estado"), "")),
            "detalle": _t(_g(e, "detalle"), 40), "serie": _t(_g(e, "serie"), 40), "marca": _t(_g(e, "marca"), 40),
            "modelo": _t(_g(e, "modelo"), 40),
        })
    return {"ok": True, "equipos": out}


def ubicar_equipos(correo, movimientos, ahora: datetime) -> dict:
    if not enlace.activo():
        return dict(APAGADO)
    lista = []
    if isinstance(movimientos, list):
        for m in movimientos:
            if len(lista) >= 12:
                break
            m = m if js.verdad(m) else {}
            if not js.verdad(_g(m, "equipo")) or not js.verdad(_g(m, "tipo")):
                continue
            detalle = _g(m, "detalle")
            lista.append({"equipo": _corte(_g(m, "equipo"), 40), "tipo": js.texto(_g(m, "tipo")).upper()[:10],
                          "detalle": "" if detalle is None else _corte(detalle, 40), "enUso": _g(m, "enUso") is True})
    if not lista:
        return {"ok": True, "movidos": 0, "avisos": []}
    resp = enlace.ubicar_equipos({"autor": dotacion.correo_normal(correo), "firma": dotacion.firma_de(correo),
                                  "movimientos": lista}, ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    return {"ok": True, "movidos": _numero(resp.get("movidos")) or 0, "avisos": js.o(resp.get("avisos"), [])}


def _con_firma(cuerpo: dict, correo) -> dict:
    """`if (u) cuerpo.firma = mov_inicialesRce_(u.nombre)`: la firma solo si el correo está en la dotación."""
    u = dotacion.usuario_de(correo)
    if u:
        cuerpo["firma"] = dotacion.iniciales_rce(u["nombre"])
    return cuerpo


def ingreso_rce(correo, datos, ahora: datetime, entregados: "list | None" = None) -> dict:
    """`entregados`, si se pasa, recibe el episodio si la respuesta lleva nombre (no el provisorio) o RUT."""
    if not enlace.activo():
        return dict(APAGADO)
    d = datos if js.verdad(datos) else {}
    n = _cama(_g(d, "cama"))
    if n is None:
        return {"ok": False, "error": "CAMA_INVALIDA"}
    if dotacion.es_medico(correo):
        return {"ok": False, "error": "SOLO_LECTURA"}
    rut = js.recortar(js.texto(js.o(_g(d, "rut"), "")))
    if rut and not _SOLO_RUT.match(rut):
        return {"ok": False, "error": "RUT_INVALIDO"}
    ts = js.texto(js.o(_g(d, "ts"), ""))
    residente = js.texto(js.o(_g(d, "residente"), ""))
    pid, visto = js.texto(js.o(_g(d, "pid"), "")), js.texto(js.o(_g(d, "pidVisto"), ""))
    cuerpo = {
        "autor": dotacion.correo_normal(correo), "cama": n, "ts": ts if _TS.match(ts) else "",
        "via": _t(_g(d, "via"), 10), "soporte": _t(_g(d, "soporte"), 30), "modo": _t(_g(d, "modo"), 30),
        "sexo": _t(_g(d, "sexo"), 1), "talla": _numero(_g(d, "talla")) or "", "edad": _numero(_g(d, "edad")) or "",
        "calibre": _t(_g(d, "calibre"), 6), "fijacionCm": _t(_g(d, "fijacionCm"), 6), "nombre": _t(_g(d, "nombre"), 80),
        "rut": rut, "diagnostico": _t(_g(d, "diagnostico"), 200), "codHospital": _t(_g(d, "codHospital"), 20),
        "residente": residente if _RESIDENTE.match(residente) else "", "pid": pid if _PID.match(pid) else "",
        # Lo que el celular tenía a la vista al abrir el formulario: el pid de la cama o «libre» (pestaña vieja). Diego
        # lo descarta; en una cama ocupada y sin pid ni RUT que calce, el RCE de Django lo exige.
        "pidVisto": visto if visto == "libre" or _PID.match(visto) else "",
    }
    resp = enlace.ingreso_kaptus(_con_firma(cuerpo, correo), ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    p = resp.get("paciente") if js.verdad(resp.get("paciente")) else {}
    pid_r = js.texto(js.o(resp.get("pid"), ""))
    nombre_r, rut_r = _t(_g(p, "nombre"), 80), _t(_g(p, "rut"), 14)
    if entregados is not None and ((nombre_r and not nombre_r.startswith(SIN_NOMBRE)) or rut_r):
        entregados.append(pid_r or f"cama:{n}")
    return {"ok": True, "estado": js.texto(js.o(resp.get("estado"), "")), "pid": pid_r if _PID.match(pid_r) else "",
            "paciente": {"cama": n, "nombre": nombre_r, "edad": _numero(_g(p, "edad")) or None, "rut": rut_r},
            "avisos": js.o(resp.get("avisos"), [])}


def egreso_rce(correo, cama, pid, destino, ahora: datetime) -> dict:
    if not enlace.activo():
        return dict(APAGADO)
    if dotacion.es_medico(correo):
        return {"ok": False, "error": "SOLO_LECTURA"}
    n = _cama(cama)
    pid_t = js.texto(js.o(pid, ""))
    if n is None or not _PID.match(pid_t):
        return {"ok": False, "error": "SIN_VINCULO"}
    if enlace.espera_algo_de(pid_t, n):   # después del alta el RCE lo rechazaría: primero lo suyo, en esta transacción
        enlace.reenviar_al_rce([], ahora)
        if enlace.espera_algo_de(pid_t, n):
            return {"ok": False, "error": "OCUPADO_REINTENTAR"}   # la app deja el alta en su cola y reintenta
    cuerpo = {"autor": dotacion.correo_normal(correo), "cama": n, "pid": pid_t, "destino": _t(destino, 60)}
    resp = enlace.egreso_kaptus(_con_firma(cuerpo, correo), ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    return {"ok": True, "estado": js.texto(js.o(resp.get("estado"), ""))}


def alta_equipo(correo, nombre, categoria, modelo, ahora: datetime) -> dict:
    if not enlace.activo():
        return dict(APAGADO)
    if dotacion.es_medico(correo):
        return {"ok": False, "error": "SOLO_LECTURA"}
    cuerpo = {"autor": dotacion.correo_normal(correo), "nombre": _t(nombre, 40), "categoria": _t(categoria, 10),
              "modelo": _t(modelo, 40)}
    resp = enlace.alta_equipo(_con_firma(cuerpo, correo), ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    return {"ok": True, "estado": js.texto(js.o(resp.get("estado"), "")),
            "equipo": js.texto(js.o(resp.get("equipo"), nombre)), "ubicacion": js.texto(js.o(resp.get("ubicacion"), ""))}


def ficha_equipo(correo, equipo, serie, confirmar, ahora: datetime) -> dict:
    """Como hoy, sin el chequeo de médico (defecto que se porta tal cual, decisión 8)."""
    if not enlace.activo():
        return dict(APAGADO)
    if not js.verdad(equipo):
        return {"ok": False, "error": "FALTA_EQUIPO"}
    cuerpo = {"autor": dotacion.correo_normal(correo), "equipo": _corte(equipo, 40), "confirmar": confirmar is True}
    if isinstance(serie, str):
        cuerpo["serie"] = cortar_utf16(serie, 40)
    resp = enlace.ficha_equipo(_con_firma(cuerpo, correo), ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    return {"ok": True, "equipo": js.texto(js.o(resp.get("equipo"), equipo)),
            "serie": js.texto(js.o(resp.get("serie"), "")), "confirmado": resp.get("confirmado") is True}


def mis_camas(correo, camas, ahora: datetime) -> dict:
    if not enlace.activo():
        return dict(APAGADO)
    lista = []
    if isinstance(camas, list):
        for c in camas:
            if len(lista) >= 30:
                break
            n = js.entero(c)
            if n is not None and 0 < n <= 40 and n not in lista:
                lista.append(n)
    resp = enlace.mis_camas({"autor": dotacion.correo_normal(correo), "firma": dotacion.firma_de(correo),
                             "camas": lista}, ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    return {"ok": True, "firma": js.texto(js.o(resp.get("firma"), "")), "turno": js.texto(js.o(resp.get("turno"), ""))}


def guardar_historia(correo, cama, texto, ahora: datetime, pid=None) -> dict:
    """Como hoy: sin chequeo de médico y con el tope de 1000 (defectos que se portan tal cual, decisión 8). `pid`
    es el del paciente que el celular tenía a la vista al abrir el editor; el RCE lo compara con el de la cama y
    rechaza OTRO_PACIENTE_EN_CAMA (pestaña vieja). Diferencia con Diego: sin pid responde SIN_VINCULO y no guarda."""
    if not enlace.activo():
        return dict(APAGADO)
    n = js.entero(cama)
    if n is None or not 0 < n <= 40:
        return {"ok": False, "error": "CAMA_INVALIDA"}
    t = js.recortar(_RUT.sub("", js.texto(js.o(texto, ""))))
    if not t:
        return {"ok": False, "error": "HISTORIA_VACIA"}
    if largo_utf16(t) > 1000:
        return {"ok": False, "error": "HISTORIA_LARGA"}
    pid_t = js.recortar(js.texto(js.o(pid, "")))
    if not _PID.match(pid_t):   # sin pid, en blanco o sin forma de pid: no se sabe de quién es la historia
        return {"ok": False, "error": "SIN_VINCULO"}
    cuerpo = {"autor": dotacion.correo_normal(correo), "firma": dotacion.firma_de(correo), "cama": n, "texto": t,
              "pid": pid_t}
    resp = enlace.guardar_historia(cuerpo, ahora)
    error = _respuesta_rce(resp)
    if error:
        return error
    return {"ok": True, "cama": n, "texto": _t(resp.get("texto"), 1000), "firma": js.texto(js.o(resp.get("firma"), "")),
            "fecha": js.texto(js.o(resp.get("fecha"), ""))}
