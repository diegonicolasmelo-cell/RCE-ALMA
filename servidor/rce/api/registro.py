"""Registro de las acciones de la pantalla por familia (plan de la etapa 4, bloque 2).

Las 99 acciones de `api.gs` (commit de Diego 499358a), más las 7 de coordinación que sumó en 0b22283 y las 2 de Django para entrar a Coordinación
confirmando en el teléfono (Manuel, 17-dic-2026), quedan declaradas aquí, cada una en su familia 2a…2j, menos las
4 de gases que Diego retiró en su 7.29 (`RETIRADAS`: el despachador responde VALIDACION sin escribir). Una
familia se porta escribiendo un módulo en `rce/api/acciones/` que registre sus funciones con `@accion("NOMBRE")`: el
despachador las encuentra solo (los módulos se descubren al importar el paquete) y no hay que tocarlo. Mientras una
acción declarada no tenga función, el despachador responde que está pendiente, con su familia a la vista."""
from dataclasses import dataclass
from typing import Callable

FAMILIAS = {
    "2a": ("Arranque, catálogos, config y utilidades", (
        "GET_LOGIN_INFO", "WHOAMI", "GET_BOOT", "GET_CONFIG_UI", "GET_CATALOGO", "GET_FECHA_HOY", "SET_BANNER",
        "AGREGAR_FASE", "GET_DOCUMENTOS", "GET_HISTORICOS")),
    "2b": ("Coordinación", (
        "COORD_ESTADO", "COORD_ENTRAR", "COORD_SALIR", "COORD_PEDIR_CODIGO", "COORD_RECUPERAR", "COORD_CAMBIAR_CLAVE",
        "COORD_RESTABLECER", "COORD_FICHA", "COORD_SUPERVISIONES", "COORD_CORREGIR", "COORD_CORREGIR_EVENTO",
        "COORD_PIN_RESTABLECER",
        # Nuevas de 0b22283: modo edición (7.22) y unir estadías del celular (7.17).
        "COORD_ANULAR_CONTROL", "COORD_RESTAURAR_EVENTO", "COORD_ANULAR_GSA", "COORD_CORREGIR_VALOR", "COORD_ANULADOS",
        "COORD_MOVIL_DUPLICADOS", "COORD_MOVIL_UNIR",
        # Nuevas de Django (Manuel, 17-dic-2026): entrar confirmando en el teléfono.
        "COORD_SOLICITAR", "COORD_SOLICITUD")),
    "2c": ("Camas y pacientes", (
        "GET_TODAS_CAMAS", "GET_CAMA", "INGRESAR_PACIENTE", "DAR_ALTA", "DESEGRESAR", "INTERCAMBIAR_CAMAS",
        "MOVER_A_CAMA_VACIA", "LIMPIAR_CAMA", "GET_ARCHIVADOS", "GET_BUSCAR_PACIENTE", "GET_RUT_PREVIO",
        "GUARDAR_IDENTIFICACION", "GUARDAR_HISTORIA_ENTREGA", "GUARDAR_METAS", "CONFIRMAR_DISPOSITIVOS")),
    "2d": ("Evoluciones y plantillas", (
        "GET_EVOLUCION", "GET_EVO_TURNO", "GET_EVOLUCION_PREVIA", "GET_EVOLUCIONES_RECIENTES", "GET_EVOS_DEL_DIA",
        "GUARDAR_EVOLUCION", "ANULAR_EVENTO", "GET_REINTUB_N", "GET_PLANTILLAS", "PLANTILLA_GUARDAR",
        "PLANTILLA_RETIRAR")),
    "2e": ("Timeline, procedimientos, eventos y escalas", (
        "GET_TIMELINE", "GET_HISTORIAL_PACIENTE", "GET_HISTORIAL_UNIDAD", "GET_PROCEDIMIENTOS", "AGREGAR_HITO",
        "ANEXAR_EVENTO", "ANULAR_ANEXO", "GET_CAMBIOS_NOCHE", "GET_EVALUACIONES", "EVAL_REGISTRAR",
        "EPISODIO_ESCALA")),
    "2f": ("Notificaciones, alertas y sugerencias", (
        "GET_ALERTAS", "GET_NOTIFICACIONES", "COORD_AVISO", "GET_SUGERENCIAS", "GUARDAR_SUGERENCIA",
        "SET_SUGERENCIA_ESTADO")),
    "2g": ("Equipos y stock", (
        "GET_VENTILADORES", "GET_MOVIMIENTOS_VM", "GET_FALLAS_VM", "GET_GRILLA_EQUIPOS", "GET_HISTORIAL_EQUIPO",
        "GET_STOCK", "GET_MOVS_STOCK", "GUARDAR_VENTILADOR", "MOVER_VENTILADOR", "MOVER_VENTILADORES_LOTE",
        "BAJA_VENTILADOR", "REGISTRAR_FALLA_VM", "EQUIPO_EN_USO", "EQUIPO_FILTRO_FECHA", "EQUIPO_CHECK",
        "GUARDAR_STOCK", "AJUSTAR_STOCK", "ASIGNAR_STOCK")),
    "2h": ("Entrega de turno y asignación", (
        "GET_ENTREGA_TURNO", "GET_ENTREGAS_TURNO", "GUARDAR_ENTREGA_TURNO", "GET_ASIGNACION_TURNO",
        "SET_ASIGNACION_TURNO")),
    "2i": ("Indicadores, estadísticas, REM y auditoría", (
        "GET_STATS", "GET_INDICADORES", "GET_PIVOT", "GENERAR_REM", "GET_AUDITORIA")),
    "2j": ("Gases", ("GET_GSA_DIA", "GSA_PEGAR")),
}

# Retiradas por Diego en la 7.29 (commit 33b41d3; vigente en 0b22283): la importación de gases por PDF y su bandeja
# «sin emparejar». Su api.gs responde «Acción desconocida» (VALIDACION); la pantalla congelada en 499358a todavía las
# llama, así que el despachador responde VALIDACION con este mensaje, sin escribir nada (ni AUDIT_LOG), hasta que se
# suba la pantalla. Diferencia declarada en paridad/rce/2j/diferencias.json.
RETIRADA_GASES_PDF = ("La importación de gases por PDF se retiró (RCE 7.29): ya no hay bandeja de gases sin emparejar. "
                      "Pega el informe del laboratorio desde la tarjeta de la cama. No se guardó nada.")
RETIRADAS = {nombre: RETIRADA_GASES_PDF
             for nombre in ("GSA_IMPORTAR", "GET_GSA_PENDIENTES", "GSA_ASIGNAR", "GSA_DESCARTAR")}

_FAMILIA_DE = {nombre: familia for familia, (_, nombres) in FAMILIAS.items() for nombre in nombres}


@dataclass(frozen=True)
class Accion:
    """Una acción portada. `hacer(datos, ctx, ahora) -> {ok, data|error, codigo}`.

    - `publica`: se atiende antes de autorizar (solo GET_LOGIN_INFO).
    - `auditada`: pasa por `_auditar` (AUDIT_LOG si sale bien; `<ACCION>_RECHAZADO` si es un rechazo VALIDACION).
    - `identidad`: puede entregar nombre o RUT; `hacer` recibe además `entregados` (lista de PATIENT_ID) y el
      despachador deja una fila en el registro de accesos (diseño 6.3)."""
    nombre: str
    familia: str
    hacer: Callable
    publica: bool = False
    auditada: bool = False
    identidad: bool = False


_PORTADAS: dict = {}


def accion(nombre: str, *, publica=False, auditada=False, identidad=False):
    """Decorador que registra la función de una acción declarada en FAMILIAS."""
    if nombre not in _FAMILIA_DE:
        raise ValueError(f"{nombre} no es una acción de api.gs (agrégala a FAMILIAS si Diego la sumó)")

    def registrar(fn):
        if nombre in _PORTADAS:
            raise ValueError(f"{nombre} ya está registrada")
        _PORTADAS[nombre] = Accion(nombre, _FAMILIA_DE[nombre], fn, publica, auditada, identidad)
        return fn
    return registrar


def _cargar() -> None:
    from . import acciones  # noqa: F401 — importa (y así registra) cada módulo de acciones


def buscar(nombre) -> "Accion | None":
    _cargar()
    return _PORTADAS.get(nombre) if isinstance(nombre, str) else None


def familia_de(nombre) -> "str | None":
    return _FAMILIA_DE.get(nombre) if isinstance(nombre, str) else None


def portadas() -> dict:
    _cargar()
    return dict(_PORTADAS)


def pendientes() -> dict:
    """{familia: [acciones declaradas sin función todavía]}."""
    _cargar()
    salida = {}
    for familia, (_, nombres) in FAMILIAS.items():
        faltan = [n for n in nombres if n not in _PORTADAS]
        if faltan:
            salida[familia] = faltan
    return salida
