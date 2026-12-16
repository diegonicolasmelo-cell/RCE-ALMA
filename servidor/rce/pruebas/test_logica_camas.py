"""Pruebas de rce.logica.camas (porte de svc_camas.gs y de la identificación/historia de svc_kaptus.gs).

Casos sacados de las grabaciones del oráculo (`servidor/paridad/movil/grabaciones/14_ingreso_egreso_rce.json`,
`15_mis_camas_historia.json`, `08_efectos_traslado.json`). Datos inventados. `sembrar()` la usan también las pruebas
de equipos, turnos y acciones del enlace."""
import json
from datetime import datetime, timezone

import pytest

from rce.logica import camas, config, ids, repo
from rce.pruebas.conftest import con_base

AHORA = datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc)   # 10:00 en Santiago (invierno, UTC-4)

KINES = [
    {"FIRMA": "APF", "NOMBRE": "Ana Prueba Ficticia", "EMAIL": "ana.prueba@inventado.test", "ACTIVO": True},
    {"FIRMA": "BES", "NOMBRE": "Bruno Ensayo Simulado", "EMAIL": "", "ACTIVO": True},
    {"FIRMA": "ZZQ", "NOMBRE": "Zoe Quinta Ficticia", "EMAIL": "zoe.quinta@inventado.test", "ACTIVO": True},
]
EQUIPOS = [
    {"ID_VM": "vm-inv-01", "NOMBRE": "PB 840 1", "MARCA": "MarcaDemo", "MODELO": "840", "CATEGORIA": "VM",
     "ESTADO": "Operativo", "ACTIVO": True, "UBIC_TIPO": "CAMA", "UBIC_DETALLE": "3", "EN_USO": True,
     "NUM_SERIE": "SER-INV-001"},
    {"ID_VM": "vm-inv-02", "NOMBRE": "PB 840 2", "MARCA": "MarcaDemo", "MODELO": "840", "CATEGORIA": "VM",
     "ESTADO": "Operativo", "ACTIVO": True, "UBIC_TIPO": "BODEGA", "EN_USO": False},
    {"ID_VM": "vm-inv-03", "NOMBRE": "V60 1", "MARCA": "MarcaDemo", "MODELO": "V60", "CATEGORIA": "VNI",
     "ESTADO": "Operativo", "ACTIVO": True, "UBIC_TIPO": "BODEGA", "EN_USO": False},
    {"ID_VM": "vm-inv-04", "NOMBRE": "Airvo 2 1", "MARCA": "MarcaDemo", "MODELO": "Airvo 2", "CATEGORIA": "CNAF",
     "ESTADO": "Operativo", "ACTIVO": True, "UBIC_TIPO": "CAMA", "UBIC_DETALLE": "5", "EN_USO": True},
    {"ID_VM": "vm-inv-05", "NOMBRE": "PB 840 9", "MARCA": "MarcaDemo", "MODELO": "840", "CATEGORIA": "VM",
     "ESTADO": "De baja", "ACTIVO": True, "UBIC_TIPO": "BODEGA", "EN_USO": False},
]
CAMA_3 = {"OCUPADA": True, "STATUS_CAMA": "Ocupada", "PATIENT_ID": "pid-inventado-0003", "COD_PACIENTE": "COD-INV-03",
          "NOMBRE": "Paciente Ficticio Tres", "RUT": "20111222-2", "EDAD": 64, "SEXO": "M", "TALLA_CM": 170,
          "DIAGNOSTICO": "Neumonía (inventado)", "VIA_AEREA": "TOT", "SOPORTE": "VM", "MODO": "VC-AC",
          "TOT_NUMERO": "7.5", "TOT_CM_LABIO": "22", "FECHA_INGRESO": "2026-06-28", "TS_INGRESO": "2026-06-28 15:00",
          "FECHA_INICIO_VA": "2026-06-28", "TS_INICIO_VA": "2026-06-28 15:00", "FECHA_INICIO_SOPORTE": "2026-06-28",
          "TS_INICIO_SOPORTE": "2026-06-28 15:00", "HISTORIA_ENTREGA": "Ingresa por neumonía grave (texto inventado).",
          "HISTORIA_FIRMA": "APF", "HISTORIA_FECHA": "2026-06-30"}
CAMA_5 = {"OCUPADA": True, "STATUS_CAMA": "Ocupada", "PATIENT_ID": "pid-inventado-0005", "COD_PACIENTE": "COD-INV-05",
          "NOMBRE": "Paciente Ficticia Cinco", "RUT": "19.333.444-K", "EDAD": 47, "SEXO": "F", "TALLA_CM": 160,
          "DIAGNOSTICO": "Pancreatitis (inventado)", "VIA_AEREA": "Natural", "SOPORTE": "CNAF", "MODO": "Alto flujo",
          "FECHA_INGRESO": "2026-07-01", "TS_INGRESO": "2026-07-01 08:00", "FECHA_INICIO_SOPORTE": "2026-07-01",
          "TS_INICIO_SOPORTE": "2026-07-01 08:00"}


def sembrar(config=None, camas_n=14):
    """La base de `_comun.json`: NUM_CAMAS 12, 14 camas (3 y 5 ocupadas), kinesiólogos y equipos."""
    for clave, valor in {"NUM_CAMAS": "12", **(config or {})}.items():
        repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": valor})
    for i in range(1, camas_n + 1):
        fila = {"ID_CAMA": str(i), "OCUPADA": False}
        fila.update({3: CAMA_3, 5: CAMA_5}.get(i, {}))
        repo.insertar("CAMAS_ESTADO", fila)
    for k in KINES:
        repo.insertar("KINESIOLOGOS", k)
    for e in EQUIPOS:
        repo.insertar("VENTILADORES", e)


@pytest.fixture(autouse=True)
def ids_fijos():
    ids.fijar(ids.Secuencia())
    yield
    ids.fijar(None)


def cama(n):
    return repo.buscar("CAMAS_ESTADO", "ID_CAMA", str(n))


@pytest.mark.parametrize("rut, valido, normal", [
    ("21.555.666-2", True, "21555666-2"), ("19.333.444-k", True, "19333444-K"), ("", True, ""),
    ("21.555.666-3", False, "21555666-3"), ("1", False, ""), ("12a45-6", False, "1245-6"), (None, True, ""),
])
def test_rut(rut, valido, normal):
    assert camas.rut_valido(rut) is valido
    assert camas.rut_normal(rut) == normal


@con_base
def test_codigo_del_paciente():
    assert camas.generar_cod_paciente("Paciente Ficticia Cuatro", 58, "2026-07-01", ahora=AHORA) == "010726Pficticiac58"
    assert camas.generar_cod_paciente("Sin nombre · cama 6", "", "2026-07-01", ahora=AHORA) == "010726Scama6"
    assert camas.generar_cod_paciente("Ñandú Pérez", "70", "", ahora=AHORA) == "010726Nperez70"


@con_base
def test_ingresar_paciente_como_kaptus():
    sembrar()
    r = camas.ingresar_paciente({
        "idCama": "4", "nombre": "Paciente Ficticia Cuatro", "rut": "21.555.666-2", "edad": 58, "sexo": "F",
        "talla": 165, "fechaIngreso": "2026-07-01", "horaIngreso": "09:30", "viaAerea": "TOT", "soporte": "VM",
        "modo": "VC-AC", "diagnostico": "Shock séptico (inventado)", "totNum": "7.5", "totCm": "21", "tqtCal": "",
        "firmaKine": "APF", "codHospital": "HOSP-INV-0004", "residente": "r2"}, {"firma": "APF", "email": ""},
        ahora=AHORA)
    assert r["ok"] and r["data"]["accion"] == "ingreso" and r["data"]["cod"] == "010726Pficticiac58"
    c = cama(4)
    assert c["PATIENT_ID"] == r["data"]["patientId"] and c["RUT"] == "21555666-2" and c["PESO_IDEAL_KG"] == 57
    assert (c["TS_INGRESO"], c["TS_INICIO_VA"], c["TS_INICIO_SOPORTE"]) == ("2026-07-01 09:30",) * 3
    assert c["RESIDENTE"] == "R2" and c["FIRMA_KINE"] == "APF" and c["MODO"] == "VC-AC" and c["TOT_CM_LABIO"] == "21"
    hito = repo.leer("TIMELINE")[0]
    assert hito["TIPO"] == "ingreso" and hito["TEXTO"] == "Ingreso a UCI. Dx: Shock séptico (inventado)"
    assert hito["TIMESTAMP"] == "2026-07-01 10:00:00" and hito["AUTOR"] == "APF"
    cache = json.loads(c["TIMELINE_JSON"])
    assert list(cache[0]) == ["ID_HITO", "ID_CAMA", "PATIENT_ID", "FECHA", "TURNO", "TIPO", "TEXTO", "AUTOR",
                              "AUTOR_EMAIL", "TIMESTAMP", "DATOS_JSON"]
    otra = camas.ingresar_paciente({"idCama": "4", "nombre": "X Y", "firmaKine": "APF", "codHospital": "CP-INV-4"}, ahora=AHORA)
    assert otra == {"ok": False, "error": "La cama 4 ya está ocupada.", "codigo": "VALIDACION"}


@con_base
def test_ingresar_valida_y_hora_futura_es_de_ayer():
    sembrar()
    assert camas.ingresar_paciente({"idCama": "6", "nombre": "", "firmaKine": "", "edad": 12}, ahora=AHORA) == {
        "ok": False, "codigo": "VALIDACION",
        "error": "Validación: Falta nombre del paciente; Falta firma del kinesiólogo; Edad fuera de rango (15-110): 12"}
    r = camas.ingresar_paciente({"idCama": "6", "nombre": "Sin nombre · cama 6", "firmaKine": "KAPTUS",
                                 "horaIngreso": "23:00", "codHospital": "CP-INV-6"}, {"firma": "KAPTUS"}, ahora=AHORA)
    assert r["ok"] and cama(6)["TS_INGRESO"] == "2026-06-30 23:00" and cama(6)["VIA_AEREA"] == "Natural"
    assert "PESO_IDEAL_KG" not in cama(6) and cama(6)["MODO"] == "Sin soporte"
    assert camas.ingresar_paciente({"idCama": "99", "nombre": "A", "firmaKine": "F",
                                   "codHospital": "CP-INV-9"}, ahora=AHORA)["codigo"] == \
        "NO_ENCONTRADO"


@con_base
def test_dar_alta_archiva_limpia_y_deja_el_equipo_sin_uso():
    sembrar()
    r = camas.dar_alta_paciente({"idCama": "3", "motivoEgreso": "Alta a domicilio", "destinoEgreso": "Domicilio",
                                 "firmaKine": "APF", "observaciones": "Alta registrada desde Kaptus", "turno": "Dia"},
                                {"firma": "APF", "email": ""}, ahora=AHORA)
    assert r["ok"] and r["data"]["accion"] == "alta" and r["data"]["patientId"] == "pid-inventado-0003"
    arch = repo.leer("ARCHIVO_PACIENTES")[0]
    assert arch["CAMA_ORIGEN"] == "3" and arch["DIAS_TOTAL"] == 3 and arch["DIAS_VM_TOTAL"] == 2
    assert arch["DIAS_VA_TOTAL"] == 3 and arch["NOMBRE"] == "Paciente Ficticio Tres" and arch["RUT"] == "20111222-2"
    assert arch["MOTIVO_EGRESO"] == "Alta a domicilio" and arch["FIRMA_RESPONSABLE"] == "APF"
    assert arch["EXTUBACION_OK"] is False and arch["REINTUBACION"] is False and arch["ID_ARCHIVO"].startswith("ARCH_")
    foto = json.loads(arch["DESEGRESO_JSON"])
    assert foto["v"] == 1 and foto["ts"] == "2026-07-01 10:00:00" and foto["evos"] == []
    assert "NOMBRE" not in foto["cama"] and "RUT" not in foto["cama"] and foto["cama"]["ID_CAMA"] == "3"
    assert cama(3) == {"ID_CAMA": "3", "OCUPADA": False, "STATUS_CAMA": "Libre", "AISLAMIENTO": False,
                       "VIA_AEREA": "Natural", "SOPORTE": "Ambiente", "MODO": "Sin soporte", "KTM_SUSP": False,
                       "WEAN_CAND_PVE": False,
                       "AET_ACTIVA": False, "UPOT_ACTIVO": False}   # Diego 0b22283: _CAMA_RESTOS_EPISODIO
    assert repo.buscar("VENTILADORES", "ID_VM", "vm-inv-01")["EN_USO"] is False
    assert [h["TIPO"] for h in repo.leer("TIMELINE")] == ["egreso"]
    otra = camas.dar_alta_paciente({"idCama": "3"}, ahora=AHORA)
    assert otra == {"ok": False, "error": "La cama 3 ya está libre.", "codigo": "VALIDACION"}


@con_base
def test_alta_cuenta_evoluciones_y_las_archiva():
    sembrar()
    for tk, extra in (("2026-06-29-Dia", {"RESP_KTR_CANT": 2, "EVAL_T_MRC": 30}),
                      ("2026-06-30-Dia", {"RESP_KTR_CANT": 1, "EXT_OCURRIO": True, "EXT_TIPO": "protocolo",
                                          "DIAS_VM": 5})):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_3_" + tk, "ID_CAMA": "3", "PATIENT_ID": "pid-inventado-0003",
                                      "TURNO_KEY": tk, "FECHA": tk[:10], "VENT_SOPORTE": "VM", "VENT_VIA_AEREA": "TOT",
                                      **extra})
    assert camas.dar_alta_paciente({"idCama": "3"}, ahora=AHORA)["ok"]
    arch = repo.leer("ARCHIVO_PACIENTES")[0]
    assert (arch["KTR_TOTAL"], arch["TURNOS_VM"], arch["DIAS_VM_TOTAL"]) == (3, 2, 5)
    assert arch["EXTUBACION_OK"] is True and arch["MRC_SS_EGRESO"] == 30
    assert arch["MRC_INTERP"] == "DAUCI severa (<36)" and arch["DAUCI"] is True
    assert repo.leer("EVOLUCIONES") == [] and len(repo.leer("EVOLUCIONES_ARCHIVO")) == 2
    assert [e["id"] for e in json.loads(arch["DESEGRESO_JSON"])["evos"]] == ["CAMA_3_2026-06-29-Dia",
                                                                           "CAMA_3_2026-06-30-Dia"]


@con_base
def test_mover_a_cama_vacia_lleva_el_episodio():
    sembrar()
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_3_2026-06-30-Dia", "ID_CAMA": "3",
                                  "PATIENT_ID": "pid-inventado-0003", "TURNO_KEY": "2026-06-30-Dia"})
    r = camas.mover_a_cama_vacia("3", "8", {"firma": "APF", "email": ""}, ahora=AHORA)
    assert r == {"ok": True, "data": {"accion": "mover_cama_vacia", "origen": "3", "destino": "8",
                                      "patientId": "pid-inventado-0003"}}
    assert cama(8)["NOMBRE"] == "Paciente Ficticio Tres" and cama(8)["ID_CAMA"] == "8"
    assert cama(3)["OCUPADA"] is False and "NOMBRE" not in cama(3)
    evo = repo.leer("EVOLUCIONES")[0]
    assert evo["ID_CAMA"] == "8" and evo["ID_EVOLUCION"] == "CAMA_8_2026-06-30-Dia"
    hito = repo.leer("TIMELINE")[0]
    assert hito["TEXTO"] == "Traslado a Cama 8 (desde 3)" and hito["ID_CAMA"] == "8"
    assert camas.mover_a_cama_vacia("3", "9", ahora=AHORA)["error"] == "La cama origen está libre."
    assert camas.mover_a_cama_vacia("8", "5", ahora=AHORA)["error"] == "La cama destino no está libre."
    assert camas.mover_a_cama_vacia("8", "99", ahora=AHORA)["codigo"] == "NO_ENCONTRADO"


def test_historia_anonima():
    c = {"NOMBRE": "Paciente Ficticio Tres"}
    assert camas.historia_anonima("Ficticio Tres (RUT 20.111.222-2), ficticio evoluciona bien; Tres colabora", c) == \
        "Paciente (RUT ), Paciente evoluciona bien; Paciente colabora"
    assert camas.historia_anonima("a\r\n\r\n\r\n\r\nb  \nc, ,d 12345678-9", {}) == "a\n\nb\nc,d"
    assert camas.historia_anonima("Tresillo y Tres.", c) == "Tresillo y Paciente."


@con_base
def test_guardar_historia_entrega():
    sembrar()
    r = camas.guardar_historia_entrega({"idCama": "3", "firma": "apf", "texto": "Tres mejora"}, {}, ahora=AHORA)
    assert r == {"ok": True, "data": {"idCama": "3", "texto": "Paciente mejora", "firma": "APF",
                                      "fecha": "2026-07-01"}}
    assert cama(3)["HISTORIA_ENTREGA"] == "Paciente mejora"
    assert camas.guardar_historia_entrega({"idCama": "4", "texto": "x"}, ahora=AHORA)["error"] == \
        "La cama no tiene paciente."
    assert camas.guardar_historia_entrega({"idCama": "3", "texto": "x" * 20001}, ahora=AHORA)["codigo"] == "VALIDACION"


@con_base
def test_guardar_identificacion():
    sembrar()
    r = camas.guardar_identificacion({"idCama": "5", "nombre": "Paciente Ficticia Cinco", "rut": "19.333.444-K",
                                      "edad": 47, "sexo": "F", "diagnostico": "", "codHospital": "HOSP-INV-0005",
                                      "residente": "r1"}, {"firma": "KAPTUS"}, ahora=AHORA)
    assert r["ok"] and r["data"]["codHospital"] == "HOSP-INV-0005" and r["data"]["residente"] == "R1"
    assert cama(5)["RESIDENTE"] == "R1" and "DIAGNOSTICO" not in cama(5)
    malos = [({"nombre": ""}, "El nombre no puede quedar vacío."),
             ({"nombre": "A", "rut": "19.333.444-1"}, "El RUT no es válido (revisa el dígito verificador)."),
             ({"nombre": "A", "edad": 121}, "Revisa la edad."), ({"nombre": "A", "sexo": "X"}, "Sexo: M o F.")]
    for extra, msg in malos:
        assert camas.guardar_identificacion({"idCama": "5", **extra}, ahora=AHORA)["error"] == msg
    assert camas.guardar_identificacion({"idCama": "6", "nombre": "A"}, ahora=AHORA)["error"] == \
        "La cama no tiene paciente."


@con_base
def test_guardar_identificacion_talla():
    """Diego 7.33 (16-dic-2026): la talla se corrige con ✏️ y recalcula el peso ideal (Devine)."""
    sembrar()
    base = {"idCama": "5", "nombre": "Paciente Ficticia Cinco", "edad": 70, "diagnostico": "Neumonía"}
    r = camas.guardar_identificacion({**base, "sexo": "F", "talla": "160"}, ahora=AHORA)
    assert r["ok"] and (r["data"]["talla"], r["data"]["pesoIdeal"]) == (160, 52.4)
    assert (cama(5)["TALLA_CM"], cama(5)["PESO_IDEAL_KG"]) == (160, 52.4)
    # Talla vacía no la borra; cambiar el sexo recalcula el peso ideal.
    assert camas.guardar_identificacion({**base, "sexo": "M", "talla": ""}, ahora=AHORA)["ok"]
    assert (cama(5)["TALLA_CM"], cama(5)["PESO_IDEAL_KG"]) == (160, 56.9)
    assert camas.guardar_identificacion({**base, "talla": "172,5"}, ahora=AHORA)["data"]["talla"] == 172.5
    for mala in ("17", "231", "abc", "99"):
        assert camas.guardar_identificacion({**base, "talla": mala}, ahora=AHORA)["error"] == \
            "Revisa la talla (100 a 230 cm)."
    assert cama(5)["TALLA_CM"] == 172.5
    # Sin la clave `talla` (el celular no la manda) la talla no se toca.
    assert camas.guardar_identificacion({**base}, ahora=AHORA)["ok"] and cama(5)["TALLA_CM"] == 172.5



@con_base
def test_ingreso_con_fecha_y_hora_exactas_y_marca_del_celular():
    """Diego 0b22283 (7.20/7.26): fecha AAAA-MM-DD + hora válida = ese momento exacto (antes la hora iba a «hoy o
    ayer»); la marca de arrastre de FECHA_INGRESO solo la deja el enlace del celular; el ingreso barre los restos."""
    sembrar()
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "4", {"ULT_PIM": "-40", "AET_ACTIVA": True, "VA_PREV_DIAS": 3,
                                                      "CORRECCIONES_JSON": '[{"c":"FECHA_INGRESO","f":"KU1"}]'})
    base = {"nombre": "Paciente Ficticio Nuevo", "firmaKine": "APF", "viaAerea": "TOT", "soporte": "VM",
            "fechaIngreso": "2026-06-29", "horaIngreso": "08:00", "codHospital": "CP-INV-4"}
    assert camas.ingresar_paciente({**base, "idCama": "4", "origen": "CELULAR"}, ahora=AHORA)["ok"]
    c4 = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "4")
    assert (c4["TS_INGRESO"], c4["TS_INICIO_VA"], c4["TS_INICIO_SOPORTE"]) == ("2026-06-29 08:00",) * 3
    assert "ULT_PIM" not in c4 and c4["AET_ACTIVA"] is False and "VA_PREV_DIAS" not in c4
    assert "CORRECCIONES_JSON" not in c4          # `origen` del cliente no deja la marca: solo el enlace
    assert camas.ingresar_paciente({**base, "idCama": "6"}, ahora=AHORA, origen_celular=True)["ok"]
    marca = json.loads(repo.buscar("CAMAS_ESTADO", "ID_CAMA", "6")["CORRECCIONES_JSON"])
    assert marca == [{"c": "FECHA_INGRESO", "a": "", "n": "2026-06-29 08:00", "f": "CELULAR", "ts": "2026-07-01 10:00"}]
    # Mal escrita: antes «hoy o ayer» con la fecha cruda en FECHA_INGRESO; desde la revisión 2 del PR #72 (M2-a),
    # rechazo sin escribir.
    r = camas.ingresar_paciente({**base, "idCama": "7", "fechaIngreso": "2026-6-29"}, ahora=AHORA)
    assert r["ok"] is False and "AAAA-MM-DD" in r["error"]
    assert not config.es_verdadero(repo.buscar("CAMAS_ESTADO", "ID_CAMA", "7").get("OCUPADA"))
