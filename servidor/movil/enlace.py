"""El enlace del celular con el RCE: lo que en Apps Script hace `svc_kaptus.gs` cuando `svc_movil.gs` le entrega un
pedido en memoria (`mov_UrlFetchLocal` → `pulseAtender`). En Django es una llamada directa entre módulos: la llave
`KAPTUS_SERVIDOR_TOKEN` desaparece y el enlace está encendido o apagado solo según CONFIG `KAPTUS_ENLACE_ACTIVO`.

Contrato de cada función de este módulo (lo usa `movil/acciones.py`, que ya porta el lado de `svc_movil`):
- devuelve el dict que respondería la acción de `svc_kaptus` (`{"ok": True, …}` o `{"ok": False, "error": …}`), o
  `None` si no hubo respuesta válida (la puerta responde entonces RCE_SIN_RESPUESTA);
- recibe la hora por parámetro (`ahora`) y no toma candados de `movil`: si necesita uno, el suyo (`rce.logica.candado`).

El lado del RCE vive en `rce.logica.kaptus_lote` (desdeKaptus) y `rce.logica.kaptus_acciones` (acciones sueltas),
importados de forma perezosa; la cola MOVIL_PENDIENTES_RCE es la tabla `rce.PendienteRce` de la base clínica."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from rce.logica import autoria, config

_APAGADO = {"ok": False, "error": "ENLACE_APAGADO"}


def activo() -> bool:
    """kaptusEnlaceActivo(): CONFIG KAPTUS_ENLACE_ACTIVO = TRUE (por defecto FALSE)."""
    return config.valor("KAPTUS_ENLACE_ACTIVO", "FALSE").strip().upper() == "TRUE"


# ---------------------------------------------------------------------------
# Lo que llaman sincronizar y la lectura incremental
# ---------------------------------------------------------------------------

MAX_DIAS_PENDIENTE = 7
MAX_POR_ENVIO = 200
# En la cola, lo rechazado por ser anterior al ingreso: espera a que el ingreso se corrija. Lo pone el servidor.
ESPERA_INGRESO = "_esperaIngreso"


def _lote():
    """rce.logica.kaptus_lote (desdeKaptus), o None mientras no exista: importación perezosa."""
    try:
        from rce.logica import kaptus_lote
    except ImportError:
        return None
    return kaptus_lote


def pendientes() -> list:
    """mov_pendientesRce_: [(pk, item, creado)] de la cola, en orden; un JSON ilegible se salta. Cada ítem trae en `_sube`
    a quien lo subió."""
    from rce.enrutador import ALIAS
    from rce.logica import js
    from rce.models import PendienteRce

    salida = []
    for pk, texto, creado, subio, sesion in PendienteRce.objects.using(ALIAS).order_by("id").values_list(
            "id", "json", "creado", "subio", "con_sesion"):
        try:
            salida.append((pk, autoria.con_sube(js.parse(texto), autoria.Sube(subio or "", bool(sesion))), creado))
        except ValueError:
            continue
    return salida


def con_firma(items: list) -> list:
    """mov_conFirmaRce_: a cada ítem le pone `firma` = iniciales de quien lo anotó, si su correo está en la dotación."""
    from . import dotacion

    por_correo = {u["correo"]: dotacion.iniciales_rce(u["nombre"]) for u in dotacion.leer_dotacion()}
    salida = []
    for it in items:
        f = por_correo.get(dotacion.correo_normal(it.get("autor") if isinstance(it, dict) else None))
        salida.append({**it, "firma": f} if f else it)
    return salida


def _id(x):
    return x.get("id") if isinstance(x, dict) else None


# Rechazos que, en el RELLENO (cada celular reenvía una vez lo que tiene guardado), solo dicen que el paciente ya
# se fue: no se anotan como rce_rechazo (svc_movil.gs l. 812-818, 891edfa/0b22283).
_FORMAS = {"cama": re.compile(r"(?:UCI-)?[0-9]{1,3}"), "tipo": re.compile(r"CONTROL|EVENTO"),
           "hora": re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,3})?)?Z?)?"),
           "firma": re.compile(r"[A-Za-zÑñ]{1,4}")}
RECHAZOS_DE_ANTES = ("PACIENTE_YA_NO_ESTA", "ANTES_DEL_INGRESO", "CAMA_VACIA")


def _por_id(items: list) -> dict:
    from rce.logica import js
    return {js.texto(it["id"]): it for it in items if isinstance(it, dict) and js.verdad(it.get("id"))}


def rechazos_a_anotar(rech, items: list) -> list:
    """Los rechazos que sí van a la auditoría: todos menos los del relleno por un motivo «de antes»."""
    from rce.logica import js
    por_id = _por_id(items)

    def de_relleno(x):
        it = por_id.get(js.texto(x.get("id"))) if isinstance(x, dict) else None
        # Lo que queda esperando, o esperaba, siempre deja su línea.
        return (bool(it) and js.verdad(it.get("relleno")) and js.texto(x.get("motivo")) in RECHAZOS_DE_ANTES
                and not _puede_esperar(x, it) and not it.get(ESPERA_INGRESO))

    return [x for x in (rech if isinstance(rech, list) else []) if not de_relleno(x)]


def _puede_esperar(rechazo, it) -> bool:
    """¿Se reintenta? Solo ANTES_DEL_INGRESO de un registro que dice su estadía: si se corrige el ingreso, entra. Un egreso
    no: daría el alta sin nadie mirando, días después."""
    from rce.logica import js
    return (isinstance(rechazo, dict) and rechazo.get("motivo") == "ANTES_DEL_INGRESO" and isinstance(it, dict)
            and js.verdad(it.get("pid")) and _id_valido(it) and not _es_egreso(it))


def con_contexto(rech: list, items: list) -> list:
    """mau_conContexto_ (svc_movil_auditoria.gs l. 70-75): cada rechazo con su cama, tipo, evento, hora y firma (lo
    que ubica el dato, nada clínico), y `relleno: true` si lo era. Además de Diego, el paciente y el autor; y lo que no
    tenga la forma de lo que dice ser no se copia (lo manda el teléfono: podría ser un nombre o un RUT)."""
    from rce.logica import js

    from .auditoria_admin import resumen_item
    por_id = _por_id(items)
    salida = []
    for r in rech:
        r = r if isinstance(r, dict) else {}
        it = por_id.get(js.texto(r.get("id")))
        o = resumen_item(it, r.get("id"), r.get("motivo"))
        o["id"] = autoria.id_seguro(o["id"])
        for campo, forma in _FORMAS.items():
            if o[campo] and not forma.fullmatch(o[campo]):
                o[campo] = "?"
        if o["evento"] and o["evento"].upper() not in _lote().KAPTUS_EVENTOS:
            o["evento"] = "desconocido"
        it = it or {}
        if pid := autoria.pid_seguro(it.get("pid")):
            o["pid"] = pid
        o["autor"] = autoria.persona(it.get("autor"), autoria.sube_de(it))[0]
        if (sube := autoria.sube_de(it)).correo not in ("", autoria.correo(it.get("autor"))):
            o["subio"] = autoria.marca(sube)
        salida.append(o)
    return salida


def _anotar_lista(ahora: datetime, accion: str, lista: list, items: list, texto: str = "") -> None:
    """`lista` con su contexto, en las líneas que hagan falta: una lista cortada a la mitad no se puede leer."""
    from rce.logica import js

    from . import auditoria
    partes, largo = [], 0
    for o in con_contexto(lista, items):
        n = len(js.stringify(o)) + 1
        if not partes or largo + n > autoria.MAX_IDS:
            partes.append([])
            largo = 0
        partes[-1].append(o)
        largo += n
    for parte in partes:
        personas = {o.get("subio") or o.get("autor", "") for o in parte}
        auditoria.registrar(ahora, personas.pop() if len(personas) == 1 else autoria.VARIOS, accion, texto + js.stringify(parte))


def _id_valido(x) -> bool:
    """El id que el RCE acepta (`kaptus_lote._RE_ID`). Lo demás no entra a la cola: el RCE lo rechazaría siempre, y uno
    demasiado largo ni siquiera cabe (tumbaría el guardado de todo el lote del celular)."""
    from rce.logica import js
    return js.verdad(_id(x)) and _lote()._RE_ID.fullmatch(js.texto(_id(x))) is not None


def _es_egreso(x) -> bool:
    return isinstance(x, dict) and x.get("tipo") == "EVENTO" and str(x.get("evento") or "").upper() == "EGRESO"


def _mismo_paciente(a: dict, b: dict) -> bool:
    """Por episodio; si alguno no lo trae, por cama."""
    from rce.logica import js
    if js.verdad(a.get("pid")) and js.verdad(b.get("pid")):
        return js.texto(a["pid"]) == js.texto(b["pid"])
    return js.entero(a.get("cama")) == js.entero(b.get("cama"))


def _elegir(candidatos: list) -> list:
    """Lo que cabe en un envío, en orden. Un egreso va solo si con él va todo lo que espera de ese paciente: después
    del alta el RCE rechaza sus registros (PACIENTE_YA_NO_ESTA). El lote da las altas al final."""
    if len(candidatos) <= MAX_POR_ENVIO:
        return candidatos
    otros = [x for x in candidatos if not _es_egreso(x)]
    van, quedan = otros[:MAX_POR_ENVIO], otros[MAX_POR_ENVIO:]
    egresos = [x for x in candidatos if _es_egreso(x)
               and not any(_mismo_paciente(x, q) for q in quedan if not q.get(ESPERA_INGRESO))]
    return van + egresos[:MAX_POR_ENVIO - len(van)]


def espera_algo_de(pid: str, cama: int) -> bool:
    """¿Hay en la cola algo de este paciente que no sea su egreso? Lo que espera una corrección del ingreso no frena el
    alta: puede no llegar nunca."""
    quien = {"pid": pid, "cama": cama}
    return any(isinstance(it, dict) and _mismo_paciente(it, quien) and not _es_egreso(it)
               and not it.get(ESPERA_INGRESO) for _, it, _ in pendientes())


def _sin_marca(para_rce) -> list:
    """Lo que mandó el teléfono, sin la marca de espera: esa solo la pone el servidor."""
    return [{k: v for k, v in x.items() if k != ESPERA_INGRESO} if isinstance(x, dict) else x
            for x in (para_rce if isinstance(para_rce, list) else [])]


def encolar(para_rce, ahora: datetime) -> int:
    """Deja en MOVIL_PENDIENTES_RCE lo nuevo que no esté ya esperando; devuelve cuántos. Con el enlace apagado, nada.
    Dentro de la transacción de quien llama, con el candado `movil`."""
    from rce.enrutador import ALIAS
    from rce.logica import js
    from rce.models import PendienteRce
    from tens.formato import iso

    nuevos = _sin_marca(para_rce)
    if not nuevos or _lote() is None or not activo():
        return 0
    en_espera = {js.texto(_id(it)) for _, it, _ in pendientes() if js.verdad(_id(it))}
    sube = autoria.quien_sube()
    filas = []
    for x in nuevos:
        clave = js.texto(_id(x))
        if _id_valido(x) and clave not in en_espera:
            en_espera.add(clave)
            filas.append(PendienteRce(id_item=clave, creado=iso(ahora), json=js.stringify(x),
                                      subio=sube.correo or None, con_sesion=sube.sesion))
    PendienteRce.objects.using(ALIAS).bulk_create(filas)
    return len(filas)


def reenviar_al_rce(para_rce, ahora: datetime) -> dict:
    """mov_reenviarAlRce_(paraRce): manda al RCE lo nuevo más lo que espera en la cola MOVIL_PENDIENTES_RCE
    (`rce.PendienteRce`), a lo más 200 por envío, y devuelve el campo `rce` de la respuesta de `sincronizar`:
    `{estado: "apagado"|"nada"|"entregado"|"en_espera", …}`. Lo confirmado (recibido o rechazado) sale de la cola; lo
    rechazado no se reintenta (auditoría `rce_rechazo`), salvo ANTES_DEL_INGRESO con su estadía (`_puede_esperar`): queda
    en la cola, marcado y como relleno (entra sin tocar la cama), y se reintenta en cada sincronía hasta que entre, el
    paciente ya no esté o pasen 7 días (`rce_perdido`); se anota al empezar a esperar y al salir sin entrar. Sin respuesta, lo nuevo espera y lo que lleva más de 7 días
    se suelta (auditoría `rce_perdido`). Lo que sale de la cola y su línea van en la misma transacción. Se llama después
    del guardado (que ya dejó lo nuevo en la cola, `encolar`) y fuera de su candado: si lanza, `sincronizar` responde
    igual con `rce: {estado: "error"}` y todo sigue esperando."""
    lote = _lote()
    if lote is None or not activo():
        return {"estado": "apagado"}
    from datetime import timedelta

    from rce.enrutador import ALIAS
    from rce.logica import indivisible, js
    from rce.logica.candado import Ocupado, bajo_candado
    from rce.models import PendienteRce
    from tens.formato import leer_iso

    from . import auditoria

    nuevos = _sin_marca(para_rce)
    espera = sorted(pendientes(), key=lambda p: bool(isinstance(p[1], dict) and p[1].get(ESPERA_INGRESO)))   # al final
    candidatos, ya = [], set()
    for x in [autoria.con_sube(x, autoria.quien_sube()) for x in nuevos] + [it for _, it, _ in espera]:
        if js.verdad(_id(x)) and js.texto(_id(x)) not in ya:
            ya.add(js.texto(_id(x)))
            candidatos.append(x)
    items = _elegir(candidatos)
    vistos = {js.texto(_id(x)) for x in items}
    if not items:
        return {"estado": "nada"}
    try:
        resp = lote.entregar(con_firma(items), ahora=ahora)
    except Exception:  # noqa: BLE001 — como el enlace local de hoy: una falla del RCE es «sin respuesta»
        resp = None
    entregado = isinstance(resp, dict) and resp.get("ok") is True
    cola = PendienteRce.objects.using(ALIAS)
    limite = ahora - timedelta(days=MAX_DIAS_PENDIENTE)

    def poner_a_esperar(rech: list, espera: list) -> tuple:
        """(ids que siguen en la cola, rechazos que se anotan). Lo que ya esperaba no repite su línea en cada intento."""
        por_id, en_cola = _por_id(items), {js.texto(_id(it)): (pk, it, creado) for pk, it, creado in espera}
        siguen, anotar, vencidos = set(), [], []
        for x in rech:
            it = por_id.get(js.texto(x.get("id"))) if isinstance(x, dict) else None
            if not _puede_esperar(x, it):
                anotar.append(x)
                continue
            id_ = js.texto(it["id"])
            if id_ in en_cola and (leer_iso(en_cola[id_][2]) or ahora) < limite:
                vencidos.append(it)
                continue
            siguen.add(id_)
            if it.get(ESPERA_INGRESO):
                continue
            anotar.append(x)
            limpio = {k: v for k, v in it.items() if k not in ("_sube", "equipos")}
            if id_ not in en_cola:
                encolar([limpio], ahora)
            cola.filter(id_item=id_).update(json=js.stringify({**limpio, "relleno": True, ESPERA_INGRESO: True}))
        if vencidos:
            _anotar_lista(ahora, "rce_perdido", [{"id": _id(it), "motivo": "ANTES_DEL_INGRESO"} for it in vencidos], vencidos,
                          f"{len(vencidos)} items anteriores al ingreso, sin corregir en {MAX_DIAS_PENDIENTE} dias: ")
        return siguen, anotar

    def cerrar() -> dict:
        with bajo_candado("movil", 30):
            espera = pendientes()  # se relee bajo el candado
            if entregado:
                confirmados = {js.texto(x) for x in js.o(resp.get("recibidos"), [])}
                confirmados |= {js.texto(x["id"]) for x in js.o(resp.get("rechazados"), [])
                                if isinstance(x, dict) and js.verdad(x.get("id"))}
                rech = js.o(resp.get("rechazados"), [])
                siguen, por_anotar = poner_a_esperar(rech, espera)
                cola.filter(pk__in=[pk for pk, it, _ in espera if js.texto(_id(it)) in vistos
                                    and js.texto(_id(it)) in confirmados and js.texto(_id(it)) not in siguen]).delete()
                faltan = [x for x in nuevos if js.verdad(_id(x)) and js.texto(_id(x)) not in confirmados]
                encolar(faltan, ahora)
                rech_real = rechazos_a_anotar(por_anotar, items)
                _anotar_lista(ahora, "rce_rechazo", rech_real, items)
                return {"estado": "entregado", "enviados": len(items), "rechazados": len(rech),
                        "enEspera": len({js.texto(_id(x)) for x in faltan if _id_valido(x)} | siguen)}
            viejas = [(pk, it) for pk, it, creado in espera if (leer_iso(creado) or ahora) < limite]
            agregadas = encolar(nuevos, ahora)
            malos = [{"id": js.texto(_id(x))[:80], "motivo": "ID_INVALIDO"} for x in nuevos
                     if js.verdad(_id(x)) and not _id_valido(x)]
            _anotar_lista(ahora, "rce_rechazo", malos, items)   # no esperan: su único rastro es esta línea
            if viejas:   # Diego copia aquí los registros enteros; siguen guardados en las hojas MOVIL_*
                perdidas = [it for _, it in viejas]
                _anotar_lista(ahora, "rce_perdido", [{"id": _id(it)} for it in perdidas], perdidas,
                              f"{len(viejas)} items con mas de {MAX_DIAS_PENDIENTE} dias sin entregarse: ")
                cola.filter(pk__in=[pk for pk, _ in viejas]).delete()
            return {"estado": "en_espera", "pendientes": len(espera) - len(viejas) + agregadas}

    try:
        return indivisible.todo_o_nada(cerrar, con_candado=False)
    except Ocupado:
        ids_nuevos = [autoria.id_seguro(_id(x)) if isinstance(x, dict) else None for x in nuevos]
        auditoria.registrar(ahora, autoria.marca(autoria.quien_sube()) or autoria.SIN_AUTOR, "rce_sin_candado",
                            js.stringify(ids_nuevos)[:45000])
        return {"estado": "entregado" if entregado else "en_espera"}


def _kaptus():
    """rce.logica.kaptus_acciones (tarea 1.5, otro agente), o None mientras no exista: importación perezosa."""
    try:
        from rce.logica import kaptus_acciones
    except ImportError:
        return None
    return kaptus_acciones


_MARCA_CORRECCIONES = "movil:rce_corr_reciente"  # CacheService «rce_corr_reciente» (60 s): no es dato clínico


_RE_RECIBIDO = re.compile(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})", re.ASCII)


def _hora_del_rce(recibido: str, j: int, por_defecto: str) -> str:
    """La hora en que se hizo en el RCE (`recibido`, «yyyy-MM-dd HH:mm:ss» de Santiago) más `j` ms para desempatar,
    en ISO UTC: el orden importa (anular y luego restaurar). Si no se puede leer, `por_defecto` (la hora del servidor),
    como el try/catch de svc_movil.gs l. 1387-1388."""
    from tens.formato import iso
    m = _RE_RECIBIDO.match(recibido)
    if not m:
        return por_defecto
    try:
        local = datetime(*(int(x) for x in m.groups()), tzinfo=ZoneInfo("America/Santiago"))
    except ValueError:
        return por_defecto
    return iso(local + timedelta(milliseconds=j))


def traer_correcciones_rce(ahora: datetime) -> int:
    """mov_traerCorreccionesRce_(): al inicio de cada lectura incremental, trae las correcciones y anulaciones
    hechas en el RCE (`kaptusCorreccionesEventos`) y las agrega a MOVIL_EVENTOS; devuelve cuántas agregó. Como mucho
    una vez por minuto (la marca se pone ANTES de preguntar); el cursor es la propiedad MOVIL_RCE_CORR_DESDE y avanza
    aunque la corrección se descarte. Si lanza, la lectura sigue igual."""
    ka = _kaptus()
    if ka is None or not activo():
        return 0
    from django.core.cache import cache

    from rce.logica import indivisible, js, repo
    from rce.logica.candado import Ocupado
    from tens.formato import iso

    from rce.api import solo_lectura

    from . import rastro, registros

    # Con las escrituras cerradas (corte) bajar el celular no escribe nada, como GET_BOOT: si agregara los eventos o moviera
    # `MOVIL_RCE_CORR_DESDE`, una lectura impediría repetir el traslado. Al abrir se piden desde el mismo punto.
    if solo_lectura.activo():
        return 0
    # La marca guarda hasta cuándo vale, medido con `ahora` (el reloj del servidor, que las pruebas fijan).
    hasta = cache.get(_MARCA_CORRECCIONES)
    if hasta and ahora < hasta:
        return 0
    cache.set(_MARCA_CORRECCIONES, ahora + timedelta(seconds=60), 120)
    desde = config.propiedad("MOVIL_RCE_CORR_DESDE") or ""
    try:
        resp = ka.correcciones_eventos({"desde": desde}, ahora=ahora)
    except Exception:  # noqa: BLE001 — si el RCE no responde no pasa nada: se pregunta al minuto siguiente
        return 0
    if not isinstance(resp, dict) or resp.get("ok") is not True:
        return 0
    lista = js.o(resp.get("correcciones"), [])
    if not isinstance(lista, list) or not lista:
        return 0
    episodio_de = {js.texto(c.get("id", "")): js.texto(c.get("episodioId", "")) for c in repo.leer("MOVIL_EVENTOS")}
    # 8-dic-2026 (modo edición del RCE): también se corrigen CONTROLES; su episodio sale de MOVIL_CONTROLES (sin pisar
    # el de un evento con el mismo id).
    if any(isinstance(c, dict) and c.get("objeto") == "control" for c in lista):
        for c in repo.leer("MOVIL_CONTROLES"):
            episodio_de.setdefault(js.texto(c.get("id", "")), js.texto(c.get("episodioId", "")))
    momento = iso(ahora)
    nuevos, cursor = [], desde
    for j, c in enumerate(lista[:100]):
        c = c if isinstance(c, dict) else {}
        recibido = js.texto(js.o(c.get("recibido"), ""))
        if js.menor(cursor, recibido):
            cursor = recibido
        ep = episodio_de.get(js.texto(js.o(c.get("corrige"), "")))
        en = js.texto(js.o(c.get("en"), ""))
        if not ep or not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", en):
            continue
        base = re.sub(r"[^A-Za-z0-9_-]", "", js.texto(c.get("id")))[:60]
        comunes = {"motivo": js.texto(js.o(c.get("motivo"), ""))[:200], "origen": "RCE", "hora": en[11:16],
                   "registradoEn": momento, "rutAutor": "rce:" + js.texto(js.o(c.get("firma"), ""))[:8], "comentario": ""}
        # Lo editado en el PC (anular o restaurar un control, restaurar un evento, corregir valores) llega como
        # AJUSTE_RCE (svc_movil.gs l. 1383-1398); la app lo aplica en core/ajustes-rce.ts.
        if c.get("objeto") == "control" or c.get("restaura") is True or js.verdad(c.get("valores")):
            valores = None
            if js.verdad(c.get("valores")):
                try:
                    valores = js.parse(js.texto(c.get("valores")))
                except (ValueError, TypeError, RecursionError):
                    valores = None
                if not isinstance(valores, (dict, list)):
                    continue  # valores ilegibles o que no son objeto: no se manda nada
            ajuste = {"id": "ajus-rce-" + base, "episodioId": ep, "tipo": "AJUSTE_RCE",
                      "objeto": "control" if c.get("objeto") == "control" else "evento",
                      "objetoId": js.texto(c.get("corrige")),
                      "accion": "VALORES" if valores is not None else ("RESTAURA" if c.get("restaura") is True
                                                                       else "ANULA"),
                      **comunes, "registradoEn": _hora_del_rce(recibido, j, momento)}
            if valores is not None:
                ajuste["valores"] = valores
            nuevos.append(ajuste)
            continue
        if c.get("anula") is True:
            nuevos.append({"id": "anul-rce-" + base, "episodioId": ep, "tipo": "ANULACION_EVENTO",
                           "anulaId": js.texto(c.get("corrige")), **comunes})
            continue
        local = datetime.strptime(en, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/Santiago"))
        nuevos.append({"id": "corr-rce-" + base, "episodioId": ep, "tipo": "CORRECCION_EVENTO",
                       "corrigeId": js.texto(c.get("corrige")), "en": iso(local), **comunes})
    def guardar():
        agregados: list = []
        registros.agregar_registros("MOVIL_EVENTOS", nuevos, agregados)
        rastro.anotar(ahora, rastro.CORRECCIONES, {"eventos": agregados}, quien=js.texto)
        if cursor:
            config.fijar_propiedad("MOVIL_RCE_CORR_DESDE", cursor, ahora)

    try:
        indivisible.todo_o_nada(guardar, espera_s=10)   # sin su línea no bajan: se vuelven a pedir al minuto
    except Ocupado:
        return 0
    return len(nuevos)


# ---------------------------------------------------------------------------
# Acciones sueltas del enlace (svc_kaptus.gs → rce.logica.kaptus_acciones). Cada una recibe el cuerpo que hoy arma
# svc_movil, sin `token`. Mientras kaptus_acciones no exista, responden ENLACE_APAGADO.
# ---------------------------------------------------------------------------

def _llamar(nombre: str, cuerpo: dict, ahora: datetime) -> "dict | None":
    ka = _kaptus()
    if ka is None:
        return dict(_APAGADO)
    return getattr(ka, nombre)(cuerpo, ahora=ahora)


def historias_entrega(camas: list, ahora: datetime) -> "dict | None":
    """kaptusHistoriasEntrega({camas}) → {ok, historias, pacientes, censo, enlaces?}."""
    return _llamar("historias_entrega", {"camas": camas}, ahora)


def examenes(pid: str, ahora: datetime) -> "dict | None":
    """kaptusExamenes({pid}) → {ok, tomas}."""
    return _llamar("examenes", {"pid": pid}, ahora)


def inventario_equipos(ahora: datetime) -> "dict | None":
    """kaptusInventarioEquipos() → {ok, equipos}."""
    return _llamar("inventario_equipos", {}, ahora)


def ubicar_equipos(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusUbicarEquipos({autor, firma, movimientos}) → {ok, movidos, avisos}."""
    return _llamar("ubicar_equipos", cuerpo, ahora)


def ingreso_kaptus(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusIngreso({autor, cama, ts, via, …, firma?}) → {ok, estado, pid, paciente, avisos}."""
    return _llamar("ingreso", cuerpo, ahora)


def egreso_kaptus(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusEgreso({autor, cama, pid, destino, firma?}) → {ok, estado}."""
    return _llamar("egreso", cuerpo, ahora)


def alta_equipo(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusAltaEquipo({autor, nombre, categoria, modelo, firma?}) → {ok, estado, equipo, ubicacion}."""
    return _llamar("alta_equipo", cuerpo, ahora)


def ficha_equipo(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusFichaEquipo({autor, equipo, confirmar, serie?, firma?}) → {ok, equipo, serie, confirmado}."""
    return _llamar("ficha_equipo", cuerpo, ahora)


def mis_camas(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusMisCamas({autor, firma, camas}) → {ok, firma, turno, camas}."""
    return _llamar("mis_camas", cuerpo, ahora)


def guardar_historia(cuerpo: dict, ahora: datetime) -> "dict | None":
    """kaptusGuardarHistoria({autor, firma, cama, texto}) → {ok, cama, texto, firma, fecha}."""
    return _llamar("guardar_historia", cuerpo, ahora)
