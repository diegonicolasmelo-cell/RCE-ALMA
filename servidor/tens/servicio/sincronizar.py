"""Sincronizar (porta tensSincronizar de Logica.gs) con las diferencias deliberadas 1, 2, 4 y 5.

1. Paciente desconocido: un registro bien formado cuyo pid no está en la copia del censo se acepta con
   revisar = True (Logica.gs lo rechaza con PACIENTE). Desde la Etapa 2 (R5) `revisar` lo decide `a_revisar` con
   las estadías por cama del censo del servidor, no el paciente que manda la pantalla.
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
from typing import NamedTuple

from django.conf import settings
from django.db.models import Max, Q

from tens.formato import cabe_en_la_base, cortar_utf16, iso, largo_utf16, leer_iso, numero_json, registro_a_json
from tens.logica import registro as forma
from tens.logica import sumas, vigentes
from tens.models import Estadia, Paciente, Registro
from tens.servicio import acceso, config, pertenencias
from tens.servicio.censo import ocupante, visibles

MAX_NOVEDADES = 500
LARGO_ID = 64
UN_MS = timedelta(milliseconds=1)
MAX_ML = 2 ** 31 - 1  # tope del contrato, igual en cualquier motor (cabe en el IntegerField de PostgreSQL)
LIMITE_CAMA = 2 ** 63  # Logica.gs acepta cualquier número finito; aquí un valor así no se guarda (FORMATO)
# R5, revisión I2: un control posterior al último refresco exitoso del censo más este margen no lo respalda nadie (el
# cron refresca cada minuto; el margen cubre ese minuto y casi todo el desfase de reloj que tolera `minutosReloj`).
MARGEN_CENSO = timedelta(minutes=5)
# Regla 3 de a_revisar (re-verificación R2): un traslado anotado en la cama nueva cuenta solo si el censo vio la
# estadía en esa cama a lo más este tiempo después de la hora del control.
VENTANA_TRASLADO = timedelta(minutes=30)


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
    for campo in ("pid", "corrige", "detalle", "noMedida", "obs", "motivo"):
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
        temp_c=r["tempC"], clase=r["clase"], ml=r["ml"], detalle=r["detalle"], no_medida=r["noMedida"],
        obs=r["obs"], autor=r["autor"], corrige=r["corrige"], anulado=r["anulado"],
        motivo=r["motivo"], recibido_en=cursor, cursor_en=cursor, revisar=r["revisar"])


def hora_para_ubicar(hora: "datetime | None", ahora: datetime, c: dict) -> "datetime | None":
    """La hora del control que manda el teléfono, solo si es creíble para decidir de quién es (R5): no más de
    `minutosReloj` en el futuro (el desfase de reloj que el teléfono tolera) ni más de `horasAtras` hacia atrás (lo
    que el teléfono deja anotar). Fuera de eso, None: el control queda a revisar, porque un reloj adelantado o
    atrasado no debe poder dejar un control en la cama de otro paciente ni en una estadía vieja."""
    if hora is None:
        return None
    if hora > ahora + timedelta(minutes=c["minutosReloj"]):
        return None
    if hora < ahora - timedelta(hours=c["horasAtras"]):
        return None
    return hora


def a_revisar(pid: str, cama: float, hora: "datetime | None", censo_por_pid: dict,
              censo_en: "datetime | None") -> bool:
    """R5: el paciente de un control lo decide el censo del servidor. False = el control queda con `pid`.
    0. Si no hay hora creíble, o es posterior al último refresco exitoso del censo (`censo_en`) más `MARGEN_CENSO`
       → True: ningún censo respalda a quién estaba en esa cama (cron caído o censo rechazado).
    1. Si el ocupante de esa cama a esa hora es `pid` → False (salvo un egresado anotado después de la última vez que
       el censo lo vio: entre esa vez y el refresco que notó su salida no se sabe si seguía; queda a revisar, como
       hasta ahora).
    2. Si el ocupante es otro pid → True: la pantalla estaba vieja.
    3. Si la cama estaba vacía a esa hora, `pid` ocupa cama en la unidad, la hora no es anterior a su ingreso y tiene
       una estadía en ESA cama que empieza después de la hora, a lo más `VENTANA_TRASLADO` después → False: un traslado
       que la TENS anotó en la cama nueva antes de que el censo lo viera. Una cama que nunca fue suya (fantasma), la
       cama vieja después de que salió de ella, o una hora anterior a su ingreso o muy anterior a la estadía → True
       (revisión I1 y re-verificación R2).
    4. Cualquier otro caso (alta, pid desconocido) → True."""
    if hora is None or censo_en is None or hora > censo_en + MARGEN_CENSO:
        return True
    pac = censo_por_pid.get(pid)
    quien = ocupante(cama, hora)
    if quien == pid:
        return pac is None or (not pac.ocupando and hora > pac.visto_en)
    if quien is not None:
        return True
    if pac is None or not pac.ocupando or hora < pac.ingreso:
        return True
    return not Estadia.objects.filter(pid=pid, cama=cama, desde__gt=hora, desde__lte=hora + VENTANA_TRASLADO).exists()


def correccion_de_lo_suyo(original: dict, r: dict, hora: "datetime | None", censo_por_pid: dict,
                          censo_en: "datetime | None") -> bool:
    """Una corrección o anulación de un control que el servidor ya confirmó como de ese paciente (mismo `pid`, sin
    `revisar`) sigue siendo suya si a la hora que trae él estaba en la unidad, en cualquiera de sus camas. La cama no
    decide aquí: tras un traslado, el teléfono no sabe en cuál estaba a la hora corregida (revisión de la Etapa 3, R1).
    Un original a revisar, otro `pid` o una hora en que no estaba siguen la regla de `a_revisar`."""
    if original["pid"] != r["pid"] or original["revisar"]:
        return False
    if hora is None or censo_en is None or hora > censo_en + MARGEN_CENSO:
        return False
    pac = censo_por_pid.get(r["pid"])
    if pac is None or (not pac.ocupando and hora > pac.visto_en):
        return False
    return Estadia.objects.filter(pid=r["pid"], desde__lte=hora).filter(Q(hasta__isnull=True) | Q(hasta__gt=hora)).exists()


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

class Quien(NamedTuple):
    """Quién anota: el correo y el nombre que pone el servidor (la sesión de `/tens/` o la de la puerta del celular),
    nunca lo que diga el cuerpo. Es lo único que se usa de una `Persona` (también en `pertenencias.recibir`)."""
    correo: str
    nombre: str


def sincronizar(cuerpo: dict, ahora: datetime) -> dict:
    """tensSincronizar → {ok, aceptados, rechazados, novedades, hasta, pacientes, censoEn, totales, config,
    servidorEn[, pertenencias]}, o {ok: False, error: SESION | SOLO_LECTURA | OCUPADO_REINTENTAR}."""
    ahora = acceso.a_ms(ahora)

    def dentro():
        persona = acceso.sesion_vigente(cuerpo.get("sesion"), ahora)
        if persona is None:
            return acceso.error("SESION")
        return _dentro(Quien(persona.correo, persona.nombre), cuerpo, ahora)

    return acceso.bajo_candado(dentro)


def sincronizar_como(quien: Quien, cuerpo: dict, ahora: datetime) -> dict:
    """Lo mismo que `sincronizar`, con quien anota ya decidido por el servidor (la puerta del celular, con la sesión
    de Kaptus y la dotación MOVIL_USUARIOS). La `sesion` del cuerpo no se mira."""
    ahora = acceso.a_ms(ahora)
    return acceso.bajo_candado(lambda: _dentro(quien, cuerpo, ahora))


def _dentro(persona: Quien, cuerpo: dict, ahora: datetime) -> dict:
    cfg = config.leer()
    entrantes = cuerpo.get("registros") if isinstance(cuerpo.get("registros"), list) else []
    # Pertenencias: solo si el teléfono las manda (aunque sea vacío). Un teléfono viejo no las ve.
    con_pertenencias = isinstance(cuerpo.get("pertenencias"), list)
    pert_entrantes = cuerpo["pertenencias"] if con_pertenencias else []
    if (entrantes or pert_entrantes) and not cfg["escritura"]:
        return acceso.error("SOLO_LECTURA")

    autor = acceso.normalizar_correo(persona.correo)
    censo_por_pid = {p.pid: p for p in Paciente.objects.all()}
    censo_en = config.prop("CENSO_EN")
    censo_en = leer_iso(censo_en) if censo_en else None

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
        original = None
        if r["corrige"] is not None:
            if not ix_al_dia:
                ix, ix_al_dia = vigentes.indice(todos), True
            if r["corrige"] not in ix.por_id:
                rechazados.append({"id": id, "motivo": "CORRIGE"})
                continue
            if vigentes.cadena_anulada(ix, r["corrige"]):
                rechazados.append({"id": id, "motivo": "ANULADO"})
                continue
            original = ix.por_id[r["corrige"]]
        if cursor is None:
            cursor = siguiente_cursor(ahora)
        r["autor"] = autor
        r["recibidoEn"] = iso(cursor)
        # R5 (y diferencia 1): lo decide el censo del servidor; un paciente desconocido queda aceptado y a revisar.
        hora = hora_para_ubicar(leer_iso(r["horaControl"]), ahora, cfg["config"])
        r["revisar"] = a_revisar(r["pid"], r["cama"], hora, censo_por_pid, censo_en) and not (
            original is not None and correccion_de_lo_suyo(original, r, hora, censo_por_pid, censo_en))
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
