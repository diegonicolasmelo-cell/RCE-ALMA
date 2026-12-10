"""Siembra INVENTADA para e2e/rce-pantalla.cjs (se corre con `manage.py shell -c`). Nada sale de la planilla real:
correos @inventado.test, un PIN de ensayo y cuatro camas. Cargas de XSS almacenado (bloque 4a 4c y revisión de
seguridad del PR #64), cada una con su marca `window.__xss<Campo>`, escritas DIRECTO en la base (como un dato viejo
traído de la planilla: así no pasan por las validaciones del servidor y se prueba la pantalla):
- cama 1: NOMBRE rompe `title="…"` con comilla doble; DIAGNOSTICO con `<b onmouseover>`; VIA_AEREA con `<img onerror>`;
- cama 2: nombres con apóstrofo y comillas (O'Ryan, D'Angelo) para la ida y vuelta de la ficha de identificación;
- cama `4&#39;);…`: ID_CAMA con una entidad que, dentro de onclick="mover('…')", el navegador decodifica a «'»;
- SUGERENCIAS: ID con «');» (onchange="sugSetEstado('…')") y FIRMA con `<img onerror>`;
- EVOLUCIONES de pid-e2e-xss: TEXTO_GENERADO cierra el <pre> y mete un `<img onerror>`; FASE_JSON con `<img>` y comillas;
- EVOLUCIONES de pid-e2e-ext: EXT_MOTIVO con `<img onerror>` (clave de motivosFuera en GET_INDICADORES);
- FALLAS_VM de VM_E2E: FOTO_URL `javascript:` (href del historial de fallas).
Con E2E_PASO=cambiar_paciente simula otra pestaña que dio de alta e ingresó a otro paciente en la cama 1. Con
E2E_PASO=leer_cama2 imprime el NOMBRE y el DIAGNOSTICO guardados de la cama 2 (JSON). Con leer_cama1, el estado de la
cama 1 y cuántos egresos hay; con leer_metas2, las metas de la cama 2 y el correo de la última auditoría de
GUARDAR_METAS; con cambiar_paciente2, otro paciente en la cama 2; con leer_estado, cuántos gases hay y la cama 2.
Un segundo kine (kine.dos.e2e) para las dos pestañas en el mismo equipo."""
import json
import os

from django.conf import settings
from django.contrib.auth.hashers import make_password

from movil.models import Credencial
from rce.logica import repo

KINE, PIN = "kine.e2e@inventado.test", os.environ.get("E2E_PIN", "2468")
KINE2 = "kine.dos.e2e@inventado.test"
NOMBRE_XSS = '" onmouseover="window.__xssNombre=1" style="position:fixed;inset:0;z-index:9" x="'
DX_XSS = "<b onmouseover=window.__xssDx=1>dx</b>"
IMG_XSS = "<img src=x onerror=window.__xssImg=1>"
CAMA_XSS = "4&#39;);window.__xssCama=1;//"
NOMBRE_2, DX_2 = "O'Ryan \"Toto\" D'Angelo R&B", "Dx \"grave\" &#39; C:\\ruta `x`"

if os.environ.get("E2E_PASO") == "cambiar_paciente":
    repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1"), {
        **repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1"), "PATIENT_ID": "pid-e2e-otro", "NOMBRE": NOMBRE_XSS})
elif os.environ.get("E2E_PASO") == "cambiar_paciente2":
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "2", {"PATIENT_ID": "pid-e2e-nuevo2"})
elif os.environ.get("E2E_PASO") == "leer_estado":
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")
    print(json.dumps({"gsa": len(repo.leer("GSA_IMPORTADAS")), "cama2": [bool(c["OCUPADA"]), c["PATIENT_ID"]]}))
elif os.environ.get("E2E_PASO") == "leer_cama1":
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "1")
    print(json.dumps({"OCUPADA": bool(c["OCUPADA"]), "PATIENT_ID": c["PATIENT_ID"], "METAS_JSON": c.get("METAS_JSON") or "",
                      "archivados": len(repo.leer("ARCHIVO_PACIENTES"))}))
elif os.environ.get("E2E_PASO") == "leer_metas2":
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")
    audit = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "GUARDAR_METAS"]
    print(json.dumps({"METAS_JSON": c.get("METAS_JSON") or "", "email": audit[-1]["USUARIO_EMAIL"] if audit else ""}))
elif os.environ.get("E2E_PASO") == "leer_cama2":
    c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "2")
    print(json.dumps({"NOMBRE": c["NOMBRE"], "DIAGNOSTICO": c["DIAGNOSTICO"], "esperado": [NOMBRE_2, DX_2]}))
else:
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KE2E", "NOMBRE": "Kine E2E Inventada", "EMAIL": KINE, "ACTIVO": True})
    repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine E2E Inventada", "rol": "KINE_CLINICO"})
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KE2B", "NOMBRE": "Kine Dos E2E Inventada", "EMAIL": KINE2, "ACTIVO": True})
    for correo in (KINE, KINE2):
        if correo != KINE:
            repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": "Kine Dos E2E Inventada", "rol": "KINE_CLINICO"})
        Credencial.objects.update_or_create(correo=correo, defaults={"pin_hash": make_password(PIN + settings.MOVIL_PIMIENTA)})
    for i in ("1", "2", "3", CAMA_XSS):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": i, "OCUPADA": False})
    for cama, celdas in (("1", {"PATIENT_ID": "pid-e2e-1", "NOMBRE": NOMBRE_XSS, "DIAGNOSTICO": DX_XSS, "VIA_AEREA": IMG_XSS}),
                         ("2", {"PATIENT_ID": "pid-e2e-2", "NOMBRE": NOMBRE_2, "DIAGNOSTICO": DX_2, "VIA_AEREA": "Natural"}),
                         (CAMA_XSS, {"PATIENT_ID": "pid-e2e-4", "NOMBRE": "Paciente Cuatro", "VIA_AEREA": "Natural"})):
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", cama), {
            "ID_CAMA": cama, "OCUPADA": True, "FECHA_INGRESO": "2026-12-01", "SOPORTE": "Ambiente", **celdas})
    repo.insertar("SUGERENCIAS", {"ID": "SUG_1');window.__xssSug=1;//", "TIMESTAMP": "2026-12-01 10:00:00",
                                  "FIRMA": "<img src=x onerror=window.__xssFirma=1>", "AUTOR_EMAIL": KINE,
                                  "TEXTO": "sugerencia inventada", "ESTADO": "nueva", "NOTA_COORD": ""})
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "EVO_E2E_XSS", "ID_CAMA": "3", "PATIENT_ID": "pid-e2e-xss",
                                  "TURNO_KEY": "2026-12-01-Día", "PLAN_FIRMA_KINE": "KE2E",
                                  "TEXTO_GENERADO": "Nota de O'Ryan </pre><img src=x onerror=window.__xssTexto=1>",
                                  "FASE_JSON": json.dumps(["<img src=x onerror=window.__xssJson=1>", "O'Ryan \"x\""])})
    # Segunda revisión del PR #64: EXT_MOTIVO (texto libre) termina como CLAVE de motivosFuera en GET_INDICADORES.
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": "EVO_E2E_EXT", "ID_CAMA": "3", "PATIENT_ID": "pid-e2e-ext",
                                  "FECHA": "2026-12-05", "TURNO_KEY": "2026-12-05-Noche", "PLAN_FIRMA_KINE": "KE2E",
                                  "EXT_OCURRIO": True, "EXT_TIPO": "sin_protocolo", "EXT_HORA": "03:00",
                                  "EXT_MOTIVO": "<img src=x onerror=window.__xssMotivo=1>"})
    # href="${x.foto}" del historial de fallas de un ventilador.
    repo.insertar("FALLAS_VM", {"ID_FALLA": "FALLA_E2E", "ID_VM": "VM_E2E", "NOMBRE_VM": "VM inventado",
                                "TIMESTAMP": "2026-12-05 10:00:00", "FECHA": "2026-12-05", "DESCRIPCION": "falla inventada",
                                "FOTO_URL": "javascript:window.__xssFotoCorre=1", "FIRMA": "KE2E", "AUTOR_EMAIL": KINE})
print("sembrado")
