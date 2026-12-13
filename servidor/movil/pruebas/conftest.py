"""Fixtures de las pruebas de `movil`. Todo inventado: correos @inventado.test, llaves «…-inventada»."""
import hashlib
import json
from datetime import datetime, timezone

import pytest

from rce.enrutador import ALIAS
from rce.logica import repo

LLAVE_APP = "llave-app-inventada"
LLAVE_ESTACION = "llave-estacion-inventada"
LLAVE_TENS = "llave-tens-inventada"
AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 en Santiago (turno Día)
KINE = "kine.uno@inventado.test"
KINE2 = "kine.dos@inventado.test"
MEDICO = "medico.uno@inventado.test"

# Las pruebas de `movil` tocan la base clínica (hojas MOVIL_*) y la de siempre (PIN, sesiones, límite).
con_bases = pytest.mark.django_db(databases=["default", ALIAS])


def _sha(texto):
    return hashlib.sha256(texto.encode()).hexdigest()


@pytest.fixture
def llaves(settings):
    settings.MOVIL_LLAVE_HASH = _sha(LLAVE_APP)
    settings.MOVIL_LLAVE_ESTACION_HASH = _sha(LLAVE_ESTACION)
    settings.KAPTUS_LLAVE_HASH = _sha(LLAVE_TENS)
    settings.MOVIL_PIMIENTA = "pimienta-inventada"
    settings.MOVIL_EXIGIR_SESION = False
    settings.MOVIL_SIN_LLAVE = False
    settings.MOVIL_PRIMER_PIN = "libre"  # como hoy; las pruebas del PIN temporal lo cambian (revisión G2)


@pytest.fixture
def dotacion(db):
    """MOVIL_USUARIOS inventada: dos kines, un médico, una fila sin nombre y una sin @."""
    filas = [
        {"correo": KINE, "nombre": "Kine Uno Inventada", "turno": "t1", "rol": "kine_clinico", "museo": "SÍ"},
        {"correo": " Kine.Dos@Inventado.test ", "nombre": "Kine Dos", "turno": "T2", "rol": "INTERNO", "tester": True},
        {"correo": MEDICO, "nombre": "Médico Uno Inventado", "turno": "", "rol": "Médico", "museo": 1},
        {"correo": "sin.nombre@inventado.test"},
        {"correo": "sin-arroba", "nombre": "Nadie"},
    ]
    for f in filas:
        repo.insertar("MOVIL_USUARIOS", f)
    return filas


@pytest.fixture
def pedir(client, llaves, monkeypatch):
    """POST /movil/exec con la llave de la app (o la que se pase) y el reloj fijo en AHORA (o el que se pase)."""
    from tens import reloj

    def _pedir(cuerpo, token=LLAVE_APP, ahora=AHORA, crudo=None):
        monkeypatch.setattr(reloj, "ahora", lambda: ahora)
        datos = crudo if crudo is not None else json.dumps({**cuerpo, **({"token": token} if token else {})})
        r = client.post("/movil/exec", data=datos, content_type="text/plain;charset=utf-8")
        assert r.status_code == 200
        return r.json()

    return _pedir


@pytest.fixture
def leer(client, llaves, monkeypatch):
    """GET /movil/exec?… con el reloj fijo."""
    from tens import reloj

    def _leer(ahora=AHORA, **parametros):
        monkeypatch.setattr(reloj, "ahora", lambda: ahora)
        r = client.get("/movil/exec", parametros)
        assert r.status_code == 200
        return r.json()

    return _leer


def auditoria():
    return [(f.get("usuario", ""), f["accion"], f.get("detalle", "")) for f in repo.leer("MOVIL_AUDITORIA")]


def filas(hoja):
    return repo.leer(hoja)
