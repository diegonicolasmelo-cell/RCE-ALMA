"""🛡️ auditoriaLeer: `mau_leer` de svc_movil_auditoria.gs (RCE-KINE 0b22283, l. 104-174). Solo administradores con
pase; últimos 7 días; nada clínico ni identidad (RESUMEN de AUDIT_LOG no sale: diferencia deliberada). Todo inventado."""
import json
from datetime import timedelta

import pytest

from movil.pruebas.conftest import AHORA, auditoria, con_bases
from movil.pruebas.test_pase import ADMIN, SUPERV, entrar, equipo  # noqa: F401 — fixture
from rce.enrutador import ALIAS
from rce.logica import repo
from rce.models import PendienteRce
from tens.formato import iso

NOMBRE = "Paciente Inventado Secreto"
RUT = "20111222-2"


@pytest.fixture
def pase(pedir, equipo):  # noqa: F811
    return entrar(pedir, ADMIN)["pase"]


def aud(usuario, accion, detalle="", hace=timedelta(hours=1)):
    repo.insertar("MOVIL_AUDITORIA", {"registradoEn": iso(AHORA - hace), "usuario": usuario, "accion": accion,
                                      "detalle": detalle})


def leer(pedir, pase):
    return pedir({"accion": "auditoriaLeer", "pase": pase})


@con_bases
def test_contrato_y_registro_de_la_vista(pedir, pase):
    r = leer(pedir, pase)
    assert set(r) == {"ok", "dias", "generado", "noLlego", "vinculo", "enEspera", "identidad", "claves", "cambios",
                      "vm", "registro"}
    assert (r["ok"], r["dias"], r["generado"]) == (True, 7, iso(AHORA))
    assert auditoria()[-1] == (ADMIN, "auditoria_vista", "")


@con_bases
def test_auditoria_del_celular(pedir, pase):
    rech = [{"id": "c1", "cama": 3, "tipo": "CONTROL", "horaToma": "10:00", "firma": "KUI", "motivo": "CAMA_VACIA",
             "datos": {"nota": "texto clínico inventado"}},
            {"id": "c2", "cama": 4, "tipo": "EVENTO", "evento": "NOTA", "motivo": "HORA_FUTURA", "relleno": True}]
    aud("kine.uno@inventado.test", "rce_rechazo", json.dumps(rech), hace=timedelta(hours=2))
    aud("", "rce_perdido", "[" + "x" * 50, hace=timedelta(hours=3))            # JSON cortado
    aud("kine.dos@inventado.test", "login_fallido")
    aud("kine.dos@inventado.test", "rechazo_identidad", "nombre,rut")
    aud("", "limpieza_todo", "detalle de limpieza")
    aud("viejo@inventado.test", "login_fallido", hace=timedelta(days=7, seconds=1))   # fuera de los 7 días
    r = leer(pedir, pase)
    assert r["vinculo"] == [{"id": "c1", "cama": "3", "tipo": "CONTROL", "evento": "", "hora": "10:00", "firma": "KUI",
                             "motivo": "CAMA_VACIA", "ts": iso(AHORA - timedelta(hours=2))}]
    assert r["noLlego"] == [
        {"id": "c2", "cama": "4", "tipo": "EVENTO", "evento": "NOTA", "hora": "", "firma": "", "motivo": "HORA_FUTURA",
         "relleno": True, "ts": iso(AHORA - timedelta(hours=2))},
        {"ts": iso(AHORA - timedelta(hours=3)), "motivo": "VENCIDO", "cama": "", "tipo": "", "evento": "", "hora": "",
         "firma": "", "id": "", "incompleto": True}]
    assert r["claves"] == [{"ts": iso(AHORA - timedelta(hours=1)), "quien": "kine.dos@inventado.test"}]
    assert r["identidad"] == [{"ts": iso(AHORA - timedelta(hours=1)), "quien": "kine.dos@inventado.test",
                               "campos": "nombre,rut"}]
    assert [c["accion"] for c in r["cambios"]] == ["limpieza_todo"]
    detalles = {x["accion"]: x["detalle"] for x in r["registro"]}
    assert detalles["rce_rechazo"] == "2 registros" and detalles["rce_perdido"] == "(detalle demasiado largo)"
    assert "viejo@inventado.test" not in json.dumps(r)
    assert "texto clínico inventado" not in json.dumps(r, ensure_ascii=False)


@con_bases
def test_lo_que_espera_en_la_cola(pedir, pase):
    PendienteRce.objects.using(ALIAS).create(id_item="p1", creado="2026-12-10T14:00:00.000Z",
                                             json=json.dumps({"id": "p1", "cama": 5, "tipo": "CONTROL",
                                                              "datos": {"nota": "clínico"}}))
    PendienteRce.objects.using(ALIAS).create(id_item="p2", creado="2026-12-10T14:30:00.000Z", json="{roto")
    r = leer(pedir, pase)
    assert r["enEspera"] == [
        {"id": "p2", "cama": "", "tipo": "", "evento": "", "hora": "", "firma": "", "creado": "2026-12-10T14:30:00.000Z"},
        {"id": "p1", "cama": "5", "tipo": "CONTROL", "evento": "", "hora": "", "firma": "",
         "creado": "2026-12-10T14:00:00.000Z"}]


@con_bases
def test_registro_del_rce_sin_resumen(pedir, pase):
    """RESUMEN es columna de identidad (nombre y RUT en algunas acciones de Diego): no sale; el resto sí."""
    repo.insertar("AUDIT_LOG", {"ID": "AUD_1", "TIMESTAMP": "2026-12-10 11:00:00", "FIRMA": "CUI",
                                "ACCION": "COORD_CORRIGE_FICHA", "ID_ENTIDAD": "pid-inventado-3",
                                "RESUMEN": f"Corrige ficha de {NOMBRE} RUT {RUT}"})
    repo.insertar("AUDIT_LOG", {"ID": "AUD_2", "TIMESTAMP": "2026-12-01 11:00:00", "FIRMA": "CUI",
                                "ACCION": "COORD_VIEJA", "RESUMEN": "viejo"})
    r = leer(pedir, pase)
    fila = {"ts": "2026-12-10 11:00:00", "fuente": "rce", "quien": "CUI", "accion": "COORD_CORRIGE_FICHA",
            "detalle": "", "entidad": "pid-inventado-3"}
    assert fila in r["registro"] and r["cambios"] == [fila]
    texto = json.dumps(r, ensure_ascii=False)
    assert NOMBRE not in texto and RUT not in texto and "COORD_VIEJA" not in texto


@con_bases
def test_desvinculaciones_de_vm(pedir, pase):
    base = {"ID_CAMA": "3", "PATIENT_ID": "pid-inventado-3", "FECHA": "2026-12-10", "HORA": "10:00", "FIRMA": "KUI",
            "ESTADO": "vigente"}
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "e1", "CODIGO": "desvinculacion",
                                     "RECIBIDO_EN": "2026-12-10T13:05:00.000Z"})
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "e2", "CODIGO": "NOTA"})
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "e3", "CODIGO": "RECONEXION", "FECHA": "2026-11-01"})
    assert leer(pedir, pase)["vm"] == [{"cama": "3", "episodio": "pid-inventado-3", "codigo": "DESVINCULACION",
                                        "fecha": "2026-12-10", "hora": "10:00", "firma": "KUI", "estado": "vigente",
                                        "recibido": "2026-12-10T13:05:00.000Z"}]


@con_bases
def test_registro_tope_1500_y_lo_mas_nuevo_primero(pedir, pase):
    for i in range(1510):
        aud("kine.uno@inventado.test", "login", hace=timedelta(minutes=i + 1))
    r = leer(pedir, pase)
    assert len(r["registro"]) == 1500
    assert r["registro"][0]["ts"] > r["registro"][-1]["ts"]


@con_bases
def test_sin_marca_admin_no_lee(pedir, equipo):  # noqa: F811
    pase_sup = entrar(pedir, SUPERV)["pase"]
    assert leer(pedir, pase_sup) == {"ok": False, "error": "NO_AUTORIZADO"}
    assert ("supervision.uno@inventado.test", "auditoria_vista", "") not in auditoria()
