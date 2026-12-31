"""Alta, edición, escritura, censo de ensayo y auditoría de la pantalla de coordinación (Tarea 5, etapa 2)."""
import pytest

from tens.models import Ajuste, Auditoria, CensoEnsayo, Paciente, Persona
from tens.pruebas.fabrica import AHORA
from tens.servicio import coordinacion
from tens.servicio.coordinacion import (alta_persona, auditoria_reciente, codigo_activacion, editar_persona,
                                        guardar_censo_ensayo, poner_escritura)

QUIEN = "m@e.test"


def test_alta_crea_persona_sin_pin_y_audita_sin_nombre(db):
    p = alta_persona("A@e.test ", "Ana Prueba", "T1", "TENS", QUIEN, AHORA)
    assert isinstance(p, Persona)
    assert (p.correo, p.nombre, p.turno, p.rol, p.estado, p.pin) == ("a@e.test", "Ana Prueba", "T1", "TENS", "ACTIVA", "")
    a = Auditoria.objects.get(accion="alta_persona")
    assert (a.quien, a.en) == (QUIEN, AHORA) and "Ana" not in a.detalle and "a@e.test" in a.detalle


def test_alta_rechaza_rol_desconocido(db):
    assert alta_persona("a@e.test", "A", "T1", "JEFA", QUIEN, AHORA) == "ROL"
    assert not Persona.objects.exists()


def test_alta_rechaza_turno_y_formato(db):
    assert alta_persona("a@e.test", "A", "DIA", "TENS", QUIEN, AHORA) == "TURNO"
    assert alta_persona("no-es-correo", "A", "T1", "TENS", QUIEN, AHORA) == "FORMATO"
    assert alta_persona("a@e.test", "   ", "T1", "TENS", QUIEN, AHORA) == "FORMATO"
    assert alta_persona("a@e.test", "x" * 121, "T1", "TENS", QUIEN, AHORA) == "FORMATO"
    assert alta_persona(None, "A", "T1", "TENS", QUIEN, AHORA) == "FORMATO"
    assert not Persona.objects.exists()


def test_alta_normaliza_correo_y_rechaza_repetido(db):
    assert isinstance(alta_persona("A@E.test", "A", "T1", "COORDINACION", QUIEN, AHORA), Persona)
    assert alta_persona(" a@e.TEST ", "Otra", "T2", "TENS", QUIEN, AHORA) == "CORREO_REPETIDO"
    assert Persona.objects.count() == 1


def test_editar_persona(db):
    p = alta_persona("a@e.test", "A", "T1", "TENS", QUIEN, AHORA)
    assert editar_persona(p.pk, "Ana B", "T3", "COORDINACION", QUIEN, AHORA) is True
    p.refresh_from_db()
    assert (p.nombre, p.turno, p.rol) == ("Ana B", "T3", "COORDINACION")
    assert Auditoria.objects.filter(accion="editar_persona", quien=QUIEN).count() == 1
    assert editar_persona(p.pk, "Ana", "T9", "TENS", QUIEN, AHORA) == "TURNO"
    assert editar_persona(p.pk, "Ana", "T1", "X", QUIEN, AHORA) == "ROL"
    assert editar_persona(p.pk + 99, "Ana", "T1", "TENS", QUIEN, AHORA) is False


def test_poner_escritura_falso_hace_que_sincronizar_responda_solo_lectura(sesion_tens1, ahora_ok, sincronizar_con,
                                                                         registro, censo_de_seis):
    poner_escritura(False, QUIEN, AHORA)
    assert sincronizar_con(sesion_tens1, [registro(id="z1")]) == {"ok": False, "error": "SOLO_LECTURA"}
    assert Auditoria.objects.get(accion="escritura").quien == QUIEN
    poner_escritura(True, QUIEN, AHORA)
    assert sincronizar_con(sesion_tens1, [registro(id="z1")])["ok"] is True


def test_codigo_emitido_audita_quien_y_no_el_codigo(dotacion):
    c = codigo_activacion("tens1@ensayo.cl", AHORA, quien=QUIEN)
    a = Auditoria.objects.filter(accion="codigo_emitido").last()
    assert a.quien == QUIEN and c not in a.detalle


def test_las_funciones_de_etapa_1_siguen_con_coordinacion_por_defecto(dotacion):
    codigo_activacion("tens1@ensayo.cl", AHORA)
    coordinacion.desbloquear("tens1@ensayo.cl", AHORA)
    coordinacion.desactivar("tens1@ensayo.cl", AHORA)
    assert set(Auditoria.objects.values_list("quien", flat=True)) == {"coordinacion"}


def test_desbloquear_y_desactivar_auditan_quien(dotacion):
    coordinacion.desbloquear("tens1@ensayo.cl", AHORA, quien=QUIEN)
    coordinacion.desactivar("tens1@ensayo.cl", AHORA, quien=QUIEN)
    assert set(Auditoria.objects.values_list("quien", flat=True)) == {QUIEN}


FILAS = [{"pid": "pid-90", "cama": 1, "ingreso": "2026-12-05T10:00:00-03:00", "sexo": "F", "edad": 67},
         {"pid": "pid-91", "cama": 2, "ingreso": "2026-12-06T10:00:00-03:00", "sexo": None, "edad": None}]


def test_guardar_censo_ensayo_guarda_refresca_y_audita(db):
    r = guardar_censo_ensayo(FILAS, QUIEN, AHORA)
    assert r == {"ok": True, "ocupadas": 2}
    assert sorted(CensoEnsayo.objects.values_list("pid", flat=True)) == ["pid-90", "pid-91"]
    assert sorted(Paciente.objects.filter(ocupando=True).values_list("pid", flat=True)) == ["pid-90", "pid-91"]
    a = Auditoria.objects.get(accion="censo_ensayo")
    assert a.quien == QUIEN and a.detalle == "2 filas"


def test_guardar_censo_ensayo_con_fila_mala_no_toca_el_censo(db):
    guardar_censo_ensayo(FILAS, QUIEN, AHORA)
    antes = sorted(Paciente.objects.values_list("pid", "cama", "rango_edad"))
    mala = FILAS[:1] + [{"pid": "pid-92", "cama": 0, "ingreso": "2026-12-06T10:00:00-03:00"}]
    assert guardar_censo_ensayo(mala, QUIEN, AHORA) == {"ok": False, "error": "FORMATO_CENSO"}
    assert sorted(Paciente.objects.values_list("pid", "cama", "rango_edad")) == antes
    assert sorted(CensoEnsayo.objects.values_list("pid", flat=True)) == ["pid-90", "pid-91"]
    assert Auditoria.objects.filter(accion="censo_ensayo").count() == 1


def test_auditoria_reciente_es_la_mas_nueva_primero_y_acota(dotacion):
    for i in range(5):
        Auditoria.objects.create(en=AHORA.replace(minute=i), quien="x", accion=f"a{i}", detalle="")
    assert [a.accion for a in auditoria_reciente(3)] == ["a4", "a3", "a2"]
    assert len(auditoria_reciente()) == 5


@pytest.fixture
def ahora_ok(db):
    from tens import reloj
    reloj.fijar(AHORA)
    yield
    reloj.fijar(None)


def test_guardar_censo_ensayo_con_el_censo_real_no_toca_nada(db):
    guardar_censo_ensayo(FILAS, QUIEN, AHORA)
    antes = list(Paciente.objects.order_by("pid").values())
    Ajuste.objects.create(clave="origenCenso", valor="RCE")
    assert guardar_censo_ensayo(FILAS[:1], QUIEN, AHORA) == {"ok": False, "error": "CENSO_APAGADO"}
    assert list(Paciente.objects.order_by("pid").values()) == antes
