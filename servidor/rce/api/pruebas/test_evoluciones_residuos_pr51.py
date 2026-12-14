"""Residuos de la segunda revisión del PR #51 (GUARDAR_EVOLUCION y ANULAR_EVENTO), una prueba por punto. Todo inventado.

1. ES_INGRESO solo vale con la cama LIBRE: sobre una cama ocupada no salta el chequeo de fecha ni reescribe
   FECHA_INGRESO/TS_INGRESO; el re-guardado del turno de ingreso (la pantalla manda ES_INGRESO false) sigue andando.
   Un solo criterio de verdad (esVerdadero) para ES_INGRESO.
2. TURNO_KEY con tope de futuro: el turno vigente más uno.
3. ANULAR_EVENTO: evolución sin PATIENT_ID rechazada; los hitos del evento anulado salen de TIMELINE y de
   CAMAS_ESTADO.TIMELINE_JSON (y si es ambiguo se dejan)."""
import json
from datetime import datetime, timezone

import pytest

from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_evoluciones_escritura import NOMBRE, _evo, unidad  # noqa: F401
from rce.logica import evolucion_escritura, repo

TK = "2026-12-10-Dia"
MOTIVO = "Error de digitación"   # Diego 0b22283 (7.26): ANULAR_EVENTO exige motivo


def _rechazo(r, *trozos):
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    for t in trozos:
        assert t in r["error"], r


def _cama(id_="1"):
    return repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_)


# --- 1. ES_INGRESO solo con la cama libre ---------------------------------------------------------------------------

@con_bases
def test_ingreso_sobre_cama_ocupada_no_salta_el_chequeo_de_fecha(pedir, sesion, unidad):
    """La cama 1 ingresó el 2026-12-01: ES_INGRESO no abre la puerta a un turno anterior al ingreso."""
    r = pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-11-20-Dia", ES_INGRESO=True, PAC_NOMBRE=NOMBRE), token=sesion)
    _rechazo(r, "anterior al ingreso")
    assert repo.leer("EVOLUCIONES") == []


@con_bases
def test_ingreso_sobre_cama_ocupada_no_reescribe_la_fecha_de_ingreso(pedir, sesion, unidad):
    antes = _cama()
    r = pedir("GUARDAR_EVOLUCION", _evo(ES_INGRESO=True, PAC_NOMBRE=NOMBRE, PAC_FECHA_INGRESO="2026-12-09",
                                        PAC_HORA_INGRESO="08:00", PAC_DIAGNOSTICO="Dx inventado"), token=sesion)
    assert r["ok"] is True, r
    despues = _cama()
    assert str(despues["FECHA_INGRESO"])[:10] == str(antes["FECHA_INGRESO"])[:10] == "2026-12-01"
    evo = repo.leer("EVOLUCIONES")[0]
    assert evo["ES_INGRESO"] is False                       # no es un ingreso: no se marca como tal
    assert not [h for h in repo.leer("TIMELINE") if h["TIPO"] == "ingreso"]   # ni deja hito de ingreso


@con_bases
def test_reguardado_del_turno_de_ingreso_sigue_andando(pedir, sesion, unidad):
    """Flujo real de la pantalla: «+ Ingresar Paciente» (cIng='true') y después «✏️ Ver / editar» (cIng='false')."""
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PAC_NOMBRE=NOMBRE, PAC_FECHA_INGRESO="2026-12-10",
                                        PAC_COD_HOSPITAL="CP-INV-2", PAC_HORA_INGRESO="10:30", PAC_DIAGNOSTICO="Dx inventado",
                                        VENT_SOPORTE="Ambiente", VENT_VIA_AEREA="Natural"), token=sesion)
    assert r["ok"] is True, r
    cama = _cama("2")
    assert cama["OCUPADA"] is True and str(cama["FECHA_INGRESO"])[:10] == "2026-12-10"
    ts_ing = str(cama["TS_INGRESO"])
    # re-guardado como lo manda la pantalla (ES_INGRESO false) e intentando mover la fecha: la marca de ingreso de la
    # evolución se conserva y la fecha de ingreso no se mueve (eso es COORD_CORREGIR)
    r2 = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=False, PAC_FECHA_INGRESO="2026-12-05", VENT_FIO2=40,
                                         VENT_SOPORTE="Ambiente", VENT_VIA_AEREA="Natural"), token=sesion)
    assert r2["ok"] is True and r2["data"]["accion"] == "actualizar", r2
    cama = _cama("2")
    assert str(cama["FECHA_INGRESO"])[:10] == "2026-12-10" and str(cama["TS_INGRESO"]) == ts_ing
    evo = repo.leer("EVOLUCIONES")[0]
    assert evo["ES_INGRESO"] is True
    assert len([h for h in repo.leer("TIMELINE") if h["TIPO"] == "ingreso"]) == 1
    # y con ES_INGRESO true (pantalla todavía en modo ingreso) tampoco se mueve
    r3 = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PAC_NOMBRE=NOMBRE, PAC_FECHA_INGRESO="2026-12-05",
                                         VENT_SOPORTE="Ambiente", VENT_VIA_AEREA="Natural"), token=sesion)
    assert r3["ok"] is True
    assert str(_cama("2")["FECHA_INGRESO"])[:10] == "2026-12-10"


@con_bases
@pytest.mark.parametrize("valor", ["SI", "sí", 1, "TRUE"])
def test_es_ingreso_un_solo_criterio(pedir, sesion, unidad, valor):
    """Diego validaba con `=== true || 'true'` y procesaba con esVerdadero: un "SI" se saltaba la validación del
    ingreso (nombre obligatorio) y aun así ocupaba la cama libre como ingreso."""
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=valor), token=sesion), "nombre del paciente")
    assert _cama("2")["OCUPADA"] is False
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=valor, PAC_NOMBRE=NOMBRE,
                                        PAC_COD_HOSPITAL="CP-INV-2"), token=sesion)
    assert r["ok"] is True and _cama("2")["OCUPADA"] is True


# --- 2. TURNO_KEY con tope de futuro -----------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("tk", ["2099-01-01-Dia", "2026-12-11-Dia", "2026-12-12-Noche"])
def test_turno_del_futuro_rechazado(pedir, sesion, unidad, tk):
    """AHORA = 2026-12-10 12:00 en Santiago (turno Dia): el tope es 2026-12-10-Noche."""
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY=tk), token=sesion), "posterior", "2026-12-10-Noche")
    assert repo.leer("EVOLUCIONES") == [] and _cama().get("ULTIMO_TURNO_KEY", "") == ""


@con_bases
def test_turno_siguiente_pasa(pedir, sesion, unidad):
    assert pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-12-10-Noche"), token=sesion)["ok"] is True


@con_bases
def test_tope_de_noche_es_el_dia_siguiente():
    # 02:00 del 11-dic en Santiago es la Noche del 10: el tope es el Día del 11
    ahora = datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc)
    assert evolucion_escritura.tope_turno_key(ahora) == "2026-12-11-Dia"
    # 22:00 del 10-dic: Noche del 10, tope Día del 11
    assert evolucion_escritura.tope_turno_key(datetime(2026, 12, 11, 1, 0, tzinfo=timezone.utc)) == "2026-12-11-Dia"


# --- 3. ANULAR_EVENTO ----------------------------------------------------------------------------------------------

@con_bases
def test_anular_evolucion_sin_patient_id(pedir, sesion, unidad):
    """Evolución legada sin PATIENT_ID en una cama ocupada: el cruce de paciente no puede hacerse; no se anula."""
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"CAMA_1_{TK}", "ID_CAMA": "1", "PATIENT_ID": "", "TURNO_KEY": TK,
                                  "FECHA": "2026-12-10", "TURNO": "Dia", "TOT_CAMBIO": True,
                                  "TOT_CAMBIO_MOTIVO": "Fuga inventada"})
    _rechazo(pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "cambio_tot", "motivo": MOTIVO}, token=sesion),
             "no tiene paciente")
    assert repo.leer("EVOLUCIONES")[0]["TOT_CAMBIO"] is True
    assert not [a for a in repo.leer("AUDIT_LOG") if a["ACCION"] == "ANULAR_EVENTO_COPIA"]


def _extubar():
    return _evo(VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", VENT_VIA_AEREA_FINAL="Natural", VENT_SOPORTE_FINAL="Ambiente",
                PVE_RESULTADO="superada", PVE_VAL="si", EXT_OCURRIO=True, EXT_HORA="10:00", EXT_TIPO="con_protocolo",
                PROC_JSON='["PVE","EXTUBACIÓN C/PROTOCOLO","KTM"]')


@con_bases
def test_anular_saca_los_hitos_del_timeline(pedir, sesion, unidad):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"VIA_AEREA": "TOT", "SOPORTE": "VM"})
    assert pedir("GUARDAR_EVOLUCION", _extubar(), token=sesion)["ok"] is True
    textos = {h["TEXTO"] for h in repo.leer("TIMELINE")}
    assert {"PVE (Prueba de Ventilación Espontánea)", "Extubación c/protocolo"} <= textos
    r = pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "pve_ext", "motivo": MOTIVO}, token=sesion)
    assert r["ok"] is True, r
    textos = [h["TEXTO"] for h in repo.leer("TIMELINE")]
    assert "Extubación c/protocolo" not in textos and "PVE (Prueba de Ventilación Espontánea)" not in textos
    assert textos   # lo demás del turno (KTM) queda
    tl = json.loads(_cama()["TIMELINE_JSON"])
    assert [h["TEXTO"] for h in tl] == textos
    copia = json.loads([a for a in repo.leer("AUDIT_LOG") if a["ACCION"] == "ANULAR_EVENTO_COPIA"][0]["RESUMEN"])
    assert sorted(copia["hitosQuitados"]) == ["Extubación c/protocolo", "PVE (Prueba de Ventilación Espontánea)"]


@con_bases
def test_anular_no_toca_hitos_de_otro_paciente_ni_ambiguos(pedir, sesion, unidad):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"VIA_AEREA": "TOT", "SOPORTE": "VM"})
    assert pedir("GUARDAR_EVOLUCION", _extubar(), token=sesion)["ok"] is True
    base = {"ID_CAMA": "1", "FECHA": "2026-12-10", "TURNO": "Dia", "TIPO": "via_aerea", "TIMESTAMP": "2026-12-10 12:30:00"}
    # un hito igual de otro paciente (episodio anterior) y un segundo hito PVE del mismo paciente (otro origen)
    repo.insertar("TIMELINE", {**base, "ID_HITO": "HITO_otro", "PATIENT_ID": "pid-otro", "TEXTO": "Extubación c/protocolo"})
    repo.insertar("TIMELINE", {**base, "ID_HITO": "HITO_dup", "PATIENT_ID": "pid-inventado-1",
                               "TEXTO": "PVE (Prueba de Ventilación Espontánea)"})
    assert pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "pve_ext", "motivo": MOTIVO}, token=sesion)["ok"] is True
    quedan = [(h["PATIENT_ID"], h["TEXTO"]) for h in repo.leer("TIMELINE")]
    assert ("pid-otro", "Extubación c/protocolo") in quedan
    assert ("pid-inventado-1", "Extubación c/protocolo") not in quedan
    # dos PVE del paciente para una sola PVE en PROC_JSON: ambiguo, se dejan los dos
    assert quedan.count(("pid-inventado-1", "PVE (Prueba de Ventilación Espontánea)")) == 2


@con_bases
def test_anular_con_fallo_al_rehacer_el_timeline_revierte(pedir, sesion, unidad, monkeypatch):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "1", {"VIA_AEREA": "TOT", "SOPORTE": "VM"})
    assert pedir("GUARDAR_EVOLUCION", _extubar(), token=sesion)["ok"] is True
    n_tl = len(repo.leer("TIMELINE"))
    real = repo.actualizar

    def actualizar(hoja, col, id_, campos):
        if "TIMELINE_JSON" in campos:
            return False
        return real(hoja, col, id_, campos)
    monkeypatch.setattr(repo, "actualizar", actualizar)
    r = pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "pve_ext", "motivo": MOTIVO}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "INTERNO"
    assert len(repo.leer("TIMELINE")) == n_tl and repo.leer("EVOLUCIONES")[0]["EXT_OCURRIO"] is True


# --- 4. El PATIENT_ID sale de la cama, nunca del cliente (revisión del PR #53) ----------------------------------------
# `_rechazo_por_cama` compara el PATIENT_ID del cliente recortado; antes se escribía el valor crudo, así que "  " o
# " pid-inventado-1 " pasaban y quedaban en la evolución y en CAMAS_ESTADO, desligando al paciente real de su cama.

@con_bases
@pytest.mark.parametrize("pid", ["  ", "\t", " pid-inventado-1 "])
def test_pid_del_cliente_nunca_se_escribe_en_cama_ocupada(pedir, sesion, unidad, pid):
    r = pedir("GUARDAR_EVOLUCION", _evo(PATIENT_ID=pid), token=sesion)
    assert r["ok"] is True, r
    assert r["data"]["patientId"] == "pid-inventado-1"
    assert [e["PATIENT_ID"] for e in repo.leer("EVOLUCIONES")] == ["pid-inventado-1"]
    assert _cama()["PATIENT_ID"] == "pid-inventado-1"
    assert all(h["PATIENT_ID"] == "pid-inventado-1" for h in repo.leer("TIMELINE"))


@con_bases
@pytest.mark.parametrize("pid", ["  ", "\t"])
def test_pid_en_blanco_en_ingreso_sobre_cama_libre_genera_uno_nuevo(pedir, sesion, unidad, pid):
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PATIENT_ID=pid, PAC_NOMBRE=NOMBRE,
                                        PAC_COD_HOSPITAL="CP-INV-2",
                                        PAC_FECHA_INGRESO="2026-12-10", PAC_HORA_INGRESO="10:30",
                                        PAC_DIAGNOSTICO="Dx inventado", VENT_SOPORTE="Ambiente",
                                        VENT_VIA_AEREA="Natural"), token=sesion)
    assert r["ok"] is True, r
    nuevo = r["data"]["patientId"]
    assert nuevo.strip() and nuevo == nuevo.strip() and nuevo != pid
    assert [e["PATIENT_ID"] for e in repo.leer("EVOLUCIONES")] == [nuevo]
    assert _cama("2")["PATIENT_ID"] == nuevo
    assert _cama("1")["PATIENT_ID"] == "pid-inventado-1"
