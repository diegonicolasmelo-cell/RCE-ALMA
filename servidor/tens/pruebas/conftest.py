import hashlib
import importlib
import secrets
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tens.formato import iso
from tens.logica.censo import paciente_desde_fila
from tens.models import CensoEnsayo, Paciente, Persona
from tens.pruebas.fabrica import AHORA, ZONA

LLAVE = "ensayo"
PIN = "1234"


@pytest.fixture
def settings_sin_secretos(monkeypatch):
    """Devuelve una función que importa los ajustes con DEBUG apagado y sin secretos."""
    for nombre in ("DEBUG", "SECRET_KEY", "KAPTUS_LLAVE_HASH", "KAPTUS_PIMIENTA"):
        monkeypatch.delenv(nombre, raising=False)

    def importar():
        sys.modules.pop("kaptus.settings", None)
        return importlib.import_module("kaptus.settings")

    yield importar
    monkeypatch.undo()
    sys.modules.pop("kaptus.settings", None)


# ---------------------------------------------------------------------------
# Ingreso y sesiones (Tarea 4). Imitan preparar()/pedir()/activar()/registro() de logica.test.ts.
# ---------------------------------------------------------------------------

@pytest.fixture
def llave(settings):
    """La llave de la unidad es «ensayo» (como el servidor de ensayo); el servidor guarda solo su sha256."""
    settings.KAPTUS_LLAVE_HASH = hashlib.sha256(LLAVE.encode()).hexdigest()
    settings.KAPTUS_PIMIENTA = "pimienta-de-prueba"
    return LLAVE


@pytest.fixture
def dotacion(db):
    """Las dos personas de preparar() en logica.test.ts, sin activar."""
    return [
        Persona.objects.create(correo="tens1@ensayo.cl", nombre="TENS Uno", turno="T1", rol="TENS", estado="ACTIVA"),
        Persona.objects.create(correo="tens2@ensayo.cl", nombre="TENS Dos", turno="T2", rol="TENS", estado="ACTIVA"),
    ]


@pytest.fixture
def persona_activa(db, llave):
    """persona_activa(correo, pin="1234", ahora=AHORA) -> Persona: la crea si falta y la activa con un código
    de coordinación, como activar() de logica.test.ts y preparar() del servidor de ensayo."""
    from tens.servicio import acceso, coordinacion

    def crear(correo, pin=PIN, ahora=AHORA):
        p = Persona.objects.filter(correo=correo.strip().lower()).first()
        if p is None:
            nombre = correo.split("@")[0].upper()
            p = Persona.objects.create(correo=correo, nombre=nombre, turno="T1", rol="TENS", estado="ACTIVA")
        codigo = coordinacion.codigo_activacion(correo, ahora)
        assert isinstance(codigo, str)
        r = acceso.activar({"accion": "activar", "correo": correo, "codigo": codigo, "pin": pin}, ahora)
        assert r["ok"] is True, r
        p.refresh_from_db()
        return p

    return crear


def _procesar(cuerpo, ahora):
    """Mismo orden que tensProcesar de Logica.gs: LLAVE → acción → ACCION; una excepción → INTERNO.
    (El punto de entrada HTTP real lo porta la Tarea 7.)"""
    from tens.servicio import acceso

    acciones = {
        "entrar": acceso.entrar,
        "activar": acceso.activar,
        "salir": acceso.salir,
        # Tarea 6: "sincronizar": sincronizar.sincronizar,
    }
    try:
        if not acceso.llave_valida(cuerpo):
            return {"ok": False, "error": "LLAVE"}
        accion = acciones.get(cuerpo.get("accion")) if isinstance(cuerpo.get("accion"), str) else None
        if accion is None:
            return {"ok": False, "error": "ACCION"}
        return accion(cuerpo, ahora)
    except Exception:  # noqa: BLE001 — como el try/catch de tensProcesar
        return {"ok": False, "error": "INTERNO"}


@pytest.fixture
def pedir(db, llave):
    """pedir(cuerpo, ahora=AHORA, con_llave=True) -> dict. Con con_llave=False el cuerpo va tal cual (puede no
    ser un dict), para probar cuerpos rotos."""

    def hacer(cuerpo, ahora=AHORA, con_llave=True):
        if con_llave:
            cuerpo = {"llave": llave, **cuerpo}
        return _procesar(cuerpo, ahora)

    return hacer


@pytest.fixture
def sesion_tens1(dotacion, persona_activa, pedir):
    """Token de tens1@ensayo.cl ya dentro (PIN 1234)."""
    persona_activa("tens1@ensayo.cl")
    r = pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN})
    assert r["ok"] is True, r
    return r["sesion"]


def _censo_inicial(ahora=AHORA):
    """censoInicial() de scripts/tens-servidor-ensayo.cjs: ingreso = día local de `ahora` menos n, a la hora h."""
    zona = ZoneInfo(ZONA)
    local = ahora.astimezone(zona)

    def dia(n, h):  # new Date(y, m, d - n, h): la resta de días respeta la hora de pared
        return iso(datetime(local.year, local.month, local.day, h, tzinfo=zona) - timedelta(days=n))

    return [
        {"pid": "pid-01", "cama": 1, "ingreso": dia(3, 10), "sexo": "F", "edad": 67},
        {"pid": "pid-02", "cama": 2, "ingreso": dia(2, 15), "sexo": "M", "edad": 54},
        {"pid": "pid-03", "cama": 3, "ingreso": dia(5, 9), "sexo": "M", "edad": 71},
        {"pid": "pid-04", "cama": 4, "ingreso": dia(1, 22), "sexo": "F", "edad": 38},
        {"pid": "pid-05", "cama": 5, "ingreso": dia(7, 11), "sexo": "F", "edad": 82},
        {"pid": "pid-06", "cama": 6, "ingreso": dia(0, 3), "sexo": "M", "edad": 45},
    ]


@pytest.fixture
def censo_de_seis(db):
    """pid-01…pid-06 como el servidor de ensayo: filas de CensoEnsayo (la fuente ficticia) y su Paciente
    (sin edad exacta: solo rango). El servicio de censo nace en la Tarea 5; aquí se escriben las filas directo."""
    from tens.formato import leer_iso
    from tens.servicio import config

    visto_en = iso(AHORA)
    filas = _censo_inicial()
    for fila in filas:
        CensoEnsayo.objects.create(pid=fila["pid"], cama=fila["cama"], ingreso=leer_iso(fila["ingreso"]),
                                   sexo=fila["sexo"], edad=fila["edad"])
        p = paciente_desde_fila(fila, visto_en)
        Paciente.objects.create(pid=p["pid"], cama=p["cama"], ingreso=leer_iso(p["ingreso"]), sexo=p["sexo"],
                                rango_edad=p["rangoEdad"], ocupando=p["ocupando"], visto_en=AHORA)
    config.poner_prop("CENSO_EN", visto_en)
    return [f["pid"] for f in filas]


@pytest.fixture
def registro():
    """registro(**parcial) -> dict con los valores por defecto de registro() en logica.test.ts."""

    def hacer(**parcial):
        base = {
            "id": "r-" + secrets.token_hex(5),
            "pid": "pid-01",
            "cama": 1,
            "tipo": "PERDIDA",
            "horaControl": iso(AHORA - timedelta(minutes=30)),
            "tempC": None,
            "clase": "DIURESIS",
            "ml": 100,
            "noMedida": None,
            "obs": None,
            "autor": "",
            "corrige": None,
            "anulado": False,
            "motivo": None,
            "recibidoEn": None,
            "revisar": False,
        }
        base.update(parcial)
        return base

    return hacer
