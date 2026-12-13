"""Corredor de paridad del bloque 1: repite contra Django cada escenario de `servidor/paridad/movil/escenarios/` y
compara con lo que grabó el oráculo (el código de Diego en Node, `scripts/movil-oraculo.cjs`).

Uso: `esc, grab = cargar(nombre)`; `with corrida(esc, ajustes) as ctx:` `sembrar(ctx)`, `ejecutar(ctx, cliente)`,
`volcar_final(ctx, cliente)`, y `comparar(grabado, obtenido, diferencias)`.

Las reglas con que una cosa de Apps Script equivale a otra de Django están en `REGLAS` (nombre → motivo) y se
aplican aquí, a la vista; las diferencias de un escenario puntual, en `servidor/paridad/movil/diferencias.json`."""
import copy
import hashlib
import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.contrib.auth.hashers import check_password, make_password
from django.db import OperationalError

from movil import auditoria_admin, editor, rastro
from movil.models import Credencial
from rce import esquema
from rce.logica import autoria, candado, ids, js, repo
from rce.traslado.conversion import es_vacia
from tens import reloj

CARPETA = Path(__file__).resolve().parents[2] / "paridad" / "movil"
ZONA = ZoneInfo("America/Santiago")
HOJAS_MOVIL = ("MOVIL_EPISODIOS", "MOVIL_CONTROLES", "MOVIL_EVENTOS", "MOVIL_APK", "MOVIL_REFERENCIA",
               "MOVIL_USUARIOS", "MOVIL_AUDITORIA", "MOVIL_PENDIENTES_RCE")
HOJAS_RCE = ("KAPTUS_CONTROLES", "KAPTUS_EVENTOS", "CAMAS_ESTADO", "ARCHIVO_PACIENTES", "VENTILADORES",
             "MOVIMIENTOS_VM", "CHECK_EQUIPOS", "AUDIT_LOG")
# Propiedades del script que en Django son ajustes del .env (o no existen): no se comparan como propiedades.
PROPIEDADES_LLAVE = {"MOVIL_APP_TOKEN_HASH": "MOVIL_LLAVE_HASH", "MOVIL_STATION_TOKEN_HASH": "MOVIL_LLAVE_ESTACION_HASH"}
PROPIEDADES_LEGADAS = {"MOVIL_APP_TOKEN": "MOVIL_LLAVE_HASH", "MOVIL_STATION_TOKEN": "MOVIL_LLAVE_ESTACION_HASH"}

REGLAS = {
    "llaves_en_el_env": "MOVIL_APP_TOKEN_HASH / MOVIL_STATION_TOKEN_HASH (o las legadas en claro, por su SHA-256) son "
                        "MOVIL_LLAVE_HASH / MOVIL_LLAVE_ESTACION_HASH del .env; MOVIL_PIN_PEPPER es MOVIL_PIMIENTA.",
    "registro_de_llaves_es_cargar_el_env": "un registrarLlaves/registrarEstacion que el oráculo acepta equivale a que "
                                           "Manuel cargue esa huella en el .env: el corredor la aplica tras el paso "
                                           "(Django responde REGISTRO_CERRADO, diferencia declarada).",
    "enlace_sin_llave": "sin KAPTUS_SERVIDOR_TOKEN el enlace está apagado: en Django, CONFIG KAPTUS_ENLACE_ACTIVO "
                        "vale TRUE solo si el escenario lo enciende Y tiene esa propiedad.",
    "secretos_no_son_propiedades": "en `final.propiedades` solo se comparan las propiedades de datos "
                                   "(esquema.propiedad_se_traslada); llaves, pimientas, Pulse y el registro de llaves no.",
    "pin_en_credencial": "sal/hashPin de MOVIL_USUARIOS se comparan como «tiene PIN y cuál de los del escenario»: en "
                         "Django salen de movil.Credencial.",
    "login_con_sesion": "un login correcto de Django trae además `sesion` y `vence`: se quitan antes de comparar.",
    "error_interno_sin_detalle": "el `detalle` de ERROR_INTERNO del oráculo no se compara (Django no lo devuelve).",
    "editor_sin_equivalente": "mov_abrirRegistroLlaves no existe en Django (el registro está cerrado): el paso responde "
                              "igual que el oráculo y no hace nada.",
    "hoja_movil_ausente": "una hoja MOVIL_* que el escenario no crea (sinHojasMovil) existe siempre en Django: no se "
                          "compara su volcado.",
    "ids_al_azar": "uuid y uid de Django salen de un generador IDSIMnnnnZ y se enmascaran como «id», igual que el oráculo.",
    "config_sembrada": "la hoja CONFIG real trae las filas que siembra Diego (_sembrar): KAPTUS_NOMBRES_CELULAR y "
                       "KAPTUS_RUT_CELULAR en TRUE salvo que el escenario las cambie. El simulador no las tiene y "
                       "usa el mismo TRUE por defecto; Django sin la fila las da por apagadas (decisión 5).",
    "json_ralo_del_simulador": "en las hojas del RCE, una columna *_JSON se compara leída y sin sus valores vacíos: "
                               "el simulador de Diego guarda las filas ralas (solo las claves escritas) y la planilla "
                               "real y Django tienen todas las columnas (p. ej. la foto de la cama en DESEGRESO_JSON).",
    "primer_pin_libre": "el oráculo deja definir el primer PIN a quien tenga la llave de la app: la corrida usa "
                        "MOVIL_PRIMER_PIN=libre (en Django el valor por defecto es `temporal`, revisión G2).",
    "limite_de_peticiones": "el oráculo no limita peticiones por origen: la corrida sube MOVIL_LIMITE_PETICIONES_ORIGEN "
                            "a un millón por minuto (revisión M3).",
    "reloj_fijo": "dentro de un paso la hora es fija (tens.reloj.ahora devuelve la hora del escenario), como el SIM.",
    "admin_de_0b22283": "las grabaciones de 499358a no traen la columna «admin» de la dotación (llegó el 9-dic-2026): "
                        "si la grabación no la trae, Django tiene que dar ahí exactamente falso (dotación) o vacío "
                        "(MOVIL_USUARIOS) y se quita antes de comparar; cualquier otro valor se ve.",
    "residente_y_reasignados_de_0b22283": "la grabación del turno de meta7 es de 499358a y no trae `residente` en el "
                                          "censo ni `reasignados` en la descarga (0b22283, tanda 3): si falta, Django "
                                          "tiene que dar ahí exactamente \"\" o [] y se quita antes de comparar.",
    "lineas_con_autor_y_paciente": "Django anota lo del celular con su autor, cama y paciente (diferencia 40): antes de "
                                   "comparar se quita lo agregado, exigiendo que esté el autor, y las líneas que Diego no "
                                   "tiene. El contenido lo fijan test_bitacora_autor.py (aquí y en rce/api/pruebas).",
    "pase_al_azar": "el pase del login es azar en los dos lados («id»«id» en el oráculo, 64 hex en Django): si los dos "
                    "lo traen se compara solo que exista; `paseVence` sí se compara. Los pasos que lo usan lo piden "
                    "con el marcador \"@pase:<correo>\" (el último pase que recibió ese correo en la corrida).",
}

_ID = re.compile(r"IDSIM\d{4,}Z")
_AUD = re.compile(r"\bAUD_\d{10,}_[0-9A-Z]*")


class IdsSim(ids.Azar):
    """Ids como los del simulador de Diego (IDSIM0001Z…), para enmascararlos con la misma regla."""

    def __init__(self):
        self.n = 0

    def _sig(self):
        self.n += 1
        return f"IDSIM{self.n:04d}Z"

    def uuid(self):
        return self._sig()

    def letras(self, n):
        return self._sig()


# ---------------------------------------------------------------------------
# Escenarios
# ---------------------------------------------------------------------------

def _leer(carpeta: str, nombre: str) -> dict:
    return json.loads((CARPETA / carpeta / f"{nombre}.json").read_text(encoding="utf-8"))


def _fusionar(base: dict, hijo: dict) -> dict:
    """Herencia como el grabador: config/propiedades/llaves por clave; siembra concatenando por hoja; pasos de la
    base primero; el resto, el del hijo."""
    out = copy.deepcopy(base)
    for k, v in hijo.items():
        if k in ("config", "propiedades", "llaves", "llavesBajada"):
            out[k] = {**out.get(k, {}), **v}
        elif k == "siembra":
            s = out.setdefault("siembra", {})
            for hoja, filas in v.items():
                s[hoja] = s.get(hoja, []) + filas
        elif k == "pasos":
            out["pasos"] = out.get("pasos", []) + v
        else:
            out[k] = v
    return out


def cargar(nombre: str) -> tuple:
    esc = _leer("escenarios", nombre)
    while esc.get("hereda"):
        base = _leer("escenarios", esc.pop("hereda"))
        esc = _fusionar(base, esc)
    return esc, _leer("grabaciones", nombre)


def nombres() -> list:
    return sorted(p.stem for p in (CARPETA / "escenarios").glob("[0-9]*.json"))


def grabaciones() -> list:
    return sorted(p.stem for p in (CARPETA / "grabaciones").glob("*.json"))


def diferencias(nombre: str) -> list:
    archivo = CARPETA / "diferencias.json"
    return json.loads(archivo.read_text(encoding="utf-8")).get(nombre, []) if archivo.exists() else []


# ---------------------------------------------------------------------------
# Corrida
# ---------------------------------------------------------------------------

class Ctx:
    def __init__(self, esc, ajustes):
        self.esc, self.ajustes = esc, ajustes
        self.llaves = dict(esc.get("llaves", {}))
        self.reloj = {"fecha": "2026-07-01", "hora": "10:00", **(esc.get("reloj") or {})}
        self.config = {"NUM_CAMAS": "12", "KAPTUS_NOMBRES_CELULAR": "TRUE", "KAPTUS_RUT_CELULAR": "TRUE",
                       **esc.get("config", {})}
        self.token_enlace = False
        self.fallas, self.intentos = set(), 0
        self.props_llave = {}
        self.acepto_registro = False
        self.pases = {}   # regla pase_al_azar: correo → último pase recibido en un login

    def ahora(self) -> datetime:
        hora = self.reloj["hora"] + (":00" if len(self.reloj["hora"]) == 5 else "")
        return datetime.fromisoformat(f"{self.reloj['fecha']}T{hora}").replace(tzinfo=ZONA)


@contextmanager
def corrida(esc: dict, ajustes):
    """Reloj fijo, ids del simulador y candado con fallas inyectables durante la corrida."""
    ctx = Ctx(esc, ajustes)
    ajustes.MOVIL_PRIMER_PIN = "libre"  # regla primer_pin_libre
    ajustes.MOVIL_LIMITE_PETICIONES_ORIGEN = (10 ** 6, timedelta(minutes=1))  # regla limite_de_peticiones
    ahora_real, tomar_real = reloj.ahora, candado._tomar

    def tomar(nombre, espera_s):
        ctx.intentos += 1
        if ctx.intentos in ctx.fallas:
            raise OperationalError("database is locked")
        return tomar_real(nombre, espera_s)

    from django.core.cache import cache
    cache.clear()  # la marca de 60 s de las correcciones del RCE no pasa de una corrida a otra
    reloj.ahora = lambda: ctx.ahora()
    candado._tomar = tomar
    ids.fijar(IdsSim())
    try:
        yield ctx
    finally:
        reloj.ahora, candado._tomar = ahora_real, tomar_real
        ids.fijar(None)


def sustituir(v, ctx: Ctx):
    if isinstance(v, list):
        return [sustituir(x, ctx) for x in v]
    if isinstance(v, dict):
        if "@repetir" in v:
            plantilla = json.dumps(v["plantilla"], ensure_ascii=False)
            return [sustituir(json.loads(plantilla.replace("{n}", f"{i:04d}")), ctx) for i in range(1, v["@repetir"] + 1)]
        return {k: sustituir(x, ctx) for k, x in v.items()}
    if not isinstance(v, str) or not v.startswith("@"):
        return v
    if m := re.fullmatch(r"@huella:([A-Za-z0-9_]+)", v):
        return hashlib.sha256(ctx.llaves.get(m[1], "").encode()).hexdigest()
    if m := re.fullmatch(r"@pidCama:(\d+)", v):
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", m[1]) or {}
        return js.texto(cama.get("PATIENT_ID", ""))
    if m := re.fullmatch(r"@largo:(\d+)", v):
        return "x" * int(m[1])
    if m := re.fullmatch(r"@pase:(.+)", v):
        return ctx.pases.get(m[1].strip().lower(), "")
    if (m := re.fullmatch(r"@([A-Za-z0-9_]+)", v)) and m[1] in ctx.llaves:
        return ctx.llaves[m[1]]
    return v


def _escribir_config(ctx: Ctx) -> None:
    """La hoja CONFIG de Django = la del oráculo, con la regla `enlace_sin_llave`."""
    repo.borrar_filas("CONFIG", [f for f, _ in repo.leer_con_fila("CONFIG")])
    valores = dict(ctx.config)
    if js.recortar(valores.get("KAPTUS_ENLACE_ACTIVO", "FALSE")).upper() == "TRUE" and not ctx.token_enlace:
        valores["KAPTUS_ENLACE_ACTIVO"] = "FALSE"
    for clave, valor in valores.items():
        repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor})


def _propiedades(props: dict, ctx: Ctx) -> None:
    from rce.logica import config
    for clave, valor in props.items():
        valor = None if valor is None else sustituir(valor, ctx)
        if clave in PROPIEDADES_LLAVE or clave in PROPIEDADES_LEGADAS:
            ctx.props_llave[clave] = valor
        elif clave == "MOVIL_PIN_PEPPER":
            ctx.ajustes.MOVIL_PIMIENTA = valor or ""
        elif clave == "KAPTUS_SERVIDOR_TOKEN":
            ctx.token_enlace = bool(valor)
        elif esquema.propiedad_se_traslada(clave):
            if valor is None:
                config.borrar_propiedad(clave)
            else:
                config.fijar_propiedad(clave, valor, ctx.ahora())
    _aplicar_llaves(ctx)
    _escribir_config(ctx)


def _aplicar_llaves(ctx: Ctx) -> None:
    """Regla llaves_en_el_env: la huella; si no hay, la de la llave legada en claro (como mov_tokenValido)."""
    for huella, legada in (("MOVIL_APP_TOKEN_HASH", "MOVIL_APP_TOKEN"), ("MOVIL_STATION_TOKEN_HASH", "MOVIL_STATION_TOKEN")):
        valor = ctx.props_llave.get(huella)
        if not valor and ctx.props_llave.get(legada):
            valor = hashlib.sha256(ctx.props_llave[legada].encode()).hexdigest()
        setattr(ctx.ajustes, PROPIEDADES_LLAVE[huella], (valor or "").lower())


def _sembrar_filas(siembra: dict, ctx: Ctx) -> None:
    for hoja, filas in (siembra or {}).items():
        for f in filas:
            f = dict(f)
            if hoja == "MOVIL_USUARIOS" and "pin" in f:
                pin = js.texto(f.pop("pin"))
                Credencial.objects.update_or_create(
                    correo=js.recortar(js.texto(f.get("correo", ""))).lower(),
                    defaults={"pin_hash": make_password(pin + ctx.ajustes.MOVIL_PIMIENTA)})
            if hoja.startswith("MOVIL_") and "registro" in f:
                r = f["registro"]
                f = {"id": r.get("id"), "episodioId": js.o(r.get("episodioId"), ""),
                     "registradoEn": js.o(r.get("registradoEn"), ""), "json": js.stringify(r)}
            for col in ("json", "dato"):
                if isinstance(f.get(col), (dict, list)):
                    f[col] = js.stringify(f[col])
            if hoja == "CAMAS_ESTADO":
                fila = repo.buscar_fila(hoja, "ID_CAMA", f.get("ID_CAMA"))
                if fila is not None:
                    repo.escribir_fila(hoja, fila, {**repo.leer_fila(hoja, fila), **f})
                    continue
            repo.insertar(hoja, {k: v for k, v in f.items() if not es_vacia(v)})


def sembrar(ctx: Ctx) -> None:
    esc = ctx.esc
    ctx.ajustes.MOVIL_LLAVE_HASH = ""
    ctx.ajustes.MOVIL_LLAVE_ESTACION_HASH = ""
    ctx.ajustes.MOVIL_PIMIENTA = ""
    ctx.ajustes.MOVIL_EXIGIR_SESION = False
    ctx.ajustes.MOVIL_SIN_LLAVE = False
    for i in range(1, (esc.get("camas") or int(ctx.config["NUM_CAMAS"])) + 1):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    _propiedades(esc.get("propiedades", {}), ctx)
    _sembrar_filas(esc.get("siembra"), ctx)
    ctx.inicial = {h: repo.leer(h) for h in esquema.hojas() if h not in HOJAS_RCE and h != "CONFIG" and not h.startswith("MOVIL_")}


def _post(cliente, texto: str) -> dict:
    return cliente.post("/movil/exec", data=texto, content_type="text/plain;charset=utf-8").json()


def _get(cliente, parametros: dict) -> dict:
    return cliente.get("/movil/exec", {k: js.texto(v) for k, v in parametros.items()}).json()


def ejecutar_paso(paso: dict, ctx: Ctx, cliente):
    if paso.get("reloj"):
        ctx.reloj.update(paso["reloj"])
    ctx.intentos, ctx.fallas = 0, set(paso.get("candadoFalla", []))
    try:
        if "sembrar" in paso:
            _sembrar_filas(paso["sembrar"], ctx)
            return {"_sembrado": list(paso["sembrar"])}
        if "config" in paso:
            ctx.config.update(paso["config"])
            _escribir_config(ctx)
            return {"_config": paso["config"]}
        if "propiedades" in paso:
            _propiedades(paso["propiedades"], ctx)
            return {"_propiedades": list(paso["propiedades"])}
        if "editor" in paso:
            if paso["editor"] == "mov_limpiarTodoCONFIRMAR":
                return {"_editor": paso["editor"], "devuelve": editor.limpiar_todo(ctx.ahora())}
            if paso["editor"] == "mov_reenviarPendientesRce":
                from movil import enlace
                enlace.reenviar_al_rce([], ctx.ahora())  # mov_reenviarPendientesRce no devuelve nada
                return {"_editor": paso["editor"], "devuelve": None}
            return {"_editor": paso["editor"], "devuelve": None}  # regla editor_sin_equivalente
        if "postCrudo" in paso:
            return _post(cliente, js.texto(paso["postCrudo"]))
        if "post" in paso:
            cuerpo = sustituir(paso["post"], ctx)
            r = _post(cliente, js.stringify(cuerpo))
            _registro_es_env(cuerpo, ctx)
            if isinstance(cuerpo, dict) and cuerpo.get("accion") == "login" and isinstance(r.get("pase"), str):
                ctx.pases[js.recortar(js.texto(r.get("correo", ""))).lower()] = r["pase"]
            return r
        if "get" in paso:
            return _get(cliente, sustituir(paso["get"], ctx))
        raise ValueError("paso sin acción")
    finally:
        ctx.fallas = set()


def _registro_es_env(cuerpo, ctx: Ctx) -> None:
    """Regla `registro_de_llaves_es_cargar_el_env`: si el paso grabado lo aceptó, se carga la huella en el .env."""
    if not isinstance(cuerpo, dict) or not ctx.acepto_registro:
        return
    if cuerpo.get("accion") == "registrarLlaves":
        app, est = cuerpo.get("huellaApp"), cuerpo.get("huellaEstacion")
    elif cuerpo.get("accion") == "registrarEstacion":
        app, est = None, cuerpo.get("huella")
    else:
        return
    if app:
        ctx.props_llave["MOVIL_APP_TOKEN_HASH"] = app
    if est:
        ctx.props_llave["MOVIL_STATION_TOKEN_HASH"] = est
    _aplicar_llaves(ctx)


def ejecutar(ctx: Ctx, cliente, grabados: "list | None" = None) -> list:
    respuestas = []
    for i, paso in enumerate(ctx.esc.get("pasos", [])):
        ctx.acepto_registro = bool(grabados and grabados[i].get("respuesta", {}).get("ok") is True)
        respuestas.append(ejecutar_paso(paso, ctx, cliente))
    return respuestas


# ---------------------------------------------------------------------------
# Final
# ---------------------------------------------------------------------------

def _volcar_rce(hoja: str) -> list:
    columnas = [c.nombre for c in esquema.hoja(hoja).columnas]
    return [{c: celdas.get(c, "") for c in columnas} for celdas in repo.leer(hoja)]


def _pines(esc: dict) -> list:
    pines = [js.texto(u["pin"]) for u in esc.get("siembra", {}).get("MOVIL_USUARIOS", []) if "pin" in u]
    for p in esc.get("pasos", []):
        c = p.get("post") if isinstance(p.get("post"), dict) else {}
        pines += [c[k] for k in ("pin", "pinNuevo", "pinActual") if isinstance(c.get(k), str)]
    return list(dict.fromkeys(pines))


def _volcar_movil(hoja: str, ctx: Ctx):
    if hoja == "MOVIL_PENDIENTES_RCE":  # la cola vive en rce.PendienteRce (no es hoja del esquema)
        from rce.models import PendienteRce
        return [{"id": i, "creado": c, "json": j} for i, c, j in
                PendienteRce.objects.using("rce").order_by("id").values_list("id_item", "creado", "json")]
    columnas = [c.nombre for c in esquema.hoja(hoja).columnas]   # admin: regla admin_de_0b22283 si la grabación no la trae
    filas = repo.leer(hoja)
    if hoja != "MOVIL_USUARIOS":
        return [{c: celdas.get(c, "") for c in columnas} for celdas in filas]
    salida = []
    for celdas in filas:
        o = {c: celdas.get(c, "") for c in columnas}
        cred = Credencial.objects.filter(correo=js.recortar(js.texto(celdas.get("correo", ""))).lower()).first()
        if cred and cred.pin_hash:  # regla pin_en_credencial
            pin = next((p for p in _pines(ctx.esc) if check_password(p + ctx.ajustes.MOVIL_PIMIENTA, cred.pin_hash)), None)
            o["sal"], o["hashPin"] = "«sal»", (f"«hash:{pin}»" if pin is not None else "«hash»")
        salida.append(o)
    return salida


def volcar_final(ctx: Ctx, cliente) -> dict:
    from rce.models import PropiedadScript
    esc = ctx.esc
    lb = {"app": "app", "estacion": "estacion", **esc.get("llavesBajada", {})}
    app, est = ctx.llaves.get(lb["app"], ""), ctx.llaves.get(lb["estacion"], "")
    camas = [n for n in (js.entero(c) for _, c in repo.columna("CAMAS_ESTADO", "ID_CAMA")) if n and n > 0]
    ctx.intentos, ctx.fallas = 0, set()
    bajada = {
        "leer": _get(cliente, {"token": app, "desde": ""}),
        "dotacion": _get(cliente, {"token": app, "recurso": "dotacion"}),
        "historias": _post(cliente, js.stringify({"accion": "historias", "token": app, "camas": camas})),
        "inventario": _post(cliente, js.stringify({"accion": "inventario", "token": app})),
        "referencia": _get(cliente, {"token": est, "recurso": "referencia"}),
    }
    hojas = {h: _volcar_movil(h, ctx) for h in HOJAS_MOVIL}
    hojas.update({h: _volcar_rce(h) for h in HOJAS_RCE})
    # Como el grabador: además, toda otra hoja del RCE que cambió durante el escenario (p. ej. TIMELINE).
    hojas.update({h: _volcar_rce(h) for h, antes in sorted(ctx.inicial.items()) if repo.leer(h) != antes})
    iniciales = {k: sustituir(v, ctx) for k, v in esc.get("propiedades", {}).items() if esquema.propiedad_se_traslada(k)}
    actuales = dict(PropiedadScript.objects.using("rce").values_list("clave", "valor"))
    propiedades = {k: actuales.get(k) for k in sorted(set(iniciales) | set(actuales)) if actuales.get(k) != iniciales.get(k)}
    return {"hojas": lineas_como_diego(hojas), "propiedades": propiedades, "vistaRce": vista_rce(ctx), "bajada": bajada}


def vista_rce(ctx: Ctx) -> "dict | None":
    """Lo que mostraría el RCE (como `vistaRce` del grabador), con las lecturas de rce.logica.kaptus_lote."""
    try:
        from rce.logica import kaptus_lote
    except ImportError:
        return None
    from rce.logica import config, fechas
    pids = []

    def agrega(p):
        p = js.texto(js.o(p, ""))
        if p and p not in pids:
            pids.append(p)

    for c in repo.leer("CAMAS_ESTADO"):
        if config.es_verdadero(c.get("OCUPADA")):
            agrega(c.get("PATIENT_ID"))
    controles = repo.leer("KAPTUS_CONTROLES")
    for hoja in ("KAPTUS_CONTROLES", "KAPTUS_EVENTOS", "ARCHIVO_PACIENTES"):
        for f in (controles if hoja == "KAPTUS_CONTROLES" else repo.leer(hoja)):
            agrega(f.get("PATIENT_ID"))
    ahora = ctx.ahora()
    tk_ahora = fechas.turno_logico(fechas.hoy(ahora), fechas.hora(ahora))["TURNO_KEY"]
    por_episodio = []
    for pid in pids:
        tks = []
        for f in controles:
            tk = js.texto(f.get("TURNO_KEY", ""))
            if js.texto(f.get("PATIENT_ID", "")) == pid and tk not in tks:
                tks.append(tk)
        if tk_ahora not in tks:
            tks.append(tk_ahora)
        por_episodio.append({"pid": pid, "controles": kaptus_lote.controles_de_episodio(pid),
                             "eventos": kaptus_lote.eventos_de_episodio(pid),
                             "controlesDelTurno": {tk: kaptus_lote.controles_del_turno(pid, tk) for tk in sorted(tks)}})
    return {"turnoActual": tk_ahora, "porEpisodio": por_episodio}


# ---------------------------------------------------------------------------
# Comparación
# ---------------------------------------------------------------------------

def enmascarar(v):
    """Regla ids_al_azar, del lado Django: `uid()` de Django es PREFIJO_<ms>_IDSIMnnnnZ y el del simulador
    PREFIJO_IDSIMnnnnZ (AUDIT_LOG: AUD_<ms>_<azar> en los dos, todo «id»)."""
    texto = _AUD.sub("«id»", json.dumps(v, ensure_ascii=False))
    texto = re.sub(r"_\d{10,}_(IDSIM\d{4,}Z)", r"_\1", texto)
    return json.loads(_ID.sub("«id»", texto))


def _dice_autor(x) -> bool:
    return "@" in x or x in (autoria.SIN_AUTOR, autoria.VARIOS, "estacion")


def lineas_como_diego(hojas: dict) -> dict:
    """Regla lineas_con_autor_y_paciente, sobre las hojas de Django."""
    salida = dict(hojas)
    if "AUDIT_LOG" in hojas:
        salida["AUDIT_LOG"] = filas = []
        for f in hojas["AUDIT_LOG"]:
            if f["ACCION"] in auditoria_admin.RUTINA_RCE:
                continue
            if autoria.CORTE in f.get("RESUMEN", ""):
                assert _dice_autor(f["USUARIO_EMAIL"]), f
                f = {**f, "USUARIO_EMAIL": "pulse", "FIRMA": "KAPTUS", "ID_ENTIDAD": "", "PATIENT_ID": "",
                     "RESUMEN": f["RESUMEN"].split(autoria.CORTE)[0]}
            filas.append(f)
    if "MOVIL_AUDITORIA" in hojas:
        salida["MOVIL_AUDITORIA"] = filas = []
        for f in hojas["MOVIL_AUDITORIA"]:
            accion, detalle = f["accion"], f.get("detalle", "")
            if accion in rastro.RUTINA:
                continue
            if accion in ("rce_rechazo", "rce_perdido", "rce_sin_candado", "referencia_guardada", "referencia_purgada"):
                f = {**f, "usuario": ""}
            if accion in ("rce_rechazo", "rce_perdido"):
                i = detalle.index("[")
                lista = json.loads(detalle[i:])
                assert all(_dice_autor(x["autor"]) for x in lista), f
                f["detalle"] = detalle[:i] + js.stringify(
                    [{k: v for k, v in x.items() if k not in ("autor", "pid", "subio")} for x in lista])
            elif accion.startswith(("referencia_", "pauta_")):
                f = {**f, "detalle": re.split(" · (?:ids:|cama|paciente) ", detalle)[0]}
            filas.append(f)
    return salida


def admin_de_version(grabado, obtenido) -> None:
    """Regla admin_de_0b22283: recorre los dos a la par y, en cada entrada de la dotación (dict con `correo`) que la
    grabación trae sin `admin`, quita el `admin` de Django si es exactamente False o "" (en el lugar)."""
    if isinstance(grabado, dict) and isinstance(obtenido, dict):
        v = obtenido.get("admin")
        if "correo" in grabado and "admin" not in grabado and (v is False or v == ""):
            obtenido.pop("admin")
        # Regla residente_y_reasignados_de_0b22283 (solo la grabación de meta7, de 499358a): una cama ocupada del censo
        # sin `residente` y una descarga sin `reasignados` aceptan en Django exactamente "" y [] (nada más).
        if "ocupada" in grabado and "residente" not in grabado and obtenido.get("residente") == "":
            obtenido.pop("residente")
        if "borrados" in grabado and "reasignados" not in grabado and obtenido.get("reasignados") == []:
            obtenido.pop("reasignados")
        for k, v in grabado.items():
            if k in obtenido:
                admin_de_version(v, obtenido[k])
    elif isinstance(grabado, list) and isinstance(obtenido, list):
        for g, o in zip(grabado, obtenido):
            admin_de_version(g, o)


def normalizar_respuesta(grabada, obtenida) -> tuple:
    """Reglas login_con_sesion, pase_al_azar, admin_de_0b22283 y error_interno_sin_detalle."""
    g, o = copy.deepcopy(grabada), copy.deepcopy(obtenida)
    if isinstance(g, dict) and isinstance(o, dict) and isinstance(g.get("pase"), str) and isinstance(o.get("pase"), str):
        o["pase"] = g["pase"]
    admin_de_version(g, o)
    if isinstance(g, dict) and g.get("error") == "ERROR_INTERNO":
        g.pop("detalle", None)
    if isinstance(o, dict) and isinstance(g, dict) and o.get("ok") is True and "sesion" in o and "sesion" not in g:
        o.pop("sesion", None)
        o.pop("vence", None)
    return g, enmascarar(o)


def _sin_vacios(v):
    if isinstance(v, dict):
        return {k: _sin_vacios(x) for k, x in v.items() if x not in ("", None)}
    if isinstance(v, list):
        return [_sin_vacios(x) for x in v]
    return v


def json_ralo(hojas: dict) -> dict:
    """Regla json_ralo_del_simulador, aplicada a los dos lados."""
    salida = {}
    for hoja, filas in hojas.items():
        if hoja.startswith("MOVIL_") or not isinstance(filas, list):
            salida[hoja] = filas
            continue
        nuevas = []
        for f in filas:
            f = dict(f)
            for col, val in f.items():
                if col.endswith("_JSON") and isinstance(val, str) and val[:1] in "{[":
                    try:
                        f[col] = _sin_vacios(json.loads(val))
                    except ValueError:
                        pass
            nuevas.append(f)
        salida[hoja] = nuevas
    return salida


def _iguales(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


def _dif(a, b, ruta: str, out: list) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                out.append((f"{ruta}.{k}" if ruta else k, a.get(k, "<falta>"), b.get(k, "<falta>")))
            else:
                _dif(a[k], b[k], f"{ruta}.{k}" if ruta else k, out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append((f"{ruta}.length", len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            _dif(x, y, f"{ruta}[{i}]", out)
    elif not _iguales(a, b):
        out.append((ruta, a, b))


def _valor(v, ruta: str):
    for parte in re.findall(r"[^.\[\]]+|\[\d+\]", ruta):
        if parte.startswith("["):
            v = v[int(parte[1:-1])] if isinstance(v, list) and int(parte[1:-1]) < len(v) else None
        else:
            v = v.get(parte) if isinstance(v, dict) else None
    return v


def comparar(grabado, obtenido, declaradas=(), paso=None) -> list:
    """Diferencias no declaradas, como textos legibles. `declaradas`: [{paso, ruta, motivo, esperadoDjango?}]; una
    declaración cubre su ruta y todo lo que cuelga de ella (`ruta: ""` = la respuesta entera)."""
    crudas = []
    _dif(grabado, obtenido, "", crudas)
    vistas = [d for d in declaradas if d.get("paso") == paso]
    salida = []
    for ruta, a, b in crudas:
        d = next((d for d in vistas if ruta == d["ruta"] or ruta.startswith(d["ruta"] + ".") or
                  ruta.startswith(d["ruta"] + "[") or d["ruta"] == ""), None)
        if d is not None and ("esperadoDjango" not in d or _iguales_prof(_valor(obtenido, d["ruta"]) if d["ruta"] else
                                                                         obtenido, d["esperadoDjango"])):
            continue
        salida.append(f"paso {paso} · {ruta or '(raíz)'}: oráculo {json.dumps(a, ensure_ascii=False)[:160]} ≠ "
                      f"Django {json.dumps(b, ensure_ascii=False)[:160]}")
    return salida


def _iguales_prof(a, b) -> bool:
    out = []
    _dif(a, b, "", out)
    return not out
