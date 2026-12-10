"""Pruebas propias de la familia 2f (notificaciones, alertas y sugerencias) que la paridad no cubre: las reglas de la
casa (firma de la sesión, candado, escrituras que no se tragan el error, identidad fuera del buzón, fechas validadas)
y el registro de accesos. Todo inventado."""
import json

import pytest

from rce.api.pruebas.test_coordinacion import CLAVE, cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.acciones import notificaciones as acciones
from rce.enrutador import ALIAS
from rce.logica import notificaciones, repo, sugerencias
from rce.models import RegistroAcceso


def _accesos():
    return list(RegistroAcceso.objects.using(ALIAS).values_list("accion", "episodios"))


def _rechazo(r, codigo="VALIDACION", *trozos):
    assert r["ok"] is False and r["codigo"] == codigo, r
    for t in trozos:
        assert t in r["error"], r


@pytest.fixture
def unidad(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1",
                                   "NOMBRE": "Paciente  Inventado Uno", "COD_PACIENTE": "PIU-01",
                                   "RUT": "11.111.111-1", "FECHA_INGRESO": "2026-12-01", "SOPORTE": "VM"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "2", "OCUPADA": False, "NOMBRE": "Egresado Inventado Dos"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3",
                                   "FECHA_INGRESO": "2026-12-05", "SOPORTE": "Ambiente"})


# --- GUARDAR_SUGERENCIA / SET_SUGERENCIA_ESTADO --------------------------------------------------------------------

@con_bases
def test_sugerencia_firma_y_correo_de_la_sesion(pedir, sesion):
    r = pedir("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": " KU1 "}, token=sesion)
    assert r["ok"] is True, r
    fila = repo.leer("SUGERENCIAS")[0]
    assert (fila["FIRMA"], fila["AUTOR_EMAIL"], fila["ESTADO"]) == ("KU1", KINE, "nueva")


@con_bases
def test_sugerencia_a_nombre_de_otro(pedir, sesion):
    _rechazo(pedir("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": "OTRA"}, token=sesion), "NO_AUTORIZADO",
             "No puedes firmar como OTRA")
    assert repo.leer("SUGERENCIAS") == []


@con_bases
@pytest.mark.parametrize("datos, campo", [({"texto": 5, "firma": "KU1"}, "texto"),
                                          ({"texto": "x", "firma": ["KU1"]}, "firma"),
                                          ({"texto": "x" * 50001, "firma": "KU1"}, "texto")])
def test_sugerencia_topes(pedir, sesion, datos, campo):
    _rechazo(pedir("GUARDAR_SUGERENCIA", datos, token=sesion), "VALIDACION", campo)
    assert repo.leer("SUGERENCIAS") == []


@con_bases
def test_sugerencia_larga_se_corta_como_diego(pedir, sesion):
    assert pedir("GUARDAR_SUGERENCIA", {"texto": "😀" * 600, "firma": "KU1"}, token=sesion)["ok"]
    assert repo.leer("SUGERENCIAS")[0]["TEXTO"] == "😀" * 500   # 1000 unidades UTF-16, como slice(0, 1000)


@con_bases
def test_sugerencia_que_falla_al_escribir_no_se_traga(pedir, sesion, monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("disco inventado lleno")
    monkeypatch.setattr(repo, "insertar", falla)
    r = pedir("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": "KU1"}, token=sesion)
    assert r == {"ok": False, "error": "guardarSugerencia: RuntimeError", "codigo": "INTERNO"}


@con_bases
def test_sugerencias_escriben_bajo_candado(pedir, sesion, monkeypatch):
    vistos = []
    real = sugerencias.con_candado

    def candado(nombre, hacer):
        vistos.append(nombre)
        return real(nombre, hacer)
    monkeypatch.setattr(sugerencias, "con_candado", candado)
    r = pedir("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": "KU1"}, token=sesion)
    _rechazo(pedir("SET_SUGERENCIA_ESTADO", {"id": "SUG_no_existe", "estado": "aplicada"}, token=sesion), "VALIDACION",
             "no encontrada")
    assert pedir("SET_SUGERENCIA_ESTADO", {"id": r["data"]["id"], "estado": "aplicada", "nota": "Nota inventada"},
                 token=sesion)["ok"]
    assert vistos == ["guardarSugerencia", "setSugerenciaEstado", "setSugerenciaEstado"]
    assert (repo.leer("SUGERENCIAS")[0]["ESTADO"], repo.leer("SUGERENCIAS")[0]["NOTA_COORD"]) == ("aplicada",
                                                                                                  "Nota inventada")


@con_bases
@pytest.mark.parametrize("datos", [{"id": {"a": 1}, "estado": "nueva"}, {"id": "x", "estado": ["nueva"]},
                                   {"id": "x", "estado": "nueva", "nota": 5}, {"id": True, "estado": "nueva"}])
def test_estado_de_sugerencia_topes(pedir, sesion, datos):
    _rechazo(pedir("SET_SUGERENCIA_ESTADO", datos, token=sesion), "VALIDACION")


# --- COORD_AVISO ---------------------------------------------------------------------------------------------------

@con_bases
def test_aviso_sin_sesion_de_coordinacion(pedir, sesion, unidad):
    _rechazo(pedir("COORD_AVISO", {"texto": "Aviso inventado"}, token=sesion), "NO_AUTORIZADO")
    assert repo.leer("NOTIFICACIONES") == []


@con_bases
@pytest.mark.parametrize("texto", ["Revisar 11.111.111-1", "rut 12345678-5 pendiente", "Paciente inventado uno, cama 1",
                                   "PACIENTE   INVENTADO\nUNO", "Revisar piu-01"])
def test_aviso_con_identidad_se_rechaza(pedir, entrar, unidad, sesion, texto):
    tk = entrar()["data"]["token"]
    _rechazo(pedir("COORD_AVISO", {"token": tk, "texto": texto}, token=sesion), "VALIDACION", "Nombra la cama")
    assert repo.leer("NOTIFICACIONES") == []


@con_bases
def test_aviso_legitimo_y_nombre_de_cama_libre(pedir, entrar, unidad, sesion):
    tk = entrar()["data"]["token"]
    # el nombre que quedó en una cama libre no es de un paciente internado; «Inventado» suelto tampoco se busca
    r = pedir("COORD_AVISO", {"token": tk, "texto": "Egresado Inventado Dos: reunión inventada"}, token=sesion)
    assert r["ok"] is True, r
    fila = repo.leer("NOTIFICACIONES")[0]
    assert (fila["TIPO"], fila["AUTOR"], fila["DETALLE"]) == ("coord", "MCC", "Egresado Inventado Dos: reunión inventada")


@con_bases
def test_aviso_que_falla_al_escribir_no_se_traga(pedir, entrar, unidad, sesion, monkeypatch):
    tk = entrar()["data"]["token"]
    real = repo.insertar

    def falla(hoja, fila):
        if hoja == "NOTIFICACIONES":
            raise RuntimeError("disco inventado lleno")
        return real(hoja, fila)
    monkeypatch.setattr(repo, "insertar", falla)
    r = pedir("COORD_AVISO", {"token": tk, "texto": "Aviso inventado"}, token=sesion)
    assert r == {"ok": False, "error": "coordAviso: RuntimeError", "codigo": "INTERNO"}
    # notif_registrar sin `estricto` (los demás que avisan al buzón) sigue como Diego: no rompe a quien lo llama
    assert notificaciones.notif_registrar({"tipo": "x", "titulo": "y"}, ahora=None) is None


# --- GET_ALERTAS / GET_NOTIFICACIONES -----------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("fecha", ["٢٠٢٦-12-10", "2026-12-10\n", "2026-12-10T00:00", "2026-02-30", "2027-12-12",
                                   "10-12-2026"])
def test_alertas_fecha_invalida(pedir, sesion, unidad, fecha):
    _rechazo(pedir("GET_ALERTAS", {"fecha": fecha}, token=sesion), "VALIDACION", "Fecha")
    assert _accesos() == []   # sin episodios entregados no queda fila


@con_bases
@pytest.mark.parametrize("fecha", ["2026-12-10", "2027-12-11", "2020-01-01", "", None])
def test_alertas_fechas_que_pasan(pedir, sesion, unidad, fecha):
    assert pedir("GET_ALERTAS", {"fecha": fecha}, token=sesion)["ok"] is True


@con_bases
def test_alertas_quedan_en_el_registro_de_accesos(pedir, sesion, unidad):
    r = pedir("GET_ALERTAS", {"fecha": "2026-12-10"}, token=sesion)
    assert r["ok"] is True and any(a["cama"] == "1" for a in r["data"]["alertas"])   # VM sin ventilador
    assert not any(a["cama"] == "3" for a in r["data"]["alertas"])
    assert _accesos() == [("rce:GET_ALERTAS", ["pid-inventado-1"])]
    assert "Inventado" not in json.dumps(r, ensure_ascii=False) and "PIU-01" not in json.dumps(r)


@con_bases
def test_buzon_queda_en_el_registro_de_accesos(pedir, sesion):
    repo.insertar("NOTIFICACIONES", {"ID_NOTIF": "n1", "TS": "2026-12-09 10:00:00", "TIPO": "nota",
                                     "TITULO": "📌 Nota del turno — cama 4", "DETALLE": "Nota inventada", "REF_CAMA": "4"})
    repo.insertar("NOTIFICACIONES", {"ID_NOTIF": "n2", "TS": "2026-12-09 11:00:00", "TIPO": "version", "TITULO": "v"})
    assert len(pedir("GET_NOTIFICACIONES", {}, token=sesion)["data"]["notifs"]) == 2
    assert _accesos() == [("rce:GET_NOTIFICACIONES", ["sin-pid:notif:4"])]


@con_bases
def test_fecha_alertas_unidad():
    from datetime import datetime, timezone
    ahora = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
    assert acciones.fecha_alertas("2027-12-11", ahora) == "2027-12-11"
    assert acciones.fecha_alertas("2027-12-12", ahora) is None
