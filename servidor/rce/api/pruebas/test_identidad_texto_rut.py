"""Segunda revisión del detector de RUT de `rce/logica/identidad_texto.py` (PR #54, familia 2f).

Lo usan COORD_AVISO, GUARDAR_SUGERENCIA y la nota de SET_SUGERENCIA_ESTADO. La revisión halló formas de escribir un
RUT que pasaban sin detectarse (guiones raros, `/ , :`, saltos de línea, separadores repetidos, dígitos sueltos o en
grupos que no son 1-2 + 3 + 3). Cada evasión se prueba con y sin DV, y con `k`/`K`; los textos clínicos típicos tienen
que seguir pasando. Todo inventado."""
import time

import pytest

from rce.api.pruebas.test_notificaciones_revision_pr54 import LEGITIMOS
from rce.logica import identidad_texto

_FORMAS = [
    "12‑345‑678",          # guion no separable U+2011
    "12–345–678",          # raya –
    "12—345—678",          # raya larga —
    "12−345−678",          # signo menos − (U+2212, no es Pd)
    "12/345/678",
    "12,345,678",
    "12:345:678",
    "12\n345\n678",
    "12\r\n345\r\n678",
    "12 - 345 - 678",
    "12 -- 345 -- 678",
    "1 2 3 4 5 6 7 8",
    "1.2.3.4.5.6.7.8",
    "1-2-3-4-5-6-7-8",
    "1234 5678",
    "12 3456 78",
    "12:34:56:78",
    "1‑234‑567",           # 7 dígitos
]
_DV = ["", "-5", " 5", "‑k", "-K", " - k", "\nK"]

EVASIONES = [f + dv for f in _FORMAS for dv in _DV]
EN_FRASE = ["paciente rut 1234 5678 en cama 3", "RUT:\n12\n345\n678-k, cama 4", "rut 1 2 3 4 5 6 7 8 - K por favor",
            "dato 12 – 345 – 678 – 5 ok", "ver 12/345/678/k"]


@pytest.mark.parametrize("texto", EVASIONES + EN_FRASE)
def test_evasiones_de_la_segunda_revision_se_detectan(texto):
    assert identidad_texto.tiene_rut(texto), repr(texto)


CLINICOS = ["PEEP 8 PS 12 FiO2 40%", "0,1 mcg/kg/min", "Vt 450 ml FR 18", "13:45 hrs", "10/12/2026",
            "cama 3 y cama 12", "PaO2/FiO2 230", "Na 138 K 4,1", "dosis 2,5 mg c/8 h", "08:00, 12:00, 16:00, 20:00",
            "turno 08:00-20:00, 20:00-08:00", "10-12-2026 13:45", "control 10/12 y 11/12 a las 08:00",
            "el 10.12.2026 a las 9:30", "Hb 10,5 Hto 31", "PA 120/80 FC 95", "2026-12-10 08:00",
            "PEEP 10\nFiO2 35%\nFR 16", "noradrenalina 0,08 mcg/kg/min, vasopresina 0,03 U/min"]


@pytest.mark.parametrize("texto", LEGITIMOS + CLINICOS)
def test_textos_clinicos_legitimos_siguen_pasando(texto):
    assert not identidad_texto.tiene_rut(texto), repr(texto)


PATOLOGICOS = ["1 " * 25000, "1" * 50000, "1-" * 25000, "1‑" * 25000, "12:" * 16666, "1.2." * 12500,
               ("1" * 10 + " ") * 4545, " -/" * 16666, "12:34 " * 8333, "1/2/" * 12500, "a1 " * 16666,
               ("1 - " * 3 + "x") * 5000, "08:00, " * 7142, "1" * 49999 + "k"]


@pytest.mark.parametrize("i", range(len(PATOLOGICOS)))
def test_sin_retroceso_catastrofico(i):
    texto = PATOLOGICOS[i][:50000]
    identidad_texto.tiene_rut(texto)       # calienta
    tiempos = []
    for _ in range(3):   # tiempo de CPU y el menor de tres: con el equipo ocupado, el reloj de pared pasaba el tope
        t0 = time.process_time()
        identidad_texto.tiene_rut(texto)
        tiempos.append(time.process_time() - t0)
    assert min(tiempos) < 0.05, (i, tiempos)
