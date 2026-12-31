"""Familia 2a: arranque, catálogos, config y utilidades (v2/api.gs, infra_util.gs, svc_docs.gs, svc_camas.gs;
commit de Diego 499358a)."""
import re

from rce.logica import camas, catalogos, cierre, config, evoluciones, fechas, js, kinesiologos, notificaciones, repo, turnos

from tens.formato import largo_utf16

from .. import solo_lectura
from ..registro import accion

ok, err = camas.ok, camas.err
_HISTORICO = re.compile(r"^HISTORICO_(\d{4})$")
_PESTANAS = ("G", "P", "D", "E", "A", "V")
# Topes de largo (revisión de seguridad del PR #44; Diego no los tiene). La portada es un nombre de degradado o una
# URL https; el nombre de una fase, un rótulo corto. Más largo: rechazo VALIDACION (y se audita `_RECHAZADO`).
MAX_BANNER = 2000
MAX_FASE = 80
# El sello de versión del aviso: Diego ya ignora más de 60 caracteres; aquí, además, solo letras, dígitos, «.»,
# «-» y «_» (como los sellos reales, p. ej. «7.18-ctaf-sin-vol-min»), para que el buzón no reciba texto libre.
_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,59}$")


@accion("GET_LOGIN_INFO", publica=True)
def get_login_info(datos, ctx, ahora):
    return ok({"clientId": config.valor("OAUTH_CLIENT_ID", "")})


@accion("WHOAMI")
def whoami(datos, ctx, ahora):
    return ok({"email": ctx["email"], "firma": ctx["firma"], "dev": bool(ctx["dev"])})


@accion("GET_FECHA_HOY")
def get_fecha_hoy(datos, ctx, ahora):
    return ok({"fecha": fechas.hoy(ahora), "timestamp": fechas.ahora_ts(ahora)})


@accion("GET_CATALOGO")
def get_catalogo(datos, ctx, ahora):
    return ok(catalogos.catalogo(js.o(datos.get("tipo"), "")))


def _entero(clave, defecto):
    return js.entero(config.valor(clave, str(defecto))) or defecto   # parseInt(leerConfig(…)) || defecto


def _decimal(clave, defecto):
    n = camas.flotante(config.valor(clave, str(defecto)))
    return defecto if n != n or n == 0 else camas.numero_js(n)   # parseFloat(…) || defecto


def config_ui() -> dict:
    """_configUI (compartida por GET_CONFIG_UI y GET_BOOT)."""
    aviso = js.entero(config.valor("AVISO_FIN_TURNO_MIN", "30"))
    return {
        "CPAX_ACTIVO": config.valor("CPAX_ACTIVO", "TRUE") != "FALSE",
        "NUM_CAMAS": _entero("NUM_CAMAS", 18),
        "TURNO_DIA_INICIO": _entero("TURNO_DIA_INICIO", 9),
        "TURNO_NOCHE_INICIO": _entero("TURNO_NOCHE_INICIO", 21),
        "SALIDA_TURNO_DIA": config.valor("SALIDA_TURNO_DIA", "20:00"),
        "SALIDA_TURNO_NOCHE": config.valor("SALIDA_TURNO_NOCHE", "08:00"),
        "AVISO_FIN_TURNO_MIN": 30 if aviso is None else aviso,
        "AVISO_FIN_TURNO_REPETIR": config.valor("AVISO_FIN_TURNO_REPETIR", "FALSE") == "TRUE",
        "EDITOR_TEXTO_DEMO": config.valor("EDITOR_TEXTO_DEMO", "FALSE") == "TRUE",
        "PLANTILLAS_ACTIVAS": config.valor("PLANTILLAS_ACTIVAS", "FALSE") == "TRUE",
        "EVOLUCION_GRILLA": js.texto(config.valor("EVOLUCION_GRILLA", "TRUE")).upper() != "FALSE",
        "TEXTO_CONCISO": js.texto(config.valor("TEXTO_CONCISO", "TRUE")).upper() != "FALSE",
        "EVAL_DIAS_ALERTA": _entero("EVAL_DIAS_ALERTA", 5),
        "VM_POR_HORAS": js.recortar(js.texto(js.o(config.valor("VM_POR_HORAS", "TRUE"), "TRUE"))).upper() != "FALSE",
        "CUFF_MIN": _entero("CUFF_MIN", 20),
        "CUFF_MAX": _entero("CUFF_MAX", 30),
        "SYNAPSE_URL": js.recortar(js.texto(js.o(config.valor("SYNAPSE_URL", ""), ""))),
        "LIS_URL": js.recortar(js.texto(js.o(config.valor("LIS_URL", ""), ""))),
        "FIESTAS_PATRIAS": js.recortar(js.texto(js.o(config.valor("FIESTAS_PATRIAS", "16-20"), ""))),
        "PTT_OK": _decimal("PTT_OK", 10),
        "PTT_ALERTA": _decimal("PTT_ALERTA", 12),
        "BANNERS": {t: config.valor("BANNER_" + t, "") for t in _PESTANAS},
        "CAT_DEF": catalogos.cat_matrices(),
    }


@accion("GET_CONFIG_UI")
def get_config_ui(datos, ctx, ahora):
    return ok(config_ui())


@accion("SET_BANNER", auditada=True)
def set_banner(datos, ctx, ahora):
    tab = js.texto(js.o(datos.get("tab"), ""))
    if tab not in _PESTANAS:
        return err("Pestaña inválida.", camas.VALIDACION)
    valor = js.texto(js.o(datos.get("valor"), ""))
    if largo_utf16(valor) > MAX_BANNER:
        return err(f"La portada es demasiado larga (máximo {MAX_BANNER} caracteres).", camas.VALIDACION)
    config.escribir("BANNER_" + tab, valor)
    return ok({"entidad": "CONFIG", "accion": "portada " + tab, "valor": valor})


@accion("AGREGAR_FASE", auditada=True)
def agregar_fase(datos, ctx, ahora):
    if largo_utf16(js.recortar(js.texto(js.o(datos.get("nombre"), "")))) > MAX_FASE:
        return err(f"El nombre de la fase es demasiado largo (máximo {MAX_FASE} caracteres).", camas.VALIDACION)
    return catalogos.agregar_fase_clinica(datos.get("nombre"))


@accion("GET_DOCUMENTOS")
def get_documentos(datos, ctx, ahora):
    """Diferencia deliberada: los documentos de la unidad viven en una carpeta de Drive que este servidor no lee."""
    return err("Los documentos de la unidad siguen en Drive: este servidor todavía no los lista.", camas.NO_ENCONTRADO)


@accion("GET_HISTORICOS")
def get_historicos(datos, ctx, ahora):
    """obtenerHistoricos: {año: enlace a la planilla histórica} desde CONFIG HISTORICO_<año> (gana la última fila)."""
    salida = {}
    for r in repo.leer("CONFIG"):
        m = _HISTORICO.match(js.texto(js.o(r.get("CLAVE"), "")))
        if m and js.recortar(js.texto(js.o(r.get("VALOR"), ""))):
            salida[m[1]] = "https://docs.google.com/spreadsheets/d/" + js.recortar(js.texto(r["VALOR"]))
    return ok(salida)


def _con_identidad(filas, campos, entregados: list, marca: str) -> None:
    """Anota el PATIENT_ID de cada fila que entrega nombre o RUT. Si la fila trae nombre o RUT pero no PATIENT_ID
    (revisión de seguridad del PR #44), anota un marcador `sin-pid:<marca>:<cama>` para que el acceso quede igual."""
    for f in filas:
        if not any(js.verdad(f.get(c)) for c in campos):
            continue
        if js.verdad(f.get("PATIENT_ID")):
            entregados.append(js.texto(f["PATIENT_ID"]))
        else:
            entregados.append(f"sin-pid:{marca}:{js.texto(js.o(f.get('ID_CAMA'), '?'))}")


def version_aceptable(version) -> bool:
    v = js.recortar(js.texto(js.o(version, "")))
    return not v or bool(_VERSION.match(v))


@accion("GET_BOOT", identidad=True)
def get_boot(datos, ctx, ahora, entregados):
    """obtenerBoot: todo lo que el arranque necesita en una respuesta."""
    try:
        try:
            if version_aceptable(datos.get("version")) and not solo_lectura.activo():
                notificaciones.notif_version_vista(datos.get("version"), ahora)
        except Exception:  # noqa: BLE001 — como Diego: la versión vista nunca rompe el arranque
            pass
        fecha = js.o(datos.get("fecha"), fechas.hoy(ahora))
        r_camas = camas.obtener_todas_las_camas(ahora=ahora)
        r_evos = evoluciones.obtener_evos_del_dia(fecha, ahora)
        asignacion = None
        if js.verdad(datos.get("key")):
            r_a = turnos.obtener_asignacion_turno(datos["key"])
            if r_a.get("ok"):
                asignacion = r_a["data"]
        try:
            notifs = notificaciones.notif_listar({})["data"]["notifs"]
        except Exception:  # noqa: BLE001
            notifs = []
        lista_camas = [camas.para_pantalla(c) for c in r_camas["data"]] if r_camas.get("ok") else []
        lista_evos = r_evos["data"] if r_evos.get("ok") else []
        _con_identidad(lista_camas, ("NOMBRE", "RUT"), entregados, "cama")
        _con_identidad(lista_evos, ("PAC_NOMBRE",), entregados, "evo")
        return ok({
            "yo": {"email": ctx["email"], "firma": ctx["firma"], "dev": bool(ctx["dev"])},
            "config": config_ui(),
            "fases": catalogos.catalogo("FASE_CLINICA"),
            "plantillas": evoluciones.plantillas_listar(),
            "cumples": kinesiologos.cumpleanos_de_hoy(fecha),
            "equipo": kinesiologos.equipo_de_la_hoja(),
            "camas": lista_camas,
            "evos": lista_evos,
            "asignacion": asignacion,
            "ahora": fechas.ahora_ts(ahora),
            "cierre": cierre.aviso_cierre_anio(ahora),
            "alertas": notificaciones.alertas_unidad(fecha, ahora),
            "notifs": notifs,
        })
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerBoot: {type(e).__name__}", camas.INTERNO)
