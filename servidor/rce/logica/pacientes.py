"""Camas y pacientes de la pantalla (familia 2c de la etapa 4): lo que faltaba de `v2/svc_camas.gs` después del
bloque 1 (`desegresarPaciente`, `intercambiarCamas`, `limpiarCama`, `obtenerArchivados`, `buscarPacientes`,
`episodiosPorRut`), `guardarMetasCama` de svc_kaptus.gs y `confirmarDispositivos` de svc_eventos.gs. Commit de Diego
499358a. Las convenciones son las de `camas.py` (de donde salen ingreso, alta, traslado a cama vacía, identificación,
historia de entrega y las lecturas de cama, ya portadas en el bloque 1 y en 2a).

Nombre y RUT viven cifrados en la base; aquí no van a logs ni a mensajes de error. Lo que Diego escribe en
AUDIT_LOG (el nombre en LIMPIAR_CAMA_ARCHIVA; COD_PACIENTE, diagnóstico y observaciones en DESEGRESO_RESPALDO) se
porta tal cual, pero AUDIT_LOG.RESUMEN y DESEGRESO_JSON se guardan cifrados (rce.esquema.IDENTIDAD, PR #48)."""
import re
import unicodedata
from datetime import date

from django.db.models import Q

from rce import esquema

from . import auditoria, config, fechas, js, repo
from .camas import (NO_ENCONTRADO, VALIDACION, _archivar_evoluciones_de_cama, _reetiquetar_episodio_a_cama,
                    _sincronizar_timeline_cama, agregar_hito_interno, buscar_completa, completa, con_candado, err,
                    leer_todos, limpiar_cama_interno, ok, otro_paciente, pid_coincide, rut_normal, s, sin_acentos)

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

def _fecha_tope(v) -> "date | None":
    """La fecha de los 10 primeros caracteres de `desde`/`hasta`, si son una fecha real (si no, la base no filtra)."""
    t = js.texto(v)[:10]
    if not _FECHA.match(t):
        return None
    try:
        return date.fromisoformat(t)
    except ValueError:
        return None


def _filtro_archivados(params: dict):
    """Lo que la base puede descartar sin cambiar la respuesta: con `desde`/`hasta` que empiezan con una fecha real, los
    egresos fuera del rango. Es un superconjunto (las celdas fuera de tipo, sin fecha en la columna, siempre pasan) y
    después se aplica la comparación de textos de Diego tal cual: un egreso cuya fecha ISO es menor que los 10 primeros
    caracteres de `desde` también es menor que `desde` entero (y al revés con `hasta`)."""
    filtro = Q()
    for clave, op in (("desde", "gte"), ("hasta", "lte")):
        d = _fecha_tope(params.get(clave)) if js.verdad(params.get(clave)) else None
        if d is not None:
            filtro &= Q(**{f"FECHA_EGRESO__{op}": d}) | Q(FECHA_EGRESO__isnull=True)
    return filtro


def obtener_archivados(params, *, ahora) -> dict:
    """obtenerArchivados: los egresos del más reciente al más antiguo, con filtros desde/hasta/q/limite.

    Misma respuesta que Diego, sin cargar la tabla entera (revisión de seguridad del PR #48): la base filtra por
    fechas (`_filtro_archivados`); el orden y `limite` se deciden con dos columnas (ID_ARCHIVO y FECHA_EGRESO, sin
    descifrar nada); `q` lee y descifra solo nombre, código y diagnósticos de los egresos en rango; y las filas
    enteras se bajan solo para lo que se responde. Costo que queda: sin `limite`, Diego responde TODO el archivo, así
    que se bajan y descifran todas las filas (en rango); la pantalla debería mandar siempre `limite`."""
    try:
        params = params if isinstance(params, dict) else {}
        hoy = fechas.hoy(ahora)
        filtro = _filtro_archivados(params)
        cand = [(fila, _iso(c["FECHA_EGRESO"]), c["ID_ARCHIVO"])
                for fila, c in repo.leer_columnas("ARCHIVO_PACIENTES", ("ID_ARCHIVO", "FECHA_EGRESO"), filtro=filtro)]
        if js.verdad(params.get("desde")):
            cand = [x for x in cand if not js.menor(js.texto(x[1]), js.texto(params["desde"]))]
        if js.verdad(params.get("hasta")):
            cand = [x for x in cand if not js.menor(js.texto(params["hasta"]), js.texto(x[1]))]
        if js.verdad(params.get("q")):
            q = js.texto(params["q"]).lower()
            textos = dict(repo.leer_columnas("ARCHIVO_PACIENTES", ("NOMBRE", "COD_PACIENTE", "DIAGNOSTICO", "DIAG_REM"),
                                             filtro=filtro))
            cand = [x for x in cand if q in " ".join(_txt(textos[x[0]][k]) for k in
                                                     ("NOMBRE", "COD_PACIENTE", "DIAGNOSTICO", "DIAG_REM")).lower()]
        cand.sort(key=lambda x: (_clave_locale(x[1]), _clave_locale(x[2])), reverse=True)
        if js.verdad(params.get("limite")):
            cand = _slice(cand, params["limite"])
        enteras = repo.leer_filas("ARCHIVO_PACIENTES", [x[0] for x in cand])
        filas = []
        for fila, _, _ in cand:
            a = completa("ARCHIVO_PACIENTES", enteras[fila])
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
        return ok(filas)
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
        # A2: el paciente que la pantalla tenía en Archivados debe ser el del egreso que se deshace.
        if js.verdad(datos.get("patientId")) and not pid_coincide(datos["patientId"], {"PATIENT_ID": pid}, id_cama):
            return err("Ese egreso es de otro paciente: recarga Archivados con 🔄. No se guardó nada.", VALIDACION)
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

        from . import kaptus_lote
        kaptus_lote.refrescar_escalas(pid, ahora=ahora)   # la foto puede traer una escala del celular anulada después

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

def intercambiar_camas(id_a, id_b, ctx: "dict | None" = None, *, ahora, pid_a=None, pid_b=None) -> dict:
    """intercambiarCamas(idA, idB, ctx): los dos episodios completos cambian de cama (no revisa que estén ocupadas).
    `pid_a`/`pid_b` (A2): los pacientes que la pantalla vio en cada cama; si alguno ya no está, se rechaza."""
    ctx = ctx or {}

    def hacer():
        a = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_a))
        b = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_b))
        if not a or not b:
            return err("Cama origen o destino no encontrada.", NO_ENCONTRADO)
        distinto = otro_paciente(pid_a, a, id_a) or otro_paciente(pid_b, b, id_b)
        if distinto:
            return distinto
        pid_a_, pid_b_ = s(a["PATIENT_ID"]), s(b["PATIENT_ID"])
        camp_a, camp_b = {**b, "ID_CAMA": js.texto(id_a)}, {**a, "ID_CAMA": js.texto(id_b)}
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_a), camp_a)
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_b), camp_b)
        _reetiquetar_episodio_a_cama(pid_a_, id_b)
        _reetiquetar_episodio_a_cama(pid_b_, id_a)
        fecha = fechas.hoy(ahora)
        for cama, pid, desde in ((id_a, pid_b_, id_b), (id_b, pid_a_, id_a)):
            agregar_hito_interno({"idCama": cama, "patientId": pid, "fecha": fecha, "turno": "Dia", "tipo": "general",
                                  "texto": f"Traslado a Cama {js.texto(cama)} (desde {js.texto(desde)})",
                                  "autor": js.o(ctx.get("firma"), ""), "autorEmail": js.o(ctx.get("email"), "")},
                                 ahora=ahora)
        # Fuera de la respuesta (la de Diego no los trae): una línea de bitácora por paciente, con la cama donde quedó.
        movidos = [{"idCama": js.texto(hacia), "patientId": pid, "detalle": f" · cama {js.texto(desde)} → {js.texto(hacia)}"}
                   for pid, desde, hacia in ((pid_a_, id_a, id_b), (pid_b_, id_b, id_a)) if pid]
        if js.texto(id_a) == js.texto(id_b):   # una cama consigo misma: Diego también responde ok
            movidos = movidos[:1]
        return {**ok({"accion": "intercambio", "camaA": id_a, "camaB": id_b}),
                "_auditoria": movidos or {"idCama": js.texto(id_a), "detalle": f" · camas {js.texto(id_a)} y "
                                                                               f"{js.texto(id_b)}, sin pacientes"}}

    return con_candado("intercambiarCamas", hacer)


def limpiar_cama(id_cama, ctx: "dict | None" = None, *, ahora, pid=None) -> dict:
    """limpiarCama(idCama): libera la cama y archiva TODAS sus evoluciones (sin fila en ARCHIVO_PACIENTES). `pid` (A2):
    el paciente que la pantalla vio en la cama."""
    pid_cliente, ctx = pid, ctx or {}

    def hacer():
        id_ = js.texto(id_cama)
        c = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_)
        distinto = otro_paciente(pid_cliente, c, id_)
        if distinto:
            return distinto
        pid = s(c["PATIENT_ID"]) if c else ""
        archivadas = _archivar_evoluciones_de_cama(id_)
        limpiar_cama_interno(id_)
        if archivadas:   # Diego: sin correo ni firma, y con el nombre del paciente en el resumen
            auditoria.auditar(ahora, email=js.o(ctx.get("email"), ""), firma=js.o(ctx.get("firma"), ""),
                              accion="LIMPIAR_CAMA_ARCHIVA", entidad="EVOLUCIONES_ARCHIVO", id_entidad=id_,
                              patient_id=pid, resumen=f"{archivadas} evolucion(es) de {pid or 'sin paciente'} archivadas "
                                                      f"al liberar la cama {id_} sin alta formal")
        return {**ok({"idCama": id_, "accion": "limpiar", "archivadas": archivadas}), "_auditoria": {"patientId": pid}}

    return con_candado("limpiarCama", hacer)


# ---------------------------------------------------------------------------
# Metas de la cama y confirmación de dispositivos
# ---------------------------------------------------------------------------

def guardar_metas_cama(datos: dict, *, ahora) -> dict:
    """guardarMetasCama (engranaje de la tarjeta).

    Diferencia deliberada (revisión de seguridad del PR #48): Diego la corre SIN candado; aquí va bajo `con_candado`
    como toda escritura clínica, porque `repo.actualizar` reescribe la fila entera de la cama y, sin candado, podía
    pisar un alta o un traslado que corrieran a la vez. Lo que se ve: con el candado ocupado responde LOCK_TIMEOUT
    (Diego nunca lo hace) y un error interno sale como `guardarMetasCama: <tipo>` en vez de `Error en GUARDAR_METAS`."""
    from .kaptus_lote import metas_limpias
    datos = datos if isinstance(datos, dict) else {}

    def hacer():
        id_ = s(datos.get("idCama"))
        c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_)
        if not c or not config.es_verdadero(c.get("OCUPADA")):
            return err("La cama no está ocupada.", VALIDACION)
        distinto = otro_paciente(datos.get("patientId"), c, id_)
        if distinto:
            return distinto
        m = metas_limpias(js.o(datos.get("metas"), {}))
        ts = fechas.ahora_ts(ahora)[:16]
        cambios = {"METAS_JSON": js.stringify(m), "TS_METAS": ts}
        if js.verdad(m.get("fase")):
            cambios["FASE_JSON"] = js.stringify([m["fase"]])
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_, cambios)
        return ok({"entidad": "CAMAS_ESTADO", "accion": "metas cama " + id_, "metas": m, "ts": ts})

    return con_candado("guardarMetasCama", hacer)


def confirmar_dispositivos(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """confirmarDispositivos({idCama, fecha?}): marca DISP_CONFIRMADO y, con fecha AAAA-MM-DD, la de los tres."""
    datos = datos if isinstance(datos, dict) else {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if not cama or not config.es_verdadero(cama.get("OCUPADA")):
            return err(f"La cama {id_cama} no está ocupada.", VALIDACION)
        distinto = otro_paciente(datos.get("patientId"), cama, id_cama)
        if distinto:
            return distinto
        campos = {"DISP_CONFIRMADO": True}
        fecha = s(datos.get("fecha"))[:10]
        if _FECHA.match(fecha):
            for campo in _EVENTO_DISPS:
                campos[campo] = fecha
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, campos)
        return ok({"entidad": "CAMAS_ESTADO", "idCama": id_cama,
                   "accion": "dispositivos confirmados" + (f" (instalados {fecha})" if fecha else "")})

    return con_candado("confirmarDispositivos", hacer)
