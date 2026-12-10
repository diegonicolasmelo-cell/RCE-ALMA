"""Siembra INVENTADA para scripts/guardias-django.cjs (bloque 4b de la etapa 4; se corre con `manage.py shell -c`).

Es la base de partida de cada guardia de navegador de Diego cuando la pantalla la sirve Django: una kinesióloga de
ensayo con su PIN (para que el puente abra la sesión) y PUENTE_CAMAS camas libres (por defecto 12): el número que
la guardia trae en su `GET_CONFIG_UI → {NUM_CAMAS: n}` simulado. Nada sale de la planilla real: correo @inventado.test y PIN de ensayo.
Cada guardia trabaja sobre una copia de esta base (no se ensucian entre sí).

Siembra POR GUARDIA (PUENTE_SIEMBRA=<ruta de e2e/guardias-siembra/<guardia>.json>, la pone el puente si existe):
- `firma`: la firma de la kinesióloga de la sesión (la que usa la guardia al guardar; el servidor exige la de la sesión).
- `config`: {CLAVE: VALOR} de CONFIG que ganan sobre lo que Django siembra (p. ej. TEXTO_CONCISO=FALSE).
- `filas`: {HOJA: [fila, …]}. En CAMAS_ESTADO una fila con ID_CAMA existente se MEZCLA con la cama libre ya sembrada;
  en las demás hojas se agrega. Un valor objeto o lista se guarda como JSON (columnas *_JSON).
- Marcadores de fecha (la guardia usa el reloj real): ${HOY}, ${HOY-N}, ${HOY+N} (yyyy-MM-dd de Santiago), ${MMDD}
  (MM-dd de hoy), ${DDMM} (dd-MM, como CUMPLE), ${TURNO_KEY}/${TURNO}/${FECHA_TURNO} (el turno en curso) y ${AHORA_TS} (yyyy-MM-dd HH:mm).
Todo es INVENTADO: nombres de fantasía, RUT del rango 99.990.xxx (no asignado a personas), correos @inventado.test."""
import json
import os
import re
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password

from movil.models import Credencial
from rce.logica import fechas, repo

KINE = os.environ.get("PUENTE_CORREO", "kine.guardias@inventado.test")
PIN = os.environ.get("PUENTE_PIN", "1357")
SIEMBRA = {}
if os.environ.get("PUENTE_SIEMBRA"):
    with open(os.environ["PUENTE_SIEMBRA"], encoding="utf-8") as f:
        SIEMBRA = json.load(f)

_AHORA = datetime.now(fechas.zona())
_HOY = _AHORA.date()
_TURNO = fechas.turno_logico(_HOY.isoformat(), _AHORA.strftime("%H:%M"))
_FIJOS = {"HOY": _HOY.isoformat(), "MMDD": _HOY.strftime("%m-%d"), "DDMM": _HOY.strftime("%d-%m"), "TURNO_KEY": _TURNO["TURNO_KEY"],
          "TURNO": _TURNO["TURNO"], "FECHA_TURNO": _TURNO["FECHA"], "AHORA_TS": _AHORA.strftime("%Y-%m-%d %H:%M")}


def _marcador(m):
    nombre, signo, n = m.group(1), m.group(2), m.group(3)
    if nombre == "HOY" and signo:
        return (_HOY + timedelta(days=int(n) * (1 if signo == "+" else -1))).isoformat()
    return _FIJOS[nombre]


def _valor(v):
    if isinstance(v, (dict, list)):
        return json.dumps(_valor_hondo(v), ensure_ascii=False)
    if isinstance(v, str):
        return re.sub(r"\$\{(HOY|MMDD|DDMM|TURNO_KEY|TURNO|FECHA_TURNO|AHORA_TS)(?:([+-])(\d+))?\}", _marcador, v)
    return v


def _valor_hondo(v):
    if isinstance(v, dict):
        return {k: _valor_hondo(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_valor_hondo(x) for x in v]
    return _valor(v)

# PUENTE_FIRMA: la firma con que la guardia guarda (el servidor exige la de la sesión; tercera vuelta del puente).
repo.insertar("KINESIOLOGOS", {"FIRMA": os.environ.get("PUENTE_FIRMA") or SIEMBRA.get("firma") or "KIN", "NOMBRE": "Kine Guardias Inventada", "EMAIL": KINE, "ACTIVO": True})
repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine Guardias Inventada", "rol": "KINE_CLINICO"})
Credencial.objects.update_or_create(correo=KINE, defaults={"pin_hash": make_password(PIN + settings.MOVIL_PIMIENTA)})
CAMAS = int(SIEMBRA.get("camas") or os.environ.get("PUENTE_CAMAS", "12"))
repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": str(CAMAS)})
for clave, valor in SIEMBRA.get("config", {}).items():
    repo.insertar("CONFIG", {"CLAVE": clave, "VALOR": str(_valor(valor))})
# PUENTE_CONFIG='CLAVE=VALOR,…' (diagnóstico, --config del puente): gana sobre lo que Django siembra por defecto.
for par in filter(None, os.environ.get("PUENTE_CONFIG", "").split(",")):
    clave, _, valor = par.partition("=")
    repo.insertar("CONFIG", {"CLAVE": clave.strip(), "VALOR": valor.strip()})
for i in range(1, CAMAS + 1):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
for hoja, filas in SIEMBRA.get("filas", {}).items():
    for fila in filas:
        celdas = {k: _valor(v) for k, v in fila.items()}
        if hoja == "CAMAS_ESTADO" and repo.buscar_fila(hoja, "ID_CAMA", str(celdas.get("ID_CAMA", ""))) is not None:
            repo.actualizar(hoja, "ID_CAMA", str(celdas["ID_CAMA"]), celdas)
        else:
            repo.insertar(hoja, celdas)
# `coord_sesiones`: [{token, firma, usuario}] sesiones de coordinación ya abiertas (la guardia inventa su token, p. ej.
# coord_f5 con "TK1"). Cuenta de coordinación inventada, activa, con el permiso tens.administrar; vence en 4 h.
for ses in SIEMBRA.get("coord_sesiones", []):
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Permission
    from django.utils import timezone

    from coordinacion.cuentas import huella
    from coordinacion.models import SesionRce
    cuenta, _ = get_user_model().objects.get_or_create(username=ses["usuario"], defaults={"email": ses["usuario"] + "@inventado.test"})
    cuenta.user_permissions.add(Permission.objects.get(codename="administrar", content_type__app_label="tens"))
    SesionRce.objects.create(usuario=cuenta, huella=huella(ses["token"]), firma=ses["firma"], vence=timezone.now() + timedelta(hours=4))
print("sembrado")
