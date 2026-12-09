"""Sincronizar (porta tensSincronizar de Logica.gs) con las diferencias deliberadas 1, 2, 4 y 5.

1. Paciente desconocido: un registro bien formado cuyo pid no está en la copia del censo se acepta con
   revisar = True (Logica.gs lo rechaza con PACIENTE).
2. Dos horas por registro: recibido_en (sale en recibidoEn) y cursor_en (ordena la bajada y sale en `hasta`).
   En esta etapa valen lo mismo: siguiente_cursor(ahora), que nunca retrocede aunque retroceda el reloj.
4. Archivo: un registro con archivado_en no entra en el índice de vigencia, en las sumas ni en las novedades;
   reenviar su id responde «aceptado» sin duplicar.
5. Hora sin zona: horaControl sin Z ni desfase → FORMATO (lo hace registro.normalizar con leer_iso).

Pertenencias (R27–R35): solo si el cuerpo trae `pertenencias` como lista (aunque vacía) la respuesta lleva
`pertenencias: {aceptados, rechazados, filas}`; se reciben después de los registros, en la misma transacción
(servicio/pertenencias.py).

Todo corre bajo el candado de acceso (una transacción que toma primero Candado pk=1; en SQLite la transacción es
IMMEDIATE): así dos peticiones nunca calculan el mismo cursor. Si la base no entrega el candado a tiempo, la
respuesta es {ok: False, error: "OCUPADO_REINTENTAR"}.
"""
import math
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Max

from tens.formato import cabe_en_la_base, cortar_utf16, iso, largo_utf16, leer_iso, numero_json, registro_a_json
from tens.logica import registro as forma
from tens.logica import sumas, vigentes
from tens.models import Paciente, Registro
from tens.servicio import acceso, config, pertenencias
from tens.servicio.censo import visibles

MAX_NOVEDADES = 500
LARGO_ID = 64
UN_MS = timedelta(milliseconds=1)
MAX_ML = 2 ** 31 - 1  # tope del contrato, igual en cualquier motor (cabe en el IntegerField de PostgreSQL)
LIMITE_CAMA = 2 ** 63  # Logica.gs acepta cualquier número finito; aquí un valor así no se guarda (FORMATO)


# ---------------------------------------------------------------------------
# Ayudantes
# ---------------------------------------------------------------------------

def siguiente_cursor(ahora: datetime) -> datetime:
    """El mayor entre `ahora` (en ms) y el último cursor_en guardado + 1 ms (archivados incluidos).
    Debe llamarse dentro del candado."""
    ahora = acceso.a_ms(ahora)
    ultimo = Registro.objects.aggregate(m=Max("cursor_en"))["m"]
    if ultimo is None:
        return ahora
    return max(ahora, ultimo + UN_MS)


def _texto_js(v: object) -> str:
    """String(v) de JS para lo que puede traer un JSON."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        n = numero_json(v)
        if isinstance(n, float) and not math.isfinite(n):
            return "NaN" if math.isnan(n) else ("Infinity" if n > 0 else "-Infinity")
        return str(n)
    if isinstance(v, list):
        return ",".join("" if x is None else _texto_js(x) for x in v)
    return "[object Object]"


def _id_rechazado(b: object) -> str:
    """b && b.id !== undefined ? String(b.id).slice(0, 64) : "" """
    if not isinstance(b, dict) or "id" not in b:
        return ""
    return cortar_utf16(_texto_js(b["id"]), LARGO_ID)


def _id_valido(b: object) -> "str | None":
    """typeof b.id === "string" && b.id && b.id.length <= 64, y además guardable en la base."""
    if not isinstance(b, dict):
        return None
    i = b.get("id")
    if not isinstance(i, str) or not i or largo_utf16(i) > LARGO_ID or not cabe_en_la_base(i):
        return None
    return i


def _cabe(r: dict) -> bool:
    """Lo que Logica.gs aceptaría pero la base no puede guardar (texto con NUL o sustituto suelto, números
    fuera de rango) se rechaza con FORMATO en vez de hacer caer la petición."""
    for campo in ("pid", "corrige", "noMedida", "obs", "motivo"):
        v = r.get(campo)
        if isinstance(v, str) and not cabe_en_la_base(v):
            return False
    if not (abs(r["cama"]) < LIMITE_CAMA):
        return False
    if r["ml"] is not None and r["ml"] > MAX_ML:  # normalizar ya exige ml > 0
        return False
    return True


def _a_fila(r: dict, cursor: datetime) -> Registro:
    return Registro(
        id=r["id"], pid=r["pid"], cama=r["cama"], tipo=r["tipo"], hora_control=leer_iso(r["horaControl"]),
        temp_c=r["tempC"], clase=r["clase"], ml=r["ml"], no_medida=r["noMedida"], obs=r["obs"], autor=r["autor"],
        corrige=r["corrige"], anulado=r["anulado"], motivo=r["motivo"], recibido_en=cursor, cursor_en=cursor,
        revisar=r["revisar"])


def _novedades(desde: "datetime | None") -> list:
    """cursor_en > desde, orden (cursor_en, id), máximo 500 sin partir un mismo instante (como Logica.gs: si se
    partiera, lo que queda con ese instante nunca llegaría porque `hasta` ya lo pasó)."""
    base = Registro.objects.filter(archivado_en__isnull=True)
    if desde is not None:
        base = base.filter(cursor_en__gt=desde)
    lista = list(base.order_by("cursor_en", "id")[: MAX_NOVEDADES + 1])
    if len(lista) <= MAX_NOVEDADES:
        return lista
    corte = lista[MAX_NOVEDADES - 1].cursor_en
    novedades = lista[:MAX_NOVEDADES]
    if lista[MAX_NOVEDADES].cursor_en == corte:
        novedades = [x for x in novedades if x.cursor_en < corte]
        if not novedades:
            novedades = list(base.filter(cursor_en=corte).order_by("id"))
    return novedades


# ---------------------------------------------------------------------------
# Sincronizar
# ---------------------------------------------------------------------------

def sincronizar(cuerpo: dict, ahora: datetime) -> dict:
    """tensSincronizar → {ok, aceptados, rechazados, novedades, hasta, pacientes, censoEn, totales, config,
    servidorEn[, pertenencias]}, o {ok: False, error: SESION | SOLO_LECTURA | OCUPADO_REINTENTAR}."""
    ahora = acceso.a_ms(ahora)
    return acceso.bajo_candado(lambda: _dentro(cuerpo, ahora))


def _dentro(cuerpo: dict, ahora: datetime) -> dict:
    persona = acceso.sesion_vigente(cuerpo.get("sesion"), ahora)
    if persona is None:
        return acceso.error("SESION")
    cfg = config.leer()
    entrantes = cuerpo.get("registros") if isinstance(cuerpo.get("registros"), list) else []
    # Pertenencias: solo si el teléfono las manda (aunque sea vacío). Un teléfono viejo no las ve.
    con_pertenencias = isinstance(cuerpo.get("pertenencias"), list)
    pert_entrantes = cuerpo["pertenencias"] if con_pertenencias else []
    if (entrantes or pert_entrantes) and not cfg["escritura"]:
        return acceso.error("SOLO_LECTURA")

    autor = acceso.normalizar_correo(persona.correo)
    censo_por_pid = {p.pid: p for p in Paciente.objects.all()}

    # Índice de vigencia: solo lo no archivado (diferencia 4).
    todos = [registro_a_json(f) for f in Registro.objects.filter(archivado_en__isnull=True).order_by("cursor_en", "id")]
    ix = vigentes.indice(todos)
    ix_al_dia = True
    # Ids ya guardados, archivados incluidos: un reenvío es «aceptado» sin duplicar.
    pedidos = [i for i in (_id_valido(b) for b in entrantes) if i is not None]
    conocidos = set(Registro.objects.filter(id__in=pedidos).values_list("id", flat=True)) if pedidos else set()

    aceptados, rechazados, nuevos = [], [], []
    cursor = None
    for b in entrantes:
        id = _id_valido(b)
        if id is None:
            rechazados.append({"id": _id_rechazado(b), "motivo": "FORMATO"})
            continue
        if id in conocidos:
            aceptados.append(id)
            continue
        r = forma.normalizar(b)
        if r is None or not _cabe(r):
            rechazados.append({"id": id, "motivo": "FORMATO"})
            continue
        if r["corrige"] is not None:
            if not ix_al_dia:
                ix, ix_al_dia = vigentes.indice(todos), True
            if r["corrige"] not in ix.por_id:
                rechazados.append({"id": id, "motivo": "CORRIGE"})
                continue
            if vigentes.cadena_anulada(ix, r["corrige"]):
                rechazados.append({"id": id, "motivo": "ANULADO"})
                continue
        if cursor is None:
            cursor = siguiente_cursor(ahora)
        pac = censo_por_pid.get(r["pid"])
        r["autor"] = autor
        r["recibidoEn"] = iso(cursor)
        # Diferencia 1: paciente desconocido → aceptado y a revisar.
        r["revisar"] = True if pac is None else (not pac.ocupando and leer_iso(r["horaControl"]) > pac.visto_en)
        nuevos.append(r)
        todos.append(r)
        ix_al_dia = False
        conocidos.add(id)
        aceptados.append(id)

    if nuevos:
        Registro.objects.bulk_create([_a_fila(r, cursor) for r in nuevos])
        for r in nuevos:
            if r["corrige"] is not None:
                config.auditar(ahora, autor, "anular" if r["anulado"] else "corregir",
                               f'{r["id"]} reemplaza a {r["corrige"]}')

    # `desde` que no es texto o no es una fecha con zona se trata como vacío.
    desde_texto = cuerpo.get("desde") if isinstance(cuerpo.get("desde"), str) else ""
    desde = leer_iso(desde_texto)
    if desde is None:
        desde_texto = ""
    novedades = _novedades(desde)
    hasta = iso(novedades[-1].cursor_en) if novedades else (desde_texto or None)

    # Pacientes: los que ocupan cama y los que salieron hace menos de 7 días (R19, solo lectura).
    pacientes = visibles(ahora)
    por_pid: dict = {}
    for r in todos:
        por_pid.setdefault(r["pid"], []).append(r)
    zona = settings.KAPTUS_ZONA
    totales = {p["pid"]: sumas.totales(por_pid.get(p["pid"], []), p, ahora, cfg["config"], zona) for p in pacientes}

    salida = {
        "ok": True,
        "aceptados": aceptados,
        "rechazados": rechazados,
        "novedades": [registro_a_json(f) for f in novedades],
        "hasta": hasta,
        "pacientes": pacientes,
        "censoEn": config.prop("CENSO_EN") or None,
        "totales": totales,
        "config": cfg["config"],
        "servidorEn": iso(ahora),
    }
    if con_pertenencias:
        pert = pertenencias.recibir(pert_entrantes, persona, censo_por_pid, ahora)
        salida["pertenencias"] = {
            "aceptados": pert["aceptados"],
            "rechazados": pert["rechazados"],
            "filas": pertenencias.visibles(pacientes),
        }
    return salida
