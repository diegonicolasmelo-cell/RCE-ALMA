"""Las acciones sueltas del enlace Kaptus → RCE (todas las de `v2/svc_kaptus.gs` menos `desdeKaptus`).

Cada función recibe el mismo cuerpo que la de Diego (sin `token`) y devuelve el mismo dict plano `{ok, …}`. El
chequeo de llave y de `KAPTUS_ENLACE_ACTIVO` (`ENLACE_APAGADO`/`TOKEN_INVALIDO`) NO va aquí: lo hace quien llama.
Commit de Diego 499358a. Mismas convenciones que `camas.py`.

Diferencia deliberada (diseño 6.3): `KAPTUS_NOMBRES_CELULAR` y `KAPTUS_RUT_CELULAR` valen APAGADO cuando falta la
fila en CONFIG (en Diego, encendido). Nombre y RUT nunca van a logs ni a mensajes de error."""
import math
import re
from datetime import datetime

from . import auditoria, autoria, camas, config, equipos, fechas, ids, js, rango, repo, turnos
from .camas import completa, con_candado, leer_donde, leer_todos, s, stat_iso, v
from .kaptus_lote import firma_de, firmas_por_correo  # la única copia de _kaptusFirmaDe y _kaptusFirmasPorCorreo

# Diseño 6.3: sin la fila en CONFIG, el celular no recibe nombres ni RUT (Diego: 'TRUE').
NOMBRES_CELULAR_POR_DEFECTO = "FALSE"
RUT_CELULAR_POR_DEFECTO = "FALSE"

KAPTUS_CAMAS_PRUEBA = 2
KAPTUS_SIN_NOMBRE = "Sin nombre · cama "
VISTA_LIBRE = "libre"   # `pidVisto` de un formulario que el celular abrió con la cama libre (no tiene forma de pid)
RE_TS = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} ([01][0-9]|2[0-3]):[0-5][0-9]")
_RE_FECHA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RE_NOMBRE_EQUIPO = re.compile(r"[A-Za-z0-9ÁÉÍÓÚáéíóúÑñº° ._/-]{2,40}")
_RE_SERIE = re.compile(r"[A-Za-z0-9 ._/-]{1,40}")
_KAPTUS_DEST_MOTIVO = {
    "Medicina": "Traslado a sala", "Cirugía": "Traslado a sala", "Traumatología": "Traslado a sala",
    "Neurología/Neurocirugía": "Traslado a sala", "Pediatría": "Traslado a sala", "Pensionado": "Traslado a sala",
    "Psiquiatría": "Traslado a sala", "UGA": "Traslado a sala", "UTI": "Traslado a sala",
    "Domicilio": "Alta a domicilio", "ELEAM": "Traslado a otro establecimiento",
    "Otro hospital": "Traslado a otro establecimiento",
    "Anatomía patológica": "Fallecimiento", "Fallecimiento (anatomía patológica)": "Fallecimiento",
}


# ---------------------------------------------------------------------------
# Firma y auditoría
# ---------------------------------------------------------------------------

def _auditar_lectura(accion, resumen, *, ahora) -> None:
    """_pulseAuditar: AUDIT_LOG con firma 'KAPTUS' y entidad 'PULSE', como Diego. La persona (diferencia deliberada, plan
    TENS en RCE Kaptus, tarea 7): el correo de la sesión, `declarado:<correo>` si solo lo dice el teléfono, o 'pulse' si
    no hay nadie (una llamada que no viene del celular), como Diego. Quién vio un nombre queda además en el registro de
    accesos. Las escrituras, con su autor y su paciente: `rce.logica.autoria`."""
    auditoria.auditar(ahora, email=autoria.marca(autoria.quien_sube()) or "pulse", firma="KAPTUS", accion=accion,
                      entidad="PULSE", resumen=s(resumen)[:300], tolerante=True)


def _campo(x, clave):
    return x.get(clave) if isinstance(x, dict) else None


def _hechos_de_equipos(movidos: list, cuerpo, firma) -> list:
    """Lo que se movió, por cada paciente al que se le puso o sacó un equipo. `movidos`: [(vm, cama de destino o "")]."""
    ocupadas = {js.texto(c["ID_CAMA"]): s(c["PATIENT_ID"]) for c in leer_todos("CAMAS_ESTADO")
                if config.es_verdadero(c["OCUPADA"])}
    comun = {"autor": _campo(cuerpo, "autor"), "sube": autoria.quien_sube(), "firma": firma, "tipo": "equipo",
             "id_del_rce": True}
    hechos = []
    for vm, destino in movidos:
        origen = s(vm["UBIC_DETALLE"]) if vm["UBIC_TIPO"] == "CAMA" else ""
        camas_ = dict.fromkeys(x for x in (origen, destino) if x) or [""]
        hechos += [{**comun, "cama": x, "pid": ocupadas.get(x, ""), "id": vm["ID_VM"]} for x in camas_]
    return hechos


def _num(x):
    """parseInt(x, 10) con NaN → None."""
    return js.entero(x)


# ---------------------------------------------------------------------------
# historias_entrega y censo
# ---------------------------------------------------------------------------

def _id_cama(n) -> "str | None":
    """String(parseInt(n, 10)) si es un entero ≥ 0, si no None."""
    e = _num(n)
    return str(e) if e is not None and e >= 0 else None


def _ts_censo(x) -> str:
    t = s(x)[:16]
    if RE_TS.fullmatch(t):
        return t
    return s(x)[:10] + " 00:00" if _RE_FECHA.fullmatch(s(x)[:10]) else ""


def _metas_leer(json_):
    """_metasLeer: el JSON de metas, o None si está vacío o roto."""
    try:
        m = js.parse(js.o(s(json_), "{}"))
    except ValueError:
        return None
    if m is None or isinstance(m, bool):
        return None
    if isinstance(m, (dict, list, str)):
        return m if len(m) else None
    return None


def censo(camas_pedidas, ahora=None) -> list:
    """_kaptusCenso: por cada cama pedida, libre u ocupada con el episodio, la vía aérea, sexo, talla, edad y filtros."""
    out = []
    for n in (camas_pedidas or []):
        id_ = _id_cama(n)
        if id_ is None:
            continue
        c = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_)
        if c is None:
            continue
        c = rango.espejo_vigente(c, ahora)
        if not config.es_verdadero(c["OCUPADA"]) or not js.verdad(c["PATIENT_ID"]):
            out.append({"cama": int(id_), "ocupada": False})
            continue
        va = js.texto(js.o(c["VIA_AEREA"], "Natural"))
        edad = _num(c["EDAD"])

        def dia(x):
            d = js.o(stat_iso(x), s(x)[:10])
            return d if _RE_FECHA.fullmatch(js.texto(d)) else ""

        out.append({
            "cama": int(id_), "ocupada": True, "pid": js.texto(c["PATIENT_ID"]),
            "ingreso": _ts_censo(c["TS_INGRESO"]) or _ts_censo(c["FECHA_INGRESO"]),
            "va": va,
            "calibre": s(c["TOT_NUMERO"] if va == "TOT" else c["TQT_CALIBRE"] if va == "TQT" else "")[:6],
            "cm": s(c["TOT_CM_LABIO"] if va == "TOT" else "")[:6],
            "vaDesde": _ts_censo(c["TS_INICIO_VA"]) or _ts_censo(c["FECHA_INICIO_VA"]),
            "tqtTipo": s(c["TQT_TIPO"] if va == "TQT" else "")[:40],
            "vaPrevDias": _num(c["VA_PREV_DIAS"]) or 0, "tsDatosVa": _ts_censo(c["TS_DATOS_VA"]),
            "metas": _metas_leer(c["METAS_JSON"]), "tsMetas": _ts_censo(c["TS_METAS"]),
            "sexo": js.texto(c["SEXO"]) if s(c["SEXO"]) in ("M", "F") else "",
            "talla": _num(c["TALLA_CM"]) or None,
            "edad": edad if edad is not None and 0 <= edad <= 120 else None,
            "filtros": {"hme": dia(c["DISP_HME_FECHA"]), "tc": dia(c["DISP_TC_FECHA"]), "hepa": dia(c["DISP_HEPA_FECHA"])},
            # 6-dic-2026 (svc_kaptus.gs l. 1131-1132, 0b22283): residente a cargo de ESTE episodio (R1, R2…), para
            # ordenar las tarjetas del médico. Vacío si no hay o no tiene esa forma.
            "residente": _residente(c["RESIDENTE"]),
            # 13-dic-2026 (Django): «Falta RUT» en la tarjeta, sin mandar el RUT (no depende de KAPTUS_RUT_CELULAR).
            # Solo va cuando falta: con RUT, la respuesta es la de Diego.
            **({} if camas.rut_identifica(c["RUT"]) else {"faltaRut": True}),
        })
    return out


_RE_RESIDENTE = re.compile(r"R[0-9]{1,2}")


def _residente(x) -> str:
    """`/^R\\d{1,2}$/.test(String(c.RESIDENTE || '').trim().toUpperCase())` → ese texto, o ""."""
    r = js.recortar(s(x)).upper()
    return r if _RE_RESIDENTE.fullmatch(r) else ""


def _interruptor(clave: str, por_defecto: str) -> bool:
    return js.recortar(js.texto(js.o(config.valor(clave, por_defecto), por_defecto))).upper() != "FALSE"


def _paciente_al_celular(nombre, edad, rut) -> dict:
    """`paciente` de la respuesta de ingreso con los interruptores de historias (revisión G1, decisión tomada sin
    preguntar): nombre y edad solo con KAPTUS_NOMBRES_CELULAR, RUT solo con KAPTUS_RUT_CELULAR (sin la fila,
    apagado). El nombre provisorio «Sin nombre · cama N» no es identidad y sale siempre. Diego los devuelve siempre."""
    con_nombres = _interruptor("KAPTUS_NOMBRES_CELULAR", NOMBRES_CELULAR_POR_DEFECTO)
    con_rut = _interruptor("KAPTUS_RUT_CELULAR", RUT_CELULAR_POR_DEFECTO)
    return {"nombre": nombre if con_nombres or js.texto(nombre).startswith(KAPTUS_SIN_NOMBRE) else "",
            "edad": edad if con_nombres else None, "rut": rut if con_rut else ""}


_EXAMENES_GSA = {"ph": "PH", "paco2": "PACO2", "pao2": "PAO2", "hco3": "HCO3", "eb": "EB", "sao2": "SATO2", "fio2": "FIO2",
                 "pafi": "PAFI", "lact": "LACTATO", "hb": "HB", "hto": "HTO", "leuco": "LEUCOCITOS", "plaq": "PLAQUETAS",
                 "pcr": "PCR", "inr": "INR", "k": "K", "na": "NA", "glic": "GLICEMIA"}
_EXAMENES_EVO = {"ph": "GSA_PH", "paco2": "GSA_PACO2", "pao2": "GSA_PAO2", "hco3": "GSA_HCO3", "eb": "GSA_EB",
                 "sao2": "GSA_SAO2", "fio2": "GSA_FIO2", "lact": "GSA_LACTATO"}
EXAMENES_MAX = 200


def examenes(cuerpo, *, ahora) -> dict:
    """kaptusExamenes (0b22283): los exámenes de UN episodio para la pestaña «Exámenes» del celular: los importados o pegados
    (GSA_IMPORTADAS) y los gases anotados en las evoluciones. Por episodio, nunca por cama, sin nombre ni RUT. Las
    EXAMENES_MAX tomas más nuevas. Si una hoja no se puede leer, el error sube: no se muestra una lista a medias (Diego la
    devolvía sin avisar)."""
    pid = js.texto(js.o(_campo(cuerpo, "pid"), ""))
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", pid):
        return {"ok": False, "error": "SIN_VINCULO"}

    def valores(fila, mapa):
        out = {}
        for clave, columna in mapa.items():
            n = camas.flotante(js.texto(v(fila, columna)).replace(",", ".", 1))
            if math.isfinite(n):
                out[clave] = int(n) if n.is_integer() else n
        return out

    tomas = []
    for g in leer_donde("GSA_IMPORTADAS", "PATIENT_ID", pid):
        if js.texto(g.get("ESTADO")) == "ok" and (vals := valores(g, _EXAMENES_GSA)):
            tomas.append({"fecha": stat_iso(g.get("FECHA")), "hora": s(g.get("HORA"))[:5],
                          "origen": "pegado" if s(g.get("ID_GSA")).startswith("pegado") else "lab", "v": vals})
    for e in leer_donde("EVOLUCIONES", "PATIENT_ID", pid):
        if config.es_verdadero(e.get("GSA_TOMADA")) and (vals := valores(e, _EXAMENES_EVO)):
            fecha, hora = s(e.get("TURNO_KEY"))[:10], s(e.get("GSA_HORA"))[:5]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha) and re.fullmatch(r"\d{2}:\d{2}", hora) and s(
                    e.get("TURNO_KEY")).endswith("-Noche"):   # un gas de las 02:00 de la Noche del 30 es del día 1
                manana = fechas.restar_dias(fecha, -1)
                if fechas.turno_logico(manana, hora) == fechas.turno_logico(fecha, "23:59"):
                    fecha = manana
            tomas.append({"fecha": fecha, "hora": hora, "origen": "evolucion", "v": vals})
    tomas.sort(key=lambda t: t["fecha"] + t["hora"])
    return {"ok": True, "tomas": tomas[-EXAMENES_MAX:]}


def historias_entrega(cuerpo, *, ahora) -> dict:
    """kaptusHistoriasEntrega: historia, pendientes y plan de la última evolución, nombres/RUT según CONFIG, censo."""
    pedidas = _campo(cuerpo, "camas")
    pedidas = pedidas[:40] if isinstance(pedidas, list) else []
    por_cama, pids = {}, {}
    for n in pedidas:
        id_ = _id_cama(n)
        if id_ is None:
            continue
        c = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_)
        if not c or not config.es_verdadero(c["OCUPADA"]) or not js.verdad(c["PATIENT_ID"]):
            continue
        por_cama[id_] = c
        pids[js.texto(c["PATIENT_ID"])] = id_
    ultima = {}
    try:
        for fila, celda in repo.columna("EVOLUCIONES", "PATIENT_ID"):
            pid = js.recortar(js.texto(celda))
            if pid not in pids:
                continue
            e = completa("EVOLUCIONES", repo.leer_fila("EVOLUCIONES", fila))
            if pid not in ultima or js.menor(js.texto(ultima[pid]["TURNO_KEY"]), js.texto(e["TURNO_KEY"])):
                ultima[pid] = e
    except Exception:  # noqa: BLE001 — sin evoluciones: solo la historia
        pass
    historias = []
    for id_ in js.claves(por_cama):
        c = por_cama[id_]
        e = ultima.get(js.texto(c["PATIENT_ID"]), {})
        try:
            crudos = js.parse(js.o(v(e, "PLAN_PENDIENTES"), "[]")) or []
            if not isinstance(crudos, list):
                raise TypeError
            pend = [x for x in (camas.historia_anonima(p, c)[:140] for p in crudos) if x][:8]
        except (ValueError, TypeError):
            pend = []
        plan = camas.historia_anonima(js.o(v(e, "PLAN_PLANES"), ""), c)[:400]
        texto = camas.historia_anonima(c["HISTORIA_ENTREGA"], c)[:camas.HISTORIA_MAX]
        if not texto and not pend and not plan:
            continue
        historias.append({"cama": int(id_), "texto": texto, "firma": s(c["HISTORIA_FIRMA"]),
                          "fecha": s(c["HISTORIA_FECHA"]), "pendientes": pend, "plan": plan,
                          "turnoPlan": s(v(e, "TURNO_KEY"))})
    pacientes = []
    con_nombres = _interruptor("KAPTUS_NOMBRES_CELULAR", NOMBRES_CELULAR_POR_DEFECTO)
    enlaces = {"synapse": js.recortar(s(config.valor("SYNAPSE_URL", ""))),
               "lis": js.recortar(s(config.valor("LIS_URL", "")))}
    con_rut = _interruptor("KAPTUS_RUT_CELULAR", RUT_CELULAR_POR_DEFECTO) and bool(enlaces["synapse"] or enlaces["lis"])
    if con_nombres or con_rut:
        hoy = fechas.hoy(ahora)
        for id_ in js.claves(por_cama):
            c = por_cama[id_]
            nombre = js.recortar(s(c["NOMBRE"]))[:80] if con_nombres else ""
            rut = js.recortar(js.texto(c["RUT"]))[:14] if con_rut and camas.rut_valido(s(c["RUT"])) else ""
            if not nombre and not rut:
                continue
            edad = _num(c["EDAD"])
            p = {"cama": int(id_), "nombre": nombre,
                 "edad": edad if con_nombres and edad is not None and 0 <= edad <= 120 else None}
            if con_nombres:
                dx = js.recortar(s(c["DIAGNOSTICO"]))[:160]
                ing = s(c["TS_INGRESO"])[:16] or s(stat_iso(c["FECHA_INGRESO"]))[:10]
                if dx:
                    p["diagnostico"] = dx
                if ing:
                    p["ingreso"] = ing
                if js.verdad(c["FECHA_INGRESO"]):
                    dd = fechas.dias_entre(c["FECHA_INGRESO"], hoy)
                    if isinstance(dd, int) or (isinstance(dd, float) and math.isfinite(dd)):
                        p["dias"] = dd
            if rut:
                p["rut"] = rut
            pacientes.append(p)
    _auditar_lectura("KAPTUS_HISTORIAS", f"{len(historias)} historias leídas ({len(pedidas)} camas pedidas)"
                     + (f" · {len(pacientes)} nombres" if pacientes else "")
                     + (" · con RUT para Synapse/cobas" if con_rut else ""), ahora=ahora)
    res = {"ok": True, "historias": historias, "pacientes": pacientes, "censo": censo(pedidas, ahora)}
    if con_rut:
        res["enlaces"] = enlaces
    return res


# ---------------------------------------------------------------------------
# Equipos
# ---------------------------------------------------------------------------

_clave_es = equipos.clave_es   # la única copia vive en equipos.py (también ordena GET_VENTILADORES y la grilla)


def inventario_equipos(cuerpo, *, ahora) -> dict:
    """kaptusInventarioEquipos: equipos activos y no dados de baja, ordenados por nombre (sin datos de pacientes)."""
    lista = []
    try:
        for x in leer_todos("VENTILADORES"):
            if not config.es_verdadero(x["ACTIVO"]) or not js.recortar(s(x["NOMBRE"])):
                continue
            est = js.texto(js.o(x["ESTADO"], "Operativo"))
            if re.search("baja", est, re.IGNORECASE):
                continue
            tipo = js.texto(js.o(x["UBIC_TIPO"], "BODEGA")).upper()
            lista.append({
                "nombre": js.recortar(js.texto(x["NOMBRE"])), "categoria": equipos.vm_categoria(x), "ubicacion": tipo,
                "cama": (_num(x["UBIC_DETALLE"]) or None) if tipo == "CAMA" else None,
                "enUso": config.es_verdadero(x["EN_USO"]), "estado": est,
                "detalle": s(x["UBIC_DETALLE"])[:40] if tipo == "PRESTAMO" else "",
                "serie": s(x["NUM_SERIE"])[:40], "marca": s(x["MARCA"])[:40], "modelo": s(x["MODELO"])[:40],
            })
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "SIN_INVENTARIO"}
    lista.sort(key=lambda e: _clave_es(e["nombre"]))
    _auditar_lectura("KAPTUS_INVENTARIO", f"{len(lista)} equipos leídos", ahora=ahora)
    return {"ok": True, "equipos": lista}


def _activos_por_clave():
    vms = [x for x in leer_todos("VENTILADORES") if config.es_verdadero(x["ACTIVO"])]
    return vms, {equipos.eq_clave(x["NOMBRE"]): x for x in vms}


def ubicar_equipos(cuerpo, *, ahora) -> dict:
    """kaptusUbicarEquipos: mueve equipos sin pasar por un paciente (cama, bodega, equipos, préstamo, pasillo)."""
    movimientos = _campo(cuerpo, "movimientos")
    lista = movimientos[:12] if isinstance(movimientos, list) else []
    if not lista:
        return {"ok": True, "movidos": 0, "avisos": []}
    firma = firma_de({"autor": _campo(cuerpo, "autor"), "firma": _campo(cuerpo, "firma")}, firmas_por_correo())
    try:
        _, por_clave = _activos_por_clave()
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "SIN_INVENTARIO"}
    avisos, movs, usos, movidos = [], [], [], []
    for m in lista:
        vm = por_clave.get(equipos.eq_clave(_campo(m, "equipo")))
        tipo = s(_campo(m, "tipo")).upper()
        if not vm:
            avisos.append("«" + s(_campo(m, "equipo")) + "»" + autoria.FUERA_DEL_INVENTARIO)
            continue
        nombre = js.texto(vm["NOMBRE"])
        if tipo not in equipos.TIPOS_UBICACION:
            avisos.append("destino inválido para " + nombre)
            continue
        if tipo == "CAMA":
            detalle = js.texto(js.o(_num(m.get("detalle")), ""))
        elif tipo == "PRESTAMO":
            detalle = js.texto(js.o(m.get("detalle"), "Otra unidad"))[:40]
        else:
            detalle = ""
        if tipo == "CAMA" and not detalle:
            avisos.append("falta la cama para " + nombre)
            continue
        en_uso = m.get("enUso") is True
        if not (vm["UBIC_TIPO"] == tipo and s(vm["UBIC_DETALLE"]) == detalle):
            movs.append({"idVm": vm["ID_VM"], "tipo": tipo, "detalle": detalle, "enUso": tipo == "CAMA" and en_uso,
                         "motivo": "Kaptus · ronda"})
            movidos.append((vm, detalle if tipo == "CAMA" else ""))
        elif tipo == "CAMA" and config.es_verdadero(vm["EN_USO"]) != en_uso:
            usos.append({"id": vm["ID_VM"], "enUso": en_uso})
            movidos.append((vm, detalle))
    if movs:
        r = equipos.mover_ventiladores_lote({"movimientos": movs}, {"firma": firma, "email": ""}, ahora=ahora)
        if not r or r.get("ok") is False:
            return {"ok": False, "error": "NO_SE_PUDO_MOVER", "avisos": avisos + [s((r or {}).get("error"))]}
    for u in usos:
        repo.actualizar("VENTILADORES", "ID_VM", u["id"], {"EN_USO": u["enUso"]})
    autoria.anotar_grupos(ahora, "KAPTUS_UBICAR", "KAPTUS_UBICAR_DETALLE", f"{len(movs) + len(usos)} equipos ubicados"
                          + (" · " + " | ".join(map(autoria.aviso_de_equipo, avisos)) if avisos else ""),
                          _hechos_de_equipos(movidos, cuerpo, firma),
                          autor=_campo(cuerpo, "autor"), firma=firma)
    return {"ok": True, "movidos": len(movs) + len(usos), "avisos": avisos}


def alta_equipo(cuerpo, *, ahora) -> dict:
    """kaptusAltaEquipo: crea el equipo en BODEGA; si ya hay uno con esa clave de nombre, no lo duplica."""
    nombre = js.recortar(s(_campo(cuerpo, "nombre")))[:40]
    if not _RE_NOMBRE_EQUIPO.fullmatch(nombre):
        return {"ok": False, "error": "NOMBRE_INVALIDO"}
    cat = s(_campo(cuerpo, "categoria")).upper()
    if cat not in ("VM", "VNI", "CNAF", "APOYO"):
        return {"ok": False, "error": "CATEGORIA_INVALIDA"}
    try:
        clave = equipos.eq_clave(nombre)
        ya = next((x for x in leer_todos("VENTILADORES")
                   if config.es_verdadero(x["ACTIVO"]) and equipos.eq_clave(x["NOMBRE"]) == clave), None)
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "SIN_INVENTARIO"}
    if ya:
        return {"ok": True, "estado": "ya_existe", "equipo": js.texto(ya["NOMBRE"]), "ubicacion": s(ya["UBIC_TIPO"])}
    firma = firma_de({"autor": _campo(cuerpo, "autor"), "firma": _campo(cuerpo, "firma")}, firmas_por_correo())
    r = equipos.guardar_ventilador({"nombre": nombre, "modelo": s(_campo(cuerpo, "modelo"))[:40], "categoria": cat,
                                    "ubicTipo": "BODEGA", "ubicDetalle": "", "obs": "Cargado desde Kaptus (bodega)"},
                                   {"firma": firma, "email": ""}, ahora=ahora)
    if not r or r.get("ok") is False:
        return {"ok": False, "error": "NO_SE_CREO", "detalle": s((r or {}).get("error"))[:200]}
    autoria.anotar(ahora, "KAPTUS_ALTA_EQUIPO", nombre + " a bodega", autor=_campo(cuerpo, "autor"), firma=firma)
    return {"ok": True, "estado": "creado", "equipo": nombre, "ubicacion": "BODEGA"}


def ficha_equipo(cuerpo, *, ahora) -> dict:
    """kaptusFichaEquipo: escribe el n.º de serie y/o deja constancia «está donde dice» en MOVIMIENTOS_VM."""
    firma = firma_de({"autor": _campo(cuerpo, "autor"), "firma": _campo(cuerpo, "firma")}, firmas_por_correo())
    cambia_serie = isinstance(_campo(cuerpo, "serie"), str)
    serie = js.recortar(cuerpo["serie"])[:40] if cambia_serie else ""
    if cambia_serie and serie and not _RE_SERIE.fullmatch(serie):
        return {"ok": False, "error": "SERIE_INVALIDA"}

    def hacer():
        try:
            clave = equipos.eq_clave(_campo(cuerpo, "equipo"))
            vm = next((x for x in leer_todos("VENTILADORES")
                       if config.es_verdadero(x["ACTIVO"]) and equipos.eq_clave(x["NOMBRE"]) == clave), None)
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": "SIN_INVENTARIO"}
        if not vm:
            return {"ok": False, "error": "EQUIPO_NO_EXISTE"}
        if cambia_serie:
            repo.actualizar("VENTILADORES", "ID_VM", vm["ID_VM"], {"NUM_SERIE": serie, "TIMESTAMP": fechas.ahora_ts(ahora)})
        confirmado = False
        if _campo(cuerpo, "confirmar") is True:
            aqui = equipos.vm_ubic_label(js.texto(js.o(vm["UBIC_TIPO"], "BODEGA")), s(vm["UBIC_DETALLE"]))
            repo.insertar("MOVIMIENTOS_VM", {
                "ID_MOV": ids.nuevo_uid("MOV", ahora), "ID_VM": vm["ID_VM"], "TIMESTAMP": fechas.ahora_ts(ahora),
                "FECHA": fechas.hoy(ahora), "DESDE": aqui, "HACIA": aqui, "MOTIVO": "Confirmado en Kaptus",
                "FIRMA": firma, "AUTOR_EMAIL": "",
            })
            confirmado = True
        h = _hechos_de_equipos([(vm, "")], cuerpo, firma)[0]
        autoria.anotar(ahora, "KAPTUS_FICHA_EQUIPO", js.texto(vm["NOMBRE"]) + (" · n.º de serie" if cambia_serie else "")
                       + (" · ubicación confirmada" if confirmado else ""), autor=h["autor"], firma=firma,
                       cama=h["cama"], pid=h["pid"])
        return {"ok": True, "equipo": js.texto(vm["NOMBRE"]), "serie": serie if cambia_serie else s(vm["NUM_SERIE"]),
                "confirmado": confirmado}

    return con_candado("kaptusFichaEquipo", hacer)


# ---------------------------------------------------------------------------
# Ingreso y egreso
# ---------------------------------------------------------------------------

def _nombre_provisorio(nombre) -> bool:
    return not js.recortar(s(nombre)) or js.texto(nombre).startswith(KAPTUS_SIN_NOMBRE)


def _nombres_distintos(a, b) -> bool:
    """¿Dos nombres de verdad, y no son el mismo? Uno provisorio o «NN» no dice nada."""
    def real(x):
        return "" if _nombre_provisorio(x) or re.fullmatch(r"(?i)\s*n\.?\s*n\.?\s*[0-9]*\s*", js.texto(x)) else equipos.eq_clave(x)
    return bool(real(a)) and bool(real(b)) and real(a) != real(b)


def _momento(ts: str) -> "datetime | None":
    """new Date('yyyy-MM-ddTHH:mm:00'): hora local del proyecto (America/Santiago)."""
    try:
        return datetime.strptime(ts, "%Y-%m-%d %H:%M").replace(tzinfo=fechas.ZONA_SCRIPT)
    except ValueError:
        return None


def ingreso(cuerpo, *, ahora) -> dict:
    """kaptusIngreso: cama libre → ingresa; ocupada por el MISMO paciente → completa lo vacío; si no, OTRO_PACIENTE."""
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    n_camas = _num(config.valor("NUM_CAMAS", "18")) or 18
    n = _num(cuerpo.get("cama"))
    if n is None or not (1 <= n <= n_camas + KAPTUS_CAMAS_PRUEBA):
        return {"ok": False, "error": "CAMA_INVALIDA"}
    firma = firma_de({"autor": cuerpo.get("autor"), "firma": cuerpo.get("firma")}, firmas_por_correo())
    nombre = js.recortar(s(cuerpo.get("nombre")))[:80]
    rut = js.recortar(s(cuerpo.get("rut")))
    if rut and not camas.rut_identifica(rut):
        return {"ok": False, "error": "RUT_INVALIDO"}
    cod_k = js.recortar(s(cuerpo.get("codHospital")))[:camas.CODIGO_MAX]
    edad_c = cuerpo.get("edad")
    edad = "" if edad_c is None or edad_c == "" else _num(edad_c)
    if edad != "" and (edad is None or not (15 <= edad <= 110)):
        edad = ""
    sexo = s(cuerpo.get("sexo")) if s(cuerpo.get("sexo")) in ("M", "F") else ""
    diag = js.recortar(s(cuerpo.get("diagnostico")))[:200]
    cama = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", str(n))
    if not cama:
        return {"ok": False, "error": "CAMA_INVALIDA"}

    if not config.es_verdadero(cama["OCUPADA"]):
        if camas.falta_identificacion(rut, cod_k):   # el RUT malo ya se rechazó arriba
            return {"ok": False, "error": camas.FALTA_IDENTIFICACION}
        otra = camas.hospitalizado_en_otra_cama(rut, cod_k, n)
        if otra:   # p. ej. el RCE lo ingresó, la respuesta se perdió y el celular ya lo cambió de cama
            return {"ok": False, "error": "YA_HOSPITALIZADO", "detalle": f"cama {otra}"}
        ts = s(cuerpo.get("ts"))
        ts_ok = bool(RE_TS.fullmatch(ts))
        via = s(cuerpo.get("via")) if s(cuerpo.get("via")) in ("TOT", "TQT", "Natural") else "Natural"
        talla = _num(cuerpo.get("talla"))
        provisorio = nombre or (KAPTUS_SIN_NOMBRE + str(n))
        r = camas.ingresar_paciente({
            "idCama": str(n), "nombre": provisorio, "rut": rut, "edad": edad, "sexo": sexo,
            "talla": talla if talla is not None and 100 <= talla <= 230 else "",
            "fechaIngreso": ts[:10] if ts_ok else fechas.hoy(ahora), "horaIngreso": ts[11:16] if ts_ok else "",
            "viaAerea": via, "soporte": js.texto(js.o(cuerpo.get("soporte"), "Ambiente"))[:30],
            "modo": js.texto(js.o(cuerpo.get("modo"), "Sin soporte"))[:30], "diagnostico": diag,
            "totNum": s(cuerpo.get("calibre"))[:6] if via == "TOT" else "",
            "totCm": s(cuerpo.get("fijacionCm"))[:6] if via == "TOT" else "",
            "tqtCal": s(cuerpo.get("calibre"))[:6] if via == "TQT" else "", "firmaKine": firma or "KAPTUS",
            "codHospital": cod_k,
            "residente": js.recortar(s(cuerpo.get("residente")))[:6],
        }, {"firma": firma, "email": ""}, ahora=ahora, origen_celular=ts_ok)   # Diego 7.20: la hora del celular manda
        if not r or r.get("ok") is False:
            return {"ok": False, "error": "NO_SE_INGRESO", "detalle": s((r or {}).get("error"))[:200]}
        pid_nuevo = s((r.get("data") or {}).get("patientId"))
        autoria.anotar(ahora, "KAPTUS_INGRESO", f"cama {n} ingresada desde el celular" + ("" if nombre else " (sin nombre)"),
                       autor=cuerpo.get("autor"), firma=firma, cama=str(n), pid=pid_nuevo)
        return {"ok": True, "estado": "ingresado", "pid": pid_nuevo,
                "paciente": _paciente_al_celular(provisorio, None if edad == "" else edad,
                                                 camas.rut_normal(rut) if rut else ""), "avisos": []}

    pid_c = s(cuerpo.get("pid"))
    ts_k = s(cuerpo.get("ts"))
    ing_rce = s(cama["TS_INGRESO"])[:16]
    lejos = False
    if RE_TS.fullmatch(ts_k) and RE_TS.fullmatch(ing_rce):
        a, b = _momento(ts_k), _momento(ing_rce)
        lejos = a is not None and b is not None and abs((a - b).total_seconds()) > 36 * 3600
    # Se compara por RUT y, si a alguno le falta, por código de paciente o número de ficha (plan de Diego, 13-dic-2026).
    por_id = ""
    if rut and camas.rut_identifica(cama["RUT"]):
        por_id = "mismo" if camas.rut_para_comparar(rut) == camas.rut_para_comparar(cama["RUT"]) else "otro"
    elif camas.codigo_compara(cod_k) and camas.codigo_compara(cama["COD_HOSPITAL"]):
        por_id = "mismo_codigo" if camas.codigo_compara(cod_k) == camas.codigo_compara(cama["COD_HOSPITAL"]) else "otro_codigo"
    # Diferencia con Diego (revisión del PR #112): allá un RUT que calza gana aunque el pid sea de otro. Aquí, si el
    # celular dice a quién tenía a la vista (`pid` o `pidVisto`) y no es el de la cama, se rechaza: el RUT pudo venir
    # precargado. Con la cama vista libre no hay contradicción: ese RUT lo escribió el kine y sí identifica.
    visto = s(cuerpo.get("pidVisto"))
    contradice = any(x and x != s(cama["PATIENT_ID"]) for x in (pid_c, "" if visto == VISTA_LIBRE else visto))
    # Un mismo NN puede tener código de paciente y, además, número de ficha: si el celular ya lo tenía a la vista, otro
    # código solo se avisa (el de la cama no se pisa). Otro RUT, en cambio, siempre es otra persona.
    avisos = []
    a_la_vista = bool(s(cama["PATIENT_ID"])) and s(cama["PATIENT_ID"]) in (pid_c, visto)
    if por_id == "mismo_codigo":   # menos seguro que un RUT: no basta si lo demás dice que es otro
        por_id = "mismo" if a_la_vista or not (lejos or _nombres_distintos(nombre, cama["NOMBRE"])) else "otro"
    if por_id == "otro_codigo":
        if a_la_vista:
            por_id = ""
            avisos.append(f"El RCE ya tiene otro código o ficha en la cama {n}: si es un error, corrígelo en el RCE.")
        else:
            por_id = "otro"
    if por_id == "otro" or contradice or (por_id == "" and not pid_c and lejos):
        return {"ok": False, "error": "OTRO_PACIENTE_EN_CAMA", "ingreso": ing_rce}
    # Pestaña vieja del celular (PESTANA_VIEJA.md; diferencia con Diego): una hora de ingreso a menos de 36 h no dice que
    # el paciente del celular sea el de la cama (P1 egresó, P2 ingresó: lo de P1 completaba a P2). Sin pid del vínculo ni
    # un RUT o código que calce, el celular tiene que haber tenido a la vista (`pidVisto`, src/celular/ingresoRce.tsx) al
    # paciente que la cama tiene ahora. Con la cama vista libre no basta la misma hora al minuto (13-dic-2026): dos
    # celulares pueden ingresar a dos pacientes a la vez; el reintento del propio ingreso trae su RUT o su código.
    # Se rechaza aunque no haya nada que escribir: la respuesta lleva el pid y el celular lo adopta como vínculo.
    if not pid_c and por_id != "mismo" and not (visto and visto == s(cama["PATIENT_ID"])):
        return {"ok": False, "error": "OTRO_PACIENTE_EN_CAMA", "ingreso": ing_rce}
    # El paciente recién comparado va en el guardado: si la cama cambia antes de tomar el candado, no se escribe. (Desde el
    # celular, `movil/puerta.py` ya tomó el candado antes de esta lectura.)
    datos = {"idCama": str(n), "patientId": s(cama["PATIENT_ID"]) or camas.MARCA_SIN_PID + str(n), "nombre": s(cama["NOMBRE"]),
             "edad": cama["EDAD"],
             "sexo": s(cama["SEXO"]), "diagnostico": s(cama["DIAGNOSTICO"])}
    res_k = js.recortar(s(cuerpo.get("residente"))).upper()[:6]
    cambia = False
    if nombre:
        if _nombre_provisorio(cama["NOMBRE"]):
            datos["nombre"], cambia = nombre, True
        elif equipos.eq_clave(nombre) != equipos.eq_clave(cama["NOMBRE"]):
            avisos.append(f"El RCE ya tiene otro nombre en la cama {n}: si es un error, corrígelo en el RCE.")
    if rut:
        if not camas.rut_identifica(cama["RUT"]):   # falta, o el que hay no sirve (dígito malo)
            datos["rut"], cambia = rut, True
        elif camas.rut_normal(rut) != camas.rut_normal(cama["RUT"]):
            avisos.append(f"El RCE ya tiene otro RUT en la cama {n}: si es un error, corrígelo en el RCE.")
    if edad != "" and not js.recortar(s(cama["EDAD"])):
        datos["edad"], cambia = edad, True
    if sexo and not js.recortar(s(cama["SEXO"])):
        datos["sexo"], cambia = sexo, True
    if diag and not js.recortar(s(cama["DIAGNOSTICO"])):
        datos["diagnostico"], cambia = diag, True
    if cod_k and not camas.codigo_identifica(cama["COD_HOSPITAL"]):
        datos["codHospital"], cambia = cod_k, True
    if res_k and not js.recortar(s(cama["RESIDENTE"])):
        datos["residente"], cambia = res_k, True
    if not cambia:
        return {"ok": True, "estado": "sin_cambios", "pid": s(cama["PATIENT_ID"]),
                "paciente": _paciente_al_celular(s(cama["NOMBRE"]), js.o(cama["EDAD"], None), s(cama["RUT"])),
                "avisos": avisos}
    g = camas.guardar_identificacion(datos, {"firma": firma, "email": ""}, ahora=ahora)
    if not g or g.get("ok") is False:
        if re.search("otro paciente", s((g or {}).get("error")), re.IGNORECASE):
            return {"ok": False, "error": "OTRO_PACIENTE_EN_CAMA"}
        return {"ok": False, "error": "NO_SE_GUARDO", "detalle": s((g or {}).get("error"))[:200]}
    autoria.anotar(ahora, "KAPTUS_IDENTIFICACION", f"cama {n} completada desde el celular", autor=cuerpo.get("autor"),
                   firma=firma, cama=str(n), pid=s(cama["PATIENT_ID"]))
    return {"ok": True, "estado": "completado", "pid": s(cama["PATIENT_ID"]),
            "paciente": _paciente_al_celular(datos["nombre"], js.o(datos["edad"], None),
                                             camas.rut_normal(g["data"]["rut"])), "avisos": avisos}


def egreso(cuerpo, *, ahora) -> dict:
    """kaptusEgreso: da el alta en el RCE solo si la cama tiene EL MISMO episodio (pid) que conoce el celular."""
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    e = _num(cuerpo.get("cama"))
    n = "NaN" if e is None else str(e)
    pid = s(cuerpo.get("pid"))
    if not pid:
        return {"ok": False, "error": "SIN_VINCULO"}
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", n)
    if not c:
        return {"ok": False, "error": "CAMA_INVALIDA"}
    if not config.es_verdadero(c.get("OCUPADA")) or s(c.get("PATIENT_ID")) != pid:
        en_otra = next((x for x in leer_todos("CAMAS_ESTADO")
                        if config.es_verdadero(x["OCUPADA"]) and s(x["PATIENT_ID"]) == pid), None)
        if en_otra:
            num = _num(en_otra["ID_CAMA"]) if re.fullmatch(r"\s*[0-9]+\s*", js.texto(en_otra["ID_CAMA"])) else None
            return {"ok": False, "error": "EN_OTRA_CAMA", "cama": num}
        return {"ok": True, "estado": "ya_estaba"}
    destino = js.recortar(s(cuerpo.get("destino")))
    dest_rce = "Anatomía patológica" if destino == "Fallecimiento (anatomía patológica)" else destino
    motivo = _KAPTUS_DEST_MOTIVO.get(destino, "Traslado a sala")
    firma = firma_de({"autor": cuerpo.get("autor"), "firma": cuerpo.get("firma")}, firmas_por_correo())
    turno = fechas.turno_logico(fechas.hoy(ahora), fechas.hora(ahora))["TURNO"]
    r = camas.dar_alta_paciente({"idCama": n, "patientId": pid, "motivoEgreso": motivo, "destinoEgreso": dest_rce, "firmaKine": firma,
                                 "observaciones": "Alta registrada desde Kaptus", "turno": turno},
                                {"firma": firma, "email": ""}, ahora=ahora)
    if not r or r.get("ok") is False:
        return {"ok": False, "error": "NO_SE_EGRESO", "detalle": s((r or {}).get("error"))[:200]}
    donde = dest_rce if destino in _KAPTUS_DEST_MOTIVO else "otro destino"   # fuera del catálogo es texto libre
    autoria.anotar(ahora, "KAPTUS_EGRESO", f"cama {n} egresada desde el celular · {donde}", autor=cuerpo.get("autor"),
                   firma=firma, cama=n, pid=pid)
    return {"ok": True, "estado": "egresado"}


# ---------------------------------------------------------------------------
# Mis camas, historia y correcciones
# ---------------------------------------------------------------------------

def mis_camas(cuerpo, *, ahora) -> dict:
    """kaptusMisCamas: pinta esas camas a la firma en ASIG_TURNO_<turno en curso>; manda la última elección."""
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    firma = firma_de({"autor": cuerpo.get("autor"), "firma": cuerpo.get("firma")}, firmas_por_correo())
    if not firma or firma == "KAPTUS":
        return {"ok": False, "error": "FIRMA_DESCONOCIDA"}
    tope = (_num(config.valor("NUM_CAMAS", "18")) or 18) + 2
    elegidas = []
    for c in (cuerpo.get("camas") if isinstance(cuerpo.get("camas"), list) else []):
        n = _num(c)
        if n is not None and 0 < n <= tope and n not in elegidas:
            elegidas.append(n)
    clave = turnos.ASIG_PREFIX + fechas.turno_logico(fechas.hoy(ahora), fechas.hora(ahora))["TURNO_KEY"]

    def hacer():
        data = {"team": [], "assign": {}}
        try:
            leido = js.parse(js.o(config.propiedad(clave), "{}"))
            data = leido if js.verdad(leido) else data
        except ValueError:
            pass
        data = data if isinstance(data, dict) else {}
        team = [js.texto(x) for x in data["team"]] if isinstance(data.get("team"), list) else []
        assign = dict(data["assign"]) if isinstance(data.get("assign"), dict) else {}
        if firma not in team:
            if len(team) >= 6:
                return {"ok": False, "error": "TURNO_LLENO"}
            team.append(firma)
        for k in [k for k, x in assign.items() if x == firma]:
            del assign[k]
        quitadas = 0
        for n in elegidas:
            if js.verdad(assign.get(str(n))) and assign[str(n)] != firma:
                quitadas += 1
            assign[str(n)] = firma
        config.fijar_propiedad(clave, js.stringify({"team": team, "assign": assign}), ahora)
        turnos.asig_podar_viejas()
        tk = clave[len(turnos.ASIG_PREFIX):]
        autoria.anotar(ahora, "KAPTUS_MIS_CAMAS", f"{firma} · {tk} · camas " + (",".join(map(str, elegidas)) or "ninguna")
                       + (f" · {quitadas} cambiaron de firma" if quitadas else ""), autor=cuerpo.get("autor"), firma=firma)
        return {"ok": True, "firma": firma, "turno": tk, "camas": elegidas}

    return con_candado("kaptusMisCamas", hacer)


def guardar_historia(cuerpo, *, ahora) -> dict:
    """kaptusGuardarHistoria: la historia dictada en el celular, por el mismo guardado del PC. Vacía no borra."""
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    n = _num(cuerpo.get("cama"))
    if n is None or not n > 0:
        return {"ok": False, "error": "CAMA_INVALIDA"}
    texto = js.recortar(s(cuerpo.get("texto")))
    if not texto:
        return {"ok": False, "error": "HISTORIA_VACIA"}
    if len(texto) > camas.HISTORIA_MAX:
        return {"ok": False, "error": "HISTORIA_LARGA"}
    # Pestaña vieja del celular (PESTANA_VIEJA.md; diferencia con Diego, que guarda por número de cama): el pid del
    # paciente que el celular tenía a la vista al abrir el editor es obligatorio y se compara bajo el candado
    # (camas.otro_paciente); una cama que cambió de paciente se rechaza sin escribir.
    pid_c = js.recortar(s(cuerpo.get("pid")))
    if not pid_c:
        return {"ok": False, "error": "SIN_VINCULO"}
    firma = firma_de({"autor": cuerpo.get("autor"), "firma": cuerpo.get("firma")}, firmas_por_correo())
    r = camas.guardar_historia_entrega({"idCama": str(n), "firma": firma, "texto": texto, "patientId": pid_c}, {},
                                       ahora=ahora)
    if not r or r.get("ok") is False:
        e = s((r or {}).get("error"))
        if re.search("otro paciente", e, re.IGNORECASE):
            return {"ok": False, "error": "OTRO_PACIENTE_EN_CAMA"}
        return {"ok": False, "error": "CAMA_VACIA" if re.search("no tiene paciente", e, re.IGNORECASE)
                else "NO_SE_GUARDO"}
    d = r["data"]
    autoria.anotar(ahora, "KAPTUS_HISTORIA", f"cama {n} · {firma} · {len(d['texto'])} letras", autor=cuerpo.get("autor"),
                   firma=firma, cama=str(n), pid=pid_c)
    return {"ok": True, "cama": n, "texto": d["texto"], "firma": d["firma"], "fecha": d["fecha"]}


def correcciones_eventos(cuerpo, *, ahora) -> dict:
    """kaptusCorreccionesEventos: las correcciones hechas en el RCE desde `desde` (RECIBIDO_EN), ≤100, ascendentes."""
    desde = s(_campo(cuerpo, "desde"))
    out = []
    for f in leer_donde("KAPTUS_EVENTOS", "CODIGO", "CORRECCION"):
        try:
            d = js.parse(js.o(s(f["DATOS_JSON"]), "{}")) or {}
        except ValueError:
            d = {}
        d = d if isinstance(d, dict) else {}
        rec = s(f["RECIBIDO_EN"])
        if d.get("origen") != "RCE" or (desde and js.menor(rec, desde)):
            continue
        # 8-dic-2026 (modo edición, svc_kaptus.gs l. 613-615): también controles, restauraciones y valores corregidos.
        out.append({"id": js.texto(f["ID_EVENTO"]), "corrige": s(d.get("corrige")), "en": s(d.get("en")),
                    "anula": d.get("anula") is True, "motivo": s(d.get("motivo")), "firma": s(f["FIRMA"]),
                    "recibido": rec, "objeto": js.texto(js.o(d.get("objeto"), "evento")),
                    "restaura": d.get("restaura") is True, "valores": s(d.get("valores")), "antes": s(d.get("antes"))})
    out.sort(key=lambda x: x["recibido"])
    return {"ok": True, "correcciones": out[:100]}
