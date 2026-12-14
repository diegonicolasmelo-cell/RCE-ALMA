"""Pruebas de rce.logica: repo (filas ⇄ celdas), config, propiedades, candado y AUDIT_LOG. Datos inventados."""
from datetime import datetime, timezone

import pytest
from django.db import OperationalError

from rce import esquema, identidad
from rce.enrutador import ALIAS
from rce.logica import auditoria, candado, config, ids, indivisible, repo, repuesto
from rce.models import PropiedadScript, modelo
from rce.pruebas.conftest import con_base
from rce.traslado.filas import celdas_de

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)


@con_base
def test_ida_y_vuelta_con_identidad_cifrada():
    celdas = {"ID_CAMA": "UCI-03", "OCUPADA": True, "PATIENT_ID": "pid-inventado-0001",
              "NOMBRE": "Paciente Inventado Uno", "RUT": "99.990.001-K", "EDAD": 70, "SEXO": "F", "TALLA_CM": 165.5}
    fila = repo.insertar("CAMAS_ESTADO", celdas)
    assert fila == 3  # CAMAS_ESTADO trae 2 filas de encabezado
    objeto = modelo("CAMAS_ESTADO").objects.using(ALIAS).get(fila=fila)
    assert objeto.NOMBRE != "Paciente Inventado Uno" and identidad.descifrar(objeto.NOMBRE) == "Paciente Inventado Uno"
    assert objeto.x_huella_rut == identidad.huella_rut("99990001K")
    assert celdas_de(esquema.hoja("CAMAS_ESTADO"), objeto) == celdas
    assert repo.leer("CAMAS_ESTADO") == [celdas]


@con_base
def test_ida_y_vuelta_de_celdas_fuera_de_tipo_y_columnas_desconocidas():
    celdas = {"id": 7, "episodioId": "ep-1", "registradoEn": "2026-12-10 10:00", "json": '{"b":1, "a":2}',
              "columnaInventada": "x"}
    repo.insertar("MOVIL_CONTROLES", celdas)
    assert repo.leer("MOVIL_CONTROLES") == [celdas]
    assert repo.columna("MOVIL_CONTROLES", "id") == [(2, 7)]


@con_base
def test_buscar_actualizar_upsert_y_borrar():
    repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
    repo.insertar("CONFIG", {"CLAVE": " A ", "VALOR": "2"})
    repo.insertar("CONFIG", {"CLAVE": 5, "VALOR": "3"})
    assert repo.buscar("CONFIG", "CLAVE", "A") == {"CLAVE": "A", "VALOR": "1"}  # gana la primera
    assert repo.buscar("CONFIG", "CLAVE", "5") == {"CLAVE": 5, "VALOR": "3"}    # String(celda) === String(valor)
    assert repo.buscar("CONFIG", "CLAVE", "Z") is None
    assert repo.actualizar("CONFIG", "CLAVE", "A", {"VALOR": None, "NO_EXISTE": "x"}) is True
    assert repo.buscar("CONFIG", "CLAVE", "A") == {"CLAVE": "A"}
    assert repo.actualizar("CONFIG", "CLAVE", "Z", {"VALOR": "9"}) is False
    assert repo.upsert("CONFIG", "CLAVE", {"CLAVE": "B", "VALOR": "4"}) == "crear"
    assert repo.upsert("CONFIG", "CLAVE", {"CLAVE": "B"}) == "actualizar"
    assert repo.buscar("CONFIG", "CLAVE", "B") == {"CLAVE": "B"}
    assert repo.borrar("CONFIG", "CLAVE", "A") == 2
    assert [c["CLAVE"] for c in repo.leer("CONFIG")] == [5, "B"]
    assert repo.insertar("CONFIG", {"CLAVE": "C"}) == 6  # sigue después de la última, sin reutilizar números


@con_base
def test_config_con_valores_por_defecto_y_de_la_hoja():
    assert config.valor("TURNO_DIA_INICIO") == "9"
    assert config.valor("KAPTUS_ENLACE_ACTIVO") == "FALSE"
    assert config.valor("NO_EXISTE") == ""
    assert config.valor("NO_EXISTE", "x") == "x"
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": ""})       # vacío no cuenta
    repo.insertar("CONFIG", {"CLAVE": " KAPTUS_ENLACE_ACTIVO", "VALOR": " TRUE "})
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": "FALSE"})  # gana la primera con valor
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": 20})
    assert config.valor("KAPTUS_ENLACE_ACTIVO") == "TRUE"
    assert config.valor("NUM_CAMAS") == "20"


@pytest.mark.parametrize("v, esperado", [
    (True, True), (1, True), ("si", True), (" Sí ", True), ("yes", True), ("TRUE", True), ("1", True),
    (False, False), (0, False), ("no", False), ("", False), (None, False), (2, False),
])
def test_es_verdadero(v, esperado):
    assert config.es_verdadero(v) is esperado


@con_base
def test_propiedades_protegidas():
    assert config.propiedad("MOVIL_DATOS_EPOCA") is None
    config.fijar_propiedad("MOVIL_DATOS_EPOCA", "2026-12-10T15:00:00.000Z", AHORA)
    config.fijar_propiedad("ASIG_TURNO_2026-12-10-Dia", "{}", AHORA)
    assert config.propiedad("MOVIL_DATOS_EPOCA") == "2026-12-10T15:00:00.000Z"
    assert PropiedadScript.objects.using(ALIAS).get(clave="MOVIL_DATOS_EPOCA").actualizado == AHORA
    assert config.propiedades_con_prefijo("ASIG_TURNO_") == {"ASIG_TURNO_2026-12-10-Dia": "{}"}
    config.borrar_propiedad("MOVIL_DATOS_EPOCA")
    assert config.propiedad("MOVIL_DATOS_EPOCA") is None


@con_base
def test_propiedades_no_guardan_llaves():
    for clave in ("KAPTUS_SERVIDOR_TOKEN", "MOVIL_PIN_PEPPER", "MOVIL_APP_TOKEN_HASH"):
        with pytest.raises(ValueError):
            config.fijar_propiedad(clave, "llave-inventada", AHORA)
    assert not PropiedadScript.objects.using(ALIAS).exists()


@con_base
def test_candado_confirma_o_deshace_todo():
    with candado.bajo_candado("prueba", 5):
        repo.insertar("CONFIG", {"CLAVE": "A"})
    with pytest.raises(RuntimeError):
        with candado.bajo_candado("prueba", 5):
            repo.insertar("CONFIG", {"CLAVE": "B"})
            raise RuntimeError("falla a medio camino")
    assert [c["CLAVE"] for c in repo.leer("CONFIG")] == ["A"]


@con_base
def test_candado_ocupado(monkeypatch):
    def bloqueado(nombre, espera_s):
        raise OperationalError("database is locked")

    monkeypatch.setattr(candado, "_tomar", bloqueado)
    with pytest.raises(candado.Ocupado):
        with candado.bajo_candado("prueba", 1):
            pass


@con_base
def test_auditar_escribe_audit_log():
    ids.fijar(ids.Secuencia())
    try:
        auditoria.auditar(AHORA, email="kine@inventado.test", firma="KIN", accion="KAPTUS_ENLACE", resumen="2 ítems")
    finally:
        ids.fijar(None)
    assert repo.leer("AUDIT_LOG") == [{
        "ID": f"AUD_{int(AHORA.timestamp() * 1000)}_00001", "TIMESTAMP": "2026-12-10 12:00:00",
        "USUARIO_EMAIL": "kine@inventado.test", "FIRMA": "KIN", "ACCION": "KAPTUS_ENLACE", "RESUMEN": "2 ítems",
    }]


@con_base
def test_auditar_es_obligatoria_salvo_que_se_pida_tolerante(monkeypatch, caplog):
    def falla(*a, **k):
        raise OperationalError("tabla rota")

    monkeypatch.setattr(repo, "insertar", falla)
    monkeypatch.setattr(repuesto, "guardar", falla)
    with pytest.raises(indivisible.BitacoraFallo):
        auditoria.auditar(AHORA, accion="X")
    assert "OperationalError" in caplog.text and "tabla rota" not in caplog.text
    auditoria.auditar(AHORA, accion="X", tolerante=True)
