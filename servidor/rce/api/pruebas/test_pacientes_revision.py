"""Arreglos de la revisión de seguridad del PR #48 (familia 2c), uno por punto. Todo inventado (@inventado.test).

1. Identidad cifrada en reposo al auditar y archivar (AUDIT_LOG.RESUMEN, ARCHIVO_PACIENTES.DESEGRESO_JSON), con las
   mismas respuestas.
2. GUARDAR_METAS bajo candado.
3. Topes en los alias, en lo anidado y tipos de texto.
4. GET_ARCHIVADOS filtra y limita sin bajar la tabla entera."""
import importlib
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from django.apps import apps as apps_vivas
from django.db import connections

from rce import esquema, identidad
from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import auditoria, candado, pacientes, repo
from rce.models import modelo

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
NOMBRE = "Nombre Secreto Inventado"
COD_HOSP = "HOSP-SECRETO-77"


def _crudo(hoja: str, columna: str) -> str:
    """La columna tal como está en la base (SQL directo, sin descifrar)."""
    conexion = connections[ALIAS]
    with conexion.cursor() as c:
        c.execute(f"SELECT {conexion.ops.quote_name(columna)}, x_crudo FROM "
                  f"{conexion.ops.quote_name(esquema.hoja(hoja).tabla)}")
        return json.dumps(c.fetchall(), default=str, ensure_ascii=False)


@pytest.fixture
def unidad(db):
    for i in range(1, 5):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1", "NOMBRE": NOMBRE, "RUT": "12.345.678-5",
        "COD_PACIENTE": "011226Nsecretoi70", "COD_HOSPITAL": COD_HOSP, "DIAGNOSTICO": "Diagnóstico secreto inventado",
        "FECHA_INGRESO": "2026-12-01"})


# --- 1. Identidad cifrada al auditar y archivar ----------------------------------------------------------------------

@con_bases
def test_resumen_de_auditoria_cifrado_y_se_lee_igual(unidad):
    auditoria.auditar(AHORA, accion="PRUEBA", resumen=f"corrige nombre «{NOMBRE}» → «Otro»")
    assert NOMBRE not in _crudo("AUDIT_LOG", "RESUMEN")
    assert repo.leer("AUDIT_LOG")[-1]["RESUMEN"] == f"corrige nombre «{NOMBRE}» → «Otro»"


@con_bases
def test_limpiar_cama_no_deja_el_nombre_en_claro(pedir, sesion, unidad):
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "CAMA_1_2026-12-10-Dia", "ID_CAMA": "1",
                                  "PATIENT_ID": "pid-inventado-1", "TURNO_KEY": "2026-12-10-Dia"})
    assert pedir("LIMPIAR_CAMA", {"idCama": "1"}, token=sesion)["ok"]
    archiva = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "LIMPIAR_CAMA_ARCHIVA"]
    assert NOMBRE not in archiva[0]["RESUMEN"] and archiva[0]["PATIENT_ID"] in archiva[0]["RESUMEN"]   # Diego, el nombre
    assert archiva[0]["RESUMEN"] not in _crudo("AUDIT_LOG", "RESUMEN")   # y cifrado en la base


@con_bases
def test_alta_y_desegreso_no_dejan_identidad_en_claro(pedir, sesion, unidad):
    alta = pedir("DAR_ALTA", {"idCama": "1", "motivoEgreso": "Alta", "observaciones": "Observación secreta inventada"},
                 token=sesion)["data"]["idArchivo"]
    foto = json.loads(repo.buscar("ARCHIVO_PACIENTES", "ID_ARCHIVO", alta)["DESEGRESO_JSON"])
    assert foto["cama"]["COD_HOSPITAL"] == COD_HOSP                       # la foto sigue completa al leerla
    assert COD_HOSP not in _crudo("ARCHIVO_PACIENTES", "DESEGRESO_JSON")  # pero en la base va cifrada
    assert pedir("GET_ARCHIVADOS", {"limite": 5}, token=sesion)["data"][0]["deshacible"] is True
    assert pedir("DESEGRESAR", {"idArchivo": alta, "motivo": "Motivo inventado"}, token=sesion)["ok"]
    respaldo = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "DESEGRESO_RESPALDO"][0]["RESUMEN"]
    assert "011226Nsecretoi70" in respaldo and "Observación secreta" in respaldo
    crudo = _crudo("AUDIT_LOG", "RESUMEN")
    for secreto in ("011226Nsecretoi70", "Diagnóstico secreto", "Observación secreta", COD_HOSP, NOMBRE):
        assert secreto not in crudo, secreto
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")["COD_HOSPITAL"] == COD_HOSP


@con_bases
def test_migracion_cifra_lo_que_estaba_en_claro_y_es_repetible(unidad):
    migracion = importlib.import_module("rce.migrations.0005_cifrar_resumen_y_desegreso")
    repo.insertar("AUDIT_LOG", {"ID": "AUD-1", "ACCION": "X", "RESUMEN": "x"})
    repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "ARC-1", "DESEGRESO_JSON": "x"})
    repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "ARC-2"})
    # Como quedaban antes de la 0005: RESUMEN en claro y DESEGRESO_JSON como lo escribía un JSONField (con espacios).
    modelo("AUDIT_LOG").objects.using(ALIAS).update(RESUMEN=f"de {NOMBRE}")
    modelo("ARCHIVO_PACIENTES").objects.using(ALIAS).filter(ID_ARCHIVO="ARC-1").update(
        DESEGRESO_JSON=json.dumps({"v": 1, "cama": {"COD_HOSPITAL": COD_HOSP}}))
    editor = SimpleNamespace(connection=connections[ALIAS])
    for _ in range(2):   # repetible: lo ya cifrado no se vuelve a cifrar
        migracion.cifrar(apps_vivas, editor)
        assert NOMBRE not in _crudo("AUDIT_LOG", "RESUMEN")
        assert COD_HOSP not in _crudo("ARCHIVO_PACIENTES", "DESEGRESO_JSON")
        assert repo.leer("AUDIT_LOG")[0]["RESUMEN"] == f"de {NOMBRE}"
        assert repo.buscar("ARCHIVO_PACIENTES", "ID_ARCHIVO", "ARC-1")["DESEGRESO_JSON"] == \
            '{"v":1,"cama":{"COD_HOSPITAL":"HOSP-SECRETO-77"}}'
        assert "DESEGRESO_JSON" not in repo.buscar("ARCHIVO_PACIENTES", "ID_ARCHIVO", "ARC-2")


def test_las_columnas_nuevas_estan_en_identidad():
    assert esquema.hoja("AUDIT_LOG").columna("RESUMEN").identidad
    assert esquema.hoja("ARCHIVO_PACIENTES").columna("DESEGRESO_JSON").identidad
    assert identidad.cifrar("x").startswith("gAAAAA")   # lo que la migración reconoce como ya cifrado


# --- 2. GUARDAR_METAS bajo candado ----------------------------------------------------------------------------------

@con_bases
def test_guardar_metas_con_candado_ocupado_no_escribe(pedir, sesion, unidad, monkeypatch):
    antes = repo.leer("CAMAS_ESTADO")

    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    assert pedir("GUARDAR_METAS", {"idCama": "1", "metas": {"fase": "Weaning"}}, token=sesion)["codigo"] == \
        "LOCK_TIMEOUT"
    assert repo.leer("CAMAS_ESTADO") == antes


@con_bases
def test_guardar_metas_toma_el_candado(pedir, sesion, unidad, monkeypatch):
    tomados = []
    real = candado.bajo_candado

    def espia(nombre, espera_s=30):
        tomados.append(nombre)
        return real(nombre, espera_s)

    monkeypatch.setattr(candado, "bajo_candado", espia)
    assert pedir("GUARDAR_METAS", {"idCama": "1", "metas": {}}, token=sesion)["ok"]
    assert tomados == ["movil"]


# --- 3. Topes: alias, anidados y tipos ------------------------------------------------------------------------------

@pytest.mark.parametrize("accion, datos, error", [
    ("INGRESAR_PACIENTE", {"ID_CAMA": "3", "NOMBRE": "x" * 151, "firmaKine": "KU1"},
     "El campo «NOMBRE» pasa de 150 caracteres."),
    ("INGRESAR_PACIENTE", {"idCama": "3", "PAC_NOMBRE": "x" * 151, "firmaKine": "KU1"},
     "El campo «PAC_NOMBRE» pasa de 150 caracteres."),
    ("INGRESAR_PACIENTE", {"ID_CAMA": "3" * 21, "nombre": "Inventado", "firmaKine": "KU1"},
     "El campo «ID_CAMA» pasa de 20 caracteres."),
    ("INGRESAR_PACIENTE", {"idCama": "3", "nombre": 12345, "firmaKine": "KU1"}, "El campo «nombre» debe ser texto."),
    ("INGRESAR_PACIENTE", {"idCama": "3", "nombre": "Inventado", "firmaKine": "KU1", "diagnostico": ["a"]},
     "El campo «diagnostico» debe ser texto."),
    ("GUARDAR_IDENTIFICACION", {"idCama": {"x": 1}, "nombre": "Inventado"}, "El campo «idCama» debe ser texto o número."),
    ("LIMPIAR_CAMA", {"idCama": True}, "El campo «idCama» debe ser texto o número."),
    ("GET_BUSCAR_PACIENTE", {"q": 5}, "El campo «q» debe ser texto."),
    ("GUARDAR_METAS", {"idCama": "1", "metas": {"nota": "m" * 2001}}, "El campo «metas» trae un texto demasiado largo."),
    ("GUARDAR_METAS", {"idCama": "1", "metas": {"lista": [["m" * 2001]]}},
     "El campo «metas» trae un texto demasiado largo."),
])
@con_bases
def test_topes_y_tipos_se_rechazan_sin_escribir(pedir, sesion, unidad, accion, datos, error):
    antes = repo.leer("CAMAS_ESTADO")
    assert pedir(accion, datos, token=sesion) == {"ok": False, "codigo": "VALIDACION", "error": error}
    assert repo.leer("CAMAS_ESTADO") == antes


@con_bases
def test_anidado_demasiado_hondo_se_rechaza(pedir, sesion, unidad):
    hondo = "x"
    for _ in range(25):
        hondo = {"a": hondo}
    r = pedir("GUARDAR_METAS", {"idCama": "1", "metas": hondo}, token=sesion)
    assert r["codigo"] == "VALIDACION" and "hondo" in r["error"]


@con_bases
def test_id_de_cama_numerico_sigue_valiendo(pedir, sesion, unidad):
    assert pedir("GET_CAMA", {"idCama": 1}, token=sesion)["ok"]
    assert pedir("CONFIRMAR_DISPOSITIVOS", {"idCama": 1}, token=sesion)["ok"]


# --- 4. GET_ARCHIVADOS filtra y limita en la consulta ---------------------------------------------------------------

@pytest.fixture
def archivo(db):
    for i in range(1, 41):
        repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": f"ARC-{i:02d}", "PATIENT_ID": f"pid-inventado-{i}",
                                            "NOMBRE": f"Archivado Inventado {i}", "DIAGNOSTICO": "EPOC" if i % 2 else "Sepsis",
                                            "FECHA_EGRESO": f"2026-{(i - 1) // 28 + 10:02d}-{(i - 1) % 28 + 1:02d}"})


@con_bases
def test_archivados_con_limite_baja_solo_lo_que_responde(archivo, monkeypatch):
    bajadas, leidas = [], []
    real_filas, real_leer = repo.leer_filas, repo.leer
    monkeypatch.setattr(repo, "leer_filas", lambda h, f: bajadas.append(len(set(f))) or real_filas(h, f))
    monkeypatch.setattr(repo, "leer", lambda h: leidas.append(h) or real_leer(h))
    r = pacientes.obtener_archivados({"limite": 3}, ahora=AHORA)
    assert [x["id"] for x in r["data"]] == ["ARC-40", "ARC-39", "ARC-38"]
    assert bajadas == [3] and "ARCHIVO_PACIENTES" not in leidas


@con_bases
def test_archivados_filtran_las_fechas_en_la_base(archivo, monkeypatch):
    vistas = []
    real = repo.leer_columnas

    def espia(hoja, nombres, **kw):
        filas = real(hoja, nombres, **kw)
        vistas.append(len(filas))
        return filas

    monkeypatch.setattr(repo, "leer_columnas", espia)
    r = pacientes.obtener_archivados({"desde": "2026-11-01", "hasta": "2026-11-05", "q": "sepsis"}, ahora=AHORA)
    assert [(x["id"], x["fEgreso"], x["diagnostico"]) for x in r["data"]] == [
        ("ARC-32", "2026-11-04", "Sepsis"), ("ARC-30", "2026-11-02", "Sepsis")]
    assert vistas == [5, 5]   # solo los egresos en rango, no los 40


@con_bases
def test_archivados_sin_limite_responden_todo_como_diego(archivo):
    r = pacientes.obtener_archivados({}, ahora=AHORA)
    assert len(r["data"]) == 40 and r["data"][0]["id"] == "ARC-40" and r["data"][-1]["id"] == "ARC-01"
