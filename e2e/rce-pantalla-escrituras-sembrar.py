"""Siembra INVENTADA para e2e/rce-pantalla-escrituras.cjs (se corre con `manage.py shell -c`). Nada sale de la
planilla real: un kine @inventado.test con PIN de ensayo y camas con pacientes inventados (pid-esc-*).

Camas: 1 (alta), 2 (identificación), 3 (metas), 4 → 5 vacía (mover), 6 ⇄ 7 (intercambiar), 8 (limpiar), 9 (gas).
Los NOMBRE llevan los caracteres que el filtro de la pantalla neutraliza (< > " ' ` \\ & y «javascript:»), con una
marca `window.__xssEsc*` por si alguno se ejecutara.

E2E_PASO:
- (vacío): siembra;
- cambiar:<cama>: otra pestaña dio de alta e ingresó a otro paciente en esa cama (PATIENT_ID → <pid>b);
- leer: imprime en JSON el estado de las camas, los archivados, los gases y la auditoría (para comprobar)."""
import json
import os

from django.conf import settings
from django.contrib.auth.hashers import make_password

from movil.models import Credencial
from rce.logica import repo

KINE, PIN = "kine.esc@inventado.test", os.environ.get("E2E_PIN", "1357")
NOMBRES = {
    "1": "Alta O'Ryan \"Uno\" <img src=x onerror=window.__xssEsc1=1> & `b`",
    "2": "Ident D'Angelo \"Dos\" R&B",
    "3": "Metas Tres",
    "4": "Mover O'Hara \"Cuatro\" <b onmouseover=window.__xssEsc4=1>x</b> C:\\ruta",
    "6": "Inter \"Seis\" ' javascript:window.__xssEsc6=1",
    "7": "Inter `Siete` & <svg onload=window.__xssEsc7=1>",
    "8": "Limpiar Ocho",
    "9": "Gas Nueve",
}
CAMAS = ("1", "2", "3", "4", "5", "6", "7", "8", "9")
paso = os.environ.get("E2E_PASO", "")

if paso.startswith("cambiar:"):
    cama = paso.split(":", 1)[1]
    actual = repo.buscar("CAMAS_ESTADO", "ID_CAMA", cama)
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", cama, {"PATIENT_ID": actual["PATIENT_ID"] + "b"})
    print(json.dumps({"cama": cama, "pid": actual["PATIENT_ID"] + "b"}))
elif paso == "leer":
    camas = {}
    for i in CAMAS:
        c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", i)
        camas[i] = {"ocupada": c.get("OCUPADA") in (True, "TRUE", 1, "1"), "pid": c.get("PATIENT_ID") or "",
                    "nombre": c.get("NOMBRE") or "", "dx": c.get("DIAGNOSTICO") or "", "metas": c.get("METAS_JSON") or ""}
    archivo = [{"pid": f.get("PATIENT_ID"), "cama": str(f.get("CAMA_ORIGEN")), "nombre": f.get("NOMBRE"),
                "destino": f.get("DESTINO_EGRESO"), "motivo": f.get("MOTIVO_EGRESO"), "obs": f.get("OBSERVACIONES")}
               for f in repo.leer("ARCHIVO_PACIENTES")]
    gases = [{"pid": g.get("PATIENT_ID"), "cama": str(g.get("ID_CAMA")), "ph": g.get("PH")} for g in repo.leer("GSA_IMPORTADAS")]
    audit = [{"accion": a.get("ACCION"), "pid": a.get("PATIENT_ID"), "email": a.get("USUARIO_EMAIL"), "firma": a.get("FIRMA")}
             for a in repo.leer("AUDIT_LOG")]
    print(json.dumps({"camas": camas, "archivo": archivo, "gases": gases, "audit": audit}, default=str))
else:
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KESC", "NOMBRE": "Kine Escrituras Inventada", "EMAIL": KINE, "ACTIVO": True})
    repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine Escrituras Inventada", "rol": "KINE_CLINICO"})
    Credencial.objects.update_or_create(correo=KINE, defaults={"pin_hash": make_password(PIN + settings.MOVIL_PIMIENTA)})
    for i in CAMAS:
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": i, "OCUPADA": False})
    for cama, nombre in NOMBRES.items():
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", cama), {
            "ID_CAMA": cama, "OCUPADA": True, "PATIENT_ID": "pid-esc-" + cama, "NOMBRE": nombre,
            "DIAGNOSTICO": "Dx inventado " + cama, "FECHA_INGRESO": "2026-12-01", "SOPORTE": "Ambiente",
            "VIA_AEREA": "Natural"})
    print("sembrado")
