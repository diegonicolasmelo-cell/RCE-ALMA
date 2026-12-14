"""Pruebas propias de la familia 2c (camas y pacientes) que la paridad no cubre: registro de accesos, topes de largo,
candado, auditoría con el kine de la sesión y el reintento reparador de DESEGRESAR. Todo inventado."""
from contextlib import contextmanager

import pytest

from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import candado, repo
from rce.models import RegistroAcceso


@pytest.fixture
def unidad(db):
    for i in range(1, 6):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1", "NOMBRE": "Paciente Inventado Uno",
        "RUT": "12.345.678-5", "FECHA_INGRESO": "2026-12-01"})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "2"), {
        "ID_CAMA": "2", "OCUPADA": True, "NOMBRE": "Sin Pid Inventado", "FECHA_INGRESO": "2026-12-01"})
    repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "ARC-1", "PATIENT_ID": "pid-inventado-9", "CAMA_ORIGEN": "5",
                                        "NOMBRE": "Archivado Inventado", "RUT": "12345678-5",
                                        "FECHA_INGRESO": "2026-11-01", "FECHA_EGRESO": "2026-11-02"})


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("quien", "accion", "episodios"))


@con_bases
def test_lecturas_con_nombre_o_rut_dejan_registro_de_acceso(pedir, sesion, unidad):
    assert pedir("GET_TODAS_CAMAS", token=sesion)["ok"]
    assert pedir("GET_CAMA", {"idCama": "3"}, token=sesion)["ok"]            # libre: sin nombre, sin fila
    assert pedir("GET_ARCHIVADOS", token=sesion)["ok"]
    assert pedir("GET_BUSCAR_PACIENTE", {"q": "inventado"}, token=sesion)["ok"]
    assert pedir("GET_RUT_PREVIO", {"rut": "12345678-5"}, token=sesion)["data"]["episodios"][0]["nombre"]
    assert _accesos() == [
        (KINE, "rce:GET_TODAS_CAMAS", ["pid-inventado-1", "sin-pid:cama:2"]),
        (KINE, "rce:GET_ARCHIVADOS", ["pid-inventado-9"]),
        (KINE, "rce:GET_BUSCAR_PACIENTE", ["pid-inventado-1", "sin-pid:busqueda:2", "pid-inventado-9"]),
        (KINE, "rce:GET_RUT_PREVIO", ["pid-inventado-1", "pid-inventado-9"]),
    ]


@con_bases
def test_ingreso_e_identificacion_dejan_registro_de_acceso(pedir, sesion, unidad):
    r = pedir("INGRESAR_PACIENTE", {"idCama": "3", "nombre": "Nuevo Paciente Inventado", "firmaKine": "KU1",
                                     "codHospital": "CP-INV-3"}, token=sesion)
    pid = r["data"]["patientId"]
    assert pedir("GUARDAR_IDENTIFICACION", {"idCama": "3", "nombre": "Nuevo Paciente Inventado"}, token=sesion)["ok"]
    assert _accesos() == [(KINE, "rce:INGRESAR_PACIENTE", [pid]), (KINE, "rce:GUARDAR_IDENTIFICACION", [pid])]


@con_bases
def test_texto_largo_se_rechaza_sin_escribir_y_se_audita(pedir, sesion, unidad):
    r = pedir("GUARDAR_IDENTIFICACION", {"idCama": "1", "nombre": "x" * 151}, token=sesion)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": "El campo «nombre» pasa de 150 caracteres."}
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["NOMBRE"] == "Paciente Inventado Uno"
    fila = repo.leer("AUDIT_LOG")[-1]
    assert (fila["ACCION"], fila["USUARIO_EMAIL"]) == ("GUARDAR_IDENTIFICACION_RECHAZADO", KINE)
    assert "x" * 20 not in fila["RESUMEN"]
    r = pedir("GET_BUSCAR_PACIENTE", {"q": "a" * 201}, token=sesion)
    assert r["codigo"] == "VALIDACION" and _accesos() == []
    assert pedir("DAR_ALTA", {"idCama": "1", "observaciones": "o" * 2001}, token=sesion)["codigo"] == "VALIDACION"
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["OCUPADA"] is True


@pytest.mark.parametrize("accion, datos", [
    ("DESEGRESAR", {"idArchivo": "ARC-1", "motivo": "Motivo inventado"}),
    ("INTERCAMBIAR_CAMAS", {"idCamaA": "1", "idCamaB": "2"}),
    ("LIMPIAR_CAMA", {"idCama": "1"}),
    ("CONFIRMAR_DISPOSITIVOS", {"idCama": "1", "fecha": "2026-12-09"}),
])
@con_bases
def test_escrituras_con_candado_ocupado_no_escriben(pedir, sesion, unidad, monkeypatch, accion, datos):
    antes = repo.leer("CAMAS_ESTADO")

    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    assert pedir(accion, datos, token=sesion)["codigo"] == "LOCK_TIMEOUT"
    assert repo.leer("CAMAS_ESTADO") == antes


@con_bases
def test_auditoria_de_escrituras_con_el_kine(pedir, sesion, unidad):
    assert pedir("CONFIRMAR_DISPOSITIVOS", {"idCama": "1"}, token=sesion)["ok"]
    fila = repo.leer("AUDIT_LOG")[-1]
    assert (fila["ACCION"], fila["USUARIO_EMAIL"], fila["FIRMA"], fila["ID_ENTIDAD"]) == \
        ("CONFIRMAR_DISPOSITIVOS", KINE, "KU1", "1")


@con_bases
def test_desegresar_reintento_reparador(pedir, sesion, unidad):
    """La cama ya volvió (una llamada anterior se cortó a medias) y la fila de archivo sigue: se completa sin tocar la
    cama y sin duplicar la evolución."""
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-10-Dia", "ID_CAMA": "1", "PATIENT_ID": "pid-inventado-1",
                                  "TURNO_KEY": "2026-12-10-Dia"})
    alta = pedir("DAR_ALTA", {"idCama": "1", "motivoEgreso": "Alta"}, token=sesion)["data"]["idArchivo"]
    archivo = repo.buscar("ARCHIVO_PACIENTES", "ID_ARCHIVO", alta)
    assert pedir("DESEGRESAR", {"idArchivo": alta, "motivo": "Motivo inventado"}, token=sesion)["ok"]
    repo.insertar("ARCHIVO_PACIENTES", archivo)   # el corte: la fila de archivo no alcanzó a borrarse
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"),
                       {**repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1"), "DIAGNOSTICO": "Editado después"})
    r = pedir("DESEGRESAR", {"idArchivo": alta, "motivo": "Motivo inventado"}, token=sesion)
    assert r["data"]["reparado"] is True and r["data"]["evolucionesRestauradas"] == 0
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["DIAGNOSTICO"] == "Editado después"
    assert repo.buscar("ARCHIVO_PACIENTES", "ID_ARCHIVO", alta) is None
    assert [e["ID_EVOLUCION"] for e in repo.leer("EVOLUCIONES")] == ["CAMA_1_2026-12-10-Dia"]
