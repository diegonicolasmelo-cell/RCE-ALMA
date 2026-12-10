"""Defensa en profundidad del lado del servidor (revisión de seguridad del PR #64, GRAVE 1): los campos de identificador
(cama, paciente, evolución, ventilador, sugerencia…) que llegan a /rce/api solo aceptan letras, dígitos, espacio y
`_ . : / # @ + -`. La pantalla de Diego mete esos valores dentro de onclick="f('…')" sin escapar: con una comilla,
una barra invertida o un «&» un id bastaría para correr JS en la sesión de otro kinesiólogo. El texto libre (nombre,
diagnóstico, notas) no se toca aquí: lo cubre el filtro de la pantalla (rce/pantalla/filtro.js). Todo inventado."""
import pytest

from rce.api import topes
from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.logica import repo

MALOS = ["1');alert(1);//", '1" onmouseover="x', "1&#39;);x;//", "1\\", "`1`", "<b>1", "1;x", "1(2)", "1\n2", "1 "]
BUENOS = ["1", "12", "UCI-3", "pid-inventado-1", "b2c1f4a0-6a3e-4f3e-9a55-0d6c9b2e8f11", "SUG_1765380000000",
          "2026-12-10-Día", "2026-12-10-Noche", "EVO_1.2", "VM 07", "a/b", "#3", "kine@inventado.test", "x+y", "", "  ", "\t",
          "CAMA_3_2026-12-09-Noche~pid-A", "sin-pid:cama:3"]   # ID_EVOLUCION real (paridad) y marcas sin pid


@pytest.mark.parametrize("malo", MALOS)
def test_un_id_con_caracteres_de_codigo_se_rechaza(malo):
    for campo in ("idCama", "ID_CAMA", "patientId", "PATIENT_ID", "id", "idEvolucion", "idVm", "TURNO_KEY", "idArchivo"):
        r = topes.ids_seguros({campo: malo})
        assert r and r["codigo"] == "VALIDACION" and campo in r["error"] and malo not in r["error"], (campo, malo)
    assert topes.ids_seguros({"idCamas": ["1", malo]})["codigo"] == "VALIDACION"
    assert topes.ids_seguros({"pids": [malo]})["codigo"] == "VALIDACION"


@pytest.mark.parametrize("bueno", BUENOS)
def test_los_ids_de_siempre_pasan(bueno):
    assert topes.ids_seguros({"idCama": bueno, "patientId": bueno, "id": bueno, "idCamas": [bueno, 3], "ID_CAMA": 4}) is None


def test_el_texto_libre_no_se_revisa_aqui():
    assert topes.ids_seguros({"nombre": "O'Ryan \"Toto\"", "texto": "<b>", "NOMBRE": "D'Angelo"}) is None


@con_bases
def test_la_api_rechaza_un_id_malo_sin_escribir(pedir, sesion):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "OCUPADA": False})
    r = pedir("SET_SUGERENCIA_ESTADO", {"id": "SUG_1');window.x=1;//", "estado": "aplicada"}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION"
    r = pedir("GET_HISTORIAL_PACIENTE", {"idCama": "1", "patientId": 'p" onmouseover="x'}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION"
    assert pedir("GET_HISTORIAL_PACIENTE", {"idCama": "1", "patientId": "pid-inventado-1"}, token=sesion)["ok"] is True
