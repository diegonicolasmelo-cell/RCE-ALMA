"""De quién es un control (R5, plan Tarea 6): lo decide el censo del servidor (estadías por cama), no el paciente
que manda la pantalla. Todo pasa por `sincronizar_como`, con pids `pid-inventado-NNNN` y correos @inventado.test."""
from datetime import timedelta

from tens.formato import iso
from tens.servicio.sincronizar import MARGEN_CENSO, VENTANA_TRASLADO
from tens.models import Registro
from tens.pruebas.fabrica import f
from tens.servicio import censo
from tens.servicio.sincronizar import Quien, sincronizar_como

X, Y, Z = "pid-inventado-0001", "pid-inventado-0002", "pid-inventado-0003"
DESCONOCIDO = "pid-inventado-0099"
TENS = Quien("tens.uno@inventado.test", "Tens Uno Inventada")
INGRESO = f(6, 14)


def fila(pid, cama, ingreso=INGRESO):
    return {"pid": pid, "cama": cama, "ingreso": iso(ingreso), "sexo": "F", "edad": 50}


def perdida(id, pid, cama, hora, ml=300):
    return {"id": id, "pid": pid, "cama": cama, "tipo": "PERDIDA", "horaControl": iso(hora), "tempC": None,
            "clase": "DIURESIS", "ml": ml, "noMedida": None, "obs": None, "autor": "", "corrige": None,
            "anulado": False, "motivo": None}


def subir(registros, ahora):
    r = sincronizar_como(TENS, {"registros": registros, "desde": ""}, ahora)
    assert r["ok"] is True, r
    assert r["rechazados"] == []
    return r


def test_misma_cama(db):
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 4), [fila(X, 4)])  # el censo sigue al día: lo confirma al subir
    r = subir([perdida("d-1", X, 4, f(8, 3))], f(8, 4))
    fila_x = Registro.objects.get(id="d-1")
    assert fila_x.revisar is False and fila_x.pid == X
    assert r["totales"][X]["turno"]["ml"] == 300


def test_traslado_queda_con_el_paciente(db):
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 5)])  # X pasa de la 4 a la 5
    censo.refrescar(f(8, 4), [fila(X, 5)])
    # Anotado en la 4 a las 02:30 (antes de que el censo viera el traslado) y subido a las 04:00.
    r = subir([perdida("d-2", X, 4, f(8, 2, 30))], f(8, 4))
    fila_x = Registro.objects.get(id="d-2")
    assert (fila_x.revisar, fila_x.cama, fila_x.pid) == (False, 4, X)
    assert r["totales"][X]["turno"]["ml"] == 300


def test_pantalla_vieja_no_manda(db):
    """El patrón de falla: la pantalla todavía muestra a X en la 4, pero desde las 03:00 la ocupa Y."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 5), fila(Y, 4, f(8, 3))])
    censo.refrescar(f(8, 5), [fila(X, 5), fila(Y, 4, f(8, 3))])
    r = subir([perdida("d-3", X, 4, f(8, 4))], f(8, 5))
    assert Registro.objects.get(id="d-3").revisar is True
    assert r["totales"][X]["turno"]["ml"] == 0
    assert r["totales"][Y]["turno"]["ml"] == 0  # tampoco se suma a quien ocupaba la cama


def test_paciente_dado_de_alta(db):
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [])  # X sale de la unidad
    r = subir([perdida("d-4", X, 4, f(8, 4))], f(8, 5))
    assert Registro.objects.get(id="d-4").revisar is True
    assert r["totales"][X]["turno"]["ml"] == 0


def test_pid_desconocido(db):
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 4), [fila(X, 4)])
    subir([perdida("d-5", DESCONOCIDO, 9, f(8, 3)), perdida("d-6", DESCONOCIDO, 4, f(8, 3))], f(8, 4))
    assert Registro.objects.get(id="d-5").revisar is True  # cama vacía
    assert Registro.objects.get(id="d-6").revisar is True  # cama de otro


def test_hora_futura_no_decide(db):
    """Una hora del teléfono más allá de `minutosReloj` en el futuro no sirve para ubicar el control."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 4), [fila(X, 4)])
    r = subir([perdida("d-7", X, 4, f(8, 6)), perdida("d-8", X, 4, f(8, 4, 4))], f(8, 4))
    assert Registro.objects.get(id="d-7").revisar is True
    assert Registro.objects.get(id="d-8").revisar is False  # 4 minutos adelante: dentro de la tolerancia
    assert r["totales"][X]["turno"]["ml"] == 300


def test_hora_muy_vieja_no_decide(db):
    """Más de `horasAtras` (24 h) hacia atrás: el teléfono no la deja anotar y el servidor no la usa para ubicar."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    ahora = f(8, 4)
    censo.refrescar(ahora, [fila(X, 4)])
    subir([perdida("d-9", X, 4, ahora - timedelta(hours=25)),
           perdida("d-10", X, 4, ahora - timedelta(hours=23))], ahora)
    assert Registro.objects.get(id="d-9").revisar is True
    assert Registro.objects.get(id="d-10").revisar is False


# --- Revisión independiente de la Etapa 2 (I1, I2) ---

def test_cama_fantasma_queda_a_revisar(db):
    """I1: X ocupa la 4 y el teléfono lo manda en la 9, vacía y nunca suya: no es un traslado."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 4)])
    r = subir([perdida("d-11", X, 9, f(8, 3))], f(8, 3, 1))
    assert Registro.objects.get(id="d-11").revisar is True
    assert r["totales"][X]["turno"]["ml"] == 0


def test_cama_vieja_vacia_tras_el_traslado_queda_a_revisar(db):
    """I1: X pasó de la 4 a la 5 a las 03:00. Un control de las 03:30 en la 4 a nombre de X viene de una pantalla
    vieja (quizá ya está otro, aún sin ingresar en el RCE): a revisar, no se suma a X."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 5)])
    censo.refrescar(f(8, 3, 30), [fila(X, 5)])
    r = subir([perdida("d-12", X, 4, f(8, 3, 30))], f(8, 3, 31))
    assert Registro.objects.get(id="d-12").revisar is True
    assert r["totales"][X]["turno"]["ml"] == 0


def test_traslado_anotado_en_la_cama_nueva_antes_de_que_el_censo_lo_viera(db):
    """Regla 3: X pasa de la 4 a la 5; la TENS ya lo anota en la 5 a las 02:55, antes del refresco de las 03:00 que vio
    el traslado. La 5 estaba vacía a esa hora y es la cama que X ocupa: queda con X."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 5)])
    r = subir([perdida("d-13", X, 5, f(8, 2, 55))], f(8, 3, 1))
    fila_x = Registro.objects.get(id="d-13")
    assert (fila_x.revisar, fila_x.cama) == (False, 5)
    assert r["totales"][X]["turno"]["ml"] == 300


def test_censo_sin_refrescar_no_respalda_un_control_posterior(db):
    """I2: el último censo bueno es de las 02:00; después todos se rechazan. Un control de las 07:00 en la 4 a nombre
    de X no lo respalda nadie: a revisar. Uno dentro del margen del último refresco sí queda con X."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    for h in range(3, 8):
        assert censo.refrescar(f(8, h), [fila(Y, 4), fila(Y, 5)])["ok"] is False
    dentro = f(8, 2) + MARGEN_CENSO
    r = subir([perdida("d-14", X, 4, f(8, 7)), perdida("d-15", X, 4, dentro),
               perdida("d-16", X, 4, dentro + timedelta(seconds=1))], f(8, 7, 1))
    assert Registro.objects.get(id="d-14").revisar is True
    assert Registro.objects.get(id="d-15").revisar is False
    assert Registro.objects.get(id="d-16").revisar is True
    assert r["totales"][X]["turno"]["ml"] == 300


def test_hueco_entre_el_ingreso_del_rce_y_el_refresco(db):
    """I2: Z ingresa a la 4 a las 03:00 según el RCE, pero el servidor lo ve recién a las 05:00, cuando X ya pasó a la
    6. A las 04:00 la 4 era de Z: el control de X ahí queda a revisar; el de Z queda con Z."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 5), [fila(X, 6), fila(Z, 4, f(8, 3))])
    r = subir([perdida("d-17", X, 4, f(8, 4)), perdida("d-18", Z, 4, f(8, 4), ml=200)], f(8, 5, 1))
    assert Registro.objects.get(id="d-17").revisar is True
    assert Registro.objects.get(id="d-18").revisar is False
    assert r["totales"][X]["turno"]["ml"] == 0
    assert r["totales"][Z]["turno"]["ml"] == 200


# --- Re-verificación de la Etapa 2 (R2): la regla 3 tiene límite hacia atrás ---

def test_regla3_no_alcanza_antes_del_ingreso(db):
    """X ingresa a la 5 a las 08:00 (vacía antes). Un control de X en la 5 a las 02:00, cuando X no estaba en la
    unidad, queda a revisar."""
    censo.refrescar(f(8, 1), [fila(Y, 3)])
    censo.refrescar(f(8, 8), [fila(Y, 3), fila(X, 5, f(8, 8))])
    subir([perdida("d-19", X, 5, f(8, 2))], f(8, 8, 2))
    assert Registro.objects.get(id="d-19").revisar is True


def test_regla3_no_alcanza_la_cama_vieja_con_regreso(db):
    """X: 4 → 5 (03:00) → 4 (06:00). Un control en la 4 a las 04:00, cuando estaba en la 5, queda a revisar: la
    estadía en la 4 empieza dos horas después, más que `VENTANA_TRASLADO`."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 5)])
    censo.refrescar(f(8, 6), [fila(X, 4)])
    subir([perdida("d-20", X, 4, f(8, 4))], f(8, 6, 1))
    assert Registro.objects.get(id="d-20").revisar is True


def test_regla3_hasta_el_borde_de_la_ventana(db):
    """Un traslado anotado en la cama nueva justo `VENTANA_TRASLADO` antes de que el censo lo viera queda con X; un
    segundo más atrás, a revisar."""
    censo.refrescar(f(8, 2), [fila(X, 4)])
    censo.refrescar(f(8, 3), [fila(X, 5)])
    borde = f(8, 3) - VENTANA_TRASLADO
    subir([perdida("d-21", X, 5, borde), perdida("d-22", X, 5, borde - timedelta(seconds=1))], f(8, 3, 1))
    assert Registro.objects.get(id="d-21").revisar is False
    assert Registro.objects.get(id="d-22").revisar is True


# --- Revisión independiente de la Etapa 3 (I2): corregir o anular después de un traslado ---

def test_corregir_tras_un_traslado_con_la_cama_del_original(db):
    """El teléfono corrige y anula con la cama donde se anotó, no con la actual: a esa hora X estaba ahí y el control
    sigue siendo suyo. Con la cama actual quedaba a revisar y desaparecían el original y la corrección."""
    censo.refrescar(f(8, 2), [fila(X, 1)])
    subir([perdida("d-23", X, 1, f(8, 2, 1)), perdida("d-24", X, 1, f(8, 2, 2), ml=100)], f(8, 2, 3))
    censo.refrescar(f(8, 3), [fila(X, 9), fila(Y, 1, f(8, 3))])  # X pasa a la 9 y la 1 la ocupa Y
    censo.refrescar(f(8, 4), [fila(X, 9), fila(Y, 1, f(8, 3))])
    correccion = {**perdida("d-25", X, 1, f(8, 2, 1), ml=350), "corrige": "d-23"}
    anulacion = {**perdida("d-26", X, 1, f(8, 2, 2), ml=100), "corrige": "d-24", "anulado": True, "motivo": "error"}
    r = subir([correccion, anulacion], f(8, 4))
    assert Registro.objects.get(id="d-25").revisar is False
    assert Registro.objects.get(id="d-26").revisar is False
    assert r["totales"][X]["ingreso"]["ml"] == 350
    # Un teléfono sin actualizar manda la cama actual a la hora vieja: tampoco se pierde.
    vieja = {**perdida("d-27", X, 9, f(8, 2, 1), ml=360), "corrige": "d-25"}
    assert subir([vieja], f(8, 4, 1))["totales"][X]["ingreso"]["ml"] == 360


def _traslado():
    """X en la 1 desde las 02:00, a las 03:00 pasa a la 9 y la 1 la ocupa Y. Hay un control de X a las 02:01."""
    censo.refrescar(f(8, 2), [fila(X, 1)])
    subir([perdida("e-1", X, 1, f(8, 2, 1))], f(8, 2, 3))
    censo.refrescar(f(8, 3), [fila(X, 9), fila(Y, 1, f(8, 3))])
    censo.refrescar(f(8, 5), [fila(X, 9), fila(Y, 1, f(8, 3))])


def test_corregir_la_hora_tras_un_traslado(db):
    """R1: la hora corregida (04:00) cae cuando X ya estaba en la 9; el teléfono manda la 1, donde a esa hora está Y."""
    _traslado()
    r = subir([{**perdida("e-2", X, 1, f(8, 4), ml=350), "corrige": "e-1"}], f(8, 5))
    assert Registro.objects.get(id="e-2").revisar is False
    assert r["totales"][X]["ingreso"]["ml"] == 350 and r["totales"][Y]["ingreso"]["ml"] == 0


def test_una_correccion_no_abre_la_regla(db):
    """Solo vale para lo que el servidor ya confirmó como de ese paciente, y a una hora en que estaba en la unidad."""
    _traslado()
    subir([perdida("e-3", X, 1, f(8, 4))], f(8, 5))  # pantalla vieja: en la 1 estaba Y
    assert Registro.objects.get(id="e-3").revisar is True
    subir([
        {**perdida("e-4", X, 1, f(8, 4), ml=310), "corrige": "e-3"},          # original a revisar
        {**perdida("e-5", Y, 9, f(8, 4), ml=320), "corrige": "e-1"},          # otro paciente
        {**perdida("e-6", X, 1, INGRESO - timedelta(minutes=1)), "corrige": "e-1"},  # antes de su ingreso
        {**perdida("e-7", X, 1, f(8, 5, 6)), "corrige": "e-1"},               # más allá del último censo
    ], f(8, 5, 6))
    assert all(Registro.objects.get(id=i).revisar for i in ("e-4", "e-5", "e-6", "e-7"))


def test_correccion_de_un_egresado(db):
    """X sale: una corrección a una hora en que el censo lo vio queda con él; después de la última vez, a revisar."""
    _traslado()
    censo.refrescar(f(8, 6), [fila(Y, 1, f(8, 3))])
    subir([{**perdida("e-8", X, 1, f(8, 4)), "corrige": "e-1"}], f(8, 6))
    subir([{**perdida("e-9", X, 1, f(8, 5, 30)), "corrige": "e-8"}], f(8, 6))
    assert Registro.objects.get(id="e-8").revisar is False
    assert Registro.objects.get(id="e-9").revisar is True


def test_correccion_a_una_hora_entre_dos_estadias(db):
    """X sale a las 03:00 y vuelve a las 05:00: una corrección a las 04:00, cuando no estaba, queda a revisar."""
    censo.refrescar(f(8, 2), [fila(X, 1)])
    subir([perdida("e-10", X, 1, f(8, 2, 1))], f(8, 2, 3))
    censo.refrescar(f(8, 3), [])
    censo.refrescar(f(8, 5), [fila(X, 1)])
    subir([{**perdida("e-11", X, 1, f(8, 4)), "corrige": "e-10"}], f(8, 5))
    assert Registro.objects.get(id="e-11").revisar is True
