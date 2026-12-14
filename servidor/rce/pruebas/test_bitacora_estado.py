"""`/salud` avisa si la bitácora no se puede escribir (nadie puede guardar) y se recupera solo. Todo inventado."""
import pytest
from django.core.cache import cache
from django.db import OperationalError, connections

from movil import auditoria as auditoria_movil
from rce.api.pruebas.test_bitacora_junto_al_cambio import bitacora_rota, falla_al_insertar
from rce.api.pruebas.test_despachador import AHORA, con_bases
from rce.enrutador import ALIAS
from rce.logica import auditoria, bitacora_estado, repo, repuesto
from rce.models import BitacoraRepuesto, RegistroAcceso


@pytest.fixture(autouse=True)
def reloj(monkeypatch):
    """El reloj de la caché de resultados, que la prueba adelanta."""
    cache.clear()
    hora = [1000.0]
    monkeypatch.setattr(bitacora_estado, "_reloj", lambda: hora[0], raising=False)
    yield hora
    cache.clear()


def salud(client):
    r = client.get("/salud")
    return r.status_code, r.json()["ok"], r.json()["bitacora"]


BIEN, MAL = (200, True, "ok"), (503, False, "falla")
CON_REPUESTO, SIN_REPUESTO = (200, True, "repuesto"), (200, True, "sin_repuesto")
POR_TRASPASAR = (200, True, "por_traspasar")


@con_bases
@pytest.mark.parametrize("hoja", ["AUDIT_LOG", "MOVIL_AUDITORIA"])
def test_con_el_repuesto_se_puede_guardar_y_se_ve_hasta_que_todo_volvio(client, reloj, hoja):
    with bitacora_rota((hoja,), con_repuesto=True):
        assert salud(client) == CON_REPUESTO
        auditoria.auditar(AHORA, accion="X")
        auditoria_movil.registrar(AHORA, "", "x", "", obligatoria=True)
    reloj[0] += 61
    assert salud(client) == POR_TRASPASAR   # la normal ya anda, pero queda una línea por devolver
    reloj[0] += 61
    with bitacora_rota((hoja,), con_repuesto=True):
        assert salud(client) == CON_REPUESTO   # lo que espera no tapa que la normal se volvió a romper
    repuesto.traspasar(AHORA)
    reloj[0] += 61
    assert salud(client) == BIEN
    assert len(repo.leer("AUDIT_LOG")) == len(repo.leer("MOVIL_AUDITORIA")) == 1   # las de prueba se deshacen
    assert not BitacoraRepuesto.objects.using(ALIAS).exists()


@con_bases
def test_con_el_registro_de_accesos_roto_tambien(client):
    with falla_al_insertar(RegistroAcceso._meta.db_table, 9, OperationalError("tabla rota")):
        assert salud(client) == CON_REPUESTO


@con_bases
def test_el_repuesto_roto_se_avisa_aunque_hoy_se_pueda_guardar(client):
    with falla_al_insertar(BitacoraRepuesto._meta.db_table, 9, OperationalError("tabla rota")):
        assert salud(client) == SIN_REPUESTO


@con_bases
@pytest.mark.parametrize("hoja", ["AUDIT_LOG", "MOVIL_AUDITORIA"])
def test_se_ve_sin_que_nadie_haya_guardado_y_se_recupera(client, reloj, hoja):
    assert salud(client) == BIEN
    reloj[0] += 61
    with bitacora_rota((hoja,)):
        assert salud(client) == MAL
        reloj[0] += 61
        assert salud(client) == MAL
    reloj[0] += 61
    assert salud(client) == BIEN
    assert repo.leer("AUDIT_LOG") == repo.leer("MOVIL_AUDITORIA") == []   # la prueba se deshace


@con_bases
def test_tambien_el_registro_de_accesos(client, reloj):
    with (falla_al_insertar(RegistroAcceso._meta.db_table, 9, OperationalError("tabla rota")),
          falla_al_insertar(BitacoraRepuesto._meta.db_table, 9, OperationalError("tabla rota"))):
        assert salud(client) == MAL


@con_bases
def test_ninguna_base_se_deja_escribir(client):
    """Disco lleno o base en solo lectura: no hay dónde dejar una marca, y aun así se ve."""
    def solo_lectura(execute, sql, params, many, context):
        if sql.split()[0] in ("INSERT", "UPDATE", "DELETE", "REPLACE"):
            raise OperationalError(1290, "The MariaDB server is running with the --read-only option")
        return execute(sql, params, many, context)

    with connections[ALIAS].execute_wrapper(solo_lectura), connections["default"].execute_wrapper(solo_lectura):
        assert salud(client) == MAL


@con_bases
def test_muchas_consultas_una_sola_prueba_por_minuto(client, reloj, monkeypatch):
    real, pruebas = bitacora_estado._probar, []
    monkeypatch.setattr(bitacora_estado, "_probar", lambda a: pruebas.append(1) or real(a))
    assert [salud(client) for _ in range(5)] == [BIEN] * 5 and len(pruebas) == 1
    reloj[0] += 61
    salud(client)
    assert len(pruebas) == 2


@con_bases
def test_un_choque_de_candado_no_es_una_falla_salvo_que_dure(client, reloj):
    choque = OperationalError(1205, "Lock wait timeout exceeded")
    with bitacora_rota(error=choque):
        assert salud(client) == (200, True, None)   # un proceso recién partido no sabe: no dice «ok»
        reloj[0] += 61
        assert salud(client) == (200, True, None)
        reloj[0] += 121   # tres minutos seguidos sin poder: tampoco puede nadie más
        assert salud(client) == MAL
    reloj[0] += 61
    assert salud(client) == BIEN
    reloj[0] += 61
    with bitacora_rota(error=choque):   # la cuenta empieza de nuevo
        assert salud(client) == BIEN


@con_bases
def test_sin_base_clinica_no_opina(client, monkeypatch):
    monkeypatch.setattr(bitacora_estado, "hay_base", lambda: False)
    assert salud(client) == (200, True, None)
