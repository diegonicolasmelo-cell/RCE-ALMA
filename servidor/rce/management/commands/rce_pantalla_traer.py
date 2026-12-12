"""`manage.py rce_pantalla_traer [--desde RCE_KINE_DIR]`: copia el index.html de Diego del commit anotado en
`rce/pantalla/diego/HUELLA` (con `git show <commit>:<ruta>`, nunca la carpeta de trabajo) a RCE_PANTALLA_INDEX,
solo si su sha256 es el anotado. El repo de Diego se lee; no se escribe nada en él."""
import hashlib
import os
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from rce.pantalla import pagina


class Command(BaseCommand):
    help = "Trae la copia congelada del index.html de Diego (commit y sha256 de rce/pantalla/diego/HUELLA)."

    def add_arguments(self, parser):
        defecto = os.environ.get("RCE_KINE_DIR") or str(Path.home() / "Developer" / "RCE-KINE")
        parser.add_argument("--desde", default=defecto, help="Repo de Diego (por defecto RCE_KINE_DIR o ~/Developer/RCE-KINE).")

    def handle(self, *args, desde, **opciones):
        commit, ruta, sha = pagina.huella_anotada()
        try:
            datos = subprocess.run(["git", "-C", desde, "show", f"{commit}:{ruta}"], check=True,
                                   capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            raise CommandError(f"No pude leer {ruta} del commit {commit[:7]} en {desde} "
                               "(¿ese repo tiene el commit? indica otro con --desde o RCE_KINE_DIR).") from None
        obtenido = hashlib.sha256(datos).hexdigest()
        if obtenido != sha:
            raise CommandError(f"La huella no calza: {obtenido} (se esperaba {sha}). No se copió nada.")
        destino = Path(settings.RCE_PANTALLA_INDEX).expanduser()
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_suffix(".tmp")
        temporal.write_bytes(datos)
        temporal.replace(destino)
        self.stdout.write(f"Copiado {ruta} de {commit[:7]} a {destino} (sha256 {sha[:12]}…, {len(datos)} bytes).")
