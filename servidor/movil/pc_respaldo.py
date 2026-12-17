"""El permiso del PC de respaldo (MOVIL_PC_RESPALDO, apagado por defecto): guarda las hojas APK sin que nadie tenga la
sesión abierta. La sesión vence a las 09:00 y a las 21:00; este permiso no, y por eso puede muy poco:

- lo da Coordinación (o un administrador) desde ese PC, con su sesión y su clave; se ve y se quita desde cualquier PC;
- solo baja la ficha del celular y las APK de los pacientes con APK firmada (`respaldoLeer`), sin nombre ni RUT, y pide el RUT de ellos
  (`respaldoRun`). Las dos cosas, mientras están en cama o hasta MOVIL_RESPALDO_DIAS_EGRESO días después del egreso;
- no escribe nada clínico, no abre sesión, no sirve para ninguna otra acción, y cada RUT que sale queda en el registro de
  accesos a nombre del PC. Sin ese registro no sale. La auditoría lleva una línea por día y por origen, tanto del uso como de
  los intentos con uno quitado o vencido: un permiso copiado se ve por su otra IP;
- se apaga solo a los DIAS_SIN_USO días sin uso.

Del token se guarda solo su huella SHA-256. El RUT se busca por el episodio del RCE (PATIENT_ID), nunca por la cama."""
import functools
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.db import OperationalError, transaction

from rce.logica import camas, config, fechas, js, repo
from tens.formato import iso, sin_sustitutos
from tens.servicio import acceso

from . import accesos, auditoria, dotacion, ingreso, registros
from .models import PcRespaldo

MAX_PC = 3
MAX_EPISODIOS = 50
DIAS_SIN_USO = 30
MAX_RASTRO = 10   # líneas de auditoría por permiso y por día: dos orígenes que se alternan no la llenan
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
    nombre = cuerpo.get("nombre")
    nombre = js.recortar("".join(c for c in sin_sustitutos(nombre) if c.isprintable()))[:40] if isinstance(nombre, str) else ""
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
        auditoria.registrar(ahora, correo, "pc_respaldo_autorizado", f"{pc.pk} · {nombre}", obligatoria=True)   # sin línea no hay permiso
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
    # Cortar un permiso no espera a la bitácora: si no se puede anotar, igual queda quitado.
    auditoria.registrar(ahora, correo, "pc_respaldo_quitado", f"{pk} · {pc.nombre}")
    return {"ok": True, "equipos": _lista(ahora)}


# ---------------------------------------------------------------------------
# Lo que puede el PC (sin sesión, con su permiso)
# ---------------------------------------------------------------------------

def _quien(pc: PcRespaldo) -> str:
    return f"pc-respaldo:{pc.pk}:{pc.nombre}"   # con su número: dos PC pueden llamarse igual


def _pc(cuerpo: dict, ahora: datetime, origen: str) -> "PcRespaldo | None":
    token = cuerpo.get("permiso")
    if not isinstance(token, str) or len(token) != 64:
        return None
    pc = PcRespaldo.objects.filter(huella=acceso.sha256(token)).first()
    if pc is None:
        return None
    vivo = pc.quitado_en is None and pc.ultimo_uso > ahora - timedelta(days=DIAS_SIN_USO)
    if vivo and (ahora - pc.ultimo_uso > timedelta(hours=1) or pc.ultimo_uso == pc.creado):
        # Solo el vivo: anotar el uso de uno vencido lo reviviría.
        PcRespaldo.objects.filter(pk=pc.pk, quitado_en=None).update(ultimo_uso=ahora)
    _dejar_rastro(pc, ahora, origen, vivo)
    return pc if vivo else None


def _dejar_rastro(pc: PcRespaldo, ahora: datetime, origen: str, vivo: bool) -> None:
    """Una línea por día, por origen y por resultado, hasta MAX_RASTRO al día."""
    hoy = str(fechas.hoy(ahora))
    dia, *anotados = pc.rastro.split() or [""]
    if dia != hoy:
        anotados = []
    marca = ("u:" if vivo else "r:") + "".join((origen or "?").split())[:45]
    if marca in anotados or len(anotados) >= MAX_RASTRO:
        return
    PcRespaldo.objects.filter(pk=pc.pk).update(rastro=" ".join([hoy, *anotados, marca]))
    auditoria.registrar(ahora, _quien(pc), "pc_respaldo_uso" if vivo else "pc_respaldo_rechazado", origen)


def _con_apk() -> set:
    return {js.texto(celda) for _, celda in repo.columna(registros.HOJAS["apk"], "episodioId")} - {""}


def _quitados() -> set:
    """Estadías que ya no valen por sí solas: unidas a otra o borradas. El PC las resuelve cuando alguien entra."""
    try:
        borrados = js.parse(config.propiedad("MOVIL_EPISODIOS_BORRADOS") or "[]")
    except ValueError:
        borrados = []
    return set(registros.mapa_reasignados()) | {js.texto(b) for b in (borrados if isinstance(borrados, list) else [])}


def _pids_de(episodios: set, ahora: datetime) -> dict:
    """{episodio: los PATIENT_ID que le han puesto sus fichas}; `rce-<pid>` nació del RCE y ya lo trae en el id. Los escribe el
    celular: una ficha con la hora adelantada no cuenta, para que un reloj malo no mande."""
    salida = {ep: {ep[4:]} if ep.startswith("rce-") and ep[4:] else set() for ep in episodios}
    tope = iso(ahora + timedelta(minutes=10))
    for r in registros.leer_hoja(registros.HOJAS["episodios"], ""):
        ep = js.texto(js.o(r.get("episodioId"), "")) if isinstance(r, dict) else ""
        if ep in salida and js.texto(js.o(r.get("registradoEn"), "")) <= tope and isinstance(r.get("pidRce"), str) and r["pidRce"]:
            salida[ep].add(r["pidRce"])
    return salida


def _estadias(pids: set, ahora: datetime) -> tuple:
    """({PATIENT_ID: sus RUT} de quien está en cama o egresó hace poco, los PATIENT_ID que egresaron hace más). Con la fecha de
    egreso vacía o ilegible no va en ninguno: no sale su RUT, y la hoja se baja si su APK es reciente."""
    hallados, viejos = {}, set()
    for c in repo.leer("CAMAS_ESTADO"):
        pid = js.texto(c.get("PATIENT_ID", ""))
        if pid in pids and config.es_verdadero(c.get("OCUPADA")):
            hallados.setdefault(pid, set()).add(js.texto(c.get("RUT", "")))
    en_cama = set(hallados)
    dias, hoy = settings.MOVIL_RESPALDO_DIAS_EGRESO, fechas.hoy(ahora)
    filas = [fila for fila, pid in repo.columna("ARCHIVO_PACIENTES", "PATIENT_ID")
             if js.texto(pid) in pids and js.texto(pid) not in en_cama]
    for _, a in repo.leer_columnas("ARCHIVO_PACIENTES", ("PATIENT_ID", "FECHA_EGRESO", "RUT"), filas=filas) if filas else []:
        pid = js.texto(a["PATIENT_ID"])
        pasaron = fechas.dias_entre(a.get("FECHA_EGRESO"), hoy) if js.verdad(a.get("FECHA_EGRESO")) else None
        if not isinstance(pasaron, (int, float)) or pasaron != pasaron:
            continue
        if pasaron <= dias:
            hallados.setdefault(pid, set()).add(js.texto(a.get("RUT", "")))
        else:
            viejos.add(pid)
    return hallados, viejos - set(hallados)


def _vigentes(episodios: set, ahora: datetime) -> set:
    """Los que aún pueden tener una hoja por guardar: en cama o egresados hace poco. De quien el RCE no conoce, los que
    tienen una APK firmada dentro del mismo plazo."""
    pids = _pids_de(episodios, ahora)
    hallados, viejos = _estadias(set().union(*pids.values()) if pids else set(), ahora)
    desde = iso(ahora - timedelta(days=settings.MOVIL_RESPALDO_DIAS_EGRESO))
    recientes = {js.texto(js.o(a.get("episodioId"), "")) for a in registros.leer_hoja(registros.HOJAS["apk"], desde)
                 if isinstance(a, dict)}
    return {ep for ep, suyos in pids.items() if suyos & set(hallados) or (ep in recientes and not suyos & viejos)}


@_ocupada_se_reintenta
def leer(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    if _pc(cuerpo, ahora, origen) is None:
        return dict(INVALIDO)
    desde = js.texto(js.o(cuerpo.get("desde"), ""))
    sirve = _vigentes(_con_apk() - _quitados(), ahora)

    def de(hoja: str, d: str) -> list:
        return [r for r in registros.leer_hoja(registros.HOJAS[hoja], d)
                if isinstance(r, dict) and js.texto(js.o(r.get("episodioId"), "")) in sirve]

    apk = de("apk", desde)
    # La ficha de quien recibe su primera APK puede ser muy anterior a `desde`: va entera.
    nuevos = {js.texto(a.get("episodioId")) for a in apk}
    recientes = de("episodios", desde)
    vistos = {js.texto(r.get("id")) for r in recientes}
    viejos = [r for r in (de("episodios", "") if desde and nuevos else [])
              if js.texto(r.get("episodioId")) in nuevos and js.texto(r.get("id")) not in vistos]
    return {"ok": True, "episodios": viejos + recientes, "apk": apk, "epoca": config.propiedad("MOVIL_DATOS_EPOCA") or "",
            "servidorEn": iso(ahora)}


@_ocupada_se_reintenta
def runs(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    """El RUT de cada episodio, con el PATIENT_ID usado: el PC lo compara con el de su ficha. Ante la duda no sale: si a la
    ficha le han puesto dos PATIENT_ID distintos (se revinculó), o si el RCE tiene dos RUT para ese episodio. Esa hoja se
    completa cuando alguien entra, o a mano si el paciente ya egresó. Un único vínculo equivocado no se puede notar aquí."""
    pc = _pc(cuerpo, ahora, origen)
    if pc is None:
        return dict(INVALIDO)
    pedidos = cuerpo.get("episodios")
    pedidos = {e for e in (pedidos if isinstance(pedidos, list) else [])[:MAX_EPISODIOS] if isinstance(e, str) and e}
    pedidos = (pedidos & _con_apk()) - _quitados()   # solo de quien tiene una hoja que guardar
    pid_de = {ep: next(iter(p)) for ep, p in (_pids_de(pedidos, ahora) if pedidos else {}).items() if len(p) == 1}
    hallados = _estadias(set(pid_de.values()), ahora)[0] if pid_de else {}
    entregados = []
    for ep, pid in pid_de.items():
        buenos = {camas.rut_para_comparar(r) for r in hallados.get(pid, ()) if camas.rut_identifica(r)}
        if len(buenos) == 1:
            entregados.append({"episodioId": ep, "pid": pid, "rut": buenos.pop()})
    # Si no se puede anotar, la excepción sube y no sale ningún RUT.
    accesos.registrar(ahora=ahora, quien=_quien(pc), desde=origen, accion="respaldoRun", episodios=[x["pid"] for x in entregados])
    return {"ok": True, "runs": entregados}
