"""📋 Pautas de supervisión IAAS (PCIAAS v0.6) desde el celular: porta `pau_guardar`, `pau_listar` y `pau_anular` de
svc_pautas.gs (RCE-KINE 0b22283, l. 149-287) sobre la tabla PAUTAS_APLICADAS de la base clínica (la misma que trae el
traslado; ninguna migración nueva para los datos).

Una fila = una observación (una columna de la hoja de papel), aparte de los eventos del paciente. El candado es el
PASE del login (`movil.pases`, rol SUPERV…/COORD… vigente): sin él, SESION_PAUTAS. No se guarda el RUT del paciente:
se guarda la cama y el episodio que estaba HOY en ella; la «RUT o CP» de la hoja impresa se resuelve al listar.

Diferencias deliberadas (servidor/LEEME.md):
- la cama de una pauta con paciente tiene que ser un entero de 1 a 40 (el rango del celular); Diego acepta cualquier
  `parseInt` distinto de 0, también negativos;
- pautaListar entrega la «RUT o CP» solo con KAPTUS_RUT_CELULAR encendido (decisión 5: sin la fila, apagado) y, si
  la entrega, deja su fila en el registro de accesos (diseño 6.3);
- `items` se ordena por texto (unidades UTF-16), no con `localeCompare`: para las fechas e ISO de aquí da lo mismo."""
import math
import re
from datetime import datetime, timedelta

from rce.logica import autoria, camas, config, fechas, js, repo
from rce.logica.candado import bajo_candado
from tens.formato import cortar_utf16, iso, leer_iso

from . import auditoria, dotacion, pases

HOJA = "PAUTAS_APLICADAS"
VERSION = "PCIAAS v0.6"
HORAS_ANULAR = 24
SERVICIO = "UCI Adulto"
MAX_CAMA = 40

# pau_CATALOGO (copia de src/supervision/catalogo.json): requisitos, si admite N/A y qué pide cada página.
_S, _E, _P, _F = "supervisado", "estamento", "paciente", "fecha"
CATALOGO = {
    "5": (5, True, (_S, _E, _F)), "6": (8, False, (_S, _E, _F)), "8": (4, True, (_S, _E, _F)),
    "9": (5, True, (_S, _E, _F)), "10": (8, True, (_S, _E, _F)), "11": (4, False, (_F, "producto")),
    "12": (4, False, (_S, _E, _F)), "13": (6, True, (_S, _E, _F)), "14": (6, True, (_S, _E, _F)),
    "17": (8, False, (_S, _E, _P, _F)), "18": (7, False, (_S, _E, _P, _F)), "19": (7, False, (_S, _E, _P, _F)),
    "20": (8, False, (_S, _P, _F)), "21": (2, False, (_P, _F)), "22": (2, False, (_P, _F)),
    "23": (8, True, (_S, _E, _P, _F)), "25": (7, False, (_P, _F)), "26": (7, False, (_S, _E, _P, _F)),
    "27": (8, False, (_S, _E, _P, _F)), "30": (8, False, (_S, _E, _F)), "34": (13, False, (_S, _E, _P, _F)),
}

_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")
_MES = re.compile(r"\d{4}-\d{2}")
_SALTOS = re.compile(r"[\r\n\t]+")


def _error(codigo: str) -> dict:
    return {"ok": False, "error": codigo}


def _texto(v, maximo: int) -> str:
    """String(v == null ? "" : v).replace(/[\\r\\n\\t]+/g, " ").trim().slice(0, max)."""
    return cortar_utf16(js.recortar(_SALTOS.sub(" ", "" if v is None else js.texto(v))), maximo)


def _s(v) -> str:
    """String(v || "")."""
    return js.texto(js.o(v, ""))


def cumple(respuestas: list) -> str:
    """pau_cumple: SI si todo lo que aplica es S, NO si alguno no; "" si todo es N/A."""
    aplican = [r for r in respuestas if r != "NA"]
    if not aplican:
        return ""
    return "SI" if all(r == "S" for r in aplican) else "NO"


def _fecha_texto(v) -> str:
    """pau_fechaTexto: una fecha de la planilla como «yyyy-MM-dd»."""
    if isinstance(v, datetime):
        return fechas.hoy(v)
    return cortar_utf16(_s(v), 10)


def _numero(v):
    """Number(v) para PAGINA (número o texto de la planilla); None donde JS da NaN (JSON.stringify → null)."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    t = js.recortar(js.texto(v)) if v is not None else ""
    if t == "":
        return 0
    try:
        x = float(t)
    except ValueError:
        return None
    if not math.isfinite(x):
        return None
    return int(x) if x.is_integer() else x


def _filas() -> list:
    """pau_filas: [(número de fila, celdas)] con ID_PAUTA_APL verdadero."""
    return [(n, c) for n, c in repo.leer_con_fila(HOJA) if js.verdad(c.get("ID_PAUTA_APL"))]


# ---------------------------------------------------------------------------
# pautaGuardar
# ---------------------------------------------------------------------------

def _validar(reg: dict):
    """Las validaciones de pau_guardar, en su orden. (error, None) o (None, datos)."""
    n = js.entero(reg.get("pagina"))
    pag = "NaN" if n is None else str(n)
    cat = CATALOGO.get(pag)
    if cat is None:
        return "PAUTA_DESCONOCIDA", None
    req, admite_na, campos = cat
    id_ = js.recortar(_s(reg.get("id")))
    if not _ID.fullmatch(id_):
        return "ID_INVALIDO", None
    crudas = reg.get("respuestas")
    resp = [js.texto(r) for r in crudas] if isinstance(crudas, list) else []
    if len(resp) != req:
        return "RESPUESTAS_INCOMPLETAS", None
    if any(r not in ("S", "N") and not (admite_na and r == "NA") for r in resp):
        return "RESPUESTA_INVALIDA", None
    fecha = cortar_utf16(_s(reg.get("fecha")), 10)
    if not _FECHA.fullmatch(fecha):
        return "FECHA_INVALIDA", None
    supervisado = _texto(reg.get("supervisado"), 60) if _S in campos else ""
    estamento = _texto(reg.get("estamento"), 40) if _E in campos else ""
    producto = _texto(reg.get("producto"), 60) if "producto" in campos else ""
    if _S in campos and not supervisado:
        return "FALTA_SUPERVISADO", None
    if "producto" in campos and not producto:
        return "FALTA_PRODUCTO", None
    cama = ""
    if _P in campos:
        c = js.entero(reg.get("cama"))
        if c is None or not 1 <= c <= MAX_CAMA:   # Diego: String(parseInt(cama) || "") (acepta negativos)
            return "FALTA_CAMA", None
        cama = str(c)
    return None, {"pag": pag, "id": id_, "resp": resp, "fecha": fecha, "supervisado": supervisado,
                  "estamento": estamento, "producto": producto, "cama": cama,
                  "observacion": _texto(reg.get("observacion"), 300)}


def _del_paciente(cama: str, pid: str) -> str:
    """Lo que la línea agrega a la de Diego (algunas pautas no son de un paciente)."""
    return "".join(x for x in (cama and f" · cama {cama}", pid and f" · paciente {pid}") if x)


def guardar(pase, reg, ahora: datetime) -> dict:
    s = pases.sesion_pautas(pase, ahora)
    if s is None:
        return dict(pases.SESION_PAUTAS)
    error, d = _validar(reg if isinstance(reg, dict) else {})
    if error:
        return _error(error)
    pid = ""
    if d["cama"]:
        # El episodio que está HOY en esa cama (el que se supervisó). No se guarda el RUT.
        est = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", d["cama"]) or {}
        pid = _s(est.get("PATIENT_ID"))
    # waitLock(20000) de Diego: sin candado lanza (→ ERROR_INTERNO).
    with bajo_candado("movil", 20):
        if repo.buscar_fila(HOJA, "ID_PAUTA_APL", d["id"]) is not None:
            return {"ok": True, "id": d["id"], "repetida": True}
        veredicto = cumple(d["resp"])
        repo.insertar(HOJA, {
            "ID_PAUTA_APL": d["id"], "TS_REGISTRO": iso(ahora), "FECHA": d["fecha"], "PAGINA": int(d["pag"]),
            "VERSION": VERSION, "APLICO": s["nombre"], "APLICO_CORREO": s["correo"], "SUPERVISADO": d["supervisado"],
            "ESTAMENTO": d["estamento"], "ID_CAMA": d["cama"], "PATIENT_ID": pid, "PRODUCTO": d["producto"],
            "RESPUESTAS": ",".join(d["resp"]), "CUMPLE": veredicto, "OBSERVACION": d["observacion"],
            "ESTADO": "vigente", "ANULADA_POR": "", "TS_ANULACION": "",
        })
        auditoria.registrar(ahora, s["correo"], "pauta_guardada", f"p.{d['pag']} {autoria.id_seguro(d['id'])}" + _del_paciente(d["cama"], pid))
    return {"ok": True, "id": d["id"], "cumple": veredicto}


# ---------------------------------------------------------------------------
# pautaListar
# ---------------------------------------------------------------------------

def _con_rut() -> bool:
    """KAPTUS_RUT_CELULAR (decisión 5): sin la fila en CONFIG, apagado."""
    return js.recortar(js.texto(js.o(config.valor("KAPTUS_RUT_CELULAR", "FALSE"), "FALSE"))).upper() != "FALSE"


def _documentos() -> dict:
    """«RUT o CP» por episodio: el código del hospital si existe; si no, el RUT (CAMAS_ESTADO y luego el archivo)."""
    doc = {}
    for hoja in ("CAMAS_ESTADO", "ARCHIVO_PACIENTES"):
        for f in camas.leer_todos(hoja):
            pid = _s(f.get("PATIENT_ID"))
            if not pid or doc.get(pid):
                continue
            cp, rut = js.recortar(_s(f.get("COD_HOSPITAL"))), js.recortar(_s(f.get("RUT")))
            if cp or rut:
                doc[pid] = cp or rut
    return doc


def listar(pase, mes, ahora: datetime, entregados: "list | None" = None) -> dict:
    s = pases.sesion_pautas(pase, ahora)
    if s is None:
        return dict(pases.SESION_PAUTAS)
    pedido = _s(mes)   # /^\d{4}-\d{2}$/.test(String(mes || ""))
    mes = pedido if _MES.fullmatch(pedido) else fechas.hoy(ahora)[:7]
    doc = _documentos() if _con_rut() else {}

    def paciente(pid) -> str:
        d = doc.get(_s(pid), "")
        if d and entregados is not None:
            entregados.append(_s(pid))
        return d

    items = []
    for _, f in _filas():
        fecha = _fecha_texto(f.get("FECHA"))
        if fecha[:7] != mes:
            continue
        items.append({
            "id": js.texto(f.get("ID_PAUTA_APL")), "fecha": fecha, "registrado": _s(f.get("TS_REGISTRO")),
            "pagina": _numero(f.get("PAGINA")), "version": _s(f.get("VERSION")), "aplico": _s(f.get("APLICO")),
            "supervisado": _s(f.get("SUPERVISADO")), "estamento": _s(f.get("ESTAMENTO")), "cama": _s(f.get("ID_CAMA")),
            "paciente": paciente(f.get("PATIENT_ID")), "producto": _s(f.get("PRODUCTO")),
            "respuestas": [r for r in _s(f.get("RESPUESTAS")).split(",") if r != ""], "cumple": _s(f.get("CUMPLE")),
            "observacion": _s(f.get("OBSERVACION")), "anulada": _s(f.get("ESTADO")) == "anulada", "origen": "supervision",
        })
    items += _de_kinesiologia(mes, paciente)
    items.sort(key=lambda i: (i["fecha"] + i["registrado"]).encode("utf-16-be", "surrogatepass"))
    auditoria.registrar(ahora, s["correo"], "pautas_consulta", mes)
    return {"ok": True, "mes": mes, "items": items, "servicio": SERVICIO}


def _de_kinesiologia(mes: str, paciente) -> list:
    """Piloto: la pág. 26 que kinesiología aplica desde la ficha (evento SUPERVISION_SUCCION de KAPTUS_EVENTOS)."""
    nombres = {u["correo"]: u["nombre"] for u in dotacion.leer_dotacion()}
    for k in camas.leer_todos("KINESIOLOGOS"):
        if js.verdad(k.get("FIRMA")):
            nombres[js.recortar(js.texto(k["FIRMA"])).upper()] = js.recortar(_s(k.get("NOMBRE")))
    req = CATALOGO["26"][0]
    items = []
    for f in camas.leer_donde("KAPTUS_EVENTOS", "CODIGO", "SUPERVISION_SUCCION"):
        if _s(f.get("ESTADO")) == "anulado" or _s(f.get("HORA"))[:7] != mes:
            continue
        try:
            d = js.parse(js.texto(js.o(f.get("DATOS_JSON"), "{}")))
        except (ValueError, TypeError, RecursionError):
            d = {}
        d = d if isinstance(d, dict) else {}
        resp = ["S" if r == "1" else "N" if r == "0" else "" for r in _s(d.get("resp")).split(",")]
        if len(resp) != req or "" in resp:
            continue
        firma = js.recortar(_s(f.get("FIRMA")))
        hora = js.texto(f.get("HORA"))
        items.append({
            "id": "k-" + js.texto(f.get("ID_EVENTO")), "fecha": hora[:10], "registrado": _s(f.get("HORA")),
            "pagina": 26, "version": VERSION,
            "aplico": js.o(nombres.get(firma.upper()), nombres.get(firma.lower()), firma),
            "supervisado": _s(d.get("supervisado")), "estamento": "Kinesiología", "cama": _s(f.get("ID_CAMA")),
            "paciente": paciente(f.get("PATIENT_ID")), "producto": "", "respuestas": resp, "cumple": cumple(resp),
            "observacion": "", "anulada": False, "origen": "kinesiologia",
        })
    return items


# ---------------------------------------------------------------------------
# pautaAnular
# ---------------------------------------------------------------------------

def anular(pase, id_, ahora: datetime) -> dict:
    s = pases.sesion_pautas(pase, ahora)
    if s is None:
        return dict(pases.SESION_PAUTAS)
    if id_ is None:
        return _error("NO_EXISTE")
    buscado = js.texto(id_)   # String(id)
    with bajo_candado("movil", 20):
        fila = next(((n, f) for n, f in _filas() if js.texto(f.get("ID_PAUTA_APL")) == buscado), None)
        if fila is None:
            return _error("NO_EXISTE")
        n, f = fila
        if js.texto(f.get("ESTADO")) == "anulada":
            return {"ok": True, "id": buscado}
        es_coord = s["rol"].startswith("COORD")
        propia = js.texto(f.get("APLICO_CORREO")) == s["correo"]
        registrada = leer_iso(js.texto(f.get("TS_REGISTRO")))   # Date.parse; sin zona o ilegible → NaN (no reciente)
        reciente = registrada is not None and ahora.astimezone(registrada.tzinfo) - registrada < timedelta(
            hours=HORAS_ANULAR)
        if not es_coord and not (propia and reciente):
            return _error("NO_PUEDE_ANULAR")
        repo.escribir_fila(HOJA, n, {**f, "ESTADO": "anulada", "ANULADA_POR": s["correo"], "TS_ANULACION": iso(ahora)})
        auditoria.registrar(ahora, s["correo"], "pauta_anulada",
                            autoria.id_seguro(buscado) + _del_paciente(_s(f.get("ID_CAMA")), _s(f.get("PATIENT_ID"))))
    return {"ok": True, "id": buscado}
