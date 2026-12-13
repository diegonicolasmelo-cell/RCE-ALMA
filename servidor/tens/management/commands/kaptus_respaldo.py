from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import respaldo


class Command(BaseCommand):
    help = ("Respaldo diario (cron 03:45): vuelca la base de TENS y, si está configurada, la clínica (rce); cifra cada una "
            "con age y la sube con rclone; conserva 30 diarios y 12 mensuales de cada una. Con --solo-local deja el cifrado en ~/kaptus-data/predeploy sin subir ni rotar.")

    def add_arguments(self, parser):
        parser.add_argument("--solo-local", action="store_true",
                            help="Cifra a KAPTUS_RESPALDO_PREDEPLOY (respaldo previo al despliegue); no sube ni rota.")

    def handle(self, *args, **opciones):
        falla = None
        try:
            hechos = respaldo.respaldar(reloj.ahora(), solo_local=opciones["solo_local"])
        except respaldo.FallaRespaldo as e:
            falla, hechos = e, e.hechos
        for r in hechos:  # también las que quedaron bien cuando otra falló
            if opciones["solo_local"]:
                self.stdout.write(f"Respaldo local: {r['archivo']} ({r['bytes']} bytes cifrados).")
            else:
                self.stdout.write(f"Respaldo: {r['archivo']} ({r['bytes']} bytes cifrados), "
                                  f"mensual {'sí' if r['mensual'] else 'no'}, {r['borrados']} archivos rotados.")
        if falla:
            raise CommandError(f"Respaldo FALLIDO: {falla}")
