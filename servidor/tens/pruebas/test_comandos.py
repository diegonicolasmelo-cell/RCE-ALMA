import re

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from tens.models import CensoEnsayo, Paciente, Persona, Registro
from tens.pruebas.fabrica import AHORA


def test_comando_tens_codigo_imprime_solo_el_codigo(db, dotacion, capsys):
    call_command("tens_codigo", "tens1@ensayo.cl")
    salida = capsys.readouterr().out
    assert re.fullmatch(r"[0-9A-F]{8}\n", salida)


def test_el_codigo_del_comando_sirve_para_activar(db, dotacion, llave, capsys):
    from tens.servicio import acceso

    call_command("tens_codigo", "tens1@ensayo.cl")
    codigo = capsys.readouterr().out.strip()
    r = acceso.activar({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": "1234"}, AHORA)
    assert r["ok"] is True


def test_tens_codigo_de_correo_inexistente_falla_sin_datos(db, capsys):
    with pytest.raises(CommandError) as e:
        call_command("tens_codigo", "nadie@ensayo.cl")
    assert "nadie" not in str(e.value)
    assert capsys.readouterr().out == ""


def test_tens_desbloquear(db, dotacion):
    Persona.objects.filter(correo="tens1@ensayo.cl").update(bloqueada=True, fallos=5)
    call_command("tens_desbloquear", "tens1@ensayo.cl")
    p = Persona.objects.get(correo="tens1@ensayo.cl")
    assert p.bloqueada is False and p.fallos == 0
    with pytest.raises(CommandError):
        call_command("tens_desbloquear", "nadie@ensayo.cl")


def test_tens_desactivar_cierra_sesiones(db, dotacion, sesion_tens1):
    from tens.servicio import acceso

    call_command("tens_desactivar", "tens1@ensayo.cl")
    assert Persona.objects.get(correo="tens1@ensayo.cl").estado == "DESACTIVADA"
    assert acceso.sesion_vigente(sesion_tens1, AHORA) is None
    with pytest.raises(CommandError):
        call_command("tens_desactivar", "nadie@ensayo.cl")


def test_tens_refrescar_censo_desde_censo_ensayo(db, censo_de_seis, capsys):
    CensoEnsayo.objects.filter(pid="pid-06").delete()
    call_command("tens_refrescar_censo")
    assert "5 camas" in capsys.readouterr().out
    assert Paciente.objects.filter(ocupando=True).count() == 5


def test_tens_archivar(db, capsys):
    call_command("tens_archivar")
    assert "archivados: 0" in capsys.readouterr().out
    assert Registro.objects.count() == 0
