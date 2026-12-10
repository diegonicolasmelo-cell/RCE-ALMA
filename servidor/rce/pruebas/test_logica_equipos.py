"""Pruebas de rce.logica.equipos (porte de svc_equipos.gs y _eqClave). Casos de las grabaciones 07 y 13. Inventados."""
import json

import pytest

from rce.logica import equipos, repo
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_camas import AHORA, ids_fijos, sembrar  # noqa: F401 — ids_fijos es autouse


@pytest.mark.parametrize("x, cat", [
    ({"CATEGORIA": " vni "}, "VNI"), ({"MODELO": "Airvo 2"}, "CNAF"), ({"NOMBRE": "Carina 1"}, "VNI"),
    ({"OBS": "humidificador"}, "APOYO"), ({"MARCA": "Dräger Vista"}, "APOYO"), ({"NOMBRE": "PB 840 1"}, "VM"), ({}, "VM"),
])
def test_vm_categoria(x, cat):
    assert equipos.vm_categoria(x) == cat


def test_vm_ubic_label_y_de_cama():
    assert [equipos.vm_ubic_label(t, d) for t, d in (("CAMA", "3"), ("PRESTAMO", ""), ("PRESTAMO", "UTI"),
                                                     ("PASILLO", ""), ("EQUIPOS", ""), ("BODEGA", "x"), ("", ""))] == \
        ["Cama 3", "Préstamo: ¿unidad?", "Préstamo: UTI", "Pasillo", "Equipos médicos", "Bodega", "Bodega"]
    assert equipos.vm_es_de_cama("VM") and not equipos.vm_es_de_cama("VNI")


@pytest.mark.parametrize("a, b", [
    ("Meckis 12", "Mek 12"), ("PB 840 1", "PB 1"), ("V60 1", "V60 Nº1"), ("Airvo 2 n.º 3", "Airvo2 Nº3"),
    ("Servo U", "Servo-u"), ("PB 980 1", "PB 980"), ("Mekics 007", "mek 7"),
])
def test_eq_clave_iguala_escrituras(a, b):
    assert equipos.eq_clave(a) == equipos.eq_clave(b)


def test_eq_clave_valores():
    assert [equipos.eq_clave(x) for x in ("PB 840 1", "Airvo 2 1", "Servo U 3", "Equipo Raro X", None)] == \
        ["pb1", "airvo1", "servou3", "equiporarox", ""]


@con_base
def test_guardar_ventilador_nuevo_en_bodega():
    sembrar()
    r = equipos.guardar_ventilador({"nombre": "Servo U 3", "modelo": "", "categoria": "VM", "ubicTipo": "BODEGA",
                                    "ubicDetalle": "", "obs": "Cargado desde Kaptus (bodega)"},
                                   {"firma": "APF", "email": ""}, ahora=AHORA)
    assert r["ok"] and r["data"]["accion"] == "alta" and r["data"]["id"].startswith("VM_")
    nuevo = repo.buscar("VENTILADORES", "ID_VM", r["data"]["id"])
    assert nuevo == {"ID_VM": r["data"]["id"], "NOMBRE": "Servo U 3", "UBIC_TIPO": "BODEGA",
                     "FECHA_UBICACION": "2026-07-01", "ESTADO": "Operativo", "ACTIVO": True,
                     "OBS": "Cargado desde Kaptus (bodega)", "TIMESTAMP": "2026-07-01 10:00:00", "CATEGORIA": "VM"}
    mov = repo.leer("MOVIMIENTOS_VM")[0]
    assert (mov["DESDE"], mov["HACIA"], mov["MOTIVO"], mov["FIRMA"]) == \
        ("ALTA EN INVENTARIO", "Bodega", "Ingreso al inventario", "APF")
    assert equipos.guardar_ventilador({"nombre": ""}, ahora=AHORA)["error"] == "El ventilador necesita un nombre/código."
    assert equipos.guardar_ventilador({"nombre": "X", "id": "no-existe"}, ahora=AHORA)["error"] == \
        "Ventilador no encontrado: no-existe"


@con_base
def test_mover_lote_aplica_y_deja_huella():
    sembrar()
    r = equipos.mover_ventiladores_lote({"movimientos": [
        {"idVm": "vm-inv-02", "tipo": "CAMA", "detalle": "7", "enUso": True, "motivo": "Kaptus · ronda"},
        {"idVm": "vm-inv-03", "tipo": "PRESTAMO", "detalle": "Otra unidad", "enUso": False, "motivo": "Kaptus · ronda"},
    ]}, {"firma": "APF", "email": ""}, ahora=AHORA)
    assert r["ok"] and r["data"]["total"] == 2
    assert r["data"]["detalle"] == ["PB 840 2: Bodega → Cama 7", "V60 1: Bodega → Préstamo: Otra unidad"]
    pb2 = repo.buscar("VENTILADORES", "ID_VM", "vm-inv-02")
    assert (pb2["UBIC_TIPO"], pb2["UBIC_DETALLE"], pb2["EN_USO"], pb2["FECHA_UBICACION"]) == ("CAMA", "7", True, "2026-07-01")
    assert repo.buscar("VENTILADORES", "ID_VM", "vm-inv-03")["EN_USO"] is False
    assert [m["HACIA"] for m in repo.leer("MOVIMIENTOS_VM")] == ["Cama 7", "Préstamo: Otra unidad"]


@con_base
def test_mover_lote_todo_o_nada():
    sembrar()
    r = equipos.mover_ventiladores_lote({"movimientos": [
        {"idVm": "vm-inv-02", "tipo": "CAMA", "detalle": "3"}, {"idVm": "nada", "tipo": "CAMA", "detalle": "1"},
        {"idVm": "vm-inv-03", "tipo": "LUNA"}, {"idVm": "vm-inv-03", "tipo": "CAMA"}]}, ahora=AHORA)
    assert r == {"ok": False, "codigo": "VALIDACION", "error": "No se aplicó ningún movimiento:\n"
                 "· Movimiento 2: ventilador no encontrado.\n· V60 1: destino inválido.\n"
                 "· V60 1: aparece dos veces en la lista."}
    r = equipos.mover_ventiladores_lote({"movimientos": [{"idVm": "vm-inv-02", "tipo": "CAMA", "detalle": "3"}]},
                                        ahora=AHORA)
    assert r["error"] == ("No se aplicó ningún movimiento:\n· La cama 3 quedaría con dos ventiladores: "
                          "PB 840 1 y PB 840 2.")
    assert repo.leer("MOVIMIENTOS_VM") == []
    assert equipos.mover_ventiladores_lote({"movimientos": []}, ahora=AHORA)["error"] == "No hay movimientos que aplicar."


@con_base
def test_equipo_filtro_fecha():
    sembrar()
    r = equipos.equipo_filtro_fecha({"idCama": "3", "k": "hme", "fecha": "2026-06-30", "origen": "kaptus"},
                                    {"firma": "APF"}, ahora=AHORA)
    assert r["ok"] and r["data"]["accion"] == "HME cama 3: 2026-06-30"
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert c["DISP_HME_FECHA"] == "2026-06-30"
    assert json.loads(c["DISP_EDIT_JSON"]) == {"hme": {"ts": "2026-07-01 10:00:00", "f": "APF", "o": "kaptus"}}
    malos = [({"idCama": "3", "k": "x"}, "Filtro desconocido."), ({"idCama": "99", "k": "tc"}, "Cama no encontrada."),
             ({"idCama": "4", "k": "tc"}, "La cama 4 no tiene paciente: los filtros se registran con el episodio."),
             ({"idCama": "3", "k": "tc", "fecha": "30/06/2026"}, "Fecha inválida.")]
    for d, msg in malos:
        assert equipos.equipo_filtro_fecha(d, ahora=AHORA)["error"] == msg


@con_base
def test_equipo_check():
    sembrar()
    r = equipos.equipo_check({"idCama": "4", "detalle": {"origen": "kaptus", "hallazgos": []}}, {"firma": "BES"},
                             ahora=AHORA)
    assert r["ok"] and r["data"]["check"] == {"hora": "10:00", "firma": "BES"} and r["data"]["turnoKey"] == "2026-07-01-Dia"
    fila = repo.leer("CHECK_EQUIPOS")[0]
    assert (fila["ESTADO"], fila["DETALLE_JSON"], fila["TURNO"]) == ("ok", '{"origen":"kaptus","hallazgos":[]}', "Dia")
    assert equipos.equipo_check({"idCama": "13"}, ahora=AHORA)["error"] == "Cama fuera de rango."   # 12 camas reales
    assert equipos.equipo_check({}, ahora=AHORA)["error"] == "Falta la cama."
    assert equipos.equipo_check({"idCama": "4", "marcar": "no"}, ahora=AHORA)["data"]["check"] is None
