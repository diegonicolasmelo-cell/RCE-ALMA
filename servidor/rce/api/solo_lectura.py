"""Interruptor de solo lectura (diseño 7.1, paso 2; bloque 4a de la etapa 4): `RCE_SOLO_LECTURA=1` en el `.env`.

Con él encendido NINGUNA escritura entra por las puertas de Django, y la pantalla sigue mostrando todo:
- `POST /rce/api`: toda acción que no esté en LECTURAS responde `{ok:false, codigo:'SOLO_LECTURA'}` antes de
  autenticar y sin escribir. La lista es de permitidas (lo que no está, se corta): una acción nueva de Diego queda
  cortada hasta que alguien la declare lectura.
- `/movil/exec`: las acciones del celular que escriben responden `OCUPADO_REINTENTAR` (la app de hoy deja el
  registro en su cola y reintenta: diseño 7.1, paso 2). login, definirPin y las lecturas siguen.
- `POST /rce/gases`: el importador del laboratorio responde SOLO_LECTURA (el robot reintenta en su próxima corrida).
Las lecturas solo escriben lo que no es dato clínico: el registro de accesos (6.3), AUDIT_LOG de GENERAR_REM y la
sesión de coordinación. GET_BOOT no anota la «versión vista» del buzón mientras dure (escribiría NOTIFICACIONES)."""
from django.conf import settings

CODIGO = "SOLO_LECTURA"
MENSAJE = ("El RCE está en modo de solo lectura (cambio de servidor en curso): no se guardó nada. "
           "Anota lo que ibas a registrar y vuelve a intentarlo en unos minutos.")

# Acciones de api.gs que no escriben datos clínicos (las 44 GET_* y las de abajo).
LECTURAS_NO_GET = frozenset((
    "WHOAMI",
    "COORD_ESTADO", "COORD_ENTRAR", "COORD_SALIR",   # sesión de coordinación (base default), no datos clínicos
    "COORD_FICHA", "COORD_SUPERVISIONES",           # lecturas de coordinación
    "GENERAR_REM",                                  # informe: solo deja su fila de AUDIT_LOG
))

# Acciones del celular (movil/puerta.py) que escriben en la base clínica.
MOVIL_ESCRITURAS = frozenset((
    "sincronizar", "guardarReferencia", "purgarReferencia", "ubicarEquipos", "ingresoRce", "egresoRce",
    "altaEquipo", "fichaEquipo", "misCamas", "guardarHistoria",
))


def activo() -> bool:
    return bool(getattr(settings, "RCE_SOLO_LECTURA", False))


def es_lectura(accion) -> bool:
    return isinstance(accion, str) and (accion.startswith("GET_") or accion in LECTURAS_NO_GET)


def respuesta() -> dict:
    return {"ok": False, "error": MENSAJE, "codigo": CODIGO}


def corta_pantalla(accion) -> "dict | None":
    """El rechazo de `/rce/api` para `accion`, o None si pasa."""
    return respuesta() if activo() and not es_lectura(accion) else None


def corta_movil(accion) -> "dict | None":
    """El rechazo de `/movil/exec` para `accion` (OCUPADO_REINTENTAR, el que la app reintenta), o None."""
    return {"ok": False, "error": "OCUPADO_REINTENTAR"} if activo() and accion in MOVIL_ESCRITURAS else None
