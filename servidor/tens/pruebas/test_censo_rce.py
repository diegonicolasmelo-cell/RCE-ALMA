"""El censo de TENS desde CAMAS_ESTADO (Tarea 4).

Todo inventado: pids pid-inventado-NNNN y «Paciente Inventado …»."""
from types import SimpleNamespace

import pytest
from django.conf import settings as ajustes

from rce.enrutador import ALIAS
from rce.logica import repo
from tens.formato import leer_iso
from tens.models import Ajuste, Auditoria, CensoEnsayo, Paciente
from tens.pruebas.fabrica import AHORA, f
from tens.servicio import censo, censo_rce

con_bases = pytest.mark.django_db(databases=["default", ALIAS])

UNO = {"OCUPADA": True, "STATUS_CAMA": "Ocupada", "PATIENT_ID": "pid-inventado-0001",
       "NOMBRE": "Paciente Inventado Uno", "RUT": "11111111-1", "DIAGNOSTICO": "Diagnóstico inventado",
       "EDAD": 67, "SEXO": "F", "FECHA_INGRESO": "2026-12-06", "TS_INGRESO": "2026-12-06 14:30"}
DOS = {"OCUPADA": True, "STATUS_CAMA": "Ocupada", "PATIENT_ID": "pid-inventado-0002",
       "NOMBRE": "Paciente Inventado Dos", "RUT": "22222222-2", "EDAD": 45, "SEXO": "M",
       "FECHA_INGRESO": "2026-12-07", "TS_INGRESO": "2026-12-07 09:00"}


def sembrar(ocupadas, total=6):
    for i in range(1, total + 1):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False, **ocupadas.get(i, {})})


def origen_rce():
    Ajuste.objects.create(clave="origenCenso", valor="RCE")


@con_bases
def test_filas_sin_identidad():
    sembrar({2: UNO, 5: DOS})
    filas = censo_rce.filas_desde_rce(AHORA)
    assert [(x["pid"], x["cama"]) for x in filas] == [("pid-inventado-0001", 2), ("pid-inventado-0002", 5)]
    for x in filas:
        assert set(x) == {"pid", "cama", "ingreso", "sexo", "edad"}
        assert x["ingreso"].endswith("-03:00")
    assert leer_iso(filas[0]["ingreso"]) == f(6, 14, 30)
    assert "Inventado" not in str(filas) and "11111111" not in str(filas)


@con_bases
def test_refrescar_desde_rce():
    sembrar({2: UNO, 5: DOS})
    origen_rce()
    assert censo.refrescar_desde_origen(AHORA) == {"ok": True, "ocupadas": 2}
    p = Paciente.objects.get(pid="pid-inventado-0001")
    assert (p.cama, p.rango_edad, p.sexo, p.ocupando) == (2, "65–69", "F", True)
    assert p.ingreso == f(6, 14, 30)
    for q in Paciente.objects.all():
        assert "Inventado Uno" not in str(vars(q)) and "11111111" not in str(vars(q))


@con_bases
def test_pid_en_dos_camas():
    """Censo a medio traslado: el mismo PATIENT_ID en dos camas rechaza todo y la copia queda como estaba."""
    sembrar({2: UNO, 5: DOS})
    origen_rce()
    assert censo.refrescar_desde_origen(AHORA)["ok"] is True
    antes = sorted(Paciente.objects.values_list("pid", "cama", "ocupando", "visto_en"))
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "4", {**UNO})  # pid-inventado-0001 también en la 4
    r = censo.refrescar_desde_origen(f(8, 10, 1))
    assert r == {"ok": False, "error": "FORMATO_CENSO"}
    assert sorted(Paciente.objects.values_list("pid", "cama", "ocupando", "visto_en")) == antes
    assert Auditoria.objects.filter(accion="censo_rechazado").count() == 1


@con_bases
def test_sin_base_clinica(monkeypatch):
    origen_rce()
    CensoEnsayo.objects.create(pid="pid-inventado-0009", cama=1, ingreso=AHORA, sexo="F", edad=50)
    monkeypatch.setattr(censo_rce, "settings", SimpleNamespace(
        DATABASES={"default": ajustes.DATABASES["default"]}, KAPTUS_ZONA=ajustes.KAPTUS_ZONA))
    with pytest.raises(censo_rce.SinBaseClinica):
        censo_rce.filas_desde_rce(AHORA)
    assert censo.refrescar_desde_origen(AHORA) == {"ok": False, "error": "SIN_BASE_CLINICA"}
    assert Paciente.objects.count() == 0 and Auditoria.objects.count() == 0


@con_bases
def test_origen_por_defecto_es_ensayo():
    sembrar({2: UNO})
    CensoEnsayo.objects.create(pid="pid-inventado-0009", cama=1, ingreso=AHORA, sexo="F", edad=50)
    assert censo.refrescar_desde_origen(AHORA) == {"ok": True, "ocupadas": 1}
    assert list(Paciente.objects.values_list("pid", flat=True)) == ["pid-inventado-0009"]
    Ajuste.objects.create(clave="origenCenso", valor="ensayo")
    assert censo.refrescar_desde_origen(AHORA)["ok"] is True
    assert list(Paciente.objects.filter(ocupando=True).values_list("pid", flat=True)) == ["pid-inventado-0009"]


@con_bases
def test_el_comando_usa_el_origen(capsys):
    from django.core.management import call_command
    sembrar({2: UNO, 5: DOS})
    origen_rce()
    call_command("tens_refrescar_censo")
    assert "2 camas" in capsys.readouterr().out
    assert Paciente.objects.filter(ocupando=True).count() == 2


@con_bases
def test_ingreso_ilegible_usa_ahora_y_no_ciega_el_censo():
    """I3: una cama ocupada sin TS_INGRESO ni FECHA_INGRESO legibles no deja a toda la unidad sin censo: su ingreso
    es `ahora` (lo anterior a ese momento queda a revisar) y queda una línea de auditoría con la cama, sin el pid."""
    malo = {**DOS, "PATIENT_ID": "pid-inventado-0007", "TS_INGRESO": "", "FECHA_INGRESO": "otra forma"}
    sembrar({2: UNO, 5: DOS, 6: malo})
    origen_rce()
    ahora = f(8, 2)
    assert censo.refrescar_desde_origen(ahora) == {"ok": True, "ocupadas": 3}
    assert Paciente.objects.get(pid="pid-inventado-0007").ingreso == ahora
    assert Paciente.objects.get(pid="pid-inventado-0001").ingreso == f(6, 14, 30)
    lineas = list(Auditoria.objects.filter(accion="censo_ingreso_faltante").values_list("detalle", flat=True))
    assert lineas == ["cama 6"]
    assert not Auditoria.objects.filter(accion="censo_rechazado").exists()


@con_bases
def test_la_lectura_del_rce_va_dentro_del_candado(monkeypatch):
    """M2: la foto de CAMAS_ESTADO se toma con el candado de TENS ya tomado, para que dos refrescos cruzados no apliquen
    una foto vieja después de una nueva."""
    from contextlib import contextmanager

    from tens.servicio import acceso
    sembrar({2: UNO})
    origen_rce()
    tomado = []
    original = acceso.candado

    @contextmanager
    def candado_espia():
        with original():
            tomado.append(1)
            try:
                yield
            finally:
                tomado.pop()

    leer = censo_rce.filas_desde_rce
    vistos = []

    def espia(*a, **k):
        vistos.append(bool(tomado))
        return leer(*a, **k)

    monkeypatch.setattr(acceso, "candado", candado_espia)
    monkeypatch.setattr(censo_rce, "filas_desde_rce", espia)
    assert censo.refrescar_desde_origen(AHORA)["ok"] is True
    assert vistos == [True]
