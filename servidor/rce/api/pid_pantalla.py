"""Pestaña vieja en las acciones de cama (arreglo A2 de las escrituras de la pantalla; ver servidor/LEEME.md,
«Escrituras de la pantalla: pestaña vieja, dos pestañas y solo lectura»).

Estas acciones operan por `idCama`. La regla de la casa (el paciente sale de la cama leída bajo el candado; si el que
manda la pantalla no coincide, se rechaza) la aplica cada acción con `rce.logica.camas.otro_paciente`. Aquí se decide
qué pasa si el paciente NO viene:
- desde la pantalla servida por Django (cookie de sesión): rechazo VALIDACION antes de tocar nada. El adaptador
  (`rce/pantalla/adaptador.js`, `completar`) lo agrega siempre; si no pudo (la grilla no tenía a nadie en esa cama),
  lo más seguro es no adivinar y pedir recargar;
- por el `token` del cuerpo (ensayos, paridad con Diego): opcional, como en Diego.

Una cama ocupada sin PATIENT_ID se nombra con el marcador `sin-pid:<idCama>` (`camas.pid_coincide`, M2 de la revisión
del PR #68): cuenta como paciente presente y el servidor lo acepta solo si la cama sigue así bajo el candado.

`CAMPOS`: acción → los campos de paciente que debe traer. ASIGNAR_STOCK solo al asignar (delta > 0): devolver unidades
de una cama cuyo paciente ya se fue no lleva paciente. EQUIPO_CHECK (equipos revisados de la cama en el turno) y
EQUIPO_EN_USO (un ventilador) no son del paciente y no están."""
from rce.logica import config, js

VALIDACION = "VALIDACION"

CAMPOS = {
    "DAR_ALTA": ("patientId",),
    "GUARDAR_IDENTIFICACION": ("patientId",),
    "GUARDAR_METAS": ("patientId",),
    "CONFIRMAR_DISPOSITIVOS": ("patientId",),
    "GUARDAR_HISTORIA_ENTREGA": ("patientId",),
    "LIMPIAR_CAMA": ("patientId",),
    "DESEGRESAR": ("patientId",),            # el paciente del egreso que se deshace (fila de ARCHIVO_PACIENTES)
    "MOVER_A_CAMA_VACIA": ("patientId",),    # el de la cama de origen; el destino se exige libre bajo el candado
    "INTERCAMBIAR_CAMAS": ("patientIdA", "patientIdB"),
    "EQUIPO_FILTRO_FECHA": ("patientId",),
    "ASIGNAR_STOCK": ("patientId",),
    # M1 de la revisión del PR #68: un gas de una pestaña vieja iría al paciente nuevo (gases.py, _cama_con_paciente).
    "GSA_PEGAR": ("patientId",),
    # MEDIO de la revisión del PR #75: sin paciente, una pestaña vieja anulaba el evento del paciente que la cama tiene
    # ahora. Con él, ANULAR_EVENTO ubica la evolución por ese paciente y la cruza con la cama bajo el candado
    # (evolucion_escritura._anular_validado): uno ajeno se rechaza sin escribir.
    "ANULAR_EVENTO": ("patientId",),
    # Barrido de la pestaña vieja (PR #78, PESTANA_VIEJA.md, defecto 1): sin paciente, estas seis escribían en el que la
    # cama tiene ahora. El servidor compara bajo el candado (timeline.paciente_de_la_cama, evolucion_escritura.
    # _rechazo_por_cama, eventos.anexar_evento_rapido, coordinacion.ubicar); el paciente nunca sale del cliente.
    # GUARDAR_EVOLUCION de un ingreso (ES_INGRESO, cama libre) no trae paciente: ver _exige.
    "GUARDAR_EVOLUCION": ("PATIENT_ID",),
    "AGREGAR_HITO": ("patientId",),
    "EVAL_REGISTRAR": ("patientId",),
    "EPISODIO_ESCALA": ("patientId",),
    "ANEXAR_EVENTO": ("patientId",),
    "COORD_CORREGIR": ("patientId",),   # el de la ficha abierta en 🔐 (coordAbrir); sin él, ubicar caía a idCama
}


def _exige(accion: str, datos: dict) -> bool:
    if accion == "ASIGNAR_STOCK":
        return (js.entero(datos.get("delta")) or 0) > 0
    if accion == "GUARDAR_EVOLUCION" and config.es_verdadero(datos.get("ES_INGRESO")):
        # El formulario de ingreso (cama libre) no tiene paciente todavía: «un ingreso no trae PATIENT_ID». Si al llegar
        # la cama ya está ocupada, evolucion_escritura._rechazo_por_cama lo rechaza bajo el candado (M1, PR #79).
        return False
    return accion in CAMPOS


def falta_paciente(accion, datos: dict) -> "dict | None":
    """El rechazo de una acción de cama que llega desde la pantalla sin el paciente que tenía a la vista, o None."""
    if not isinstance(accion, str) or not _exige(accion, datos):
        return None
    for campo in CAMPOS[accion]:
        v = datos.get(campo)
        if not js.verdad(v) or not js.recortar(js.texto(v)):
            return {"ok": False, "codigo": VALIDACION,
                    "error": "La pantalla no sabe qué paciente tiene esta cama: recarga con 🔄 y vuelve a intentarlo. "
                             "No se guardó nada."}
    return None
