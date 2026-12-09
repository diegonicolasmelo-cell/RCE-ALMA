#!/usr/bin/env python
import os
import sys


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "tens_ensayo":
        # El servidor de ensayo usa siempre sus ajustes propios (base temporal, datos y llave de ensayo).
        os.environ["DJANGO_SETTINGS_MODULE"] = "kaptus.settings_ensayo"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kaptus.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
