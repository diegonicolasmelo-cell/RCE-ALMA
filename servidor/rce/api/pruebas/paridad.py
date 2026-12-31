"""Corredor de paridad del bloque 2 (pantalla del RCE): repite contra `POST /rce/api` cada escenario de
`servidor/paridad/rce/<familia>/escenarios/` y compara con lo que grabó el oráculo (`scripts/rce-oraculo.cjs`).

Reutiliza la comparación del bloque 1 (`movil.pruebas.paridad`: `comparar`, `enmascarar`, `IdsSim`). Las reglas con que
una cosa del simulador equivale a otra de Django están en `REGLAS`; las diferencias de un escenario, en
`servidor/paridad/rce/<familia>/diferencias.json`."""
import copy
import json
import re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from movil import ingreso
from movil.pruebas import paridad as p1
from rce import esquema
from rce.logica import config, ids, js, repo
from rce.traslado.conversion import es_vacia
from tens import reloj

_COORD = re.compile(r"^«coord:(\d+)»$")
_DATO = re.compile(r"^«dato:(\d+):([A-Za-z_]+)»$")
BASE = Path(__file__).resolve().parents[3] / "paridad" / "rce"
ZONA = ZoneInfo("America/Santiago")
HOJAS_SIEMPRE = ("AUDIT_LOG", "NOTIFICACIONES")
CONFIG_BASE = {"NUM_CAMAS": "12", "AUTH_DEV_MODE": "FALSE", "OAUTH_CLIENT_ID": "cliente-inventado.apps.test"}
# Las fases clínicas que siembra build/sim/sim_srv.js (las mismas de crearORepararEstructura).
FASES_DEL_SIMULADOR = ("Reanimación inicial", "Protección pulmonar", "Neuroprotección", "Postoperatorio inmediato",
                       "Espera de second look", "Weaning", "Consolidación de weaning", "Rehabilitación",
                       "Cuidados postparo")

REGLAS = {
    "token_google_es_sesion": "un token de Google inventado que el oráculo acepta (aud = OAUTH_CLIENT_ID y correo "
                              "verificado) equivale a una sesión de persona de Django para ese correo, abierta en el "
                              "mismo paso (la de Django vence en el corte de turno); uno que el oráculo rechaza se manda "
                              "tal cual y Django no lo conoce.",
    "semillas_del_simulador": "el simulador siembra 9 fases en CATALOGOS/FASE_CLINICA: la corrida las siembra igual.",
    "filas_ralas_del_simulador": "el simulador guarda solo las celdas escritas; Apps Script y Django leen la fila "
                                 "completa. En las respuestas, una clave que el oráculo no trae y que en Django vale \"\" "
                                 "no se compara.",
    "ids_al_azar": "como el bloque 1: uid() e IDs de AUDIT_LOG se enmascaran como «id».",
    "reloj_fijo": "dentro de un paso la hora es fija (tens.reloj.ahora devuelve la hora del escenario), como el SIM.",
    "limite_de_peticiones": "el oráculo no limita peticiones por origen: la corrida sube RCE_LIMITE_PETICIONES_ORIGEN "
                            "para que ningún escenario largo lo toque.",
    "cuentas_de_coordinacion": "cada cuenta coordN del escenario (clave con huella en Propiedades, como la siembra "
                               "Diego) es en Django una cuenta de coordinación con ese nombre, su correo, la misma "
                               "clave, el permiso tens.administrar y un segundo factor confirmado; la corrida agrega a "
                               "COORD_ENTRAR el código TOTP vigente (y olvida el último usado, para poder entrar dos "
                               "veces en el mismo medio minuto).",
    "tokens_de_coordinacion": "«coord:N» en los datos de un paso es el token que devolvió el paso N; el token, el PIN "
                              "temporal y la clave temporal se comparan por su forma («id», «pin», «clave»), y el "
                              "ID_EVENTO de una marca de corrección (anul…/corr…, con Math.random) como «az».",
    "datos_de_un_paso_anterior": "«dato:N:campo» en los datos de un paso es `data[campo]` de la respuesta del paso N "
                                 "(p. ej. el idArchivo que devolvió DAR_ALTA, que es un id al azar en los dos lados).",
    "columnas_solo_servidor": "Django no manda a la pantalla AUTOR_EMAIL ni TIMELINE_JSON de las filas de "
                              "CAMAS_ESTADO, ni AUTOR_EMAIL de los hitos de su TIMELINE (la pantalla no los lee; TIMELINE "
                              "sigue yendo). En una respuesta, una fila de cama (trae ID_CAMA y OCUPADA) o un hito de su "
                              "TIMELINE a los que Django no les pone esas claves no las compara; "
                              "lo guardado en la base se sigue comparando entero.",
    "correo_de_autor": "Django no manda a la pantalla el correo de quien escribió (AUTOR_EMAIL, autorEmail) en "
                       "ninguna respuesta, ni la columna AUTOR_EMAIL de evoCols (GET_HISTORIAL_UNIDAD): la pantalla no "
                       "lo lee. Donde Django no trae esa clave o esa columna, no se compara; lo guardado en la base "
                       "se sigue comparando entero.",
    "memos_por_peticion":"el oráculo olvida entre pasos el memo de ventiladores de svc_eventos.gs y devuelve copias de "
                          "las filas (en Apps Script cada petición es un proceso nuevo); Django no memoriza entre "
                          "peticiones.",
}


def _leer(familia: str, sub: str, nombre: str) -> dict:
    return json.loads((BASE / familia / sub / f"{nombre}.json").read_text(encoding="utf-8"))


def _fusionar(base: dict, hijo: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in hijo.items():
        if k in ("config", "propiedades", "tokens", "coordinacion"):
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


def cargar(familia: str, nombre: str) -> tuple:
    esc = _leer(familia, "escenarios", nombre)
    while esc.get("hereda"):
        esc = _fusionar(_leer(familia, "escenarios", esc.pop("hereda")), esc)
    return esc, _leer(familia, "grabaciones", nombre)


def familias() -> list:
    return sorted(p.name for p in BASE.iterdir() if (p / "escenarios").is_dir())


def nombres(familia: str) -> list:
    return sorted(p.stem for p in (BASE / familia / "escenarios").glob("[0-9]*.json"))


def grabaciones(familia: str) -> list:
    return sorted(p.stem for p in (BASE / familia / "grabaciones").glob("*.json"))


def diferencias(familia: str, nombre: str) -> list:
    archivo = BASE / familia / "diferencias.json"
    return json.loads(archivo.read_text(encoding="utf-8")).get(nombre, []) if archivo.exists() else []


class Ctx:
    def __init__(self, esc):
        self.esc = esc
        self.reloj = {"fecha": "2026-07-01", "hora": "10:00", **(esc.get("reloj") or {})}
        self.config = {**CONFIG_BASE, **esc.get("config", {})}
        self.inicial = {}

    def ahora(self) -> datetime:
        hora = self.reloj["hora"] + (":00" if len(self.reloj["hora"]) == 5 else "")
        return datetime.fromisoformat(f"{self.reloj['fecha']}T{hora}").replace(tzinfo=ZONA)


@contextmanager
def corrida(esc: dict):
    ctx = Ctx(esc)
    ahora_real = reloj.ahora
    from django.conf import settings
    from django.core.cache import cache
    cache.clear()
    limite_real = settings.RCE_LIMITE_PETICIONES_ORIGEN
    settings.RCE_LIMITE_PETICIONES_ORIGEN = (10 ** 6, limite_real[1])   # regla limite_de_peticiones
    reloj.ahora = lambda: ctx.ahora()
    ids.fijar(p1.IdsSim())
    try:
        yield ctx
    finally:
        reloj.ahora = ahora_real
        settings.RCE_LIMITE_PETICIONES_ORIGEN = limite_real
        ids.fijar(None)


def _celdas(f: dict) -> dict:
    return {k: (js.stringify(v) if isinstance(v, (dict, list)) else v) for k, v in f.items()}


def _sembrar_filas(siembra: dict) -> None:
    for hoja, filas in (siembra or {}).items():
        for f in filas:
            f = _celdas(f)
            if hoja == "CAMAS_ESTADO":
                fila = repo.buscar_fila(hoja, "ID_CAMA", f.get("ID_CAMA"))
                if fila is not None:
                    repo.escribir_fila(hoja, fila, {**repo.leer_fila(hoja, fila), **f})
                    continue
            repo.insertar(hoja, {k: v for k, v in f.items() if not es_vacia(v)})


def sembrar(ctx: Ctx) -> None:
    esc = ctx.esc
    for clave, valor in ctx.config.items():
        repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor})
    for i, fase in enumerate(FASES_DEL_SIMULADOR, 1):   # regla semillas_del_simulador
        repo.insertar("CATALOGOS", {"TIPO": "FASE_CLINICA", "VALOR": fase, "ORDEN": i, "ACTIVO": True})
    for i in range(1, (esc.get("camas") or int(ctx.config["NUM_CAMAS"])) + 1):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    for clave, valor in esc.get("propiedades", {}).items():
        config.fijar_propiedad(clave, valor if isinstance(valor, str) else js.stringify(valor), ctx.ahora())
    _sembrar_filas(esc.get("siembra"))
    _cuentas_de_coordinacion(esc.get("coordinacion") or {})
    ctx.inicial = {h: repo.leer(h) for h in esquema.hojas() if h not in HOJAS_SIEMPRE and h != "CONFIG"}


def _cuentas_de_coordinacion(cuentas: dict) -> None:
    """Regla cuentas_de_coordinacion."""
    from django.contrib.auth import get_user_model
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from coordinacion.cuentas import permiso_administrar
    from coordinacion.models import FallosCoordRce
    for usuario, c in cuentas.items():
        cuenta = get_user_model().objects.create_user(username=usuario, email=c["correo"], password=c["clave"])
        cuenta.user_permissions.add(permiso_administrar())
        TOTPDevice.objects.create(user=cuenta, name="principal", confirmed=True)
        if c.get("temporal"):
            FallosCoordRce.objects.create(usuario=cuenta, temporal=True)


def _codigo_totp(usuario: str) -> str:
    from django_otp.oath import TOTP
    from django_otp.plugins.otp_totp.models import TOTPDevice
    d = TOTPDevice.objects.filter(user__username=usuario, confirmed=True).first()
    if d is None:
        return ""
    d.last_t = -1
    d.throttling_failure_count = 0
    d.save()
    t = TOTP(d.bin_key, d.step, d.t0, d.digits, d.drift)
    return f"{t.token():0{d.digits}d}"


def _con_tokens(v, anteriores: list):
    """Regla tokens_de_coordinacion: «coord:N» → el token del paso N."""
    if isinstance(v, str):
        d = _DATO.match(v)
        if d:   # regla datos_de_un_paso_anterior
            r = anteriores[int(d[1])] if int(d[1]) < len(anteriores) else None
            datos = r.get("data") if isinstance(r, dict) and isinstance(r.get("data"), dict) else {}
            return datos.get(d[2], "dato-que-no-existe")
        m = _COORD.match(v)
        if not m:
            return v
        r = anteriores[int(m[1])] if int(m[1]) < len(anteriores) else None
        token = r.get("data", {}).get("token") if isinstance(r, dict) and isinstance(r.get("data"), dict) else None
        return token or "token-que-no-existe"
    if isinstance(v, list):
        return [_con_tokens(x, anteriores) for x in v]
    if isinstance(v, dict):
        return {k: _con_tokens(x, anteriores) for k, x in v.items()}
    return v


def secretos_por_forma(r):
    """Regla tokens_de_coordinacion, del lado Django."""
    texto = json.dumps(r, ensure_ascii=False)
    # En Django son 8 dígitos (diferencia 35 de la puerta del celular); el oráculo enmascara los 6 de Diego.
    texto = re.sub(r'"pinTemporal": "\d{8}"', '"pinTemporal": "«pin»"', texto)
    texto = re.sub(r'"temporal": "[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}"', '"temporal": "«clave»"', texto)
    texto = re.sub(r'"ID_EVENTO": "(anul|corr)[0-9a-z]+"', r'"ID_EVENTO": "\1«az»"', texto)
    return json.loads(texto)


def _token(paso: dict, ctx: Ctx, pantalla: bool = False):
    """Regla token_google_es_sesion. Con `pantalla` (meta 7), la sesión nace como de la pantalla servida por Django
    (`ingreso.abrir_sesion(..., pantalla=True)`, Ingreso m4), igual que la abre el ingreso con correo + PIN."""
    t = paso.get("token")
    c = ctx.esc.get("tokens", {}).get(t) if isinstance(t, str) else None
    if c and c.get("aud") == config.valor("OAUTH_CLIENT_ID", "") and c.get("verificado") is not False:
        sesion, _ = ingreso.abrir_sesion(js.texto(c["email"]).lower(), ctx.ahora(), pantalla=pantalla)
        return sesion
    return t


def ejecutar_paso(paso: dict, ctx: Ctx, cliente, anteriores=()):
    if paso.get("reloj"):
        ctx.reloj.update(paso["reloj"])
    if "sembrar" in paso:
        _sembrar_filas(paso["sembrar"])
        return {"_sembrado": list(paso["sembrar"])}
    if "config" in paso:
        for clave, valor in paso["config"].items():
            config.escribir(clave, valor)
        return {"_config": paso["config"]}
    if "propiedades" in paso:
        for clave, valor in paso["propiedades"].items():
            if valor is None:
                config.borrar_propiedad(clave)
            else:
                config.fijar_propiedad(clave, valor if isinstance(valor, str) else js.stringify(valor), ctx.ahora())
        return {"_propiedades": list(paso["propiedades"])}
    if "api" in paso:
        datos = _con_tokens(paso.get("datos", {}), list(anteriores))
        if paso["api"] == "COORD_ENTRAR" and isinstance(datos, dict) and "codigo" not in datos:
            datos = {**datos, "codigo": _codigo_totp(js.recortar(js.texto(js.o(datos.get("usuario"), ""))).lower())}
        cuerpo = {"accion": paso["api"], "datos": datos, "token": _token(paso, ctx)}
        r = cliente.post("/rce/api", data=js.stringify(cuerpo), content_type="text/plain;charset=utf-8").json()
        if paso["api"] == "COORD_ENTRAR" and r.get("ok") and isinstance(r.get("data"), dict):
            anteriores_token = r["data"].get("token")
            r = {**r, "data": {**r["data"], "token": "«id»"}, "_token": anteriores_token}
        return r
    raise ValueError("paso sin acción")


def ejecutar(ctx: Ctx, cliente) -> list:
    """Las respuestas de Django; el token real de un COORD_ENTRAR viaja aparte (`_token`) para «coord:N»."""
    crudas, salida = [], []
    for p in ctx.esc.get("pasos", []):
        r = ejecutar_paso(p, ctx, cliente, crudas)
        token = r.pop("_token", None) if isinstance(r, dict) else None
        crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)
        salida.append(secretos_por_forma(r))
    return salida


def volcar_final(ctx: Ctx) -> dict:
    from rce.models import PropiedadScript
    hojas = {"CONFIG": [{"CLAVE": c.get("CLAVE", ""), "VALOR": c.get("VALOR", "")} for c in repo.leer("CONFIG")]}
    hojas.update({h: p1._volcar_rce(h) for h in HOJAS_SIEMPRE})
    hojas.update({h: p1._volcar_rce(h) for h, antes in sorted(ctx.inicial.items()) if repo.leer(h) != antes})
    iniciales = {k: (v if isinstance(v, str) else js.stringify(v)) for k, v in ctx.esc.get("propiedades", {}).items()}
    actuales = dict(PropiedadScript.objects.using("rce").values_list("clave", "valor"))
    propiedades = {k: actuales.get(k) for k in sorted(set(iniciales) | set(actuales)) if actuales.get(k) != iniciales.get(k)}
    return {"hojas": hojas, "propiedades": propiedades}


def podar_vacios(grabado, obtenido):
    """Regla filas_ralas_del_simulador: quita de lo de Django las claves que el oráculo no trae y valen ""."""
    if isinstance(grabado, dict) and isinstance(obtenido, dict):
        return {k: podar_vacios(grabado.get(k), v) for k, v in obtenido.items() if k in grabado or v != ""}
    if isinstance(grabado, list) and isinstance(obtenido, list):
        return [podar_vacios(grabado[i] if i < len(grabado) else None, v) for i, v in enumerate(obtenido)]
    return obtenido


def sin_columnas_solo_servidor(grabado, obtenido):
    """Reglas columnas_solo_servidor y correo_de_autor: quita de lo del oráculo, solo donde Django no las trae, las
    columnas de camas.SOLO_SERVIDOR de una fila de cama, las claves de vistas.CORREO_DE_AUTOR de cualquier objeto y la
    columna AUTOR_EMAIL de `evoCols` (con su valor en cada evolución en columnas)."""
    from rce.api.vistas import CORREO_DE_AUTOR
    from rce.logica import camas
    if isinstance(grabado, dict) and isinstance(obtenido, dict):
        cols_g, cols_o = grabado.get("evoCols"), obtenido.get("evoCols")
        if (isinstance(cols_g, list) and isinstance(cols_o, list) and "AUTOR_EMAIL" in cols_g
                and "AUTOR_EMAIL" not in cols_o and isinstance(grabado.get("porPid"), dict)):
            i = cols_g.index("AUTOR_EMAIL")
            grabado = {**grabado, "evoCols": cols_g[:i] + cols_g[i + 1:], "porPid": {
                pid: ({**b, "evoluciones": [f[:i] + f[i + 1:] if isinstance(f, list) else f
                                            for f in b.get("evoluciones", [])]} if isinstance(b, dict) else b)
                for pid, b in grabado["porPid"].items()}}
        es_cama = "ID_CAMA" in obtenido and "OCUPADA" in obtenido
        quitar = set(CORREO_DE_AUTOR) | (set(camas.SOLO_SERVIDOR) if es_cama else set())
        return {k: sin_columnas_solo_servidor(v, obtenido.get(k)) for k, v in grabado.items()
                if not (k in quitar and k not in obtenido)}
    if isinstance(grabado, list) and isinstance(obtenido, list):
        return [sin_columnas_solo_servidor(v, obtenido[i] if i < len(obtenido) else None) for i, v in enumerate(grabado)]
    return grabado


def errores(familia: str, nombre: str, client) -> list:
    esc, grab = cargar(familia, nombre)
    with corrida(esc) as ctx:
        sembrar(ctx)
        obtenidas = ejecutar(ctx, client)
        final = volcar_final(ctx)
    declaradas = diferencias(familia, nombre)
    salida = []
    assert len(obtenidas) == len(grab["pasos"])
    for i, (g, o) in enumerate(zip(grab["pasos"], obtenidas)):
        g = g["respuesta"]
        o = podar_vacios(g, p1.enmascarar(o))
        salida += p1.comparar(sin_columnas_solo_servidor(g, o), o, declaradas, paso=i)
    gf = {"hojas": grab["final"]["hojas"], "propiedades": grab["final"]["propiedades"]}
    salida += p1.comparar(gf, secretos_por_forma(p1.enmascarar(final)), declaradas, paso="final")
    return salida
