"""El permiso del PC de respaldo (MOVIL_PC_RESPALDO, apagado por defecto): guarda las hojas APK sin que nadie tenga la
sesión abierta. La sesión vence a las 09:00 y a las 21:00; este permiso no, y por eso puede muy poco:

- lo da Coordinación (o un administrador) desde ese PC, con su sesión y su clave; se ve y se quita desde cualquier PC;
- solo baja los pacientes con APK firmada y sus APK (`respaldoLeer`), sin nombre ni RUT, y pide el RUT de ellos
  (`respaldoRun`) mientras están en cama o hasta MOVIL_RESPALDO_DIAS_EGRESO días después del egreso;
- no escribe nada clínico, no abre sesión, no sirve para ninguna otra acción, y cada RUT que sale queda en el registro de
  accesos a nombre del PC. Sin ese registro no sale;
- se apaga solo a los DIAS_SIN_USO días sin uso.

Del token se guarda solo su huella SHA-256. El RUT se busca por el episodio del RCE (PATIENT_ID), nunca por la cama."""
import functools
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.db import OperationalError, transaction

from rce.logica import camas, config, fechas, js, repo
from tens.formato import iso
from tens.servicio import acceso

from . import accesos, auditoria, dotacion, ingreso, registros
from .models import PcRespaldo

MAX_PC = 3
MAX_EPISODIOS = 50
DIAS_SIN_USO = 30
INVALIDO = {"ok": False, "error": "PERMISO_INVALIDO"}


def activo() -> bool:
    """Con la sesión exigida: sin ella cualquiera lee sin permiso, y no habría a quién creerle al darlo."""
    return bool(getattr(settings, "MOVIL_PC_RESPALDO", False)) and ingreso.sesion_exigida()


def _ocupada_se_reintenta(accion):
    @functools.wraps(accion)
    def envuelta(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
        try:
            return accion(cuerpo, ahora, origen)
        except OperationalError as e:
            if acceso.base_ocupada(e):
                return acceso.error("OCUPADO_REINTENTAR")
            raise
    return envuelta


# ---------------------------------------------------------------------------
# Dar, ver y quitar (con sesión; la puerta ya la revisó)
# ---------------------------------------------------------------------------

def _coordinador(cuerpo: dict, ahora: datetime) -> "str | None":
    """El correo de la sesión si HOY es de Coordinación o administrador en la dotación."""
    correo = ingreso.sesion_vigente(cuerpo.get("sesion"), ahora)
    ficha = dotacion.ficha(correo) if correo else None
    return correo if ficha and (ficha["rol"].startswith("COORD") or ficha["admin"]) else None


def _vivos(ahora: datetime):
    return PcRespaldo.objects.filter(quitado_en=None, ultimo_uso__gt=ahora - timedelta(days=DIAS_SIN_USO))


def _lista(ahora: datetime) -> list:
    return [{"id": p.pk, "nombre": p.nombre, "dadoPor": p.dado_por, "creado": iso(p.creado), "ultimoUso": iso(p.ultimo_uso)}
            for p in _vivos(ahora).order_by("id")]


@_ocupada_se_reintenta
def autorizar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _coordinador(cuerpo, ahora)
    if correo is None:
        return acceso.error("NO_AUTORIZADO")
    nombre = js.recortar(js.texto(js.o(cuerpo.get("nombre"), "")))[:40]
    if not nombre:
        return acceso.error("FALTA_NOMBRE")
    _, rechazo = ingreso.probar_clave(correo, cuerpo.get("pin"), ahora, origen)
    if rechazo:
        return rechazo
    token = secrets.token_hex(32)
    with transaction.atomic():
        if len(list(_vivos(ahora).select_for_update())) >= MAX_PC:
            return acceso.error("RESPALDO_TOPE")
        pc = PcRespaldo.objects.create(huella=acceso.sha256(token), nombre=nombre, dado_por=correo[:254], creado=ahora,
                                       ultimo_uso=ahora)
        auditoria.registrar(ahora, correo, "pc_respaldo_autorizado", nombre, obligatoria=True)   # sin línea no hay permiso
    return {"ok": True, "permiso": token, "id": pc.pk, "nombre": nombre}


def listar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    if _coordinador(cuerpo, ahora) is None:
        return acceso.error("NO_AUTORIZADO")
    return {"ok": True, "equipos": _lista(ahora)}


@_ocupada_se_reintenta
def quitar(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo, pk = _coordinador(cuerpo, ahora), cuerpo.get("id")
    if correo is None:
        return acceso.error("NO_AUTORIZADO")
    if not isinstance(pk, int) or isinstance(pk, bool) or not 0 < pk < 2 ** 63:
        return acceso.error("RESPALDO_NO_EXISTE")
    with transaction.atomic():
        pc = PcRespaldo.objects.select_for_update().filter(pk=pk, quitado_en=None).first()
        if pc is None:
            return acceso.error("RESPALDO_NO_EXISTE")
        PcRespaldo.objects.filter(pk=pk).update(quitado_en=ahora)
        auditoria.registrar(ahora, correo, "pc_respaldo_quitado", pc.nombre, obligatoria=True)
    return {"ok": True, "equipos": _lista(ahora)}


# ---------------------------------------------------------------------------
# Lo que puede el PC (sin sesión, con su permiso)
# ---------------------------------------------------------------------------

def _pc(cuerpo: dict, ahora: datetime) -> "PcRespaldo | None":
    token = cuerpo.get("permiso")
    if not isinstance(token, str) or len(token) != 64:
        return None
    pc = _vivos(ahora).filter(huella=acceso.sha256(token)).first()
    if pc is not None and ahora - pc.ultimo_uso > timedelta(hours=1):
        PcRespaldo.objects.filter(pk=pc.pk, quitado_en=None).update(ultimo_uso=ahora)
    return pc


def _con_apk() -> set:
    return {js.texto(celda) for _, celda in repo.columna(registros.HOJAS["apk"], "episodioId")} - {""}


def _quitados() -> set:
    """Estadías que ya no valen por sí solas: unidas a otra o borradas. El PC las resuelve cuando alguien entra."""
    try:
        borrados = js.parse(config.propiedad("MOVIL_EPISODIOS_BORRADOS") or "[]")
    except ValueError:
        borrados = []
    return set(registros.mapa_reasignados()) | {js.texto(b) for b in (borrados if isinstance(borrados, list) else [])}


@_ocupada_se_reintenta
def leer(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    if _pc(cuerpo, ahora) is None:
        return dict(INVALIDO)
    desde = js.texto(js.o(cuerpo.get("desde"), ""))
    con_apk, fuera = _con_apk(), _quitados()
    sirve = [e for e in con_apk if e not in fuera]

    def de(hoja: str, d: str) -> list:
        validos = set(sirve)
        return [r for r in registros.leer_hoja(registros.HOJAS[hoja], d)
                if isinstance(r, dict) and js.texto(js.o(r.get("episodioId"), "")) in validos]

    apk = de("apk", desde)
    # La ficha de quien recibe su primera APK puede ser muy anterior a `desde`: va entera.
    nuevos = {js.texto(a.get("episodioId")) for a in apk}
    recientes = de("episodios", desde)
    vistos = {js.texto(r.get("id")) for r in recientes}
    viejos = [r for r in (de("episodios", "") if desde and nuevos else [])
              if js.texto(r.get("episodioId")) in nuevos and js.texto(r.get("id")) not in vistos]
    return {"ok": True, "episodios": viejos + recientes, "apk": apk, "epoca": config.propiedad("MOVIL_DATOS_EPOCA") or "",
            "servidorEn": iso(ahora)}


def _pid_de(episodios: set) -> dict:
    """{episodio: PATIENT_ID} según la ficha más nueva del celular, o el propio id si nació del RCE (`rce-<pid>`)."""
    salida, marca = {}, {}
    for r in registros.leer_hoja(registros.HOJAS["episodios"], ""):
        ep = js.texto(js.o(r.get("episodioId"), "")) if isinstance(r, dict) else ""
        if ep not in episodios:
            continue
        en = js.texto(js.o(r.get("registradoEn"), ""))
        if ep in marca and en < marca[ep]:
            continue
        marca[ep] = en
        pid = r.get("pidRce")
        salida[ep] = pid if isinstance(pid, str) and pid else (ep[4:] if ep.startswith("rce-") else "")
    return {ep: pid for ep, pid in salida.items() if pid}


def _rut_de(pids: set, ahora: datetime) -> dict:
    """{PATIENT_ID: RUT} de quien está en cama o egresó hace poco. Ante dos RUT distintos para un mismo episodio, ninguno."""
    hallados: dict = {}
    for c in repo.leer("CAMAS_ESTADO"):
        pid = js.texto(c.get("PATIENT_ID", ""))
        if pid in pids and config.es_verdadero(c.get("OCUPADA")):
            hallados.setdefault(pid, set()).add(js.texto(c.get("RUT", "")))
    dias, hoy = settings.MOVIL_RESPALDO_DIAS_EGRESO, fechas.hoy(ahora)
    filas = [fila for fila, pid in repo.columna("ARCHIVO_PACIENTES", "PATIENT_ID")
             if js.texto(pid) in pids and js.texto(pid) not in hallados]
    archivados = repo.leer_columnas("ARCHIVO_PACIENTES", ("PATIENT_ID", "FECHA_EGRESO", "RUT"), filas=filas) if filas else []
    for _, a in archivados:
        pasaron = fechas.dias_entre(a.get("FECHA_EGRESO"), hoy) if js.verdad(a.get("FECHA_EGRESO")) else None
        if isinstance(pasaron, (int, float)) and pasaron == pasaron and 0 <= pasaron <= dias:
            hallados.setdefault(js.texto(a["PATIENT_ID"]), set()).add(js.texto(a.get("RUT", "")))
    salida = {}
    for pid, ruts in hallados.items():
        buenos = {camas.rut_para_comparar(r) for r in ruts if camas.rut_identifica(r)}
        if len(buenos) == 1:
            salida[pid] = buenos.pop()
    return salida


@_ocupada_se_reintenta
def runs(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    pc = _pc(cuerpo, ahora)
    if pc is None:
        return dict(INVALIDO)
    pedidos = cuerpo.get("episodios")
    pedidos = {e for e in (pedidos if isinstance(pedidos, list) else [])[:MAX_EPISODIOS] if isinstance(e, str) and e}
    pedidos = (pedidos & _con_apk()) - _quitados()   # solo de quien tiene una hoja que guardar
    pid_de = _pid_de(pedidos) if pedidos else {}
    rut_de = _rut_de(set(pid_de.values()), ahora) if pid_de else {}
    entregados = [{"episodioId": ep, "rut": rut_de[pid]} for ep, pid in pid_de.items() if pid in rut_de]
    # Si no se puede anotar, la excepción sube y no sale ningún RUT.
    accesos.registrar(ahora=ahora, quien=f"pc-respaldo:{pc.nombre}", desde=origen, accion="respaldoRun",
                      episodios=[pid_de[x["episodioId"]] for x in entregados])
    return {"ok": True, "runs": entregados}
