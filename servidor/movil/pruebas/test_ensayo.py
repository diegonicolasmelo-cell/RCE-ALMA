"""`manage.py movil_ensayo` (bloque 5): servidor de ensayo para la e2e de la app; nunca con DEBUG apagado."""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError


def test_movil_ensayo_se_niega_sin_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="DEBUG"):
        call_command("movil_ensayo")
