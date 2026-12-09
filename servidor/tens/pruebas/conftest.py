import hashlib
import importlib
import secrets
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tens.formato import iso
from tens.models import CensoEnsayo, Persona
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


@pytest.fixture
def settings_produccion(monkeypatch):
    """Recarga `kaptus.settings` con DEBUG vacío y variables de ensayo (sin secretos reales) y devuelve el módulo.
    Al terminar restaura el módulo original para no contaminar otras pruebas."""
    original = sys.modules.get("kaptus.settings")
    for nombre, valor in {
        "DEBUG": "", "SECRET_KEY": "ensayo-secret", "KAPTUS_LLAVE_HASH": "ensayo-hash",
        "KAPTUS_PIMIENTA": "ensayo-pimienta", "ALLOWED_HOSTS": "kaptus.e.test",
        "KAPTUS_HTTPS_CABECERA": "", "KAPTUS_IP_CABECERA": "",
    }.items():
        monkeypatch.setenv(nombre, valor)

    def importar():
        sys.modules.pop("kaptus.settings", None)
        return importlib.import_module("kaptus.settings")

    modulo = importar()
    modulo.recargar = importar
    yield modulo
    monkeypatch.undo()
    sys.modules.pop("kaptus.settings", None)
    if original is not None:
        sys.modules["kaptus.settings"] = original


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


@pytest.fixture
def pedir(db, llave):
    """pedir(cuerpo, ahora=AHORA, con_llave=True) -> dict. Con con_llave=False el cuerpo va tal cual (puede no
    ser un dict), para probar cuerpos rotos."""

    def hacer(cuerpo, ahora=AHORA, con_llave=True):
        if con_llave:
            cuerpo = {"llave": llave, **cuerpo}
        from tens.servicio.procesar import procesar

        return procesar(cuerpo, ahora)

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
    """pid-01…pid-06 como el servidor de ensayo: filas de CensoEnsayo (la fuente ficticia) y la copia que
    deja censo.refrescar (solo rango de edad, CENSO_EN = AHORA)."""
    from tens.formato import leer_iso
    from tens.servicio import censo

    filas = _censo_inicial()
    for fila in filas:
        CensoEnsayo.objects.create(pid=fila["pid"], cama=fila["cama"], ingreso=leer_iso(fila["ingreso"]),
                                   sexo=fila["sexo"], edad=fila["edad"])
    assert censo.refrescar(AHORA, filas) == {"ok": True, "ocupadas": 6}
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


@pytest.fixture
def sincronizar_con(pedir):
    """sincronizar_con(sesion, registros, ahora=AHORA, desde="") -> dict, como sincronizar() de logica.test.ts
    (pasa por el despacho de `pedir`, con la llave)."""

    def hacer(sesion, registros, ahora=AHORA, desde=""):
        return pedir({"accion": "sincronizar", "sesion": sesion, "registros": registros, "desde": desde}, ahora)

    return hacer
