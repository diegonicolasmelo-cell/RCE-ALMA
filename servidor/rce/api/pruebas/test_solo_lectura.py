"""Interruptor de solo lectura (RCE_SOLO_LECTURA; diseño 7.1, paso 2; bloque 4a). Recorre TODAS las acciones: las
de escritura responden SOLO_LECTURA sin escribir; las lecturas atienden y no cambian ningún dato clínico (solo el
registro de accesos y AUDIT_LOG, que no son datos clínicos). Todo inventado."""
import hashlib
import json

import pytest
from django.apps import apps
from django.db import connections

from rce import esquema
from rce.api import registro, solo_lectura
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import repo

# Lo que una lectura sí puede escribir: el registro de accesos (6.3), AUDIT_LOG (GENERAR_REM) y el candado.
NO_CLINICAS = {"rce_x_registro_acceso", "rce_x_candado", esquema.hoja("AUDIT_LOG").tabla}


def _foto() -> dict:
    """{tabla: huella del contenido} de toda la base clínica."""
    salida = {}
    conexion = connections[ALIAS]
    for modelo in apps.get_app_config("rce").get_models():
        tabla = modelo._meta.db_table
        if tabla in NO_CLINICAS:
            continue
        with conexion.cursor() as c:
            c.execute(f"SELECT * FROM {conexion.ops.quote_name(tabla)}")
            salida[tabla] = hashlib.sha256(json.dumps(sorted(map(repr, c.fetchall()))).encode()).hexdigest()
    return salida


@pytest.fixture
def unidad(db):
    for i in range(1, 4):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1", "FECHA_INGRESO": "2026-12-01",
        "NOMBRE": "Paciente Inventado", "VIA_AEREA": "Natural", "SOPORTE": "Ambiente"})


# Datos que harían escribir a cada acción si el interruptor no la cortara (los que no están, van vacíos).
DATOS = {
    "GUARDAR_EVOLUCION": {"ID_CAMA": "1", "TURNO_KEY": "2026-12-10-Dia", "PLAN_FIRMA_KINE": "KU1",
                          "PLAN_NOTA_TURNO": "Nota inventada"},
    "SET_BANNER": {"clave": "BANNER_1", "valor": "x"}, "AGREGAR_FASE": {"nombre": "Fase inventada"},
    "AGREGAR_HITO": {"idCama": "1", "tipo": "OTRO", "detalle": "hito inventado"},
    "ANEXAR_EVENTO": {"idCama": "1", "patientId": "pid-inventado-1", "turnoKey": "2026-12-10-Dia", "tipo": "otro",
                      "detalle": "evento inventado"},
    "EVAL_REGISTRAR": {"idCama": "1", "escala": "MRC", "total": "40"},
    "EPISODIO_ESCALA": {"idCama": "1", "escala": "ECF", "valor": "3"},
    "GUARDAR_SUGERENCIA": {"texto": "sugerencia inventada"},
    "GUARDAR_METAS": {"idCama": "1", "metas": "metas inventadas"},
    "DAR_ALTA": {"idCama": "1", "destino": "Sala"}, "LIMPIAR_CAMA": {"idCama": "1"},
    "INGRESAR_PACIENTE": {"idCama": "2", "nombre": "Otro Inventado"},
    "GUARDAR_STOCK": {"nombre": "Insumo inventado", "cantidad": 3},
    "GUARDAR_VENTILADOR": {"nombre": "VM inventado", "serie": "S-1"},
    "COORD_AVISO": {"titulo": "aviso", "detalle": "aviso inventado"},
}


def test_toda_accion_declarada_es_lectura_o_escritura_y_las_lecturas_existen():
    """Revisión del PR #64 (M2): cada acción de FAMILIAS está en exactamente una de LECTURAS o ESCRITURAS, y ninguna
    lista nombra una acción que api.gs no tiene. Una acción nueva (también una GET_* nueva) hace fallar esta prueba
    hasta que alguien la clasifique."""
    todas = {n for _, nombres in registro.FAMILIAS.values() for n in nombres}
    sin_clasificar = todas - solo_lectura.LECTURAS - solo_lectura.ESCRITURAS
    assert not sin_clasificar, f"Clasifica en rce/api/solo_lectura.py: {sorted(sin_clasificar)}"
    assert not (solo_lectura.LECTURAS & solo_lectura.ESCRITURAS)
    assert solo_lectura.LECTURAS | solo_lectura.ESCRITURAS == todas
    assert len(solo_lectura.LECTURAS_GET) == 43 and len(solo_lectura.LECTURAS) == 43 + len(solo_lectura.LECTURAS_NO_GET)
    assert {"GUARDAR_EVOLUCION", "ANEXAR_EVENTO", "EVAL_REGISTRAR", "SET_BANNER", "COORD_PIN_RESTABLECER",
            "GSA_PEGAR", "INGRESAR_PACIENTE"} <= solo_lectura.ESCRITURAS
    # Las retiradas por Diego (7.29: importación de gases por PDF) no están en ninguna lista.
    assert not set(registro.RETIRADAS) & (solo_lectura.LECTURAS | solo_lectura.ESCRITURAS)


@pytest.mark.parametrize("accion", ["GET_ACCION_NUEVA_DE_DIEGO", "GET_", "get_boot", "ACCION_NUEVA", "", None, 3])
def test_una_accion_sin_clasificar_se_corta_aunque_empiece_con_get(accion, settings):
    settings.RCE_SOLO_LECTURA = True
    assert solo_lectura.es_lectura(accion) is False
    assert solo_lectura.corta_pantalla(accion) == solo_lectura.respuesta()


@con_bases
@pytest.mark.parametrize("accion", sorted(registro.portadas()))
def test_con_el_interruptor_ninguna_accion_escribe(accion, pedir, sesion, unidad, settings):
    settings.RCE_SOLO_LECTURA = True
    antes = _foto()
    r = pedir(accion, DATOS.get(accion, {}), token=sesion)
    if solo_lectura.es_lectura(accion):
        assert r.get("codigo") != "SOLO_LECTURA", r
    else:
        assert r == solo_lectura.respuesta(), (accion, r)
    assert _foto() == antes, accion


@con_bases
def test_sin_el_interruptor_la_escritura_entra(pedir, sesion, unidad, settings):
    settings.RCE_SOLO_LECTURA = False
    r = pedir("GUARDAR_EVOLUCION", DATOS["GUARDAR_EVOLUCION"], token=sesion)
    assert r["ok"] is True, r
    settings.RCE_SOLO_LECTURA = True
    r = pedir("GUARDAR_EVOLUCION", {**DATOS["GUARDAR_EVOLUCION"], "TURNO_KEY": "2026-12-10-Noche"}, token=sesion)
    assert r["codigo"] == "SOLO_LECTURA" and len(repo.leer("EVOLUCIONES")) == 1


@con_bases
def test_get_boot_no_anota_la_version_vista(pedir, sesion, unidad, settings):
    settings.RCE_SOLO_LECTURA = True
    r = pedir("GET_BOOT", {"fecha": "2026-12-10", "version": "7.18-ctaf-sin-vol-min"}, token=sesion)
    assert r["ok"] is True and repo.leer("NOTIFICACIONES") == []


@con_bases
@pytest.mark.parametrize("accion", sorted(registro.RETIRADAS))
def test_con_el_interruptor_las_retiradas_se_cortan_sin_escribir(accion, pedir, sesion, unidad, settings):
    """Antes: el importador de gases (POST /rce/gases) respondía SOLO_LECTURA. Retirado (Diego 7.29), sus cuatro
    acciones no son lectura: con el interruptor se cortan como cualquier acción sin clasificar."""
    settings.RCE_SOLO_LECTURA = True
    antes = _foto()
    assert pedir(accion, {"idGsa": "gsa_inventado_1", "idCama": "1"}, token=sesion) == solo_lectura.respuesta()
    assert _foto() == antes
