"""Revisión de seguridad del PR #54 (familia 2f): el detector de identidad en texto libre (MEDIO 1), aplicado también a
las sugerencias (MEDIO 2), el corte de la nota de coordinación en unidades UTF-16 (MENOR 4), el código de paciente con
borde de palabra (MENOR 3) y el registro de accesos de todo el buzón con cama (MENOR 5). Todo inventado.

Cada caso se prueba por los dos lados: lo que tiene que rechazarse y los avisos legítimos (camas, fechas, horas,
dosis) que tienen que seguir pasando."""
import pytest

from rce.api.pruebas.test_coordinacion import CLAVE, cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_notificaciones_sugerencias import _accesos, _rechazo, unidad  # noqa: F401 — fixture
from rce.logica import identidad_texto, repo

# --- MEDIO 1: RUT con cualquier forma ------------------------------------------------------------------------------

RUTS = ["12.345.678", "12345678", "1234567", "1.234.567-8", "12 345 678-9", "12·345·678-9", "12-345-678-5",
        "12_345_678", "12.345.678 - k", "12345678K", "123456785", "rut:12.345.678-5",
        "１２.３４５.６７８-５", "１２３４５６７８", "12​345​678-5", "12 345 678", "12. 345. 678"]

LEGITIMOS = ["cama 12", "camas 1, 2, 3 y 12", "a las 08:00", "turno 08:00-20:00", "el 10-12-2026", "el 2026-12-10",
             "reunión el 10/12 a las 14:30", "dosis 1.000 mg", "noradrenalina 0,1 mcg/kg/min", "PEEP 8 PS 12 FiO2 40%",
             "anexo 2345", "100 ml/h por 24 h", "llamar al +56 9 1234 5678", "VT 450 ml, FR 18, PEEP 10",
             "pedido 123456", "2.500 kcal", "cama 3: 12/12 15:00"]


@pytest.mark.parametrize("texto", RUTS)
def test_rut_con_cualquier_forma_se_detecta(texto):
    assert identidad_texto.tiene_rut(texto), texto


@pytest.mark.parametrize("texto", LEGITIMOS)
def test_numeros_de_un_aviso_legitimo_no_son_rut(texto):
    assert not identidad_texto.tiene_rut(texto), texto


# --- MEDIO 1: nombre en cualquier orden, sin acentos; egresados recientes ------------------------------------------

@pytest.fixture
def egresos(db):
    repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "arch-inventado-4", "PATIENT_ID": "pid-inventado-4",
                                        "NOMBRE": "Ñandú Pérez de la Fuente", "COD_PACIENTE": "EIC-04",
                                        "FECHA_EGRESO": "2026-12-07"})
    repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": "arch-inventado-5", "PATIENT_ID": "pid-inventado-5",
                                        "NOMBRE": "Antigua Inventada Cinco", "COD_PACIENTE": "AIC-05",
                                        "FECHA_EGRESO": "2026-06-01"})


@con_bases
@pytest.mark.parametrize("texto", ["Inventado Paciente en la 1", "uno, INVENTADO", "Pacïente Invéntado",
                                   "Pérez Ñandú se fue de alta", "nandu perez", "la fuente de perez", "Revisar eic-04",
                                   "Revisar 11.111.111"])
def test_aviso_con_nombre_en_otro_orden_o_egresado_reciente(pedir, entrar, unidad, egresos, sesion, texto):
    tk = entrar()["data"]["token"]
    _rechazo(pedir("COORD_AVISO", {"token": tk, "texto": texto}, token=sesion), "VALIDACION", "Nombra la cama")
    assert repo.leer("NOTIFICACIONES") == []


@con_bases
@pytest.mark.parametrize("texto", ["Inventado: reunión en la cama 1 a las 08:00 del 10-12-2026",
                                   "Antigua Inventada Cinco volvió a control",   # egresó hace más de 30 días
                                   "Revisar PIU-010 y AIC-05",                     # código más largo; egreso antiguo
                                   "Fuente de oxígeno de la cama 3: dosis 1.000 mg, PEEP 8"])
def test_aviso_legitimo_sigue_pasando(pedir, entrar, unidad, egresos, sesion, texto):
    tk = entrar()["data"]["token"]
    r = pedir("COORD_AVISO", {"token": tk, "texto": texto}, token=sesion)
    assert r["ok"] is True, r
    assert repo.leer("NOTIFICACIONES")[0]["DETALLE"] == texto


# --- MEDIO 2: sugerencias ------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("texto", ["Idea: el RUT 12 345 678-9 no se ve", "Ojo con Uno Inventado en la 1", "PIU-01"])
def test_sugerencia_con_identidad_se_rechaza(pedir, unidad, sesion, texto):
    _rechazo(pedir("GUARDAR_SUGERENCIA", {"texto": texto, "firma": "KU1"}, token=sesion), "VALIDACION",
             "no puede llevar el nombre")
    assert repo.leer("SUGERENCIAS") == []


@con_bases
def test_sugerencia_legitima_con_numeros(pedir, unidad, sesion):
    texto = "Idea: que la cama 12 muestre a las 08:00 la dosis de 1.000 mg"
    assert pedir("GUARDAR_SUGERENCIA", {"texto": texto, "firma": "KU1"}, token=sesion)["ok"]
    assert repo.leer("SUGERENCIAS")[0]["TEXTO"] == texto


@con_bases
@pytest.mark.parametrize("nota", ["Hablado con 12.345.678", "Inventado Uno Paciente pidió esto"])
def test_nota_de_sugerencia_con_identidad_se_rechaza(pedir, unidad, sesion, nota):
    id_ = pedir("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": "KU1"}, token=sesion)["data"]["id"]
    _rechazo(pedir("SET_SUGERENCIA_ESTADO", {"id": id_, "estado": "aplicada", "nota": nota}, token=sesion),
             "VALIDACION", "no puede llevar el nombre")
    fila = repo.leer("SUGERENCIAS")[0]
    assert (fila["ESTADO"], fila.get("NOTA_COORD") or "") == ("nueva", "")


# --- MENOR 4: la nota se corta en unidades UTF-16 -------------------------------------------------------------------

@con_bases
def test_nota_de_sugerencia_se_corta_como_diego(pedir, sesion):
    id_ = pedir("GUARDAR_SUGERENCIA", {"texto": "Idea inventada", "firma": "KU1"}, token=sesion)["data"]["id"]
    assert pedir("SET_SUGERENCIA_ESTADO", {"id": id_, "estado": "considerada", "nota": "😀" * 300},
                 token=sesion)["ok"]
    assert repo.leer("SUGERENCIAS")[0]["NOTA_COORD"] == "😀" * 250   # slice(0, 500) de JS


# --- MENOR 5: todo el buzón con cama queda en el registro de accesos ------------------------------------------------

@con_bases
def test_buzon_registra_toda_fila_con_cama(pedir, sesion):
    repo.insertar("NOTIFICACIONES", {"ID_NOTIF": "n1", "TS": "2026-12-09 10:00:00", "TIPO": "nota",
                                     "TITULO": "📌 Nota del turno — cama 4", "DETALLE": "Nota inventada", "REF_CAMA": "4"})
    repo.insertar("NOTIFICACIONES", {"ID_NOTIF": "n2", "TS": "2026-12-09 11:00:00", "TIPO": "otro-tipo",
                                     "TITULO": "Inventado", "DETALLE": "Detalle inventado", "REF_CAMA": "6"})
    repo.insertar("NOTIFICACIONES", {"ID_NOTIF": "n3", "TS": "2026-12-09 12:00:00", "TIPO": "gsa",
                                     "TITULO": "🧪 Gases importados: 2", "DETALLE": "camas 2, 7"})
    repo.insertar("NOTIFICACIONES", {"ID_NOTIF": "n4", "TS": "2026-12-09 13:00:00", "TIPO": "version", "TITULO": "v"})
    assert len(pedir("GET_NOTIFICACIONES", {}, token=sesion)["data"]["notifs"]) == 4
    assert _accesos() == [("rce:GET_NOTIFICACIONES",
                           ["sin-pid:notif:2", "sin-pid:notif:7", "sin-pid:notif:6", "sin-pid:notif:4"])]
