"""Ajustes para pytest: DEBUG encendido y valores de ensayo NO secretos."""
import os

os.environ["DEBUG"] = "true"

from .settings import *  # noqa: E402,F401,F403
