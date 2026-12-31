"""tensSincronizar con las diferencias deliberadas 1, 2, 4 y 5.

Los 14 casos del bloque «sincronizar» de src/tens/servicio/logica.test.ts con el mismo nombre (cambia solo el de
paciente desconocido: diferencia 1), más el foco de revisión (1, 4 y 5) y lo propio del servidor.
"""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.conf import settings as ajustes
from django.db import OperationalError, connection

from tens.formato import iso
from tens.models import Ajuste, Auditoria, Paciente, Registro
from tens.pruebas.fabrica import AHORA, ZONA
from tens.servicio import censo, config, coordinacion
from tens.servicio import sincronizar as servicio

PIN = "1234"
T = AHORA


def hace(minutos, desde=AHORA):
    return desde - timedelta(minutes=minutos)


def despues(minutos, desde=AHORA):
    return desde + timedelta(minutes=minutos)


def local(d, h, minuto=0):
    return datetime(2026, 12, d, h, minuto, tzinfo=ZoneInfo(ZONA))


def filas_censo(pids):
    """filasCenso() de logica.test.ts: con datos que el servicio debe descartar (nombre, RUT, edad, diagnóstico)."""
    return [{
        "pid": pid, "cama": i + 1, "ingreso": iso(local(5, 9)), "sexo": "M" if i % 2 else "F", "edad": 63 + i,
        "nombre": "Paciente Ficticio " + str(i), "rut": "11.111.11" + str(i) + "-1", "diagnostico": "Diagnóstico ficticio",
    } for i, pid in enumerate(pids)]


def preparar(ahora=AHORA):
    assert censo.refrescar(ahora, filas_censo(["pid-01", "pid-02", "pid-03"]))["ok"] is True


@pytest.fixture
def entrar(dotacion, persona_activa, pedir):
    """entrar(correo, ahora=AHORA) -> token de sesión (activa a la persona y entra con su PIN)."""

    def hacer(correo, ahora=AHORA):
        persona_activa(correo, ahora=ahora)
        r = pedir({"accion": "entrar", "correo": correo, "pin": PIN}, ahora)
        assert r["ok"] is True, r
        return r["sesion"]

    return hacer


def llaves(v, acc=None):
    acc = set() if acc is None else acc
    if isinstance(v, list):
        for x in v:
            llaves(x, acc)
    elif isinstance(v, dict):
        for k, x in v.items():
            acc.add(k)
            llaves(x, acc)
    return acc


def filas():
    return list(Registro.objects.order_by("cursor_en", "id"))


# ---------------------------------------------------------------------------
# Los 14 casos de logica.test.ts
# ---------------------------------------------------------------------------

def test_mismo_lote_dos_veces_una_sola_fila_y_aceptados_completo_las_dos_veces(entrar, sincronizar_con, registro):
    """mismo lote dos veces → una sola fila y aceptados completo las dos veces"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    lote = [registro(id="a1"), registro(id="a2", ml=200),
            registro(id="a3", tipo="TEMPERATURA", clase=None, ml=None, tempC=37.2)]
    r1 = sincronizar_con(s, lote)
    r2 = sincronizar_con(s, lote, despues(1))
    assert r1["aceptados"] == ["a1", "a2", "a3"]
    assert r2["aceptados"] == ["a1", "a2", "a3"]
    assert r2["rechazados"] == []
    assert Registro.objects.count() == 3


def test_foco_3_reenvio_del_lote_tras_un_corte_cero_duplicados_aceptado_y_sin_doble_suma(entrar, sincronizar_con,
                                                                                         registro):
    """Foco 3: reenvío del lote tras un corte → cero duplicados, «aceptado» y sin doble suma"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    lote = [registro(id="c1", ml=300), registro(id="c1", ml=300)]
    sincronizar_con(s, lote)  # la respuesta «se pierde» en el corte
    r = sincronizar_con(s, lote, despues(2))
    assert r["aceptados"] == ["c1", "c1"]
    assert Registro.objects.filter(id="c1").count() == 1
    assert r["totales"]["pid-01"]["turno"]["ml"] == 300


def test_el_autor_lo_fija_la_sesion_el_enviado_por_el_cliente_se_ignora_recibido_en_ahora(entrar, sincronizar_con,
                                                                                          registro):
    """el autor lo fija la sesión: el enviado por el cliente se ignora; recibidoEn = ahora"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    sincronizar_con(s, [registro(id="b1", autor="tens2@ensayo.cl", recibidoEn="2020-01-01T00:00:00.000Z",
                                 revisar=True)])
    f = Registro.objects.get(id="b1")
    assert (f.autor, iso(f.recibido_en), f.revisar) == ("tens1@ensayo.cl", iso(AHORA), False)


def test_dos_correcciones_del_mismo_registro_ambas_guardadas(entrar, sincronizar_con, registro):
    """dos correcciones del mismo registro → ambas guardadas"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    sincronizar_con(s, [registro(id="o1", ml=350)])
    r = sincronizar_con(s, [registro(id="k1", ml=150, corrige="o1"), registro(id="k2", ml=250, corrige="o1")],
                        despues(1))
    assert r["aceptados"] == ["k1", "k2"]
    assert [f.id for f in filas()] == ["o1", "k1", "k2"]


def test_foco_2_dos_telefonos_corrigen_el_mismo_registro_vale_la_ultima_recibida_sin_suma_doble(entrar,
                                                                                                sincronizar_con,
                                                                                                registro):
    """Foco 2: dos teléfonos corrigen el mismo registro → vale la última recibida, sin suma doble"""
    preparar()
    s1 = entrar("tens1@ensayo.cl")
    s2 = entrar("tens2@ensayo.cl")
    sincronizar_con(s1, [registro(id="o1", ml=350), registro(id="o2", ml=100, clase="VOMITO")])
    # Ambos corrigieron sin señal; el teléfono 2 llega primero, el 1 después.
    sincronizar_con(s2, [registro(id="x2", ml=250, corrige="o1")], despues(5))
    r = sincronizar_con(s1, [registro(id="x1", ml=150, corrige="o1")], despues(6))
    turno = r["totales"]["pid-01"]["turno"]
    assert turno["ml"] == 250
    assert (turno["porClase"]["DIURESIS"], turno["porClase"]["VOMITO"]) == (150, 100)


def test_corregir_un_registro_anulado_anulado_r12_corregir_uno_inexistente_corrige(entrar, sincronizar_con,
                                                                                   registro):
    """corregir un registro anulado → ANULADO (R12); corregir uno inexistente → CORRIGE"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    sincronizar_con(s, [registro(id="o1"), registro(id="n1", corrige="o1", anulado=True, motivo="error de cama")])
    r = sincronizar_con(s, [registro(id="k1", ml=90, corrige="o1"), registro(id="k2", corrige="n1"),
                            registro(id="k3", corrige="fantasma")], despues(1))
    assert r["rechazados"] == [
        {"id": "k1", "motivo": "ANULADO"},
        {"id": "k2", "motivo": "ANULADO"},
        {"id": "k3", "motivo": "CORRIGE"},
    ]


def test_paciente_desconocido_se_acepta_con_revisar_registro_mal_formado_formato(entrar, sincronizar_con, registro):
    """paciente desconocido → PACIENTE; registro mal formado → FORMATO
    (Diferencia deliberada 1: el paciente desconocido se ACEPTA con revisar = true.)"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    r = sincronizar_con(s, [
        registro(id="p1", pid="pid-99"),
        registro(id="p2", ml=-5),
        registro(id="p3", ml=None, noMedida=None),
        registro(id="p4", tipo="TEMPERATURA", clase=None, ml=None, tempC=None),
        registro(id="p5", horaControl="ayer"),
    ])
    assert r["aceptados"] == ["p1"]
    assert r["rechazados"] == [
        {"id": "p2", "motivo": "FORMATO"},
        {"id": "p3", "motivo": "FORMATO"},
        {"id": "p4", "motivo": "FORMATO"},
        {"id": "p5", "motivo": "FORMATO"},
    ]
    assert [(f.id, f.revisar) for f in filas()] == [("p1", True)]


def test_egresado_registro_anterior_a_visto_en_revisar_false_posterior_true(entrar, sincronizar_con, registro):
    """egresado: registro anterior a vistoEn → revisar false; posterior → true"""
    preparar(hace(60))
    s = entrar("tens1@ensayo.cl")
    # pid-03 deja de aparecer en el censo: su vistoEn queda en hace(60).
    censo.refrescar(AHORA, filas_censo(["pid-01", "pid-02"]))
    r = sincronizar_con(s, [
        # R5 (Tarea 6): la cama es la suya (la 3); con la 1 de la fábrica, que es de pid-01, quedarían a revisar.
        registro(id="e1", pid="pid-03", cama=3, horaControl=iso(hace(70))),
        registro(id="e2", pid="pid-03", cama=3, horaControl=iso(hace(50))),
    ])
    assert r["aceptados"] == ["e1", "e2"]
    assert Registro.objects.get(id="e1").revisar is False
    assert Registro.objects.get(id="e2").revisar is True


def test_foco_4_paciente_egresado_con_registros_en_cola_se_aceptan_y_los_posteriores_a_su_salida_quedan_revisar(
        entrar, sincronizar_con, registro):
    """Foco 4: paciente egresado con registros en cola → se aceptan y los posteriores a su salida quedan revisar"""
    t0 = local(8, 2)
    preparar(t0)
    s = entrar("tens1@ensayo.cl", t0)
    # Sin señal desde las 02:00, el teléfono anota a las 02:30 y 03:30; el paciente egresa a las 03:00.
    censo.refrescar(local(8, 3), filas_censo(["pid-01", "pid-02"]))
    censo.refrescar(local(8, 3, 1), filas_censo(["pid-01"]))
    vuelta = local(8, 4)
    r = sincronizar_con(s, [
        # R5 (Tarea 6): la cama es la suya (la 2), no la 1 de la fábrica, que es de pid-01.
        registro(id="q1", pid="pid-02", cama=2, horaControl=iso(local(8, 2, 30))),
        registro(id="q2", pid="pid-02", cama=2, horaControl=iso(local(8, 3, 30))),
    ], vuelta)
    assert r["aceptados"] == ["q1", "q2"]
    novedades = {n["id"]: n for n in r["novedades"]}
    assert novedades["q1"]["revisar"] is False
    assert novedades["q2"]["revisar"] is True
    p2 = next(p for p in r["pacientes"] if p["pid"] == "pid-02")
    assert (p2["ocupando"], p2["vistoEn"]) == (False, iso(local(8, 3)))


def test_sesion_de_una_persona_desactivada_sesion(entrar, sincronizar_con):
    """sesión de una persona desactivada → SESION"""
    preparar()
    s = entrar("tens2@ensayo.cl")
    assert sincronizar_con(s, [])["ok"] is True
    assert coordinacion.desactivar("tens2@ensayo.cl", AHORA) is True
    assert sincronizar_con(s, []) == {"ok": False, "error": "SESION"}
    # Lo que anotó no se borra.


def test_config_escritura_false_solo_lectura_pero_se_puede_leer(entrar, sincronizar_con, registro):
    """CONFIG.escritura = false → SOLO_LECTURA, pero se puede leer"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    Ajuste.objects.create(clave="escritura", valor="false")
    assert sincronizar_con(s, [registro(id="z1")]) == {"ok": False, "error": "SOLO_LECTURA"}
    assert sincronizar_con(s, [])["ok"] is True
    assert not Registro.objects.exists()


def test_la_respuesta_de_sincronizar_no_lleva_nombre_rut_edad_ni_diagnostico(entrar, sincronizar_con, registro):
    """la respuesta de sincronizar no lleva nombre, rut, edad ni diagnóstico"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    r = sincronizar_con(s, [registro(id="s1")])
    k = llaves(r)
    for prohibida in ("nombre", "rut", "edad", "diagnostico"):
        assert prohibida not in k
    assert "Ficticio" not in json.dumps(r, ensure_ascii=False)
    ingreso = iso(local(5, 9))
    assert r["pacientes"] == [
        {"pid": "pid-01", "cama": 1, "ingreso": ingreso, "sexo": "F", "rangoEdad": "60–64", "ocupando": True,
         "vistoEn": iso(AHORA)},
        {"pid": "pid-02", "cama": 2, "ingreso": ingreso, "sexo": "M", "rangoEdad": "60–64", "ocupando": True,
         "vistoEn": iso(AHORA)},
        {"pid": "pid-03", "cama": 3, "ingreso": ingreso, "sexo": "F", "rangoEdad": "65–69", "ocupando": True,
         "vistoEn": iso(AHORA)},
    ]
    assert r["censoEn"] == iso(AHORA)
    # Tampoco la copia del censo guardada.
    copia = list(Paciente.objects.values())
    assert "edad" not in llaves(copia)
    assert "Ficticio" not in str(copia)


def test_novedades_solo_lo_recibido_despues_de_desde_y_hasta_avanza(entrar, sincronizar_con, registro):
    """novedades: solo lo recibido después de `desde`, y `hasta` avanza"""
    preparar()
    s = entrar("tens1@ensayo.cl")
    r1 = sincronizar_con(s, [registro(id="v1")])
    assert r1["hasta"] == iso(AHORA)
    r2 = sincronizar_con(s, [registro(id="v2")], despues(1), r1["hasta"])
    assert [n["id"] for n in r2["novedades"]] == ["v2"]
    assert r2["hasta"] == iso(despues(1))
    r3 = sincronizar_con(s, [], despues(2), r2["hasta"])
    assert r3["novedades"] == []
    assert r3["hasta"] == iso(despues(1))


def test_novedades_maximo_500_sin_partir_un_mismo_instante_de_recepcion(entrar, sincronizar_con, registro):
    """novedades: máximo 500, sin partir un mismo instante de recepción"""
    preparar()
    s = entrar("tens1@ensayo.cl")

    def lote(n, p):
        return [registro(id=p + str(i).zfill(4)) for i in range(n)]

    sincronizar_con(s, lote(300, "a"), despues(1))
    sincronizar_con(s, lote(300, "b"), despues(2))
    r = sincronizar_con(s, [], despues(3))
    # 300 de despues(1) caben; los 300 de despues(2) no caben enteros → quedan para la próxima.
    assert len(r["novedades"]) == 300
    assert r["hasta"] == iso(despues(1))
    r2 = sincronizar_con(s, [], despues(4), r["hasta"])
    assert len(r2["novedades"]) == 300


# ---------------------------------------------------------------------------
# Foco de revisión y diferencias deliberadas
# ---------------------------------------------------------------------------

def test_paciente_desconocido_se_acepta_con_revisar(db, sesion_tens1, sincronizar_con, registro):
    r = sincronizar_con(sesion_tens1, [registro(id="x1", pid="pid-99")])
    assert r["aceptados"] == ["x1"] and r["rechazados"] == []
    assert Registro.objects.get(id="x1").revisar is True


def test_cursor_no_retrocede_si_el_reloj_retrocede(db, sesion_tens1, sincronizar_con, registro):  # Foco 1
    a = sincronizar_con(sesion_tens1, [registro(id="a")], ahora=T)
    b = sincronizar_con(sesion_tens1, [registro(id="b")], ahora=T - timedelta(seconds=5))
    assert b["hasta"] > a["hasta"]
    assert [n["id"] for n in sincronizar_con(sesion_tens1, [], desde=a["hasta"])["novedades"]] == ["b"]
    # Diferencia 2: recibido_en y cursor_en valen lo mismo; servidorEn es la hora del servidor.
    f = Registro.objects.get(id="b")
    assert f.recibido_en == f.cursor_en
    assert iso(f.cursor_en) == b["hasta"]
    assert b["servidorEn"] == iso(T - timedelta(seconds=5))


def test_siguiente_cursor_es_el_mayor_entre_ahora_y_el_ultimo_mas_un_ms(db, sesion_tens1, sincronizar_con, registro):
    assert servicio.siguiente_cursor(T) == T
    sincronizar_con(sesion_tens1, [registro(id="a")], ahora=T)
    assert servicio.siguiente_cursor(T - timedelta(hours=1)) == T + timedelta(milliseconds=1)
    assert servicio.siguiente_cursor(T + timedelta(seconds=1)) == T + timedelta(seconds=1)
    # La hora se guarda con milisegundos (toISOString).
    assert servicio.siguiente_cursor(T + timedelta(microseconds=1999)) == T + timedelta(milliseconds=1)


def test_un_lote_comparte_cursor_y_recibido_en(db, sesion_tens1, sincronizar_con, registro):
    sincronizar_con(sesion_tens1, [registro(id="u1"), registro(id="u2"), registro(id="u3")])
    assert {(f.cursor_en, f.recibido_en) for f in Registro.objects.all()} == {(AHORA, AHORA)}


def test_lote_con_una_fecha_sin_zona_rechaza_solo_ese(db, sesion_tens1, sincronizar_con, registro):  # Foco 4
    r = sincronizar_con(sesion_tens1, [registro(id="ok"), registro(id="mal", horaControl="2026-12-10T10:00:00")])
    assert r["aceptados"] == ["ok"] and r["rechazados"] == [{"id": "mal", "motivo": "FORMATO"}]


def test_reenvio_de_un_archivado_es_aceptado_sin_duplicar(db, sesion_tens1, sincronizar_con, registro):  # Foco 5
    r1 = sincronizar_con(sesion_tens1, [registro(id="h1", pid="pid-01", ml=400)])
    assert r1["aceptados"] == ["h1"]
    Registro.objects.filter(id="h1").update(archivado_en=AHORA)
    r2 = sincronizar_con(sesion_tens1, [registro(id="h1", pid="pid-01", ml=400)], despues(1))
    assert r2["aceptados"] == ["h1"] and r2["rechazados"] == []
    assert Registro.objects.filter(id="h1").count() == 1
    # Archivado: fuera de novedades y de sumas.
    assert r2["novedades"] == []
    r3 = sincronizar_con(sesion_tens1, [], despues(2))
    assert r3["novedades"] == [] and r3["hasta"] is None


def test_archivados_fuera_de_vigencia_corregir_uno_archivado_es_corrige(db, censo_de_seis, sesion_tens1,
                                                                        sincronizar_con, registro):
    sincronizar_con(sesion_tens1, [registro(id="h1", ml=400), registro(id="h2", ml=50)])
    Registro.objects.filter(id="h1").update(archivado_en=AHORA)
    r = sincronizar_con(sesion_tens1, [registro(id="k1", ml=10, corrige="h1")], despues(1))
    assert r["rechazados"] == [{"id": "k1", "motivo": "CORRIGE"}]
    assert r["totales"]["pid-01"]["turno"]["ml"] == 50
    assert [n["id"] for n in r["novedades"]] == ["h2"]


def test_desde_invalido_se_trata_como_vacio(db, sesion_tens1, sincronizar_con, registro):
    sincronizar_con(sesion_tens1, [registro(id="d1")])
    for desde in ("ayer", "2026-12-10T10:00:00", 42, None, {"x": 1}):
        r = sincronizar_con(sesion_tens1, [], despues(1), desde)
        assert [n["id"] for n in r["novedades"]] == ["d1"], desde
        assert r["hasta"] == iso(AHORA)
    Registro.objects.all().delete()
    assert sincronizar_con(sesion_tens1, [], despues(1), "ayer")["hasta"] is None


def test_desde_valido_sin_novedades_se_devuelve_tal_cual(db, sesion_tens1, sincronizar_con):
    r = sincronizar_con(sesion_tens1, [], AHORA, "2026-12-08T13:00:00Z")
    assert (r["novedades"], r["hasta"]) == ([], "2026-12-08T13:00:00Z")


def test_novedades_de_un_solo_instante_de_mas_de_500_salen_enteras(db, sesion_tens1, sincronizar_con, registro):
    sincronizar_con(sesion_tens1, [registro(id="m" + str(i).zfill(4)) for i in range(501)])
    r = sincronizar_con(sesion_tens1, [], despues(1))
    assert len(r["novedades"]) == 501 and r["hasta"] == iso(AHORA)
    ids = [n["id"] for n in r["novedades"]]
    assert ids == sorted(ids)


def test_novedades_cortan_en_500_si_el_siguiente_es_de_otro_instante(db, sesion_tens1, sincronizar_con, registro):
    sincronizar_con(sesion_tens1, [registro(id="a" + str(i).zfill(4)) for i in range(500)])
    sincronizar_con(sesion_tens1, [registro(id="b1")], despues(1))
    r = sincronizar_con(sesion_tens1, [], despues(2))
    assert len(r["novedades"]) == 500 and r["hasta"] == iso(AHORA)


def test_respuesta_completa_y_forma_de_salida(db, censo_de_seis, sesion_tens1, sincronizar_con, registro):
    r = sincronizar_con(sesion_tens1, [registro(id="f1", cama=1, ml=100),
                                       registro(id="f2", tipo="TEMPERATURA", clase=None, ml=None, tempC=37.25)])
    assert sorted(r) == sorted(["ok", "aceptados", "rechazados", "novedades", "hasta", "pacientes", "censoEn",
                                "totales", "config", "servidorEn"])
    assert r["ok"] is True and r["servidorEn"] == iso(AHORA)
    n = {x["id"]: x for x in r["novedades"]}
    assert n["f1"]["cama"] == 1 and isinstance(n["f1"]["cama"], int) and n["f1"]["ml"] == 100
    assert n["f2"]["tempC"] == 37.3
    assert sorted(r["totales"]) == censo_de_seis
    assert r["config"] == config.leer()["config"]


def test_censo_en_es_null_sin_censo(db, sesion_tens1, sincronizar_con):
    r = sincronizar_con(sesion_tens1, [])
    assert r["censoEn"] is None and r["pacientes"] == [] and r["totales"] == {}


def test_correccion_y_anulacion_se_auditan(db, sesion_tens1, sincronizar_con, registro):
    sincronizar_con(sesion_tens1, [registro(id="o1"), registro(id="k1", corrige="o1", ml=50),
                                   registro(id="n1", corrige="k1", anulado=True, motivo="error")])
    a = list(Auditoria.objects.filter(accion__in=["corregir", "anular"]).order_by("id")
             .values_list("quien", "accion", "detalle"))
    assert a == [("tens1@ensayo.cl", "corregir", "k1 reemplaza a o1"),
                 ("tens1@ensayo.cl", "anular", "n1 reemplaza a k1")]


def test_otra_perdida_guarda_y_baja_el_detalle_sin_dejarlo_en_la_bitacora(db, censo_de_seis, sesion_tens1,
                                                                          sincronizar_con, registro):  # R6
    r = sincronizar_con(sesion_tens1, [
        registro(id="o1", clase="OTRA", ml=80, detalle="ostomía inventada"),
        registro(id="o2", clase="OTRA", ml=90, detalle="fístula inventada", corrige="o1"),
        registro(id="sin", clase="OTRA", ml=80),
        registro(id="rut", clase="OTRA", ml=80, detalle="drenaje 12.345.678-5"),
        registro(id="v1", clase="VOMITO", ml=40)])
    assert r["aceptados"] == ["o1", "o2", "v1"]
    assert r["rechazados"] == [{"id": "sin", "motivo": "FORMATO"}, {"id": "rut", "motivo": "FORMATO"}]
    assert Registro.objects.get(id="o1").detalle == "ostomía inventada"
    assert {x["id"]: x["detalle"] for x in r["novedades"]} == {
        "o1": "ostomía inventada", "o2": "fístula inventada", "v1": None}
    por_clase = r["totales"]["pid-01"]["turno"]["porClase"]
    assert por_clase["OTRA"] == 90 and por_clase["VOMITO"] == 40
    assert Auditoria.objects.filter(accion="corregir").count() == 1
    for a in Auditoria.objects.all():
        assert "inventada" not in a.detalle and "12.345.678" not in a.detalle


def test_anular_una_otra_guardada_antes_de_que_existiera_el_detalle(db, censo_de_seis, sesion_tens1, sincronizar_con,
                                                                    registro):
    sincronizar_con(sesion_tens1, [registro(id="vieja", clase="DIURESIS")])
    Registro.objects.filter(id="vieja").update(clase="OTRA", ml=None, no_medida="abundante")  # como la dejaba antes
    r = sincronizar_con(sesion_tens1, [registro(id="anula", clase="OTRA", ml=None, corrige="vieja", anulado=True,
                                                motivo="error")])
    assert r["aceptados"] == ["anula"] and r["rechazados"] == []


@pytest.mark.parametrize("b, rechazo", [
    ({"id": ""}, ""),
    ({"id": None}, "null"),
    ({"id": 7}, "7"),
    ({"id": True}, "true"),
    ({"id": "x" * 65}, "x" * 64),
    ({"id": "😀" * 40}, "😀" * 32),
])
def test_id_invalido_formato_con_id_recortado_a_64(db, sesion_tens1, sincronizar_con, registro, b, rechazo):
    r = sincronizar_con(sesion_tens1, [registro(**b)])
    assert r["rechazados"] == [{"id": rechazo, "motivo": "FORMATO"}]


def test_entrada_que_no_es_objeto_o_sin_id(db, sesion_tens1, sincronizar_con, registro):
    sin_id = registro()
    del sin_id["id"]
    r = sincronizar_con(sesion_tens1, [None, 5, "x", sin_id, registro(id="bien")])
    assert r["aceptados"] == ["bien"]
    assert r["rechazados"] == [{"id": "", "motivo": "FORMATO"}, {"id": "", "motivo": "FORMATO"},
                               {"id": "", "motivo": "FORMATO"}, {"id": "", "motivo": "FORMATO"}]


@pytest.mark.parametrize("campo", [{"ml": 2 ** 64}, {"cama": 2 ** 64}, {"ml": 1e30}, {"cama": -1e300},
                                   {"ml": 2 ** 63}])
def test_numeros_que_no_caben_en_la_base_son_formato(db, sesion_tens1, sincronizar_con, registro, campo):
    r = sincronizar_con(sesion_tens1, [registro(id="g1", **campo), registro(id="g2")])
    assert r["ok"] is True
    assert r["aceptados"] == ["g2"] and r["rechazados"] == [{"id": "g1", "motivo": "FORMATO"}]


@pytest.mark.parametrize("campo", [{"id": "a\x00b"}, {"id": "a\ud800"}, {"pid": "pid\x00"}, {"corrige": "\udfff"},
                                   {"obs": "hola\x00"}, {"noMedida": "\ud83d"}, {"obs": "x" * 139 + "\ud83d"},
                                   {"noMedida": "y" * 59 + "\ud83d", "ml": None},
                                   {"clase": "OTRA", "detalle": "a\x00b"}, {"clase": "OTRA", "detalle": "a\ud83d"}])
def test_textos_que_no_caben_en_la_base_son_formato(db, sesion_tens1, sincronizar_con, registro, campo):
    r = sincronizar_con(sesion_tens1, [registro(**campo)])
    assert r["ok"] is True and r["aceptados"] == []
    assert [x["motivo"] for x in r["rechazados"]] == ["FORMATO"]


def test_texto_largo_con_sustituto_suelto_rechaza_solo_ese_registro(db, sesion_tens1, sincronizar_con, registro):
    # Revisión final, Important 1: antes lanzaba UnicodeEncodeError y todo el lote salía INTERNO.
    r = sincronizar_con(sesion_tens1, [registro(id="s1"), registro(id="s2", obs="x" * 139 + "\ud83d"),
                                       registro(id="s3", ml=None, noMedida="y" * 59 + "\ud83d"), registro(id="s4")])
    assert r["ok"] is True and r["aceptados"] == ["s1", "s4"]
    assert r["rechazados"] == [{"id": "s2", "motivo": "FORMATO"}, {"id": "s3", "motivo": "FORMATO"}]
    assert sorted(Registro.objects.values_list("id", flat=True)) == ["s1", "s4"]


def test_tope_de_ml_es_del_contrato_no_del_motor(db, sesion_tens1, sincronizar_con, registro):
    r = sincronizar_con(sesion_tens1, [registro(id="m1", ml=2 ** 31 - 1), registro(id="m2", ml=2 ** 31)])
    assert r["aceptados"] == ["m1"] and r["rechazados"] == [{"id": "m2", "motivo": "FORMATO"}]
    assert servicio.MAX_ML == 2 ** 31 - 1


def test_registros_que_no_es_lista_se_lee_sin_escribir(db, sesion_tens1, sincronizar_con):
    r = sincronizar_con(sesion_tens1, "no")
    assert r["ok"] is True and r["aceptados"] == [] and r["rechazados"] == []


def test_cuerpo_de_sincronizar_con_sesion_rara_responde_sesion(db, sesion_tens1, pedir):
    # test_acceso.py:124 (cuerpo inválido): con sincronizar conectado da SESION, como tensSesionVigente.
    assert pedir({"accion": "sincronizar", "sesion": {"raro": 1}, "registros": "no"}) == {"ok": False,
                                                                                          "error": "SESION"}


def test_base_ocupada_responde_ocupado_reintentar(db, sesion_tens1, sincronizar_con, registro, monkeypatch):
    def ocupada(_ahora):
        raise OperationalError("database is locked")

    monkeypatch.setattr(servicio, "siguiente_cursor", ocupada)
    assert sincronizar_con(sesion_tens1, [registro(id="o1")]) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert not Registro.objects.filter(id="o1").exists()


def test_siguiente_cursor_se_calcula_dentro_del_candado(db, sesion_tens1, sincronizar_con, registro, monkeypatch):
    original = servicio.siguiente_cursor
    afuera = len(connection.atomic_blocks)  # la prueba ya corre dentro de las transacciones de pytest-django
    dentro = []

    def espiar(ahora):
        dentro.append(len(connection.atomic_blocks))
        return original(ahora)

    monkeypatch.setattr(servicio, "siguiente_cursor", espiar)
    sincronizar_con(sesion_tens1, [registro(id="o1")])
    assert dentro == [afuera + 1]


def test_sqlite_toma_el_candado_al_empezar_la_transaccion():
    """SQLite ignora select_for_update: con transaction_mode IMMEDIATE cada transacción toma el candado de
    escritura al empezar, así dos sincronizar no calculan el mismo cursor."""
    base = ajustes.DATABASES["default"]
    if base["ENGINE"] == "django.db.backends.sqlite3":
        assert base["OPTIONS"]["transaction_mode"] == "IMMEDIATE"
