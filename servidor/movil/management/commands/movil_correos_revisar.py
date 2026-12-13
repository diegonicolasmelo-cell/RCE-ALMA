"""Revisa los correos de la dotación antes de encender MOVIL_CODIGO_CORREO: a uno mal escrito no le llegaría el código.
Solo conteos; con `--filas`, los números de fila de MOVIL_USUARIOS. Nunca muestra un correo ni un nombre."""
from difflib import SequenceMatcher

from django.core.management.base import BaseCommand

from movil import codigo, dotacion
from rce.logica import js, repo

# Los que la gente usa de verdad; uno parecido a estos, pero distinto, suele ser un error de tipeo.
DOMINIOS = ("gmail.com", "hotmail.com", "hotmail.cl", "hotmail.es", "outlook.com", "outlook.cl", "outlook.es", "live.com",
            "live.cl", "yahoo.com", "yahoo.es", "yahoo.cl", "icloud.com", "me.com", "msn.com", "redsalud.gob.cl",
            "redsalud.gov.cl", "minsal.cl")


def _sospechoso(correo: str) -> bool:
    dominio = correo.rpartition("@")[2]
    return dominio not in DOMINIOS and any(SequenceMatcher(None, dominio, d).ratio() >= 0.85 for d in DOMINIOS)


class Command(BaseCommand):
    help = "Cuenta los correos de la dotación del celular que no servirían para recibir un código. No muestra ninguno."

    def add_arguments(self, parser):
        parser.add_argument("--filas", action="store_true", help="agrega los números de fila de cada problema")

    def handle(self, *args, filas=False, **opciones):
        casos = {"vacios": [], "mal_escritos": [], "repetidos": [], "sin_nombre": [], "dominio_sospechoso": []}
        vistos, total = set(), 0
        for fila, celdas in repo.leer_con_fila(dotacion.HOJA):
            total += 1
            correo = dotacion.correo_normal(celdas.get("correo", ""))
            if not js.recortar(js.texto(js.o(celdas.get("nombre", ""), ""))):
                casos["sin_nombre"].append(fila)
            if not correo:
                casos["vacios"].append(fila)
                continue
            if correo in vistos:
                casos["repetidos"].append(fila)
            vistos.add(correo)
            if not codigo.correo_valido(correo):
                casos["mal_escritos"].append(fila)
            elif _sospechoso(correo):
                casos["dominio_sospechoso"].append(fila)
        self.stdout.write(" ".join([f"total={total}"] + [f"{caso}={len(f)}" for caso, f in casos.items()]))
        if filas:
            for caso, numeros in casos.items():
                self.stdout.write(f"{caso}: {', '.join(map(str, numeros))}")
