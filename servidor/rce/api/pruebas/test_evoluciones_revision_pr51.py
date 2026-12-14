"""Revisión de seguridad del PR #51 (GUARDAR_EVOLUCION, ANULAR_EVENTO y plantillas): una prueba por hallazgo, con los
escenarios exactos del comentario de la revisión. Todo inventado.

1. GUARDAR_EVOLUCION: cama inexistente, cama que cambió de paciente, cama vacía (y el ingreso, que sí pasa),
   PATIENT_ID que no es texto, TURNO_KEY mal formado, turno anterior al ingreso, turno pasado de otro paciente, turno
   anterior al último de la cama (se guarda, la cama no retrocede) y un repo.actualizar que no encuentra su fila.
2. ANULAR_EVENTO: evolución archivada (no se revive ni reocupa la cama), cama libre, todo dentro del candado y la
   copia de lo anulado en AUDIT_LOG (cifrada).
3. Efectos en la misma transacción: si la reintubación o las evaluaciones fallan no queda nada; re-guardar sin
   EXT_REINTUB quita la fila de REINTUBACIONES; una evaluación corregida reemplaza a la anterior.
4. El hito de ingreso sin diagnóstico no lleva el nombre.
5. Plantillas: el dueño es la firma de la sesión; ACTUALIZADO_POR sale de la sesión.
6. Infinity, 1e308, JSON muy hondo y dígitos no ASCII: VALIDACION, nunca INTERNO."""
import json

import pytest

from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_evoluciones_escritura import NOMBRE, _crudo, _evo, unidad  # noqa: F401
from rce.logica import evolucion_escritura, repo

TK = "2026-12-10-Dia"
MOTIVO = "Error de digitación"   # Diego 0b22283 (7.26): ANULAR_EVENTO exige motivo


def _sin_escrituras(cama="1"):
    assert repo.leer("EVOLUCIONES") == []
    for hoja in ("PROCEDIMIENTOS", "TIMELINE", "NOTIFICACIONES", "EVALUACIONES", "REINTUBACIONES"):
        assert repo.leer(hoja) == [], hoja
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", cama).get("ULTIMO_TURNO_KEY", "") == ""


def _rechazo(r, *trozos):
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    for t in trozos:
        assert t in r["error"], r


# --- 1. GUARDAR_EVOLUCION: la cama ---------------------------------------------------------------------------------

@con_bases
def test_cama_inexistente(pedir, sesion, unidad):
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="99", VENT_SOPORTE="Ambiente"), token=sesion), "no existe")
    assert repo.leer("EVOLUCIONES") == [] and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "99") is None


@con_bases
def test_cama_que_cambio_de_paciente(pedir, sesion, unidad):
    """Una pantalla vieja manda el PATIENT_ID del paciente anterior: no pisa la identidad del que está hoy."""
    r = pedir("GUARDAR_EVOLUCION", _evo(PATIENT_ID="pid-paciente-anterior", PAC_NOMBRE="Otro Inventado"), token=sesion)
    _rechazo(r, "un paciente que ya no está en la cama")   # mensaje de Diego 0b22283
    _sin_escrituras()
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    assert cama["PATIENT_ID"] == "pid-inventado-1" and cama.get("NOMBRE", "") == ""


@con_bases
def test_patient_id_de_la_cama_pasa(pedir, sesion, unidad):
    r = pedir("GUARDAR_EVOLUCION", _evo(PATIENT_ID="pid-inventado-1"), token=sesion)
    assert r["ok"] is True and r["data"]["patientId"] == "pid-inventado-1"


@con_bases
@pytest.mark.parametrize("pid", [5, True, {"a": 1}, ["pid-inventado-1"]])
def test_patient_id_solo_texto(pedir, sesion, unidad, pid):
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(PATIENT_ID=pid), token=sesion), "PATIENT_ID")
    _sin_escrituras()


@con_bases
def test_cama_vacia_no_se_ocupa_con_un_fantasma(pedir, sesion, unidad):
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", VENT_SOPORTE="Ambiente", VENT_VIA_AEREA="Natural"), token=sesion)
    _rechazo(r, "libre")
    _sin_escrituras("2")
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")
    assert cama["OCUPADA"] is False and cama.get("PATIENT_ID", "") == ""


@con_bases
def test_cama_vacia_ingreso_legitimo_y_con_patient_id(pedir, sesion, unidad):
    """El botón «+ Ingresar Paciente» de la pantalla de Diego: ES_INGRESO sin PATIENT_ID. Pasa."""
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PAC_NOMBRE=NOMBRE,
                                             PATIENT_ID="pid-inventado-elegido"), token=sesion), "libre")
    _sin_escrituras("2")
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PAC_NOMBRE=NOMBRE, PAC_DIAGNOSTICO="Dx inventado",
                                    PAC_COD_HOSPITAL="CP-INV-2"), token=sesion)
    assert r["ok"] is True and r["data"]["accion"] == "crear"
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")
    assert cama["OCUPADA"] is True and cama["PATIENT_ID"] == r["data"]["patientId"] != ""
    # el re-guardado del ingreso con la pantalla todavía en «ingreso» (cIng='true') también pasa
    r2 = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PAC_NOMBRE=NOMBRE, VENT_FIO2=40), token=sesion)
    assert r2["ok"] is True and r2["data"]["accion"] == "actualizar"


@con_bases
@pytest.mark.parametrize("tk", ["2026-12-10", "2026-13-40-Dia", "2026-12-10-Tarde", "2026-12-10-dia", " 2026-12-10-Dia",
                                "2026-12-10-Dia-x", "x", "٢٠٢٦-12-10-Dia"])
def test_turno_key_mal_formado(pedir, sesion, unidad, tk):
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY=tk), token=sesion), "TURNO_KEY")
    _sin_escrituras()


@con_bases
def test_turno_anterior_al_ingreso(pedir, sesion, unidad):
    """La cama 1 ingresó el 2026-12-01: un turno del 2026-11-20 no puede ser de este paciente."""
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-11-20-Dia"), token=sesion), "anterior al ingreso")
    _sin_escrituras()
    # la noche anterior al día del ingreso sí (un ingreso de madrugada cae en la Noche del día anterior)
    assert pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-11-30-Noche"), token=sesion)["ok"] is True


@con_bases
def test_turno_anterior_al_ultimo_no_retrocede_la_cama(pedir, sesion, unidad):
    r = pedir("GUARDAR_EVOLUCION", _evo(VENT_SOPORTE="VM", VENT_VIA_AEREA="TOT", INTUB_OCURRIO=True, INTUB_HORA="10:00",
                                        PROC_JSON='["INTUBACIÓN"]'), token=sesion)
    assert r["ok"] is True, r
    antes = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    assert antes["ULTIMO_TURNO_KEY"] == TK and antes["SOPORTE"] == "VM"
    r = pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-12-09-Noche", VENT_SOPORTE="Ambiente", VENT_VIA_AEREA="Natural",
                                        TRANS_MOTIVO="Corrección de un turno pasado inventada",
                                        PLAN_NOTA_TURNO="Corrección inventada"), token=sesion)
    assert r["ok"] is True and r["data"]["accion"] == "crear", r
    assert {e["TURNO_KEY"] for e in repo.leer("EVOLUCIONES")} == {TK, "2026-12-09-Noche"}
    despues = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    for k in ("ULTIMO_TURNO_KEY", "SOPORTE", "VIA_AEREA", "FECHA_INICIO_SOPORTE", "TEXTO_EVO_DIA", "TEXTO_EVO_NOCHE"):
        assert despues.get(k) == antes.get(k), k
    assert "Corrección inventada" in despues["TIMELINE_JSON"]   # el timeline sí se refresca


@con_bases
def test_turno_pasado_de_otro_paciente(pedir, sesion, unidad):
    """La vista retrospectiva de Diego («Ver / editar» un día pasado) sobre una cama que ese día tenía otro paciente."""
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-09-Dia", "ID_CAMA": "1", "PATIENT_ID": "pid-otro",
                                  "TURNO_KEY": "2026-12-09-Dia", "FECHA": "2026-12-09", "TURNO": "Dia"})
    assert pedir("GUARDAR_EVOLUCION", _evo(), token=sesion)["ok"] is True
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-12-09-Dia", VENT_FIO2=50), token=sesion), "otro paciente")
    assert len(repo.leer("EVOLUCIONES")) == 2


@con_bases
def test_actualizar_sin_fila_revierte_todo(pedir, sesion, unidad, monkeypatch):
    assert pedir("GUARDAR_EVOLUCION", _evo(), token=sesion)["ok"] is True
    n_evo, n_tl = len(repo.leer("EVOLUCIONES")), len(repo.leer("TIMELINE"))
    monkeypatch.setattr(repo, "actualizar", lambda *a, **k: False)
    r = pedir("GUARDAR_EVOLUCION", _evo(TURNO_KEY="2026-12-09-Noche", PLAN_NOTA_TURNO="Nota inventada"), token=sesion)
    assert r == {"ok": False, "error": "guardarEvolucion: EscrituraFallida", "codigo": "INTERNO"}
    assert len(repo.leer("EVOLUCIONES")) == n_evo and len(repo.leer("TIMELINE")) == n_tl
    assert repo.leer("NOTIFICACIONES") == []


# --- 2. ANULAR_EVENTO ---------------------------------------------------------------------------------------------

def _archivar(cama, pid, **extra):
    repo.insertar("EVOLUCIONES_ARCHIVO", {"ID_EVOLUCION": f"CAMA_{cama}_{TK}", "ID_CAMA": cama, "PATIENT_ID": pid,
                                          "TURNO_KEY": TK, "FECHA": "2026-12-10", "TURNO": "Dia", **extra})


@con_bases
@pytest.mark.parametrize("con_pid", [False, True])
def test_anular_archivada_no_revive_ni_reocupa(pedir, sesion, unidad, con_pid):
    _archivar("2", "pid-egresado", DECAN_OCURRIO=True, DECAN_TIPO="protocolo", VENT_VIA_AEREA="TQT",
              VENT_VIA_AEREA_FINAL="Natural", PROC_JSON='["DECANULACIÓN"]')
    datos = {"idCama": "2", "turnoKey": TK, "tipo": "decan", "motivo": MOTIVO, **({"patientId": "pid-egresado"} if con_pid else {})}
    _rechazo(pedir("ANULAR_EVENTO", datos, token=sesion), "archivo")
    assert repo.leer("EVOLUCIONES") == []
    arch = repo.leer("EVOLUCIONES_ARCHIVO")[0]
    assert arch["DECAN_OCURRIO"] is True and "DECANULACIÓN" in arch["PROC_JSON"]
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")
    assert cama["OCUPADA"] is False and cama.get("PATIENT_ID", "") == ""


@con_bases
def test_anular_en_cama_libre(pedir, sesion, unidad):
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": f"CAMA_3_{TK}", "ID_CAMA": "3", "PATIENT_ID": "pid-suelto",
                                  "TURNO_KEY": TK, "FECHA": "2026-12-10", "TURNO": "Dia", "TOT_CAMBIO": True})
    _rechazo(pedir("ANULAR_EVENTO", {"idCama": "3", "turnoKey": TK, "tipo": "cambio_tot", "motivo": MOTIVO}, token=sesion), "libre")
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["OCUPADA"] is False
    assert repo.leer("EVOLUCIONES")[0]["TOT_CAMBIO"] is True


@con_bases
def test_anular_lee_todo_dentro_del_candado(pedir, sesion, unidad, monkeypatch):
    assert pedir("GUARDAR_EVOLUCION", _evo(TOT_CAMBIO=True, TOT_CAMBIO_MOTIVO="Fuga inventada"), token=sesion)["ok"]
    dentro = []
    real_candado, real_ubicar = evolucion_escritura.con_candado, evolucion_escritura.ubicar_evolucion_de_turno

    def candado(nombre, hacer):
        def envuelto():
            dentro.append(True)
            try:
                return hacer()
            finally:
                dentro.pop()
        return real_candado(nombre, envuelto)

    def ubicar(*a):
        assert dentro, "ubicar_evolucion_de_turno fuera del candado"
        return real_ubicar(*a)
    monkeypatch.setattr(evolucion_escritura, "con_candado", candado)
    monkeypatch.setattr(evolucion_escritura, "ubicar_evolucion_de_turno", ubicar)
    assert pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "cambio_tot", "motivo": MOTIVO}, token=sesion)["ok"] is True


@con_bases
def test_anular_deja_copia_cifrada_en_audit_log(pedir, sesion, unidad):
    motivo = "Fuga secreta inventada"
    assert pedir("GUARDAR_EVOLUCION", _evo(TOT_CAMBIO=True, TOT_CAMBIO_MOTIVO=motivo), token=sesion)["ok"]
    r = pedir("ANULAR_EVENTO", {"idCama": "1", "turnoKey": TK, "tipo": "cambio_tot", "motivo": MOTIVO}, token=sesion)
    assert r["ok"] is True
    assert repo.leer("EVOLUCIONES")[0].get("TOT_CAMBIO_MOTIVO", "") == ""
    copia = [a for a in repo.leer("AUDIT_LOG") if a["ACCION"] == "ANULAR_EVENTO_COPIA"]
    assert len(copia) == 1 and copia[0]["PATIENT_ID"] == "pid-inventado-1" and copia[0]["FIRMA"] == "KU1"
    resumen = json.loads(copia[0]["RESUMEN"])
    assert resumen["tipos"] == ["cambio_tot"] and resumen["antes"]["TOT_CAMBIO_MOTIVO"] == motivo
    assert motivo not in _crudo("AUDIT_LOG")
    assert resumen["motivo"] == MOTIVO and MOTIVO not in _crudo("AUDIT_LOG")   # el motivo, también cifrado


@con_bases
@pytest.mark.parametrize("motivo", [None, "", "abc", "   ab   ", 12])
def test_anular_sin_motivo_es_rechazo_sin_escribir(pedir, sesion, unidad, motivo):
    """Diego 0b22283 (7.26): sin motivo (≥4 caracteres, recortado) no se anula; se revisa antes que el tipo."""
    assert pedir("GUARDAR_EVOLUCION", _evo(TOT_CAMBIO=True, TOT_CAMBIO_MOTIVO="Fuga inventada"), token=sesion)["ok"]
    antes = repo.leer("EVOLUCIONES")
    for tipo in ("cambio_tot", "tipo-inventado"):
        datos = {"idCama": "1", "turnoKey": TK, "tipo": tipo, **({} if motivo is None else {"motivo": motivo})}
        _rechazo(pedir("ANULAR_EVENTO", datos, token=sesion), "Elige el motivo de la anulación.")
    assert repo.leer("EVOLUCIONES") == antes
    assert not [a for a in repo.leer("AUDIT_LOG") if a["ACCION"] in ("ANULAR_EVENTO", "ANULAR_EVENTO_COPIA")]


# --- 3. Efectos en la misma transacción --------------------------------------------------------------------------

def _reintub(**extra):
    return _evo(VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", EXT_REINTUB=True, EXT_REINTUB_RAZ="Falla inventada",
                REINTUB_HORA="11:30", PROC_JSON='["REINTUBACIÓN"]', **extra)


@con_bases
@pytest.mark.parametrize("efecto", ["registrar_reintubacion", "eval_desde_evolucion"])
def test_efecto_que_falla_revierte_todo(pedir, sesion, unidad, monkeypatch, efecto):
    def revienta(*a, **k):
        raise RuntimeError("falla inventada")
    monkeypatch.setattr(evolucion_escritura, efecto, revienta)
    r = pedir("GUARDAR_EVOLUCION", _reintub(EVAL_T_MRC=40, PLAN_NOTA_TURNO="Nota inventada"), token=sesion)
    assert r == {"ok": False, "error": "guardarEvolucion: RuntimeError", "codigo": "INTERNO"}
    _sin_escrituras()


@con_bases
def test_reguardar_sin_reintubacion_quita_la_fila(pedir, sesion, unidad):
    assert pedir("GUARDAR_EVOLUCION", _reintub(), token=sesion)["ok"] is True
    assert [x["ID_REINTUB"] for x in repo.leer("REINTUBACIONES")] == [f"CAMA_1_{TK}_REINTUB"]
    r = pedir("GUARDAR_EVOLUCION", _evo(VENT_VIA_AEREA="TOT", VENT_SOPORTE="VM", EXT_REINTUB=False, PROC_JSON="[]"),
              token=sesion)
    assert r["ok"] is True and r["data"]["accion"] == "actualizar"
    assert repo.leer("REINTUBACIONES") == []
    # si el payload calla EXT_REINTUB, se hereda del guardado anterior y la fila no se toca
    assert pedir("GUARDAR_EVOLUCION", _reintub(), token=sesion)["ok"] is True
    assert pedir("GUARDAR_EVOLUCION", _evo(VENT_FIO2=40), token=sesion)["ok"] is True
    assert len(repo.leer("REINTUBACIONES")) == 1


@con_bases
def test_evaluacion_corregida_reemplaza(pedir, sesion, unidad):
    assert pedir("GUARDAR_EVOLUCION", _evo(EVAL_T_MRC=40), token=sesion)["ok"] is True
    assert pedir("GUARDAR_EVOLUCION", _evo(EVAL_T_MRC=45), token=sesion)["ok"] is True
    assert pedir("GUARDAR_EVOLUCION", _evo(EVAL_T_MRC=45), token=sesion)["ok"] is True   # sin cambio: nada nuevo
    mrc = [e for e in repo.leer("EVALUACIONES") if e["ESCALA"] == "MRC"]
    vivas = [e for e in mrc if not e["ANULADA"]]
    assert len(mrc) == 2 and len(vivas) == 1 and str(vivas[0]["TOTAL"]) == "45"
    assert str(repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["ULT_MRC"]) == "45"
    hitos = [h["TEXTO"] for h in repo.leer("TIMELINE") if h["TIPO"] == "evaluacion"]
    assert hitos == ["📐 MRC-ss 45 (KU1)"]
    assert "MRC-ss 40" not in repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["TIMELINE_JSON"]


# --- 4. Hito de ingreso sin diagnóstico ---------------------------------------------------------------------------

@con_bases
def test_hito_de_ingreso_sin_diagnostico_no_lleva_el_nombre(pedir, sesion, unidad):
    r = pedir("GUARDAR_EVOLUCION", _evo(ID_CAMA="2", ES_INGRESO=True, PAC_NOMBRE=NOMBRE, PAC_EDAD=50,
                                        PAC_COD_HOSPITAL="CP-INV-2"), token=sesion)
    assert r["ok"] is True
    assert [h["TEXTO"] for h in repo.leer("TIMELINE") if h["TIPO"] == "ingreso"] == ["Ingreso UCI. Dx: Sin especificar"]
    assert NOMBRE not in _crudo("TIMELINE") and NOMBRE not in _crudo("CAMAS_ESTADO")
    assert NOMBRE not in repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")["TIMELINE_JSON"]


# --- 5. Plantillas ------------------------------------------------------------------------------------------------

PLANT = {"nombre": "Mía inventada", "caso": "general", "cuerpo": "{dia} {plan}"}


@con_bases
def test_plantilla_a_nombre_de_otro(pedir, sesion, unidad):
    r = pedir("PLANTILLA_GUARDAR", {**PLANT, "dueno": "KU2"}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "NO_AUTORIZADO" and "KU1" in r["error"]
    assert repo.leer("PLANTILLAS_EVOLUCION") == []
    r = pedir("PLANTILLA_GUARDAR", {**PLANT, "dueno": " ku1 "}, token=sesion)
    assert r["ok"] is True
    fila = repo.leer("PLANTILLAS_EVOLUCION")[0]
    assert fila["DUENO"] == "KU1" and fila["ACTUALIZADO_POR"] == "KU1"


@con_bases
def test_retirar_plantilla_de_otro_con_su_firma(pedir, sesion, unidad):
    repo.insertar("PLANTILLAS_EVOLUCION", {"ID": "pl_ajena", "DUENO": "KU2", "CASO": "general", "NOMBRE": "De KU2",
                                           "CUERPO": "{dia}", "ACTIVO": True, "ORDEN": 1})
    r = pedir("PLANTILLA_RETIRAR", {"id": "pl_ajena", "dueno": "KU2"}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "NO_AUTORIZADO"
    assert repo.leer("PLANTILLAS_EVOLUCION")[0]["ACTIVO"] is True
    pedir("PLANTILLA_GUARDAR", {**PLANT, "dueno": "KU1"}, token=sesion)
    mia = next(p for p in repo.leer("PLANTILLAS_EVOLUCION") if p["DUENO"] == "KU1")
    assert pedir("PLANTILLA_RETIRAR", {"id": mia["ID"], "dueno": "KU1"}, token=sesion)["ok"] is True
    mia = repo.buscar("PLANTILLAS_EVOLUCION", "ID", mia["ID"])
    assert mia["ACTIVO"] is False and mia["ACTUALIZADO_POR"] == "KU1"


# --- 6. Números y JSON --------------------------------------------------------------------------------------------

def _crudo_evo(token, campo, literal):
    return ('{"accion":"GUARDAR_EVOLUCION","token":%s,"datos":{"ID_CAMA":"1","TURNO_KEY":"%s","PLAN_FIRMA_KINE":"KU1",'
            '"%s":%s}}') % (json.dumps(token), TK, campo, literal)


@con_bases
@pytest.mark.parametrize("campo", ["VENT_PPL", "VENT_PMAX", "VENT_TI", "RESP_KTR_CANT", "N_REINTUB", "PAC_PESO_IDEAL"])
@pytest.mark.parametrize("literal", ["Infinity", "-Infinity", "1e400", "1e308", '"Infinity"', '"1e308"', '"1e400"',
                                     "1e20", '"99999999999999999999"'])
def test_numeros_no_finitos_o_enormes(pedir, sesion, unidad, campo, literal):
    r = pedir(None, crudo=_crudo_evo(sesion, campo, literal))
    _rechazo(r, campo)
    _sin_escrituras()


@con_bases
@pytest.mark.parametrize("valor", ["٣٠", "３０", "3٠"])
def test_digitos_no_ascii(pedir, sesion, unidad, valor):
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(VENT_FIO2=valor), token=sesion), "VENT_FIO2")
    _sin_escrituras()


@con_bases
@pytest.mark.parametrize("campo", ["PROC_JSON", "ANOTACIONES_JSON", "FASE_JSON", "TEXTO_BLOQUES", "MUE_TIPOS_JSON"])
def test_json_en_texto_demasiado_hondo(pedir, sesion, unidad, campo):
    _rechazo(pedir("GUARDAR_EVOLUCION", _evo(**{campo: "[" * 3000 + "]" * 3000}), token=sesion), campo)
    _sin_escrituras()


@con_bases
def test_lo_legitimo_sigue_pasando(pedir, sesion, unidad):
    """Números grandes pero razonables, textos que empiezan con números, códigos largos y JSON normal."""
    r = pedir("GUARDAR_EVOLUCION", _evo(VENT_VT="450", VENT_TI=0.9, PAC_COD_HOSPITAL="12345678901234567890",
                                        PLAN_PLANES="1e308 no es un número aquí", PROC_JSON='["PVE"]',
                                        ANOTACIONES_JSON=json.dumps([{"t": "a", "h": "10:00"}]),
                                        CHARLSON_JSON=json.dumps({"it": [1, 2], "edad": True})), token=sesion)
    assert r["ok"] is True, r
