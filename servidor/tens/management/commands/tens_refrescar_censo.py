from django.core.management.base import BaseCommand, CommandError

from tens import reloj
from tens.servicio import censo


class Command(BaseCommand):
    help = ("Refresca la copia del censo desde su origen: CensoEnsayo (por defecto) o CAMAS_ESTADO del RCE con el "
            "Ajuste origenCenso=RCE.")

    def handle(self, *args, **opciones):
        r = censo.refrescar_desde_origen(reloj.ahora())
        if not r.get("ok"):
            if r.get("error") == "OCUPADO_REINTENTAR":
                raise CommandError("No se pudo refrescar el censo: la base está ocupada; reintenta en un momento.")
            if r.get("error") == "SIN_BASE_CLINICA":
                raise CommandError("No se pudo refrescar el censo: origenCenso=RCE y este servidor no tiene la base "
                                   "clínica.")
            raise CommandError("No se pudo refrescar el censo: el origen tiene un formato inválido.")
        self.stdout.write(f"Censo refrescado: {r['ocupadas']} camas ocupadas.")
