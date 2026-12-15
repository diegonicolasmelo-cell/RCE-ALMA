"""Siembra INVENTADA para e2e/rce-pantalla-escrituras.cjs (se corre con `manage.py shell -c`). Nada sale de la
planilla real: dos kines @inventado.test con PIN de ensayo y camas con pacientes inventados (pid-esc-*).

Camas: 1 (alta), 2 (identificación), 3 (metas), 4 → 5 vacía (mover), 6 ⇄ 7 (intercambiar), 8 (limpiar), 9 (gas).
Los NOMBRE llevan los caracteres que el filtro de la pantalla neutraliza (< > " ' ` \\ & y «javascript:»), con una
marca `window.__xssEsc*` por si alguno se ejecutara.

E2E_PASO:
- (vacío): siembra;
- cambiar:<cama>: otra pestaña dio de alta e ingresó a otro paciente en esa cama (PATIENT_ID → <pid>b);
- evo:<cama>[:<sufijo>]: una evolución del turno 2026-12-10-Dia para el paciente que la cama tiene ahora, con un cambio de tubo
  registrado (para anular el evento desde la pantalla, ANULAR_EVENTO con motivo);
- totp: el código vigente del segundo factor de la cuenta de coordinación inventada (COORD_ENTRAR lo exige). Olvida
  además el último código usado y la espera tras un fallo, para poder entrar dos veces en los mismos 30 segundos;
- medir:<cama>: una MRC del 2026-12-01, turno Día, para el paciente que la cama tiene ahora;
- sin-ingreso:<cama>: lo mismo, y borra la fecha de ingreso de la cama;
- inactiva: la sesión de la pantalla lleva más de 15 minutos sin uso (la próxima petición responde SESION_INACTIVA);
- coord-vencida: las sesiones de Coordinación abiertas vencen (la próxima acción con su token responde «expiró»);
- hitos:<texto>: cuántos hitos de TIMELINE contienen ese texto;
- leer: imprime en JSON el estado de las camas, los archivados, los gases, las evoluciones y la auditoría."""
import json
import os

from django.conf import settings
from django.contrib.auth.hashers import make_password

from movil.models import Credencial
from rce.logica import repo

KINE, PIN = "kine.esc@inventado.test", os.environ.get("E2E_PIN", "1357")
KINE_B = "kine.b.esc@inventado.test"   # otra persona en el mismo equipo
# Cuenta de coordinación inventada (GENERAR_REM exige su sesión, Diego 7.27): clave y semilla TOTP de ensayo.
COORD, COORD_CLAVE = "coord.esc@inventado.test", "clave-inventada-coord-esc"
COORD_SEMILLA = "3132333435363738393031323334353637383930"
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
elif paso.startswith("evo:"):
    cama, _, sufijo = paso.split(":", 1)[1].partition(":")
    pid = repo.buscar("CAMAS_ESTADO", "ID_CAMA", cama)["PATIENT_ID"]
    id_evo = f"CAMA_{cama}_2026-12-10-Dia" + ("_" + sufijo if sufijo else "")
    repo.insertar("EVOLUCIONES", {"ID_EVOLUCION": id_evo, "ID_CAMA": cama, "PATIENT_ID": pid,
                                  "TURNO_KEY": "2026-12-10-Dia", "FECHA": "2026-12-10", "TURNO": "Dia",
                                  "VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "TOT_CAMBIO": True,
                                  "TOT_CAMBIO_MOTIVO": "Inventado", "PROC_JSON": '["CAMBIO TOT"]'})
    print(json.dumps({"cama": cama, "pid": pid, "id": id_evo}))
elif paso.startswith(("medir:", "sin-ingreso:")):
    que, cama = paso.split(":", 1)
    pid = repo.buscar("CAMAS_ESTADO", "ID_CAMA", cama)["PATIENT_ID"]
    repo.insertar("EVALUACIONES", {"ID_EVAL": "eval-esc-" + cama, "ID_CAMA": cama, "PATIENT_ID": pid, "ESCALA": "MRC",
                                   "FECHA": "2026-12-01", "TURNO": "Dia", "TOTAL": "48", "FIRMA_KINE": "KESC"})
    if que == "sin-ingreso":
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", cama, {"FECHA_INGRESO": "", "TS_INGRESO": ""})
    print(json.dumps({"cama": cama, "pid": pid}))
elif paso == "totp":
    from django_otp.oath import totp
    from django_otp.plugins.otp_totp.models import TOTPDevice
    d = TOTPDevice.objects.get(name="e2e-escrituras")
    TOTPDevice.objects.filter(pk=d.pk).update(last_t=-1, throttling_failure_timestamp=None, throttling_failure_count=0)
    print(json.dumps({"codigo": str(totp(d.bin_key, d.step, d.t0, d.digits, d.drift)).zfill(d.digits)}))
elif paso == "inactiva":
    from datetime import timedelta

    from movil.models import Sesion
    for s in Sesion.objects.filter(pantalla=True):
        Sesion.objects.filter(pk=s.pk).update(ultimo_uso=s.ultimo_uso - timedelta(hours=1))
    print(json.dumps({"ok": True}))
elif paso == "coord-vencida":
    from datetime import datetime, timezone

    from coordinacion.models import SesionRce
    print(json.dumps({"vencidas": SesionRce.objects.update(vence=datetime(2000, 1, 1, tzinfo=timezone.utc))}))
elif paso.startswith("hitos:"):
    texto = paso.split(":", 1)[1]
    hitos = [h for h in repo.leer("TIMELINE") if texto in str(h.get("TEXTO") or "")]
    print(json.dumps({"n": len(hitos), "autores": [h.get("AUTOR") or "" for h in hitos]}))
elif paso == "leer":
    camas = {}
    for i in CAMAS:
        c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", i)
        camas[i] = {"ocupada": c.get("OCUPADA") in (True, "TRUE", 1, "1"), "pid": c.get("PATIENT_ID") or "",
                    "nombre": c.get("NOMBRE") or "", "dx": c.get("DIAGNOSTICO") or "", "metas": c.get("METAS_JSON") or "",
                    "edad": c.get("EDAD"),
                    "ingreso": f"{c.get('FECHA_INGRESO') or ''}|{c.get('TS_INGRESO') or ''}"}
    archivo = [{"pid": f.get("PATIENT_ID"), "cama": str(f.get("CAMA_ORIGEN")), "nombre": f.get("NOMBRE"),
                "destino": f.get("DESTINO_EGRESO"), "motivo": f.get("MOTIVO_EGRESO"), "obs": f.get("OBSERVACIONES")}
               for f in repo.leer("ARCHIVO_PACIENTES")]
    gases = [{"pid": g.get("PATIENT_ID"), "cama": str(g.get("ID_CAMA")), "ph": g.get("PH")} for g in repo.leer("GSA_IMPORTADAS")]
    audit = [{"accion": a.get("ACCION"), "pid": a.get("PATIENT_ID"), "email": a.get("USUARIO_EMAIL"), "firma": a.get("FIRMA")}
             for a in repo.leer("AUDIT_LOG")]
    evos = [{"id": e.get("ID_EVOLUCION"), "pid": e.get("PATIENT_ID"), "totCambio": e.get("TOT_CAMBIO"),
             "proc": e.get("PROC_JSON")} for e in repo.leer("EVOLUCIONES")]
    print(json.dumps({"camas": camas, "archivo": archivo, "gases": gases, "evos": evos, "audit": audit}, default=str))
else:
    for firma, nombre, correo in (("KESC", "Kine Escrituras Inventada", KINE), ("KBBB", "Kine Otra Inventada", KINE_B)):
        repo.insertar("KINESIOLOGOS", {"FIRMA": firma, "NOMBRE": nombre, "EMAIL": correo, "ACTIVO": True})
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": nombre, "rol": "KINE_CLINICO"})
        Credencial.objects.update_or_create(correo=correo, defaults={"pin_hash": make_password(PIN + settings.MOVIL_PIMIENTA)})
    for i in CAMAS:
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": i, "OCUPADA": False})
    for cama, nombre in NOMBRES.items():
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", cama), {
            "ID_CAMA": cama, "OCUPADA": True, "PATIENT_ID": "pid-esc-" + cama, "NOMBRE": nombre,
            "DIAGNOSTICO": "Dx inventado " + cama, "FECHA_INGRESO": "2026-12-01", "SOPORTE": "Ambiente",
            "VIA_AEREA": "Natural"})
    from django.contrib.auth import get_user_model
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from coordinacion.cuentas import permiso_administrar
    repo.insertar("KINESIOLOGOS", {"FIRMA": "CESC", "NOMBRE": "Coord Escrituras Inventada", "EMAIL": COORD, "ACTIVO": True})
    u = get_user_model().objects.create_user(username=COORD, email=COORD, password=COORD_CLAVE)
    u.user_permissions.add(permiso_administrar())
    TOTPDevice.objects.create(user=u, name="e2e-escrituras", key=COORD_SEMILLA, confirmed=True)
    print("sembrado")
