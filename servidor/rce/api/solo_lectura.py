"""Interruptor de solo lectura (diseño 7.1, paso 2; bloque 4a de la etapa 4): `RCE_SOLO_LECTURA=1` en el `.env`.

Con él encendido NINGUNA escritura entra por las puertas de Django, y la pantalla sigue mostrando todo:
- `POST /rce/api`: toda acción que no esté en LECTURAS responde `{ok:false, codigo:'SOLO_LECTURA'}` antes de
  autenticar y sin escribir. La lista es de permitidas (lo que no está, se corta): una acción nueva de Diego queda
  cortada hasta que alguien la declare lectura.
- `/movil/exec`: toda acción del celular que no esté en MOVIL_LECTURAS responde `OCUPADO_REINTENTAR` (la app de hoy deja el
  registro en su cola y reintenta: diseño 7.1, paso 2). login, definirPin y las lecturas siguen.
Las lecturas solo escriben la bitácora, el registro de accesos (6.3) y la sesión de coordinación. Las que fuera de esta
ventana sí escriben algo más no lo hacen mientras dure, porque impediría repetir el traslado (`rce/traslado/bloqueo.py`):
GENERAR_REM responde el informe sin dejar la fila del mes en ESTADISTICAS_REM, GET_BOOT no anota la «versión vista» del
buzón y `leer` del celular no baja las correcciones del RCE."""
from django.conf import settings

CODIGO = "SOLO_LECTURA"
MENSAJE = ("El RCE está en modo de solo lectura (cambio de servidor en curso): no se guardó nada. "
           "Anota lo que ibas a registrar y vuelve a intentarlo en unos minutos.")

# Lista de PERMITIDAS, por nombre exacto (revisión del PR #64, M2): antes bastaba el prefijo GET_, y una acción nueva
# llamada GET_ algo pasaba aunque escribiera. Ahora cada acción de api.gs está en LECTURAS o en ESCRITURAS
# (rce/api/pruebas/test_solo_lectura.py falla si una de FAMILIAS no está en exactamente una de las dos); la que no está
# en LECTURAS se corta. Las que Diego retiró (`registro.RETIRADAS`, gases por PDF en la 7.29) no están en ninguna: se
# cortan como cualquier acción sin clasificar.
LECTURAS_GET = frozenset((
    "GET_ALERTAS", "GET_ARCHIVADOS", "GET_ASIGNACION_TURNO", "GET_AUDITORIA", "GET_BOOT", "GET_BUSCAR_PACIENTE",
    "GET_CAMA", "GET_CAMBIOS_NOCHE", "GET_CATALOGO", "GET_CONFIG_UI", "GET_DOCUMENTOS", "GET_ENTREGAS_TURNO",
    "GET_ENTREGA_TURNO", "GET_EVALUACIONES", "GET_EVOLUCION", "GET_EVOLUCIONES_RECIENTES", "GET_EVOLUCION_PREVIA",
    "GET_EVOS_DEL_DIA", "GET_EVO_TURNO", "GET_FALLAS_VM", "GET_FECHA_HOY", "GET_GRILLA_EQUIPOS", "GET_GSA_DIA",
    "GET_HISTORIAL_EQUIPO", "GET_HISTORIAL_PACIENTE", "GET_HISTORIAL_UNIDAD", "GET_HISTORICOS",
    "GET_INDICADORES", "GET_LOGIN_INFO", "GET_MOVIMIENTOS_VM", "GET_MOVS_STOCK", "GET_NOTIFICACIONES", "GET_PIVOT",
    "GET_PLANTILLAS", "GET_PROCEDIMIENTOS", "GET_REINTUB_N", "GET_RUT_PREVIO", "GET_STATS", "GET_STOCK",
    "GET_SUGERENCIAS", "GET_TIMELINE", "GET_TODAS_CAMAS", "GET_VENTILADORES",
))
LECTURAS_NO_GET = frozenset((
    "WHOAMI",
    "COORD_ESTADO", "COORD_ENTRAR", "COORD_SALIR",   # sesión de coordinación (base default), no datos clínicos
    "COORD_SOLICITAR", "COORD_SOLICITUD",           # ídem: entrar confirmando en el teléfono (17-dic-2026)
    "COORD_FICHA", "COORD_SUPERVISIONES",           # lecturas de coordinación
    "COORD_ANULADOS", "COORD_MOVIL_DUPLICADOS",     # lecturas del modo edición y de unir estadías (0b22283)
    "GENERAR_REM",                                  # informe: aquí solo deja su línea en AUDIT_LOG
))
LECTURAS = LECTURAS_GET | LECTURAS_NO_GET
ESCRITURAS = frozenset((
    "AGREGAR_FASE", "AGREGAR_HITO", "AJUSTAR_STOCK", "ANEXAR_EVENTO", "ANULAR_ANEXO", "ANULAR_EVENTO",
    "ASIGNAR_STOCK", "BAJA_VENTILADOR", "CONFIRMAR_DISPOSITIVOS", "COORD_ANULAR_CONTROL", "COORD_ANULAR_GSA",
    "COORD_AVISO", "COORD_CAMBIAR_CLAVE", "COORD_CORREGIR_VALOR", "COORD_MOVIL_UNIR", "COORD_RESTAURAR_EVENTO",
    "COORD_CORREGIR", "COORD_CORREGIR_EVENTO", "COORD_PEDIR_CODIGO", "COORD_PIN_RESTABLECER", "COORD_RECUPERAR",
    "COORD_RESTABLECER", "DAR_ALTA", "DESEGRESAR", "EPISODIO_ESCALA", "EQUIPO_CHECK", "EQUIPO_EN_USO",
    "EQUIPO_FILTRO_FECHA", "EVAL_REGISTRAR", "GSA_PEGAR",
    "GUARDAR_ENTREGA_TURNO", "GUARDAR_EVOLUCION", "GUARDAR_HISTORIA_ENTREGA", "GUARDAR_IDENTIFICACION",
    "GUARDAR_METAS", "GUARDAR_STOCK", "GUARDAR_SUGERENCIA", "GUARDAR_VENTILADOR", "INGRESAR_PACIENTE",
    "INTERCAMBIAR_CAMAS", "LIMPIAR_CAMA", "MOVER_A_CAMA_VACIA", "MOVER_VENTILADOR", "MOVER_VENTILADORES_LOTE",
    "PLANTILLA_GUARDAR", "PLANTILLA_RETIRAR", "REGISTRAR_FALLA_VM", "SET_ASIGNACION_TURNO", "SET_BANNER",
    "SET_SUGERENCIA_ESTADO",
))

# Acciones del celular (movil/puerta.py), también como lista de PERMITIDAS (M2): con el interruptor solo pasan las
# de MOVIL_LECTURAS; MOVIL_ESCRITURAS existe para que movil/pruebas/test_solo_lectura.py exija clasificar cada una.
# Como `_MOV_ACCIONES_LECTURA` de Diego (svc_solo_lectura.gs, 8e73e64): entradaHuella, pautaListar y auditoriaLeer
# escriben solo MOVIL_AUDITORIA (y pautaListar el registro de accesos), no dato clínico: siguen en el corte.
# errorCelular se corta como en Diego (no está en su lista). login, definirPin y los registros cerrados siguen (Django).
# cerrarSesion solo borra una sesión de la base default; pedirCodigo y definirConCodigo, como definirPin, solo tocan la
# base default y la auditoría. Las seis de la huella (movil/huella.py), igual; las del permiso del PC de respaldo
# (movil/pc_respaldo.py), que además escriben el registro de accesos, y las cuatro de entrar a Coordinación
# confirmando en el teléfono (movil/coord_telefono.py), como COORD_ENTRAR.
# pautaGuardar y pautaAnular escriben PAUTAS_APLICADAS: se cortan.
MOVIL_LECTURAS = frozenset(("registrarLlaves", "registrarEstacion", "login", "definirPin", "pedirCodigo",
                            "definirConCodigo", "historias", "inventario", "examenes",
                            "entradaHuella", "pautaListar", "auditoriaLeer", "leer", "dotacion",
                            "leerReferencia", "cerrarSesion",
                            "opcionesRegistroHuella", "registrarHuella", "opcionesIngresoHuella",
                            "ingresarHuella", "listarHuellas", "quitarHuella",
                            "coordPendiente", "coordOpcionesHuella", "coordAprobar", "coordRechazar",
                            "respaldoAutorizar", "respaldoListar", "respaldoQuitar", "respaldoLeer", "respaldoRun"))
MOVIL_ESCRITURAS = frozenset((
    "sincronizar", "guardarReferencia", "purgarReferencia", "ubicarEquipos", "ingresoRce", "egresoRce",
    "altaEquipo", "fichaEquipo", "misCamas", "guardarHistoria", "errorCelular", "pautaGuardar", "pautaAnular",
    "tensSincronizar",
))


def activo() -> bool:
    return bool(getattr(settings, "RCE_SOLO_LECTURA", False))


def es_lectura(accion) -> bool:
    return isinstance(accion, str) and accion in LECTURAS


def respuesta() -> dict:
    return {"ok": False, "error": MENSAJE, "codigo": CODIGO}


def corta_pantalla(accion) -> "dict | None":
    """El rechazo de `/rce/api` para `accion`, o None si pasa."""
    return respuesta() if activo() and not es_lectura(accion) else None


def corta_movil(accion) -> "dict | None":
    """El rechazo de `/movil/exec` para `accion` (OCUPADO_REINTENTAR, el que la app reintenta), o None. Lista de
    permitidas: una acción que no esté en MOVIL_LECTURAS (también una nueva sin clasificar) se corta."""
    return {"ok": False, "error": "OCUPADO_REINTENTAR"} if activo() and accion not in MOVIL_LECTURAS else None
