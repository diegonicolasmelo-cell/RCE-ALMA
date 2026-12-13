"""`/salud` avisa si la bitácora no se puede escribir (nadie puede guardar) y se recupera solo. Todo inventado."""
import pytest
from django.core.cache import cache
from django.db import OperationalError, connections

from rce.api.pruebas.test_bitacora_junto_al_cambio import bitacora_rota, falla_al_insertar
from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import bitacora_estado, repo
from rce.models import RegistroAcceso
from tens.servicio import config


@pytest.fixture(autouse=True)
def sin_memoria(monkeypatch):
    cache.clear()
    monkeypatch.setattr(bitacora_estado, "SEGUNDOS_ENTRE_PRUEBAS", 0)
    yield
    cache.clear()


def salud(client):
    r = client.get("/salud")
    return r.status_code, r.json()["ok"], r.json()["bitacora"]


def guardar(pedir, sesion):
    return pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)["ok"]


@con_bases
def test_se_ve_mientras_dura_y_se_recupera_sin_que_nadie_guarde(client, pedir, sesion):
    assert salud(client) == (200, True, "ok")
    with bitacora_rota():
        assert guardar(pedir, sesion) is False
        assert salud(client) == (503, False, "falla")
        assert salud(client) == (503, False, "falla")
    assert salud(client) == (200, True, "ok")
    assert repo.leer("AUDIT_LOG") == repo.leer("MOVIL_AUDITORIA") == []   # la prueba se deshace
    assert not config.prop(bitacora_estado.MARCA)


@con_bases
def test_una_falla_de_paso_no_da_alarma(client, pedir, sesion):
    with bitacora_rota():
        assert guardar(pedir, sesion) is False
    assert salud(client) == (200, True, "ok")


@con_bases
def test_en_las_claves_la_marca_sobrevive_al_deshacer(client, pedir, sesion, monkeypatch):
    """La marca vive en la base de la clave: no puede irse con la transacción que se deshace."""
    from django.db import transaction

    from rce.api import registro
    from rce.logica import auditoria

    def hacer(datos, ctx, ahora):
        with transaction.atomic():
            auditoria.auditar(ahora, accion="X")
        return {"ok": True}

    real = registro.buscar("COORD_RESTABLECER")
    monkeypatch.setitem(registro._PORTADAS, "COORD_RESTABLECER", registro.Accion(real.nombre, real.familia, hacer))
    with bitacora_rota():
        assert pedir("COORD_RESTABLECER", {}, token=sesion)["ok"] is False
    assert config.prop(bitacora_estado.MARCA)


@con_bases
def test_tambien_el_registro_de_accesos(client):
    bitacora_estado.marcar()
    with falla_al_insertar(RegistroAcceso._meta.db_table, 9, OperationalError("tabla rota")):
        assert salud(client) == (503, False, "falla")
    assert salud(client) == (200, True, "ok")


@con_bases
def test_sana_no_escribe_nada_y_rota_no_prueba_en_cada_consulta(client, monkeypatch):
    escrituras = []

    def mirar(execute, sql, params, many, context):
        if sql.split()[0] in ("INSERT", "UPDATE", "DELETE"):
            escrituras.append(sql)
        return execute(sql, params, many, context)

    with connections[ALIAS].execute_wrapper(mirar), connections["default"].execute_wrapper(mirar):
        assert salud(client) == (200, True, "ok")
    assert escrituras == []
    monkeypatch.setattr(bitacora_estado, "SEGUNDOS_ENTRE_PRUEBAS", 30)
    real, pruebas = bitacora_estado._se_puede_escribir, []
    monkeypatch.setattr(bitacora_estado, "_se_puede_escribir", lambda a: pruebas.append(1) or real(a))
    bitacora_estado.marcar()
    with bitacora_rota():
        assert [salud(client)[2] for _ in range(3)] == ["falla"] * 3
    assert len(pruebas) == 1


@con_bases
def test_si_la_tabla_no_se_puede_ni_leer_se_ve_sin_que_nadie_haya_guardado(client, monkeypatch):
    monkeypatch.setattr(bitacora_estado, "_se_puede_leer", lambda: False)
    assert salud(client) == (503, False, "falla")


@con_bases
def test_sin_base_clinica_no_opina(client, monkeypatch):
    monkeypatch.setattr(bitacora_estado, "hay_base", lambda: False)
    assert salud(client) == (200, True, None)
