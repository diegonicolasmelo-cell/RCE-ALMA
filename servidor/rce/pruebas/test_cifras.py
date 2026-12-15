"""Condición 6 del corte: el REM 28, el tablero de indicadores y las estadísticas de cada mes dan lo mismo en Google y en
Django sobre los mismos datos. El juego clínico INVENTADO (paridad/rce/cifras/datos/siembra.json) se carga con el
traslado en la base clínica de pruebas, se calcula con `rce.cifras.calculo` y se compara, casilla a casilla, con lo que
calculó el código de Diego (`scripts/rce-cifras.cjs`, grabado en paridad/rce/cifras/grabaciones/, una por fuente).

Una diferencia que no esté declarada como deliberada en paridad/rce/cifras/diferencias.json hace FALLAR la prueba y se
muestra en la tabla. Para regrabar tras un cambio de Diego: servidor/paridad/rce/LEEME.md, «Cifras mes a mes»."""
import json

import pytest
from django.db import connections

from rce.cifras import FUENTES, GRABACIONES, calculo, comparar, juego, salida
from rce.enrutador import ALIAS
from rce.management.commands import rce_cifras
from rce.traslado import carga
from rce.traslado.lector import Exportacion

DESDE, HASTA = "2026-10", "2027-01"
COMMIT_DIEGO = "691eb099c56b14a1cfdeb45fed1deb4f9d9881b4"   # 7.32


def _grabacion(fuente: str) -> dict:
    return json.loads((GRABACIONES / f"google-{fuente}.json").read_text(encoding="utf-8"))


@pytest.fixture
def cargada(tmp_path):
    carga.trasladar(Exportacion(juego.escribir_exportacion(tmp_path / "exportacion")), ALIAS)


@pytest.mark.django_db(databases=["default", ALIAS])
@pytest.mark.parametrize("fuente", FUENTES)
def test_cifras_iguales_a_google(cargada, fuente):
    google = _grabacion(fuente)
    django = salida.documento(calculo.meta(DESDE, HASTA, fuente), calculo.calcular(DESDE, HASTA, fuente),
                              salida.reglas())
    lineas, sin, n = comparar.informe(google, django, comparar.leer_declaradas())
    assert n > 4000, "la comparación cubre muy pocas cifras"
    assert sin == 0, "\n".join(l for l in lineas if "SIN CLASIFICAR" in l or not l.count("|") == 5)


def test_grabaciones_del_codigo_de_diego_7_32():
    for fuente in FUENTES:
        g = _grabacion(fuente)
        assert g["meta"] == {"lado": "google", "commitKine": COMMIT_DIEGO, "desde": DESDE, "hasta": HASTA,
                             "fuente": fuente, "sal": "fija",
                             "selloSal": salida.huella("__sal__", salida.SAL_FIJA)}
        salida.afirmar_solo_cifras(g["meses"], salida.reglas())
        assert set(g["meses"]) == {"2026-10", "2026-11", "2026-12", "2027-01", "2026-10..2027-01"}


def test_el_juego_cubre_los_casos_del_leeme():
    """Los casos que importan dan lo que el inventario predice (si el juego cambia, que no se pierdan)."""
    g = _grabacion("PARALELO")["meses"]
    assert [g[m]["rem"]["ingresos"] for m in ("2026-10", "2026-11", "2026-12", "2027-01")] == [4, 3, 5, 0]
    # Riesgo 1: ingreso de madrugada del día 1 (C04 en noviembre, C05 en enero) no cuenta con la evolución; sí en el
    # celular (enero); GET_STATS cuenta la fila ES_INGRESO sin filtro de episodio.
    assert g["2027-01"]["rem"]["paralelo"]["celular"]["ingresos"] == 1
    assert g["2026-10"]["stats"]["pacientes"]["ingresos"] == 5
    # Riesgo 2: fracaso a 24 h de diciembre, 0 con la evolución y 2 con el celular.
    assert g["2026-12"]["indicadores"]["paralelo"]["evolucion"]["fracaso24"] == 0
    assert g["2026-12"]["indicadores"]["paralelo"]["celular"]["fracaso24"] == 2
    assert g["2026-12"]["indicadores"]["reingresos"] == 2


# --- La salida no trae datos de personas ------------------------------------------------------------------------------

def test_saneado_descarta_textos_y_huella_las_claves_de_datos():
    r = salida.reglas()
    d = {"ingresos": 2, "detalle": {"filas": [{"nombre": "Paciente Inventado"}]}, "motivosFuera":
         {"Paciente Inventado Uno": {"total": 1}}, "nombre": "Paciente Inventado", "fuente": "PARALELO",
         "lista": [{"cama": "3", "n": 4}], "ventilados": True}
    s = salida.sanear(d, r, salida.SAL_FIJA)
    texto = json.dumps(s, ensure_ascii=False)
    assert "Inventado" not in texto and "detalle" not in texto
    assert s["ingresos"] == 2 and s["fuente"] == {"PARALELO": 1} and s["ventilados"] == 1
    assert s[salida.huella("lista", salida.SAL_FIJA)] == {"0": {"n": 4}}
    assert list(s["motivosFuera"]) == [salida.huella("Paciente Inventado Uno", salida.SAL_FIJA)]
    assert s["motivosFuera"][salida.huella("Paciente Inventado Uno", salida.SAL_FIJA)] == {"total": 1}
    salida.afirmar_solo_cifras({"2026-12": {"rem": s}}, r)


@pytest.mark.parametrize("malo", [{"2026-12": {"rem": {"ingresos": "Paciente Inventado"}}},
                                  {"2026-12": {"rem": {"Paciente Inventado": 1}}},
                                  {"2026-12": {"rem": {"ingresos": True}}}])
def test_afirmar_se_niega_a_un_texto(malo):
    with pytest.raises(salida.SalidaConTexto):
        salida.afirmar_solo_cifras(malo, salida.reglas())


# --- El comparador ---------------------------------------------------------------------------------------------------

def test_comparador_detecta_y_no_tapa():
    g = _grabacion("PARALELO")
    d = json.loads(json.dumps(g))
    d["meta"]["lado"] = "django"
    d["meses"]["2026-12"]["indicadores"]["fracaso24"] = 7
    d["meses"]["2026-11"]["rem28"] = {k: v for k, v in g["meses"]["2026-11"]["rem28"].items() if k != "27,4"}
    lineas, sin, _ = comparar.informe(g, d, comparar.leer_declaradas())
    assert sin == 2
    assert any("2026-12 | indicadores | fracaso24 | 0 | 7 | SIN CLASIFICAR" == l for l in lineas)
    # Una casilla de la plantilla que Google deja en 0 y Django no escribe es deliberada; con otro valor, no.
    g2 = json.loads(json.dumps(d))
    g2["meta"]["lado"] = "google"
    g2["meses"]["2026-11"]["rem28"]["27,35"] = 3
    d["meses"]["2026-11"]["rem28"].pop("27,35", None)
    lineas2, sin2, _ = comparar.informe(g2, d, comparar.leer_declaradas())
    assert sin2 == 1 and "2026-11 | rem28 | 27,35 | 3 | — | SIN CLASIFICAR" in lineas2


# --- Guardia del comando: jamás la base clínica configurada -------------------------------------------------------------

@pytest.mark.django_db(databases=["default", ALIAS])
def test_guardia_se_niega_si_rce_no_es_el_temporal_nuevo(tmp_path):
    with pytest.raises(rce_cifras.Guardia):
        rce_cifras.guardia(tmp_path / "rce.sqlite3", tmp_path)


@pytest.mark.django_db(databases=["default", ALIAS])
def test_mientras_corre_no_consulta_otras_bases():
    with rce_cifras._sin_otras_bases():
        with pytest.raises(rce_cifras.Guardia):
            with connections["default"].cursor() as c:
                c.execute("SELECT 1")
        with connections[ALIAS].cursor() as c:
            c.execute("SELECT 1")


def test_declaradas_no_tapan_una_casilla_calculada():
    """Revisión de b12060a (C3): si Django deja de escribir una casilla calculada que en Google vale 0, no es deliberada."""
    g = _grabacion("PARALELO")
    d = json.loads(json.dumps(g))
    for m in d["meses"].values():
        for k in [k for k in m.get("rem28", {}) if k in _solo_google()]:
            del m["rem28"][k]
    d["meta"]["lado"] = "django"
    _, sin, _ = comparar.informe(g, d, comparar.leer_declaradas())
    assert sin == 0
    del d["meses"]["2026-11"]["rem28"]["27,5"]
    lineas, sin, _ = comparar.informe(g, d, comparar.leer_declaradas())
    assert sin == 1 and "2026-11 | rem28 | 27,5 | 0 | — | SIN CLASIFICAR" in lineas


def _solo_google() -> set:
    out = set()
    for x in comparar.leer_declaradas():
        out |= set(x["ruta"] if isinstance(x["ruta"], list) else [x["ruta"]])
    assert len(out) == 119 and not any("*" in r for r in out)
    return out


def test_comparador_revisa_meta_y_bloques_vacios():
    g = _grabacion("PARALELO")
    d = json.loads(json.dumps(g))
    d["meta"]["lado"] = "django"
    d["meta"]["fuente"] = "CELULAR"
    d["meses"]["2026-12"]["stats"] = {}
    g2 = json.loads(json.dumps(g))
    g2["meses"]["2026-12"]["stats"] = {}
    lineas, sin, _ = comparar.informe(g2, d, comparar.leer_declaradas())
    assert "PROBLEMA: meta.fuente distinta en los dos lados" in lineas
    assert "PROBLEMA: Django: 2026-12 sin el bloque stats (o vacío)" in lineas
    assert sin >= 3


def test_con_datos_reales_exige_sal_propia(monkeypatch):
    from django.core.management.base import CommandError
    monkeypatch.delenv("RCE_CIFRAS_SAL", raising=False)
    rce_cifras.exigir_sal("juego de cifras INVENTADO (paridad/rce/cifras)")
    with pytest.raises(CommandError):
        rce_cifras.exigir_sal("planilla del RCE")
    monkeypatch.setenv("RCE_CIFRAS_SAL", "corta")
    with pytest.raises(CommandError):
        rce_cifras.exigir_sal("planilla del RCE")
    monkeypatch.setenv("RCE_CIFRAS_SAL", "0123456789abcdef" * 2)
    rce_cifras.exigir_sal("planilla del RCE")
