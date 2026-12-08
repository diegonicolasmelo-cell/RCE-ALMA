import json

from tens.logica.censo import RANGOS_EDAD, paciente_desde_fila, rango_edad

from .fabrica import iso


def test_rangos_son_los_17_del_rem_con_raya():
    assert len(RANGOS_EDAD) == 17 and RANGOS_EDAD[0] == "0–4" and RANGOS_EDAD[-1] == "80 y más"
    assert "–" in RANGOS_EDAD[1] and "-" not in "".join(RANGOS_EDAD)


def test_rango_edad():
    assert rango_edad(67) == "65–69" and rango_edad(130) == "80 y más" and rango_edad(-1) == ""
    assert rango_edad(62) == "60–64" and rango_edad(0) == "0–4" and rango_edad(85) == "80 y más"


def test_sin_edad_valida_devuelve_vacio():
    for x in (None, float("nan"), float("inf"), "62", True, -3):
        assert rango_edad(x) == "", x


VISTO = iso(8, 10)
FILA = {"pid": "pid-01", "cama": 7, "ingreso": iso(5, 14), "sexo": "F", "edad": 62}


def test_arma_el_paciente_y_convierte_edad_a_rango():
    assert paciente_desde_fila(FILA, VISTO) == {
        "pid": "pid-01", "cama": 7, "ingreso": iso(5, 14), "sexo": "F", "rangoEdad": "60–64",
        "ocupando": True, "vistoEn": VISTO}


def test_no_deja_pasar_nombre_rut_diagnostico_ni_edad_exacta():
    p = paciente_desde_fila({**FILA, "nombre": "Fulana", "rut": "1-9", "diagnostico": "x"}, VISTO)
    assert sorted(p) == ["cama", "ingreso", "ocupando", "pid", "rangoEdad", "sexo", "vistoEn"]
    assert not any(t in json.dumps(p, ensure_ascii=False) for t in ("Fulana", "1-9", '"edad"'))


def test_formas_inesperadas_son_none():
    sin_pid = {k: v for k, v in FILA.items() if k != "pid"}
    assert paciente_desde_fila(sin_pid, VISTO) is None
    assert paciente_desde_fila(None, VISTO) is None
    assert paciente_desde_fila("pid-01", VISTO) is None
    assert paciente_desde_fila({**FILA, "cama": "7"}, VISTO) is None
    assert paciente_desde_fila({**FILA, "cama": 0}, VISTO) is None
    assert paciente_desde_fila({**FILA, "cama": 1.5}, VISTO) is None
    assert paciente_desde_fila({**FILA, "ingreso": "no es fecha"}, VISTO) is None
    assert paciente_desde_fila({**FILA, "ingreso": "2026-12-05T14:00:00"}, VISTO) is None  # sin zona
    assert paciente_desde_fila({**FILA, "sexo": "X"}, VISTO) is None
    assert paciente_desde_fila({**FILA, "pid": ""}, VISTO) is None
    assert paciente_desde_fila({**FILA, "pid": "   "}, VISTO) is None


def test_sexo_ausente_es_none_y_rango_ya_calculado_se_acepta_si_es_tramo():
    base = {k: v for k, v in FILA.items() if k not in ("sexo", "edad")}
    p = paciente_desde_fila({**base, "rangoEdad": "70–74"}, VISTO)
    assert p["sexo"] is None and p["rangoEdad"] == "70–74"
    assert paciente_desde_fila({**base, "rangoEdad": "73"}, VISTO)["rangoEdad"] == ""
    assert paciente_desde_fila({**base, "sexo": ""}, VISTO)["sexo"] is None


def test_pid_se_recorta_e_ingreso_sale_normalizado():
    p = paciente_desde_fila({**FILA, "pid": "  pid-09 ", "ingreso": "2026-12-05T11:00:00-03:00"}, VISTO)
    assert p["pid"] == "pid-09" and p["ingreso"] == "2026-12-05T14:00:00.000Z"


def test_ocupando_siempre_true_como_en_logica_gs():
    # El núcleo TS respeta `ocupando: false`; Logica.gs no (manda Logica.gs).
    assert paciente_desde_fila({**FILA, "ocupando": False}, VISTO)["ocupando"] is True


def test_numero_gigante_no_lanza():
    assert rango_edad(10 ** 400) == ""
    assert paciente_desde_fila({**FILA, "cama": 10 ** 400}, VISTO) is None
    assert paciente_desde_fila({**FILA, "edad": 10 ** 400}, VISTO)["rangoEdad"] == ""
    assert paciente_desde_fila({**FILA, "ingreso": "0001-01-01T00:00:00+01:00"}, VISTO) is None


def test_pid_se_recorta_con_trim_de_js():
    assert paciente_desde_fila({**FILA, "pid": "﻿p1﻿"}, VISTO)["pid"] == "p1"
    assert paciente_desde_fila({**FILA, "pid": "﻿  "}, VISTO) is None
    assert paciente_desde_fila({**FILA, "pid": "\x1cp\x1c"}, VISTO)["pid"] == "\x1cp\x1c"
