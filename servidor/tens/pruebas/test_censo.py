"""Copia del censo (tensRefrescarCenso, tensPacienteVisible) y sus diferencias deliberadas."""
from datetime import timedelta

from tens.formato import iso
from tens.logica.censo import rango_edad
from tens.models import Auditoria, CensoEnsayo, Paciente
from tens.pruebas.fabrica import AHORA
from tens.servicio import censo, config


def filas(*pids, desde=1):
    return [{"pid": p, "cama": desde + i, "ingreso": iso(AHORA - timedelta(days=2)), "sexo": "F", "edad": 67}
            for i, p in enumerate(pids)]


def copia():
    return sorted(Paciente.objects.values_list("pid", "cama", "ocupando", "visto_en"))


def despues(minutos):
    return AHORA + timedelta(minutes=minutos)


def test_refresca_y_pone_censo_en(db):
    r = censo.refrescar(AHORA, filas("pid-01", "pid-02"))
    assert r == {"ok": True, "ocupadas": 2}
    assert copia() == [("pid-01", 1, True, AHORA), ("pid-02", 2, True, AHORA)]
    assert config.prop("CENSO_EN") == iso(AHORA)


def test_censo_con_forma_inesperada_no_se_toca_la_copia(db, censo_de_seis):
    antes = copia()
    propiedad = config.prop("CENSO_EN")
    assert censo.refrescar(despues(1), [{"cama": 1}]) == {"ok": False, "error": "FORMATO_CENSO"}
    assert censo.refrescar(despues(1), "nada") == {"ok": False, "error": "FORMATO_CENSO"}
    assert censo.refrescar(despues(1), None) == {"ok": False, "error": "FORMATO_CENSO"}
    assert copia() == antes
    assert config.prop("CENSO_EN") == propiedad == iso(AHORA)


def test_una_fila_mala_entre_buenas_rechaza_todo(db, censo_de_seis):
    antes = copia()
    mezcla = filas("pid-01") + [{"pid": "pid-02", "cama": "x", "ingreso": iso(AHORA)}]
    assert censo.refrescar(despues(1), mezcla)["error"] == "FORMATO_CENSO"
    assert copia() == antes
    rechazo = Auditoria.objects.get(accion="censo_rechazado")
    assert rechazo.detalle == "fila 2 con forma inesperada" and rechazo.quien == "sistema"


def test_auditoria_de_censo_rechazado_corre_bajo_el_candado(db, monkeypatch):
    # Como Codigo.gs (tensConCandado envuelve todo tensRefrescarCenso); antes se auditaba fuera del candado.
    from contextlib import contextmanager

    from tens.servicio import acceso
    dentro = {"si": False}
    original = acceso.candado

    @contextmanager
    def espia():
        with original():
            dentro["si"] = True
            try:
                yield
            finally:
                dentro["si"] = False

    vistos = []
    auditar = config.auditar
    monkeypatch.setattr(acceso, "candado", espia)
    monkeypatch.setattr(config, "auditar", lambda *a: (vistos.append(dentro["si"]), auditar(*a))[1])
    assert censo.refrescar(AHORA, [{"cama": 1}]) == {"ok": False, "error": "FORMATO_CENSO"}
    assert vistos == [True]


def test_censo_rechazado_con_base_ocupada_responde_ocupado(db, monkeypatch):
    from django.db import OperationalError

    def ocupada(*_a):
        raise OperationalError("database is locked")

    monkeypatch.setattr(config, "auditar", ocupada)
    assert censo.refrescar(AHORA, [{"cama": 1}]) == {"ok": False, "error": "OCUPADO_REINTENTAR"}


def test_pid_repetido_en_el_origen_rechaza_todo_el_censo(db, censo_de_seis):
    antes = copia()
    repetido = filas("pid-01", "pid-02") + filas("pid-01", desde=9)
    assert censo.refrescar(despues(1), repetido) == {"ok": False, "error": "FORMATO_CENSO"}
    assert copia() == antes


def test_ingreso_sin_zona_se_rechaza_por_formato(db, censo_de_seis):
    antes = copia()
    fila = {"pid": "pid-01", "cama": 1, "ingreso": "2026-12-06T14:00:00", "sexo": "F", "edad": 67}
    assert censo.refrescar(despues(1), [fila]) == {"ok": False, "error": "FORMATO_CENSO"}
    assert copia() == antes


def test_paciente_que_desaparece_queda_ocupando_false_y_conserva_visto_en(db):
    censo.refrescar(AHORA, filas("pid-01", "pid-02"))
    censo.refrescar(despues(60), filas("pid-01"))
    fuera = Paciente.objects.get(pid="pid-02")
    assert fuera.ocupando is False and fuera.visto_en == AHORA
    dentro = Paciente.objects.get(pid="pid-01")
    assert dentro.ocupando is True and dentro.visto_en == despues(60)
    # vuelve a aparecer: ocupa de nuevo y se actualiza su visto_en
    censo.refrescar(despues(120), filas("pid-01", "pid-02"))
    vuelve = Paciente.objects.get(pid="pid-02")
    assert vuelve.ocupando is True and vuelve.visto_en == despues(120)


def test_edad_exacta_no_se_guarda(db):
    assert "edad" not in {c.name for c in Paciente._meta.get_fields()}
    assert rango_edad(67) == "65–69"
    censo.refrescar(AHORA, filas("pid-01"))
    p = Paciente.objects.get(pid="pid-01")
    assert p.rango_edad == "65–69"
    # Solo los valores de los campos que no son fecha/hora (las horas con milisegundos pueden contener "67" por azar)
    campos_fecha = {"ingreso", "visto_en"}
    valores = [v for k, v in p.__dict__.items() if k != "_state" and k not in campos_fecha]
    assert 67 not in valores and "67" not in valores


def test_filas_de_ensayo_lee_censo_ensayo(db, censo_de_seis):
    f = censo.filas_de_ensayo()
    assert [x["pid"] for x in f] == [f"pid-0{i}" for i in range(1, 7)]
    assert set(f[0]) == {"pid", "cama", "ingreso", "sexo", "edad"}
    assert f[0]["edad"] == 67 and f[0]["cama"] == 1 and f[0]["ingreso"].endswith("Z")
    assert censo.refrescar(AHORA, f) == {"ok": True, "ocupadas": 6}


def test_visibles_ocupan_o_salieron_hace_menos_de_7_dias_y_ordenan_por_cama(db):
    def fila(pid, cama):
        return {"pid": pid, "cama": cama, "ingreso": iso(AHORA), "sexo": "M", "edad": 30}

    censo.refrescar(AHORA - timedelta(days=9), [fila("viejo", 20)])
    censo.refrescar(AHORA - timedelta(days=3), [fila("reciente", 15)])
    censo.refrescar(AHORA, [fila("c10", 10), fila("c2", 2)])
    v = censo.visibles(AHORA)
    assert [p["pid"] for p in v] == ["c2", "c10", "reciente"]  # cama numérica: 2 antes que 10
    assert [p["ocupando"] for p in v] == [True, True, False]
    assert set(v[0]) == {"pid", "cama", "ingreso", "sexo", "rangoEdad", "ocupando", "vistoEn"}
    assert all(type(p["cama"]) is int for p in v)


def test_misma_cama_ordena_como_la_hoja_censo(db):
    """Hallado por la paridad (Tarea 8): una cama que se libera y se vuelve a ocupar deja dos pacientes con la misma
    cama. Logica.gs ordena por cama con un sort estable sobre la hoja CENSO, que guarda primero las filas del
    origen (en su orden) y después los que ya no aparecen (en su orden anterior): el que ocupa va antes.
    (Desde la revisión M3 de la Etapa 2 un mismo censo no puede traer dos pids en la misma cama: se rechaza.)"""
    censo.refrescar(AHORA, [{"pid": "pid-06", "cama": 6, "ingreso": iso(AHORA - timedelta(days=1)), "sexo": "M"},
                            {"pid": "pid-05", "cama": 5, "ingreso": iso(AHORA - timedelta(days=1)), "sexo": "M"}])
    censo.refrescar(despues(1), [{"pid": "pid-07", "cama": 6, "ingreso": iso(despues(1)), "sexo": None},
                                 {"pid": "pid-00", "cama": 8, "ingreso": iso(despues(1)), "sexo": None}])
    assert [(p["pid"], p["ocupando"]) for p in censo.visibles(despues(2))] == [
        ("pid-05", False), ("pid-07", True), ("pid-06", False), ("pid-00", True)]
    # Al volver, pid-06 pasa a las filas del origen y los que faltan quedan detrás en su orden anterior.
    censo.refrescar(despues(3), [{"pid": "pid-06", "cama": 6, "ingreso": iso(AHORA - timedelta(days=1)), "sexo": "M"}])
    assert [(p["pid"], p["ocupando"]) for p in censo.visibles(despues(4))] == [
        ("pid-05", False), ("pid-06", True), ("pid-07", False), ("pid-00", False)]
