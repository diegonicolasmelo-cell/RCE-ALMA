"""Siembra INVENTADA para e2e/rce-pantalla.cjs (se corre con `manage.py shell -c`). Nada sale de la planilla real:
correos @inventado.test, un PIN de ensayo y tres camas. La cama 1 trae en NOMBRE y DIAGNOSTICO un texto con
<img onerror> para comprobar que no se ejecuta (XSS almacenado, bloque 4a 4c). Con E2E_PASO=cambiar_paciente
simula otra pestaña que dio de alta e ingresó a otro paciente en la cama 1."""
import os

from django.conf import settings
from django.contrib.auth.hashers import make_password

from movil.models import Credencial
from rce.logica import repo

KINE, PIN = "kine.e2e@inventado.test", os.environ.get("E2E_PIN", "2468")
XSS = "<img src=x onerror=window.__xss=(window.__xss||0)+1>"

if os.environ.get("E2E_PASO") == "cambiar_paciente":
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        **repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1"), "PATIENT_ID": "pid-e2e-otro", "NOMBRE": "Otro " + XSS})
else:
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KE2E", "NOMBRE": "Kine E2E Inventada", "EMAIL": KINE, "ACTIVO": True})
    repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine E2E Inventada", "rol": "KINE_CLINICO"})
    Credencial.objects.update_or_create(correo=KINE, defaults={"pin_hash": make_password(PIN + settings.MOVIL_PIMIENTA)})
    for i in range(1, 4):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        "ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-e2e-1", "FECHA_INGRESO": "2026-12-01",
        "NOMBRE": "Paciente " + XSS, "DIAGNOSTICO": "Dx " + XSS, "VIA_AEREA": "Natural", "SOPORTE": "Ambiente"})
print("sembrado")
