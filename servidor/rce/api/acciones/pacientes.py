"""Familia 2c: camas y pacientes (v2/api.gs; svc_camas.gs, svc_kaptus.gs, svc_eventos.gs; commit de Diego 499358a).

Como en Diego, las escrituras pasan por `_auditar` (`auditada=True`: fila en AUDIT_LOG si salen bien,
`<ACCION>_RECHAZADO` si es un rechazo VALIDACION) y las lecturas no. La lógica vive en `rce/logica/camas.py` (lo
portado en el bloque 1 y en 2a) y `rce/logica/pacientes.py` (lo nuevo de 2c).

Además de Diego (decisiones 2c, en servidor/LEEME.md):
- Las que entregan nombre, RUT o el código del paciente (que lleva iniciales y apellido) van con `identidad=True` y
  dejan el episodio en el registro de accesos (6.3).
- Todo texto de entrada tiene largo máximo (`_TOPES`; 2000 unidades UTF-16 si el campo no tiene uno propio), también
  en los alias (`NOMBRE`, `PAC_NOMBRE`, `ID_CAMA`…) y en lo anidado (`metas`); un campo de texto que llega con otro
  tipo (número, booleano, objeto) y un id de cama que llega como objeto o booleano son VALIDACION, antes de leer o
  escribir nada (`rce.api.topes`, revisión de seguridad del PR #48)."""
from rce.logica import camas, js, pacientes

from .. import topes
from ..registro import accion

ok, err = camas.ok, camas.err
TOPE_GENERAL = topes.TOPE_GENERAL
_TOPES = {
    "nombre": 150, "NOMBRE": 150, "PAC_NOMBRE": 150, "rut": 20, "RUT": 20, "q": 200,
    "diagnostico": 500, "DIAGNOSTICO": 500, "diagRem": 200, "DIAG_REM": 200, "motivo": 500,
    "motivoEgreso": 300, "MOTIVO_EGRESO": 300, "destinoEgreso": 300, "DESTINO_EGRESO": 300, "texto": 25000,
    "firma": 20, "firmaKine": 20, "PLAN_FIRMA_KINE": 20, "FIRMA_KINE": 20, "codHospital": 40, "COD_HOSPITAL": 40,
    "residente": 20, "RESIDENTE": 20, "sexo": 20, "SEXO": 20,
    "idCama": 20, "ID_CAMA": 20, "idArchivo": 80, "id": 80, "patientId": 80, "idA": 20, "idB": 20, "idCamaA": 20,
    "idCamaB": 20, "idOrigen": 20, "idDestino": 20, "patientIdA": 80, "patientIdB": 80,
    "desde": 30, "hasta": 30, "fecha": 30, "fechaIngreso": 30, "horaIngreso": 10,
}
# Campos que solo pueden ser texto (o venir vacíos / null).
_SOLO_TEXTO = frozenset((
    "nombre", "NOMBRE", "PAC_NOMBRE", "rut", "RUT", "q", "diagnostico", "DIAGNOSTICO", "diagRem", "DIAG_REM",
    "motivo", "motivoEgreso", "MOTIVO_EGRESO", "destinoEgreso", "DESTINO_EGRESO", "observaciones", "OBSERVACIONES",
    "texto", "firma", "firmaKine", "PLAN_FIRMA_KINE", "FIRMA_KINE", "codHospital", "COD_HOSPITAL", "residente",
    "RESIDENTE", "aislMicro", "AISL_MICRO", "idArchivo", "patientId", "patientIdA", "patientIdB", "desde", "hasta", "fecha", "fechaIngreso",
    "horaIngreso"))
# Identificadores de cama: texto o número.
_IDS = frozenset(("idCama", "ID_CAMA", "id", "idA", "idB", "idCamaA", "idCamaB", "idOrigen", "idDestino"))


def _largo_excedido(datos: dict) -> "dict | None":
    """El rechazo (VALIDACION) del primer campo que pasa su tope o no es del tipo esperado, o None."""
    return topes.revisar(datos, _TOPES, _SOLO_TEXTO, _IDS)


def _con_topes(fn):
    def envuelta(datos, ctx, ahora, *resto):
        return _largo_excedido(datos) or fn(datos, ctx, ahora, *resto)
    envuelta.__name__ = fn.__name__
    return envuelta


def _con_identidad(filas, entregados: list, marca: str, campos=("NOMBRE", "RUT", "COD_PACIENTE"),
                   pid="PATIENT_ID", cama="ID_CAMA") -> None:
    """Anota el episodio de cada fila que entrega nombre, RUT o código (sin PATIENT_ID: `sin-pid:<marca>:<cama>`)."""
    for f in filas:
        if not isinstance(f, dict) or not any(js.verdad(f.get(c)) for c in campos):
            continue
        entregados.append(js.texto(f[pid]) if js.verdad(f.get(pid))
                          else f"sin-pid:{marca}:{js.texto(js.o(f.get(cama), '?'))}")


# --- Lecturas ------------------------------------------------------------------------------------------------------

@accion("GET_TODAS_CAMAS", identidad=True)
@_con_topes
def get_todas_camas(datos, ctx, ahora, entregados):
    r = camas.obtener_todas_las_camas(ahora=ahora)
    if r.get("ok"):
        r["data"] = [camas.para_pantalla(c) for c in r["data"]]
        _con_identidad(r["data"], entregados, "cama")
    return r


@accion("GET_CAMA", identidad=True)
@_con_topes
def get_cama(datos, ctx, ahora, entregados):
    r = camas.obtener_cama(js.texto(datos["idCama"]) if "idCama" in datos else "undefined", ahora=ahora)
    if r.get("ok"):
        r["data"] = camas.para_pantalla(r["data"])
        _con_identidad([r["data"]], entregados, "cama")
    return r


@accion("GET_ARCHIVADOS", identidad=True)
@_con_topes
def get_archivados(datos, ctx, ahora, entregados):
    r = pacientes.obtener_archivados(datos, ahora=ahora)
    if r.get("ok"):
        _con_identidad(r["data"], entregados, "archivo", campos=("nombre", "cod"), pid="patientId", cama="cama")
    return r


@accion("GET_BUSCAR_PACIENTE", identidad=True)
@_con_topes
def get_buscar_paciente(datos, ctx, ahora, entregados):
    r = pacientes.buscar_pacientes(js.o(datos.get("q"), ""), ahora=ahora)
    if r.get("ok"):
        _con_identidad(r["data"], entregados, "busqueda", campos=("nombre", "cod"), pid="patientId", cama="cama")
    return r


@accion("GET_RUT_PREVIO", identidad=True)
@_con_topes
def get_rut_previo(datos, ctx, ahora, entregados):
    return pacientes.episodios_por_rut(js.o(datos.get("rut"), ""), entregados)


# --- Escrituras ----------------------------------------------------------------------------------------------------

@accion("INGRESAR_PACIENTE", auditada=True, identidad=True)
@_con_topes
def ingresar_paciente(datos, ctx, ahora, entregados):
    r = camas.ingresar_paciente(datos, ctx, ahora=ahora)
    if r.get("ok"):   # la respuesta trae el código del paciente (iniciales y apellido)
        entregados.append(js.texto(r["data"]["patientId"]))
    return r


@accion("DAR_ALTA", auditada=True)
@_con_topes
def dar_alta(datos, ctx, ahora):
    return camas.dar_alta_paciente(datos, ctx, ahora=ahora)


@accion("DESEGRESAR", auditada=True)
@_con_topes
def desegresar(datos, ctx, ahora):
    return pacientes.desegresar_paciente(datos, ctx, ahora=ahora)


@accion("INTERCAMBIAR_CAMAS", auditada=True)
@_con_topes
def intercambiar_camas(datos, ctx, ahora):
    return pacientes.intercambiar_camas(js.o(datos.get("idCamaA"), datos.get("idA")),
                                        js.o(datos.get("idCamaB"), datos.get("idB")), ctx, ahora=ahora,
                                        pid_a=datos.get("patientIdA"), pid_b=datos.get("patientIdB"))


@accion("MOVER_A_CAMA_VACIA", auditada=True)
@_con_topes
def mover_a_cama_vacia(datos, ctx, ahora):
    return camas.mover_a_cama_vacia(datos.get("idOrigen"), datos.get("idDestino"), ctx, ahora=ahora,
                                    pid_origen=datos.get("patientId"))


@accion("LIMPIAR_CAMA", auditada=True)
@_con_topes
def limpiar_cama(datos, ctx, ahora):
    return pacientes.limpiar_cama(datos.get("idCama"), ctx, ahora=ahora, pid=datos.get("patientId"))


@accion("GUARDAR_IDENTIFICACION", auditada=True, identidad=True)
@_con_topes
def guardar_identificacion(datos, ctx, ahora, entregados):
    r = camas.guardar_identificacion(datos, ctx, ahora=ahora)
    if r.get("ok"):
        c = camas.repo.buscar("CAMAS_ESTADO", "ID_CAMA", r["data"]["idCama"]) or {}
        entregados.append(js.texto(c["PATIENT_ID"]) if js.verdad(c.get("PATIENT_ID"))
                          else f"sin-pid:cama:{r['data']['idCama']}")
    return r


@accion("GUARDAR_HISTORIA_ENTREGA", auditada=True)
@_con_topes
def guardar_historia_entrega(datos, ctx, ahora):
    return camas.guardar_historia_entrega(datos, ctx, ahora=ahora)


@accion("GUARDAR_METAS", auditada=True)
@_con_topes
def guardar_metas(datos, ctx, ahora):
    return pacientes.guardar_metas_cama(datos, ahora=ahora)


@accion("CONFIRMAR_DISPOSITIVOS", auditada=True)
@_con_topes
def confirmar_dispositivos(datos, ctx, ahora):
    return pacientes.confirmar_dispositivos(datos, ctx, ahora=ahora)
