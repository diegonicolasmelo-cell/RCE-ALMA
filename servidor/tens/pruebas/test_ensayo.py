"""Modo de ensayo (Tarea 8): las rutas de control de scripts/tens-servidor-ensayo.cjs y la siembra de preparar()."""
import json

import pytest

from tens import reloj
from tens.models import CensoEnsayo, Paciente, Persona
from tens.pruebas.conftest import LLAVE, PIN

RUTAS = [("post", "/_ensayo/censo"), ("post", "/_ensayo/reloj"), ("post", "/_ensayo/apagar-censo"),
         ("get", "/_ensayo/registros"), ("get", "/_ensayo/pertenencias")]


def _post(client, ruta, cuerpo):
    return client.post(ruta, data=json.dumps(cuerpo), content_type="text/plain;charset=utf-8")


@pytest.fixture
def ensayo(settings, llave, db):
    """KAPTUS_ENSAYO encendido, estado del modo de ensayo limpio y reloj real al terminar."""
    from tens import ensayo as modulo

    settings.KAPTUS_ENSAYO = True
    modulo.reiniciar()
    yield modulo
    modulo.reiniciar()
    reloj.fijar(None)


def _fila(pid, cama, edad=50, sexo="F", ingreso="2026-12-08T13:00:00.000Z"):
    return {"pid": pid, "cama": cama, "ingreso": ingreso, "sexo": sexo, "edad": edad}


def _sincronizar(client, sesion):
    return _post(client, "/exec", {"llave": LLAVE, "accion": "sincronizar", "sesion": sesion, "registros": [],
                                   "desde": ""}).json()


def _entrar(client, correo="tens1@ensayo.cl"):
    r = _post(client, "/exec", {"llave": LLAVE, "accion": "entrar", "correo": correo, "pin": PIN}).json()
    assert r["ok"] is True, r
    return r


@pytest.mark.parametrize("metodo,ruta", RUTAS)
def test_rutas_de_ensayo_dan_404_sin_la_variable(client, settings, db, metodo, ruta):
    settings.KAPTUS_ENSAYO = False
    if metodo == "get":
        r = client.get(ruta)
    else:
        r = client.post(ruta, data=json.dumps({"iso": None, "filas": []}), content_type="text/plain;charset=utf-8")
    assert r.status_code == 404
    assert reloj.ahora() is not None and CensoEnsayo.objects.count() == 0


def test_reloj_fijado_se_refleja_en_servidorEn(client, ensayo, dotacion, persona_activa):
    persona_activa("tens1@ensayo.cl")
    r = _post(client, "/_ensayo/reloj", {"iso": "2026-12-10T15:00:00.000Z"})
    assert r.status_code == 200
    assert r.json()["ok"] is True and r.json()["servidorEn"].startswith("2026-12-10T15:00:0")
    entrada = _entrar(client)
    assert entrada["servidorEn"].startswith("2026-12-10T15:00:0")
    assert entrada["vence"].startswith("2026-12-11T04:00:0")  # 13 horas después
    # Hora mal formada → 400 FORMATO y el reloj no cambia; null vuelve al reloj real.
    r = _post(client, "/_ensayo/reloj", {"iso": "no es hora"})
    assert r.status_code == 400 and r.json() == {"ok": False, "error": "FORMATO"}
    assert reloj.ahora().isoformat().startswith("2026-12-10T15:00:0")
    r = _post(client, "/_ensayo/reloj", {"iso": None})
    assert r.status_code == 200 and not r.json()["servidorEn"].startswith("2026-12-10T15:00")


def test_censo_de_ensayo_reemplaza_y_refresca(client, ensayo, dotacion, persona_activa, monkeypatch):
    persona_activa("tens1@ensayo.cl")
    _post(client, "/_ensayo/reloj", {"iso": "2026-12-10T15:00:00.000Z"})
    seis = [_fila(f"pid-0{i}", i) for i in range(1, 7)]
    r = _post(client, "/_ensayo/censo", {"filas": seis})
    assert r.status_code == 200 and r.json() == {"ok": True, "ocupadas": 6}
    assert CensoEnsayo.objects.count() == 6 and Paciente.objects.filter(ocupando=True).count() == 6

    # Egreso: pid-06 sale del origen → la copia lo deja sin cama.
    r = _post(client, "/_ensayo/censo", {"filas": seis[:5]})
    assert r.json() == {"ok": True, "ocupadas": 5}
    assert CensoEnsayo.objects.count() == 5 and Paciente.objects.get(pid="pid-06").ocupando is False

    # Filas que no son lista → 400 FORMATO; una fila mala → FORMATO_CENSO sin tocar ni el origen ni la copia.
    r = _post(client, "/_ensayo/censo", {"filas": "x"})
    assert r.status_code == 400 and r.json() == {"ok": False, "error": "FORMATO"}
    r = _post(client, "/_ensayo/censo", {"filas": [{"pid": "pid-01", "cama": "uno"}]})
    assert r.json() == {"ok": False, "error": "FORMATO_CENSO"} and CensoEnsayo.objects.count() == 5

    sesion = _entrar(client)["sesion"]
    censo_en = _sincronizar(client, sesion)["censoEn"]

    # Censo apagado: /_ensayo/censo cambia el origen pero no la copia; censoEn se conserva.
    r = _post(client, "/_ensayo/apagar-censo", {})
    assert r.json() == {"ok": True, "apagado": True}
    r = _post(client, "/_ensayo/censo", {"filas": seis})
    assert r.json() == {"ok": False, "error": "CENSO_APAGADO"}
    assert CensoEnsayo.objects.count() == 6 and Paciente.objects.get(pid="pid-06").ocupando is False

    # Más de 60 s después, con el censo apagado, atender una petición no refresca.
    t = [1000.0]
    monkeypatch.setattr(ensayo, "_monotono", lambda: t[0])
    ensayo.marcar_refresco()
    t[0] += 61
    _post(client, "/_ensayo/reloj", {"iso": "2026-12-10T15:05:00.000Z"})
    s = _sincronizar(client, sesion)
    assert s["censoEn"] == censo_en
    assert {p["pid"]: p["ocupando"] for p in s["pacientes"]}["pid-06"] is False

    # Encendido: refresca de inmediato desde el origen.
    r = _post(client, "/_ensayo/apagar-censo", {"apagado": False})
    assert r.json() == {"ok": True, "apagado": False}
    s = _sincronizar(client, sesion)
    assert s["censoEn"] != censo_en and s["censoEn"].startswith("2026-12-10T15:05:0")
    assert all(p["ocupando"] for p in s["pacientes"]) and len(s["pacientes"]) == 6

    # Al atender una petición: antes de 60 s no refresca; después sí, desde CensoEnsayo.
    CensoEnsayo.objects.filter(pid="pid-05").delete()
    t[0] += 30
    _post(client, "/_ensayo/reloj", {"iso": "2026-12-10T15:06:00.000Z"})
    s = _sincronizar(client, sesion)
    assert {p["pid"]: p["ocupando"] for p in s["pacientes"]}["pid-05"] is True
    t[0] += 31
    s = _sincronizar(client, sesion)
    assert {p["pid"]: p["ocupando"] for p in s["pacientes"]}["pid-05"] is False
    assert s["censoEn"].startswith("2026-12-10T15:06:0")


def test_registros_de_ensayo_lista_lo_guardado(client, ensayo, dotacion, persona_activa, censo_de_seis):
    persona_activa("tens1@ensayo.cl")
    sesion = _entrar(client)["sesion"]
    reg = {"id": "r-1", "pid": "pid-01", "cama": 1, "tipo": "PERDIDA", "horaControl": reloj.ahora().isoformat(),
           "clase": "DIURESIS", "ml": 100}
    r = _post(client, "/exec", {"llave": LLAVE, "accion": "sincronizar", "sesion": sesion, "registros": [reg]})
    assert r.json()["aceptados"] == ["r-1"]
    r = client.get("/_ensayo/registros")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["ok"] is True and [x["id"] for x in cuerpo["registros"]] == ["r-1"]
    assert cuerpo["registros"][0]["autor"] == "tens1@ensayo.cl" and cuerpo["registros"][0]["ml"] == 100
    # Un método o una ruta que no corresponde → 404 RUTA, como el servidor de ensayo.
    assert client.post("/_ensayo/registros", data="{}", content_type="text/plain").status_code == 404
    assert client.get("/_ensayo/censo").status_code == 404
    # Un cuerpo que no es un objeto → 200 FORMATO.
    r = client.post("/_ensayo/reloj", data="[1]", content_type="text/plain")
    assert r.status_code == 200 and r.json() == {"ok": False, "error": "FORMATO"}


def test_pertenencias_de_ensayo_lista_la_hoja_con_correo(client, ensayo, dotacion, persona_activa, censo_de_seis):
    """GET /_ensayo/pertenencias: la hoja PERTENENCIAS tal cual (como almacen.leer), con el correo del autor."""
    persona_activa("tens1@ensayo.cl")
    sesion = _entrar(client)["sesion"]
    escrito = reloj.ahora().isoformat()
    filas = [{"id": "p-1", "pid": "pid-01", "tipo": "VERSION", "texto": "Lentes\nAudífonos", "previo": None,
              "escritoEn": escrito},
             {"id": "p-2", "pid": "pid-01", "tipo": "VERSION", "texto": "Lentes", "previo": "p-1",
              "escritoEn": escrito}]
    r = _post(client, "/exec", {"llave": LLAVE, "accion": "sincronizar", "sesion": sesion, "registros": [],
                                "desde": "", "pertenencias": filas}).json()
    assert r["pertenencias"]["aceptados"] == ["p-1", "p-2"]
    assert all("correo" not in f for f in r["pertenencias"]["filas"])

    r = client.get("/_ensayo/pertenencias")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["ok"] is True and [f["id"] for f in cuerpo["pertenencias"]] == ["p-1", "p-2"]
    primera = cuerpo["pertenencias"][0]
    assert list(primera) == ["id", "pid", "cama", "version", "tipo", "texto", "entrega", "recibe", "anticipada",
                             "cerrada", "previo", "autor", "correo", "escritoEn", "en"]
    assert primera["correo"] == "tens1@ensayo.cl" and primera["autor"] == "TENS Uno"
    assert primera["previo"] is None and primera["entrega"] == "" and primera["recibe"] == ""
    assert primera["anticipada"] is False and primera["cerrada"] is False
    assert primera["cama"] == 1 and primera["version"] == 1 and primera["texto"] == "Lentes\nAudífonos"
    assert cuerpo["pertenencias"][1]["previo"] == "p-1" and cuerpo["pertenencias"][1]["version"] == 2
    # Solo GET, como el servidor de ensayo.
    assert client.post("/_ensayo/pertenencias", data="{}", content_type="text/plain").status_code == 404


def test_siembra_igual_que_el_servidor_de_node(db, llave):
    from tens import ensayo
    from tens.servicio import acceso

    ensayo.reiniciar()
    ensayo.sembrar()
    personas = list(Persona.objects.order_by("correo"))
    assert [(p.correo, p.nombre, p.turno, p.rol, p.estado) for p in personas] == [
        ("tens1@ensayo.cl", "TENS Uno (ensayo)", "T1", "TENS", "ACTIVA"),
        ("tens2@ensayo.cl", "TENS Dos (ensayo)", "T2", "TENS", "ACTIVA"),
        ("tens3@ensayo.cl", "TENS Tres (ensayo)", "T3", "TENS", "ACTIVA"),
    ]
    assert all(p.pin and not p.codigo_huella and p.fallos == 0 and not p.bloqueada for p in personas)
    for correo in ("tens1@ensayo.cl", "tens2@ensayo.cl", "tens3@ensayo.cl"):
        r = acceso.entrar({"correo": correo, "pin": PIN}, reloj.ahora())
        assert r["ok"] is True
    origen = list(CensoEnsayo.objects.order_by("pid").values_list("pid", "cama", "sexo", "edad"))
    assert origen == [("pid-01", 1, "F", 67), ("pid-02", 2, "M", 54), ("pid-03", 3, "M", 71),
                      ("pid-04", 4, "F", 38), ("pid-05", 5, "F", 82), ("pid-06", 6, "M", 45)]
    copia = list(Paciente.objects.order_by("pid").values_list("pid", "rango_edad", "ocupando"))
    assert copia == [("pid-01", "65–69", True), ("pid-02", "50–54", True), ("pid-03", "70–74", True),
                     ("pid-04", "35–39", True), ("pid-05", "80 y más", True), ("pid-06", "45–49", True)]


def test_censo_inicial_como_new_date_local():
    """ingreso = día local de `ahora` menos n, a la hora h (America/Santiago), como censoInicial()."""
    from datetime import datetime, timezone

    from tens import ensayo

    filas = ensayo.censo_inicial(datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc), "America/Santiago")
    assert [f["ingreso"] for f in filas] == [
        "2026-12-07T13:00:00.000Z", "2026-12-08T18:00:00.000Z", "2026-12-05T12:00:00.000Z",
        "2026-12-10T01:00:00.000Z", "2026-12-03T14:00:00.000Z", "2026-12-10T06:00:00.000Z"]


def test_debug_solo_no_enciende_el_ensayo_ni_cors(client, settings, db, monkeypatch, settings_sin_secretos):
    """Revisión ronda 1: con DEBUG=true y sin KAPTUS_ENSAYO ni KAPTUS_ORIGENES, nada de /_ensayo/* ni CORS "*"."""
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.delenv("KAPTUS_ENSAYO", raising=False)
    monkeypatch.delenv("KAPTUS_ORIGENES", raising=False)
    modulo = settings_sin_secretos()
    assert modulo.KAPTUS_ENSAYO is False and modulo.KAPTUS_ORIGENES == []
    settings.KAPTUS_ENSAYO = modulo.KAPTUS_ENSAYO
    settings.KAPTUS_ORIGENES = modulo.KAPTUS_ORIGENES
    r = client.post("/_ensayo/reloj", data='{"iso": "2026-12-10T15:00:00.000Z"}', content_type="text/plain",
                    HTTP_ORIGIN="https://malo.cl")
    assert r.status_code == 404 and "Access-Control-Allow-Origin" not in r.headers
    r = client.post("/exec", data='{"accion": "x"}', content_type="text/plain", HTTP_ORIGIN="https://malo.cl")
    assert "Access-Control-Allow-Origin" not in r.headers


def test_kaptus_ensayo_1_enciende_el_ensayo_y_cors(monkeypatch, settings_sin_secretos):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("KAPTUS_ENSAYO", "1")
    monkeypatch.delenv("KAPTUS_ORIGENES", raising=False)
    modulo = settings_sin_secretos()
    assert modulo.KAPTUS_ENSAYO is True and modulo.KAPTUS_ORIGENES == ["*"]
