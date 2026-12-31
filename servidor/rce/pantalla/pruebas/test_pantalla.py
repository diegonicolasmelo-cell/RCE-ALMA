"""Pantalla del RCE servida por Django (bloque 4a): página + adaptador, cabeceras, ingreso con correo + PIN, cookie,
CSRF, cierre a los 15 minutos sin uso, «Cambiar de persona», PIN temporal de coordinación y convivencia con el
`token` del cuerpo. Todo inventado (@inventado.test)."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from django.contrib.auth.hashers import make_password
from django.test import Client

from movil import codigo, ingreso
from movil import correo as correos
from movil.models import CodigoCorreo, Credencial, Sesion
from rce.enrutador import ALIAS
from rce.logica import repo
from rce.pantalla import pagina, sesion
from tens.models import Intento

con_bases = pytest.mark.django_db(databases=["default", ALIAS])
AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)   # 12:00 en Santiago, turno Día
KINE, OTRA, SIN_FIRMA = "kine.uno@inventado.test", "kine.dos@inventado.test", "sin.firma@inventado.test"
PIN = "4321"
HTML = "<!DOCTYPE html><html><head></head><body><script>function api(){} window.onload=function(){};</script></body></html>"


@pytest.fixture
def reloj_fijo(monkeypatch):
    from tens import reloj
    estado = {"ahora": AHORA}
    monkeypatch.setattr(reloj, "ahora", lambda: estado["ahora"])
    return estado


@pytest.fixture
def indice(tmp_path, settings, monkeypatch):
    ruta = tmp_path / "index.html"
    ruta.write_text(HTML, encoding="utf-8")
    settings.RCE_PANTALLA_INDEX = str(ruta)
    monkeypatch.setattr(pagina, "huella_anotada", lambda: ("c" * 40, "v2/index.html",
                                                           hashlib.sha256(HTML.encode()).hexdigest()))
    pagina._cache.clear()
    return ruta


@pytest.fixture
def equipo(db, settings):
    settings.MOVIL_PIMIENTA = "pimienta-inventada"
    for correo, firma in ((KINE, "KU1"), (OTRA, "KD2")):
        repo.insertar("KINESIOLOGOS", {"FIRMA": firma, "NOMBRE": "Kine Inventada", "EMAIL": correo, "ACTIVO": True})
    for correo in (KINE, OTRA, SIN_FIRMA):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": "Inventada"})
        Credencial.objects.create(correo=correo, pin_hash=make_password(PIN + "pimienta-inventada"))


def _post(c, url, cuerpo, **extra):
    r = c.post(url, data=json.dumps(cuerpo), content_type="text/plain;charset=utf-8", **extra)
    assert r.status_code == 200, r.status_code
    return r.json()


def _entrar(c, correo=KINE, pin=PIN):
    return _post(c, "/rce/ingreso", {"correo": correo, "pin": pin})


def _api(c, accion, datos=None, token="", uso=True, persona=None):
    extra = {"HTTP_X_RCE_USO": "1"} if uso else {}
    if persona is not None:   # quien la pestaña cree tener (arreglo A4); sin ella solo pasan las lecturas
        extra["HTTP_X_RCE_PERSONA"] = persona
    return _post(c, "/rce/api", {"accion": accion, "datos": datos or {}, "token": token}, **extra)


# --- Página -----------------------------------------------------------------------------------------------------------

@con_bases
def test_pagina_con_adaptador_y_cabeceras(client, indice, reloj_fijo):
    r = client.get("/rce/")
    assert r.status_code == 200
    html = r.content.decode()
    assert html.index("function api(){}") < html.index('id="rce-adaptador-cfg"') < html.index("</body>")
    assert "fetch(url" in html and "'/rce/api'" in html
    # El filtro (revisión del PR #64) va antes que el adaptador, que lo usa al cargar.
    assert html.index("raiz.__rceFiltro = filtro") < html.index("var FILTRO = window.__rceFiltro") < html.index("</body>")
    cfg = json.loads(html.split('id="rce-adaptador-cfg">')[1].split("</script>")[0])
    assert cfg["sesion"] is None and cfg["csrf"] and cfg["minutosSinUso"] == 15
    csp = r["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp and "unsafe-eval" not in csp
    assert "object-src 'none'" in csp and "accounts.google.com" not in csp
    assert r["X-Frame-Options"] == "DENY" and r["X-Content-Type-Options"] == "nosniff"
    assert r["Cache-Control"] == "no-store" and "csrftoken" in r.cookies


@con_bases
@pytest.mark.parametrize("sin_llave, largo", [(True, 8), (False, 4)])
def test_la_pantalla_pide_el_mismo_largo_de_pin_que_el_servidor(client, indice, equipo, reloj_fijo, settings, sin_llave, largo):
    """19-dic-2026: la pantalla decía «4 o más» y el servidor, con MOVIL_SIN_LLAVE, rechazaba menos de 8."""
    settings.MOVIL_SIN_LLAVE = sin_llave
    html = client.get("/rce/").content.decode()
    cfg = json.loads(html.split('id="rce-adaptador-cfg">')[1].split("</script>")[0])
    assert cfg["largoPin"] == largo and "4 o más" not in html and "CFG.largoPin" in html
    temporal = ingreso.emitir_pin_temporal(OTRA, AHORA)
    corto = _post(client, "/rce/pin", {"correo": OTRA, "pinTemporal": temporal, "pinNuevo": "a" * (largo - 1)})
    assert str(largo) in corto["error"]
    assert _post(client, "/rce/pin", {"correo": OTRA, "pinTemporal": temporal, "pinNuevo": "a" * largo}) == {"ok": True}


@con_bases
def test_sin_copia_o_con_huella_distinta_no_se_sirve(client, indice, reloj_fijo):
    indice.write_text(HTML + "<!-- cambio -->", encoding="utf-8")
    r = client.get("/rce/")
    assert r.status_code == 503 and b"huella" in r.content
    indice.unlink()
    pagina._cache.clear()
    assert client.get("/rce/").status_code == 503


def test_filtro_en_node():
    """La prueba unitaria del filtro de la pantalla (filtro_prueba.cjs: catálogo de cargas en texto, atributo, cadena
    JS dentro de un manejador y URL; con y sin el arreglo; ida y vuelta exacta). Revisión del PR #64, GRAVE 1."""
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("sin node en esta máquina")
    prueba = Path(__file__).resolve().parent / "filtro_prueba.cjs"
    r = subprocess.run([node, "--test", str(prueba)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, (r.stdout[-4000:], r.stderr[-2000:])


def test_la_huella_anotada_es_la_version_congelada_de_diego():
    commit, ruta, sha = pagina.huella_anotada()
    assert commit.startswith("d15a990") and ruta == "v2/index.html" and len(sha) == 64


def test_json_de_config_no_cierra_el_script():
    assert "</script>" not in pagina._json_en_html({"x": "</script><img src=x onerror=alert(1)>"})


# --- Ingreso ----------------------------------------------------------------------------------------------------------

@con_bases
def test_ingreso_abre_sesion_en_cookie_segura(client, equipo, reloj_fijo):
    c = Client()
    r = c.post("/rce/ingreso", data=json.dumps({"correo": " Kine.Uno@inventado.test ", "pin": PIN}),
               content_type="text/plain")
    assert r.json() == {"ok": True, "correo": KINE, "firma": "KU1"}
    galleta = r.cookies[sesion.COOKIE]
    assert galleta["httponly"] and galleta["samesite"] == "Strict" and galleta["path"] == "/rce/"
    assert galleta.value not in r.content.decode()   # el token solo viaja en la cookie
    s = Sesion.objects.get()
    assert s.pantalla and s.ultimo_uso == AHORA and s.vence == datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)
    assert _api(c, "WHOAMI")["data"]["firma"] == "KU1"


@con_bases
def test_ingreso_fallido_no_revela_si_el_correo_existe_y_bloquea(client, equipo, reloj_fijo):
    malo = _entrar(client, pin="0000")
    desconocido = _entrar(client, correo="nadie@inventado.test")
    assert malo == desconocido and malo["codigo"] == "CREDENCIALES" and "coordinación" in malo["error"]
    for _ in range(3):
        _entrar(client, pin="0000")
    r = _entrar(client, pin="0000")
    assert r["codigo"] == "USUARIO_BLOQUEADO" and r["minutos"] == 15
    assert _entrar(client)["codigo"] == "USUARIO_BLOQUEADO"   # ni con el PIN bueno durante el bloqueo
    assert not Sesion.objects.exists()


@con_bases
def test_sin_firma_activa_no_entra(client, equipo, reloj_fijo):
    r = client.post("/rce/ingreso", data=json.dumps({"correo": SIN_FIRMA, "pin": PIN}), content_type="text/plain")
    assert r.json()["codigo"] == "NO_AUTORIZADO" and sesion.COOKIE not in r.cookies
    assert not Sesion.objects.exists()


@con_bases
def test_ingreso_y_api_exigen_csrf(equipo, reloj_fijo):
    c = Client(enforce_csrf_checks=True)
    assert c.post("/rce/ingreso", data="{}", content_type="text/plain").status_code == 403
    c.get("/rce/")   # 503 sin copia, pero deja la cookie CSRF igual
    token = c.cookies["csrftoken"].value
    r = c.post("/rce/ingreso", data=json.dumps({"correo": KINE, "pin": PIN}), content_type="text/plain",
               HTTP_X_CSRFTOKEN=token)
    assert r.json()["ok"] is True
    sin = _post(c, "/rce/api", {"accion": "WHOAMI", "datos": {}})
    assert sin["codigo"] == "NO_AUTORIZADO" and "CSRF" in sin["error"]
    con = _post(c, "/rce/api", {"accion": "WHOAMI", "datos": {}}, HTTP_X_CSRFTOKEN=token)
    assert con["ok"] is True


# --- 15 minutos sin uso -----------------------------------------------------------------------------------------------

@con_bases
def test_quince_minutos_sin_uso_cierran_la_sesion(client, equipo, reloj_fijo):
    _entrar(client)
    reloj_fijo["ahora"] = AHORA + timedelta(minutes=14)
    assert _api(client, "WHOAMI", uso=False)["ok"] is True          # una consulta de fondo no cuenta como uso
    reloj_fijo["ahora"] = AHORA + timedelta(minutes=15, seconds=1)
    r = _api(client, "GUARDAR_EVOLUCION", {"ID_CAMA": "1"})
    assert r == sesion.error("SESION_INACTIVA")
    assert not Sesion.objects.exists()                               # cerrada: hace falta el PIN de nuevo
    assert _api(client, "WHOAMI")["codigo"] == "SESION_NO_VALIDA"
    assert _entrar(client)["ok"] is True and _api(client, "WHOAMI")["ok"] is True


@con_bases
def test_el_uso_mantiene_viva_la_sesion(client, equipo, reloj_fijo):
    _entrar(client)
    for minuto in (10, 20, 30):
        reloj_fijo["ahora"] = AHORA + timedelta(minutes=minuto)
        assert _post(client, "/rce/uso", {}) == {"ok": True}
    reloj_fijo["ahora"] = AHORA + timedelta(minutes=44)
    assert _api(client, "WHOAMI", uso=True)["ok"] is True
    reloj_fijo["ahora"] = AHORA + timedelta(minutes=58)
    assert _api(client, "WHOAMI")["ok"] is True


@con_bases
def test_la_sesion_vence_en_el_corte_de_turno(client, equipo, reloj_fijo):
    _entrar(client)
    for minuto in range(10, 9 * 60 + 1, 10):   # usada sin parar hasta pasadas las 21:00
        reloj_fijo["ahora"] = AHORA + timedelta(minutes=minuto)
        _post(client, "/rce/uso", {})
    assert _api(client, "WHOAMI")["codigo"] == "SESION_NO_VALIDA"


# --- Cambiar de persona y salir ---------------------------------------------------------------------------------------

@con_bases
def test_cambiar_de_persona(client, equipo, reloj_fijo):
    _entrar(client)
    assert _post(client, "/rce/salir", {}) == {"ok": True}
    assert not Sesion.objects.exists() and _api(client, "WHOAMI")["codigo"] in ("NO_AUTORIZADO", "SESION_NO_VALIDA")
    assert _entrar(client, correo=OTRA)["firma"] == "KD2"
    assert _api(client, "WHOAMI")["data"]["firma"] == "KD2"


@con_bases
def test_entrar_encima_cierra_la_sesion_anterior_del_equipo(client, equipo, reloj_fijo):
    _entrar(client)
    _entrar(client, correo=OTRA)
    assert list(Sesion.objects.values_list("correo", flat=True)) == [OTRA]


@con_bases
def test_firma_declarada_de_otra_persona_se_rechaza(client, equipo, reloj_fijo):
    _entrar(client, correo=OTRA)
    r = _api(client, "GUARDAR_EVOLUCION", {"ID_CAMA": "1", "TURNO_KEY": "2026-12-10-Dia", "PLAN_FIRMA_KINE": "KU1"},
             persona=OTRA)
    assert r["codigo"] == "NO_AUTORIZADO" and "No puedes firmar como KU1" in r["error"]


# --- Convivencia con el token del cuerpo ------------------------------------------------------------------------------

@con_bases
def test_token_del_cuerpo_convive_y_se_apaga(client, equipo, reloj_fijo, settings):
    token_movil, _ = ingreso.abrir_sesion(KINE, AHORA)
    assert _api(client, "WHOAMI", token=token_movil)["ok"] is True
    settings.RCE_API_TOKEN_CUERPO = False
    assert _api(client, "WHOAMI", token=token_movil)["codigo"] == "NO_AUTORIZADO"


def test_token_del_cuerpo_apagado_por_defecto():
    """Revisión del PR #64 (M1): sin la variable en el .env, /rce/api acepta solo la cookie de la pantalla (un token
    del celular en el cuerpo saltaría la cookie HttpOnly, el CSRF y los 15 minutos sin uso). Se lee el valor de
    kaptus/settings.py en un proceso aparte, sin el .env ni los ajustes de pruebas (que lo encienden)."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("RCE_", "DJANGO_"))}
    entorno.update(DEBUG="true", RCE_API_TOKEN_CUERPO="")
    salida = subprocess.run([sys.executable, "-c", "import kaptus.settings as s; print(s.RCE_API_TOKEN_CUERPO)"],
                            cwd=Path(__file__).resolve().parents[3], env=entorno, capture_output=True, text=True,
                            check=True).stdout.strip()
    assert salida == "False"


@con_bases
def test_una_sesion_de_pantalla_no_vale_en_el_cuerpo_ni_en_el_celular(equipo, reloj_fijo):
    c = Client()
    token = c.post("/rce/ingreso", data=json.dumps({"correo": KINE, "pin": PIN}),
                   content_type="text/plain").cookies[sesion.COOKIE].value
    otro = Client()
    assert _api(otro, "WHOAMI", token=token)["codigo"] == "NO_AUTORIZADO"
    assert ingreso.sesion_vigente(token, AHORA) is None


@con_bases
def test_publica_sin_sesion(client, equipo, reloj_fijo):
    assert _api(client, "GET_LOGIN_INFO")["ok"] is True
    client.cookies[sesion.COOKIE] = "vencida-inventada"
    assert _api(client, "GET_LOGIN_INFO")["ok"] is True
    assert _api(client, "WHOAMI")["codigo"] == "SESION_NO_VALIDA"


# --- PIN temporal de coordinación -------------------------------------------------------------------------------------

@con_bases
def test_primer_pin_solo_con_temporal_de_coordinacion(client, equipo, reloj_fijo, settings):
    settings.MOVIL_PRIMER_PIN = "libre"   # aun así, en la pantalla el primer PIN exige el temporal
    Credencial.objects.filter(correo=OTRA).delete()
    sin = _post(client, "/rce/pin", {"correo": OTRA, "pinTemporal": "", "pinNuevo": "5678"})
    assert sin["codigo"] == "CREDENCIALES" and not Credencial.objects.filter(correo=OTRA, pin_hash__gt="").exists()
    temporal = ingreso.emitir_pin_temporal(OTRA, AHORA)
    assert len(temporal) == 8
    assert _entrar(client, correo=OTRA, pin=temporal)["codigo"] == "CREDENCIALES"   # el temporal no sirve para entrar
    assert _post(client, "/rce/pin", {"correo": OTRA, "pinTemporal": temporal, "pinNuevo": "5678"}) == {"ok": True}
    assert _entrar(client, correo=OTRA, pin="5678")["ok"] is True


@con_bases
def test_temporal_vencido_no_sirve(client, equipo, reloj_fijo):
    temporal = ingreso.emitir_pin_temporal(OTRA, AHORA)
    reloj_fijo["ahora"] = AHORA + timedelta(hours=25)
    assert _post(client, "/rce/pin", {"correo": OTRA, "pinTemporal": temporal, "pinNuevo": "5678"})["codigo"] == \
        "CREDENCIALES"


@con_bases
def test_cuerpo_grande_o_ilegible(client, equipo, reloj_fijo):
    assert _post(client, "/rce/ingreso", {"correo": "x" * 5000})["codigo"] == "VALIDACION"
    r = client.post("/rce/ingreso", data="{roto", content_type="text/plain")
    assert r.json()["codigo"] == "VALIDACION"


def test_el_adaptador_envuelve_funciones_que_existen_en_la_copia_de_diego():
    """M3 de la revisión del PR #68: si Diego renombra una función que el adaptador envuelve para recordar el paciente
    a la vista, el adaptador avisa en la consola (`__rceSinEnvolver`); esta prueba lo detecta antes, contra la copia
    congelada (se salta si no está traída: el CI no tiene el repo de Diego; el e2e lo comprueba en local)."""
    import re
    copia = pagina.AQUI / "diego" / "index.html"
    if not copia.exists():
        pytest.skip("sin la copia congelada de Diego (manage.py rce_pantalla_traer)")
    html = copia.read_text(encoding="utf-8")
    adaptador = (pagina.AQUI / "adaptador.js").read_text(encoding="utf-8")
    nombres = re.findall(r"envolver\('(\w+)'", adaptador)
    # La lista exacta (pantalla 691eb09, Diego 7.32): gsaBandejaAsignar salió con la bandeja de gases por PDF (Diego 7.29); evAbrir
    # (el ➕ de ANEXAR_EVENTO) entró con el barrido de la pestaña vieja; _evLlaveRefrescar, evCerrar, evVolver y evTipo, con
    # el anexo que no se pierde cuando Coordinación vence (N1 de la 2ª revisión de la 7.32).
    assert sorted(nombres) == sorted([
        "abrirPanel", "escalaDesdeTarjeta", "medirDesdeTarjeta", "evAbrir", "egreso", "identAbrir", "historiaAbrir", "metasAbrir",
        "labPegarAbrir", "eqFechaMenu", "eqElegir", "stkAbrirCama", "renderGrid", "_eqRender", "mover",
        "coordEntrar", "evLlaveEntrar", "_evLlaveRefrescar", "evCerrar", "evVolver", "evTipo"]), nombres
    faltan = [n for n in nombres if not re.search(r"\bfunction\s+" + re.escape(n) + r"\s*\(", html)]
    assert faltan == [], faltan
    assert re.search(r"\blet\s+MOVECAMA\b", html)
    # Lo que usa el código del segundo factor (punto 8 del adaptador): la función por la que pasan las dos puertas, con su
    # firma y lo que manda; los dos campos de clave junto a los que se agrega el código; y el bolsillo de la sesión.
    assert "function _coordEntrarCon(usuario, clave, ok, fail){\n  gs('COORD_ENTRAR',{usuario:usuario, clave:clave}, r=>{" in html
    assert len(re.findall(r"(?<!function )\b_coordEntrarCon\(", html)) == 2
    for pieza in ('id="coordClave"', 'id="evLlaveClave"', "let COORD_TK = null", "function _coordBolsilloBorrar()"):
        assert html.count(pieza) == 1, pieza
    # Lo que usa el anexo pendiente del ➕ (N1): las partes del popup y sus variables, y que evTipo borre lo escrito.
    for pieza in ('id="evForm"', 'id="evLista"', 'id="evLlave"', 'id="evTitulo"', "let _evCama=null,_evTipo=null,"):
        assert html.count(pieza) == 1, pieza
    assert "['evProc','evProcSel','evCultTipo','evCultHall','evDet'].forEach(id=>{ const e=$(id); if(e) e.value=''; });" in html
    # Lo que usa «Confirmar en mi teléfono» (punto 9): el botón «Entrar» de la puerta, y lo que fija la sesión como
    # _coordEntrarCon de Diego.
    assert re.search(r'id="coordPuerta"[\s\S]{0,2500}?<button type="button" class="btn btn-p"[^>]*onclick="coordEntrar\(\)"', html)
    for pieza in ("let _coordUltimaAct = 0", "function _coordBolsilloGuardar()", "function coordInit()",
                  "async function coordCambiarClavePedir(obligatorio)", "function renderPlantBar()"):
        assert html.count(pieza) == 1, pieza


def test_confirmar_en_el_telefono_en_el_adaptador():
    """Punto 9 (Manuel, 17-dic-2026): el adaptador pide y consulta con las dos acciones nuevas, cada ~2 s, y el secreto de
    la solicitud no se guarda en el navegador ni sale a la consola (la e2e e2e/rce-coord-telefono.cjs lo prueba entero)."""
    import re
    js = (pagina.AQUI / "adaptador.js").read_text(encoding="utf-8")
    cabecera = js.split("*/", 1)[0]
    assert " 9. Entrar a Coordinación confirmando en el teléfono" in cabecera
    assert "apiDjango('COORD_SOLICITAR', {})" in js and "apiDjango('COORD_SOLICITUD', { solicitud: este.secreto })" in js
    assert "var SONDEO_MS = 2000;" in js
    assert "if (document.hidden) { este.timer = setTimeout" in js   # con la pestaña oculta no consulta
    assert "PIN" not in js.split("// ── 9. Entrar confirmando en el teléfono", 1)[1].split("envolver('renderGrid'", 1)[0]
    bloque = js.split("// ── 9. Entrar confirmando en el teléfono", 1)[1].split("envolver('renderGrid'", 1)[0]
    assert not re.search(r"localStorage|sessionStorage|console\.", bloque)
    assert "textContent" in bloque and "innerHTML" not in bloque
    assert "pararTelefono('')" in js.split("function olvidarCoordinacion()", 1)[1].split("}", 1)[0]


@con_bases
def test_lo_que_lee_la_pantalla_7_32(client, equipo, reloj_fijo, monkeypatch):
    """Los nombres y la forma que usa la pantalla de la 7.32 por la puerta real: `campos[].hora` de COORD_FICHA, la
    corrección de SOLO la hora de ingreso, `fueraDeRango` de COORD_CORREGIR y `avisoIngreso` de GUARDAR_EVOLUCION."""
    from rce.logica import coordinacion
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "COO"})
    _entrar(client)
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "5", "OCUPADA": True, "PATIENT_ID": "pid-inv", "NOMBRE": "Paciente Inventado",
                                   "FECHA_INGRESO": "2026-12-05", "TS_INGRESO": "2026-12-05 09:00"})
    repo.insertar("EVALUACIONES", {"ID_EVAL": "eval-inv", "ID_CAMA": "5", "PATIENT_ID": "pid-inv", "ESCALA": "MRC",
                                   "FECHA": "2026-12-05", "TURNO": "Dia", "TOTAL": "48"})

    def ingreso_en_ficha():
        ficha = _api(client, "COORD_FICHA", {"patientId": "pid-inv", "idCama": "5"}, persona=KINE)["data"]
        return next(c for c in ficha["campos"] if c["campo"] == "FECHA_INGRESO")

    c = ingreso_en_ficha()
    assert (c["tipo"], c["valor"], c["hora"], c["corregido"]) == ("fecha", "2026-12-05", "09:00", False)
    r = _api(client, "COORD_CORREGIR", {"patientId": "pid-inv", "cambios": {"FECHA_INGRESO": "2026-12-05"},
                                        "horas": {"FECHA_INGRESO": "22:30"}}, persona=KINE)["data"]
    assert (r["corregidos"], r["fueraDeRango"], r["idCama"]) == (1, 1, "5")
    c = ingreso_en_ficha()
    assert (c["valor"], c["hora"], c["corregido"]) == ("2026-12-05", "22:30", True)
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"FECHA_INGRESO": "", "TS_INGRESO": ""})
    r = _api(client, "GUARDAR_EVOLUCION", {"ID_CAMA": "5", "TURNO_KEY": "2026-12-10-Dia", "PATIENT_ID": "pid-inv",
                                           "PAC_NOMBRE": "Paciente Inventado", "PLAN_FIRMA_KINE": "KU1"}, persona=KINE)
    assert r["ok"] and isinstance(r["data"]["avisoIngreso"], str) and "fecha de ingreso" in r["data"]["avisoIngreso"], r


# --- Ingreso m4 (revisión del PR #64): la sesión nace ya marcada como de pantalla ----------------------------------

def _escuchar_sesiones():
    """Anota cada post_save de Sesion: (creada, pantalla, ultimo_uso) tal como se guardó."""
    from django.db.models.signals import post_save
    guardadas = []

    def anotar(sender, instance, created, **kw):
        guardadas.append((created, instance.pantalla, instance.ultimo_uso))

    post_save.connect(anotar, sender=Sesion, weak=False)
    return guardadas, lambda: post_save.disconnect(anotar, sender=Sesion)


@con_bases
def test_ingreso_crea_la_sesion_de_pantalla_en_una_sola_escritura(client, equipo, reloj_fijo):
    from django.db import connections
    from django.test.utils import CaptureQueriesContext
    guardadas, soltar = _escuchar_sesiones()
    try:
        with CaptureQueriesContext(connections["default"]) as q:
            assert _entrar(Client())["ok"]
    finally:
        soltar()
    assert guardadas == [(True, True, AHORA)]   # nace con pantalla=True y uso ahora: nunca existe como sesión del celular
    escrituras = [x["sql"] for x in q.captured_queries if "movil_sesion" in x["sql"]
                  and x["sql"].lstrip().upper().startswith(("INSERT", "UPDATE"))]
    assert len(escrituras) == 1 and escrituras[0].lstrip().upper().startswith("INSERT"), escrituras


@con_bases
def test_sin_firma_activa_no_se_crea_ninguna_sesion(client, equipo, reloj_fijo):
    guardadas, soltar = _escuchar_sesiones()
    try:
        r = _entrar(Client(), correo=SIN_FIRMA)
    finally:
        soltar()
    assert r["codigo"] == "NO_AUTORIZADO" and guardadas == [] and not Sesion.objects.exists()
    # Menor 4 de la revisión del PR #69: el intento con PIN correcto y sin firma queda en la auditoría del ingreso.
    auditoria = [(f.get("usuario"), f.get("accion")) for f in repo.leer("MOVIL_AUDITORIA")]
    assert (SIN_FIRMA, "login_sin_permiso") in auditoria and (SIN_FIRMA, "login") not in auditoria


@con_bases
def test_la_firma_se_consulta_una_sola_vez_y_nunca_sale_vacia(client, equipo, reloj_fijo, monkeypatch):
    """Menor 3 de la revisión del PR #69: si la firma se desactiva entre `admitir` y la respuesta, no debe quedar una
    sesión abierta que responda `firma: null`. La firma que se valida es la que se entrega."""
    from rce.pantalla import vistas
    respuestas = iter(["KU1", None])
    llamadas = []

    def firma(correo):
        llamadas.append(correo)
        return next(respuestas)

    monkeypatch.setattr(vistas, "firma_de_email", firma)
    r = _entrar(Client())
    assert r == {"ok": True, "correo": KINE, "firma": "KU1"} and llamadas == [KINE]


def test_el_hash_de_relleno_existe_al_cargar_el_modulo():
    """Menor 1 de la revisión del PR #69: el relleno no se crea en el primer correo inexistente (esa primera respuesta
    haría dos hashes y sería una señal única por proceso)."""
    assert isinstance(ingreso._RELLENO, str) and ingreso._RELLENO.count("$") >= 2


# --- «Olvidé mi contraseña»: código por correo (MOVIL_CODIGO_CORREO) -----------------------------------------------------

NUEVA = "clave-inventada-2"
CODIGO_MALO = {"ok": False, "error": "El código no es correcto o ya venció. Pide otro.", "codigo": "CODIGO_INCORRECTO"}


@pytest.fixture
def con_codigo(settings, equipo, monkeypatch):
    """Encendido, con un servidor de correo inventado. Devuelve lo enviado: [(para, código)]."""
    settings.MOVIL_SIN_LLAVE = settings.MOVIL_CODIGO_CORREO = True
    enviados = []

    class Buzon:
        def enviar(self, para, clave):
            enviados.append((para, clave))

        def viva(self):
            return True

        def cerrar(self):
            pass

    monkeypatch.setattr(correos, "Conexion", Buzon)
    return enviados


def _config(c):
    return json.loads(c.get("/rce/").content.decode().split('id="rce-adaptador-cfg">')[1].split("</script>")[0])


def _recibir(c, enviados, para=KINE, ahora=AHORA):
    assert _post(c, "/rce/codigo", {"correo": para}) == {"ok": True}
    codigo.despachar(ahora)
    return [clave for quien, clave in enviados if quien == para][-1]


def _otro(clave):
    return "11111111" if clave == "00000000" else "00000000"


@con_bases
@pytest.mark.parametrize("sin_llave, interruptor", [(False, False), (True, False), (False, True)])
def test_codigo_apagado_todo_sigue_igual(client, indice, equipo, reloj_fijo, settings, sin_llave, interruptor):
    settings.MOVIL_SIN_LLAVE, settings.MOVIL_CODIGO_CORREO = sin_llave, interruptor
    assert set(_config(client)) == {"csrf", "sesion", "minutosSinUso", "largoPin", "soloLectura"}
    for ruta, cuerpo in (("/rce/codigo", {"correo": KINE}),
                         ("/rce/clave", {"correo": KINE, "codigo": "12345678", "pinNuevo": NUEVA})):
        assert _post(client, ruta, cuerpo)["codigo"] == "NO_DISPONIBLE"
    assert not CodigoCorreo.objects.exists() and not Intento.objects.exists()
    assert _entrar(client)["ok"]


@con_bases
def test_codigo_encendido_recupera_la_clave_y_entra(client, indice, con_codigo, reloj_fijo):
    assert _config(client)["codigoCorreo"] is True
    otro_pc = Client()
    assert _entrar(otro_pc)["ok"]
    clave = _recibir(client, con_codigo)
    assert _entrar(otro_pc)["ok"]   # pedirlo no cambia nada
    r = client.post("/rce/clave", data=json.dumps({"correo": KINE, "codigo": clave, "pinNuevo": NUEVA}),
                    content_type="text/plain;charset=utf-8")
    assert r.json() == {"ok": True} and sesion.COOKIE not in r.cookies   # no abre sesión
    assert not Sesion.objects.filter(correo=KINE).exists()   # cierra las que había, también en otros equipos
    assert _entrar(client)["codigo"] == "CREDENCIALES"
    assert _entrar(client, pin=NUEVA)["ok"]
    assert _post(client, "/rce/clave", {"correo": KINE, "codigo": clave, "pinNuevo": NUEVA + "x"}) == CODIGO_MALO   # un solo uso


@con_bases
def test_codigo_no_revela_si_el_correo_existe(client, con_codigo, reloj_fijo):
    nadie = "nadie@inventado.test"
    clave = _recibir(client, con_codigo)
    assert _post(client, "/rce/codigo", {"correo": nadie}) == {"ok": True}
    codigo.despachar(AHORA)
    assert [para for para, _ in con_codigo] == [KINE]
    for quien in (KINE, nadie, SIN_FIRMA, "", None):
        assert _post(client, "/rce/clave", {"correo": quien, "codigo": _otro(clave), "pinNuevo": NUEVA}) == CODIGO_MALO
    for malo in ("", "sin-arroba", None, 5):
        assert _post(client, "/rce/codigo", {"correo": malo})["error"] == "Escribe tu correo completo."


@con_bases
def test_codigo_mismos_topes_que_la_app(client, con_codigo, reloj_fijo, settings):
    for _ in range(3):   # uno por minuto: la respuesta es la misma y no se encola
        assert _post(client, "/rce/codigo", {"correo": KINE}) == {"ok": True}
    assert CodigoCorreo.objects.count() == 1
    codigo.despachar(AHORA)
    clave = con_codigo[-1][1]
    for _ in range(codigo.MAX_INTENTOS):
        assert _post(client, "/rce/clave", {"correo": KINE, "codigo": _otro(clave), "pinNuevo": NUEVA}) == CODIGO_MALO
    assert _post(client, "/rce/clave", {"correo": KINE, "codigo": clave, "pinNuevo": NUEVA}) == CODIGO_MALO   # gastado
    assert _entrar(client)["ok"]   # errar el código no bloquea la clave
    settings.MOVIL_LIMITE_FALLOS_ORIGEN = settings.MOVIL_CODIGO_LIMITE_ORIGEN = (1, timedelta(minutes=15))
    assert _post(client, "/rce/codigo", {"correo": OTRA})["codigo"] == "OCUPADO_REINTENTAR"
    assert _post(client, "/rce/clave", {"correo": OTRA, "codigo": clave, "pinNuevo": NUEVA})["codigo"] == "OCUPADO_REINTENTAR"


@con_bases
def test_codigo_vencido_corto_y_anulado_por_un_pin_temporal(client, con_codigo, reloj_fijo):
    clave = _recibir(client, con_codigo)
    corta = _post(client, "/rce/clave", {"correo": KINE, "codigo": clave, "pinNuevo": "a" * 7})
    assert corta["codigo"] == "VALIDACION" and "8 caracteres" in corta["error"]
    reloj_fijo["ahora"] = AHORA + timedelta(minutes=codigo.MINUTOS_VIGENCIA)
    assert _post(client, "/rce/clave", {"correo": KINE, "codigo": clave, "pinNuevo": NUEVA}) == CODIGO_MALO
    otra = _recibir(client, con_codigo, para=OTRA, ahora=reloj_fijo["ahora"])
    temporal = ingreso.emitir_pin_temporal(OTRA, reloj_fijo["ahora"])
    assert _post(client, "/rce/clave", {"correo": OTRA, "codigo": otra, "pinNuevo": NUEVA}) == CODIGO_MALO
    assert _post(client, "/rce/pin", {"correo": OTRA, "pinTemporal": temporal, "pinNuevo": NUEVA}) == {"ok": True}


@con_bases
def test_codigo_exige_csrf_y_post(con_codigo, reloj_fijo):
    c = Client(enforce_csrf_checks=True)
    for ruta in ("/rce/codigo", "/rce/clave"):
        assert c.post(ruta, data=json.dumps({"correo": KINE}), content_type="text/plain").status_code == 403
        assert c.get(ruta).status_code == 405
    assert not CodigoCorreo.objects.exists()
