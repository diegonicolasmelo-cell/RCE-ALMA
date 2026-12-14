"""Espejo de la cama (ULT_* y TS_DATOS_VA) que quedó de otro paciente: su fecha cae fuera de la hospitalización de quien
ocupa la cama o, si no lleva fecha, ese paciente no tiene un registro propio que lo respalde (`rce/logica/rango.py`).

    python manage.py rce_limpiar_espejo            (solo mira: número de cama y campo)
    python manage.py rce_limpiar_espejo --escribir

Nunca muestra valores, fechas ni pacientes. Con --escribir vacía esos campos, con una línea de bitácora por cama en la misma
transacción; las mediciones (EVALUACIONES) no se tocan. Es un cambio de datos: en producción exige el OK de Manuel."""
from django.core.management.base import BaseCommand, CommandError

from rce.logica import auditoria, camas, rango, repo
from tens import reloj

from ._base import alias_clinico


def _hallar(ahora) -> list:
    todas = camas.leer_todos("CAMAS_ESTADO")
    return [(c, campos) for c, campos in zip(todas, rango.campos_ajenos(todas, ahora)) if campos]


class Command(BaseCommand):
    help = "Lista los campos del espejo de la cama fuera de la hospitalización y, con --escribir, los vacía."

    def add_arguments(self, parser):
        parser.add_argument("--escribir", action="store_true")

    def handle(self, *args, escribir: bool, **opciones):
        alias_clinico()
        ahora = reloj.ahora()
        hallado = []

        def limpiar():
            for c, campos in _hallar(ahora):   # se vuelve a mirar bajo el candado
                id_cama = camas.s(c["ID_CAMA"])
                if not repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, dict.fromkeys(campos, "")):
                    raise RuntimeError("cama sin fila")
                auditoria.auditar(ahora, accion="LIMPIAR_ESPEJO", entidad="CAMAS_ESTADO", id_entidad=id_cama,
                                  patient_id=camas.s(c["PATIENT_ID"]),
                                  resumen="Espejo fuera de la hospitalización, vaciado: " + ", ".join(campos))
                hallado.append((c, campos))
            return camas.ok({})

        if escribir:
            r = camas.con_candado("rce_limpiar_espejo", limpiar)
            if not r.get("ok"):
                raise CommandError("No se cambió nada: la base no dejó terminar o hay otra escritura en curso. Repítelo.")
        else:
            hallado = _hallar(ahora)
        for c, campos in hallado:
            self.stdout.write(f"Cama {camas.s(c['ID_CAMA'])}: {', '.join(campos)}")
        if not hallado:
            self.stdout.write("Nada fuera de la hospitalización en las camas ocupadas.")
        elif escribir:
            self.stdout.write(f"Vaciado en {len(hallado)} cama(s).")
        else:
            self.stdout.write(f"{len(hallado)} cama(s). No se escribió nada: para vaciarlos, --escribir.")
