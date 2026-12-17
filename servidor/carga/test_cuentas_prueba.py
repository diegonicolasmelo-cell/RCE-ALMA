"""Las cuentas de la prueba de carga: entran, y al borrarlas todo queda como estaba. Datos inventados."""
import json
from pathlib import Path

from movil.models import Credencial, Sesion
from movil.pruebas.conftest import AHORA, con_bases
from movil import ingreso
from rce.logica import repo

CODIGO = (Path(__file__).parent / "cuentas_prueba.py").read_text(encoding="utf-8")


def correr(capsys, modo, n=0):
    exec(compile(CODIGO, "cuentas_prueba", "exec"), {"MODO": modo, "CUANTAS": n})
    return {x.split(" ", 1)[0]: json.loads(x.split(" ", 1)[1]) for x in capsys.readouterr().out.splitlines()}


@con_bases
def test_crear_entrar_y_borrar(db, capsys, settings):
    settings.MOVIL_SIN_LLAVE, settings.MOVIL_PIMIENTA = True, "pimienta-inventada"
    repo.insertar("MOVIL_USUARIOS", {"correo": "real@inventado.test", "nombre": "Persona", "rol": "KINE_CLINICO"})
    repo.insertar("KINESIOLOGOS", {"FIRMA": "RR", "NOMBRE": "Persona", "EMAIL": "real@inventado.test", "ACTIVO": True})
    Credencial.objects.create(correo="real@inventado.test", pin_hash="x")
    antes = correr(capsys, "contar")["CONTEO"]
    r = correr(capsys, "crear", 3)
    assert r["CONTEO"]["MOVIL_USUARIOS"] == [4, 3] and len(r["CUENTAS"]) == 3
    from rce.logica import kinesiologos
    for c in r["CUENTAS"]:
        assert ingreso.login(c, AHORA, "10.0.0.1")["ok"]
        assert repo.buscar("KINESIOLOGOS", "EMAIL", c["correo"])["ACTIVO"] is True
    assert Sesion.objects.count() == 3 and kinesiologos
    assert correr(capsys, "borrar")["CONTEO"] == antes
    assert [f["correo"] for f in repo.leer("MOVIL_USUARIOS")] == ["real@inventado.test"]
