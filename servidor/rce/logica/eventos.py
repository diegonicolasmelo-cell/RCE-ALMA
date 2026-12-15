"""Eventos rápidos (el ➕) y relojes de dispositivos de la familia 2e: porte de `cambiosEstaNoche`,
`anexarEventoRapido` y `anularAnexo` (v2/svc_eventos.gs) y de lo que llaman en otros archivos: `_fechaEfectivaTurno`,
`refTurno`, `_restarDias` y `_tsEventoTurno` (infra_fechas.gs), `_procNombreCiclo` y `_pronoSellarCiclo`
(svc_evoluciones.gs). Commit de Diego 499358a.

- El candado de coordinación del ➕ (turno pasado o episodio cerrado exigen sesión de coordinación) vive aquí, en el
  servidor, como en Diego.
- `anexarEventoRapido` y `anularAnexo` corren bajo `con_candado` (conLock de Diego): ocupado → LOCK_TIMEOUT sin
  escribir nada; un error interno deshace todo lo escrito (Diego deja lo que alcanzó a escribir).
- Fechas: los `new Date('AAAA-MM-DDT12:00:00')` de Diego corren los días que no existen (el 30 de febrero es el 2
  de marzo) y no aceptan el mes 13 ni el día 32 (`toISOString` lanza): `_fecha_v8` reproduce eso.
- Diego lee TIMELINE y PROCEDIMIENTOS enteras; aquí la base adelanta el superconjunto (cama, tipo, id) y después se
  aplica la comparación de Diego (`String(celda) === valor`, sin recortar donde Diego no recorta)."""
import re
from datetime import date, datetime, timedelta

from django.db.models import Q

from rce import esquema
from tens.formato import cortar_utf16

from . import camas, config, coordinacion, dispositivos, fechas, ids, js, repo
from .camas import INTERNO, VALIDACION, completa, con_candado, err, ok, s, stat_iso
from .evoluciones_lectura import _filas_donde, prono_abierto_ts, ubicar_evolucion_de_turno
from .timeline import exigir_escrito, fecha_invalida, hito_anexo_prefijo, proc_clave_hito

NO_AUTORIZADO = "NO_AUTORIZADO"
# re.ASCII: \d solo 0-9 (no dígitos de otros alfabetos); \Z: sin el salto de línea final que `$` deja pasar.
_TURNO_KEY = re.compile(r"^(\d{4}-\d{2}-\d{2})-(Dia|Noche)\Z", re.ASCII)
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\Z", re.ASCII)
_TS = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?\Z", re.ASCII)


# ---------------------------------------------------------------------------
# Fechas como las calcula V8
# ---------------------------------------------------------------------------

def _fecha_v8(f: str) -> "date | None":
    """`new Date(f + 'T12:00:00')`: AAAA-MM-DD con mes 1-12 y día 1-31 (el día que no existe se corre al mes
    siguiente); None donde V8 da Invalid Date."""
    m = _ISO.match(f)
    if not m:
        return None
    a, me, d = (int(x) for x in m.groups())
    if not (1 <= me <= 12 and 1 <= d <= 31) or a < 1:
        return None
    return date(a, me, 1) + timedelta(days=d - 1)


def _mas_un_dia(f: str) -> str:
    d = _fecha_v8(f)
    if d is None:
        raise ValueError("Invalid time value")   # toISOString() de una fecha inválida lanza RangeError
    return (d + timedelta(days=1)).isoformat()


def fecha_efectiva_turno(fecha, turno) -> str:
    """_fechaEfectivaTurno: el turno Noche fecha al día siguiente (trabaja en la madrugada)."""
    f = js.texto(js.o(fecha, ""))[:10]
    if js.texto(turno) != "Noche":
        return f
    return _mas_un_dia(f)


def _ref_turno(fecha_iso, turno) -> dict:
    """refTurno: la mitad del turno (Día → 15:00; Noche → 03:00 del día siguiente)."""
    f = js.texto(js.o(fecha_iso, ""))[:10]
    if js.texto(turno) == "Noche":
        return {"fecha": _mas_un_dia(f), "hora": "03:00"}
    return {"fecha": f, "hora": "15:00"}


def _sumar_un_dia_o_igual(f: str) -> str:
    """_restarDias(f, -1): un día más; si la fecha no se puede leer, la misma."""
    d = _fecha_v8(f)
    return f if d is None else (d + timedelta(days=1)).isoformat()


def ts_evento_turno(fecha, turno, hora) -> str:
    """_tsEventoTurno: el momento real de un evento anotado con hora dentro de un turno ('yyyy-MM-dd HH:mm')."""
    f = js.texto(js.o(fecha, ""))[:10]
    if not f:
        return ""
    h = fechas.hora_valida(hora)
    if not h:
        r = _ref_turno(f, turno)
        return r["fecha"] + " " + r["hora"]
    if js.texto(turno) == "Noche" and int(h[:2]) < 12:
        f = _sumar_un_dia_o_igual(f)
    return f + " " + h


def proc_nombre_ciclo(clave, hora) -> str:
    """_procNombreCiclo: «PRONO 20:03 HRS» / «SUPINACIÓN 07:30 HRS» (sin hora, el nombre pelado)."""
    base = "SUPINACIÓN" if js.texto(js.o(clave, "")).upper() == "SUPINO" else "PRONO"
    h = js.recortar(js.texto(js.o(hora, "")))
    return f"{base} {h} HRS" if h else base


def prono_sellar_ciclo(id_cama, turno_key, fecha, turno, datos: dict, evos=None) -> None:
    """_pronoSellarCiclo: sella PRONO_INICIO_TS / SUPINO_TS y cierra PRONO_HORAS al supinar."""
    if config.es_verdadero(datos.get("RESP_PRONO_EVENTO")):
        datos["PRONO_INICIO_TS"] = ts_evento_turno(fecha, turno, datos.get("RESP_PRONO_HORA"))
    if config.es_verdadero(datos.get("RESP_SUPINO_EVENTO")):
        ts = ts_evento_turno(fecha, turno, datos.get("RESP_SUPINO_HORA"))
        datos["SUPINO_TS"] = ts
        ini = js.o(datos.get("PRONO_INICIO_TS"), "") or prono_abierto_ts(id_cama, turno_key, evos)
        datos["PRONO_HORAS"] = fechas.horas_entre_ts(ini, ts) if js.verdad(ini) else ""


def _ms_local(texto) -> int:
    """`Date.parse(String(x)) || 0` para 'yyyy-MM-dd HH:mm[:ss]' (hora local del proyecto); 0 si no se puede."""
    m = _TS.match(js.texto(texto))
    if not m:
        return 0
    a, me, d, h, mi, se = (int(x or 0) for x in m.groups())
    try:
        return int(datetime(a, me, d, h, mi, se, tzinfo=fechas.zona()).timestamp() * 1000)
    except ValueError:
        return 0


# ---------------------------------------------------------------------------
# GET_CAMBIOS_NOCHE
# ---------------------------------------------------------------------------

def cambios_esta_noche(fecha, *, ahora, entregados: "list | None" = None) -> dict:
    """cambiosEstaNoche(fecha): qué dispositivos se cambian esta noche en la unidad (y cuáles quedaron atrasados).
    Cada cama trae el NOMBRE del paciente (Diego): su episodio se anota en `entregados`."""
    try:
        ref = js.texto(js.o(fecha, fechas.hoy(ahora)))[:10]
        por_cama = dispositivos.ventiladores_por_cama()
        salida = []
        for c in camas.leer_todos("CAMAS_ESTADO"):
            if not config.es_verdadero(c.get("OCUPADA")):
                continue
            disps = [{
                "k": x["k"], "nombre": x["nombre"], "icono": x["icono"], "etiqueta": x["fecha"],
                "fechaCambio": x["fechaCambio"], "estado": "vencido" if x["vence"] else "esta_noche",
                "diasAtraso": (x["dias"] - (x["frec"] - 1)) if x["vence"] else 0,
            } for x in dispositivos.estado_dispositivos(c, ref, por_cama)
                if x["aplica"] and (x["cambiaEstaNoche"] or x["vence"])]
            if disps:
                nombre = s(c.get("NOMBRE"))
                salida.append({"idCama": js.texto(c["ID_CAMA"]), "nombre": nombre, "dispositivos": disps})
                if nombre and entregados is not None:
                    entregados.append(js.texto(c["PATIENT_ID"]) if js.verdad(c.get("PATIENT_ID"))
                                      else f"sin-pid:cama:{js.texto(c['ID_CAMA'])}")
        salida.sort(key=lambda x: js.entero(x["idCama"]) or 0)
        return ok({"fecha": ref, "camas": salida})
    except Exception as e:  # noqa: BLE001
        return err(f"cambiosEstaNoche: {type(e).__name__}", INTERNO)


# ---------------------------------------------------------------------------
# ANEXAR_EVENTO
# ---------------------------------------------------------------------------

def _candado_coordinacion(token, ahora, persona, mensaje: str) -> dict:
    """El candado del ➕: {ok, firma} o el rechazo NO_AUTORIZADO (con token vencido, el de la sesión)."""
    ses = coordinacion.exigir_sesion(s(token), ahora, persona)
    if not ses.get("ok"):
        if js.verdad(token):
            return err(ses["error"], NO_AUTORIZADO)
        return err(mensaje, NO_AUTORIZADO)
    return {"ok": True, "firma": s(ses.get("firma"))}


def _procs_de(evo: dict) -> list:
    """`try { JSON.parse(evo.PROC_JSON || '[]') || [] } catch { [] }`."""
    try:
        procs = js.parse(js.texto(js.o(evo.get("PROC_JSON"), "[]")))
    except (ValueError, TypeError):
        return []
    return procs if js.verdad(procs) else []


def _con_procs(evo: dict, ciclo: dict, procs) -> dict:
    """Object.assign({}, evo, cicloCampos, {PROC_JSON, PROC_CANTIDAD, PROC_RESUMEN})."""
    if not isinstance(procs, list):     # procs.push / .length de algo que no es lista: TypeError en Diego
        raise TypeError("procs no es una lista")
    return {**evo, **ciclo, "PROC_JSON": js.stringify(procs), "PROC_CANTIDAD": len(procs),
            "PROC_RESUMEN": ", ".join("" if p is None else js.texto(p) for p in procs)}


def anexar_evento_rapido(datos: dict, ctx: dict, *, ahora) -> dict:
    """anexarEventoRapido(datos, ctx): un evento rápido del turno (procedimiento, cambio de dispositivo, cultivo u
    otro) a la línea de tiempo, a la estadística y al reloj de dispositivos."""
    datos = datos if isinstance(datos, dict) else {}
    ctx = ctx or {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        turno_key = s(datos.get("turnoKey"))
        tipo = s(datos.get("tipo"))
        hora = js.recortar(s(datos.get("hora")))
        detalle = js.recortar(s(datos.get("detalle")))
        if not id_cama or not turno_key or not tipo:
            return err("Faltan cama, turno o tipo de evento.", VALIDACION)
        m = _TURNO_KEY.match(turno_key)
        if not m:
            return err("TURNO_KEY inválido.", VALIDACION)
        fecha, turno = m.group(1), m.group(2)
        motivo = fecha_invalida(fecha, ahora)       # 2ª revisión del PR #52: ni turnos inexistentes ni futuros
        if motivo:
            return err(motivo, VALIDACION)
        fecha_ef = fecha_efectiva_turno(fecha, turno)
        hoy = fechas.hoy(ahora)

        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        pid_cama = s(cama.get("PATIENT_ID") if cama else "")
        pid_cli = js.recortar(s(datos.get("patientId")))
        # Una cama ocupada sin PATIENT_ID se nombra con el marcador `sin-pid:<cama>` (camas.pid_coincide): vale solo si
        # la cama sigue así bajo el candado, y entonces la evolución se ubica por la cama, como sin paciente.
        marca = pid_cli.startswith(camas.MARCA_SIN_PID)
        if marca and not camas.pid_coincide(pid_cli, cama, id_cama):
            return err("La cama " + id_cama + " ya tiene a otro paciente: actualiza con 🔄 y vuelve a intentarlo. "
                       "No se guardó nada.", VALIDACION)
        ubic = ubicar_evolucion_de_turno("" if marca else s(datos.get("patientId")), turno_key, id_cama)
        if ubic and ubic.get("ambigua"):
            return err("La cama " + id_cama + " tuvo dos pacientes en ese turno. Abre el turno desde el "
                       "Registro Diario, sobre la fila del paciente que quieres corregir.", VALIDACION)
        if ubic and not ubic.get("vivo"):           # 2ª revisión del PR #52: nada se escribe sobre el archivo
            return err("Esa evolución ya está en el archivo (el paciente egresó): no se le pueden anexar eventos.",
                       VALIDACION)
        if not cama and not ubic:
            return err("La cama " + id_cama + " no existe.", VALIDACION)

        evo = ubic["obj"] if ubic else None
        pid_evo = s(evo.get("PATIENT_ID")) if evo else ""
        if ubic:
            en_cama = not pid_evo or (bool(pid_cama) and pid_evo == pid_cama)
        else:
            en_cama = bool(cama) and config.es_verdadero(cama.get("OCUPADA"))
        pid = pid_evo if ubic else pid_cama
        # 2ª revisión del PR #52: sin paciente no hay evento (el hito sin PATIENT_ID lo heredaría el próximo
        # ocupante); sin evolución, el patientId del cliente tiene que ser el de la cama (pestaña vieja).
        if not (pid or (en_cama and pid_cama)):
            return err("La cama " + id_cama + " no tiene paciente en ese turno: no hay a quién anexarle el evento.",
                       VALIDACION)
        if not ubic and pid_cli and not marca and pid_cli != pid_cama:
            return err("La cama " + id_cama + " ya tiene a otro paciente: actualiza con 🔄 y vuelve a intentarlo. "
                       "No se guardó nada.", VALIDACION)
        firma = cortar_utf16(js.texto(js.o(ctx.get("firma"), "")), 60)   # solo la sesión, nunca datos.firma
        hr_txt = " " + hora + " hrs" if hora else ""

        es_pasado = fecha != hoy and fecha_ef != hoy
        firma_coord = ""
        if not en_cama or es_pasado:
            g = _candado_coordinacion(
                datos.get("coordToken"), ahora, ctx.get("email"),
                "Corregir un turno pasado —o de un paciente que ya no está en la cama— requiere clave de "
                "coordinación: entra en la pestaña 🔐 COORDINACIÓN y vuelve a intentarlo.")
            if not g.get("ok"):
                return g
            firma_coord = g["firma"]

        disp = next((d for d in dispositivos.EVENTO_DISPS if d["k"] == tipo), None)
        if disp:
            if not en_cama:
                return err("El cambio de " + disp["nombre"] + " no se puede anotar hacia atrás: el reloj del "
                           "filtro es de la cama " + id_cama + ", que hoy tiene a otro paciente.", VALIDACION)
            exigir_escrito(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama,
                                           {disp["campo"]: fecha_ef, "DISP_CONFIRMADO": True}), "el reloj de la cama")
            texto = disp["icono"] + " Cambio de " + disp["nombre"] + hr_txt + (" — " + detalle if detalle else "")
            tipo_hito = "dispositivo"
        elif tipo == "procedimiento":
            nombre_proc = js.recortar(s(datos.get("proc")))
            if not nombre_proc:
                return err("Indica el procedimiento del catálogo.", VALIDACION)
            if not ubic:
                return err("Primero guarda la evolución del turno; luego anexa el procedimiento. "
                           "Los turnos no se inventan hacia atrás.", VALIDACION)
            clave_pos = proc_clave_hito(nombre_proc)
            es_pos = clave_pos in ("PRONO", "SUPINO")
            ciclo: dict = {}
            if es_pos:
                if clave_pos == "PRONO" and config.es_verdadero(evo.get("RESP_PRONO_EVENTO")):
                    h = evo.get("RESP_PRONO_HORA")
                    return err("Este turno ya tiene registrada la pronación"
                               + (" de las " + js.texto(h) + " hrs" if js.verdad(h) else "")
                               + ". Si la hora no es esa, corrígela en la evolución del turno.", VALIDACION)
                if clave_pos == "SUPINO" and config.es_verdadero(evo.get("RESP_SUPINO_EVENTO")):
                    h = evo.get("RESP_SUPINO_HORA")
                    return err("Este turno ya tiene registrada la supinación"
                               + (" de las " + js.texto(h) + " hrs" if js.verdad(h) else "")
                               + ". Si la hora no es esa, corrígela en la evolución del turno.", VALIDACION)
                nombre_proc = proc_nombre_ciclo(clave_pos, hora)
                if clave_pos == "PRONO":
                    ciclo.update({"RESP_POS_PRONO": True, "RESP_POS_SUPINO": False, "RESP_PRONO_EVENTO": True,
                                  "RESP_PRONO_HORA": hora})
                else:
                    ciclo.update({"RESP_POS_SUPINO": True, "RESP_POS_PRONO": False, "RESP_SUPINO_EVENTO": True,
                                  "RESP_SUPINO_HORA": hora, "PRONO_INICIO_TS": js.o(evo.get("PRONO_INICIO_TS"), "")})
                cama_evo = s(js.o(evo.get("ID_CAMA"), id_cama))
                evos_ciclo = _filas_donde(ubic["hoja"], "ID_CAMA", cama_evo)
                prono_sellar_ciclo(cama_evo, turno_key, fecha, turno, ciclo, evos_ciclo)

            procs = _procs_de(evo)
            if isinstance(procs, list):
                procs.append(nombre_proc)
            repo.escribir_fila(ubic["hoja"], ubic["fila"], _con_procs(evo, ciclo, procs))
            if clave_pos != "SUPINO":
                repo.insertar("PROCEDIMIENTOS", {
                    "ID_PROC": ids.nuevo_uid("PROC", ahora), "ID_EVOLUCION": s(evo.get("ID_EVOLUCION")),
                    "ID_CAMA": s(js.o(evo.get("ID_CAMA"), id_cama)), "PATIENT_ID": pid_evo,
                    "FECHA": fecha, "TURNO": turno, "TIPO_PROC": "anexo", "NOMBRE_PROC": nombre_proc,
                    "DESCRIPCION": detalle, "AUTOR_EMAIL": s(ctx.get("email")), "TIMESTAMP": fechas.ahora_ts(ahora),
                })
            texto = (hito_anexo_prefijo(nombre_proc) + ("" if es_pos else hr_txt)
                     + (" — " + detalle if detalle else "") + " (anexo)")
            tipo_hito = "anexo"
        elif tipo == "cultivo":
            cult_tipo = js.recortar(s(datos.get("cultTipo")))
            if not cult_tipo:
                return err("Indica el tipo de cultivo.", VALIDACION)
            hallazgo = js.recortar(s(datos.get("cultHallazgo")))
            texto = "🧫 Cultivo " + cult_tipo + hr_txt + ": " + (hallazgo or "resultado pendiente")
            tipo_hito = "cultivo"
        elif tipo == "otro":
            if not detalle:
                return err("Describe el evento.", VALIDACION)
            texto = "📌 " + detalle + hr_txt
            tipo_hito = "evento"
        else:
            return err('Tipo de evento desconocido: "' + tipo + '"', VALIDACION)

        hito = {
            "idCama": s(js.o(evo.get("ID_CAMA") if evo else "", id_cama)),
            "patientId": pid, "fecha": fecha, "turno": turno, "tipo": tipo_hito,
            "texto": texto + (" · " + firma if firma else ""),
            "autor": firma, "autorEmail": s(ctx.get("email")),
        }
        if en_cama:
            camas.agregar_hito_interno(hito, ahora=ahora)
        else:
            camas.agregar_hito_sin_sync(hito, ahora=ahora)

        salida = {
            "entidad": "TIMELINE", "idCama": id_cama, "patientId": pid,
            "idEvolucion": s(evo.get("ID_EVOLUCION")) if evo else "",
            "accion": "evento rápido: " + texto
                      + (" · autorizado por coordinación (" + firma_coord + ")" if firma_coord else ""),
            "texto": texto,
        }
        if en_cama:
            cama_nueva = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
            salida["dispositivos"] = dispositivos.estado_dispositivos(cama_nueva, fecha_efectiva_turno(hoy, turno))
        return ok(salida)

    return con_candado("anexarEventoRapido", hacer)


# ---------------------------------------------------------------------------
# ANULAR_ANEXO
# ---------------------------------------------------------------------------

def _hitos_anexo_de_cama(id_cama: str) -> list:
    """[(fila, hito completo)] de TIMELINE con ID_CAMA === id_cama y TIPO 'anexo' (la base adelanta el superconjunto)."""
    definicion = esquema.hoja("TIMELINE")
    a_cama, a_tipo = definicion.columna("ID_CAMA").atributo, definicion.columna("TIPO").atributo
    filtro = ((Q(**{f"{a_cama}__contains": id_cama}) | Q(**{a_cama: ""}))
              & (Q(**{f"{a_tipo}__contains": "anexo"}) | Q(**{a_tipo: ""})))
    numeros = [f for f, c in repo.leer_columnas("TIMELINE", ("ID_CAMA", "TIPO"), filtro=filtro)
               if js.texto(c.get("ID_CAMA", "")) == id_cama and js.texto(c.get("TIPO", "")) == "anexo"]
    if not numeros:
        return []
    return [(f, completa("TIMELINE", celdas)) for f, celdas in sorted(repo.leer_filas("TIMELINE", numeros).items())]


def _filas_proc_exactas(id_proc: str) -> list:
    """Números de fila de PROCEDIMIENTOS con String(ID_PROC) === id_proc (repoEliminarDonde de Diego)."""
    attr = esquema.hoja("PROCEDIMIENTOS").columna("ID_PROC").atributo
    filtro = Q(**{f"{attr}__contains": id_proc}) | Q(**{attr: ""})
    return [f for f, c in repo.leer_columnas("PROCEDIMIENTOS", ("ID_PROC",), filtro=filtro)
            if js.texto(c.get("ID_PROC", "")) == id_proc]


def anular_anexo(datos: dict, ctx: dict, *, ahora) -> dict:
    """anularAnexo(datos, ctx): borra UN procedimiento anexado con el ➕ y sus otras dos caras (el hito y una
    instancia del nombre en PROC_JSON de la evolución), o nada."""
    datos = datos if isinstance(datos, dict) else {}

    def hacer():
        id_proc = s(datos.get("idProc"))
        if not id_proc:
            return err("Falta el identificador del anexo.", VALIDACION)
        fila_proc = repo.buscar("PROCEDIMIENTOS", "ID_PROC", id_proc)
        if not fila_proc:
            return err("Ese anexo ya no está en el registro (otro colega pudo haberlo borrado). Actualiza con 🔄.",
                       VALIDACION)
        if js.texto(fila_proc.get("TIPO_PROC", "")) != "anexo":
            return err("Solo se pueden borrar procedimientos anexados con el ➕. Los del guardado se corrigen "
                       "re-guardando la evolución del turno.", VALIDACION)
        fecha = stat_iso(fila_proc.get("FECHA"))
        turno = s(fila_proc.get("TURNO"))
        id_cama = s(fila_proc.get("ID_CAMA"))
        pid_proc = s(fila_proc.get("PATIENT_ID"))
        nombre = s(fila_proc.get("NOMBRE_PROC"))
        turno_key = fecha + "-" + turno

        ubic = ubicar_evolucion_de_turno(pid_proc, turno_key, id_cama)
        if ubic and ubic.get("ambigua"):
            return err("La cama " + id_cama + " tuvo dos pacientes en ese turno y el anexo no distingue cuál. "
                       "Repórtalo a coordinación.", VALIDACION)
        if ubic and not ubic.get("vivo"):           # 2ª revisión del PR #52: nada se borra del archivo
            return err("Esa evolución ya está en el archivo (el paciente egresó): su anexo no se puede borrar.",
                       VALIDACION)
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        pid_cama = s(cama.get("PATIENT_ID") if cama else "")
        evo = ubic["obj"] if ubic else None
        pid_evo = s(evo.get("PATIENT_ID")) if evo else ""
        if ubic:
            en_cama = not pid_evo or (bool(pid_cama) and pid_evo == pid_cama)
        else:
            en_cama = (bool(cama) and config.es_verdadero(cama.get("OCUPADA"))
                       and (not pid_proc or pid_proc == pid_cama))

        fecha_ef = fecha_efectiva_turno(fecha, turno)
        hoy = fechas.hoy(ahora)
        es_pasado = fecha != hoy and fecha_ef != hoy
        firma_coord = ""
        if not en_cama or es_pasado:
            g = _candado_coordinacion(
                datos.get("coordToken"), ahora, ctx.get("email"),
                "Borrar un anexo de un turno pasado —o de un paciente que ya no está en la cama— requiere clave de "
                "coordinación: entra en la pestaña 🔐 COORDINACIÓN y vuelve a intentarlo.")
            if not g.get("ok"):
                return g
            firma_coord = g["firma"]

        pref = hito_anexo_prefijo(nombre)
        cand = []
        for fila, h in _hitos_anexo_de_cama(id_cama):
            if stat_iso(h.get("FECHA")) != fecha or js.texto(h.get("TURNO")) != turno:
                continue
            hp = s(h.get("PATIENT_ID"))
            if pid_proc and hp and hp != pid_proc:
                continue
            if s(h.get("TEXTO")).startswith(pref):
                cand.append((fila, h))
        if not cand:
            return err("No se encontró el hito de ese anexo en la línea de tiempo, así que NO se borró nada: borrar "
                       "solo la fila dejaría el registro y la línea de tiempo diciendo cosas distintas. Repórtalo.",
                       VALIDACION)
        ts_ref = _ms_local(s(fila_proc.get("TIMESTAMP")))
        cand.sort(key=lambda t: abs(_ms_local(s(t[1].get("TIMESTAMP"))) - ts_ref))
        fila_hito = cand[0][0]

        repo.borrar_filas("TIMELINE", [fila_hito])
        repo.borrar_filas("PROCEDIMIENTOS", _filas_proc_exactas(id_proc))
        if evo:
            procs = _procs_de(evo)
            i = next((k for k, p in enumerate(procs) if isinstance(p, str) and p == nombre), -1) \
                if isinstance(procs, list) else -1
            if i != -1:
                procs.pop(i)
            ciclo: dict = {}
            if proc_clave_hito(nombre) == "PRONO" and config.es_verdadero(evo.get("RESP_PRONO_EVENTO")):
                ciclo = {"RESP_POS_PRONO": False, "RESP_PRONO_EVENTO": False, "RESP_PRONO_HORA": "",
                         "PRONO_INICIO_TS": ""}
            if i != -1 or ciclo:
                repo.escribir_fila(ubic["hoja"], ubic["fila"], _con_procs(evo, ciclo, procs))

        camas._sincronizar_timeline_cama(id_cama)
        # Diego vacía la tarjeta solo si la cama se queda sin hitos; pero la tarjeta muestra los del episodio vigente
        # y `_sincronizar_timeline_cama` no la toca si ese episodio se quedó sin ninguno (aunque queden hitos de
        # ocupantes anteriores): el anexo borrado seguiría en la tarjeta. Revisión de seguridad del PR #52.
        cama_ahora = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        pid_ahora = s(cama_ahora.get("PATIENT_ID") if cama_ahora else "")
        quedan = [h for h in _filas_donde("TIMELINE", "ID_CAMA", id_cama)
                  if not pid_ahora or not s(h.get("PATIENT_ID")) or s(h.get("PATIENT_ID")) == pid_ahora]
        if cama_ahora and not quedan:
            exigir_escrito(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {"TIMELINE_JSON": "[]"}),
                           "la tarjeta de la cama")
        return ok({
            "entidad": "PROCEDIMIENTOS", "idCama": id_cama, "patientId": js.o(pid_proc, pid_evo),
            "idEvolucion": s(evo.get("ID_EVOLUCION")) if evo else "",
            "accion": "anexo anulado: " + nombre + " (" + turno_key + ")"
                      + (" · autorizado por coordinación (" + firma_coord + ")" if firma_coord else ""),
            "nombre": nombre,
        })

    return con_candado("anularAnexo", hacer)
