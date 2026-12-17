"""Cuentas inventadas para la prueba de carga. Se corre en el servidor por `manage.py shell` (ver `prueba-80.cjs`).
MODO: crear (imprime las cuentas por la salida), borrar o contar. Solo toca correos que terminan en DOMINIO."""
import json
import secrets

from django.contrib.auth.hashers import make_password

from movil import ingreso
from movil.models import Credencial, LlaveHuella, Pase, Sesion
from rce.logica import repo
from tens import reloj
from tens.models import Intento

DOMINIO = "@carga.invalid"
HOJAS = (("MOVIL_USUARIOS", "correo"), ("KINESIOLOGOS", "EMAIL"))


def contar():
    return {hoja: [len(repo.leer(hoja)), sum(str(c).endswith(DOMINIO) for _, c in repo.columna(hoja, col))] for hoja, col in HOJAS} | {
        "claves": [Credencial.objects.count(), Credencial.objects.filter(correo__endswith=DOMINIO).count()],
        "sesiones": [Sesion.objects.count(), Sesion.objects.filter(correo__endswith=DOMINIO).count()],
        "camasOcupadas": sum(bool(c.get("OCUPADA")) for c in repo.leer("CAMAS_ESTADO"))}


def borrar():
    correos = [f"p{i:02d}{DOMINIO}" for i in range(1, 100)]
    for tabla in (Sesion, Pase, LlaveHuella, Credencial):
        tabla.objects.filter(correo__endswith=DOMINIO).delete()
    Intento.objects.filter(clave__in=[ingreso._clave_correo(c) for c in correos]).delete()
    for hoja, col in HOJAS:
        repo.borrar_filas(hoja, [fila for fila, c in repo.columna(hoja, col) if str(c).endswith(DOMINIO)])


def crear(n):
    borrar()   # restos de una corrida cortada
    cuentas = []
    for i in range(1, n + 1):
        correo, pin = f"p{i:02d}{DOMINIO}", secrets.token_hex(8)
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": f"Prueba de carga {i:02d}", "rol": "KINE_CLINICO"})
        repo.insertar("KINESIOLOGOS", {"FIRMA": f"ZQ{i:02d}", "NOMBRE": f"Prueba de carga {i:02d}", "EMAIL": correo, "ACTIVO": True})
        Credencial.objects.create(correo=correo, pin_hash=make_password(pin + ingreso._pimienta()), actualizado=reloj.ahora())
        cuentas.append({"correo": correo, "pin": pin})
    return cuentas


if MODO == "crear":  # noqa: F821 — lo pone quien lo llama
    print("CUENTAS " + json.dumps(crear(CUANTAS)))  # noqa: F821
elif MODO == "borrar":  # noqa: F821
    borrar()
print("CONTEO " + json.dumps(contar()))
