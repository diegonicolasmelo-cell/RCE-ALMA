"""Estadías por cama (Tarea 5): quién ocupó cada cama y desde cuándo. Pids inventados pid-inventado-NNNN."""
from datetime import timedelta

from tens.formato import iso
from tens.models import Auditoria, Estadia
from tens.pruebas.fabrica import AHORA, f
from tens.servicio import censo

UNO, DOS, TRES = "pid-inventado-0001", "pid-inventado-0002", "pid-inventado-0003"


def fila(pid, cama, ingreso=None):
    return {"pid": pid, "cama": cama, "ingreso": iso(ingreso or AHORA - timedelta(days=2)), "sexo": "F", "edad": 50}


def despues(minutos):
    return AHORA + timedelta(minutes=minutos)


def estadias():
    return list(Estadia.objects.order_by("desde", "pid").values_list("pid", "cama", "desde", "hasta"))


def test_ingreso_abre_estadia(db):
    ingreso = f(6, 14)
    assert censo.refrescar(AHORA, [fila(UNO, 4, ingreso)])["ok"] is True
    assert estadias() == [(UNO, 4, ingreso, None)]
    # Otro refresco sin cambios no abre otra.
    assert censo.refrescar(despues(1), [fila(UNO, 4, ingreso)])["ok"] is True
    assert estadias() == [(UNO, 4, ingreso, None)]


def test_ingreso_en_el_futuro_usa_ahora(db):
    censo.refrescar(AHORA, [fila(UNO, 4, despues(30))])
    assert estadias() == [(UNO, 4, AHORA, None)]


def test_traslado_cierra_y_abre(db):
    censo.refrescar(AHORA, [fila(UNO, 4)])
    t = despues(60)
    censo.refrescar(t, [fila(UNO, 5)])
    filas = estadias()
    assert len(filas) == 2
    assert filas[0][:2] == (UNO, 4) and filas[0][3] == t
    assert filas[1] == (UNO, 5, t, None)  # la segunda estadía de un pid empieza ahora, no en su ingreso


def test_alta_cierra(db):
    censo.refrescar(AHORA, [fila(UNO, 4), fila(DOS, 5)])
    t = despues(30)
    censo.refrescar(t, [fila(DOS, 5)])
    abiertas = dict(Estadia.objects.filter(hasta__isnull=True).values_list("pid", "cama"))
    assert abiertas == {DOS: 5}
    assert Estadia.objects.get(pid=UNO).hasta == t


def test_ocupante_en_el_pasado(db):
    censo.refrescar(AHORA, [fila(UNO, 4)])
    t = despues(120)
    # UNO pasa a la 5 y entra DOS a la 4, con un ingreso de hace 20 min: desde ese ingreso la 4 es de DOS.
    censo.refrescar(t, [fila(UNO, 5), fila(DOS, 4, t - timedelta(minutes=20))])
    assert censo.ocupante(4, t - timedelta(minutes=21)) == UNO
    assert censo.ocupante(4, t - timedelta(minutes=1)) == DOS
    assert censo.ocupante(4, t) == DOS
    assert censo.ocupante(4, t + timedelta(hours=5)) == DOS
    assert censo.ocupante(5, t - timedelta(minutes=1)) is None
    assert censo.ocupante(5, t) == UNO
    assert censo.ocupante(4, AHORA - timedelta(days=3)) is None
    assert censo.ocupante(7, t) is None


def test_un_ingreso_anterior_no_se_monta_sobre_el_ocupante_previo(db):
    """El ingreso de DOS (AHORA) es anterior al refresco que vio salir a UNO de la 4 (t), pero posterior al inicio de
    la estadía de UNO: según el RCE, desde AHORA la 4 es de DOS, así que la de UNO se cierra en ese ingreso (revisión
    I2: antes se corría el inicio de DOS hasta t y el hueco quedaba de UNO). Las dos no se montan."""
    censo.refrescar(AHORA, [fila(UNO, 4)])
    t = despues(120)
    censo.refrescar(t, [fila(DOS, 4, AHORA)])
    assert estadias() == [(UNO, 4, AHORA - timedelta(days=2), AHORA), (DOS, 4, AHORA, None)]
    assert censo.ocupante(4, despues(60)) == DOS
    assert censo.ocupante(4, AHORA - timedelta(minutes=1)) == UNO


def test_un_ingreso_anterior_al_ocupante_previo_empieza_cuando_este_sale(db):
    """Si el ingreso de DOS es anterior incluso al inicio de la estadía de UNO, el RCE y el censo no calzan: la de UNO
    no se toca y la de DOS empieza cuando UNO sale, como antes."""
    censo.refrescar(AHORA, [fila(UNO, 4, AHORA - timedelta(days=1))])
    t = despues(120)
    censo.refrescar(t, [fila(DOS, 4, AHORA - timedelta(days=2))])
    assert estadias() == [(UNO, 4, AHORA - timedelta(days=1), t), (DOS, 4, t, None)]


def test_dos_pids_en_la_misma_cama_rechaza_el_censo(db):
    """M3: la otra mitad de un censo a medio traslado. También con el censo de ensayo."""
    censo.refrescar(AHORA, [fila(UNO, 4)])
    antes = estadias()
    r = censo.refrescar(despues(5), [fila(UNO, 4), fila(DOS, 4)])
    assert r == {"ok": False, "error": "FORMATO_CENSO"}
    assert estadias() == antes
    detalle = Auditoria.objects.get(accion="censo_rechazado").detalle
    assert "cama 4" in detalle and UNO not in detalle and DOS not in detalle


def test_el_rechazo_nombra_la_cama(db):
    """El aviso dice la cama (no la posición de la fila) cuando se puede leer, y nunca el pid."""
    censo.refrescar(AHORA, [fila(UNO, 4), fila(UNO, 7)])
    detalle = Auditoria.objects.get(accion="censo_rechazado").detalle
    assert "cama 7" in detalle and UNO not in detalle
    censo.refrescar(AHORA, [fila(DOS, 2), {"pid": TRES, "cama": "x"}])
    assert Auditoria.objects.filter(accion="censo_rechazado", detalle__contains="fila 2").exists()


def test_censo_rechazado_no_toca_estadias(db):
    censo.refrescar(AHORA, [fila(UNO, 4), fila(DOS, 5)])
    antes = estadias()
    r = censo.refrescar(despues(5), [fila(UNO, 6), fila(UNO, 5), fila(TRES, 7)])
    assert r == {"ok": False, "error": "FORMATO_CENSO"}
    assert Auditoria.objects.filter(accion="censo_rechazado").exists()
    assert estadias() == antes
