"""Pruebas de rce.logica.kaptus_acciones (acciones sueltas del enlace de svc_kaptus.gs, sin desdeKaptus).

Casos de las grabaciones 12 (historias), 13 (equipos), 14 (ingreso/egreso), 15 (misCamas, guardarHistoria) y 17
(correcciones). Lo que el RCE responde se ve en la grabación después del filtro de svc_movil; aquí se prueba la
respuesta del RCE antes de ese filtro. Datos inventados."""
import json

import pytest
from datetime import datetime, timezone

from rce.logica import autoria, config, kaptus_acciones as ka, repo
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_camas import AHORA, cama, ids_fijos, sembrar  # noqa: F401 — ids_fijos es autouse

ANA = "ana.prueba@inventado.test"


def audit():
    """Sin lo que Django agrega a la línea (quién y de qué paciente: movil/pruebas/test_bitacora_autor.py)."""
    return [(a["ACCION"], a.get("RESUMEN", "").split(autoria.CORTE)[0]) for a in repo.leer("AUDIT_LOG")]


@con_base
def test_firma_de():
    sembrar()
    f = ka.firmas_por_correo()
    assert ka.firma_de({"autor": " Ana.Prueba@inventado.test "}, f) == "APF"
    assert ka.firma_de({"autor": "bruno.ensayo@inventado.test", "firma": "bes"}, f) == "BES"
    assert ka.firma_de({"autor": "dario.sinrce@inventado.test", "firma": "DSF"}, f) == "KAPTUS"
    assert ka.firma_de(None, f) == "KAPTUS"


def _sembrar_historias(config_extra=None):
    sembrar(config_extra)
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"HISTORIA_ENTREGA": "Paciente Ficticio Tres, RUT 20.111.222 - 2, "
                                                    "ingresa por neumonía.\r\n\r\n\r\nFicticio responde bien."})
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "7", {"OCUPADA": True, "PATIENT_ID": "pid-inventado-0007",
                                                    "NOMBRE": "Paciente Ficticio Siete", "RUT": "17.000.222-9",
                                                    "EDAD": "80", "SEXO": "M", "FECHA_INGRESO": "2026-06-25",
                                                    "TS_INGRESO": "2026-06-25 11:00"})
    for tk, pend, plan in (("2026-06-30-Noche", '["Pendiente viejo"]', "Plan viejo"),
                           ("2026-07-01-Dia", '["Gases a las 12","Avisar a Paciente Ficticio Tres","p3","p4","p5",'
                                              '"p6","p7","p8","p9"]', "Destete progresivo de Tres")):
        repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "evo-" + tk, "ID_CAMA": "3", "PATIENT_ID": "pid-inventado-0003",
                                      "TURNO_KEY": tk, "PLAN_PENDIENTES": pend, "PLAN_PLANES": plan})


@con_base
def test_historias_sin_fila_en_config_no_manda_nombres_ni_rut():
    """Diferencia deliberada (diseño 6.3): sin la fila KAPTUS_NOMBRES_CELULAR / KAPTUS_RUT_CELULAR, apagado."""
    _sembrar_historias({"SYNAPSE_URL": "https://synapse.inventado.test/visor?rut="})
    r = ka.historias_entrega({"camas": [3, 7, 5, 4]}, ahora=AHORA)
    assert r["pacientes"] == [] and "enlaces" not in r
    h3 = r["historias"][0]
    assert h3 == {"cama": 3, "texto": "Paciente, RUT , ingresa por neumonía.\n\nPaciente responde bien.",
                  "firma": "APF", "fecha": "2026-06-30",
                  "pendientes": ["Gases a las 12", "Avisar a Paciente", "p3", "p4", "p5", "p6", "p7", "p8"],
                  "plan": "Destete progresivo de Paciente", "turnoPlan": "2026-07-01-Dia"}
    assert [h["cama"] for h in r["historias"]] == [3]
    assert [c["cama"] for c in r["censo"]] == [3, 7, 5, 4] and r["censo"][3] == {"cama": 4, "ocupada": False}
    assert r["censo"][0] == {"cama": 3, "ocupada": True, "pid": "pid-inventado-0003", "ingreso": "2026-06-28 15:00",
                             "va": "TOT", "calibre": "7.5", "cm": "22", "vaDesde": "2026-06-28 15:00", "tqtTipo": "",
                             "vaPrevDias": 0, "tsDatosVa": "", "metas": None, "tsMetas": "", "sexo": "M", "talla": 170,
                             "edad": 64, "filtros": {"hme": "", "tc": "", "hepa": ""}, "residente": ""}
    assert audit() == [("KAPTUS_HISTORIAS", "1 historias leídas (4 camas pedidas)")]


@con_base
def test_sin_celular_sigue_pulse():
    """Una lectura que no viene del celular (nadie en `autoria.subiendo`) queda como «pulse», como Diego."""
    _sembrar_historias()
    ka.historias_entrega({"camas": [3]}, ahora=AHORA)
    ka.inventario_equipos({}, ahora=AHORA)
    assert [(a["USUARIO_EMAIL"], a["FIRMA"], a["ENTIDAD"]) for a in repo.leer("AUDIT_LOG")] == [
        ("pulse", "KAPTUS", "PULSE")] * 2


@con_base
@pytest.mark.parametrize("sube, email", [(autoria.Sube(ANA, True), ANA),
                                         (autoria.Sube(ANA, False), autoria.DECLARADO + ANA),
                                         (autoria.NADIE, "pulse")])
def test_la_lectura_lleva_a_quien_sube(sube, email):
    _sembrar_historias()
    with autoria.subiendo(sube):
        ka.historias_entrega({"camas": [3]}, ahora=AHORA)
        ka.inventario_equipos({}, ahora=AHORA)
    assert [(a["USUARIO_EMAIL"], a["FIRMA"], a["ENTIDAD"]) for a in repo.leer("AUDIT_LOG")] == [
        (email, "KAPTUS", "PULSE")] * 2


@con_base
def test_historias_con_nombres_y_rut_encendidos():
    _sembrar_historias({"KAPTUS_NOMBRES_CELULAR": "TRUE", "KAPTUS_RUT_CELULAR": "TRUE",
                        "SYNAPSE_URL": "https://synapse.inventado.test/visor?rut="})
    r = ka.historias_entrega({"camas": [7, 3, 5, "x", -1, 3]}, ahora=AHORA)
    assert [p["cama"] for p in r["pacientes"]] == [3, 5, 7]
    assert r["pacientes"][0] == {"cama": 3, "nombre": "Paciente Ficticio Tres", "edad": 64,
                                 "diagnostico": "Neumonía (inventado)", "ingreso": "2026-06-28 15:00", "dias": 3,
                                 "rut": "20111222-2"}
    assert r["enlaces"] == {"synapse": "https://synapse.inventado.test/visor?rut=", "lis": ""}
    assert [c["cama"] for c in r["censo"]] == [7, 3, 5, 3]
    repo.actualizar("CONFIG", "CLAVE", "KAPTUS_NOMBRES_CELULAR", {"VALOR": "false"})
    r = ka.historias_entrega({"camas": [3]}, ahora=AHORA)
    assert r["pacientes"] == [{"cama": 3, "nombre": "", "edad": None, "rut": "20111222-2"}]


@con_base
def test_historias_rut_sin_enlaces_no_viaja():
    _sembrar_historias({"KAPTUS_NOMBRES_CELULAR": "TRUE", "KAPTUS_RUT_CELULAR": "TRUE"})
    r = ka.historias_entrega({"camas": [3]}, ahora=AHORA)
    assert "rut" not in r["pacientes"][0] and "enlaces" not in r
    assert ka.historias_entrega({"camas": "3"}, ahora=AHORA)["historias"] == []


@con_base
def test_inventario_ordena_y_omite_de_baja():
    sembrar()
    r = ka.inventario_equipos({}, ahora=AHORA)
    assert [e["nombre"] for e in r["equipos"]] == ["Airvo 2 1", "PB 840 1", "PB 840 2", "V60 1"]
    assert r["equipos"][1] == {"nombre": "PB 840 1", "categoria": "VM", "ubicacion": "CAMA", "cama": 3, "enUso": True,
                               "estado": "Operativo", "detalle": "", "serie": "SER-INV-001", "marca": "MarcaDemo",
                               "modelo": "840"}
    assert audit() == [("KAPTUS_INVENTARIO", "4 equipos leídos")]


@con_base
def test_ubicar_equipos():
    sembrar()
    r = ka.ubicar_equipos({"autor": ANA, "firma": "APF", "movimientos": [
        {"equipo": "PB 840 2", "tipo": "CAMA", "detalle": "7", "enUso": True},
        {"equipo": "V60 1", "tipo": "PRESTAMO", "detalle": "", "enUso": False},
        {"equipo": "Airvo 2 1", "tipo": "CAMA", "detalle": "5", "enUso": False},
        {"equipo": "No Existe 1", "tipo": "CAMA", "detalle": "1"}, {"equipo": "PB 840 1", "tipo": "LUNA"},
        {"equipo": "PB 840 1", "tipo": "CAMA", "detalle": "x"}]}, ahora=AHORA)
    assert r == {"ok": True, "movidos": 3, "avisos": ["«No Existe 1» no está en el inventario del RCE",
                                                      "destino inválido para PB 840 1", "falta la cama para PB 840 1"]}
    assert repo.buscar("VENTILADORES", "ID_VM", "vm-inv-03")["UBIC_DETALLE"] == "Otra unidad"
    assert repo.buscar("VENTILADORES", "ID_VM", "vm-inv-04")["EN_USO"] is False
    assert {m["FIRMA"] for m in repo.leer("MOVIMIENTOS_VM")} == {"APF"}
    assert ka.ubicar_equipos({"movimientos": []}, ahora=AHORA) == {"ok": True, "movidos": 0, "avisos": []}
    r = ka.ubicar_equipos({"movimientos": [{"equipo": "PB 840 2", "tipo": "CAMA", "detalle": "3"}]}, ahora=AHORA)
    assert r["ok"] is False and r["error"] == "NO_SE_PUDO_MOVER" and "dos ventiladores" in r["avisos"][0]


@con_base
def test_alta_y_ficha_de_equipo():
    sembrar()
    assert ka.alta_equipo({"autor": ANA, "nombre": "Servo U 3", "categoria": "vm"}, ahora=AHORA) == \
        {"ok": True, "estado": "creado", "equipo": "Servo U 3", "ubicacion": "BODEGA"}
    assert ka.alta_equipo({"nombre": "PB 1", "categoria": "VM"}, ahora=AHORA) == \
        {"ok": True, "estado": "ya_existe", "equipo": "PB 840 1", "ubicacion": "CAMA"}
    assert ka.alta_equipo({"nombre": "<script>", "categoria": "VM"}, ahora=AHORA)["error"] == "NOMBRE_INVALIDO"
    assert ka.alta_equipo({"nombre": "Equipo 9", "categoria": "XX"}, ahora=AHORA)["error"] == "CATEGORIA_INVALIDA"
    assert ka.ficha_equipo({"autor": ANA, "equipo": "PB 840 2", "serie": " SER-INV-002 ", "confirmar": False},
                           ahora=AHORA) == {"ok": True, "equipo": "PB 840 2", "serie": "SER-INV-002", "confirmado": False}
    assert ka.ficha_equipo({"equipo": "PB 1", "serie": 5, "confirmar": True}, ahora=AHORA) == \
        {"ok": True, "equipo": "PB 840 1", "serie": "SER-INV-001", "confirmado": True}
    conf = repo.leer("MOVIMIENTOS_VM")[-1]
    assert (conf["DESDE"], conf["HACIA"], conf["MOTIVO"], conf["FIRMA"]) == ("Cama 3", "Cama 3", "Confirmado en Kaptus",
                                                                            "KAPTUS")
    assert ka.ficha_equipo({"equipo": "PB 840 1", "serie": "mala;serie"}, ahora=AHORA)["error"] == "SERIE_INVALIDA"
    assert ka.ficha_equipo({"equipo": "Nada 1"}, ahora=AHORA)["error"] == "EQUIPO_NO_EXISTE"
    assert [a for a, _ in audit()] == ["KAPTUS_ALTA_EQUIPO", "KAPTUS_FICHA_EQUIPO", "KAPTUS_FICHA_EQUIPO"]


@con_base
def test_ingreso_libre_completar_y_otro_paciente():
    sembrar({"KAPTUS_NOMBRES_CELULAR": "TRUE", "KAPTUS_RUT_CELULAR": "TRUE"})
    r = ka.ingreso({"autor": ANA, "cama": 4, "ts": "2026-07-01 09:30", "via": "TOT", "soporte": "VM", "modo": "VC-AC",
                    "sexo": "F", "talla": 165, "edad": 58, "calibre": "7.5", "fijacionCm": "21",
                    "nombre": "Paciente Ficticia Cuatro", "rut": "21.555.666-2", "diagnostico": "Shock séptico (inventado)",
                    "codHospital": "HOSP-INV-0004", "residente": "R2", "pid": ""}, ahora=AHORA)
    assert r["ok"] and r["estado"] == "ingresado" and r["pid"] == cama(4)["PATIENT_ID"]
    assert r["paciente"] == {"nombre": "Paciente Ficticia Cuatro", "edad": 58, "rut": "21555666-2"}
    r6 = ka.ingreso({"cama": 6, "ts": "2026-07-0110:00", "edad": "", "residente": "X1",
                    "codHospital": "CP-INV-6"}, ahora=AHORA)
    assert r6["paciente"] == {"nombre": "Sin nombre · cama 6", "edad": None, "rut": ""}
    assert cama(6)["FIRMA_KINE"] == "KAPTUS" and cama(6)["TS_INGRESO"] == "2026-07-01 10:00"
    r = ka.ingreso({"cama": 6, "pid": r6["pid"], "nombre": "Paciente Ficticio Seis", "rut": "15.999.888-6",
                    "edad": 70, "sexo": "M"}, ahora=AHORA)
    assert r == {"ok": True, "estado": "completado", "pid": r6["pid"], "avisos": [],
                 "paciente": {"nombre": "Paciente Ficticio Seis", "edad": 70, "rut": "15999888-6"}}
    r = ka.ingreso({"cama": 6, "pid": r6["pid"], "nombre": "Paciente Ficticio Seis", "edad": 70}, ahora=AHORA)
    assert r["estado"] == "sin_cambios"
    r = ka.ingreso({"cama": 3, "rut": "20.111.222-2", "nombre": "Otro Nombre Distinto"}, ahora=AHORA)
    assert r["estado"] == "sin_cambios" and r["pid"] == "pid-inventado-0003" and len(r["avisos"]) == 1
    assert r["paciente"] == {"nombre": "Paciente Ficticio Tres", "edad": 64, "rut": "20111222-2"}
    otro = {"ok": False, "error": "OTRO_PACIENTE_EN_CAMA", "ingreso": "2026-06-28 15:00"}
    assert ka.ingreso({"cama": 3, "rut": "15.999.888-6"}, ahora=AHORA) == otro
    assert ka.ingreso({"cama": 3, "pid": "pid-de-otro-0001"}, ahora=AHORA) == otro
    assert ka.ingreso({"cama": 3, "ts": "2026-07-01 09:00"}, ahora=AHORA) == otro      # > 36 h
    r = ka.ingreso({"cama": 5, "ts": "2026-07-01 09:00", "codHospital": "HOSP-INV-0005", "residente": "r1",
                    "pidVisto": "pid-inventado-0005"}, ahora=AHORA)
    assert r["estado"] == "completado" and r["paciente"]["rut"] == "19333444-K" and cama(5)["RESIDENTE"] == "R1"
    assert ka.ingreso({"cama": 4, "rut": "21.555.666-3"}, ahora=AHORA)["error"] == "RUT_INVALIDO"
    assert ka.ingreso({"cama": 15}, ahora=AHORA)["error"] == "CAMA_INVALIDA"
    assert ka.ingreso({}, ahora=AHORA)["error"] == "CAMA_INVALIDA"
    assert [a for a, _ in audit()] == ["KAPTUS_INGRESO", "KAPTUS_INGRESO", "KAPTUS_IDENTIFICACION",
                                       "KAPTUS_IDENTIFICACION"]
    assert audit()[1][1] == "cama 6 ingresada desde el celular (sin nombre)"


@con_base
def test_egreso():
    sembrar()
    assert ka.egreso({"autor": ANA, "cama": 3, "pid": "pid-inventado-0005", "destino": "Domicilio"}, ahora=AHORA) == \
        {"ok": False, "error": "EN_OTRA_CAMA", "cama": 5}
    assert ka.egreso({"cama": 3, "pid": ""}, ahora=AHORA) == {"ok": False, "error": "SIN_VINCULO"}
    assert ka.egreso({"cama": 20, "pid": "pid-inventado-0003"}, ahora=AHORA) == {"ok": False, "error": "CAMA_INVALIDA"}
    r = ka.egreso({"autor": ANA, "cama": 3, "pid": "pid-inventado-0003",
                   "destino": "Fallecimiento (anatomía patológica)"}, ahora=AHORA)
    assert r == {"ok": True, "estado": "egresado"}
    arch = repo.leer("ARCHIVO_PACIENTES")[0]
    assert (arch["MOTIVO_EGRESO"], arch["DESTINO_EGRESO"], arch["FIRMA_RESPONSABLE"], arch["OBSERVACIONES"]) == \
        ("Fallecimiento", "Anatomía patológica", "APF", "Alta registrada desde Kaptus")
    assert ka.egreso({"cama": 3, "pid": "pid-inventado-0003"}, ahora=AHORA) == {"ok": True, "estado": "ya_estaba"}
    assert audit() == [("KAPTUS_EGRESO", "cama 3 egresada desde el celular · Anatomía patológica")]


@con_base
def test_mis_camas():
    sembrar()
    assert ka.mis_camas({"autor": ANA, "firma": "APF", "camas": [3, "5", 3, 0, 99, "x"]}, ahora=AHORA) == \
        {"ok": True, "firma": "APF", "turno": "2026-07-01-Dia", "camas": [3, 5]}
    assert ka.mis_camas({"autor": "bruno.ensayo@inventado.test", "firma": "BES", "camas": [5, 7]}, ahora=AHORA)["ok"]
    assert ka.mis_camas({"autor": ANA, "camas": [9]}, ahora=AHORA)["ok"]
    assert json.loads(config.propiedad("ASIG_TURNO_2026-07-01-Dia")) == \
        {"team": ["APF", "BES"], "assign": {"5": "BES", "7": "BES", "9": "APF"}}
    assert ka.mis_camas({"autor": "dario.sinrce@inventado.test", "firma": "DSF"}, ahora=AHORA) == \
        {"ok": False, "error": "FIRMA_DESCONOCIDA"}
    config.fijar_propiedad("ASIG_TURNO_2026-07-01-Dia", '{"team":["A","B","C","D","E","F"],"assign":{}}', AHORA)
    assert ka.mis_camas({"autor": ANA}, ahora=AHORA) == {"ok": False, "error": "TURNO_LLENO"}
    madrugada = datetime(2026, 7, 2, 8, 0, tzinfo=timezone.utc)   # 04:00 en Santiago
    assert ka.mis_camas({"autor": "zoe.quinta@inventado.test"}, ahora=madrugada)["turno"] == "2026-07-01-Noche"
    assert audit()[1] == ("KAPTUS_MIS_CAMAS", "BES · 2026-07-01-Dia · camas 5,7 · 1 cambiaron de firma")


OTRO_5 = "OTRO_PACIENTE_EN_CAMA"


@con_base
def test_ingreso_en_cama_ocupada_exige_el_paciente_a_la_vista():
    """fix/celular-manda-pid: sin pid ni RUT que calce, la cama ocupada solo se completa si el celular dice qué
    paciente tenía a la vista (pidVisto). Antes bastaba una hora de ingreso a menos de 36 h (regla de Diego), y sin nada
    que escribir respondía sin_cambios con el pid de la cama, que el celular adoptaba."""
    sembrar({"KAPTUS_NOMBRES_CELULAR": "TRUE", "KAPTUS_RUT_CELULAR": "TRUE"})
    antes = cama(5)
    cerca = {"cama": 5, "ts": "2026-07-01 09:00", "codHospital": "HOSP-INV-0005"}
    for extra in ({}, {"pidVisto": ""}, {"pidVisto": None}, {"pidVisto": "libre"}, {"pidVisto": "pid-de-otro-0001"}):
        r = ka.ingreso({**cerca, **extra}, ahora=AHORA)
        assert r["error"] == OTRO_5 and "pid" not in r and "paciente" not in r, (extra, r)
        r = ka.ingreso({"cama": 5, "ts": "2026-07-01 09:00", **extra}, ahora=AHORA)   # nada que escribir
        assert r["error"] == OTRO_5, (extra, r)
    assert cama(5) == antes and audit() == []
    # El pidVisto no salta la regla de las 36 h: se suma a ella.
    assert ka.ingreso({"cama": 3, "ts": "2026-07-01 09:00", "pidVisto": "pid-inventado-0003"}, ahora=AHORA)["error"] == OTRO_5
    r = ka.ingreso({**cerca, "pidVisto": "pid-inventado-0005"}, ahora=AHORA)
    assert r["estado"] == "completado" and cama(5)["COD_HOSPITAL"] == "HOSP-INV-0005"


@con_base
def test_reintento_del_ingreso_tras_un_corte_de_senal():
    """Regla nueva (RUT obligatorio, 13-dic-2026; antes bastaba la misma hora al minuto con `pidVisto` «libre»): el RCE
    ingresó al paciente y la respuesta se perdió; el celular no conoce el pid y todavía cree la cama libre. Su
    reintento se reconoce por su RUT o, en NN, por su código de paciente (no por la hora), y se completa. Sin ellos, o con
    otro código, es otro paciente."""
    sembrar()
    libre = {"cama": 4, "ts": "2026-07-01 09:30", "via": "TOT", "soporte": "VM", "pidVisto": "libre",
             "codHospital": "CP-INV-0004"}
    r1 = ka.ingreso(libre, ahora=AHORA)
    assert r1["estado"] == "ingresado"
    r2 = ka.ingreso(libre, ahora=AHORA)
    assert r2["estado"] == "sin_cambios" and r2["pid"] == r1["pid"]
    r3 = ka.ingreso({**libre, "nombre": "Paciente Ficticia Cuatro", "rut": "21.555.666-2"}, ahora=AHORA)
    assert r3["estado"] == "completado" and r3["pid"] == r1["pid"] and cama(4)["NOMBRE"] == "Paciente Ficticia Cuatro"
    sin_codigo = {k: v for k, v in libre.items() if k != "codHospital"}
    assert ka.ingreso(sin_codigo, ahora=AHORA)["error"] == OTRO_5          # la misma hora ya no basta
    assert ka.ingreso({**libre, "codHospital": "CP-INV-0009"}, ahora=AHORA)["error"] == OTRO_5


@con_base
def test_el_rut_no_salva_a_un_paciente_a_la_vista_que_es_otro():
    """Revisión del PR #112: el formulario precargaba el RUT de la cama, así que un RUT que calza no prueba nada si el
    pid (o pidVisto) que viene es de otro. Con la cama vista libre el RUT lo tecleó el kine: ahí sí vale."""
    sembrar()
    antes = cama(3)
    base = {"cama": 3, "rut": "20.111.222-2", "codHospital": "HOSP-INV-0003"}
    for extra in ({"pid": "pid-de-otro-0001"}, {"pidVisto": "pid-de-otro-0001"},
                  {"pid": "pid-inventado-0003", "pidVisto": "pid-de-otro-0001"},
                  {"pid": "pid-de-otro-0001", "pidVisto": "pid-inventado-0003"}):
        assert ka.ingreso({**base, **extra}, ahora=AHORA)["error"] == OTRO_5, extra
    assert cama(3) == antes and audit() == []
    r = ka.ingreso({**base, "ts": "2026-07-01 09:50", "pidVisto": "libre"}, ahora=AHORA)
    assert r["estado"] == "completado" and r["pid"] == "pid-inventado-0003"


@con_base
def test_primer_ingreso_en_cama_libre_exige_rut_o_codigo():
    """Regla nueva (RUT obligatorio, 13-dic-2026; antes «no exige nada»): el primer ingreso en una cama libre, con o sin
    `pidVisto`, exige un RUT válido o, en NN, un código de paciente o ficha con números; sin ellos,
    FALTA_IDENTIFICACION y la cama sigue libre."""
    sembrar()
    for n, extra in ((4, {}), (6, {"pidVisto": "libre"})):
        antes = cama(n)
        assert ka.ingreso({"cama": n, "ts": "2026-07-01 09:30", **extra}, ahora=AHORA) == \
            {"ok": False, "error": "FALTA_IDENTIFICACION"}
        assert cama(n) == antes
    for n, extra in ((4, {"codHospital": "CP-INV-4"}), (6, {"pidVisto": "libre", "rut": "21.555.666-2"})):
        assert ka.ingreso({"cama": n, "ts": "2026-07-01 09:30", **extra}, ahora=AHORA)["estado"] == "ingresado"


@con_base
def test_si_la_cama_cambia_entre_la_comparacion_y_el_guardado_no_escribe(monkeypatch):
    sembrar()
    real = ka.camas.guardar_identificacion

    def cambia_y_guarda(datos, ctx, **k):
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "5", {"PATIENT_ID": "pid-inventado-9999"})
        return real(datos, ctx, **k)

    monkeypatch.setattr(ka.camas, "guardar_identificacion", cambia_y_guarda)
    r = ka.ingreso({"cama": 5, "pid": "pid-inventado-0005", "codHospital": "HOSP-INV-0005"}, ahora=AHORA)
    assert r["error"] == OTRO_5 and cama(5).get("COD_HOSPITAL", "") in ("", None)


@con_base
def test_guardar_historia():
    sembrar()
    p3 = {"pid": "pid-inventado-0003"}
    r = ka.guardar_historia({"autor": ANA, "cama": 3, "texto": " Ficticio Tres evoluciona bien ", **p3}, ahora=AHORA)
    assert r == {"ok": True, "cama": 3, "texto": "Paciente evoluciona bien", "firma": "APF", "fecha": "2026-07-01"}
    assert ka.guardar_historia({"cama": 3, "texto": "  "}, ahora=AHORA) == {"ok": False, "error": "HISTORIA_VACIA"}
    assert ka.guardar_historia({"cama": 3, "texto": "x" * 20001}, ahora=AHORA)["error"] == "HISTORIA_LARGA"
    assert ka.guardar_historia({"cama": 4, "texto": "x", **p3}, ahora=AHORA) == {"ok": False, "error": "CAMA_VACIA"}
    for sin in ({}, {"pid": ""}, {"pid": None}, {"pid": "  "}):   # fix/celular-manda-pid: sin paciente no se guarda
        assert ka.guardar_historia({"cama": 3, "texto": "x", **sin}, ahora=AHORA) == {"ok": False, "error": "SIN_VINCULO"}
    assert ka.guardar_historia({"cama": 3, "texto": "x", "pid": "pid-inventado-0005"}, ahora=AHORA) == \
        {"ok": False, "error": "OTRO_PACIENTE_EN_CAMA"}
    assert ka.guardar_historia({"cama": 0, "texto": "x"}, ahora=AHORA) == {"ok": False, "error": "CAMA_INVALIDA"}
    assert ka.guardar_historia({"autor": "carla.demo@inventado.test", "cama": 3, "texto": "Nota", **p3},
                               ahora=AHORA)["firma"] == "KAPTUS"
    assert audit()[0] == ("KAPTUS_HISTORIA", "cama 3 · APF · 24 letras")


@con_base
def test_correcciones_eventos():
    sembrar()
    for i, (rec, datos) in enumerate((
            ("2026-07-01 10:05:00", {"corrige": "ev-2", "en": "2026-07-01 09:40", "motivo": "hora", "origen": "RCE"}),
            ("2026-07-01 10:00:00", {"corrige": "ev-1", "en": "2026-07-01 09:30", "anula": True, "origen": "RCE"}),
            ("2026-07-01 10:06:00", {"corrige": "ev-3", "origen": "KAPTUS"}))):
        repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": f"corr-{i}", "CODIGO": "CORRECCION", "FIRMA": "APF",
                                         "ESTADO": "anulado", "DATOS_JSON": json.dumps(datos), "RECIBIDO_EN": rec})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "roto", "CODIGO": "CORRECCION", "DATOS_JSON": "{roto"})
    r = ka.correcciones_eventos({"desde": ""}, ahora=AHORA)
    sin_edicion = {"objeto": "evento", "restaura": False, "valores": "", "antes": ""}  # campos del modo edición (0b22283)
    assert r["correcciones"] == [
        {"id": "corr-1", "corrige": "ev-1", "en": "2026-07-01 09:30", "anula": True, "motivo": "", "firma": "APF",
         "recibido": "2026-07-01 10:00:00", **sin_edicion},
        {"id": "corr-0", "corrige": "ev-2", "en": "2026-07-01 09:40", "anula": False, "motivo": "hora", "firma": "APF",
         "recibido": "2026-07-01 10:05:00", **sin_edicion}]
    assert [c["id"] for c in ka.correcciones_eventos({"desde": "2026-07-01 10:05:00"}, ahora=AHORA)["correcciones"]] \
        == ["corr-0"]


@con_base
def test_correcciones_eventos_del_modo_edicion():
    """svc_kaptus.gs l. 613-615 (0b22283): objeto (por defecto «evento»), restaura (solo true estricto), valores y antes
    como texto."""
    sembrar()
    datos = {"corrige": "ctl-1", "objeto": "control", "restaura": "true", "valores": '{"KAP_FC":88}',
             "antes": '{"KAP_FC":180}', "en": "2026-07-01 09:10", "origen": "RCE"}
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "corr-v", "CODIGO": "CORRECCION", "FIRMA": "ZZQ", "ESTADO": "anulado",
                                     "DATOS_JSON": json.dumps(datos), "RECIBIDO_EN": "2026-07-01 10:00:00"})
    repo.insertar("KAPTUS_EVENTOS", {"ID_EVENTO": "corr-r", "CODIGO": "CORRECCION", "FIRMA": "ZZQ", "ESTADO": "anulado",
                                     "DATOS_JSON": json.dumps({"corrige": "ev-1", "restaura": True, "origen": "RCE"}),
                                     "RECIBIDO_EN": "2026-07-01 10:01:00"})
    c = ka.correcciones_eventos({"desde": ""}, ahora=AHORA)["correcciones"]
    assert [(x["objeto"], x["restaura"], x["valores"], x["antes"]) for x in c] == [
        ("control", False, '{"KAP_FC":88}', '{"KAP_FC":180}'), ("evento", True, "", "")]


def test_una_sola_copia_de_firma_y_clave_de_equipo():
    """La firma (`_kaptusFirmaDe`, `_kaptusFirmasPorCorreo`) vive en kaptus_lote y la clave de equipo (`_eqClave`) en
    equipos: los demás módulos las importan, no las copian."""
    from rce.logica import equipos, kaptus_lote as kl
    assert ka.firma_de is kl.firma_de and ka.firmas_por_correo is kl.firmas_por_correo
    assert kl.eq_clave is equipos.eq_clave
    assert equipos.eq_clave("PB 840 " + "9" * 22) == "pb1e+22"  # el número como lo escribe JS


@con_base
def test_firmas_sin_kinesiologos_no_lanza(monkeypatch):
    def falla(hoja):
        raise LookupError(hoja)
    monkeypatch.setattr(repo, "leer", falla)
    assert ka.firmas_por_correo() == {}


@con_base
@pytest.mark.parametrize("nombres, rut", [(None, None), ("FALSE", "FALSE"), ("TRUE", "FALSE"), ("FALSE", "TRUE")])
def test_ingreso_respeta_los_interruptores_de_nombre_y_rut(nombres, rut):
    """Revisión G1 (decisión tomada sin preguntar): la respuesta de ingreso, en sus tres ramas, entrega nombre y edad
    solo con KAPTUS_NOMBRES_CELULAR encendido y RUT solo con KAPTUS_RUT_CELULAR encendido; sin la fila, apagado."""
    sembrar({k: v for k, v in (("KAPTUS_NOMBRES_CELULAR", nombres), ("KAPTUS_RUT_CELULAR", rut)) if v})
    con_n, con_r = nombres == "TRUE", rut == "TRUE"

    def esperado(nombre, edad, rut_):
        return {"nombre": nombre if con_n else "", "edad": edad if con_n else None, "rut": rut_ if con_r else ""}

    r = ka.ingreso({"cama": 3, "pidVisto": "pid-inventado-0003"}, ahora=AHORA)  # sin_cambios: lo que ya tiene la base
    assert r["estado"] == "sin_cambios" and r["paciente"] == esperado("Paciente Ficticio Tres", 64, "20111222-2")
    r = ka.ingreso({"cama": 4, "nombre": "Paciente Ficticia Cuatro", "rut": "21.555.666-2", "edad": 58}, ahora=AHORA)
    assert r["estado"] == "ingresado" and r["paciente"] == esperado("Paciente Ficticia Cuatro", 58, "21555666-2")
    r = ka.ingreso({"cama": 5, "pid": "pid-inventado-0005", "codHospital": "HOSP-INV-0005"}, ahora=AHORA)
    assert r["estado"] == "completado" and r["paciente"] == esperado("Paciente Ficticia Cinco", 47, "19333444-K")
    # El nombre provisorio no es identidad: sale siempre.
    assert ka.ingreso({"cama": 6, "codHospital": "CP-INV-6"}, ahora=AHORA)["paciente"]["nombre"] == "Sin nombre · cama 6"


@con_base
@pytest.mark.parametrize("ts", ["1900-01-01 08:00", "2026-04-01 08:00", "2099-01-01 08:00", "2026-07-02 08:00",
                                "2026-07-01 11:00", "2026-99-99 08:00", "2026-02-30 08:00"])
def test_ingreso_del_celular_con_ts_fuera_de_rango_no_ingresa(ts):
    """Revisión del PR #72 (M2): RE_TS solo mira la forma; una hora inexistente, futura (más de 10 min) o de más de
    INGRESO_DIAS_ATRAS días atrás no ingresa ni deja la marca CELULAR (Diego la toma tal cual)."""
    sembrar()
    r = ka.ingreso({"cama": 4, "ts": ts, "via": "TOT", "soporte": "VM", "codHospital": "CP-INV-4"}, ahora=AHORA)
    assert r["ok"] is False and r["error"] == "NO_SE_INGRESO" and "No se ingresó" in r["detalle"], r
    c4 = cama(4)
    assert not config.es_verdadero(c4.get("OCUPADA")) and c4.get("TS_INGRESO", "") == ""
    assert "CORRECCIONES_JSON" not in c4
    assert audit() == []


@con_base
def test_ingreso_del_celular_en_rango_sigue_mandando():
    sembrar()
    for n, ts in ((4, "2026-05-03 08:00"), (6, "2026-07-01 10:05")):
        assert ka.ingreso({"cama": n, "ts": ts, "via": "TOT", "soporte": "VM",
                           "codHospital": f"CP-INV-{n}"}, ahora=AHORA)["ok"]
        assert cama(n)["TS_INGRESO"] == cama(n)["TS_INICIO_SOPORTE"] == ts
