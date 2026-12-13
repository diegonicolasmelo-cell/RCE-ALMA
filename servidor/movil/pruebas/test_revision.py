"""Lo que el plan pide mirar al revisar (sección 5 de `docs/superpowers/plans/2026-12-10-mudanza-etapa-4-contrato.md`),
fijado con pruebas de punta a punta por la puerta del celular, con el enlace encendido y el RCE de verdad
(`rce.logica`). Las mismas cosas pasan también en los escenarios del oráculo (05, 07, 08); aquí quedan a la vista,
una por punto. Datos inventados."""
import json
import threading
from datetime import datetime, timezone

import pytest
from django.db import OperationalError, connections, transaction

from movil.pruebas.conftest import AHORA, con_bases, filas
from rce.enrutador import ALIAS
from rce.logica import candado, repo
from rce.models import Candado, PendienteRce
from rce.pruebas.test_logica_camas import sembrar

ANA = "ana.prueba@inventado.test"
RCE_AHORA = datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc)  # 10:00 en Santiago, como el escenario _comun
solo_mariadb = pytest.mark.skipif(connections[ALIAS].vendor != "mysql",
                                  reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")


@pytest.fixture
def rce(db):
    """Camas 3 y 5 ocupadas (pid-inventado-0003 y -0005), equipos y kinesiólogos; enlace encendido."""
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE"})


def control(id_, cama=3, hora="2026-07-01 09:55", **kw):
    return {"id": id_, "tipo": "CONTROL", "cama": cama, "horaToma": hora, "autor": ANA, "datos": {"KAP_FC": 90}, **kw}


def _sinc(pedir, ahora=RCE_AHORA, **lote):
    return pedir({"accion": "sincronizar", **lote}, ahora=ahora)


def _foto(*hojas):
    return {h: repo.leer(h) for h in hojas}


# ---------------------------------------------------------------------------
# 1. Un nombre o un RUT que se cuela por el canal clínico
# ---------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("donde", ["episodios", "controles", "eventos", "apk", "paraRce"])
def test_1_llave_prohibida_muy_adentro_rechaza_todo_el_lote(pedir, rce, donde):
    hondo = {"a": [{"b": {"c": [[{"d": {"e": {"NombrePaciente": "x"}}}]]}}]}
    lote = {"episodios": [{"id": "ep-1"}], "controles": [{"id": "c-1"}], "paraRce": [control("ctl-rev-0001")]}
    lote[donde] = list(lote.get(donde, [])) + [{"id": "z-1", "datos": hondo}]
    r = _sinc(pedir, **lote)
    assert r["ok"] is False and r["error"] == "PAYLOAD_CON_IDENTIDAD"
    assert r["llaves"] == [f"{donde}[{len(lote[donde]) - 1}].datos.a[0].b.c[0][0].d.e.NombrePaciente"]
    assert all(filas(h) == [] for h in ("MOVIL_EPISODIOS", "MOVIL_CONTROLES", "MOVIL_EVENTOS", "MOVIL_APK",
                                        "KAPTUS_CONTROLES", "KAPTUS_EVENTOS"))


@con_bases
def test_1_historias_vacia_todo_texto_con_rut(pedir, rce, monkeypatch):
    from movil import enlace
    monkeypatch.setattr(enlace, "historias_entrega", lambda camas, ahora: {
        "ok": True,
        "historias": [{"cama": 3, "texto": "rut 20111222-2 sin puntos", "pendientes": ["ver 9.333.444-K"],
                       "plan": "plan con 20.111.222-2", "firma": "APF", "fecha": "2026-07-01"},
                      {"cama": 5, "texto": "Texto limpio", "pendientes": [], "plan": "Plan con 19.333.444-k"}],
        "pacientes": [{"cama": 3, "nombre": "Nombre 20.111.222-2", "rut": "20.111.222-2"}],
        "censo": []})
    r = pedir({"accion": "historias", "camas": [3, 5]}, ahora=RCE_AHORA)
    assert r["historias"] == [{"cama": 5, "texto": "Texto limpio", "firma": "", "fecha": "", "pendientes": [],
                               "plan": ""}]
    assert r["pacientes"] == [{"cama": 3, "nombre": "", "edad": None, "rut": "20.111.222-2"}]


# ---------------------------------------------------------------------------
# 2. Un reenvío del teléfono (la misma petición dos veces)
# ---------------------------------------------------------------------------

@con_bases
def test_2_el_mismo_sincronizar_dos_veces_no_duplica_ni_repite_efectos(pedir, rce):
    lote = {
        "controles": [{"id": "ctl-rev-0001", "episodioId": "ep-rev-0003", "registradoEn": "2026-07-01T13:55:00.000Z"}],
        "paraRce": [
            control("ctl-rev-0001", equipos=[{"equipo": "PB 840 2", "enUso": True}]),
            {"id": "ev-rev-0001", "tipo": "EVENTO", "evento": "PRONO", "cama": 3, "horaToma": "2026-07-01 09:40",
             "autor": ANA, "datos": {"hora": "09:40"}},
            {"id": "ev-rev-0002", "tipo": "EVENTO", "evento": "TRASLADO", "cama": 5, "pid": "pid-inventado-0005",
             "horaToma": "2026-07-01 09:50", "autor": ANA, "datos": {"desde": "5", "hasta": "6"}},
        ],
    }
    primero = _sinc(pedir, **lote)
    assert primero["controles"] == {"insertados": 1, "duplicados": 0}
    assert primero["rce"] == {"estado": "entregado", "enviados": 3, "rechazados": 0, "enEspera": 0}
    efectos = ("KAPTUS_CONTROLES", "KAPTUS_EVENTOS", "CAMAS_ESTADO", "VENTILADORES", "MOVIMIENTOS_VM",
               "ARCHIVO_PACIENTES", "MOVIL_CONTROLES")
    despues = _foto(*efectos)
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "6")["PATIENT_ID"] == "pid-inventado-0005"  # el traslado se hizo
    assert len(despues["MOVIMIENTOS_VM"]) > 0  # y el VM cambió de lugar

    segundo = _sinc(pedir, **lote)
    assert segundo["controles"] == {"insertados": 0, "duplicados": 1}
    assert segundo["rce"]["estado"] == "entregado" and segundo["rce"]["rechazados"] == 0
    assert _foto(*efectos) == despues  # ni filas nuevas ni efectos repetidos en camas y equipos
    assert PendienteRce.objects.using(ALIAS).count() == 0


# ---------------------------------------------------------------------------
# 3. Dos teléfonos a la vez: el candado
# ---------------------------------------------------------------------------

@con_bases
def test_3_con_el_candado_tomado_responde_ocupado_y_no_escribe_nada(pedir, rce, monkeypatch):
    """Como `candadoFalla` del corredor de paridad: la base dice «locked» al tomar el candado."""
    def ocupado(nombre, espera_s):
        raise OperationalError("database is locked")

    monkeypatch.setattr(candado, "_tomar", ocupado)
    antes = _foto("CAMAS_ESTADO", "VENTILADORES", "AUDIT_LOG")
    r = _sinc(pedir, controles=[{"id": "c-1"}], paraRce=[control("ctl-rev-0001")])
    assert r == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert filas("MOVIL_CONTROLES") == [] and filas("KAPTUS_CONTROLES") == []
    assert PendienteRce.objects.using(ALIAS).count() == 0
    assert _foto("CAMAS_ESTADO", "VENTILADORES", "AUDIT_LOG") == antes


@solo_mariadb
@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_3_mariadb_candado_real_tomado_por_otra_conexion(pedir, monkeypatch):
    """En MariaDB, otra conexión (otro hilo) tiene la fila del candado «movil» con FOR UPDATE: la puerta espera,
    responde OCUPADO_REINTENTAR y no escribe nada. Soltado el candado, el mismo lote entra."""
    tomar_real = candado._tomar
    monkeypatch.setattr(candado, "_tomar", lambda nombre, espera_s: tomar_real(nombre, 1))  # esperar 1 s, no 30
    tomado, soltar, fallas = threading.Event(), threading.Event(), []

    def otro():
        try:
            with transaction.atomic(using=ALIAS):
                Candado.objects.using(ALIAS).select_for_update().get_or_create(nombre="movil")
                tomado.set()
                soltar.wait(30)
        except Exception as e:  # pragma: no cover - solo si el hilo falla
            fallas.append(e)
        finally:
            tomado.set()
            connections.close_all()

    hilo = threading.Thread(target=otro)
    hilo.start()
    try:
        assert tomado.wait(30)
        r = _sinc(pedir, ahora=AHORA, controles=[{"id": "c-1"}])
    finally:
        soltar.set()
        hilo.join(30)
    assert fallas == []
    assert r == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert filas("MOVIL_CONTROLES") == []
    assert _sinc(pedir, ahora=AHORA, controles=[{"id": "c-1"}])["controles"] == {"insertados": 1, "duplicados": 0}


# ---------------------------------------------------------------------------
# 4. La madrugada
# ---------------------------------------------------------------------------

@con_bases
def test_4_control_de_las_0300_es_la_noche_del_dia_anterior(pedir, rce):
    ahora = datetime(2026, 7, 2, 7, 10, tzinfo=timezone.utc)  # 03:10 del 2 de julio en Santiago
    r = _sinc(pedir, ahora=ahora, paraRce=[control("ctl-rev-0300", hora="2026-07-02 03:00"),
                                           control("ctl-rev-2100", hora="2026-07-01 21:00")])
    assert r["rce"]["rechazados"] == 0
    turnos = {f["ID_CONTROL"]: (f["FECHA"], f["TURNO"], f["TURNO_KEY"]) for f in filas("KAPTUS_CONTROLES")}
    assert turnos["ctl-rev-0300"][2] == "2026-07-01-Noche"
    assert turnos["ctl-rev-2100"][2] == "2026-07-01-Noche"
    assert turnos["ctl-rev-0300"][1] == "Noche" and str(turnos["ctl-rev-0300"][0]).startswith("2026-07-01")


# ---------------------------------------------------------------------------
# 5. El paciente que cambió de cama o ya se fue entre anotar y sincronizar
# ---------------------------------------------------------------------------

def _rechazos():
    return [json.loads(f["detalle"]) for f in filas("MOVIL_AUDITORIA") if f["accion"] == "rce_rechazo"]


@con_bases
def test_5_paciente_que_cambio_de_cama_va_a_su_episodio(pedir, rce):
    """El celular anotó en la cama 3 al paciente que ahora está en la 5: el control va a su episodio y a su cama."""
    r = _sinc(pedir, paraRce=[control("ctl-rev-0501", cama=3, pid="pid-inventado-0005")])
    assert r["rce"]["rechazados"] == 0
    [f] = filas("KAPTUS_CONTROLES")
    assert (f["PATIENT_ID"], str(f["ID_CAMA"])) == ("pid-inventado-0005", "5")


@con_bases
def test_5_paciente_que_ya_se_fue_se_rechaza_y_no_va_al_que_ocupa_la_cama(pedir, rce):
    r = _sinc(pedir, paraRce=[control("ctl-rev-0502", cama=3, pid="pid-inventado-9999")])
    assert r["rce"] == {"estado": "entregado", "enviados": 1, "rechazados": 1, "enEspera": 0}
    assert filas("KAPTUS_CONTROLES") == []  # nada al paciente que hoy ocupa la cama 3
    # 0b22283: el rce_rechazo trae el contexto del ítem (mau_conContexto_), nada clínico
    assert _rechazos() == [[{"id": "ctl-rev-0502", "cama": "3", "tipo": "CONTROL", "evento": "",
                             "hora": "2026-07-01 09:55", "firma": "", "motivo": "PACIENTE_YA_NO_ESTA",
                             "pid": "pid-inventado-9999", "autor": "declarado:" + ANA}]]


@con_bases
def test_5_egresado_entre_anotar_y_sincronizar(pedir, rce):
    """La cama 3 se egresó y la ocupa otro paciente: el control anotado para el anterior no le cae al nuevo."""
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"PATIENT_ID": "pid-inventado-0033", "NOMBRE": "Paciente Nuevo",
                                                    "TS_INGRESO": "2026-07-01 09:00", "FECHA_INGRESO": "2026-07-01"})
    r = _sinc(pedir, paraRce=[control("ctl-rev-0503", cama=3, pid="pid-inventado-0003", hora="2026-07-01 09:30")])
    assert r["rce"]["rechazados"] == 1
    assert [f["PATIENT_ID"] for f in filas("KAPTUS_CONTROLES")] == []
    assert _rechazos()[0][0]["motivo"] == "PACIENTE_YA_NO_ESTA"
