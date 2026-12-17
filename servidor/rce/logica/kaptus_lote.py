"""El lote del enlace Kaptus → RCE (`kaptusDesdeServidor`, accion `desdeKaptus`) y las lecturas de la sábana.

Porte de `v2/svc_kaptus.gs` de Diego (RCE-KINE): catálogos `KAPTUS_CAMPOS`, `KAPTUS_EVENTOS`, `_KAPTUS_RANGOS`;
limpieza de datos; `kaptusDesdeServidor` (:297) con sus efectos (traslado, equipos, filtro, ronda, metas, vía aérea,
modo, anulación y corrección, egreso) en el MISMO orden; y las lecturas `kaptusControlesDeEpisodio`,
`kaptusEventosDeEpisodio`, `kaptusControlesDelTurno`. La llave y el interruptor del enlace los revisa quien llama.

Orden de los pasos (como en Diego):
1. ids ya guardados (`vistos`): un reenvío confirma y no reescribe ni repite efectos; `relleno` tampoco tiene efectos.
2. TRASLADO primero.
3. Equipos de la sala: por cama, la lista más reciente del lote.
4. FILTRO y RONDA, por hora de toma; un error no tumba el lote.
5. El lote, en orden de llegada.
6. Las altas (EGRESO) al final.

Diferencias deliberadas (documentadas en las pruebas):
- Los seis pasos y la línea KAPTUS_ENLACE van en UNA transacción bajo un solo candado (`rce.logica.indivisible`): si algo
  revienta, o si la bitácora no se puede escribir, no queda nada y el lote entero espera en la cola del servidor (se
  reenvía por id, sin repetir). Diego toma y suelta su candado en cada paso y puede quedar a medias.
- Un egreso que ya dio el alta queda anotado (`EgresoAplicado`, id y hora) y su reenvío se confirma sin repetirla. Si
  Coordinación lo deshizo después, o la hora es anterior al último desegreso del episodio, se rechaza EGRESO_DESHECHO.
- Un ítem que hace lanzar al lote se aparta (ERROR_INTERNO) si con lo demás el lote entra (`entregar`).
- Recortes de texto por unidades UTF-16 como `slice` de JS, pero sin dejar medio carácter (un sustituto suelto).
- El error inesperado de un alta se audita con el tipo de la excepción, no con su mensaje (podría traer datos).

Nombre y RUT nunca se escriben en logs ni en mensajes."""
import importlib
import json
import logging
import math
import re
import unicodedata
from datetime import date, datetime

from django.conf import settings
from django.db import (InterfaceError, InternalError, NotSupportedError, OperationalError, ProgrammingError,
                       transaction)
from django.db.models import Q

from rce.enrutador import ALIAS

from . import autoria, candado, config, fechas, indivisible, js, rango, repo, repuesto
from .equipos import eq_clave  # noqa: F401 — la única copia de _eqClave; se usa aquí y se reexporta

registro_log = logging.getLogger("rce")

KAPTUS_SERVIDOR_MAX = 200
KAPTUS_CAMAS_PRUEBA = 2
CANDADO = "movil"        # conLock de Diego: un solo candado para todo el script (el mismo de camas y equipos)
ESPERA_CANDADO_S = 10    # tryLock(10000)

# Lista cerrada de datos que puede traer un control (svc_kaptus.gs:36-57).
KAPTUS_CAMPOS = [
    "VENT_VIA_AEREA", "VENT_SOPORTE", "VENT_MODO",
    "VENT_VT", "VENT_FLUJO", "VENT_TI", "VENT_FR", "VENT_PEEP", "VENT_EPAP", "VENT_PS", "VENT_IPAP",
    "VENT_PMAX", "VENT_PMEDIA", "VENT_PPL", "VENT_AUTOPEEP", "VENT_FIO2", "VENT_SPO2", "VENT_LITROS", "VENT_TEMP",
    "CALC_ML_KG", "CALC_DP", "CALC_CESR", "CALC_IE", "CALC_TOBIN", "CALC_VOL_MIN",
    "SED_GCS_TOT", "SED_GCS_O", "SED_GCS_V", "SED_GCS_M", "SED_SAS", "SED_TIPO", "SED_FARMACOS", "HEMO_DVA",
    "HEMO_NUM_DVA",
    "KAP_FC", "KAP_PAS", "KAP_PAD", "KAP_PAM", "KAP_PIC", "KAP_ETCO2",
    "KAP_DVA_DETALLE", "KAP_DVA_NIVEL", "KAP_SED_DETALLE",
    "KAP_OTRAS_DETALLE",   # Diego 7.23: el resto de las bombas con su dosis (amiodarona, nitroglicerina, BNM)
    "KAP_VIGILIA",
    "KAP_TOT_N", "KAP_TOT_CM", "KAP_TQT_N", "KAP_TQT_TIPO",
    "RESP_SECR_REOL", "RESP_SECR_CAR", "RESP_SECR_QTY", "KTM_NIVEL_KTR",
    "KAP_DVE", "KAP_DVE_ALT", "KAP_TOS", "KAP_PFT", "KAP_DEGLUCION", "KAP_POCL", "KAP_TEST_AZUL", "KAP_ASINCRONICO",
    "VENT_IPAP_MAX", "KAP_OBS",
]

# Eventos que puede anotar el teléfono (svc_kaptus.gs:61-93), en el mismo orden.
KAPTUS_EVENTOS = {
    "INTUBACION": "Intubación", "EXTUBACION": "Extubación programada", "REINTUBACION": "Reintubación",
    "AUTOEXTUBACION": "Autoextubación", "PVE": "Inicio de PVE", "TQT": "Traqueostomía", "DECANULACION": "Decanulación",
    "SUSPENSION_SEDACION": "Suspensión de sedación", "FIN_BNM": "Suspensión de bloqueo neuromuscular",
    "SUSPENSION_DVA": "Suspensión de DVA",
    "ANULACION": "Evento anulado",
    "CORRECCION": "Hora corregida",
    "PRONO": "Inicio de ciclo de prono", "SUPINO": "Supinación", "KTM": "Terapia física (KTM)",
    "AET": "Adecuación del esfuerzo terapéutico", "IMT": "Entrenamiento muscular inspiratorio (IMT)",
    "EDUCACION": "Educación a la familia",
    "EXTUBACION_ACCIDENTAL": "Extubación accidental", "FALLA_POST_EXTUB": "Falla post extubación",
    "PVE_FIN": "Fin de PVE", "PVE_NO_REALIZADA": "PVE no realizada", "PVE_SIN_EXTUBAR": "PVE superada sin extubar",
    "DESVINCULACION": "Desvinculación", "RECONEXION": "Reconexión", "CAMBIO_TUBO": "Cambio de tubo",
    "CAMBIO_CANULA": "Cambio de cánula", "AJUSTE_TUBO": "Ajuste de fijación del tubo", "CULTIVO": "Toma de cultivo",
    "IMAGEN": "Traslado a imagenología", "ASISTENCIA": "Asistencia en procedimiento", "EVALUACION": "Evaluación",
    "TRASLADO": "Traslado de cama", "EQUIPOS": "Cambio de equipos", "FILTRO": "Cambio de filtro",
    "RONDA": "Ronda de equipos",
    "NOTA": "Nota",
    "NOTA_ENTREGA": "Anotado al recibir",
    "METAS": "Metas del paciente",
    "SUPERVISION_SUCCION": "Supervisión de aspiración (pauta 22)",
    "APK": "APK",
    "EGRESO": "Egreso",
}

# Rangos posibles (svc_kaptus.gs:123): un número fuera descarta ese campo, no el control.
KAPTUS_RANGOS = {
    "VENT_VT": (80, 2000), "VENT_FR": (0, 70), "VENT_PEEP": (0, 30), "VENT_PS": (0, 60), "VENT_IPAP": (0, 60),
    "VENT_EPAP": (0, 30), "VENT_PMAX": (0, 80), "VENT_PMEDIA": (0, 50), "VENT_PPL": (0, 60), "VENT_AUTOPEEP": (0, 30),
    "VENT_FIO2": (21, 100), "VENT_SPO2": (50, 100), "VENT_FLUJO": (0, 80), "VENT_LITROS": (0, 80),
    "VENT_TEMP": (30, 40), "VENT_TI": (0.2, 5), "KAP_FC": (20, 250), "KAP_PAS": (40, 300), "KAP_PAD": (15, 200),
    "KAP_PAM": (20, 250), "SED_SAS": (1, 7),
}

# Destino del celular → motivo de egreso del RCE (svc_kaptus.gs:844).
KAPTUS_DEST_MOTIVO = {
    "Medicina": "Traslado a sala", "Cirugía": "Traslado a sala", "Traumatología": "Traslado a sala",
    "Neurología/Neurocirugía": "Traslado a sala", "Pediatría": "Traslado a sala", "Pensionado": "Traslado a sala",
    "Psiquiatría": "Traslado a sala", "UGA": "Traslado a sala", "UTI": "Traslado a sala",
    "Domicilio": "Alta a domicilio", "ELEAM": "Traslado a otro establecimiento",
    "Otro hospital": "Traslado a otro establecimiento",
    "Anatomía patológica": "Fallecimiento", "Fallecimiento (anatomía patológica)": "Fallecimiento",
}

METAS_CLAVES = ["pamMin", "spo2Min", "spo2Max", "sasMin", "sasMax", "picMax"]
_VIAS = ("TOT", "TQT", "Natural", "Full Face", "Oronasal")

# Las expresiones de JS, sin las trampas de Python: `\d` solo ASCII y `fullmatch` (un `$` de Python acepta un salto
# de línea al final).
_RE_TS = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} ([01][0-9]|2[0-3]):[0-5][0-9]")
_RE_ID = re.compile(r"[A-Za-z0-9_-]{6,64}")
_RE_HORA = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_RE_FECHA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RE_TS_MS = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})[ T]([0-9]{2}):([0-9]{2})")
_RE_CLAVE_EVENTO = re.compile(r"[A-Za-z0-9_]{1,30}")
_RE_IDENTIDAD = re.compile(r"(nombre|rut|run|apellidos?)", re.IGNORECASE)
_RE_NUM_CAMA = re.compile(r"([0-9]+)\s*\Z")
_RE_NUMERO_JS = re.compile(r"[+-]?(Infinity|([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?)")
_RE_NUMERO_BASE = re.compile(r"0([xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)")
# _PULSE_RE_RUT (svc_pulse.gs:527): un RUT con guion y dígito verificador.
PULSE_RE_RUT = re.compile(r"(^|[^0-9])[0-9]{1,2}\.?[0-9]{3}\.?[0-9]{3}\s*-\s*[0-9kK](?![0-9A-Za-z])")


def detalle_seguro(s) -> bool:
    """El detalle de las bombas (KAP_*_DETALLE) termina en el texto de la evolución, que otra pantalla pinta (revisión
    del PR #77): solo texto, sin RUT y con el criterio de `topes.texto_libre_seguro` (sin `< > " ' ` \\` ni caracteres
    de control). Ninguna dosis los usa; Diego lo guarda tal cual y confía en que su pantalla lo escape."""
    from rce.api import topes
    return isinstance(s, str) and not topes.texto_libre_malo(s) and not PULSE_RE_RUT.search(s)


# ---------------------------------------------------------------------------
# Lo que el lote pide a otros módulos del RCE (se importan al usarse: los porta otro módulo)
# ---------------------------------------------------------------------------

def _camas():
    return importlib.import_module("rce.logica.camas")


def _equipos():
    return importlib.import_module("rce.logica.equipos")


# ---------------------------------------------------------------------------
# Ayudas de JS
# ---------------------------------------------------------------------------

def _campo(objeto, clave):
    """`objeto.clave` de JS: undefined (None) si el objeto no es un objeto."""
    return objeto.get(clave) if isinstance(objeto, dict) else None


def _obj(x) -> dict:
    """Para leer propiedades: un objeto tal cual; cualquier otra cosa se lee como objeto vacío."""
    return x if isinstance(x, dict) else {}


def _t(x) -> str:
    """`String(x || '')`."""
    return js.texto(js.o(x, ""))


def _celda(fila: dict, columna: str) -> str:
    """`String(fila.COLUMNA || '')` de una fila leída con repo (que no trae las celdas vacías)."""
    return _t(fila.get(columna))


def _cortar(s: str, n: int) -> str:
    """`s.slice(0, n)` de JS (unidades UTF-16), sin dejar la mitad de un carácter."""
    if len(s) <= n // 2:
        return s
    unidades = s.encode("utf-16-le", "surrogatepass")
    if len(unidades) <= 2 * n:
        return s
    return unidades[:2 * n].decode("utf-16-le", "ignore")


def _arriba(s: str) -> str:
    return s.upper()


def _num_txt(n) -> str:
    """`String(n)` de un entero leído con parseInt (None = NaN)."""
    return "NaN" if n is None else js.numero(n)


def _es_numero(v) -> bool:
    """`typeof v === 'number' && isFinite(v)`."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _numero_js(v) -> float:
    """`Number(v)` de JS (NaN si no se puede)."""
    if v is None:
        return math.nan  # undefined (null no llega: las metas lo saltan antes)
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, list):
        return _numero_js(js.texto(v))
    if isinstance(v, dict):
        return math.nan
    s = js.recortar(js.texto(v))
    if s == "":
        return 0.0
    if _RE_NUMERO_BASE.fullmatch(s):
        return float(int(s, 0))
    if _RE_NUMERO_JS.fullmatch(s):
        return float(s.replace("Infinity", "inf"))
    return math.nan


def _limpio(x: float):
    """Un número de JS como lo escribiría JSON: entero si lo es."""
    return int(x) if x.is_integer() and abs(x) <= 2 ** 53 else x


def _parse(texto_json):
    """`JSON.parse(String(x))`; None si no se puede."""
    try:
        return js.parse(js.texto(texto_json))
    except (ValueError, TypeError, RecursionError):
        return None


def _ms(ts) -> "int | None":
    """_msDeTS (infra_fechas.gs:213): 'yyyy-MM-dd HH:mm' → ms tomando la hora como UTC, con el desborde de
    `Date.UTC` (31 de febrero = 3 de marzo)."""
    m = _RE_TS_MS.match(_t(ts))
    if not m:
        return None
    a, me, d, h, mi = (int(x) for x in m.groups())
    a += (me - 1) // 12
    me = (me - 1) % 12 + 1
    try:
        base = datetime(a, me, 1)
    except ValueError:
        return None
    segundos = (base - datetime(1970, 1, 1)).total_seconds() + (d - 1) * 86400 + h * 3600 + mi * 60
    return int(segundos * 1000)


def _antes_de(a, b) -> bool:
    """_pulseAntesDe."""
    ma, mb = _ms(a), _ms(b)
    return ma is not None and mb is not None and ma < mb


def _hora_valida(ts: str) -> bool:
    """La forma de _KAPTUS_RE_TS y además un día que existe. Diferencia deliberada (revisión del PR #72, M2 por otra
    puerta): Diego solo mira la forma y `new Date` corre «2026-06-31» al 1 de julio; así una hora de toma inexistente
    pasaba como del pasado y fijaba TS_INICIO_VA/TS_INICIO_SOPORTE. Aquí es HORA_INVALIDA."""
    if not _RE_TS.fullmatch(ts):
        return False
    try:
        date.fromisoformat(ts[:10])
    except ValueError:
        return False
    return True


def _futura(ahora_ts: str, ts: str) -> bool:
    """`_pulseAntesDe(_pulseTsMas(ahora, 10), ts)`: la hora de toma es más de 10 minutos posterior a ahora."""
    ma, mb = _ms(ahora_ts), _ms(ts)
    return ma is not None and mb is not None and ma + 600000 < mb


def _maximo(*textos) -> str:
    """`[a, b].sort().pop() || ''`."""
    mayor = ""
    for t in textos:
        if js.menor(mayor, t):
            mayor = t
    return mayor


def _stat_iso(v) -> str:
    """_statISO (svc_stats.gs:9): 'yyyy-MM-dd'."""
    if not js.verdad(v):
        return ""
    if isinstance(v, (date, datetime)):
        return v.strftime("%Y-%m-%d")
    return js.texto(v)[:10]


def _filas_donde(hoja: str, columna: str, valor) -> list:
    """repoLeerTodos(hoja, columna, valor): las filas cuya celda, como texto y sin espacios, es igual a `valor`."""
    buscado = js.recortar(js.texto(valor))
    filas = [fila for fila, celda in repo.columna(hoja, columna) if js.recortar(js.texto(celda)) == buscado]
    if not filas:
        return []
    return [celdas for fila, celdas in repo.leer_con_fila(hoja) if fila in set(filas)]


def _buscar_cama(id_cama) -> dict:
    return repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama) or {}


# ---------------------------------------------------------------------------
# Limpieza de lo que manda el celular
# ---------------------------------------------------------------------------

def limpiar_datos(datos) -> dict:
    """_kaptusLimpiarDatos: solo los campos de la lista, solo valores simples, nunca un RUT."""
    out = {}
    datos = _obj(datos)
    for k in KAPTUS_CAMPOS:
        v = datos.get(k)
        if v is None or (isinstance(v, str) and v == ""):
            continue
        if k.endswith("_DETALLE"):
            s = _cortar(js.recortar(v), 200) if isinstance(v, str) else ""
            if s and detalle_seguro(s):   # revisión del PR #77: un número, código o RUT no entra
                out[k] = s
        elif _es_numero(v):
            r = KAPTUS_RANGOS.get(k)
            if r and (v < r[0] or v > r[1]):
                continue  # imposible: casi siempre la casilla equivocada
            out[k] = v
        elif isinstance(v, bool):
            out[k] = v
        elif isinstance(v, str):
            tope = 200 if k.endswith("_DETALLE") else 300 if k == "KAP_OBS" else 80
            s = _cortar(js.recortar(v), tope)
            if s and not PULSE_RE_RUT.search(s):
                out[k] = s
    return out


def limpiar_eventos(evs) -> list:
    """_kaptusLimpiarEventos: hasta 10, tipo del catálogo, hora 'HH:mm' o ''."""
    if not isinstance(evs, list):
        return []
    out = []
    for e in evs[:10]:
        tipo = _arriba(_t(_campo(e, "tipo")))
        if tipo not in KAPTUS_EVENTOS:
            continue
        hora = _t(_campo(e, "hora"))
        out.append({"tipo": tipo, "hora": hora if _RE_HORA.fullmatch(hora) else ""})
    return out


def datos_evento(datos) -> dict:
    """_kaptusDatosEvento (:593): hasta 30 llaves simples, sin nombre ni RUT, textos cortos."""
    if isinstance(datos, list):
        datos = {str(i): v for i, v in enumerate(datos)}
    if not isinstance(datos, dict):
        return {}
    out = {}
    for k in js.claves(datos)[:30]:
        if not _RE_CLAVE_EVENTO.fullmatch(k) or _RE_IDENTIDAD.fullmatch(k):
            continue
        v = datos[k]
        if isinstance(v, bool):
            out[k] = v
        elif _es_numero(v):
            out[k] = v
        elif isinstance(v, str):
            s = _cortar(js.recortar(v), 140 if k in ("descripcion", "texto") else 80)
            if s and not PULSE_RE_RUT.search(s):
                out[k] = s
    return out


def metas_limpias(d) -> dict:
    """_metasLimpias (:1295): números, sí/no y textos cortos (sin RUT)."""
    d = _obj(d)
    o = {}
    for k in METAS_CLAVES:
        v = d.get(k)
        if (isinstance(v, str) and v == "") or v is None:
            continue
        n = _numero_js(v)
        if math.isfinite(n):
            o[k] = _limpio(n)
    if d.get("protPulm") is True or d.get("protPulm") == "true":
        o["protPulm"] = True
    otra = d.get("otra")
    if isinstance(otra, str) and js.recortar(otra):
        t = _cortar(js.recortar(otra), 80)
        if not PULSE_RE_RUT.search(t):
            o["otra"] = t
    fase = d.get("fase")
    if isinstance(fase, str) and js.recortar(fase):
        o["fase"] = _cortar(js.recortar(fase), 80)
    plan = d.get("plan")
    if isinstance(plan, str) and js.recortar(plan):
        t = _cortar(js.recortar(plan), 300)
        if not PULSE_RE_RUT.search(t):
            o["plan"] = t
    return o


# ---------------------------------------------------------------------------
# Firma
# ---------------------------------------------------------------------------

def _firma_norm(f) -> str:
    """_pulseFirmaNorm."""
    return js.recortar(_t(f)).upper()


def firmas_por_correo() -> dict:
    """_kaptusFirmasPorCorreo, la única copia (la importa kaptus_acciones): correo → firma y '@firma:XXX' → firma, de
    KINESIOLOGOS. Sin dotación legible, {} (firma genérica)."""
    m = {}
    try:
        for k in repo.leer("KINESIOLOGOS"):
            correo = js.recortar(_t(k.get("EMAIL"))).lower()
            if js.verdad(k.get("FIRMA")):
                m["@firma:" + _firma_norm(k["FIRMA"])] = _firma_norm(k["FIRMA"])
                if correo:
                    m[correo] = _firma_norm(k["FIRMA"])
    except Exception:  # noqa: BLE001 — sin dotación: firma genérica
        pass
    return m


def firma_de(it, firmas: dict) -> str:
    """_kaptusFirmaDe (:284), la única copia: 1º el correo en KINESIOLOGOS; 2º las iniciales, si esa firma existe;
    si no, KAPTUS."""
    por_correo = firmas.get(js.recortar(_t(_campo(it, "autor"))).lower())
    if js.verdad(por_correo):
        return por_correo
    ini = _firma_norm(_t(_campo(it, "firma")))
    return (firmas.get("@firma:" + ini) if ini else None) or "KAPTUS"


# ---------------------------------------------------------------------------
# Efectos en la cama
# ---------------------------------------------------------------------------

def cama_del_pid(pid) -> "dict | None":
    """_kaptusCamaDelPid (:1331): la cama ocupada con ese episodio, o None si ya no está en la unidad."""
    if not js.verdad(pid):
        return None
    for c in _filas_donde("CAMAS_ESTADO", "PATIENT_ID", pid):
        if config.es_verdadero(c.get("OCUPADA")):
            return c
    return None


def modo_a_cama(id_cama, pid, d, ts) -> None:
    """_kaptusModoACama (:1374): el modo del control, si su vía y su soporte son los de la cama."""
    d = _obj(d)
    modo = js.recortar(_t(d.get("VENT_MODO")))
    if not modo:
        return
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama))
    if not c or _celda(c, "PATIENT_ID") != js.texto(pid):
        return
    if _t(d.get("VENT_VIA_AEREA")) != _celda(c, "VIA_AEREA") or _t(d.get("VENT_SOPORTE")) != _celda(c, "SOPORTE"):
        return
    if _celda(c, "MODO") == modo:
        return
    ref = _maximo(_celda(c, "TS_INICIO_VA")[:16], _celda(c, "TS_INICIO_SOPORTE")[:16])
    if ref and js.menor(js.texto(ts)[:16], ref):
        return
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama), {"MODO": _cortar(modo, 40)})


def metas_a_cama(id_cama, pid, datos, ts) -> None:
    """_metasACama (:1306): manda la más nueva (TS_METAS); la fase pasa a FASE_JSON."""
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama))
    if not c or _celda(c, "PATIENT_ID") != js.texto(pid):
        return
    ts16 = js.texto(ts)[:16]
    if _celda(c, "TS_METAS") and not js.menor(_celda(c, "TS_METAS")[:16], ts16):
        return
    m = metas_limpias(datos)
    cambios = {"METAS_JSON": js.stringify(m), "TS_METAS": ts16}
    if js.verdad(m.get("fase")):
        cambios["FASE_JSON"] = js.stringify([m["fase"]])
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama), cambios)


_RE_PUNTAJE = re.compile(r"-?[0-9]+(?:[.,][0-9]+)?")


def medicion_de_evento(fila) -> "dict | None":
    """La medición de un evento EVALUACION (vigente o anulado), o None. `fechas`: los días en que estuvo (el de ahora y, si se
    corrigió la hora, el original)."""
    from .camas import flotante
    from .evaluaciones import eval_escala
    if _celda(fila, "CODIGO") != "EVALUACION":
        return None
    try:
        d = _obj(_parse(_celda(fila, "DATOS_JSON") or "{}"))
    except ValueError:
        return None
    total = js.recortar("" if d.get("total") is None else js.texto(d["total"]))   # 0 es un puntaje válido
    n, fecha, original = flotante(total.replace(",", ".", 1)), _celda(fila, "FECHA"), _t(d.get("_horaOriginal"))
    if math.isnan(n) or not _RE_PUNTAJE.fullmatch(total):   # «48 y un texto» no es un puntaje: no va a la tarjeta
        return None
    dias = {fecha}
    if _RE_TS.fullmatch(original):
        dias.add(fechas.turno_logico(original[:10], original[11:16])["FECHA"])
    return {"escala": eval_escala(d.get("escala")), "n": n, "fechas": dias, "TOTAL": total, "FECHA": fecha,
            "FIRMA": _celda(fila, "FIRMA"), "anulada": _celda(fila, "ESTADO") == "anulado",
            "turno": _celda(fila, "TURNO"),
            "orden": (fecha, _celda(fila, "TURNO") == "Noche", _celda(fila, "HORA"), _celda(fila, "RECIBIDO_EN"))}


def _medicion_del_pc(e) -> dict:
    """Una fila de EVALUACIONES, con el mismo orden que las del celular. Desde la tarjeta, una medición de las 02:00 queda con
    la fecha del calendario y turno Noche: se ordena por su turno lógico, que es el del día anterior."""
    from .camas import flotante
    total, fecha, cuando = js.texto("" if e.get("TOTAL") is None else e["TOTAL"]), _stat_iso(e.get("FECHA")), _t(e.get("TIMESTAMP"))
    orden = (fecha, _t(e.get("TURNO")) == "Noche", cuando)
    if _t(e.get("ORIGEN")) == "tarjeta" and cuando[:10] == fecha and len(cuando) >= 16:
        t = fechas.turno_logico(fecha, cuando[11:16])
        orden = (t["FECHA"], t["TURNO"] == "Noche", cuando)
    return {"escala": _t(e.get("ESCALA")), "n": flotante(total.replace(",", ".", 1)), "fechas": {fecha}, "TOTAL": e.get("TOTAL"),
            "FECHA": fecha, "FIRMA": _t(e.get("FIRMA")), "anulada": config.es_verdadero(e.get("ANULADA")),
            "turno": None, "orden": orden}   # sin turno, como `_ultima`: para una del PC basta el día


@config.una_lectura()   # el turno y el plazo de cada medición salen de CONFIG, y esto corre con el candado tomado
def refrescar_escalas(pid, *, ahora, antes=None) -> None:
    """MRC y FSS de la tarjeta = la última medición vigente del episodio, del celular (eventos) o del PC (EVALUACIONES).

    Una sola regla para todo lo que las cambia: llega, se anula, se restaura o se corrige una del celular, se guarda una en
    el PC, se corrige el ingreso o se deshace un egreso. Parte de `_kaptusEscalaACama` de Diego (10-dic-2026), más su
    decisión del 17-dic-2026: lo anulado no sigue a la vista. No escribe en EVALUACIONES: el registro es el evento.
    - Solo actúa en las escalas que el celular midió en este episodio; sin eventos, todo queda como estaba.
    - Un valor de la tarjeta que no es de ninguna medición conocida no se borra, y solo lo reemplaza una de ese día o después.
    - La cama se busca por episodio: el paciente pudo cambiar de cama. `antes`: la fila del evento antes del cambio."""
    from .camas import flotante, leer_donde
    from .evaluaciones import EVAL_SERIE, espejo_cama
    from .timeline import fecha_invalida
    pid = _t(pid)
    if not pid or (antes is not None and _celda(antes, "CODIGO") != "EVALUACION"):   # cambió otro evento
        return
    eventos = [m for f in leer_donde("KAPTUS_EVENTOS", "PATIENT_ID", pid) if (m := medicion_de_evento(f))]
    escalas = [x for x in ("MRC", "FSS") if any(m["escala"] == x for m in eventos)]
    cama = next((c for c in leer_donde("CAMAS_ESTADO", "PATIENT_ID", pid) if _ocupada(c)), None) if escalas else None
    if cama is None:
        return
    previa = medicion_de_evento(antes) if antes else None
    todas = eventos + [_medicion_del_pc(e) for e in leer_donde("EVALUACIONES", "PATIENT_ID", pid)]
    vigente = rango.espejo_vigente(cama, ahora)
    for escala in escalas:
        serie = EVAL_SERIE[escala]
        mias = [m for m in todas if m["escala"] == escala]
        validas = [m for m in mias if not m["anulada"] and 0 <= m["n"] <= serie["max"] and not fecha_invalida(m["FECHA"], ahora)
                   and not rango.fuera(cama, m["FECHA"], m["turno"], ahora)]
        # La hora va al minuto: con la misma, vale la que llegó después (quien se equivocó la registra de nuevo). `max` deja la
        # primera de un empate, así que se recorre desde la última fila.
        ultima = max(reversed(validas), key=lambda m: m["orden"], default=None)
        celda = cama.get(serie["ult"])
        valor = flotante(js.texto("" if celda is None else celda).replace(",", ".", 1))
        dia = _stat_iso(cama.get(serie["fecha"]))
        conocida = any(m["n"] == valor and dia in m["fechas"] for m in mias + ([previa] if previa and previa["escala"] == escala else []))
        if ultima is None:
            if not conocida:
                continue
            ultima = {"TOTAL": "", "FECHA": "", "FIRMA": ""}
        elif not conocida and _stat_iso(vigente.get(serie["fecha"])) > ultima["FECHA"]:
            continue
        nuevo = {serie["ult"]: ultima["TOTAL"], serie["fecha"]: ultima["FECHA"], serie["firma"]: ultima["FIRMA"]}
        if any(js.texto("" if cama.get(k) is None else cama[k]) != js.texto(v) for k, v in nuevo.items()):
            espejo_cama(cama["ID_CAMA"], escala, ultima)


def via_a_cama(id_cama, pid, d, ts, turno_key, id_evento) -> None:
    """_kaptusViaACama (:1342): la vía aérea cambia al tiro; VA_KAPTUS_JSON guarda cómo estaba (una vez por turno)."""
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama))
    if not c or _celda(c, "PATIENT_ID") != js.texto(pid) or not config.es_verdadero(c.get("OCUPADA")):
        return
    d = _obj(d)
    t16 = _t(ts)[:16]
    ref = _maximo(_celda(c, "TS_INICIO_VA")[:16], _celda(c, "TS_INICIO_SOPORTE")[:16])
    if ref and not js.menor(ref, t16):
        return  # el RCE ya registró algo más nuevo: no se pisa
    va_fin, sop_fin, modo_fin = _t(d.get("vaFin")), _t(d.get("sopFin")), _t(d.get("modoFin"))
    if va_fin not in _VIAS:
        return
    cambios = {}
    fecha = t16[:10]
    marca = _parse(_celda(c, "VA_KAPTUS_JSON") or "null")
    if not js.verdad(marca) or _campo(marca, "turnoKey") != turno_key:
        cambios["VA_KAPTUS_JSON"] = js.stringify({"turnoKey": turno_key, "ev": id_evento, "antes": {
            "VIA_AEREA": js.o(c.get("VIA_AEREA"), ""), "SOPORTE": js.o(c.get("SOPORTE"), ""),
            "MODO": js.o(c.get("MODO"), ""),
            "FECHA_INICIO_VA": _stat_iso(c.get("FECHA_INICIO_VA")) or _celda(c, "FECHA_INICIO_VA")[:10],
            "TS_INICIO_VA": js.o(c.get("TS_INICIO_VA"), ""),
            "FECHA_INICIO_SOPORTE": _stat_iso(c.get("FECHA_INICIO_SOPORTE")) or _celda(c, "FECHA_INICIO_SOPORTE")[:10],
            "TS_INICIO_SOPORTE": js.o(c.get("TS_INICIO_SOPORTE"), "")}})
    if va_fin != _celda(c, "VIA_AEREA"):
        cambios["VIA_AEREA"] = va_fin
        if va_fin == "Natural":
            cambios["FECHA_INICIO_VA"] = ""
            cambios["TS_INICIO_VA"] = ""
        else:
            cambios["FECHA_INICIO_VA"] = fecha
            cambios["TS_INICIO_VA"] = t16
    if sop_fin and sop_fin != _celda(c, "SOPORTE"):
        cambios["SOPORTE"] = sop_fin
        cambios["FECHA_INICIO_SOPORTE"] = fecha
        cambios["TS_INICIO_SOPORTE"] = t16
    if sop_fin or modo_fin:
        cambios["MODO"] = modo_fin
    if js.verdad(d.get("calibre")) and va_fin == "TOT":
        cambios["TOT_NUMERO"] = _cortar(js.texto(d["calibre"]), 6)
    if js.verdad(d.get("fijacionCm")) and va_fin == "TOT":
        cambios["TOT_CM_LABIO"] = _cortar(js.texto(d["fijacionCm"]), 6)
    if js.verdad(d.get("calibre")) and va_fin == "TQT":
        cambios["TQT_CALIBRE"] = _cortar(js.texto(d["calibre"]), 6)
    if cambios:
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama), cambios)


def aplicar_correccion(id_evento, en_ts, motivo, firma) -> bool:
    """_kaptusAplicarCorreccion (:503): la hora que vale; la original queda en DATOS_JSON._horaOriginal."""
    en_ts = _t(en_ts)
    if not js.verdad(id_evento) or not _RE_TS.fullmatch(en_ts):
        return False
    fila = repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", id_evento)
    if not fila:
        return False
    datos = _parse(_celda(fila, "DATOS_JSON") or "{}")
    datos = datos if isinstance(datos, dict) else {}
    if not js.verdad(datos.get("_horaOriginal")):
        datos["_horaOriginal"] = _celda(fila, "HORA")
    datos["hora"] = en_ts[11:16]
    datos["_corregido"] = {"en": en_ts[:16], "motivo": _cortar(_t(motivo), 200), "firma": _cortar(_t(firma), 8)}
    t = fechas.turno_logico(en_ts[:10], en_ts[11:16])
    repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", id_evento, {
        "HORA": en_ts[:16], "FECHA": t["FECHA"], "TURNO": t["TURNO"], "TURNO_KEY": t["TURNO_KEY"],
        "DATOS_JSON": js.stringify(datos)})
    return True


# ---------------------------------------------------------------------------
# Traslado y equipos
# ---------------------------------------------------------------------------

def num_cama(x) -> "int | None":
    """_kaptusNumCama: «UCI-03» o «3» → 3 (None = NaN)."""
    m = _RE_NUM_CAMA.search(_t(x))
    return int(m.group(1)) if m else None


def _en_rango(n, n_camas) -> bool:
    return n is not None and 1 <= n <= n_camas + KAPTUS_CAMAS_PRUEBA


def _ocupada(c: dict) -> bool:
    return config.es_verdadero(c.get("OCUPADA")) and js.verdad(c.get("PATIENT_ID"))


def aplicar_traslado(it, n_camas, firmas, *, ahora) -> dict:
    """_kaptusAplicarTraslado (:886): lo mismo que «mover a cama vacía», una sola vez."""
    datos = _obj(_campo(it, "datos"))
    desde, hasta = num_cama(datos.get("desde")), num_cama(datos.get("hasta"))
    if not _en_rango(desde, n_camas) or not _en_rango(hasta, n_camas) or desde == hasta:
        return {"ok": False, "motivo": "TRASLADO_CAMAS_INVALIDAS"}
    origen, destino = _buscar_cama(str(desde)), _buscar_cama(str(hasta))
    pid = _t(_campo(it, "pid"))
    if pid:
        if _celda(destino, "PATIENT_ID") == pid and _ocupada(destino):
            return {"ok": True, "yaEstaba": True}
        if _celda(origen, "PATIENT_ID") != pid:
            return {"ok": False, "motivo": "TRASLADO_OTRO_PACIENTE"}
    if not _ocupada(origen) and _ocupada(destino):
        return {"ok": True, "yaEstaba": True}
    if not _ocupada(origen):
        return {"ok": False, "motivo": "TRASLADO_ORIGEN_VACIA"}
    if _ocupada(destino):
        return {"ok": False, "motivo": "TRASLADO_DESTINO_OCUPADA"}
    firma = firma_de(it, firmas)
    r = _camas().mover_a_cama_vacia(str(desde), str(hasta), {"firma": firma, "email": ""}, ahora=ahora)
    return {"ok": True} if isinstance(r, dict) and js.verdad(r.get("ok")) else {"ok": False, "motivo": "TRASLADO_FALLO"}


def aplicar_equipos(id_cama, lista, firma, *, ahora) -> dict:
    """_kaptusAplicarEquipos (:977): pone en la cama los equipos que Kaptus dice que están en la sala."""
    avisos = []
    if not isinstance(lista, list) or not lista:
        return {"ok": True, "avisos": avisos}
    eq = _equipos()
    vms = [v for v in repo.leer("VENTILADORES") if config.es_verdadero(v.get("ACTIVO"))]
    por_clave = {}
    for v in vms:
        por_clave[eq_clave(v.get("NOMBRE"))] = v
    quiero = []
    for q in lista[:8]:
        v = por_clave.get(eq_clave(_campo(q, "equipo")))
        if not v:
            avisos.append("«" + _t(_campo(q, "equipo")) + "»" + autoria.FUERA_DEL_INVENTARIO)
            continue
        quiero.append({"v": v, "enUso": js.verdad(_campo(q, "enUso"))})

    def ya_esta(v):
        return v.get("UBIC_TIPO") == "CAMA" and js.texto(v.get("UBIC_DETALLE", "")) == id_cama

    movs = []
    for q in quiero:
        if not ya_esta(q["v"]):
            movs.append({"idVm": q["v"].get("ID_VM", ""), "tipo": "CAMA", "detalle": id_cama, "enUso": q["enUso"],
                         "motivo": "Kaptus"})
    # Un VM que no viene en la lista NO sale de la cama: queda sin uso, salvo que entre otro VM (28-nov-2026).
    entra_otro_vm = any(eq.vm_categoria(q["v"]) == "VM" for q in quiero)
    quedan_sin_uso = []
    for v in vms:
        if not ya_esta(v):
            continue
        cat = eq.vm_categoria(v)
        if cat not in ("VM", "VNI", "CNAF"):
            continue
        if any(q["v"].get("ID_VM") == v.get("ID_VM") for q in quiero):
            continue
        if cat == "VM" and not entra_otro_vm:
            if config.es_verdadero(v.get("EN_USO")):
                quedan_sin_uso.append(v.get("ID_VM"))
            continue
        movs.append({"idVm": v.get("ID_VM", ""), "tipo": "PASILLO", "motivo": "Kaptus: ya no está en la sala"})
    for id_vm in quedan_sin_uso:
        repo.actualizar("VENTILADORES", "ID_VM", id_vm, {"EN_USO": False})
    if movs:
        r = eq.mover_ventiladores_lote({"movimientos": movs}, {"firma": firma, "email": ""}, ahora=ahora)
        if not isinstance(r, dict) or r.get("ok") is False:
            avisos.append("no se pudo mover: " + _t(_campo(r, "error")))
            return {"ok": False, "avisos": avisos}
    for q in quiero:  # «en uso» de los que ya estaban en la cama (los que se movieron ya lo traen)
        if ya_esta(q["v"]) and config.es_verdadero(q["v"].get("EN_USO")) != q["enUso"]:
            repo.actualizar("VENTILADORES", "ID_VM", q["v"].get("ID_VM"), {"EN_USO": q["enUso"]})
    return {"ok": True, "avisos": avisos}


# ---------------------------------------------------------------------------
# El lote
# ---------------------------------------------------------------------------

def _ids_guardados(hoja: str, columna: str, ids: set) -> set:
    return {js.texto(celda) for _, celda in repo.columna(hoja, columna) if js.texto(celda) in ids}


def desde_servidor(items, *, ahora: datetime) -> dict:
    """kaptusDesdeServidor (svc_kaptus.gs:297), sin la llave ni el interruptor (los revisa quien llama).
    {ok, recibidos:[id], rechazados:[{id, motivo}], avisosEquipos:[texto]}, o {ok:false, error}."""
    lista = items if js.verdad(items) else []
    if not isinstance(lista, list):
        return {"ok": False, "error": "PETICION_INVALIDA"}
    if len(lista) > KAPTUS_SERVIDOR_MAX:
        return {"ok": False, "error": "DEMASIADOS"}
    if not lista:
        return {"ok": True, "recibidos": [], "rechazados": [], "enlace": "listo"}
    try:
        return indivisible.todo_o_nada(lambda: _lote(lista, ahora=ahora), espera_s=ESPERA_CANDADO_S)
    except candado.Ocupado:
        return {"ok": False, "error": "OCUPADO"}


# Un valor que la columna no acepta (1264, 1265, 1292, 1366, 1406) es del ítem; cualquier otro error de éstos, del servidor.
_ERRORES_DE_LA_BASE = (OperationalError, ProgrammingError, InterfaceError, InternalError, NotSupportedError)
_CODIGOS_DE_VALOR = (1264, 1265, 1292, 1366, 1406)
MAX_APARTADOS = 20
MAX_APARTADOS_DENTRO = 2   # dentro de otra escritura (el alta directa) todos los ensayos son bajo un mismo candado


class _Ensayo(Exception):
    """Deshace un lote que se corrió solo para ver si lanza."""


def _es_del_item(e: Exception) -> bool:
    if isinstance(e, (indivisible.BitacoraFallo, candado.Ocupado)):
        return False
    return not isinstance(e, _ERRORES_DE_LA_BASE) or bool(e.args and e.args[0] in _CODIGOS_DE_VALOR)


def _revienta(lista: list, *, ahora: datetime) -> bool:
    def hacer():
        _lote(lista, ahora=ahora)
        raise _Ensayo
    try:
        indivisible.todo_o_nada(hacer, espera_s=ESPERA_CANDADO_S)
    except _Ensayo:
        return False
    except Exception as e:  # noqa: BLE001
        if not _es_del_item(e):
            raise
        return True
    return False


def _culpable(lista: list, *, ahora: datetime) -> dict:
    """Un ítem que hace lanzar a `lista`, partiéndola por la mitad (8 ensayos para 200 ítems)."""
    while len(lista) > 1:
        mitad = len(lista) // 2
        lista = lista[:mitad] if _revienta(lista[:mitad], ahora=ahora) else lista[mitad:]
    return lista[0]


def entregar(items: list, *, ahora: datetime) -> dict:
    """`desde_servidor`, sin que un ítem que lo hace lanzar trabe a los demás: se busca cuál es, se entrega el resto
    entero (en un solo lote: el orden entre traslados, controles y altas importa) y el malo vuelve como rechazado con
    ERROR_INTERNO. Solo se aparta si algo de lo demás sí entró: si no entra nada, el problema puede ser del servidor y
    todo sigue esperando. Lo apartado no se pierde: está en las hojas MOVIL_* del celular."""
    try:
        return desde_servidor(items, ahora=ahora)
    except Exception as e:  # noqa: BLE001
        if not _es_del_item(e):
            raise
        original = e
    van, malos = list(items), []
    tope = MAX_APARTADOS_DENTRO if indivisible.abierta() else MAX_APARTADOS
    while len(van) > 1 and len(malos) < tope:
        malo = _culpable(van, ahora=ahora)
        malos.append(malo)
        van = [x for x in van if x is not malo]
        try:
            r = desde_servidor(van, ahora=ahora)
        except Exception as e:  # noqa: BLE001
            if not _es_del_item(e):
                raise
            continue
        if not isinstance(r, dict) or not r.get("ok"):
            return r
        if not r["recibidos"]:
            break
        for m in malos:
            if _revienta([m], ahora=ahora):   # uno que solo falla acompañado no se condena: sigue esperando
                registro_log.error("Kaptus: ítem apartado del lote (%s)", type(original).__name__)
                r["rechazados"].append({"id": _t(_campo(m, "id")), "motivo": "ERROR_INTERNO"})
        return r
    raise original


def _lote(lista: list, *, ahora: datetime) -> dict:
    ahora_ts = fechas.ts(ahora)
    n_camas = js.entero(config.valor("NUM_CAMAS", "18")) or 18
    firmas = firmas_por_correo()
    recibidos, rechazados = [], []

    # Lo que ya llegó una vez, o lo que manda el relleno, NO vuelve a mover camas, equipos ni filtros.
    ids = {js.texto(_campo(it, "id")) for it in lista if js.verdad(_campo(it, "id"))}
    vistos = _ids_guardados("KAPTUS_EVENTOS", "ID_EVENTO", ids) | _ids_guardados("KAPTUS_CONTROLES", "ID_CONTROL", ids)

    def valido(it):
        if not js.verdad(it) or not _RE_ID.fullmatch(_t(_campo(it, "id"))):
            return False
        c, ts = js.entero(_campo(it, "cama")), _t(_campo(it, "horaToma"))
        if not _en_rango(c, n_camas) or not _hora_valida(ts) or _futura(ahora_ts, ts):
            return False
        tipo = _campo(it, "tipo")
        if tipo == "EVENTO" and _arriba(_t(_campo(it, "evento"))) not in KAPTUS_EVENTOS:
            return False
        return tipo in ("EVENTO", "CONTROL")

    def con_efecto(it):
        return (js.verdad(it) and _campo(it, "relleno") is not True and _t(_campo(it, "id")) not in vistos
                and valido(it))

    def es_evento(it, *codigos):
        return _campo(it, "tipo") == "EVENTO" and _arriba(_t(_campo(it, "evento"))) in codigos

    # 1. Cambios de cama primero: los controles que vienen detrás ya traen la cama nueva.
    ya_movidos = {}
    efectos = []   # lo que movió algo antes del paso 5: queda en la bitácora aunque el ítem se rechace después

    def anotar_efecto(it, tipo, cama, pid):
        efectos.append({"id": _t(_campo(it, "id")), "tipo": tipo, "cama": cama, "pid": pid, "firma": firma_de(it, firmas),
                        "autor": _campo(it, "autor"), "sube": autoria.sube_de(it)})

    for it in lista:
        if not js.verdad(it) or not es_evento(it, "TRASLADO"):
            continue
        id_ = _t(_campo(it, "id"))
        if not con_efecto(it):
            ya_movidos[id_] = {"ok": True}
            continue
        r = aplicar_traslado(it, n_camas, firmas, ahora=ahora)
        if not r["ok"]:
            rechazados.append({"id": id_, "motivo": r["motivo"]})
        elif not r.get("yaEstaba"):
            hasta = str(num_cama(_obj(_campo(it, "datos")).get("hasta")))
            anotar_efecto(it, "TRASLADO", hasta, _celda(_buscar_cama(hasta), "PATIENT_ID"))
        ya_movidos[id_] = r

    # 2. Equipos de la sala: por cama, la lista MÁS RECIENTE del lote.
    ult_equipos = {}
    for it in lista:
        equipos_it = _campo(it, "equipos")
        if not js.verdad(it) or not isinstance(equipos_it, list) or not equipos_it or not con_efecto(it):
            continue
        c = js.entero(_campo(it, "cama"))
        ts = _t(_campo(it, "horaToma"))
        if not _en_rango(c, n_camas):
            continue
        if js.verdad(_campo(it, "pid")):  # los equipos van a la cama donde está HOY ese episodio
            est = _buscar_cama(_num_txt(c))
            if _celda(est, "PATIENT_ID") != js.texto(_campo(it, "pid")):
                d = cama_del_pid(js.texto(_campo(it, "pid")))
                if not d:
                    continue
                c = js.entero(d.get("ID_CAMA", ""))
        clave = _num_txt(c)
        if clave not in ult_equipos or not js.menor(ts, ult_equipos[clave]["ts"]):
            ult_equipos[clave] = {"ts": ts, "equipos": equipos_it, "autor": _campo(it, "autor"), "it": it}
    avisos_equipos, avisos_bitacora = [], []
    for c in js.claves(ult_equipos):
        cama_est = _buscar_cama(c)
        if not config.es_verdadero(cama_est.get("OCUPADA")):
            continue
        u = ult_equipos[c]
        anotar_efecto(u["it"], "EQUIPOS", c, _celda(cama_est, "PATIENT_ID"))
        rr = aplicar_equipos(c, u["equipos"], firma_de(u, firmas), ahora=ahora)  # sin `firma`: solo el correo
        avisos_equipos += ["Cama " + c + ": " + a for a in rr.get("avisos") or []]
        avisos_bitacora += ["Cama " + c + ": " + autoria.aviso_de_equipo(a) for a in rr.get("avisos") or []]

    # 3. Ronda y filtros, por hora de toma (manda la última edición).
    rondas = sorted((it for it in lista if con_efecto(it) and es_evento(it, "FILTRO", "RONDA")),
                    key=lambda it: _t(_campo(it, "horaToma")))
    for it in rondas:
        c = _num_txt(js.entero(_campo(it, "cama")))
        cama_est = _buscar_cama(c)
        pid_it = _campo(it, "pid")
        if js.verdad(pid_it) and _celda(cama_est, "PATIENT_ID") != js.texto(pid_it):
            d = cama_del_pid(js.texto(pid_it))
            if not d:
                continue
            cama_est, c = d, js.texto(d.get("ID_CAMA", ""))
        if not config.es_verdadero(cama_est.get("OCUPADA")):
            continue
        anotar_efecto(it, _arriba(_t(_campo(it, "evento"))), c, _celda(cama_est, "PATIENT_ID"))
        ctx = {"firma": firma_de(it, firmas), "email": ""}
        datos = _obj(_campo(it, "datos"))
        try:  # una cama de prueba o un dato raro no puede tumbar el lote entero
            with transaction.atomic(using=ALIAS):
                if es_evento(it, "FILTRO"):
                    fecha, k = _t(datos.get("fecha")), js.texto(datos["k"]) if "k" in datos else "undefined"
                    if _RE_FECHA.fullmatch(fecha) and k in ("hme", "hepa", "tc"):
                        _equipos().equipo_filtro_fecha({"k": k, "idCama": c, "fecha": fecha, "origen": "kaptus"},
                                                       ctx, ahora=ahora)
                else:
                    _equipos().equipo_check({"idCama": c, "detalle": {"origen": "kaptus",
                                                                       "hallazgos": _t(datos.get("hallazgos"))}},
                                            ctx, ahora=ahora)
        except Exception as e:  # noqa: BLE001 — como el try/catch de Diego
            registro_log.warning("Ronda/filtro de Kaptus no aplicado en cama %s (%s)", c, type(e).__name__)

    # 4. Anulaciones y correcciones ya guardadas, por evento al que apuntan (pueden llegar antes que su evento).
    marcas = {}
    for cod in ("ANULACION", "CORRECCION"):
        for f in _filas_donde("KAPTUS_EVENTOS", "CODIGO", cod):
            d = _obj(_parse(_celda(f, "DATOS_JSON") or "{}"))
            obj = _t(js.o(d.get("corrige"), "")) if d.get("anula") is True else _t(js.o(d.get("anula"),
                                                                                         d.get("corrige"), ""))
            if obj:
                marcas.setdefault(obj, []).append({"cod": js.texto(f.get("CODIGO", "")),
                                                   "pid": _celda(f, "PATIENT_ID"), "datos": d,
                                                   "firma": _celda(f, "FIRMA"), "en": _celda(f, "RECIBIDO_EN")})

    # 5. El lote, en orden de llegada.
    altas, hechos = [], []
    with candado.bajo_candado(CANDADO, ESPERA_CANDADO_S):
        for it in lista:
            _uno(it, ahora=ahora, ahora_ts=ahora_ts, n_camas=n_camas, firmas=firmas, vistos=vistos,
                 ya_movidos=ya_movidos, marcas=marcas, altas=altas, recibidos=recibidos, rechazados=rechazados, hechos=hechos)

    anotados = {h["id"] for h in hechos}
    hechos += [e for e in efectos if e["id"] not in anotados]

    # 6. El alta oficial de cada egreso del celular, solo si la cama SIGUE con ese mismo episodio.
    for a in altas:
        _alta(a, ahora=ahora)
    autores = {(autoria.correo(_campo(it, "autor")), autoria.sube_de(it)) for it in lista}
    autor, sube = autores.pop() if len(autores) == 1 else (autoria.VARIOS, None)
    autoria.anotar_grupos(ahora, "KAPTUS_ENLACE", "KAPTUS_REGISTROS",
                          f"{len(recibidos)} recibidos, {len(rechazados)} rechazados"
                          + (" · equipos: " + " | ".join(avisos_bitacora) if avisos_bitacora else ""), hechos,
                          autor=autor, sube=sube)
    return {"ok": True, "recibidos": recibidos, "rechazados": rechazados, "avisosEquipos": avisos_equipos}


def _con_piso(codigo: str) -> bool:
    """¿Este registro se rechaza si es anterior al turno de ingreso, aunque traiga su estadía? Una EVALUACION, siempre
    (diferencia 43). Controles ('') y demás eventos, solo con MOVIL_CONTROLES_DESDE_INGRESO (diferencia 45, apagada)."""
    if codigo in ("ANULACION", "CORRECCION"):
        return False
    return codigo == "EVALUACION" or settings.MOVIL_CONTROLES_DESDE_INGRESO


def _antes_del_ingreso(cama_est: dict, ts: str, ahora) -> bool:
    """¿La hora de la toma cae en un turno anterior al de ingreso? Sin fecha de ingreso no se sabe: False."""
    t = fechas.turno_logico(ts[:10], ts[11:16])
    return rango.fuera(cama_est, t["FECHA"], t["TURNO"], ahora) == "antes"


def _uno(it, *, ahora, ahora_ts, n_camas, firmas, vistos, ya_movidos, marcas, altas, recibidos, rechazados, hechos):
    """Un ítem del lote (el cuerpo del forEach bajo `_pulseConLock`). `hechos`: lo que cambió algo, para la bitácora."""
    id_ = _t(_campo(it, "id"))
    if _campo(it, "tipo") == "EVENTO" and _arriba(_t(_campo(it, "evento"))) == "EGRESO" and _RE_ID.fullmatch(id_) \
            and (aplicado := _egreso_aplicado(id_, _t(_campo(it, "horaToma")))):   # ya dio el alta: no se repite
        if _ultimo_desegreso(aplicado.patient_id) >= fechas.ahora_ts(aplicado.en):
            rechazados.append({"id": id_, "motivo": "EGRESO_DESHECHO"})
        else:
            recibidos.append(id_)
        return
    if id_ in ya_movidos and not ya_movidos[id_]["ok"]:
        return
    if id_ in vistos:  # lo ya guardado NO se reescribe: un reenvío confirma y nada más
        recibidos.append(id_)
        return

    def no(motivo):
        rechazados.append({"id": id_, "motivo": motivo})

    if not _RE_ID.fullmatch(id_):
        return no("ID_INVALIDO")
    cama = js.entero(_campo(it, "cama"))
    if not _en_rango(cama, n_camas):
        return no("CAMA_INVALIDA")
    ts = _t(_campo(it, "horaToma"))
    if not _hora_valida(ts):
        return no("HORA_INVALIDA")
    if _futura(ahora_ts, ts):
        return no("HORA_FUTURA")
    cama_est = _buscar_cama(_num_txt(cama))
    # Si el celular dice de qué episodio es, manda el EPISODIO y no el número de cama (1-dic-2026).
    pid_cel = _t(_campo(it, "pid"))
    if pid_cel and _celda(cama_est, "PATIENT_ID") != pid_cel:
        donde = cama_del_pid(pid_cel)
        if not donde:
            return no("PACIENTE_YA_NO_ESTA")
        cama, cama_est = js.entero(donde.get("ID_CAMA", "")), donde
    pid = _celda(cama_est, "PATIENT_ID")
    ocupada = cama_est.get("OCUPADA")
    if not pid or ocupada is False or (ocupada is not None and js.texto(ocupada).upper() == "FALSE"):
        return no("CAMA_VACIA")
    # 8-dic-2026 (svc_kaptus.gs l. 442-448, 0b22283; Diego: «basta que coincida con el RUT, la hora que vale es la del
    # celular»): si el celular dice de qué estadía es y es la que el SERVIDOR tiene en esta cama (después de seguir al
    # episodio a su cama de hoy), entra aunque sea anterior a la hora de ingreso escrita en el PC. Sin estadía, la hora
    # sigue protegiendo: un control solo con número de cama, anterior al ingreso, puede ser del paciente de antes.
    por_estadia = bool(pid_cel) and pid == pid_cel
    ingreso = _celda(cama_est, "TS_INGRESO")[:16]
    if not por_estadia and ingreso and _RE_TS.fullmatch(ingreso) and js.menor(ts, ingreso):
        return no("ANTES_DEL_INGRESO")
    # Marcas que llegaron antes que este evento (esperaba): vale su última hora corregida, y lo anulado no toca la cama.
    cod_ev = _arriba(_t(_campo(it, "evento"))) if _campo(it, "tipo") == "EVENTO" else ""
    suyas = [m for m in marcas.get(id_, []) if m["pid"] == pid]
    anulada = any(m["cod"] == "ANULACION" or m["datos"].get("anula") is True for m in suyas)
    horas = [_t(m["datos"].get("en")) for m in suyas if m["cod"] == "CORRECCION" and m["datos"].get("anula") is not True
             and _RE_TS.fullmatch(_t(m["datos"].get("en")))]
    # Solo un evento puede entrar ya anulado: un control quedaría vigente.
    if not (anulada and cod_ev) and _con_piso(cod_ev) and _antes_del_ingreso(cama_est, horas[-1] if horas else ts, ahora):
        return no("ANTES_DEL_INGRESO")
    # Una corrección tampoco deja su evento antes del ingreso. Si el evento aún no llega, se juzga cuando llegue.
    en = _t(_obj(_campo(it, "datos")).get("en")) if cod_ev == "CORRECCION" else ""
    if _RE_TS.fullmatch(en) and _antes_del_ingreso(cama_est, en, ahora):
        corregido = repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", _t(_obj(_campo(it, "datos")).get("corrige"))) or {}
        if _celda(corregido, "PATIENT_ID") == pid and _con_piso(_celda(corregido, "CODIGO")):
            return no("ANTES_DEL_INGRESO")
    firma = firma_de(it, firmas)
    t = fechas.turno_logico(ts[:10], ts[11:16])
    id_cama = _num_txt(cama)
    datos = _campo(it, "datos")
    tipo = _campo(it, "tipo")
    hecho = {"id": id_, "tipo": "CONTROL", "cama": id_cama, "pid": pid, "firma": firma, "autor": _campo(it, "autor"),
             "sube": autoria.sube_de(it)}
    if tipo == "CONTROL":
        repo.upsert("KAPTUS_CONTROLES", "ID_CONTROL", {
            "ID_CONTROL": id_, "ID_CAMA": id_cama, "PATIENT_ID": pid,
            "FECHA": t["FECHA"], "TURNO": t["TURNO"], "TURNO_KEY": t["TURNO_KEY"], "HORA_TOMA": ts,
            "FIRMA": firma, "ESTADO": "vigente",
            "DATOS_JSON": js.stringify(limpiar_datos(datos)),
            "EVENTOS_JSON": js.stringify(limpiar_eventos(_campo(it, "eventos"))),
            "RECIBIDO_EN": ahora_ts,
        })
        if not js.verdad(_campo(it, "relleno")):  # el modo del celular se ve en la cama si vía y soporte coinciden
            modo_a_cama(id_cama, pid, js.o(datos, {}), ts)
    elif tipo == "EVENTO":
        cod = _arriba(_t(_campo(it, "evento")))
        if cod not in KAPTUS_EVENTOS:
            return no("EVENTO_DESCONOCIDO")
        if cod == "EGRESO":  # no se guarda como evento: el RCE da el alta oficial al soltar el candado
            if not js.verdad(_campo(it, "relleno")):
                if _ultimo_desegreso(pid)[:16] >= ts[:16]:
                    return no("EGRESO_DESHECHO")
                altas.append({"id": id_, "cama": id_cama, "pid": pid, "datos": _obj(datos), "firma": firma,
                              "turno": t["TURNO"], "hora": ts, "hecho": {**hecho, "tipo": cod}})
                hechos.append({**hecho, "tipo": cod})
            recibidos.append(id_)
            return
        hecho["tipo"] = cod
        marca = cod in ("ANULACION", "CORRECCION")
        if marca:  # solo dentro del MISMO episodio (28-nov-2026)
            objetivo = _t(_obj(datos).get("anula" if cod == "ANULACION" else "corrige"))
            fo = repo.buscar("KAPTUS_EVENTOS", "ID_EVENTO", objetivo) if objetivo else None
            if fo and _celda(fo, "PATIENT_ID") == pid:
                if cod == "ANULACION":
                    repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", objetivo, {"ESTADO": "anulado"})
                else:
                    aplicar_correccion(objetivo, _t(_obj(datos).get("en")), _t(_obj(datos).get("motivo")), firma)
                refrescar_escalas(pid, ahora=ahora, antes=fo)
            if objetivo:
                marcas.setdefault(objetivo, []).append({"cod": cod, "pid": pid, "datos": _obj(datos),
                                                        "firma": firma, "en": ahora_ts})
        repo.upsert("KAPTUS_EVENTOS", "ID_EVENTO", {
            "ID_EVENTO": id_, "ID_CAMA": id_cama, "PATIENT_ID": pid,
            "FECHA": t["FECHA"], "TURNO": t["TURNO"], "TURNO_KEY": t["TURNO_KEY"], "HORA": ts,
            "CODIGO": cod, "FIRMA": firma, "ESTADO": "anulado" if marca else "vigente",  # la marca no se muestra
            "DATOS_JSON": js.stringify(datos_evento(datos)),
            "RECIBIDO_EN": ahora_ts,
        })
        if cod == "METAS" and not anulada:   # anulado mientras esperaba: no llega a la cama
            metas_a_cama(id_cama, pid, js.o(datos, {}), ts)
        if not anulada and not js.verdad(_campo(it, "relleno")) and js.verdad(_obj(datos).get("vaFin")):
            via_a_cama(id_cama, pid, datos, ts, t["TURNO_KEY"], id_)
        if not marca and marcas.get(id_):  # marcas que llegaron antes que este evento
            del_mismo = [m for m in marcas[id_] if m["pid"] == pid]
            if any(m["cod"] == "ANULACION" or m["datos"].get("anula") is True for m in del_mismo):
                repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", id_, {"ESTADO": "anulado"})
            corr = [m for m in del_mismo if m["cod"] == "CORRECCION" and m["datos"].get("anula") is not True
                    and js.verdad(m["datos"].get("en"))]
            if corr:
                c = corr[-1]
                aplicar_correccion(id_, js.texto(c["datos"]["en"]), _t(c["datos"].get("motivo")), c["firma"])
        if cod == "EVALUACION" and not js.verdad(_campo(it, "relleno")):   # al final: ya con sus marcas aplicadas
            refrescar_escalas(pid, ahora=ahora)
    else:
        return no("TIPO_INVALIDO")
    hechos.append(hecho)
    recibidos.append(id_)


def _egreso_aplicado(id_: str, hora: str):
    from rce.models import EgresoAplicado
    return EgresoAplicado.objects.using(ALIAS).filter(id_item=id_, hora_toma=hora[:16]).first()


def _ultimo_desegreso(pid: str) -> str:
    """Cuándo Coordinación deshizo por última vez el egreso de este episodio («yyyy-MM-dd HH:mm:ss»), o "".

    Un egreso del celular con hora anterior (o del mismo minuto: no se distinguen) es de antes de deshacerlo, aunque
    venga con la hora corregida o el alta haya entrado por otra vía: se rechaza EGRESO_DESHECHO, sin dar el alta ni
    confirmarla. Sale de AUDIT_LOG, que se escribe en la misma transacción que el desegreso, y de su repuesto."""
    filas = [c for _, c in repo.leer_columnas("AUDIT_LOG", ["TIMESTAMP"], filtro=Q(ACCION="DESEGRESO", PATIENT_ID=pid))]
    filas += [c for c in repuesto.lineas("AUDIT_LOG") if c["ACCION"] == "DESEGRESO" and c["PATIENT_ID"] == pid]
    return max((t for t in (js.texto(c["TIMESTAMP"]) for c in filas) if _RE_TS.fullmatch(t[:16])), default="")


def _alta(a: dict, *, ahora) -> None:
    def anotar(texto):
        autoria.anotar_grupos(ahora, "KAPTUS_EGRESO", "KAPTUS_EGRESO", "cama " + a["cama"] + texto, [a["hecho"]])

    try:
        with transaction.atomic(using=ALIAS):
            c = _buscar_cama(a["cama"])
            if not config.es_verdadero(c.get("OCUPADA")) or _celda(c, "PATIENT_ID") != a["pid"]:
                return
            destino = js.recortar(_t(a["datos"].get("destino")))
            motivo_cel = _t(a["datos"].get("motivo"))
            if re.search("fallec", destino, re.IGNORECASE) or motivo_cel == "FALLECIMIENTO":
                destino = "Anatomía patológica"
            motivo = KAPTUS_DEST_MOTIVO.get(destino) or (
                "Traslado a otro establecimiento" if motivo_cel == "OTROS" else "Traslado a sala")
            firma = a["firma"] or "KAPTUS"
            rr = _camas().dar_alta_paciente({
                "idCama": a["cama"], "patientId": a["pid"], "motivoEgreso": motivo, "destinoEgreso": destino or "Sin especificar",
                "firmaKine": firma, "turno": a["turno"] or "Dia",
                "observaciones": "Alta registrada desde Kaptus (celular)"}, {"firma": firma, "email": ""}, ahora=ahora)
            bien = js.verdad(rr) and _campo(rr, "ok") is not False
            if bien:
                from rce.models import EgresoAplicado
                EgresoAplicado.objects.using(ALIAS).create(id_item=a["id"], hora_toma=a["hora"][:16],
                                                           patient_id=a["pid"], en=ahora)
            anotar(" egresada desde el celular" if bien
                   else " · no se pudo egresar: " + _cortar(_t(_campo(rr, "error")), 120))
    except Exception as e:  # noqa: BLE001 — como el try/catch de Diego
        anotar(" · error: " + type(e).__name__)


# ---------------------------------------------------------------------------
# Lecturas de la sábana
# ---------------------------------------------------------------------------

def _parse_o(texto, defecto):
    """`try { JSON.parse(s || '') || defecto } catch { defecto }`."""
    v = _parse(texto) if js.verdad(texto) else None
    return v if js.verdad(v) else defecto


def _sin_nada(x) -> str:
    """`[x].join('')` de JS: null y undefined quedan vacíos; lo demás, String(x)."""
    return "" if x is None else js.texto(x)


def _llave_de_copia(f: dict) -> str:
    """Misma cama, turno, hora, firma, estado y mismos datos y eventos: copia idéntica (toque doble a «Guardar»)."""
    return "\u0001".join(_sin_nada(f.get(c)) for c in ("ID_CAMA", "TURNO_KEY", "HORA_TOMA", "FIRMA")) + "\u0001" + \
        "\u0001".join(_celda(f, c) for c in ("ESTADO", "DATOS_JSON", "EVENTOS_JSON"))


def controles_de_filas(filas: list, con_anulados: bool = False) -> list:
    """_kaptusControlesDeFilas (0b22283 :236): lo que lee la sábana, ordenado por hora de toma. Sin lo anulado por
    Coordinación (salvo `con_anulados`, la lista de anulados del modo edición) y las copias idénticas una sola vez."""
    if not con_anulados:
        filas = [f for f in filas if _celda(f, "ESTADO") != "anulado"]
    vistos, unicas = set(), []
    for f in filas:
        k = _llave_de_copia(f)
        if k in vistos:
            continue
        vistos.add(k)
        unicas.append(f)
    out = [{
        "ID_CONTROL": js.texto(f.get("ID_CONTROL", "")), "ID_CAMA": js.texto(f.get("ID_CAMA", "")),
        "TURNO_KEY": js.texto(f.get("TURNO_KEY", "")), "HORA_TOMA": js.texto(f.get("HORA_TOMA", "")),
        "FIRMA": _celda(f, "FIRMA"), "ESTADO": _celda(f, "ESTADO"),
        "datos": _parse_o(f.get("DATOS_JSON"), {}), "eventos": _parse_o(f.get("EVENTOS_JSON"), []),
    } for f in unicas]
    return sorted(out, key=lambda c: c["HORA_TOMA"])


def eventos_de_filas(filas: list) -> list:
    """_kaptusEventosDeFilas (:615): sin anulados ni la pauta 22, con el nombre que se muestra."""
    out = []
    for f in filas:
        codigo = js.texto(f.get("CODIGO", ""))
        if _celda(f, "ESTADO") == "anulado" or _celda(f, "CODIGO") == "SUPERVISION_SUCCION":
            continue
        datos = _parse_o(f.get("DATOS_JSON"), {})
        d = _obj(datos)
        if codigo == "NOTA" and js.verdad(d.get("descripcion")):
            nombre = js.texto(d["descripcion"])
        elif codigo == "APK":
            nombre = "APK no cumple" if d.get("resultado") == "NO_CUMPLE" else "APK cumple"
        elif js.verdad(d.get("texto")):
            nombre = js.texto(d["texto"])
        else:
            nombre = KAPTUS_EVENTOS.get(codigo) or codigo
        out.append({"ID_EVENTO": js.texto(f.get("ID_EVENTO", "")), "CODIGO": codigo, "NOMBRE": nombre,
                    "HORA": js.texto(f.get("HORA", "")), "TURNO_KEY": js.texto(f.get("TURNO_KEY", "")),
                    "FIRMA": _celda(f, "FIRMA"), "datos": datos})
    return sorted(out, key=lambda e: e["HORA"])


def controles_de_episodio(patient_id) -> list:
    """kaptusControlesDeEpisodio (:220)."""
    if not js.verdad(patient_id):
        return []
    return controles_de_filas(_filas_donde("KAPTUS_CONTROLES", "PATIENT_ID", js.texto(patient_id)))


def eventos_de_episodio(patient_id) -> list:
    """kaptusEventosDeEpisodio (:607)."""
    if not js.verdad(patient_id):
        return []
    return eventos_de_filas(_filas_donde("KAPTUS_EVENTOS", "PATIENT_ID", js.texto(patient_id)))


def controles_del_turno(patient_id, turno_key) -> int:
    """kaptusControlesDelTurno (0b22283 :1208): los controles no anulados de un episodio en un turno (cada uno, una
    KTR), con las copias idénticas del toque doble contadas una vez (la misma regla que la sábana)."""
    if not js.verdad(patient_id) or not js.verdad(turno_key):
        return 0
    return len(controles_de_filas([f for f in _filas_donde("KAPTUS_CONTROLES", "PATIENT_ID", js.texto(patient_id))
                                   if js.texto(f.get("TURNO_KEY", "")) == js.texto(turno_key)]))
