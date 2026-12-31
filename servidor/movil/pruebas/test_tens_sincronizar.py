"""tensSincronizar por la puerta del celular (PRD_TENS_EN_RCE_KAPTUS R1, R3, R10; plan, Tarea 3): el TENS anota con
la sesión de Kaptus, y el autor y la hora salen de esa sesión y del servidor, nunca del cuerpo. Todo inventado."""
from datetime import datetime, timedelta, timezone

import pytest

from movil import ingreso
from movil.pruebas.conftest import AHORA, KINE, con_bases
from rce.logica import repo
from tens.formato import iso
from tens.models import Ajuste, Pertenencia, Registro
from tens.servicio import censo

TENS = "tens.uno@inventado.test"
PID1, PID2 = "pid-inventado-0001", "pid-inventado-0002"


@pytest.fixture
def con_tens(dotacion):
    repo.insertar("MOVIL_USUARIOS", {"correo": " Tens.Uno@Inventado.test ", "nombre": "Tens Uno Inventada",
                                     "turno": "", "rol": " tens "})
    return dotacion


@pytest.fixture
def con_censo(db):
    """Dos camas inventadas en la copia del censo de TENS (tens.Paciente)."""
    ingreso_en = iso(datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc))
    filas = [{"pid": PID1, "cama": 1, "ingreso": ingreso_en, "sexo": "F", "edad": 64},
             {"pid": PID2, "cama": 2, "ingreso": ingreso_en, "sexo": "M", "edad": 47}]
    assert censo.refrescar(AHORA, filas)["ok"] is True


def _sesion(correo=TENS):
    token, _ = ingreso.abrir_sesion(correo, AHORA)
    return token


def _temperatura(id="t-inventado-1", **p):
    base = {"id": id, "pid": PID1, "cama": 1, "tipo": "TEMPERATURA", "horaControl": iso(AHORA - timedelta(hours=1)),
            "tempC": 37.4, "clase": None, "ml": None, "noMedida": None, "obs": None, "autor": KINE,
            "corrige": None, "anulado": False, "motivo": None}
    base.update(p)
    return base


def _sinc(pedir, sesion, **cuerpo):
    return pedir({"accion": "tensSincronizar", **({"sesion": sesion} if sesion else {}), "desde": "", **cuerpo})


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_tens_sincroniza_con_su_sesion(pedir, con_tens, con_censo, settings, exigir):
    settings.MOVIL_EXIGIR_SESION = exigir
    r = _sinc(pedir, _sesion(), registros=[_temperatura()])
    assert r["ok"] is True, r
    assert r["aceptados"] == ["t-inventado-1"] and r["rechazados"] == []
    fila = Registro.objects.get(id="t-inventado-1")
    assert fila.autor == TENS          # aunque el cuerpo diga autor: KINE
    assert fila.revisar is False       # el pid está en el censo
    assert {p["pid"] for p in r["pacientes"]} == {PID1, PID2}


@con_bases
def test_reenvio_no_duplica(pedir, con_tens, con_censo):
    s = _sesion()
    assert _sinc(pedir, s, registros=[_temperatura()])["aceptados"] == ["t-inventado-1"]
    assert _sinc(pedir, s, registros=[_temperatura()])["aceptados"] == ["t-inventado-1"]
    assert Registro.objects.filter(id="t-inventado-1").count() == 1


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_sin_sesion(pedir, con_tens, con_censo, settings, exigir):
    """Siempre exige la sesión, aunque MOVIL_EXIGIR_SESION esté apagado; tampoco basta declarar el correo."""
    settings.MOVIL_EXIGIR_SESION = exigir
    assert _sinc(pedir, None, registros=[_temperatura()]) == {"ok": False, "error": "SESION_INVALIDA"}
    assert _sinc(pedir, None, correo=TENS, registros=[_temperatura()]) == {"ok": False, "error": "SESION_INVALIDA"}
    assert _sinc(pedir, "f" * 64, registros=[_temperatura()]) == {"ok": False, "error": "SESION_INVALIDA"}
    assert Registro.objects.count() == 0


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_kine_no_usa_tens_sincronizar(pedir, con_tens, con_censo, settings, exigir):
    settings.MOVIL_EXIGIR_SESION = exigir
    assert _sinc(pedir, _sesion(KINE), registros=[_temperatura()]) == {"ok": False, "error": "NO_ES_TENS"}
    assert Registro.objects.count() == 0


@con_bases
def test_sesion_de_un_tens_que_ya_no_es_tens(pedir, con_tens, con_censo):
    """El rol se mira en cada pedido: si su primera fila deja de ser TENS, la sesión ya no anota como TENS."""
    s = _sesion()
    repo.borrar("MOVIL_USUARIOS", "correo", " Tens.Uno@Inventado.test ")
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": "KINE_CLINICO"})
    assert _sinc(pedir, s, registros=[_temperatura()]) == {"ok": False, "error": "NO_ES_TENS"}


@con_bases
def test_pertenencia_por_tens_sincronizar(pedir, con_tens, con_censo):
    """R10: la versión queda con el nombre de la dotación, el correo de la sesión y la hora del servidor."""
    version = {"id": "p-inventado-1", "pid": PID1, "cama": 1, "tipo": "VERSION", "texto": "Reloj inventado",
               "entrega": [], "recibe": None, "anticipada": False, "previo": None,
               "escritoEn": iso(AHORA - timedelta(minutes=5)), "autor": "Kine Uno Inventada", "correo": KINE,
               "en": iso(AHORA - timedelta(days=3))}
    r = _sinc(pedir, _sesion(), registros=[], pertenencias=[version])
    assert r["ok"] is True and r["pertenencias"]["aceptados"] == ["p-inventado-1"], r
    p = Pertenencia.objects.get(id="p-inventado-1")
    assert p.autor == "Tens Uno Inventada" and p.correo == TENS and p.en == AHORA


@con_bases
def test_solo_lectura_corta(pedir, con_tens, con_censo, settings):
    """Con RCE_SOLO_LECTURA=1 la puerta corta como toda escritura del celular (OCUPADO_REINTENTAR: el teléfono guarda
    y lo vuelve a mandar) y no queda nada escrito."""
    settings.RCE_SOLO_LECTURA = True
    assert _sinc(pedir, _sesion(), registros=[_temperatura()]) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert Registro.objects.count() == 0


@con_bases
def test_escritura_apagada_en_tens(pedir, con_tens, con_censo):
    """El interruptor propio de TENS (Ajuste `escritura`) sigue valiendo por esta puerta: SOLO_LECTURA."""
    Ajuste.objects.create(clave="escritura", valor="false")
    assert _sinc(pedir, _sesion(), registros=[_temperatura()]) == {"ok": False, "error": "SOLO_LECTURA"}
    assert Registro.objects.count() == 0


@con_bases
def test_otra_perdida_por_la_puerta_del_celular(pedir, con_tens, con_censo):
    """R6: por la puerta del celular rige la misma regla, y el nombre de la pérdida vuelve en las novedades."""
    otra = {"tipo": "PERDIDA", "tempC": None, "clase": "OTRA", "ml": 40}
    r = _sinc(pedir, _sesion(), registros=[
        _temperatura("o-1", **otra, detalle="Fístula inventada"), _temperatura("o-2", **otra),
        _temperatura("o-3", **otra, detalle="drenaje 11.111.111-1")])
    assert r["aceptados"] == ["o-1"]
    assert r["rechazados"] == [{"id": "o-2", "motivo": "FORMATO"}, {"id": "o-3", "motivo": "FORMATO"}]
    assert [(n["id"], n["detalle"]) for n in r["novedades"]] == [("o-1", "Fístula inventada")]
