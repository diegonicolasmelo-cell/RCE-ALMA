import json
from datetime import datetime, timezone
from importlib import import_module

import pytest
from django.apps import apps
from django.db import IntegrityError, transaction

from tens.formato import paciente_a_json, registro_a_json
from tens.models import Ajuste, Auditoria, Candado, CensoEnsayo, Paciente, Persona, Registro, Sesion

CLAVES_REGISTRO = ["id", "pid", "cama", "tipo", "horaControl", "tempC", "clase", "ml", "detalle",
                   "noMedida", "obs",
                   "autor", "corrige", "anulado", "motivo", "recibidoEn", "revisar"]
CLAVES_PACIENTE = ["pid", "cama", "ingreso", "sexo", "rangoEdad", "ocupando", "vistoEn"]
H = datetime(2026, 12, 10, 12, 0, 0, 123000, tzinfo=timezone.utc)


def un_registro(**p):
    base = dict(id="r1", pid="pid-01", cama=1.0, tipo="TEMPERATURA", hora_control=H, temp_c=36.5, autor="a@x.cl",
                recibido_en=H, cursor_en=H)
    base.update(p)
    return Registro.objects.create(**base)


@pytest.mark.django_db
def test_registro_a_json_claves_y_numeros():
    j = registro_a_json(un_registro())
    assert list(j) == CLAVES_REGISTRO
    assert json.dumps(j["cama"]) == "1" and j["tempC"] == 36.5
    assert j["recibidoEn"].endswith("Z") and len(j["recibidoEn"]) == 24
    assert j["horaControl"] == "2026-12-10T12:00:00.123Z"
    assert j["ml"] is None and j["clase"] is None and j["corrige"] is None and j["noMedida"] is None
    assert j["anulado"] is False and j["revisar"] is False


@pytest.mark.django_db
def test_registro_a_json_perdida_ml_entero_y_cama_decimal():
    r = un_registro(id="r2", tipo="PERDIDA", temp_c=None, clase="DIURESIS", ml=250, cama=2.5, corrige="r1")
    j = registro_a_json(Registro.objects.get(pk=r.pk))
    assert json.dumps(j["ml"]) == "250" and j["tempC"] is None and j["cama"] == 2.5 and j["corrige"] == "r1"
    assert json.dumps(registro_a_json(un_registro(id="r3", temp_c=37.0))["tempC"]) == "37"


@pytest.mark.django_db
def test_registro_vacios_como_hoja():
    # En la hoja una celda vacía de texto sale null: corrige "" también.
    r = un_registro(id="r4", corrige="", obs="")
    j = registro_a_json(r)
    assert j["corrige"] is None and j["obs"] is None


@pytest.mark.django_db
def test_registro_id_unico_y_archivado_nulo():
    r = un_registro()
    assert r.archivado_en is None
    with pytest.raises(IntegrityError), transaction.atomic():
        un_registro()


@pytest.mark.django_db
def test_paciente_a_json_no_lleva_campos_extra():
    p = Paciente.objects.create(pid="pid-01", cama=3.0, ingreso=H, sexo="F", rango_edad="60–64", ocupando=True, visto_en=H)
    j = paciente_a_json(p)
    assert list(j) == CLAVES_PACIENTE
    assert json.dumps(j["cama"]) == "3" and j["sexo"] == "F" and j["ingreso"] == "2026-12-10T12:00:00.123Z"
    p2 = Paciente.objects.create(pid="pid-02", cama=4, ingreso=H, sexo="X", rango_edad="", ocupando=False, visto_en=H)
    assert paciente_a_json(p2)["sexo"] is None and paciente_a_json(p2)["rangoEdad"] == ""


def test_paciente_sin_datos_identificables():
    nombres = {c.name for c in Paciente._meta.get_fields()}
    assert nombres == {"pid", "cama", "ingreso", "sexo", "rango_edad", "ocupando", "visto_en", "orden"}
    for prohibido in ("edad", "nombre", "rut", "diagnostico"):
        assert prohibido not in nombres


@pytest.mark.django_db
def test_candado_existe_tras_migrar():
    # Se corre la migración aquí: las pruebas con transaction=True vacían las tablas y, en paralelo, pueden ir antes.
    Candado.objects.all().delete()
    for _ in range(2):   # repetirla no duplica
        for operacion in import_module("tens.migrations.0002_candado").Migration.operations:
            operacion.code(apps, None)
    assert Candado.objects.filter(pk=1).count() == 1
    assert Candado.objects.select_for_update().get(pk=1).id == 1


@pytest.mark.django_db
def test_persona_correo_en_minusculas_y_unico():
    p = Persona.objects.create(correo="Tens1@Ensayo.CL", nombre="Ensayo", turno="DIA")
    assert p.correo == "tens1@ensayo.cl" and p.rol == "TENS" and p.estado == "ACTIVA"
    assert p.pin == "" and p.fallos == 0 and p.bloqueada is False and p.codigo_huella == ""
    with pytest.raises(IntegrityError), transaction.atomic():
        Persona.objects.create(correo="TENS1@ensayo.cl", nombre="Otra", turno="NOCHE")


@pytest.mark.django_db
def test_persona_correo_mayusculas_no_entra_por_update_directo():
    Persona.objects.create(correo="a@x.cl", nombre="A", turno="DIA")
    with pytest.raises(IntegrityError), transaction.atomic():
        Persona.objects.filter(correo="a@x.cl").update(correo="A@X.CL")


@pytest.mark.django_db
def test_sesion_huella_unica_y_cerrada_nula():
    p = Persona.objects.create(correo="a@x.cl", nombre="A", turno="DIA")
    s = Sesion.objects.create(huella="h1", persona=p, abierta=H, vence=H, equipo="e")
    assert s.cerrada is None
    with pytest.raises(IntegrityError), transaction.atomic():
        Sesion.objects.create(huella="h1", persona=p, abierta=H, vence=H, equipo="e")


@pytest.mark.django_db
def test_ajuste_auditoria_censo_ensayo():
    Ajuste.objects.create(clave="k", valor="v")
    Auditoria.objects.create(en=H, quien="", accion="x", detalle="")
    CensoEnsayo.objects.create(pid="pid-01", cama=1.0, ingreso=H, sexo="F", edad=61)
    assert Ajuste.objects.get(pk="k").valor == "v"


def test_cursor_en_tiene_indice():
    assert Registro._meta.get_field("cursor_en").db_index is True
