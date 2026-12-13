"""`api(accion, datos, token)` de la pantalla del RCE (v2/api.gs, commit de Diego 499358a), sobre el registro de
acciones por familia (`rce.api.registro`).

Orden, como Diego: `datos || {}` → GET_LOGIN_INFO pública → `autorizar(token, PLAN_FIRMA_KINE || firmaKine)` →
la acción. Una acción auditada pasa por `_auditar`: si sale bien, una fila en AUDIT_LOG; si es un rechazo VALIDACION,
`<ACCION>_RECHAZADO` con el motivo (300 caracteres). Toda acción que escribe corre en UNA transacción con su registro de
accesos y su línea (`rce.logica.indivisible`; diferencia deliberada): o quedan todos o ninguno. Una excepción responde `Error en <accion>: <tipo>` (INTERNO), sin
el mensaje (puede traer datos). Las acciones que entregan nombre o RUT dejan una fila en el registro de accesos."""
import copy
import logging
from datetime import datetime

from rce.logica import auditoria, candado, indivisible, js, repo
from tens.formato import cortar_utf16

from . import pid_pantalla, registro, solo_lectura, topes
from .autorizacion import autorizar

registro_log = logging.getLogger("rce")

VALIDACION, INTERNO, LOCK_TIMEOUT = "VALIDACION", "INTERNO", "LOCK_TIMEOUT"

# Cambian una clave o un PIN, que viven en la base `default`: no hay transacción común con la bitácora. Cada una cuida
# el orden (`coordinacion.cambiar_clave` explica cuál y su límite).
EN_LA_OTRA_BASE = frozenset(("COORD_CAMBIAR_CLAVE", "COORD_RESTABLECER", "COORD_PIN_RESTABLECER"))
# Lee y calcula largo antes de escribir una fila: toma el candado solo, al final, para no frenar a la unidad.
SIN_CANDADO_AL_EMPEZAR = frozenset(("GENERAR_REM",))
# Escriben en el paciente que está en `idCama` y su respuesta, como la de Diego, no dice cuál es.
DEL_PACIENTE_EN_LA_CAMA = frozenset(("CONFIRMAR_DISPOSITIVOS", "EQUIPO_CHECK", "EQUIPO_FILTRO_FECHA", "GSA_PEGAR",
                                     "GUARDAR_HISTORIA_ENTREGA", "GUARDAR_IDENTIFICACION", "GUARDAR_METAS"))
SIN_BITACORA = ("No se pudo dejar registro de este cambio. No se guardó nada: vuelve a intentarlo. Si se repite, avisa a "
                "coordinación.")
OCUPADO = "Sistema ocupado (otra escritura en curso). Reintenta."


def modo_de(nombre: str) -> str:
    """Cómo corre una acción: «otra_base», «lectura» o «indivisible» (toda la que no esté declarada lectura)."""
    if nombre in EN_LA_OTRA_BASE:
        return "otra_base"
    if solo_lectura.es_lectura(nombre) and nombre != "GENERAR_REM":   # escribe ESTADISTICAS_REM
        return "lectura"
    return "indivisible"


def err(msg: str, codigo: str) -> dict:
    return {"ok": False, "error": msg, "codigo": codigo}


def _en_la_cama(datos: dict) -> dict:
    """{idCama, patientId} de quien está ahora en la cama del pedido."""
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(js.o(datos.get("idCama"), ""))) or {}
    return {"idCama": cama.get("ID_CAMA", ""), "patientId": js.texto(js.o(cama.get("PATIENT_ID"), ""))}


def _de_las_dos_camas(datos: dict) -> list:
    """Las camas de un intercambio rechazado, cada una con quien está en ella."""
    camas = dict.fromkeys(js.texto(js.o(datos.get("idCama" + x), datos.get("id" + x), "")) for x in "AB")
    return [{"idCama": cortar_utf16(c, 20), "patientId": _en_la_cama({"idCama": c})["patientId"]} for c in camas]


def _auditar(ctx: dict, accion: str, r: dict, datos: dict, ahora: datetime, extra=None) -> dict:
    """`extra` = {idCama, patientId} que la acción pasa aparte (`_auditoria`, fuera de la respuesta) cuando su
    respuesta, como la de Diego, no los trae (familia 2e, revisión del PR #52). Una lista, si son varios pacientes: una
    línea por cada uno."""
    if isinstance(r, dict) and r.get("ok"):
        d = r.get("data") if isinstance(r.get("data"), dict) else {}
        if extra is None and accion in DEL_PACIENTE_EN_LA_CAMA:
            extra = _en_la_cama(datos)
        for x in extra if isinstance(extra, list) else [extra if isinstance(extra, dict) else {}]:
            auditoria.auditar(ahora, email=ctx["email"], firma=ctx["firma"], accion=accion,
                              entidad=js.o(d.get("entidad"), ""),
                              id_entidad=js.o(d.get("idCama"), d.get("idEvolucion"), d.get("id"), x.get("idCama"), ""),
                              patient_id=js.o(d.get("patientId"), x.get("patientId"), ""),
                              resumen=js.o(d.get("accion"), accion) + js.o(x.get("detalle"), ""))
    elif isinstance(r, dict) and r.get("ok") is False and r.get("codigo") == VALIDACION:
        for x in _de_las_dos_camas(datos) if accion == "INTERCAMBIAR_CAMAS" else [datos]:
            auditoria.auditar(ahora, email=ctx["email"], firma=ctx["firma"], accion=accion + "_RECHAZADO", entidad="",
                              id_entidad=js.o(x.get("idCama"), x.get("idEvolucion"), x.get("id"), ""),
                              patient_id=js.o(x.get("patientId"), ""),
                              resumen=cortar_utf16(js.texto(js.o(r.get("error"), "")), 300),
                              tolerante=True)   # no hay cambio que deshacer: mejor que llegue el motivo del rechazo
    return r


def _hacer(hallada, datos: dict, ctx: dict, ahora: datetime) -> tuple:
    """(respuesta, extra de `_auditoria`, episodios cuya identidad salió)."""
    entregados: list = []
    r = hallada.hacer(datos, ctx, ahora, entregados) if hallada.identidad else hallada.hacer(datos, ctx, ahora)
    extra = r.pop("_auditoria", None) if isinstance(r, dict) else None   # nunca viaja a la pantalla
    return r, extra, entregados


def _anotar(hallada, hecho: tuple, datos: dict, ctx: dict, ahora: datetime, origen: str) -> dict:
    """El registro de accesos y la línea de bitácora de lo hecho."""
    r, extra, entregados = hecho
    if entregados:
        from movil import accesos
        accesos.registrar(ahora=ahora, quien=ctx["email"], desde=origen, accion="rce:" + hallada.nombre,
                          episodios=entregados)
    return _auditar(ctx, hallada.nombre, r, datos, ahora, extra) if hallada.auditada else r


def _correr(hallada, datos: dict, ctx: dict, ahora: datetime, origen: str) -> dict:
    return _anotar(hallada, _hacer(hallada, datos, ctx, ahora), datos, ctx, ahora, origen)


def _escribir(hallada, datos: dict, ctx: dict, ahora: datetime, origen: str) -> dict:
    """La acción y sus anotaciones en una transacción. Un rechazo se deshace entero y se anota después, aparte."""
    ultima = {}

    def vuelta():
        # Copia: un interbloqueo repite la acción, y alguna completa `datos` al validar.
        ultima["datos"] = copy.deepcopy(datos)
        ultima["hecho"] = hecho = _hacer(hallada, ultima["datos"], ctx, ahora)
        return _anotar(hallada, hecho, ultima["datos"], ctx, ahora, origen) if hecho[0].get("ok") else hecho[0]

    r = indivisible.todo_o_nada(vuelta, con_candado=hallada.nombre not in SIN_CANDADO_AL_EMPEZAR)
    return r if r.get("ok") else _anotar(hallada, ultima["hecho"], ultima["datos"], ctx, ahora, origen)


def api(accion, datos, token, ahora: datetime, origen: str = "", pantalla: bool = False) -> dict:
    """`pantalla=True` cuando la petición viene de la pantalla servida por Django (cookie de sesión): las acciones de
    cama exigen el paciente que la pantalla tenía a la vista (`pid_pantalla`, arreglo A2)."""
    datos = datos if isinstance(datos, dict) else {}
    hallada = registro.buscar(accion)
    cortada = solo_lectura.corta_pantalla(accion)   # interruptor de solo lectura (bloque 4a): antes de todo
    if cortada:
        return cortada
    if hallada is not None and hallada.publica:
        return hallada.hacer(datos, None, ahora)
    auth = autorizar(token, js.o(datos.get("PLAN_FIRMA_KINE"), datos.get("firmaKine"), ""), ahora)
    if not auth["ok"]:
        return auth
    ctx = {"email": auth["email"], "firma": auth["firma"], "dev": auth["dev"], "pantalla": bool(pantalla)}
    id_malo = topes.ids_seguros(datos)   # ids sin comillas ni código (revisión del PR #64): antes de toda acción
    if id_malo:
        return id_malo
    try:
        if hallada is None:
            if isinstance(accion, str) and accion in registro.RETIRADAS:   # Diego 7.29: «Acción desconocida»
                return err(registro.RETIRADAS[accion], VALIDACION)
            familia = registro.familia_de(accion)
            if familia is None:
                return err(f'Acción desconocida: "{js.texto(accion)}"', VALIDACION)
            return err(f'La acción "{accion}" todavía no está en este servidor (familia {familia} de la mudanza).', INTERNO)
        falta = pid_pantalla.falta_paciente(hallada.nombre, datos) if pantalla else None
        if falta:
            return _auditar(ctx, hallada.nombre, falta, datos, ahora) if hallada.auditada else falta
        hacer = _escribir if modo_de(hallada.nombre) == "indivisible" else _correr
        return hacer(hallada, datos, ctx, ahora, origen)
    except candado.Ocupado:
        return err(OCUPADO, LOCK_TIMEOUT)
    except indivisible.BitacoraFallo:
        if modo_de(hallada.nombre) == "lectura":
            return err(f"Error en {hallada.nombre}: no se pudo dejar registro del acceso.", INTERNO)
        return err(SIN_BITACORA, INTERNO)
    except Exception as e:  # noqa: BLE001 — como el try/catch de api(): err('Error en …'), sin datos en el mensaje
        registro_log.error("rce.api: error interno en %s (%s)", hallada.nombre if hallada else "?", type(e).__name__)
        return err(f"Error en {js.texto(accion)}: {type(e).__name__}", INTERNO)
