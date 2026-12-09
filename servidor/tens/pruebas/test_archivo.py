"""tensArchivar con la diferencia deliberada 4: marca archivado_en, no mueve de tabla."""
from datetime import datetime, timedelta, timezone

from tens.formato import iso
from tens.models import Auditoria, Registro
from tens.pruebas.fabrica import AHORA
from tens.servicio import archivo, censo


def hace(dias, base=AHORA):
    return base - timedelta(days=dias)


def filas(*pids):
    return [{"pid": p, "cama": i + 1, "ingreso": iso(AHORA - timedelta(days=30)), "sexo": "F", "edad": 40}
            for i, p in enumerate(pids)]


def nuevo(id, pid, cursor):
    return Registro.objects.create(id=id, pid=pid, cama=1, tipo="PERDIDA", hora_control=cursor, clase="DIURESIS",
                                   ml=100, recibido_en=cursor, cursor_en=cursor)


def test_archivar_marca_solo_registros_de_pacientes_fuera_del_censo_hace_mas_de_7_dias(db):
    t0 = datetime(2026, 11, 20, 13, 0, tzinfo=timezone.utc)
    for i, pid in enumerate(("pid-01", "pid-02", "pid-03"), 1):
        nuevo(f"h{i}", pid, hace(10, t0))
    # pid-02 sale del censo el 20-nov; pid-03 sale el 5-dic; pid-01 sigue hospitalizado.
    censo.refrescar(t0, filas("pid-01", "pid-02", "pid-03"))
    censo.refrescar(datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc), filas("pid-01", "pid-03"))
    censo.refrescar(datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc), filas("pid-01"))
    r = archivo.archivar(AHORA)
    assert r == {"ok": True, "movidos": 1}
    assert dict(Registro.objects.values_list("id", "archivado_en")) == {"h1": None, "h2": AHORA, "h3": None}
    a = Auditoria.objects.get(accion="archivar")
    assert (a.quien, a.detalle, a.en) == ("coordinacion", "1 registros", AHORA)


def test_archivar_dos_veces_no_vuelve_a_marcar(db):
    nuevo("h1", "pid-02", hace(10))
    censo.refrescar(hace(9), filas("pid-02"))
    censo.refrescar(hace(8), filas("pid-01"))
    assert archivo.archivar(AHORA)["movidos"] == 1
    despues = AHORA + timedelta(hours=1)
    assert archivo.archivar(despues) == {"ok": True, "movidos": 0}
    assert Registro.objects.get(id="h1").archivado_en == AHORA
    assert Auditoria.objects.filter(accion="archivar").count() == 2


def test_archivar_sin_nada_audita_cero(db):
    assert archivo.archivar(AHORA) == {"ok": True, "movidos": 0}
    assert Auditoria.objects.get(accion="archivar").detalle == "0 registros"
