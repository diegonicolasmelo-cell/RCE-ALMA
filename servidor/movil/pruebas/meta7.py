"""Lado Django del guion de la meta 7 (`scripts/meta7-guion.cjs`, bloque 6 de la etapa 4).

Repite contra `/movil/exec` y `POST /rce/api`, sobre UNA base, el turno de `servidor/paridad/meta7/escenarios/turno.json`
y lo compara con lo que grabó el Apps Script de Diego en `grabaciones/turno.json`, en tres facetas:

- **telefono**: las respuestas de la puerta del celular y lo que baja al final (leer, dotación, historias, inventario,
  referencia);
- **rce**: las respuestas de la pantalla (`/rce/api`) y la vista de Kaptus del RCE (controles y eventos por episodio y
  por turno);
- **guardado**: las hojas (MOVIL_*, las del RCE y toda otra que cambió) y las propiedades de datos.

Reutiliza los dos corredores de paridad (`movil.pruebas.paridad`, `rce.api.pruebas.paridad`) y sus reglas de
equivalencia (REGLAS de cada uno). Las diferencias deliberadas del turno van en `servidor/paridad/meta7/diferencias.json`
con `faceta`, `paso`, `ruta`, `motivo`, `leeme` (la sección de servidor/LEEME.md que la documenta) y `esperadoDjango`."""
import json
from contextlib import contextmanager
from pathlib import Path

from movil.pruebas import paridad as p1
from rce.api.pruebas import paridad as p2
from rce.logica import repo

CARPETA = Path(__file__).resolve().parents[2] / "paridad" / "meta7"
ESCENARIO = "turno"
FACETAS = ("telefono", "rce", "guardado")

# Reglas propias del turno (además de p1.REGLAS y p2.REGLAS, que se aplican tal cual).
REGLAS = {
    "config_espejo_del_simulador": "el oráculo copia su mapa CONFIG a la hoja CONFIG antes de cada paso de la pantalla "
                                   "(rce-oraculo.cjs: obtenerHistoricos lee la hoja), así que en la grabación la hoja "
                                   "CONFIG «cambia» sin que nadie la escriba. Si en Django el turno tampoco la cambió, "
                                   "no se compara; si Django la cambió, sí.",
}
# Las reglas de equivalencia de los dos corredores que este turno usa (sus motivos: p1.REGLAS, p2.REGLAS y
# servidor/LEEME.md). Se listan en el informe para que se vea con qué se comparó.
REGLAS_USADAS = ("llaves_en_el_env", "enlace_sin_llave", "secretos_no_son_propiedades", "pin_en_credencial",
                 "login_con_sesion", "ids_al_azar", "config_sembrada", "json_ralo_del_simulador", "primer_pin_libre",
                 "limite_de_peticiones", "reloj_fijo", "token_google_es_sesion", "semillas_del_simulador",
                 "filas_ralas_del_simulador", "hoja_movil_ausente", "config_espejo_del_simulador", "admin_de_0b22283",
                 "residente_y_reasignados_de_0b22283", "columnas_solo_servidor", "correo_de_autor")


def cargar() -> tuple:
    esc = json.loads((CARPETA / "escenarios" / f"{ESCENARIO}.json").read_text(encoding="utf-8"))
    grab = json.loads((CARPETA / "grabaciones" / f"{ESCENARIO}.json").read_text(encoding="utf-8"))
    return esc, grab


def diferencias() -> list:
    """Las de `diferencias.json` más las de `diferencias_0b22283.json`: lo que Django ya hace como Diego 0b22283 (7.31)
    y esta grabación, de 499358a, no ve. La grabación sigue en 499358a porque el celular de Django sigue en 499358a
    (como `paridad/movil`); ese archivo se borra al regrabar el turno con el celular portado a 0b22283 (PR D)."""
    salida = []
    for nombre in ("diferencias.json", "diferencias_0b22283.json"):
        archivo = CARPETA / nombre
        if archivo.exists():
            salida += json.loads(archivo.read_text(encoding="utf-8")).get(ESCENARIO, [])
    return salida


@contextmanager
def corrida(esc: dict, ajustes):
    """La corrida del celular (reloj fijo, ids del simulador, candado) más lo que pide la pantalla."""
    with p1.corrida(esc, ajustes) as ctx:
        limite = ajustes.RCE_LIMITE_PETICIONES_ORIGEN
        ajustes.RCE_LIMITE_PETICIONES_ORIGEN = (10 ** 6, limite[1])   # regla limite_de_peticiones (2a)
        try:
            yield ctx
        finally:
            ajustes.RCE_LIMITE_PETICIONES_ORIGEN = limite


def sembrar(ctx) -> None:
    for i, fase in enumerate(p2.FASES_DEL_SIMULADOR, 1):   # regla semillas_del_simulador (2a)
        repo.insertar("CATALOGOS", {"TIPO": "FASE_CLINICA", "VALOR": fase, "ORDEN": i, "ACTIVO": True})
    p1.sembrar(ctx)


def pantalla(paso: dict, ctx, cliente_pantalla) -> dict:
    """Un paso de la pantalla como la sirve Django (bloque 4a): la sesión de la persona SOLO en la cookie `rce_sesion`
    (regla token_google_es_sesion: el token de Google inventado que el oráculo acepta = una sesión de pantalla abierta en
    el mismo paso), con CSRF de verdad (cliente con `enforce_csrf_checks`), `X-RCE-Persona` (arreglo A4) y sin `token` en el cuerpo. No
    depende de RCE_API_TOKEN_CUERPO (apagado por defecto)."""
    from urllib.parse import quote

    from django.middleware.csrf import _get_new_csrf_string

    from rce.logica import js
    from rce.pantalla import sesion as sesion_pantalla
    if paso.get("reloj"):
        ctx.reloj.update(paso["reloj"])
    token = p2._token(paso, ctx, pantalla=True)
    if not isinstance(token, str) or token == paso.get("token"):
        raise ValueError("meta7: el turno solo usa tokens que el oráculo acepta")
    csrf = _get_new_csrf_string()
    cliente_pantalla.cookies[sesion_pantalla.COOKIE] = token
    cliente_pantalla.cookies["csrftoken"] = csrf
    cuerpo = {"accion": paso["api"], "datos": p1.sustituir(paso.get("datos", {}), ctx)}
    # Como el adaptador de la pantalla (arreglo A4): quién cree tener la pestaña, con encodeURIComponent.
    correo = js.texto(ctx.esc["tokens"][paso["token"]]["email"]).lower()
    return cliente_pantalla.post("/rce/api", data=js.stringify(cuerpo), content_type="text/plain;charset=utf-8",
                                 HTTP_X_CSRFTOKEN=csrf, HTTP_ORIGIN="http://testserver", HTTP_X_RCE_USO="1",
                                 HTTP_X_RCE_PERSONA=quote(correo, safe="")).json()


def ejecutar(ctx, cliente) -> list:
    from django.test import Client
    cliente_pantalla = Client(enforce_csrf_checks=True)
    respuestas = []
    for paso in ctx.esc.get("pasos", []):
        if "api" in paso:
            respuestas.append(pantalla(paso, ctx, cliente_pantalla))
        else:
            respuestas.append(p1.ejecutar_paso(paso, ctx, cliente))
    return respuestas


def correr(cliente, ajustes) -> tuple:
    """(escenario, grabación, respuestas de Django, final de Django)."""
    esc, grab = cargar()
    with corrida(esc, ajustes) as ctx:
        sembrar(ctx)
        obtenidas = ejecutar(ctx, cliente)
        final = p1.volcar_final(ctx, cliente)
    return esc, grab, obtenidas, final


# ---------------------------------------------------------------------------
# Comparación por faceta
# ---------------------------------------------------------------------------

def _cubre(d: dict, ruta: str) -> bool:
    r = d["ruta"]
    return r == "" or ruta == r or ruta.startswith(r + ".") or ruta.startswith(r + "[")


def _clasificar(faceta, paso, grabado, obtenido, declaradas, salida) -> None:
    crudas = []
    p1._dif(grabado, obtenido, "", crudas)
    vistas = [d for d in declaradas if d.get("paso") == paso and d.get("faceta") == faceta]
    for ruta, a, b in crudas:
        d = next((d for d in vistas if _cubre(d, ruta)), None)
        if d is not None:
            valor = p1._valor(obtenido, d["ruta"]) if d["ruta"] else obtenido
            if "esperadoDjango" not in d or p1._iguales_prof(valor, d["esperadoDjango"]):
                salida.append({"faceta": faceta, "paso": paso, "ruta": ruta, "oraculo": a, "django": b,
                               "declarada": d["motivo"], "leeme": d.get("leeme", "")})
                continue
        salida.append({"faceta": faceta, "paso": paso, "ruta": ruta, "oraculo": a, "django": b, "declarada": None})


def comparar(esc, grab, obtenidas, final, declaradas=None) -> list:
    """Todas las diferencias, declaradas o no: [{faceta, paso, ruta, oraculo, django, declarada, leeme}]."""
    declaradas = diferencias() if declaradas is None else declaradas
    salida = []
    assert len(obtenidas) == len(grab["pasos"]) == len(esc["pasos"])
    for i, (paso, g, o) in enumerate(zip(esc["pasos"], grab["pasos"], obtenidas)):
        g = g["respuesta"]
        if "api" in paso:
            o = p2.podar_vacios(g, p2.secretos_por_forma(p1.enmascarar(o)))
            _clasificar("rce", i, p2.sin_columnas_solo_servidor(g, o), o, declaradas, salida)
        else:
            g, o = p1.normalizar_respuesta(g, o)
            _clasificar("telefono", i, g, o, declaradas, salida)
    gf, of = grab["final"], final
    bajada_o = p1.enmascarar({"bajada": of["bajada"]})
    p1.admin_de_version({"bajada": gf["bajada"]}, bajada_o)   # regla admin_de_0b22283
    _clasificar("telefono", "final", {"bajada": gf["bajada"]}, bajada_o, declaradas, salida)
    _clasificar("rce", "final", {"vistaRce": gf["vistaRce"]}, p1.enmascarar({"vistaRce": of["vistaRce"]}), declaradas, salida)
    hojas_g = {h: v for h, v in gf["hojas"].items() if v is not None}   # regla hoja_movil_ausente
    hojas_o = {h: v for h, v in of["hojas"].items() if h in hojas_g or not h.startswith("MOVIL_")}
    if "CONFIG" not in hojas_o:   # regla config_espejo_del_simulador
        hojas_g.pop("CONFIG", None)
    props_g = {k: v for k, v in gf["propiedades"].items() if p1.esquema.propiedad_se_traslada(k)}   # secretos_no_son_propiedades
    hg, ho = p1.json_ralo(hojas_g), p1.json_ralo(p1.enmascarar(hojas_o))
    p1.admin_de_version(hg, ho)   # regla admin_de_0b22283
    _clasificar("guardado", "final", {"hojas": hg, "propiedades": props_g},
                {"hojas": ho, "propiedades": of["propiedades"]}, declaradas, salida)
    return salida


def fallas(lista: list) -> list:
    return [d for d in lista if not d["declarada"]]


def informe(lista: list, esc: dict) -> list:
    """Líneas legibles: por faceta, las fallas primero y después las diferencias declaradas (con su sección del LEEME)."""
    lineas = []
    nombres = {"telefono": "Lo que baja al teléfono", "rce": "Lo que muestra el RCE", "guardado": "Lo guardado"}

    def corto(v):
        return json.dumps(v, ensure_ascii=False)[:140]

    def donde(d):
        if d["paso"] == "final":
            return "final"
        p = esc["pasos"][d["paso"]]
        que = p.get("api") or (p.get("post") or {}).get("accion") or ("GET " + ",".join(sorted(p.get("get") or {})))
        return f"paso {d['paso']} ({que})"

    lineas.append("Reglas de equivalencia con que se compara (motivos en movil/pruebas/paridad.py, "
                  "rce/api/pruebas/paridad.py, movil/pruebas/meta7.py y servidor/LEEME.md): " + ", ".join(REGLAS_USADAS))

    for faceta in FACETAS:
        de_esta = [d for d in lista if d["faceta"] == faceta]
        mal = fallas(de_esta)
        lineas.append(f"{nombres[faceta]}: {'IGUAL' if not mal else f'{len(mal)} FALLAS'}"
                      f"{f' · {len(de_esta) - len(mal)} diferencias declaradas' if len(de_esta) > len(mal) else ''}")
        for d in mal:
            lineas.append(f"  FALLA  {donde(d)} · {d['ruta'] or '(raíz)'}: Apps Script {corto(d['oraculo'])} ≠ Django {corto(d['django'])}")
        vistos = set()
        for d in de_esta:
            if d["declarada"] and (d["paso"], d["declarada"]) not in vistos:
                vistos.add((d["paso"], d["declarada"]))
                lineas.append(f"  declarada  {donde(d)}: {d['declarada']}" + (f" [LEEME: {d['leeme']}]" if d["leeme"] else ""))
    return lineas
