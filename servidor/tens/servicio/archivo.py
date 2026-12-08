"""Archivo de registros (porta tensArchivar). Diferencia deliberada 4: no mueve de tabla, marca archivado_en."""
from datetime import datetime, timedelta

from tens.models import Paciente, Registro
from tens.servicio import acceso, config

DIAS_ARCHIVO = 7


def archivar(ahora: datetime) -> dict:
    """Marca archivado_en (ahora) en los registros, aún no archivados, de pacientes que no ocupan cama y se
    vieron por última vez hace más de 7 días (R19). Audita «archivar» con el conteo, sin datos de paciente."""
    limite = ahora - timedelta(days=DIAS_ARCHIVO)

    def dentro():
        fuera = Paciente.objects.filter(ocupando=False, visto_en__lt=limite).values_list("pid", flat=True)
        n = Registro.objects.filter(pid__in=list(fuera), archivado_en__isnull=True).update(archivado_en=ahora)
        config.auditar(ahora, "coordinacion", "archivar", f"{n} registros")
        return {"ok": True, "movidos": n}

    return acceso._bajo_candado(dentro)
