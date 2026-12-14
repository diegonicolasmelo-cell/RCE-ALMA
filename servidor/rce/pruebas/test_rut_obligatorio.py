"""RUT obligatorio mientras el paciente esté hospitalizado y fin de la unión por hora (Manuel, 13-dic-2026).

Una sola regla para todas las puertas: se ingresa con RUT o, en NN, con código de paciente o número de ficha
(`FALTA_IDENTIFICACION`); durante la estadía el RUT se corrige pero no se vacía ni queda inválido; y la falta de RUT
nunca frena la atención de un paciente ya ingresado. Datos inventados."""
import pytest

from rce.logica import camas, coordinacion, evolucion_escritura, kaptus_acciones as ka, pacientes, repo
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_camas import AHORA, cama, ids_fijos, sembrar  # noqa: F401 — ids_fijos es autouse

RUT, OTRO_RUT = "21.555.666-2", "15.999.888-6"
P3, P5 = "pid-inventado-0003", "pid-inventado-0005"
NO_IDENTIFICAN = ["", "   ", None, "NN", "-", "sin rut", "s/i"]
RUT_MALOS = ["21.555.666-3", "1-9", "0-0", "00.000.000-0", "NN"]
CTX = {"firma": "APF", "email": ""}


def poner(n, **campos):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", str(n), campos)


def nn(n=6, cod="CP-4821", pid="pid-inventado-00nn", **campos):
    poner(n, **{"OCUPADA": True, "PATIENT_ID": pid, "NOMBRE": f"Sin nombre · cama {n}", "RUT": "", "COD_HOSPITAL": cod,
                "FECHA_INGRESO": "2026-07-01", "TS_INGRESO": "2026-07-01 08:00", **campos})


# --- Ingresar: RUT, o código / ficha -------------------------------------------------------------------------------

@con_base
@pytest.mark.parametrize("cod", NO_IDENTIFICAN)
def test_el_celular_no_ingresa_sin_rut_ni_codigo(cod):
    sembrar()
    antes = cama(4)
    r = ka.ingreso({"cama": 4, "ts": "2026-07-01 09:30", "codHospital": cod, "nombre": "Inventado Uno"}, ahora=AHORA)
    assert r == {"ok": False, "error": "FALTA_IDENTIFICACION"}
    assert cama(4) == antes and repo.leer("TIMELINE") == []


@con_base
@pytest.mark.parametrize("rut", RUT_MALOS)
def test_un_rut_malo_no_ingresa_aunque_traiga_codigo(rut):
    sembrar()
    assert ka.ingreso({"cama": 4, "rut": rut, "codHospital": "CP-1"}, ahora=AHORA)["error"] == "RUT_INVALIDO"
    r = camas.ingresar_paciente({"idCama": "4", "nombre": "Inventado Uno", "firmaKine": "APF", "rut": rut}, ahora=AHORA)
    assert r["ok"] is False and not cama(4)["OCUPADA"]


@con_base
def test_nn_ingresa_con_codigo_o_ficha_desde_las_tres_puertas():
    sembrar()
    assert ka.ingreso({"cama": 4, "codHospital": "CP-4821"}, ahora=AHORA)["estado"] == "ingresado"
    assert camas.ingresar_paciente({"idCama": "6", "nombre": "NN", "firmaKine": "APF", "codHospital": "Ficha 77"},
                                   ahora=AHORA)["ok"]
    assert evo(7, ES_INGRESO=True, PAC_NOMBRE="NN", PAC_COD_HOSPITAL="Ficha 78")["ok"]
    assert [cama(n)["COD_HOSPITAL"] for n in (4, 6, 7)] == ["CP-4821", "Ficha 77", "Ficha 78"]


@con_base
def test_el_pc_no_ingresa_sin_identificacion():
    """INGRESAR_PACIENTE y, sobre todo, GUARDAR_EVOLUCION con ES_INGRESO: es la puerta que usa la pantalla del RCE."""
    sembrar()
    r = camas.ingresar_paciente({"idCama": "4", "nombre": "Inventado Uno", "firmaKine": "APF"}, ahora=AHORA)
    assert r["ok"] is False and r["codigo"] == "FALTA_IDENTIFICACION"
    r = evo(4, ES_INGRESO=True, PAC_NOMBRE="Inventado Uno")
    assert r["ok"] is False and r["codigo"] == "FALTA_IDENTIFICACION"
    r = evo(4, ES_INGRESO=True, PAC_NOMBRE="Inventado Uno", PAC_RUT="21.555.666-3")
    assert r["ok"] is False and "RUT" in r["error"]
    assert not cama(4)["OCUPADA"] and repo.leer("EVOLUCIONES") == []
    assert evo(4, ES_INGRESO=True, PAC_NOMBRE="Inventado Uno", PAC_RUT=RUT)["ok"] and cama(4)["RUT"] == "21555666-2"


def evo(n, **campos):
    datos = {"ID_CAMA": str(n), "TURNO_KEY": "2026-07-01-Dia", "PLAN_FIRMA_KINE": "APF", **campos}
    return evolucion_escritura.guardar_evolucion(datos, dict(CTX), ahora=AHORA)


# --- Durante la estadía: se corrige, no se vacía -------------------------------------------------------------------

def ident(n, pid, **campos):
    return camas.guardar_identificacion({"idCama": str(n), "patientId": pid, "nombre": "Paciente Ficticio Tres",
                                         "edad": 64, "sexo": "M", "diagnostico": "Dx", **campos}, CTX, ahora=AHORA)


@con_base
@pytest.mark.parametrize("rut", ["", "  ", None, "NN", "-", "21.555.666-3"])
def test_guardar_identificacion_no_borra_el_rut(rut):
    sembrar()
    antes = cama(3)
    assert ident(3, P3, rut=rut)["ok"] is False
    assert cama(3) == antes


@con_base
def test_guardar_identificacion_corrige_y_sin_la_clave_conserva():
    sembrar()
    assert ident(3, P3, rut=RUT)["ok"] and cama(3)["RUT"] == RUT
    r = ident(3, P3)
    assert r["ok"] and r["data"]["rut"] == RUT and cama(3)["RUT"] == RUT


@con_base
def test_paciente_antiguo_sin_rut_se_sigue_atendiendo_y_se_completa():
    sembrar()
    poner(3, RUT="", COD_HOSPITAL="")
    assert ident(3, P3, rut="", diagnostico="Otro dx")["ok"] and cama(3)["DIAGNOSTICO"] == "Otro dx"
    assert evo(3, PATIENT_ID=P3, PAC_NOMBRE="Paciente Ficticio Tres")["ok"]
    assert ka.ingreso({"cama": 3, "pid": P3, "rut": RUT}, ahora=AHORA)["estado"] == "completado"
    assert camas.rut_normal(cama(3)["RUT"]) == "21555666-2"


@con_base
def test_un_rut_antiguo_invalido_si_se_puede_quitar():
    """Un RUT que no identifica a nadie no protege: si no se conoce el bueno, no puede trabar la ficha."""
    sembrar()
    poner(3, RUT="20111222-9")
    assert ident(3, P3, rut="")["ok"] and not cama(3).get("RUT")


@con_base
def test_al_nn_no_se_le_borra_el_codigo_hasta_tener_rut():
    sembrar()
    nn()
    for cod in ("", "NN"):
        assert ident(6, "pid-inventado-00nn", rut="", codHospital=cod)["ok"] is False
    assert cama(6)["COD_HOSPITAL"] == "CP-4821"
    assert ident(6, "pid-inventado-00nn", rut=RUT, codHospital="")["ok"] and not cama(6).get("COD_HOSPITAL")


@con_base
@pytest.mark.parametrize("rut", ["", "NN", "-", "21.555.666-3"])
def test_la_evolucion_se_guarda_pero_no_borra_ni_estropea_el_rut(rut):
    sembrar()
    r = evo(3, PATIENT_ID=P3, PAC_NOMBRE="Paciente Ficticio Tres", PAC_RUT=rut)
    assert r["ok"] and cama(3)["RUT"] == "20111222-2"
    nn()
    assert evo(6, PATIENT_ID="pid-inventado-00nn", PAC_NOMBRE="NN", PAC_COD_HOSPITAL="NN")["ok"]
    assert cama(6)["COD_HOSPITAL"] == "CP-4821"


@con_base
@pytest.mark.parametrize("rut", ["", "-", "NN", "21.555.666-3"])
def test_coordinacion_no_borra_el_rut(rut, monkeypatch):
    sembrar()
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "MCC"})
    r = coordinacion.corregir({"token": "x", "idCama": "3", "cambios": {"RUT": rut}}, AHORA)
    assert r["ok"] is False and cama(3)["RUT"] == "20111222-2"
    assert coordinacion.corregir({"token": "x", "idCama": "3", "cambios": {"RUT": RUT}}, AHORA)["ok"]
    assert cama(3)["RUT"] == "21555666-2"


@con_base
def test_mover_intercambiar_y_deshacer_el_egreso_conservan_rut_y_codigo():
    sembrar()
    poner(3, COD_HOSPITAL="CP-3")
    assert camas.mover_a_cama_vacia("3", "8", CTX, ahora=AHORA, pid_origen=P3)["ok"]
    assert pacientes.intercambiar_camas("8", "5", CTX, ahora=AHORA, pid_a=P3, pid_b=P5)["ok"]
    assert (cama(5)["RUT"], cama(5)["COD_HOSPITAL"], cama(8)["RUT"]) == ("20111222-2", "CP-3", "19.333.444-K")
    r = camas.dar_alta_paciente({"idCama": "5", "patientId": P3, "firmaKine": "APF"}, CTX, ahora=AHORA)
    assert r["ok"] and not cama(5).get("RUT")
    d = pacientes.desegresar_paciente({"idArchivo": r["data"]["idArchivo"], "idCama": "5", "patientId": P3,
                                       "motivo": "egreso por error"}, CTX,
                                      ahora=AHORA)
    assert d["ok"], d
    assert (cama(5)["RUT"], cama(5)["COD_HOSPITAL"]) == ("20111222-2", "CP-3")


# --- ¿Es el mismo? Por RUT; si falta, por código; nunca por la hora ------------------------------------------------

OTRO = "OTRO_PACIENTE_EN_CAMA"


@con_base
def test_dos_pacientes_en_la_misma_cama_al_mismo_minuto_no_se_unen():
    """El ingreso de P1 está en el RCE; otro celular, que vio la cama libre, ingresa a P2 a la misma hora exacta."""
    sembrar()
    ts = "2026-07-01 09:30"
    assert ka.ingreso({"cama": 4, "ts": ts, "codHospital": "CP-1", "pidVisto": "libre"}, ahora=AHORA)["ok"]
    antes = cama(4)
    for p2 in ({"rut": RUT}, {"codHospital": "CP-2"}, {"rut": RUT, "codHospital": "CP-2"}, {}):
        r = ka.ingreso({"cama": 4, "ts": ts, "pidVisto": "libre", "nombre": "Otro", **p2}, ahora=AHORA)
        assert r["error"] == OTRO and "pid" not in r, p2
    assert cama(4) == antes


@con_base
@pytest.mark.parametrize("cod", ["cp 4821", "CP.4821", " Cp – 4821 "])
def test_mismo_codigo_escrito_distinto_es_el_mismo(cod):
    sembrar()
    nn()
    r = ka.ingreso({"cama": 6, "ts": "2026-07-01 09:00", "pidVisto": "libre", "codHospital": cod, "rut": RUT},
                   ahora=AHORA)
    assert r["estado"] == "completado" and r["pid"] == "pid-inventado-00nn"   # el NN que después recibe su RUT
    assert camas.rut_normal(cama(6)["RUT"]) == "21555666-2" and cama(6)["COD_HOSPITAL"] == "CP-4821"


@con_base
def test_otro_codigo_es_otro_paciente_y_el_rut_manda_sobre_el_codigo():
    sembrar()
    nn()
    assert ka.ingreso({"cama": 6, "ts": "2026-07-01 08:00", "pidVisto": "libre", "codHospital": "CP-9"},
                      ahora=AHORA)["error"] == OTRO
    poner(6, RUT="21555666-2")
    assert ka.ingreso({"cama": 6, "pidVisto": "libre", "codHospital": "CP-9", "rut": RUT}, ahora=AHORA)["ok"]
    assert ka.ingreso({"cama": 6, "pidVisto": "libre", "codHospital": "CP-4821", "rut": OTRO_RUT},
                      ahora=AHORA)["error"] == OTRO


@con_base
def test_un_codigo_que_no_identifica_no_une():
    sembrar()
    nn(cod="NN")
    assert ka.ingreso({"cama": 6, "ts": "2026-07-01 08:00", "pidVisto": "libre", "codHospital": "nn"},
                      ahora=AHORA)["error"] == OTRO


@con_base
def test_el_codigo_no_salva_a_un_paciente_a_la_vista_que_es_otro():
    sembrar()
    nn()
    for extra in ({"pid": "pid-de-otro-0001"}, {"pidVisto": "pid-de-otro-0001"}):
        assert ka.ingreso({"cama": 6, "codHospital": "CP-4821", **extra}, ahora=AHORA)["error"] == OTRO


# --- Lo que ve el celular ------------------------------------------------------------------------------------------

@con_base
def test_el_censo_dice_si_falta_el_rut_sin_mandarlo():
    sembrar()
    nn()
    poner(5, RUT="19333444-1")   # inválido: no sirve para los documentos
    filas = {c["cama"]: c for c in ka.censo([3, 4, 5, 6])}
    assert [filas[n].get("faltaRut") for n in (3, 4, 5, 6)] == [None, None, True, True]
    assert "20111222" not in repr(filas) and "4821" not in repr(filas)


@con_base
def test_un_ingreso_nn_no_hereda_el_rut_que_quedo_en_una_cama_libre():
    sembrar()
    poner(4, RUT="20111222-2", COD_HOSPITAL="CP-VIEJO-1")
    assert evo(4, ES_INGRESO=True, PAC_NOMBRE="Inventado Uno")["codigo"] == "FALTA_IDENTIFICACION"
    assert evo(4, ES_INGRESO=True, PAC_NOMBRE="NN", PAC_COD_HOSPITAL="CP-4821")["ok"]
    assert not cama(4).get("RUT") and cama(4)["COD_HOSPITAL"] == "CP-4821"


# --- Revisión independiente (13-dic-2026) --------------------------------------------------------------------------

@con_base
@pytest.mark.parametrize("de_la_cama, que_llega", [("NN 7", "nn7"), ("Cama 6", "cama 6"), ("CP-1.1", "CP-11"), ("7", "7"),
                                                    ("CP-1.123", "CP-11.23"), ("NN 2026", "nn 2026"),
                                                    ("13-12-2026", "13/12/2026"), ("Extranjero 2026", "extranjero 2026"),
                                                    ("S/N 2026", "s/n 2026"), ("HAB 312", "hab 312")])
def test_un_codigo_debil_o_parecido_no_une(de_la_cama, que_llega):
    sembrar()
    nn(cod=de_la_cama)
    antes = cama(6)
    r = ka.ingreso({"cama": 6, "ts": "2026-07-01 08:00", "pidVisto": "libre", "codHospital": que_llega, "rut": RUT,
                    "nombre": "Otro Inventado"}, ahora=AHORA)
    assert r["error"] == OTRO and cama(6) == antes


@con_base
@pytest.mark.parametrize("clave", ["pid", "pidVisto"])
def test_un_nn_a_la_vista_recibe_su_rut_aunque_se_escriba_la_ficha_en_vez_del_codigo(clave):
    sembrar()
    nn()
    r = ka.ingreso({"cama": 6, clave: "pid-inventado-00nn", "rut": RUT, "codHospital": "Ficha 77123",
                    "ts": "2026-07-01 08:00"}, ahora=AHORA)
    assert r["estado"] == "completado" and len(r["avisos"]) == 1 and cama(6)["COD_HOSPITAL"] == "CP-4821"
    assert camas.rut_normal(cama(6)["RUT"]) == "21555666-2"
    assert ka.ingreso({"cama": 6, clave: "pid-inventado-00nn", "rut": OTRO_RUT}, ahora=AHORA)["error"] == OTRO


@con_base
def test_no_se_ingresa_dos_veces_al_mismo_paciente():
    """Por las tres puertas, por RUT (con o sin puntos) o, en NN, por código; un código débil no bloquea a otro NN."""
    sembrar()
    nn()
    assert ka.ingreso({"cama": 4, "rut": "20.111.222-2"}, ahora=AHORA) == {
        "ok": False, "error": "YA_HOSPITALIZADO", "detalle": "cama 3"}
    r = camas.ingresar_paciente({"idCama": "4", "nombre": "NN", "firmaKine": "APF", "codHospital": "cp 4821"}, ahora=AHORA)
    assert r["ok"] is False and "cama 6" in r["error"]
    r = evo(4, ES_INGRESO=True, PAC_NOMBRE="Inventado", PAC_RUT="201112222")
    assert r["ok"] is False and "cama 3" in r["error"] and "20111222" not in r["error"]
    assert not cama(4)["OCUPADA"]
    poner(6, COD_HOSPITAL="NN 1")
    assert ka.ingreso({"cama": 4, "codHospital": "NN 1"}, ahora=AHORA)["estado"] == "ingresado"


@con_base
def test_un_formulario_viejo_no_deshace_el_rut_que_corrigio_coordinacion(monkeypatch):
    sembrar()
    monkeypatch.setattr(coordinacion, "exigir_sesion", lambda *a, **k: {"ok": True, "firma": "MCC"})
    assert coordinacion.corregir({"token": "x", "idCama": "3", "cambios": {"RUT": RUT}}, AHORA)["ok"]
    assert evo(3, PATIENT_ID=P3, PAC_NOMBRE="Paciente Ficticio Tres", PAC_RUT="20111222-2")["ok"]
    assert cama(3)["RUT"] == "21555666-2"


@con_base
@pytest.mark.parametrize("nombre", ["NN", "n.n.", "Sin nombre · cama 9"])
def test_dos_nn_no_frenan_la_evolucion(nombre):
    sembrar()
    nn(8, cod="CP-800", pid="pid-nn-8", NOMBRE="Sin nombre · cama 8")
    nn(9, cod="CP-900", pid="pid-nn-9", NOMBRE=nombre)
    assert evo(8, PATIENT_ID="pid-nn-8", PAC_NOMBRE=nombre)["ok"]


@con_base
def test_una_cama_sin_patient_id_se_completa_nombrandola(monkeypatch):
    sembrar()
    poner(3, PATIENT_ID="", RUT="20111222-2", EDAD="")
    real, vistos = camas.guardar_identificacion, []
    monkeypatch.setattr(ka.camas, "guardar_identificacion", lambda d, c, **k: vistos.append(d["patientId"]) or real(d, c, **k))
    assert ka.ingreso({"cama": 3, "rut": "20.111.222-2", "edad": 64}, ahora=AHORA)["estado"] == "completado"
    assert vistos == ["sin-pid:3"]


def test_formas_de_escribir():
    assert camas.rut_identifica("21.555.666–2") and camas.rut_normal("21.555.666–2") == "21555666-2"
    assert camas.rut_para_comparar("01234567-4") == camas.rut_para_comparar("1.234.567-4")
    assert not camas.codigo_identifica("Pasaporte venezolano 4821")   # se guardan 20 letras: quedaría sin números


@con_base
def test_el_mismo_codigo_no_une_si_el_nombre_o_la_fecha_dicen_que_es_otro():
    sembrar()
    nn(NOMBRE="Real Uno Inventado")
    base = {"cama": 6, "pidVisto": "libre", "codHospital": "CP-4821", "rut": RUT}
    antes = cama(6)
    assert ka.ingreso({**base, "ts": "2026-07-01 09:00", "nombre": "Real Dos Inventado"}, ahora=AHORA)["error"] == OTRO
    assert ka.ingreso({**base, "ts": "2026-06-01 09:00"}, ahora=AHORA)["error"] == OTRO
    assert cama(6) == antes
    # Con el paciente a la vista, o sin nada que lo contradiga, sí.
    assert ka.ingreso({**base, "ts": "2026-07-01 09:00", "nombre": "NN"}, ahora=AHORA)["estado"] == "completado"


@con_base
def test_un_formulario_viejo_no_deshace_el_rut_que_corrigio_el_lapiz():
    sembrar()
    assert ident(3, P3, rut=RUT)["ok"]
    assert "20111222" not in cama(3)["CORRECCIONES_JSON"] and "21555666" not in cama(3)["CORRECCIONES_JSON"]
    assert evo(3, PATIENT_ID=P3, PAC_NOMBRE="Paciente Ficticio Tres", PAC_RUT="20111222-2")["ok"]
    assert camas.rut_normal(cama(3)["RUT"]) == "21555666-2"
    assert ident(3, P3, rut="15.999.888–6")["ok"] and cama(3)["RUT"] == "15.999.888-6"   # el lápiz sí lo vuelve a corregir
