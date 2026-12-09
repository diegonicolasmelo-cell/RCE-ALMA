"""Entrada de Passenger (selector de apps de Python de DirectAdmin): carga `.env` y entrega la aplicación WSGI."""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from kaptus.entorno import cargar_env_del_proyecto  # noqa: E402

cargar_env_del_proyecto(RAIZ)  # antes de importar los ajustes; no imprime nada

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kaptus.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
