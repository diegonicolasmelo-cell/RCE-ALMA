"""T2: la base clínica va aparte de la de TENS (diseño de la mudanza, 6.1)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections

from rce.enrutador import ALIAS, EnrutadorRce
from rce.pruebas.conftest import con_base

SERVIDOR = Path(__file__).resolve().parents[2]


def test_el_enrutador_manda_rce_a_su_base_y_lo_demas_a_la_de_siempre():
    enrutador = EnrutadorRce()
    for modelo in apps.get_app_config("rce").get_models():
        assert enrutador.db_for_read(modelo) == enrutador.db_for_write(modelo) == ALIAS
    for modelo in apps.get_app_config("tens").get_models():
        assert enrutador.db_for_read(modelo) is None and enrutador.db_for_write(modelo) is None


def test_ninguna_tabla_clinica_migra_en_la_base_de_tens_ni_al_reves():
    enrutador = EnrutadorRce()
    assert enrutador.allow_migrate("default", "rce") is False
    assert enrutador.allow_migrate("rce", "rce") is True
    assert enrutador.allow_migrate("rce_ensayo", "rce") is True
    for aplicacion in ("tens", "coordinacion", "auth", "sessions", "otp_totp"):
        assert enrutador.allow_migrate("rce", aplicacion) is False
        assert enrutador.allow_migrate("rce_ensayo", aplicacion) is False
        assert enrutador.allow_migrate("default", aplicacion) is None


@con_base
def test_las_tablas_quedaron_cada_una_en_su_base():
    def tablas(alias):
        with connections[alias].cursor() as cursor:
            return set(connections[alias].introspection.table_names(cursor))

    clinicas = {m._meta.db_table for m in apps.get_app_config("rce").get_models()}
    de_tens = {m._meta.db_table for m in apps.get_app_config("tens").get_models()}
    assert clinicas <= tablas(ALIAS) and not clinicas & tablas("default")
    assert de_tens <= tablas("default") and not de_tens & tablas(ALIAS)


def _ajustes(entorno: dict) -> subprocess.CompletedProcess:
    """Importa kaptus.settings en un proceso aparte con ese entorno y dice qué bases hay."""
    limpio = {k: v for k, v in os.environ.items() if not k.startswith(("DATABASE", "RCE_", "DJANGO_", "DEBUG", "KAPTUS_"))}
    limpio.update({"SECRET_KEY": "x", "KAPTUS_LLAVE_HASH": "x", "KAPTUS_PIMIENTA": "x", "ALLOWED_HOSTS": "x"})
    limpio.update(entorno)
    return subprocess.run(
        [sys.executable, "-c", "from kaptus import settings; print(sorted(settings.DATABASES))"],
        cwd=SERVIDOR, env=limpio, capture_output=True, text=True)


def test_en_produccion_sin_la_variable_no_hay_base_clinica():
    resultado = _ajustes({})
    assert resultado.returncode == 0 and resultado.stdout.strip() == "['default']"


def test_con_la_variable_hay_base_clinica_y_exige_las_dos_llaves_distintas():
    url = {"DATABASE_RCE_URL": "sqlite:///tmp/no-se-abre.sqlite3"}
    sin_llaves = _ajustes(url)
    assert sin_llaves.returncode != 0 and "RCE_LLAVE_IDENTIDAD" in sin_llaves.stderr
    iguales = _ajustes({**url, "RCE_LLAVE_IDENTIDAD": "a", "RCE_LLAVE_HUELLA_RUT": "a"})
    assert iguales.returncode != 0 and "distintas" in iguales.stderr
    bien = _ajustes({**url, "RCE_LLAVE_IDENTIDAD": "a", "RCE_LLAVE_HUELLA_RUT": "b"})
    assert bien.returncode == 0 and bien.stdout.strip() == "['default', 'rce']"


def test_con_base_clinica_las_llaves_se_exigen_tambien_con_debug():
    """Las llaves de relleno están en el repo: con una base clínica de verdad nunca se usan (revisión del PR #41)."""
    url = {"DATABASE_RCE_URL": "sqlite:///tmp/no-se-abre.sqlite3", "DEBUG": "true"}
    sin_llaves = _ajustes(url)
    assert sin_llaves.returncode != 0 and "RCE_LLAVE_IDENTIDAD" in sin_llaves.stderr
    una_sola = _ajustes({**url, "RCE_LLAVE_IDENTIDAD": "a"})
    assert una_sola.returncode != 0
    bien = _ajustes({**url, "RCE_LLAVE_IDENTIDAD": "a", "RCE_LLAVE_HUELLA_RUT": "b"})
    assert bien.returncode == 0


def test_con_debug_la_base_clinica_es_un_sqlite_propio():
    resultado = _ajustes({"DEBUG": "true"})
    assert resultado.returncode == 0 and resultado.stdout.strip() == "['default', 'rce']"


@pytest.mark.parametrize("comando", ["rce_trasladar", "rce_comprobar"])
def test_sin_base_clinica_los_comandos_se_niegan(monkeypatch, tmp_path, comando):
    from rce.management.commands import _base

    monkeypatch.setattr(_base, "ALIAS", "rce_sin_configurar")  # como en producción sin DATABASE_RCE_URL
    with pytest.raises(CommandError, match="DATABASE_RCE_URL"):
        call_command(comando, str(tmp_path))
