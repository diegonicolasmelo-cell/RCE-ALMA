"""Siembra INVENTADA para scripts/guardias-django.cjs (bloque 4b de la etapa 4; se corre con `manage.py shell -c`).

Es la base de partida de cada guardia de navegador de Diego cuando la pantalla la sirve Django: una kinesióloga de
ensayo con su PIN (para que el puente abra la sesión) y PUENTE_CAMAS camas libres (por defecto 12): el número que
la guardia trae en su `GET_CONFIG_UI → {NUM_CAMAS: n}` simulado. Nada sale de la planilla real: correo @inventado.test y PIN de ensayo.
Cada guardia trabaja sobre una copia de esta base (no se ensucian entre sí)."""
import os

from django.conf import settings
from django.contrib.auth.hashers import make_password

from movil.models import Credencial
from rce.logica import repo

KINE = os.environ.get("PUENTE_CORREO", "kine.guardias@inventado.test")
PIN = os.environ.get("PUENTE_PIN", "1357")

# PUENTE_FIRMA: la firma con que la guardia guarda (el servidor exige la de la sesión; tercera vuelta del puente).
repo.insertar("KINESIOLOGOS", {"FIRMA": os.environ.get("PUENTE_FIRMA") or "KIN", "NOMBRE": "Kine Guardias Inventada", "EMAIL": KINE, "ACTIVO": True})
repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine Guardias Inventada", "rol": "KINE_CLINICO"})
Credencial.objects.update_or_create(correo=KINE, defaults={"pin_hash": make_password(PIN + settings.MOVIL_PIMIENTA)})
CAMAS = int(os.environ.get("PUENTE_CAMAS", "12"))
repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": str(CAMAS)})
# PUENTE_CONFIG='CLAVE=VALOR,…' (diagnóstico, --config del puente): gana sobre lo que Django siembra por defecto.
for par in filter(None, os.environ.get("PUENTE_CONFIG", "").split(",")):
    clave, _, valor = par.partition("=")
    repo.insertar("CONFIG", {"CLAVE": clave.strip(), "VALOR": valor.strip()})
for i in range(1, CAMAS + 1):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
print("sembrado")
