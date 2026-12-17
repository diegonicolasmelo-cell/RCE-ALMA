"""Escalas del episodio de la familia 2e: porte de `evalRegistrar`, `_evalRegistrarInterno`, `_evalNombre`,
`_evalEspejoCama`, `_evalUltima`, `evalDelEpisodio`, `obtenerEvaluaciones` y `episodioEscala`
(v2/svc_evaluaciones.gs, commit de Diego 499358a).

Dos cosas distintas, como Diego: MRC, FSS, CPAx, Pimáx… se repiten (hoja EVALUACIONES, una fila por medición; corregir
agrega y anula, nunca borra) y ECF, Barthel y Charlson son dato único del episodio (CAMAS_ESTADO, se corrige encima).
Las escrituras van bajo `con_candado` (conLock de Diego). `eval_registrar_interno` queda expuesta sin candado para el
guardado de la evolución (Diego la llama desde `guardarEvolucion`, que ya tiene el candado).

Además de Diego (revisión de seguridad del PR #52; diferencias deliberadas en servidor/LEEME.md, 2e):
- EVAL_REGISTRAR: el paciente sale de la cama (ocupada), nunca del cliente; un `patientId` que no es el de la cama
  (pestaña vieja tras un alta y un ingreso) es un rechazo sin escribir nada. La pantalla no tiene un flujo para medir a
  un paciente que no está en esa cama (`medirDesdeTarjeta` solo manda idCama).
- La firma es la de la sesión; si el cliente manda otra, rechazo (EVAL_REGISTRAR y EPISODIO_ESCALA).
- `anulaId` solo anula una medición vigente del mismo paciente y la misma escala; si no, rechazo.
- `fecha`: AAAA-MM-DD que exista y no más de un día en el futuro (`timeline.fecha_invalida`).
- Un `repo.actualizar` que no encuentra su fila (espejo en la cama, anulación, escala del episodio) lanza y deshace."""
import math
import re

from tens.formato import largo_utf16

from . import camas, config, fechas, ids, js, rango, repo
from .camas import VALIDACION, con_candado, err, ok, s
from .evoluciones_lectura import _filas_donde
from .timeline import exigir_escrito, fecha_invalida, paciente_de_la_cama


EVAL_SERIE = {
    "MRC": {"ult": "ULT_MRC", "fecha": "ULT_MRC_FECHA", "firma": "ULT_MRC_FIRMA", "col": "EVAL_T_MRC", "max": 60},
    "FSS": {"ult": "ULT_FSS", "fecha": "ULT_FSS_FECHA", "firma": "ULT_FSS_FIRMA", "col": "EVAL_T_FSS", "max": 35},
    "PIM": {"ult": "ULT_PIM", "fecha": "ULT_PIM_FECHA", "firma": "ULT_PIM_FIRMA", "col": "EVAL_T_PIM"},
    "DINAMO": {"ult": "ULT_DINAMO", "col": "EVAL_T_DINAMO"},
    "CPAX": {"col": "CPAX_TOTAL", "max": 50},
    "PEM": {"col": "EVAL_T_PEM"},
    "FEM": {"col": "EVAL_T_FEM"},
    "ECO": {"col": "EVAL_T_GROSOR"},
    "DEGLUCION": {"col": "EVAL_DEGLUCION"},
    "CULTIVO": {},
}
EPISODIO_ESCALAS = {"ECF": "ECF", "BARTHEL": "BARTHEL", "CHARLSON": "CHARLSON"}
_NOMBRES = {"MRC": "MRC-ss", "FSS": "FSS-ICU", "CPAX": "CPAx", "PIM": "Pimáx", "PEM": "PEM", "FEM": "FEM",
            "DINAMO": "Dinamometría", "ECO": "Ecografía", "DEGLUCION": "Deglución", "CULTIVO": "Cultivo"}
_NOMBRES_EPISODIO = {"ECF": "ECF", "BARTHEL": "Barthel", "CHARLSON": "Charlson"}
_NO_LETRA = re.compile(r"[^A-Z]")


def _utf16(x) -> bytes:
    return js.texto(x).encode("utf-16-be", "surrogatepass")


def eval_escala(x) -> str:
    """_evalEscala: el nombre de escala del cliente, en mayúsculas y solo letras (FSSICU → FSS, MRCSS → MRC)."""
    e = _NO_LETRA.sub("", js.recortar(s(x)).upper())
    return {"FSSICU": "FSS", "MRCSS": "MRC"}.get(e, e)


def _turno_actual(ahora) -> str:
    """_turnoActualSrv: el turno de este momento con los cortes de CONFIG."""
    try:
        return js.o(fechas.turno_logico(fechas.hoy(ahora), fechas.hora(ahora))["TURNO"], "Dia")
    except Exception:  # noqa: BLE001
        return "Dia"


def _firma_corta(*candidatas) -> str:
    """La firma (la primera que venga) recortada; '' si pasa de 15 o trae un salto de línea."""
    firma = js.recortar(js.texto(js.o(*candidatas, "")))
    return "" if largo_utf16(firma) > 15 or "\n" in firma else firma


def _items(valor) -> str:
    """`items && typeof items !== 'string' ? JSON.stringify(items) : items`, y `|| ''`."""
    if js.verdad(valor) and not isinstance(valor, str):
        try:
            valor = js.stringify(valor)
        except Exception:  # noqa: BLE001
            valor = ""
    return valor if js.verdad(valor) else ""


def eval_del_episodio(pid) -> list:
    """evalDelEpisodio: las mediciones vigentes del episodio, por FECHA y TIMESTAMP."""
    if not js.verdad(pid):
        return []
    filas = [e for e in _filas_donde("EVALUACIONES", "PATIENT_ID", js.texto(pid))
             if not config.es_verdadero(e.get("ANULADA"))]
    return sorted(filas, key=lambda e: (_utf16(e.get("FECHA")), _utf16(e.get("TIMESTAMP"))))


@config.una_lectura()
def _ultima(pid, escala, cama, ahora) -> "dict | None":
    """La última medición de la escala. Una fuera del rango de la hospitalización no compite por el espejo."""
    todas = [e for e in eval_del_episodio(pid) if e.get("ESCALA") == escala and not rango.fuera(cama, e.get("FECHA"), None, ahora)
             and not fecha_invalida(e.get("FECHA"), ahora)]
    return todas[-1] if todas else None


def espejo_cama(id_cama, escala, fila) -> None:
    d = EVAL_SERIE.get(escala, {})
    campos = {}
    if "ult" in d:
        campos[d["ult"]] = fila["TOTAL"]
    if "fecha" in d:
        campos[d["fecha"]] = fila["FECHA"]
    if "firma" in d:
        campos[d["firma"]] = fila["FIRMA"] or ""
    if campos:
        exigir_escrito(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama), campos), "la cama")


def firma_ajena(declarada, ctx: dict) -> "dict | None":
    """El rechazo si el cliente firma como otro kine (la firma es la de la sesión), o None. Vacía = la de la sesión."""
    decl = js.recortar(js.texto(declarada)) if js.verdad(declarada) else ""
    propia = js.recortar(js.texto(js.o(ctx.get("firma"), "")))
    if decl and decl != propia:
        return err("No puedes firmar como " + decl + ": tu firma es " + propia + ".", VALIDACION)
    return None


def _nulo(datos: dict, clave: str) -> bool:
    """`datos.clave == null` (no vino o vino null)."""
    return datos.get(clave) is None


def eval_registrar_interno(datos: dict, ctx: dict, *, ahora) -> dict:
    """_evalRegistrarInterno (sin candado): una medición nueva; devuelve el resultado o un rechazo err()."""
    datos = datos if isinstance(datos, dict) else {}
    ctx = ctx or {}
    id_cama = js.recortar(s(js.o(datos.get("idCama"), datos.get("ID_CAMA"), "")))
    escala = eval_escala(js.o(datos.get("escala"), datos.get("ESCALA"), ""))
    if not id_cama:
        return err("Falta la cama.", VALIDACION)
    if escala not in EVAL_SERIE:
        return err("Escala desconocida: " + escala, VALIDACION)
    crudo = (("" if _nulo(datos, "TOTAL") else datos["TOTAL"]) if _nulo(datos, "total") else datos["total"])
    total = js.recortar(js.texto(crudo))
    if total == "" and escala != "CULTIVO":
        return err("Falta el valor de " + escala + ".", VALIDACION)
    d = EVAL_SERIE[escala]
    if "max" in d:
        n = camas.flotante(total.replace(",", ".", 1))
        if math.isnan(n) or n < 0 or n > d["max"]:
            return err(f"{escala} fuera de rango (0-{d['max']}): {total}", VALIDACION)
    hallado, rechazo = paciente_de_la_cama(
        id_cama, js.o(datos.get("patientId"), datos.get("PATIENT_ID")),
        "La cama " + id_cama + " no tiene episodio: ingresa al paciente antes de medir.",
        "Esa medición es de un paciente que ya no está en la cama " + id_cama + ". No se guardó. Toca 🔄 y vuelve a "
        "abrir la cama.")
    if rechazo:
        return rechazo
    cama, pid = hallado
    rechazo = firma_ajena(js.o(datos.get("firma"), datos.get("FIRMA")), ctx)
    if rechazo:
        return rechazo
    firma = _firma_corta(ctx.get("firma"))
    fecha_cliente = js.o(datos.get("fecha"), datos.get("FECHA"))
    if js.verdad(fecha_cliente):
        motivo = fecha_invalida(fecha_cliente, ahora)
        if motivo:
            return err(motivo, VALIDACION)
    fecha = js.texto(js.o(fecha_cliente, fechas.hoy(ahora)))
    turno_cliente = js.o(datos.get("turno"), datos.get("TURNO"))
    cual = rango.fuera(cama, fecha, turno_cliente, ahora)
    if cual:
        return err(rango.motivo_fuera(cama, "La medición de " + _NOMBRES.get(escala, escala), fecha, turno_cliente, cual),
                   VALIDACION)
    anula = js.texto(datos["anulaId"]) if js.verdad(datos.get("anulaId")) else ""
    if anula:
        # Diego 0b22283 (falla 3) ya lo exige, con un solo mensaje para los cuatro casos.
        previa = repo.buscar("EVALUACIONES", "ID_EVAL", anula)
        if (not previa or js.recortar(s(previa.get("PATIENT_ID"))) != pid or eval_escala(previa.get("ESCALA")) != escala
                or config.es_verdadero(previa.get("ANULADA"))):
            return err("La medición que se quería corregir no es de este paciente ni de esta escala (o ya estaba "
                       "corregida). No se guardó nada.", VALIDACION)
    turno = js.texto(js.o(turno_cliente, _turno_actual(ahora)))
    if not js.verdad(turno_cliente) and rango.fuera(cama, fecha, turno, ahora):
        turno = "Noche"   # con esa fecha, el único turno en que el paciente ya estaba
    items = datos["items"] if not _nulo(datos, "items") else ("" if _nulo(datos, "ITEMS_JSON") else datos["ITEMS_JSON"])
    items = _items(items)
    fila = {
        "ID_EVAL": ids.nuevo_uid("EVAL", ahora), "PATIENT_ID": pid, "ID_CAMA": id_cama,
        "FECHA": fecha, "TURNO": turno, "ESCALA": escala, "TOTAL": total,
        "ITEMS_JSON": items, "FIRMA": firma,
        "ORIGEN": s(js.o(datos.get("origen"), datos.get("ORIGEN"), "tarjeta")),
        "ID_EVOLUCION": s(js.o(datos.get("idEvolucion"), datos.get("ID_EVOLUCION"), "")),
        "ANULADA": False, "TIMESTAMP": fechas.ahora_ts(ahora),
    }
    repo.insertar("EVALUACIONES", fila)
    if anula:   # Diego: try {…} catch (e) {}; aquí ya se validó arriba y una anulación que no se escribe deshace todo
        exigir_escrito(repo.actualizar("EVALUACIONES", "ID_EVAL", anula, {"ANULADA": True}), "la medición corregida")
    ult = _ultima(pid, escala, cama, ahora)
    if ult and ult.get("ID_EVAL") == fila["ID_EVAL"]:
        espejo_cama(id_cama, escala, fila)
    from . import kaptus_lote   # al usarla: kaptus_lote importa esta lógica
    kaptus_lote.refrescar_escalas(pid, ahora=ahora)   # una más nueva del celular no queda pisada
    # Diego: try {…} catch (e) { console.warn } y responde ok sin hito. 2ª revisión del PR #52: una medición sin su
    # hito no pasa como hecha; el fallo sube, el candado deshace todo y responde INTERNO. El cache de la tarjeta sí
    # se traga, dentro de su propio punto de guardado (_sincronizar_timeline_cama).
    camas.agregar_hito_sin_sync({
        "idCama": id_cama, "patientId": pid, "fecha": fecha, "turno": turno, "tipo": "evaluacion",
        "texto": "📐 " + _NOMBRES.get(escala, escala) + " " + total + (" (" + firma + ")" if firma else ""),
        "autor": firma, "autorEmail": js.o(ctx.get("email"), ""),
        "datos": {"escala": escala, "total": total, "firma": firma, "fecha": fecha},
    }, ahora=ahora)
    camas._sincronizar_timeline_cama(id_cama)
    return {"entidad": "EVALUACIONES", "accion": "medicion", "escala": escala, "total": total,
            "idEval": fila["ID_EVAL"], "firma": firma, "fecha": fecha,
            "_auditoria": {"idCama": id_cama, "patientId": pid}}


def eval_registrar(datos: dict, ctx: dict, *, ahora) -> dict:
    """evalRegistrar: una medición nueva en la serie del episodio, bajo el candado."""
    def hacer():
        r = eval_registrar_interno(datos, ctx, ahora=ahora)
        if isinstance(r, dict) and r.get("error"):
            return r
        auditoria = r.pop("_auditoria", None)
        salida = ok(r)
        salida["_auditoria"] = auditoria     # el despachador lo saca de la respuesta y lo usa en AUDIT_LOG
        return salida
    return con_candado("evalRegistrar", hacer)


def obtener_evaluaciones(datos: dict) -> dict:
    """obtenerEvaluaciones: la serie de una cama (episodio vigente) o de un pid, con el ordinal derivado."""
    datos = datos if isinstance(datos, dict) else {}
    pid = s(datos.get("patientId"))
    if not pid and js.verdad(datos.get("idCama")):
        c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(datos["idCama"]))
        pid = s(c.get("PATIENT_ID") if c else "")
    vigentes = eval_del_episodio(pid)
    serie, cuenta = [], {}
    for e in vigentes:
        cuenta[e.get("ESCALA")] = cuenta.get(e.get("ESCALA"), 0) + 1
        serie.append({"id": e.get("ID_EVAL"), "escala": e.get("ESCALA"), "total": e.get("TOTAL"),
                      "fecha": e.get("FECHA"), "turno": e.get("TURNO"), "firma": e.get("FIRMA"),
                      "origen": e.get("ORIGEN"), "n": cuenta[e.get("ESCALA")], "items": js.o(e.get("ITEMS_JSON"), "")})
    return ok({"patientId": pid, "serie": serie})


def episodio_escala(datos: dict, ctx: dict, *, ahora) -> dict:
    """episodioEscala: ECF, Barthel o Charlson escritos directo al episodio (se corrige encima, sin historial)."""
    datos = datos if isinstance(datos, dict) else {}
    ctx = ctx or {}
    id_cama = js.recortar(s(datos.get("idCama")))
    escala = eval_escala(datos.get("escala"))
    col = EPISODIO_ESCALAS.get(escala)
    if not id_cama:
        return err("Falta la cama.", VALIDACION)
    if not col:
        return err("Escala del episodio desconocida: " + escala, VALIDACION)
    valor = js.recortar("" if _nulo(datos, "valor") else js.texto(datos["valor"]))
    if valor == "":
        return err("Falta el valor de " + escala + ".", VALIDACION)
    n = js.entero(valor)
    if escala == "BARTHEL" and (n is None or n < 0 or n > 100 or n % 5 != 0):
        return err("Barthel inválido: " + valor, VALIDACION)
    if escala == "ECF" and (n is None or n < 1 or n > 9):
        return err("ECF fuera de 1-9: " + valor, VALIDACION)
    if escala == "CHARLSON" and (n is None or n < 0 or n > 37):
        return err("Charlson fuera de 0-37: " + valor, VALIDACION)

    def hacer():
        # 2ª revisión del PR #52: como EVAL_REGISTRAR, un patientId del cliente distinto del de la cama (pestaña
        # vieja) es rechazo; Diego lo ignoraba y escribía en el paciente nuevo.
        hallado, rechazo = paciente_de_la_cama(id_cama, datos.get("patientId"),
                                               "La cama " + id_cama + " no tiene paciente ingresado.")
        if rechazo:
            return rechazo
        cama = hallado[0]
        rechazo = firma_ajena(datos.get("firma"), ctx)
        if rechazo:
            return rechazo
        firma = _firma_corta(ctx.get("firma"))
        antes = "" if cama.get(col) is None else js.texto(cama.get(col))
        exigir_escrito(repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {col: valor}), "la cama")
        items = _items(datos["items"] if not _nulo(datos, "items") else "")
        camas.agregar_hito_sin_sync({
            "idCama": id_cama, "patientId": cama["PATIENT_ID"], "tipo": "evaluacion",
            "texto": "📐 " + _NOMBRES_EPISODIO[escala] + " " + valor
                     + (" (corrige " + antes + ")" if antes != "" and antes != valor else "")
                     + (" (" + firma + ")" if firma else ""),
            "autor": firma, "autorEmail": js.o(ctx.get("email"), ""),
            "datos": {"escala": escala, "valor": valor, "antes": antes, "firma": firma, "items": items},
        }, ahora=ahora)
        camas._sincronizar_timeline_cama(id_cama)
        salida = ok({"entidad": "CAMAS_ESTADO", "accion": "escala " + escala, "idCama": id_cama, "valor": valor,
                     "antes": antes, "firma": firma})
        salida["_auditoria"] = {"idCama": id_cama, "patientId": s(cama["PATIENT_ID"])}
        return salida

    return con_candado("episodioEscala", hacer)
