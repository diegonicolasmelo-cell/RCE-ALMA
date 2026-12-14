"""CONFIG del RCE y las propiedades protegidas (lo que en Apps Script vive en «Propiedades del script» y es dato).

- `valor(clave)` porta `leerConfig` (esquema.gs): la hoja CONFIG (columna CLAVE, columna VALOR), gana la PRIMERA
  aparición de la clave y un valor vacío no cuenta. Si falta, el valor por defecto con que Diego siembra la hoja
  (`_sembrar`, esquema.gs) o el que pida quien llama. Se lee de la base en cada llamada: sin memoria entre
  peticiones (diseño 6.4).
- Propiedades: la tabla `PropiedadScript` de la base clínica, la misma que llena el traslado (diseño 6.2). Solo
  admite las claves que son datos (`rce.esquema.propiedad_se_traslada`: épocas, episodios borrados, cursores,
  turnos asignados): llaves, secretos y pases van al `.env`, nunca aquí."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

from rce import esquema
from rce.enrutador import ALIAS
from rce.models import PropiedadScript

from . import js

# Valores con que Diego siembra CONFIG (esquema.gs, `_sembrar`, commit 499358a).
POR_DEFECTO = {
    "NUM_CAMAS": "18",
    "TIMEZONE": "America/Santiago",
    "ULTIMO_BACKUP": "",
    "OAUTH_CLIENT_ID": "",
    "BACKUP_MAX_DIARIOS": "30",
    "VERSION_ESQUEMA": "2.0",
    "AUTH_DEV_MODE": "FALSE",
    "AUTH_DEV_FIRMA": "DMV",
    "COORD_RECUPERA_CORREO": "FALSE",
    "PULSE_ACTIVO": "FALSE",
    "TEXTO_CONCISO": "TRUE",
    "KAPTUS_ENLACE_ACTIVO": "FALSE",
    "KAPTUS_EVENTOS_OFICIALES": "FALSE",
    # REM (Diego 7.27, 0b22283): EVOLUCION | PARALELO | CELULAR; los meses antes de FUENTE_REM_DESDE, siempre evolución.
    "FUENTE_REM": "PARALELO",
    "FUENTE_REM_DESDE": "2026-12",
    # Diego siembra TRUE; aquí, sin la fila, apagado (diseño 6.3, decisión 5; revisión m4). Ojo: como en Diego, el
    # interruptor está encendido con todo valor que no sea FALSE (también «0», «NO» o «APAGADO»).
    "KAPTUS_NOMBRES_CELULAR": "FALSE",
    "KAPTUS_RUT_CELULAR": "FALSE",
    "TURNO_DIA_INICIO": "9",
    "TURNO_NOCHE_INICIO": "21",
    "SYNAPSE_URL": "",
    "LIS_URL": "",
    "FIESTAS_PATRIAS": "16-20",
    "SALIDA_TURNO_DIA": "20:00",
    "SALIDA_TURNO_NOCHE": "08:00",
    "AVISO_FIN_TURNO_MIN": "30",
    "AVISO_FIN_TURNO_REPETIR": "FALSE",
    "CPAX_ACTIVO": "TRUE",
    "CORTE_MRC_DAUCI": "48",
    "CORTE_MRC_SEVERA": "36",
    "CORTE_DINAMO_H": "11",
    "CORTE_DINAMO_M": "7",
    "CORTE_FSS_INDEP": "27",
    "EVAL_DIAS_ALERTA": "5",
    "GSA_CARPETA_ID": "",
    "PLANTILLAS_ACTIVAS": "FALSE",
    "EVOLUCION_GRILLA": "TRUE",
    "PIMO_PS_MAX": "14",
    "PIMO_VM_DIAS": "21",
    "VM_POR_HORAS": "TRUE",
    "PVE_TURNOS_ALERTA": "2",
    "FREC_HME_DIAS": "2",
    "FREC_HEPA_DIAS": "3",
    "FREC_SONDA_DIAS": "3",
    "CUFF_MIN": "20",
    "CUFF_MAX": "30",
    "PTT_OK": "10",
    "PTT_ALERTA": "12",
    "FALLAS_FOTOS_FOLDER": "",
    "DOCS_FOLDER": "",
    "EDITOR_TEXTO_DEMO": "TRUE",
}


def tabla() -> dict:
    """{clave: valor} de la hoja CONFIG (`_cfgTabla`): claves y valores como texto recortado; gana la primera."""
    from . import repo  # aquí y no arriba: repo importa los modelos y config se importa desde fechas

    m = {}
    for celdas in repo.leer("CONFIG"):
        clave = js.recortar(js.texto(celdas.get("CLAVE", "")))
        valor_ = js.recortar(js.texto(celdas.get("VALOR", "")))
        if clave and valor_ != "" and clave not in m:
            m[clave] = valor_
    return m


_leida = ContextVar("config_leida", default=None)


@contextmanager
def una_lectura():
    """Dentro, CONFIG se lee una sola vez: para recorrer camas o mediciones sin una consulta por cada una. También sirve
    de decorador. Solo para código que no escribe CONFIG."""
    if _leida.get() is not None:
        yield
        return
    ficha = _leida.set(tabla())
    try:
        yield
    finally:
        _leida.reset(ficha)


def valor(clave: str, defecto: "str | None" = None) -> str:
    """leerConfig(clave, defecto): el de la hoja; si falta, `defecto` o el que siembra Diego ("" si no siembra)."""
    m = _leida.get()
    m = tabla() if m is None else m
    if clave in m:
        return m[clave]
    return POR_DEFECTO.get(clave, "") if defecto is None else defecto


def escribir(clave: str, valor_) -> None:
    """escribirConfig (esquema.gs): cambia la PRIMERA fila cuya CLAVE (recortada) es `clave`; si no hay, agrega una
    al final."""
    from . import repo

    for fila, celdas in repo.leer_con_fila("CONFIG"):
        if js.recortar(js.texto(celdas.get("CLAVE", ""))) == clave:
            repo.escribir_fila("CONFIG", fila, {**celdas, "VALOR": valor_})
            return
    repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor_})


def es_verdadero(v) -> bool:
    """esVerdadero (infra_util.gs): true, 1 y los textos TRUE, 1, SI, SÍ, YES (sin importar mayúsculas)."""
    if v is True or (v == 1 and not isinstance(v, bool) and isinstance(v, (int, float))):
        return True
    if isinstance(v, str):
        return js.recortar(v).upper() in ("TRUE", "1", "SI", "SÍ", "YES")
    return False


# ---------------------------------------------------------------------------
# Propiedades protegidas
# ---------------------------------------------------------------------------

def _propiedades():
    return PropiedadScript.objects.using(ALIAS)


def _admitida(clave: str) -> None:
    if not esquema.propiedad_se_traslada(clave):
        raise ValueError("Esa clave no es una propiedad de datos (las llaves y secretos van al .env).")


def propiedad(clave: str) -> "str | None":
    """PropertiesService.getProperty: el valor, o None si no está."""
    return _propiedades().filter(clave=clave).values_list("valor", flat=True).first()


def fijar_propiedad(clave: str, valor_: str, ahora: "datetime | None" = None) -> None:
    """setProperty. `ahora` queda en `actualizado` (por defecto, el reloj del servidor)."""
    _admitida(clave)
    if ahora is None:
        from tens import reloj
        ahora = reloj.ahora()
    _propiedades().update_or_create(clave=clave, defaults={"valor": str(valor_), "actualizado": ahora})


def borrar_propiedad(clave: str) -> None:
    """deleteProperty."""
    _propiedades().filter(clave=clave).delete()


def propiedades_con_prefijo(prefijo: str) -> dict:
    """{clave: valor} de las propiedades que empiezan con `prefijo` (p. ej. ASIG_TURNO_)."""
    return dict(_propiedades().filter(clave__startswith=prefijo).order_by("clave").values_list("clave", "valor"))
