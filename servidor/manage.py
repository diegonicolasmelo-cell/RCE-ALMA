#!/usr/bin/env python
import os
import sys
from pathlib import Path


def main():
    # Mismo .env que Passenger (DATABASE_URL, secretos): así lo ven también el cron y SSH. Ausente = no pasa nada.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from kaptus.entorno import cargar_env_del_proyecto
    cargar_env_del_proyecto(Path(__file__).resolve().parent)
    if len(sys.argv) > 1 and sys.argv[1] == "tens_ensayo":
        # El servidor de ensayo usa siempre sus ajustes propios (base temporal, datos y llave de ensayo).
        os.environ["DJANGO_SETTINGS_MODULE"] = "kaptus.settings_ensayo"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kaptus.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
