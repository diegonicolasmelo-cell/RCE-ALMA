"""Camas y pacientes de la pantalla (familia 2c de la etapa 4): lo que faltaba de `v2/svc_camas.gs` después del
bloque 1 (`desegresarPaciente`, `intercambiarCamas`, `limpiarCama`, `obtenerArchivados`, `buscarPacientes`,
`episodiosPorRut`), `guardarMetasCama` de svc_kaptus.gs y `confirmarDispositivos` de svc_eventos.gs. Commit de Diego
499358a. Las convenciones son las de `camas.py` (de donde salen ingreso, alta, traslado a cama vacía, identificación,
historia de entrega y las lecturas de cama, ya portadas en el bloque 1 y en 2a).

Nombre y RUT viven cifrados en la base; aquí no van a logs ni a mensajes de error. Lo que sí escribe Diego en
AUDIT_LOG (el nombre en LIMPIAR_CAMA_ARCHIVA) se porta tal cual y queda en la lista de defectos de servidor/LEEME.md."""
import re
import unicodedata

from rce import esquema

from . import auditoria, config, fechas, js, repo
from .camas import (NO_ENCONTRADO, VALIDACION, _archivar_evoluciones_de_cama, _reetiquetar_episodio_a_cama,
                    _sincronizar_timeline_cama, agregar_hito_interno, buscar_completa, con_candado, err,
                    leer_todos, limpiar_cama_interno, ok, rut_normal, s, sin_acentos)

_ISO = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}")
_FECHA = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_CAMA = re.compile(r"^(?:cama\s*)?([0-9]{1,2})$")
_RUT_Q = re.compile(r"^[0-9.]{6,}-?[0-9kK]$")
_EVENTO_DISPS = ("DISP_HME_FECHA", "DISP_HEPA_FECHA", "DISP_TC_FECHA")   # _EVENTO_DISPS de svc_eventos.gs


def _iso(v) -> str:
    """`v => /^\\d{4}-\\d{2}-\\d{2}/.test(String(v||'')) ? s.slice(0,10) : s` (una fecha de la base sale ISO)."""
    t = s(v) if not hasattr(v, "strftime") else v.strftime("%Y-%m-%d")
    return t[:10] if _ISO.match(t) else t


def _clave_locale(texto) -> tuple:
    """Aproxima `localeCompare` (ICU, sin `numeric`): signos < dígitos < letras (sin acentos ni mayúsculas); empates
    por acentos y luego minúsculas primero."""
    t = js.texto(texto)
    primaria = []
    for ch in t:
        base = re.sub("[̀-ͯ]", "", unicodedata.normalize("NFD", ch)).lower() or ch
        primaria.append((2 if base.isalpha() else 1 if base.isdigit() else 0, base))
    return (primaria, unicodedata.normalize("NFD", t).lower(), t.swapcase())


def _numero_js(x) -> float:
    """Number(x) de JS para lo que llega de un JSON (texto, número, booleano)."""
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    if isinstance(x, (int, float)):
        return float(x)
    t = js.recortar(js.texto(x))
    if t == "":
        return 0.0
    try:
        return float(int(t, 16)) if t.lower().startswith("0x") else float(t)
    except ValueError:
        return float("nan")


def _slice(lista: list, fin) -> list:
    """`lista.slice(0, fin)` de JS (fin se convierte a entero; negativo cuenta desde el final)."""
    n = _numero_js(fin)
    if n != n:
        return []
    n = int(n)
    return lista[:n] if n >= 0 else lista[:max(len(lista) + n, 0)]


# ---------------------------------------------------------------------------
# Lecturas: archivados, buscador y RUT previo
# ---------------------------------------------------------------------------

def obtener_archivados(params, *, ahora) -> dict:
    """obtenerArchivados: los egresos del más reciente al más antiguo, con filtros desde/hasta/q/limite."""
    try:
        params = params if isinstance(params, dict) else {}
        hoy = fechas.hoy(ahora)
        filas = []
        for a in leer_todos("ARCHIVO_PACIENTES"):
            filas.append({
                "id": a["ID_ARCHIVO"], "patientId": a["PATIENT_ID"], "cama": s(a["CAMA_ORIGEN"]),
                "cod": a["COD_PACIENTE"], "nombre": a["NOMBRE"], "edad": a["EDAD"], "sexo": a["SEXO"],
                "diagnostico": a["DIAGNOSTICO"], "diagRem": a["DIAG_REM"],
                "fIngreso": _iso(a["FECHA_INGRESO"]), "fEgreso": _iso(a["FECHA_EGRESO"]),
                "dias": a["DIAS_TOTAL"], "diasVM": a["DIAS_VM_TOTAL"], "diasVA": a["DIAS_VA_TOTAL"],
                "motivo": a["MOTIVO_EGRESO"], "destino": a["DESTINO_EGRESO"],
                "ktr": a["KTR_TOTAL"], "turnosVM": a["TURNOS_VM"], "turnosKTM": a["TURNOS_KTM"],
                "turnosKTMC": a["TURNOS_KTMC"],
                "extubOk": config.es_verdadero(a["EXTUBACION_OK"]), "reintub": config.es_verdadero(a["REINTUBACION"]),
                "barthelIn": a["BARTHEL_INGRESO"], "barthelEg": a["BARTHEL_EGRESO"],
                "mrc": a["MRC_SS_EGRESO"], "fss": a["FSS_EGRESO"], "dinamo": a["DINAMO_EGRESO"], "cpax": a["CPAX_EGRESO"],
                "dauci": config.es_verdadero(a["DAUCI"]), "faseFinal": a["FASE_FINAL"],
                "firma": a["FIRMA_RESPONSABLE"], "obs": a["OBSERVACIONES"],
                "deshacible": _iso(a["FECHA_EGRESO"]) == hoy and s(a.get("DESEGRESO_JSON")) != "",
            })
        if js.verdad(params.get("desde")):
            filas = [r for r in filas if not js.menor(js.texto(r["fEgreso"]), js.texto(params["desde"]))]
        if js.verdad(params.get("hasta")):
            filas = [r for r in filas if not js.menor(js.texto(params["hasta"]), js.texto(r["fEgreso"]))]
        if js.verdad(params.get("q")):
            q = js.texto(params["q"]).lower()
            filas = [r for r in filas
                     if q in " ".join(_txt(r[k]) for k in ("nombre", "cod", "diagnostico", "diagRem")).lower()]
        filas.sort(key=lambda r: (_clave_locale(r["fEgreso"]), _clave_locale(r["id"])), reverse=True)
        return ok(_slice(filas, params["limite"]) if js.verdad(params.get("limite")) else filas)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerArchivados: {type(e).__name__}")


def _txt(v) -> str:
    """Un valor dentro de `[...].join(' ')`: null y undefined quedan vacíos."""
    return "" if v is None else js.texto(v)


def buscar_pacientes(q, *, ahora) -> dict:
    """buscarPacientes: activos (por cama) y egresados (del más reciente), tope 20; por nombre, código, diagnóstico,
    cama («cama 10» / «10») o RUT, sin acentos ni mayúsculas y con las palabras en cualquier orden."""
    try:
        crudo = js.recortar(s(q))
        t = sin_acentos(crudo).lower()
        if len(t) < 2:
            return ok([])
        m_cama = _CAMA.match(t)
        q_rut = rut_normal(q) if _RUT_Q.match(crudo) else ""
        palabras = [p for p in t.split() if len(p) >= 2]

        def casa(heno) -> bool:
            h = sin_acentos(s(heno)).lower()
            if not palabras:
                return t in h
            return all(p in h for p in palabras)

        def coincide(o) -> bool:
            if q_rut and js.verdad(o.get("RUT")) and rut_normal(o["RUT"]) == q_rut:
                return True
            return casa(o.get("NOMBRE")) or casa(o.get("COD_PACIENTE")) or casa(o.get("DIAGNOSTICO"))

        activos, egresados = [], []
        for c in leer_todos("CAMAS_ESTADO"):
            if not config.es_verdadero(c["OCUPADA"]):
                continue
            if (m_cama and js.recortar(js.texto(c["ID_CAMA"])) == m_cama[1]) or coincide(c):
                activos.append({"tipo": "activo", "patientId": js.o(c["PATIENT_ID"], ""), "cama": js.texto(c["ID_CAMA"]),
                                "nombre": c["NOMBRE"], "cod": c["COD_PACIENTE"], "edad": c["EDAD"], "dx": c["DIAGNOSTICO"],
                                "fIngreso": _iso(c["FECHA_INGRESO"]), "fEgreso": ""})
        for a in leer_todos("ARCHIVO_PACIENTES"):
            if (m_cama and js.recortar(js.texto(a["CAMA_ORIGEN"])) == m_cama[1]) or coincide(a):
                egresados.append({"tipo": "egresado", "patientId": js.o(a["PATIENT_ID"], ""), "cama": s(a["CAMA_ORIGEN"]),
                                  "nombre": a["NOMBRE"], "cod": a["COD_PACIENTE"], "edad": a["EDAD"],
                                  "dx": a["DIAGNOSTICO"], "fIngreso": _iso(a["FECHA_INGRESO"]),
                                  "fEgreso": _iso(a["FECHA_EGRESO"])})
        activos.sort(key=lambda r: js.entero(r["cama"]) or 0)
        egresados.sort(key=lambda r: _clave_locale(r["fEgreso"]), reverse=True)
        return ok((activos + egresados)[:20])
    except Exception as e:  # noqa: BLE001
        return err(f"buscarPacientes: {type(e).__name__}")


def episodios_por_rut(rut, entregados: "list | None" = None) -> dict:
    """episodiosPorRut: los episodios (activos y del archivo) de un RUT, del ingreso más nuevo al más viejo.
    `entregados` recibe el PATIENT_ID de cada episodio devuelto (la respuesta trae su nombre)."""
    r = rut_normal(rut)
    if not r:
        return ok({"episodios": []})
    eps = []
    for c in leer_todos("CAMAS_ESTADO"):
        if config.es_verdadero(c["OCUPADA"]) and rut_normal(c["RUT"]) == r:
            eps.append(({"tipo": "activo", "idCama": js.texto(c["ID_CAMA"]), "fechaIngreso": _iso_crudo(c["FECHA_INGRESO"]),
                         "nombre": s(c["NOMBRE"])}, c))
    for a in leer_todos("ARCHIVO_PACIENTES"):
        if rut_normal(a["RUT"]) == r:
            eps.append(({"tipo": "egresado", "idCama": s(a["CAMA_ORIGEN"]), "fechaIngreso": _iso_crudo(a["FECHA_INGRESO"]),
                         "fechaEgreso": _iso_crudo(a["FECHA_EGRESO"]), "motivo": s(a["MOTIVO_EGRESO"]),
                         "nombre": s(a["NOMBRE"])}, a))
    eps.sort(key=lambda e: _clave_locale(e[0]["fechaIngreso"]), reverse=True)
    if entregados is not None:
        for _, fila in eps:
            entregados.append(s(fila.get("PATIENT_ID")) or f"sin-pid:rut:{s(fila.get('ID_CAMA') or fila.get('CAMA_ORIGEN'))}")
    return ok({"episodios": [e for e, _ in eps]})


def _iso_crudo(v) -> str:
    """`String(v || '')` (una fecha de la base sale ISO, como la entrega la planilla)."""
    return v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else s(v)


# ---------------------------------------------------------------------------
# Deshacer un egreso del mismo día
# ---------------------------------------------------------------------------

def desegresar_paciente(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """desegresarPaciente({idArchivo, motivo, idCama?, patientId?}): vuelve al paciente a su cama con la instantánea
    DESEGRESO_JSON que guardó el alta (solo un egreso de HOY). Mensajes y auditoría nombran la cama, no al paciente."""
    ctx, datos = ctx or {}, datos or {}

    def hacer():
        motivo = js.recortar(s(datos.get("motivo")))
        if len(motivo) < 5:
            return err("Indica el motivo para deshacer el egreso (mínimo 5 caracteres).", VALIDACION)
        id_archivo = js.recortar(s(js.o(datos.get("idArchivo"), datos.get("id"), "")))
        if not id_archivo:
            return err("Falta el identificador del egreso.", VALIDACION)
        arch = buscar_completa("ARCHIVO_PACIENTES", "ID_ARCHIVO", id_archivo)
        if arch is None:   # doble clic: la primera llamada ya devolvió al paciente
            pista = s(datos.get("patientId"))
            cama_p = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(datos["idCama"])) if js.verdad(datos.get("idCama")) else None
            if pista and cama_p and s(cama_p["PATIENT_ID"]) == pista and config.es_verdadero(cama_p["OCUPADA"]):
                return ok({"idCama": js.texto(datos["idCama"]), "accion": "desegreso", "patientId": pista,
                           "yaRevertido": True, "evolucionesRestauradas": 0})
            return err("Ese egreso ya no está en el archivo.", NO_ENCONTRADO)

        id_cama, pid = s(arch["CAMA_ORIGEN"]), s(arch["PATIENT_ID"])
        f_egr = _iso_crudo(arch["FECHA_EGRESO"])[:10]
        if f_egr != fechas.hoy(ahora):
            dm = (f_egr[8:10] + "/" + f_egr[5:7]) if _FECHA.match(f_egr) else (f_egr or "sin fecha")
            return err(f"Solo se puede deshacer un egreso del mismo día (egreso del {dm}).", VALIDACION)
        try:
            inst = js.parse(arch["DESEGRESO_JSON"]) if js.verdad(arch["DESEGRESO_JSON"]) else None
        except (ValueError, TypeError):
            inst = None
        if not isinstance(inst, dict) or not js.verdad(inst.get("cama")):
            return err("Este egreso no guardó el estado de la cama (es anterior a la función «deshacer egreso» o la "
                       "instantánea excedía el tope): pide el rescate manual a coordinación.", VALIDACION)

        cama_ahora = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if cama_ahora is None:
            return err(f"La cama {id_cama} ya no existe en el censo.", NO_ENCONTRADO)
        pid_ahora = s(cama_ahora["PATIENT_ID"])
        reparando = False
        if config.es_verdadero(cama_ahora["OCUPADA"]) or pid_ahora:
            if pid and pid_ahora == pid:
                reparando = True
            else:
                return err(f"La cama {id_cama} ya fue ocupada por otro paciente: no se puede deshacer el egreso.",
                           VALIDACION)
        rut = rut_normal(arch["RUT"])
        en_otra = [c for c in leer_todos("CAMAS_ESTADO")
                   if js.texto(c["ID_CAMA"]) != id_cama and config.es_verdadero(c["OCUPADA"])
                   and ((rut and rut_normal(c["RUT"]) == rut) or (pid and s(c["PATIENT_ID"]) == pid))]
        if en_otra:
            return err(f"Ese paciente ya está activo en la cama {js.texto(en_otra[0]['ID_CAMA'])}: no se puede deshacer "
                       "el egreso.", VALIDACION)

        # 1 · Respaldo de la fila de archivo (sin identidad ni instantánea) en AUDIT_LOG.
        resp = {k: x for k, x in arch.items() if k not in ("NOMBRE", "RUT", "DESEGRESO_JSON", "TIMELINE_JSON")}
        auditoria.auditar(ahora, email=js.o(ctx.get("email"), ""), firma=js.o(ctx.get("firma"), ""),
                          accion="DESEGRESO_RESPALDO", entidad="ARCHIVO_PACIENTES", id_entidad=id_archivo,
                          patient_id=pid, resumen=_json_fila(resp)[:45000])

        # 2 · La cama vuelve a como estaba (solo lo que cambió; NOMBRE y RUT salen de la fila de archivo).
        if not reparando:
            antes = dict(inst["cama"])
            if "NOMBRE" not in inst["cama"]:
                antes["NOMBRE"] = "" if arch.get("NOMBRE") is None else arch["NOMBRE"]
            if "RUT" not in inst["cama"]:
                antes["RUT"] = "" if arch.get("RUT") is None else arch["RUT"]
            hoja = esquema.hoja("CAMAS_ESTADO")
            cambios = {}
            for k in js.claves(antes):
                if k == "ID_CAMA" or not hoja.tiene(k):
                    continue
                v = "" if antes[k] is None else antes[k]
                if js.texto("" if cama_ahora.get(k) is None else cama_ahora[k]) != js.texto(v):
                    cambios[k] = v
            if cambios:
                repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, cambios)

        # 3 · Vuelven EXACTAMENTE las evoluciones que el alta archivó (ID + PATIENT_ID; la última fila gana).
        quiero = {f"{js.texto(e.get('id'))}|{js.texto(e.get('pid'))}" for e in (inst.get("evos") or [])
                  if isinstance(e, dict)}
        fila_por_clave = {}
        if quiero:
            for fila, celdas in repo.leer_con_fila("EVOLUCIONES_ARCHIVO"):
                k = f"{s(celdas.get('ID_EVOLUCION'))}|{s(celdas.get('PATIENT_ID'))}"
                if k in quiero:
                    fila_por_clave[k] = fila
        ya_vivas = set()
        if fila_por_clave:
            ya_vivas = {f"{s(c.get('ID_EVOLUCION'))}|{s(c.get('PATIENT_ID'))}" for c in repo.leer("EVOLUCIONES")}
        filas = sorted(fila_por_clave.values())
        a_insertar = sorted(f for k, f in fila_por_clave.items() if k not in ya_vivas)
        evos = [repo.leer_fila("EVOLUCIONES_ARCHIVO", f) for f in a_insertar]
        for e in evos:
            repo.insertar("EVOLUCIONES", e)
        if filas:
            repo.borrar_filas("EVOLUCIONES_ARCHIVO", filas)

        # 4 · El hito de egreso, por su ID exacto.
        if js.verdad(inst.get("idHito")):
            repo.borrar_filas("TIMELINE", [f for f, c in repo.leer_con_fila("TIMELINE")
                                           if s(c.get("ID_HITO")) == js.texto(inst["idHito"])])
        # 5 · La fila del archivo.
        f_arch = repo.buscar_fila("ARCHIVO_PACIENTES", "ID_ARCHIVO", id_archivo)
        if f_arch is not None:
            repo.borrar_filas("ARCHIVO_PACIENTES", [f_arch])

        _sincronizar_timeline_cama(id_cama)
        auditoria.auditar(ahora, email=js.o(ctx.get("email"), ""), firma=js.o(ctx.get("firma"), ""),
                          accion="DESEGRESO", entidad="CAMAS_ESTADO", id_entidad=id_cama, patient_id=pid,
                          resumen=(f"Egreso deshecho · cama {id_cama} · archivo {id_archivo} · {len(evos)} evolución(es) "
                                   "restaurada(s)" + (" · REINTENTO que completó un desegreso cortado a medias"
                                                      if reparando else "") + " · motivo: " + motivo)[:500])
        return ok({"idCama": id_cama, "accion": "desegreso", "patientId": pid, "entidad": "CAMAS_ESTADO",
                   "evolucionesRestauradas": len(evos), "reparado": reparando})

    return con_candado("desegresarPaciente", hacer)


def _json_fila(objeto: dict) -> str:
    """JSON.stringify de un objeto leído de la hoja (las fechas de la base salen ISO, como las entrega la planilla)."""
    return js.stringify({k: (x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else x) for k, x in objeto.items()})


# ---------------------------------------------------------------------------
# Traslado: intercambio y limpieza de cama
# ---------------------------------------------------------------------------

def intercambiar_camas(id_a, id_b, ctx: "dict | None" = None, *, ahora) -> dict:
    """intercambiarCamas(idA, idB, ctx): los dos episodios completos cambian de cama (no revisa que estén ocupadas)."""
    ctx = ctx or {}

    def hacer():
        a = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_a))
        b = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_b))
        if not a or not b:
            return err("Cama origen o destino no encontrada.", NO_ENCONTRADO)
        pid_a, pid_b = s(a["PATIENT_ID"]), s(b["PATIENT_ID"])
        camp_a, camp_b = {**b, "ID_CAMA": js.texto(id_a)}, {**a, "ID_CAMA": js.texto(id_b)}
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_a), camp_a)
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_b), camp_b)
        _reetiquetar_episodio_a_cama(pid_a, id_b)
        _reetiquetar_episodio_a_cama(pid_b, id_a)
        fecha = fechas.hoy(ahora)
        for cama, pid, desde in ((id_a, pid_b, id_b), (id_b, pid_a, id_a)):
            agregar_hito_interno({"idCama": cama, "patientId": pid, "fecha": fecha, "turno": "Dia", "tipo": "general",
                                  "texto": f"Traslado a Cama {js.texto(cama)} (desde {js.texto(desde)})",
                                  "autor": js.o(ctx.get("firma"), ""), "autorEmail": js.o(ctx.get("email"), "")},
                                 ahora=ahora)
        return ok({"accion": "intercambio", "camaA": id_a, "camaB": id_b})

    return con_candado("intercambiarCamas", hacer)


def limpiar_cama(id_cama, *, ahora) -> dict:
    """limpiarCama(idCama): libera la cama y archiva TODAS sus evoluciones (sin fila en ARCHIVO_PACIENTES)."""
    def hacer():
        id_ = js.texto(id_cama)
        c = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_)
        pid = s(c["PATIENT_ID"]) if c else ""
        nombre = s(c["NOMBRE"]) if c else ""
        archivadas = _archivar_evoluciones_de_cama(id_)
        limpiar_cama_interno(id_)
        if archivadas:   # Diego: sin email ni firma, y con el nombre del paciente en el resumen (defecto portado)
            auditoria.auditar(ahora, accion="LIMPIAR_CAMA_ARCHIVA", entidad="EVOLUCIONES_ARCHIVO", id_entidad=id_,
                              patient_id=pid, resumen=f"{archivadas} evolucion(es) de {nombre or pid} archivadas al "
                                                      f"liberar la cama {id_} sin alta formal")
        return ok({"idCama": id_, "accion": "limpiar", "archivadas": archivadas})

    return con_candado("limpiarCama", hacer)


# ---------------------------------------------------------------------------
# Metas de la cama y confirmación de dispositivos
# ---------------------------------------------------------------------------

def guardar_metas_cama(datos: dict, *, ahora) -> dict:
    """guardarMetasCama (engranaje de la tarjeta): sin candado, como Diego (una sola fila)."""
    from .kaptus_lote import metas_limpias
    datos = datos if isinstance(datos, dict) else {}
    id_ = s(datos.get("idCama"))
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_)
    if not c or not config.es_verdadero(c.get("OCUPADA")):
        return err("La cama no está ocupada.", VALIDACION)
    m = metas_limpias(js.o(datos.get("metas"), {}))
    ts = fechas.ahora_ts(ahora)[:16]
    cambios = {"METAS_JSON": js.stringify(m), "TS_METAS": ts}
    if js.verdad(m.get("fase")):
        cambios["FASE_JSON"] = js.stringify([m["fase"]])
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_, cambios)
    return ok({"entidad": "CAMAS_ESTADO", "accion": "metas cama " + id_, "metas": m, "ts": ts})


def confirmar_dispositivos(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """confirmarDispositivos({idCama, fecha?}): marca DISP_CONFIRMADO y, con fecha AAAA-MM-DD, la de los tres."""
    datos = datos if isinstance(datos, dict) else {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if not cama or not config.es_verdadero(cama.get("OCUPADA")):
            return err(f"La cama {id_cama} no está ocupada.", VALIDACION)
        campos = {"DISP_CONFIRMADO": True}
        fecha = s(datos.get("fecha"))[:10]
        if _FECHA.match(fecha):
            for campo in _EVENTO_DISPS:
                campos[campo] = fecha
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, campos)
        return ok({"entidad": "CAMAS_ESTADO", "idCama": id_cama,
                   "accion": "dispositivos confirmados" + (f" (instalados {fecha})" if fecha else "")})

    return con_candado("confirmarDispositivos", hacer)
