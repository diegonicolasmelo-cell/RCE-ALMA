"""Gases del laboratorio (familia 2j): porte de `v2/svc_gsa.gs` (commit de Diego 499358a).

Qué se porta 1:1: la parte determinista de la importación —leer los valores del TEXTO de un informe (`gsaParsear`,
`_gsaNumeroTras`, `_gsaDesdoblar`), emparejar por RUT con el episodio (`_gsaEpisodioPorRut`), calcular el turno
(`turnoLogicoServidor`) y no cargar dos veces la misma petición— y la bandeja (`gsaPendientes`, `gsaAsignar`,
`gsaDescartar`), el pegado desde la tarjeta (`gsaPegarCama`) y la lectura del día (`gsaDelDia`).

Qué NO se porta: Drive. Hoy Apps Script lee los PDF de una carpeta, los convierte a texto con la API de Drive y los
mueve a «copiados» o «sin emparejar». Con la mudanza (diseño 6.6 y 6.8) los PDF siguen llegando a Drive y un Apps
Script chico de la cuenta de Diego hace solo esa parte: saca el texto y lo manda a `POST /rce/gases` con la llave
del importador de gases (que solo puede escribir gases). Django responde, archivo por archivo, a qué carpeta
moverlo (`archivos[].destino`). El texto del informe (que trae nombre y RUT) no se guarda: se lee y se olvida.

🔒 El RUT del informe se compara contra el RUT del episodio sin guardarlo ni escribirlo en ningún lado: primero por
la huella con llave (`x_huella_rut`, la columna que la etapa 2 deja junto al RUT cifrado), y entre esos pocos, con
el RUT descifrado y la misma normalización de Diego (`_rutNormal`). La fila de GSA_IMPORTADAS guarda PATIENT_ID.

Convenciones del porte: las de `camas.py` (celdas de la planilla, `ok`/`err`, `con_candado` que deshace todo si algo
falla, mensajes de excepción con solo el tipo)."""
import math
import re
from datetime import date

from django.db.models import Q

from rce import identidad
from tens.formato import cortar_utf16

from . import config, fechas, ids, js, repo
from .camas import (INTERNO, VALIDACION, buscar_completa, completa, con_candado, err, leer_donde, ok, rut_normal,
                    rut_valido, s)
from .evolucion_comun import exigir
from .evoluciones_lectura import a_numero_js
from .notificaciones import notif_registrar

HOJA = "GSA_IMPORTADAS"
SUB_COPIADOS = "copiados"
SUB_SIN = "sin emparejar"
MAX_POR_CORRIDA = 40

# Los espacios de `\s` de JavaScript (Python suma \x1c-\x1f y no cuenta ﻿): así cada regla lee igual que en JS.
_S = "[\t\n\v\f\r    -     　﻿]"
# Los mismos sin el salto de línea, para lo que va pegado a un `^` (revisión de seguridad del PR #59): `^\s*X` con
# re.M probaba, desde cada inicio de renglón, todos los saltos que siguen (tiempo cuadrático: 50.000 saltos = 48 s y
# bajo el candado). `^[blancos sin salto]*X` encuentra exactamente lo mismo: si entre un inicio de renglón y X hay
# saltos, X también es alcanzable desde el inicio del ÚLTIMO de esos renglones, y la coincidencia termina igual.
_SL = _S.replace("\n", "")
_SIN_PALABRA = "(?![A-Za-z0-9_])"   # `\b` de JS después de una letra o dígito (JS sin bandera u: solo ASCII)

# Qué se lee de cada informe: [columna, expresión que ubica la línea] (las mismas de `_GSA_CAMPOS`).
_CAMPOS = (
    ("PH", re.compile(rf"^{_SL}*pH{_S}", re.M)),        # sensible a mayúsculas: «PH Y GASES» es el título
    ("PACO2", re.compile(rf"Presi[oó]n{_S}+CO2", re.M | re.I)),
    ("PAO2", re.compile(rf"Presi[oó]n{_S}+O2", re.M | re.I)),
    ("EB", re.compile(r"Exceso de Base", re.M | re.I)),
    ("HCO3", re.compile(r"Bicarbonato", re.M | re.I)),
    ("FIO2", re.compile(rf"^{_SL}*FIO2{_SIN_PALABRA}", re.M | re.I)),
    ("PAFI", re.compile(rf"PO2{_S}*/{_S}*FIO2", re.M | re.I)),
    ("SATO2", re.compile(r"Saturaci[oó]n de O2", re.M | re.I)),
    ("LACTATO", re.compile(rf"^{_SL}*Lactato{_SIN_PALABRA}", re.M | re.I)),
    ("HB", re.compile(rf"^{_SL}*Hemoglobina{_SIN_PALABRA}", re.M | re.I)),
    ("HTO", re.compile(rf"^{_SL}*Hematocrito{_SIN_PALABRA}", re.M | re.I)),
    ("PLAQUETAS", re.compile(rf"Rcto\.?{_S}*Plaquetas", re.M | re.I)),
    ("INR", re.compile(rf"^{_SL}*INR{_SIN_PALABRA}", re.M)),
    ("K", re.compile(rf"^{_SL}*K\+", re.M)),
    ("NA", re.compile(rf"^{_SL}*Na\+", re.M)),
    ("GLICEMIA", re.compile(rf"^{_SL}*Glucosa{_SIN_PALABRA}", re.M | re.I)),
    ("PCR", re.compile(r"Prote[ií]na C Reactiva", re.M | re.I)),
)
_VALORES = ("PH", "PACO2", "PAO2", "HCO3", "EB", "SATO2", "FIO2", "PAFI", "LACTATO", "HB", "HTO", "PLAQUETAS", "INR",
            "K", "NA", "GLICEMIA", "PCR")
VALORES_PEGAR = _VALORES + ("LEUCOCITOS",)

# `\s*(?::\s*)?` es el `\s*:?\s*` de Diego (mismo lenguaje, misma coincidencia) sin dos `\s*` seguidos que se
# reparten el mismo blanco de n² maneras cuando no hay dos puntos (revisión de seguridad del PR #59).
_RUT = re.compile(rf"RUT{_S}*(?::{_S}*)?([0-9][0-9.]{{4,}}{_S}?-?{_S}?[0-9kK]){_SIN_PALABRA}")
_PETICION = re.compile(rf"Petici[oó]n{_S}*(?::{_S}*)?([0-9]{{4,}})", re.I)
_HORA_INICIO = re.compile(rf"{_S}*([0-9]{{1,2}}):([0-9]{{2}})")
_VENOSOS = re.compile(r"Gases Venosos", re.I)
_ARTERIALES = re.compile(r"Gases Arteriales", re.I)
_ES_NUM = re.compile(r"-?[0-9]+([.,][0-9]+)?")
_NUM = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_ASTERISCOS = re.compile(r"\*+")
_UNIDAD = re.compile(r"[A-Za-zµ%/]")
_PARTIR = re.compile(f"{_S}+")
_FECHA_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_HORA_HHMM = re.compile(r"[0-9]{2}:[0-9]{2}")
_CAMA_DEL_NOMBRE = re.compile(r"gsa[^0-9]{0,2}([0-9]{1,2})", re.I)
_PDF_AL_FINAL = re.compile(r"\.pdf\Z", re.I)


# ---------------------------------------------------------------------------
# Del texto a los valores (gsaParsear)
# ---------------------------------------------------------------------------

def _u16(t: str) -> bytes:
    return t.encode("utf-16-le", "surrogatepass")


def _de_u16(b: bytes) -> str:
    return b.decode("utf-16-le", "surrogatepass")


def _ventana(texto: str, desde: int, largo: int) -> str:
    """`texto.slice(desde, desde + largo)` de JS, con `desde` en puntos de código (de una coincidencia de `re`) y
    `largo` en unidades UTF-16, como cuenta JS."""
    inicio = len(_u16(texto[:desde])) // 2
    return _de_u16(_u16(texto)[inicio * 2:(inicio + largo) * 2])


def desdoblar(tok, critico: bool) -> str:
    """_gsaDesdoblar: «9.99.9» → «9.9». El texto del PDF repite lo que va en negrita (los valores críticos, «**»).
    Un número que ya es válido no se toca («55» plaquetas son 55), salvo que venga marcado crítico."""
    t = s(tok)
    if _ES_NUM.fullmatch(t) and not critico:
        return t
    u = _u16(t)
    n = len(u) // 2
    if n >= 2 and n % 2 == 0 and u[:n] == u[n:]:
        return _de_u16(u[:n])
    return t


def numero_tras(texto: str, patron: "re.Pattern"):
    """_gsaNumeroTras: el primer número de la ventana de 160 caracteres que sigue a la etiqueta (saltos de línea
    incluidos); None si antes del número aparece una palabra (la unidad, la etiqueta siguiente)."""
    m = patron.search(texto)
    if not m:
        return None
    resto = _ventana(texto, m.end(), 160)
    crudos = [t for t in _PARTIR.split(resto) if t and t != ":" and t != "-"]
    critico = False
    for crudo in crudos:
        if _ASTERISCOS.fullmatch(crudo):
            critico = len(crudo) >= 2
            continue
        t = desdoblar(crudo, critico)
        x = t.replace(",", ".", 1)
        if _NUM.fullmatch(x):
            return float(x)
        if _UNIDAD.search(t):
            return None
    return None


def _fecha_hora(texto: str, etiqueta: str):
    m = re.search(etiqueta + rf"{_S}*(?::{_S}*)?([0-9]{{2}})/([0-9]{{2}})/([0-9]{{4}})", texto, re.I)
    if not m:
        return None
    h = _HORA_INICIO.match(_ventana(texto, m.end(), 60))
    return {"fecha": f"{m[3]}-{m[2]}-{m[1]}", "hora": (("0" + h[1])[-2:] + ":" + h[2]) if h else ""}


def _redondear(x: float) -> int:
    """Math.round de JS (.5 sube)."""
    return math.floor(x + 0.5)


def parsear(texto) -> dict:
    """gsaParsear: del texto del informe a {rut, peticion, fecha, hora, horaOrigen, valores, venoso}. Busca en el texto
    entero (etiqueta y valor pueden quedar en renglones distintos) y toma la PRIMERA aparición de cada dato."""
    out = {"rut": "", "peticion": "", "fecha": "", "hora": "", "horaOrigen": "", "valores": {}, "venoso": False}
    t = s(texto).replace("\r", "")
    m = _RUT.search(t)
    if m:
        out["rut"] = re.sub(_S, "", m[1])
    m = _PETICION.search(t)
    if m:
        out["peticion"] = m[1]
    ing, inf = _fecha_hora(t, "Fecha de Ingreso"), _fecha_hora(t, "Fecha de Informe")
    if ing:
        out["fecha"], out["hora"] = ing["fecha"], ing["hora"]
        out["horaOrigen"] = "ingreso" if ing["hora"] else ""
    if not out["hora"] and inf and inf["hora"] and (not out["fecha"] or out["fecha"] == inf["fecha"]):
        out["fecha"] = out["fecha"] or inf["fecha"]
        out["hora"], out["horaOrigen"] = inf["hora"], "informe"
    valores = out["valores"]
    for columna, patron in _CAMPOS:
        n = numero_tras(t, patron)
        if n is not None:
            valores[columna] = n
    out["venoso"] = bool(_VENOSOS.search(t)) and not _ARTERIALES.search(t)
    # PaFi: si el informe no la trae, se deriva (PaO₂ / FiO₂ en fracción); si viene en mmHg/% (2.34), se lleva a 234.
    if "PAFI" not in valores and "PAO2" in valores and valores.get("FIO2", 0) > 0:
        valores["PAFI"] = _redondear(valores["PAO2"] / (valores["FIO2"] / 100))
    elif "PAFI" in valores and valores["PAFI"] < 10:
        valores["PAFI"] = _redondear(valores["PAFI"] * 100)
    return out


def cama_del_nombre(nombre) -> str:
    """_gsaCamaDelNombre: «gsa7.pdf» → '7' (solo una sugerencia: nunca se asigna sola)."""
    m = _CAMA_DEL_NOMBRE.search(_PDF_AL_FINAL.sub("", s(nombre)))
    return str(int(m[1])) if m else ""


# ---------------------------------------------------------------------------
# Emparejar por RUT (_gsaEpisodioPorRut)
# ---------------------------------------------------------------------------

def _iso10(x) -> str:
    """`String(x || '').slice(0, 10)` (una fecha de la base sale ISO, como la entrega la planilla)."""
    if isinstance(x, date):
        return x.isoformat()[:10]
    return s(x)[:10]


def episodio_por_rut(rut, fecha_iso) -> "dict | None":
    """El episodio de un RUT en la fecha de la toma: la cama ocupada primero; si no, el egresado cuya estadía contiene
    la fecha. Sin certeza (dos camas con el mismo RUT, dos egresos) → None.

    Solo se descifran las filas cuya huella del RUT calza (`x_huella_rut`); la huella quita los ceros de la izquierda
    y `_rutNormal` no, así que entre esas se compara además con la normalización de Diego, igual que él."""
    r = rut_normal(rut)
    if not r:
        return None
    filtro = Q(x_huella_rut=identidad.huella_rut(rut))
    camas = [c for _, c in repo.leer_columnas("CAMAS_ESTADO", ("ID_CAMA", "OCUPADA", "PATIENT_ID", "RUT"),
                                              filtro=filtro)
             if config.es_verdadero(c.get("OCUPADA")) and rut_normal(c.get("RUT")) == r]
    if len(camas) == 1 and js.verdad(camas[0].get("PATIENT_ID")):
        return {"pid": s(camas[0]["PATIENT_ID"]), "idCama": s(camas[0].get("ID_CAMA")), "tipo": "activo"}
    if len(camas) > 1:
        return None   # dos camas con el mismo RUT: nadie decide por el colega
    f = _iso10(fecha_iso)
    egresos = []
    for _, a in repo.leer_columnas("ARCHIVO_PACIENTES", ("PATIENT_ID", "CAMA_ORIGEN", "FECHA_INGRESO",
                                                         "FECHA_EGRESO", "RUT"), filtro=filtro):
        if rut_normal(a.get("RUT")) != r or not js.verdad(a.get("PATIENT_ID")):
            continue
        fi, fe = _iso10(a.get("FECHA_INGRESO")), _iso10(a.get("FECHA_EGRESO"))
        if f and fi and fe and fi <= f <= fe:
            egresos.append(a)
    if len(egresos) == 1:
        return {"pid": s(egresos[0]["PATIENT_ID"]), "idCama": s(egresos[0].get("CAMA_ORIGEN")), "tipo": "egresado"}
    return None


# ---------------------------------------------------------------------------
# La importación (gsaImportarPendientes, sin Drive)
# ---------------------------------------------------------------------------

def _num_cama(c: str) -> float:
    x = a_numero_js(c)
    return x if x == x else math.inf


def importar(informes: list, ahora) -> dict:
    """gsaImportarPendientes sobre los informes que manda el importador (`[{archivo, archivoId, texto | error}]`, los
    de la carpeta de entrada primero y después los de «sin emparejar», como la cola de Diego; a lo más 40).

    Cada archivo vuelve con su `destino` (la carpeta a la que el importador debe moverlo; '' = dejarlo donde está):
    lo que Diego hacía con `moveTo`. Si es un reintento lo decide la base, no la carpeta: un archivo con una fila
    «sin_emparejar» es un reintento; uno cuyas filas ya no están sin emparejar (alguien lo asignó o lo descartó en la
    bandeja, o el importador no alcanzó a moverlo la vez anterior) va a «copiados» sin escribir nada."""
    # El texto se lee ANTES de tomar el candado (revisión de seguridad del PR #59): leer es puro (no toca la base) y
    # así un informe lento no deja esperando a las demás escrituras del RCE.
    lotes = informes[:MAX_POR_CORRIDA]
    leidos = [None if js.verdad(item.get("error")) or not isinstance(item.get("texto"), str) else parsear(item["texto"])
              for item in lotes]

    def hacer():
        ya_pet = {s(g.get("PETICION")) for _, g in repo.leer_columnas(HOJA, ("PETICION", "ESTADO"))
                  if js.verdad(g.get("PETICION")) and s(g.get("ESTADO")) == "ok"}
        res = {"importados": [], "sinEmparejar": [], "repetidos": 0, "errores": [], "reintentados": 0}
        archivos = []
        for item, leido in zip(lotes, leidos):
            nombre, id_arch = s(item.get("archivo")), s(item.get("archivoId"))
            if js.verdad(item.get("error")) or not isinstance(item.get("texto"), str):
                res["errores"].append(nombre + ": " + s(js.o(item.get("error"), "sin texto")))
                archivos.append({"archivoId": id_arch, "destino": ""})
                continue
            estados = [s(g.get("ESTADO")) for g in leer_donde(HOJA, "ARCHIVO_ID", id_arch)] if id_arch else []
            reintento = "sin_emparejar" in estados
            if estados and not reintento:
                res["repetidos"] += 1
                archivos.append({"archivoId": id_arch, "destino": SUB_COPIADOS})
                continue
            p = leido
            if p["peticion"] and p["peticion"] in ya_pet:
                res["repetidos"] += 1
                archivos.append({"archivoId": id_arch, "destino": SUB_COPIADOS})
                continue
            motivo = ("sin RUT legible" if not p["rut"] else "RUT no valida (dígito verificador)"
                      if not rut_valido(p["rut"]) else "sin fecha de toma" if not p["fecha"]
                      else "sin hora de toma" if not p["hora"] else "")
            ep = None if motivo else episodio_por_rut(p["rut"], p["fecha"])
            motivo_final = motivo or ("" if ep else "RUT válido, pero ninguna cama ocupada ni egreso lo tiene "
                                                    "registrado en esa fecha (revisar el RUT en la ficha de la cama)")
            v = p["valores"]
            base = {"ID_GSA": ids.nuevo_uid("gsa", ahora), "FECHA": p["fecha"], "HORA": p["hora"],
                    **{k: v.get(k, "") for k in _VALORES},
                    "ARCHIVO": nombre, "ARCHIVO_ID": id_arch, "PETICION": p["peticion"],
                    "TS_IMPORT": fechas.ahora_ts(ahora)}
            if not ep:
                # 🔴 Regla dura: sin certeza no se escribe en nadie. Ni el RUT se guarda.
                archivos.append({"archivoId": id_arch, "destino": SUB_SIN})
                if reintento:
                    continue   # ya tiene su fila y su bandeja: nada nuevo que anotar
                repo.insertar(HOJA, {**base, "PATIENT_ID": "", "ID_CAMA": "", "TURNO_KEY": "",
                                     "ESTADO": "sin_emparejar", "DETALLE": motivo_final})
                res["sinEmparejar"].append(nombre + " — " + motivo_final)
                continue
            tl = fechas.turno_logico(p["fecha"], p["hora"])
            detalle = " · ".join(x for x in ("venoso" if p["venoso"] else "",
                                              "episodio egresado" if ep["tipo"] == "egresado" else "",
                                              "hora tomada del informe" if p["horaOrigen"] == "informe" else "",
                                              "reintento" if reintento else "") if x)
            repo.insertar(HOJA, {**base, "PATIENT_ID": ep["pid"], "ID_CAMA": ep["idCama"],
                                 "TURNO_KEY": tl["TURNO_KEY"], "ESTADO": "ok", "DETALLE": detalle})
            if p["peticion"]:
                ya_pet.add(p["peticion"])
            if reintento:
                # La fila vieja «sin_emparejar» del MISMO archivo queda marcada, no borrada.
                for fila, g in repo.leer_columnas(HOJA, ("ARCHIVO_ID", "ESTADO")):
                    if s(g.get("ARCHIVO_ID")) == id_arch and s(g.get("ESTADO")) == "sin_emparejar":
                        celdas = repo.leer_fila(HOJA, fila)
                        repo.escribir_fila(HOJA, fila, {**celdas, "ESTADO": "reintentado",
                                                        "DETALLE": "emparejado en un reintento posterior"})
                res["reintentados"] += 1
            archivos.append({"archivoId": id_arch, "destino": SUB_COPIADOS})
            res["importados"].append({"cama": ep["idCama"], "hora": p["hora"], "fecha": p["fecha"]})
        if res["importados"] or res["sinEmparejar"] or res["errores"]:
            camas = sorted((x["cama"] for x in res["importados"] if x["cama"]), key=_num_cama)
            titulo = ("🧪 Gases importados: " + str(len(res["importados"]))
                      + (" · sin emparejar: " + str(len(res["sinEmparejar"])) if res["sinEmparejar"] else "")
                      + (" · con error: " + str(len(res["errores"])) if res["errores"] else ""))
            detalle = (("camas " + ", ".join(camas)) if camas else "") + (
                " · revisar la carpeta «sin emparejar»" if res["sinEmparejar"] else "")
            notif_registrar({"tipo": "gsa", "titulo": titulo, "detalle": detalle,
                             "origenId": "gsa:" + fechas.ahora_ts(ahora)}, ahora)
        return ok({**res, "accion": "gsa_importar", "entidad": HOJA, "archivos": archivos})
    return con_candado("gsaImportarPendientes", hacer)


# ---------------------------------------------------------------------------
# Lecturas
# ---------------------------------------------------------------------------

def del_dia(fecha, pids, *, ahora, entregados: "list | None" = None) -> dict:
    """gsaDelDia: los gases «ok» de una FECHA de reloj, por PATIENT_ID (para la hoja impresa). `pids` vacío = todos.
    `entregados` recibe cada PATIENT_ID devuelto (la respuesta es historia clínica: registro de accesos)."""
    try:
        f = s(js.o(fecha, fechas.hoy(ahora)))[:10]
        quiero = {s(p) for p in (pids or []) if js.verdad(p)}
        out: dict = {}
        filas = [fila for fila, celda in repo.columna(HOJA, "FECHA") if s(celda)[:10] == f]
        for g in (completa(HOJA, c) for _, c in sorted(repo.leer_filas(HOJA, filas).items())):
            pid = s(g.get("PATIENT_ID"))
            if not pid or s(g.get("ESTADO")) != "ok":
                continue
            if quiero and pid not in quiero:
                continue
            out.setdefault(pid, []).append(g)
        for lista in out.values():
            lista.sort(key=lambda g: js.texto(g.get("HORA")))
        if entregados is not None:
            entregados.extend(out)
        return ok(out)
    except Exception as e:  # noqa: BLE001 — como Diego: la lectura responde err(), no lanza
        return err(f"gsaDelDia: {type(e).__name__}", INTERNO)


def pendientes() -> dict:
    """gsaPendientes: lo que quedó sin emparejar, con los valores (para reconocer el examen), el nombre del archivo y
    la cama que sugiere ese nombre SI esa cama está ocupada. `vacio`: el PDF no se pudo leer (hay que reimportarlo)."""
    try:
        ocupadas = {}
        for _, c in repo.leer_columnas("CAMAS_ESTADO", ("ID_CAMA", "OCUPADA", "PATIENT_ID")):
            if config.es_verdadero(c.get("OCUPADA")) and js.verdad(c.get("PATIENT_ID")):
                ocupadas[js.texto(c.get("ID_CAMA", ""))] = s(c["PATIENT_ID"])
        filas = [fila for fila, celda in repo.columna(HOJA, "ESTADO") if js.texto(celda) == "sin_emparejar"]
        out = []
        for g in (completa(HOJA, c) for _, c in sorted(repo.leer_filas(HOJA, filas).items())):
            sug = cama_del_nombre(g.get("ARCHIVO"))
            vals = {k: g[k] for k in _VALORES if g.get(k) not in ("", None)}
            out.append({"ID_GSA": js.texto(g.get("ID_GSA")), "FECHA": s(g.get("FECHA")), "HORA": s(g.get("HORA")),
                        "ARCHIVO": s(g.get("ARCHIVO")), "PETICION": s(g.get("PETICION")),
                        "DETALLE": s(g.get("DETALLE")), "TS_IMPORT": s(g.get("TS_IMPORT")), "valores": vals,
                        "vacio": not vals, "camaSugerida": sug if (sug and sug in ocupadas) else ""})
        out.sort(key=lambda x: _u16(x["TS_IMPORT"]), reverse=True)
        return ok({"pendientes": out})
    except Exception as e:  # noqa: BLE001
        return err(f"gsaPendientes: {type(e).__name__}", INTERNO)


# ---------------------------------------------------------------------------
# Escrituras de la pantalla (bajo el candado; el paciente sale de la cama leída adentro)
# ---------------------------------------------------------------------------

def _fecha_real(f: str) -> bool:
    try:
        date.fromisoformat(f)
        return True
    except ValueError:
        return False


def _cama_con_paciente(id_cama: str, datos: dict) -> "tuple[dict | None, dict | None]":
    """(cama, None) si la cama existe y tiene un paciente hospitalizado; (None, rechazo) si no. Si la pantalla manda
    `patientId` y no es el de la cama (alguien la cambió mientras tanto), también es rechazo: el gas iría a otro."""
    cama = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama) if id_cama else None
    if not cama or not config.es_verdadero(cama.get("OCUPADA")) or not js.verdad(cama.get("PATIENT_ID")):
        return None, err("La cama " + (id_cama or "—") + " no tiene un paciente hospitalizado.", VALIDACION)
    pedido = datos.get("patientId")
    if js.verdad(pedido) and s(pedido) != s(cama["PATIENT_ID"]):
        return None, err("La cama " + id_cama + " cambió de paciente: recarga la pantalla antes de guardar el gas.",
                         VALIDACION)
    return cama, None


def asignar(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """gsaAsignar: una persona dice de qué cama es este gas ({idGsa, idCama, fecha?, hora?}). La fecha y la hora solo
    hacen falta si el informe no las traía; con ellas se calcula el turno con la MISMA regla del importador."""
    datos, ctx = datos or {}, ctx or {}

    def hacer():
        id_gsa = s(datos.get("idGsa"))
        if not id_gsa:
            return err("Falta el gas que se quiere asignar.", VALIDACION)
        filas = leer_donde(HOJA, "ID_GSA", id_gsa)
        if not filas:
            return err("Ese gas ya no está en la bandeja.", VALIDACION)
        fila = filas[0]
        if s(fila.get("ESTADO")) != "sin_emparejar":
            return err("Ese gas ya no está sin emparejar (quedó «" + js.texto(fila.get("ESTADO")) + "»).", VALIDACION)
        id_cama = s(datos.get("idCama"))
        cama, rechazo = _cama_con_paciente(id_cama, datos)
        if rechazo:
            return rechazo
        fecha = s(js.o(datos.get("fecha"), fila.get("FECHA"), ""))[:10]
        if not _FECHA_ISO.fullmatch(fecha):
            return err("Falta la fecha de la toma (el informe no la traía).", VALIDACION)
        if not _fecha_real(fecha):
            return err("La fecha de la toma no es una fecha válida.", VALIDACION)
        hora = s(js.o(datos.get("hora"), fila.get("HORA"), ""))[:5]
        if not _HORA_HHMM.fullmatch(hora):
            return err("Falta la hora de la toma (el informe no la traía).", VALIDACION)
        if not fechas.hora_valida(hora):
            return err("La hora de la toma no es una hora válida.", VALIDACION)
        peticion = s(fila.get("PETICION"))
        if peticion:   # la misma petición no puede quedar cargada dos veces
            for _, g in repo.leer_columnas(HOJA, ("ID_GSA", "PETICION", "ESTADO")):
                if js.texto(g.get("PETICION", "")) == peticion and s(g.get("ESTADO")) == "ok" \
                        and js.texto(g.get("ID_GSA", "")) != id_gsa:
                    return err("Ese examen (petición " + peticion + ") ya está cargado en un paciente.", VALIDACION)
        tl = fechas.turno_logico(fecha, hora)
        quien = ctx.get("firma") or "la unidad"
        pid = s(cama["PATIENT_ID"])
        exigir(repo.actualizar(HOJA, "ID_GSA", id_gsa, {
            "PATIENT_ID": pid, "ID_CAMA": id_cama, "FECHA": fecha, "HORA": hora, "TURNO_KEY": tl["TURNO_KEY"],
            "ESTADO": "ok", "DETALLE": "asignado a mano por " + quien}), "GSA_IMPORTADAS")
        return ok({"idGsa": id_gsa, "idCama": id_cama, "patientId": pid, "fecha": fecha, "hora": hora,
                   "turnoKey": tl["TURNO_KEY"], "accion": "gsa_asignar", "entidad": HOJA})
    return con_candado("gsaAsignar", hacer)


def descartar(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """gsaDescartar: el informe no es de la unidad (o es un duplicado en papel). No se borra: queda «descartado» con
    quién y por qué."""
    datos, ctx = datos or {}, ctx or {}

    def hacer():
        id_gsa = s(datos.get("idGsa"))
        filas = leer_donde(HOJA, "ID_GSA", id_gsa) if id_gsa else []
        if not filas:
            return err("Ese gas ya no está en la bandeja.", VALIDACION)
        if s(filas[0].get("ESTADO")) != "sin_emparejar":
            return err("Ese gas ya no está sin emparejar.", VALIDACION)
        quien = ctx.get("firma") or "la unidad"
        motivo = cortar_utf16(s(datos.get("motivo")), 120)
        exigir(repo.actualizar(HOJA, "ID_GSA", id_gsa, {
            "ESTADO": "descartado", "DETALLE": "descartado por " + quien + ((": " + motivo) if motivo else "")}),
            "GSA_IMPORTADAS")
        return ok({"idGsa": id_gsa, "accion": "gsa_descartar", "entidad": HOJA})
    return con_candado("gsaDescartar", hacer)


def _valores_pegados(v) -> "tuple[dict | None, dict | None]":
    """Los números del informe pegado (`Number(v[k])` finito), en el orden de Diego. Solo número o texto: un
    booleano, una lista o un objeto es rechazo (en Diego `Number(true)` es 1 y `Number([7])` es 7)."""
    if not isinstance(v, dict):
        return {}, None
    fila = {}
    for k in VALORES_PEGAR:
        x = v.get(k)
        if x is None or x == "":
            continue
        if isinstance(x, bool) or not isinstance(x, (int, float, str)):
            return None, err(f"El valor {k} del informe no es un número.", VALIDACION)
        n = a_numero_js(x)
        if math.isfinite(n):
            fila[k] = n
    return fila, None


def pegar(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """gsaPegarCama: el informe pegado en la tarjeta de la cama (el texto se lee en el navegador; aquí llegan solo
    los números). Va a GSA_IMPORTADAS como un gas emparejado. El MISMO informe pegado de nuevo no crea otra fila."""
    datos, ctx = datos or {}, ctx or {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        cama, rechazo = _cama_con_paciente(id_cama, datos)
        if rechazo:
            return rechazo
        f_pedida, h_pedida = s(datos.get("fecha")), s(datos.get("hora"))
        fecha = f_pedida if _FECHA_ISO.fullmatch(f_pedida) else fechas.hoy(ahora)
        if not _fecha_real(fecha):
            return err("La fecha del informe no es una fecha válida.", VALIDACION)
        hora = h_pedida if _HORA_HHMM.fullmatch(h_pedida) else fechas.hora(ahora)
        if not fechas.hora_valida(hora):
            return err("La hora del informe no es una hora válida.", VALIDACION)
        fila, rechazo = _valores_pegados(datos.get("valores"))
        if rechazo:
            return rechazo
        n = len(fila)
        if not n:
            return err("No llegó ningún valor del informe.", VALIDACION)
        pid = s(cama["PATIENT_ID"])
        for g in leer_donde(HOJA, "PATIENT_ID", pid):
            if (s(g.get("FECHA"))[:10] == fecha and s(g.get("HORA"))[:5] == hora and s(g.get("ESTADO")) == "ok"
                    and all(a_numero_js(g.get(k)) == x for k, x in fila.items())):
                return ok({"entidad": HOJA, "accion": "laboratorio ya guardado cama " + id_cama,
                           "id": js.texto(g.get("ID_GSA")), "n": n, "repetido": True})
        tl = fechas.turno_logico(fecha, hora)
        quien = ctx.get("firma") or "la unidad"
        id_gsa = "pegado-" + ids.nuevo_uuid()
        repo.insertar(HOJA, {"ID_GSA": id_gsa, "PATIENT_ID": pid, "ID_CAMA": id_cama, "FECHA": fecha, "HORA": hora,
                             "TURNO_KEY": tl["TURNO_KEY"], "ARCHIVO": "pegado en el RCE", "ARCHIVO_ID": "",
                             "PETICION": "", "TS_IMPORT": fechas.ahora_ts(ahora), "ESTADO": "ok",
                             "DETALLE": "pegado desde la tarjeta por " + quien, **fila})
        return ok({"entidad": HOJA, "accion": "laboratorio pegado cama " + id_cama, "id": id_gsa, "n": n,
                   "turnoKey": tl["TURNO_KEY"]})
    return con_candado("gsaPegarCama", hacer)
