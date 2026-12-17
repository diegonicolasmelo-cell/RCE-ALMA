"""Modo Coordinación de la pantalla del RCE (familia 2b): porte de svc_coordinacion.gs, `coordCorregirEventoKaptus`
(svc_kaptus.gs) y `coordPinRestablecer` (svc_pulse.gs), commit de Diego 499358a.

Diferencias de fondo (decisiones 2b, en servidor/LEEME.md):
- Las cuentas son las de coordinación de Django (`coordinacion/`: contraseña + segundo factor TOTP y el permiso
  `tens.administrar`), no `coord1/2/3` con huella en Propiedades. `usuario` es el nombre de la cuenta; la firma sale
  de KINESIOLOGOS por el correo de la cuenta. COORD_ENTRAR pide además `codigo` (el TOTP).
- La sesión vive en `coordinacion.SesionRce` (huella del token, vence por inactividad a los 30 min, a lo más
  MAX_SESIONES vivas por cuenta) y los intentos fallidos en `coordinacion.IntentosCoordRce`, fuera de Propiedades.
- La sesión de coordinación es de la PERSONA que la abrió (`SesionRce.persona`, el correo de su sesión de la pantalla): en
  un PC compartido, el token en manos de otra persona vale lo mismo que uno vencido. `sesion` es el único lugar que lo
  mira y pide siempre la persona.
- Revisión de seguridad del PR #46: los fallos se cuentan por persona (el correo de la sesión de persona) + usuario
  tecleado (3 → 15 min, como Diego) y con un tope global holgado por usuario tecleado (TOPE_CUENTA en 60 min), exista
  o no la cuenta, con el mismo costo de hash; la auditoría registra al kine (`quien`) en USUARIO_EMAIL; una sesión
  con clave temporal solo puede cambiar la clave; cambiar la clave cierra las otras sesiones de la cuenta.
- No se mandan correos: COORD_PEDIR_CODIGO y COORD_RECUPERAR responden siempre «desactivada» (el valor de Diego
  por defecto, CONFIG COORD_RECUPERA_CORREO=FALSE).
- El PIN que restablece COORD_PIN_RESTABLECER es el del celular (`movil.Credencial`, dotación unificada), no las
  columnas PIN_* de KINESIOLOGOS."""
import math
import re
import secrets
from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from rce.enrutador import ALIAS

from . import auditoria, camas, config, fechas, js, kinesiologos, rango, repo
from .camas import err, ok

NO_AUTORIZADO, VALIDACION, NO_ENCONTRADO = "NO_AUTORIZADO", "VALIDACION", "NO_ENCONTRADO"
MINUTOS_SESION = 30
MAX_INTENTOS = 3          # por persona + usuario tecleado (como Diego, que los cuenta por usuario)
ESPERA_MIN = 15
TOPE_CUENTA = 30          # fallos de cualquier persona contra un mismo usuario tecleado en VENTANA_CUENTA_MIN
VENTANA_CUENTA_MIN = 60
MAX_SESIONES = 5          # sesiones vivas por cuenta: abrir una más cierra la más vieja
INCORRECTO = "Usuario o clave incorrectos."
EXPIRADA = "Tu sesión de coordinación expiró. Vuelve a entrar con tu clave."
TEMPORAL = "Tu clave es temporal: cámbiala con «Cambiar mi clave» antes de seguir."
_ABC_TEMPORAL = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # sin I, O, 0, 1

# Lista BLANCA de campos corregibles (COORD_CAMPOS), en el orden de Diego.
CAMPOS = {
    "FECHA_INGRESO": {"tipo": "fecha", "ts": "TS_INGRESO", "etiqueta": "Fecha de ingreso"},
    "FECHA_INICIO_SOPORTE": {"tipo": "fecha", "ts": "TS_INICIO_SOPORTE", "etiqueta": "Inicio de ventilación"},
    "FECHA_INICIO_VA": {"tipo": "fecha", "ts": "TS_INICIO_VA", "etiqueta": "Inicio de vía aérea"},
    "FECHA_EGRESO": {"tipo": "fecha", "soloArchivo": True, "etiqueta": "Fecha de egreso"},
    "NOMBRE": {"tipo": "texto", "max": 150, "etiqueta": "Nombre"},
    "RUT": {"tipo": "rut", "etiqueta": "RUT"},
    "EDAD": {"tipo": "entero", "etiqueta": "Edad"},
    "SEXO": {"tipo": "texto", "max": 20, "etiqueta": "Sexo"},
    "DIAGNOSTICO": {"tipo": "texto", "max": 500, "etiqueta": "Diagnóstico"},
    "DIAG_REM": {"tipo": "texto", "max": 500, "etiqueta": "Diagnóstico REM"},
    "MOTIVO_EGRESO": {"tipo": "texto", "max": 200, "soloArchivo": True, "etiqueta": "Motivo de egreso"},
    "DESTINO_EGRESO": {"tipo": "texto", "max": 200, "soloArchivo": True, "etiqueta": "Destino de egreso"},
}
# `max` (revisión de seguridad del PR #46): tope de largo en unidades UTF-16; Diego no tiene tope.
_FECHA = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_ENTERO = re.compile(r"^[0-9]{1,3}$")
_HH_MM = re.compile(r"^[0-9]{2}:[0-9]{2}$")
_HORA_VALIDA = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_MES = re.compile(r"^[0-9]{4}-[0-9]{2}$")
_TS_KAPTUS = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2} ([01][0-9]|2[0-3]):[0-5][0-9]$")


def s(x) -> str:
    """String(x || '')."""
    return js.texto(js.o(x, ""))


def _auditar(ahora, quien, firma, accion, id_entidad, resumen, entidad="COORDINACION", patient_id="",
             tolerante=False):
    """`quien` es el correo de la sesión de persona (el kine que actuó); Diego escribe «coordinacion» o «pulse».
    La cuenta de coordinación queda en FIRMA (y en ID_ENTIDAD en las de sesión y clave). `tolerante`: entradas,
    salidas e intentos fallidos, que no cambian ningún dato."""
    auditoria.auditar(ahora, email=quien or "", firma=firma, accion=accion, entidad=entidad, id_entidad=id_entidad,
                      patient_id=patient_id, resumen=resumen, tolerante=tolerante)


# ---------------------------------------------------------------------------
# Cuentas, intentos y sesiones
# ---------------------------------------------------------------------------

def usuario_norm(u) -> str:
    return js.recortar(s(u).lower())


def _cuenta(usuario: str):
    """La cuenta de coordinación activa con ese nombre y el permiso `tens.administrar`, o None."""
    if not usuario:
        return None
    cuenta = get_user_model().objects.filter(username=usuario, is_active=True).first()
    return cuenta if cuenta is not None and cuenta.has_perm("tens.administrar") else None


def _firma(cuenta) -> str:
    return js.texto(kinesiologos.firma_de_email(cuenta.email or cuenta.username) or "").upper()


def _contadores(quien: str, usuario: str) -> list:
    """(tipo, huella, tope, ventana) de los dos contadores de un intento: la persona con ese usuario y el usuario."""
    from coordinacion.cuentas import huella
    return [("persona", huella(f"par|{(quien or '').lower()}|{usuario}"), MAX_INTENTOS, None),
            ("cuenta", huella(f"cuenta|{usuario}"), TOPE_CUENTA, timedelta(minutes=VENTANA_CUENTA_MIN))]


def espera_restante(quien: str, usuario: str, ahora: datetime) -> int:
    """Minutos de espera que faltan (el mayor de los dos contadores), o 0."""
    from coordinacion.models import IntentosCoordRce
    huellas = [h for _, h, _, _ in _contadores(quien, usuario)]
    hasta = [f.hasta for f in IntentosCoordRce.objects.filter(clave__in=huellas) if f.hasta and f.hasta > ahora]
    if not hasta:
        return 0
    return math.ceil((max(hasta) - ahora) / timedelta(milliseconds=1) / 60000)


def _sumar_fallido(quien: str, usuario: str, ahora: datetime) -> list:
    """Suma un fallo a los dos contadores sin carrera (fila creada con get_or_create y trabada con select_for_update;
    el incremento es un UPDATE con F(), así cuenta aunque lleguen peticiones paralelas). Devuelve los contadores que
    este fallo dejó en espera (solo una petición gana el paso a espera: el UPDATE es condicional)."""
    from coordinacion.models import IntentosCoordRce
    bloqueos = []
    with transaction.atomic():
        for tipo, clave, tope, ventana in _contadores(quien, usuario):
            fila, _ = IntentosCoordRce.objects.select_for_update().get_or_create(clave=clave)
            filas = IntentosCoordRce.objects.filter(pk=fila.pk)
            if ventana is not None:   # la ventana del tope de la cuenta vuelve a cero cuando pasa
                filas.filter(desde__isnull=True).update(desde=ahora, n=0)
                filas.filter(desde__lte=ahora - ventana).update(desde=ahora, n=0)
            filas.update(n=F("n") + 1)
            if filas.filter(n__gte=tope).update(n=0, desde=None, hasta=ahora + timedelta(minutes=ESPERA_MIN)):
                bloqueos.append(tipo)
    return bloqueos


def _limpiar_fallos_persona(quien: str, usuario: str) -> None:
    """Entrar bien borra el contador de esa persona con esa cuenta (Diego borra el del usuario); el tope de la cuenta
    sigue su ventana."""
    from coordinacion.models import IntentosCoordRce
    IntentosCoordRce.objects.filter(clave=_contadores(quien, usuario)[0][1]).delete()


def _auditar_fallo(ahora, quien, firma, usuario, motivo, bloqueos) -> None:
    _auditar(ahora, quien, firma, "COORD_INTENTO_FALLIDO", usuario, motivo, tolerante=True)
    for tipo in bloqueos:
        n = MAX_INTENTOS if tipo == "persona" else TOPE_CUENTA
        quien_cuenta = "de esta persona con esta cuenta" if tipo == "persona" else "contra esta cuenta (tope global)"
        _auditar(ahora, quien, firma, "COORD_BLOQUEO", usuario,
                 f"{n} intentos fallidos {quien_cuenta}: espera de {ESPERA_MIN} minutos", tolerante=True)


def _demasiados(espera: int) -> dict:
    return err(f"Demasiados intentos. Vuelve a probar en {espera} minuto{'' if espera == 1 else 's'}.", NO_AUTORIZADO)


_HASH_SIMULADO: list = []


def _gastar_hash(clave: str) -> None:
    """El mismo costo que revisar la contraseña de una cuenta que existe (como el ModelBackend de Django)."""
    if not _HASH_SIMULADO:
        _HASH_SIMULADO.append(make_password(secrets.token_hex(16)))
    check_password(clave, _HASH_SIMULADO[0])


def _temporal(cuenta) -> bool:
    from coordinacion.models import FallosCoordRce
    return FallosCoordRce.objects.filter(usuario=cuenta, temporal=True).exists()


def _codigo_ok(cuenta, codigo: str) -> bool:
    from django_otp.plugins.otp_totp.models import TOTPDevice
    if not re.fullmatch(r"[0-9]{6,8}", codigo):
        return False
    return any(d.verify_token(codigo) for d in TOTPDevice.objects.filter(user=cuenta, confirmed=True))


def _huella(token: str) -> str:
    from coordinacion.cuentas import huella
    return huella(token)


def _persona(correo) -> str:
    return js.recortar(s(correo)).lower()


def abrir_sesion(cuenta, firma: str, ahora: datetime, persona: str) -> str:
    """Abre una sesión de `persona` (el correo de su sesión de la pantalla); si la cuenta ya tiene MAX_SESIONES vivas, cierra las más viejas (las de vencimiento más
    próximo) para no pasar el tope."""
    from coordinacion.models import SesionRce
    SesionRce.objects.filter(vence__lte=ahora).delete()
    token = secrets.token_hex(32)
    with transaction.atomic():
        vivas = list(SesionRce.objects.select_for_update().filter(usuario=cuenta).order_by("-vence", "-pk")
                     .values_list("pk", flat=True))
        if len(vivas) >= MAX_SESIONES:
            SesionRce.objects.filter(pk__in=vivas[MAX_SESIONES - 1:]).delete()
        SesionRce.objects.create(usuario=cuenta, huella=_huella(token), firma=firma, persona=_persona(persona),
                                 vence=ahora + timedelta(minutes=MINUTOS_SESION))
    return token


def sesion(token, ahora: datetime, persona: str) -> "dict | None":
    """coordSesion: {usuario, firma} de una sesión viva, renovando su ventana; None si venció, no existe, la cuenta ya no
    está activa o perdió el permiso, o la abrió alguien distinto de `persona` (o nadie: las anteriores a la migración
    `coordinacion/0004`). En todos esos casos no se escribe nada."""
    from coordinacion.models import SesionRce
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    ses = SesionRce.objects.select_related("usuario").filter(huella=_huella(token), vence__gt=ahora).first()
    if ses is None or not ses.persona or ses.persona != _persona(persona) or _cuenta(ses.usuario.username) is None:
        return None
    ses.vence = ahora + timedelta(minutes=MINUTOS_SESION)
    ses.save(update_fields=["vence"])
    return {"usuario": ses.usuario.username, "firma": ses.firma, "cuenta": ses.usuario, "id": ses.pk}


def exigir_sesion(token, ahora: datetime, persona: str, permitir_temporal: bool = False) -> dict:
    """coordExigirSesion, de `persona` (quien pide, `ctx["email"]`). Además (revisión del PR #46), una sesión abierta con clave temporal solo sirve para
    cambiar la clave (`permitir_temporal`): Diego lo exige solo en la pantalla."""
    ses = sesion(token, ahora, persona)
    if ses is None:
        return err(EXPIRADA, NO_AUTORIZADO)
    if not permitir_temporal and _temporal(ses["cuenta"]):
        return err(TEMPORAL, NO_AUTORIZADO)
    return {"ok": True, **ses}


def entrar(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordEntrar. Misma respuesta y mismo costo exista o no la cuenta: la espera se mira y el fallo se cuenta por el
    usuario tecleado, y sin cuenta se calcula igual un hash. Solo se audita cuando la cuenta existe (sin cuenta no hay
    firma, y lo tecleado puede ser cualquier cosa)."""
    usuario = usuario_norm(datos.get("usuario"))
    clave = s(datos.get("clave"))
    codigo = js.recortar(s(datos.get("codigo")))
    cuenta = _cuenta(usuario)
    firma = _firma(cuenta) if cuenta is not None else ""
    espera = espera_restante(quien, usuario, ahora)
    if espera > 0:
        return _demasiados(espera)
    if not firma:   # mismo mensaje exista o no la cuenta
        _gastar_hash(clave)
        _sumar_fallido(quien, usuario, ahora)
        return err(INCORRECTO, NO_AUTORIZADO)
    clave_ok = cuenta.check_password(clave)
    if not clave_ok or not _codigo_ok(cuenta, codigo):
        bloqueos = _sumar_fallido(quien, usuario, ahora)
        _auditar_fallo(ahora, quien, firma, usuario,
                       "clave incorrecta" if not clave_ok else "código del segundo factor incorrecto", bloqueos)
        return err(INCORRECTO, NO_AUTORIZADO)
    _limpiar_fallos_persona(quien, usuario)
    token = abrir_sesion(cuenta, firma, ahora, quien)
    _auditar(ahora, quien, firma, "COORD_ENTRADA", usuario, "entró al modo coordinación", tolerante=True)
    return ok({"token": token, "firma": firma, "minutos": MINUTOS_SESION, "debeCambiarClave": _temporal(cuenta)})


def cerrar(datos: dict, ahora: datetime, quien: str = "") -> dict:
    from coordinacion.models import SesionRce
    token = s(datos.get("token"))
    if not token:
        return ok({"cerrada": False, "motivo": "sin token"})
    ses = sesion(token, ahora, quien)
    if ses is None:
        return ok({"cerrada": False, "motivo": "la sesión ya no estaba abierta"})
    SesionRce.objects.filter(pk=ses["id"]).delete()
    _auditar(ahora, quien, ses["firma"], "COORD_SALIDA", ses["usuario"], "cerró la sesión de coordinación",
             tolerante=True)
    return ok({"cerrada": True, "firma": ses["firma"]})


def estado(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordEstado. `recuperaCorreo` es siempre false: este servidor no manda correos."""
    salida = {"recuperaCorreo": False}
    token = s(datos.get("token"))
    if token:
        ses = sesion(token, ahora, quien)
        salida["viva"] = ses is not None
        if ses is not None:
            salida.update({"firma": ses["firma"], "usuario": ses["usuario"], "minutos": MINUTOS_SESION})
    return ok(salida)


def pedir_codigo(datos: dict, ahora: datetime) -> dict:
    return err("La recuperación por correo está desactivada. Pídele a otra persona de coordinación que te "
               "restablezca la clave.", NO_AUTORIZADO)


def recuperar(datos: dict, ahora: datetime) -> dict:
    return err("La recuperación por correo está desactivada.", NO_AUTORIZADO)


def _guardar_clave(cuenta, clave: str, temporal: bool) -> None:
    from coordinacion.models import FallosCoordRce
    with transaction.atomic():
        cuenta.set_password(clave)
        cuenta.save(update_fields=["password"])
        FallosCoordRce.objects.update_or_create(usuario=cuenta, defaults={"temporal": temporal})


def cambiar_clave(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordCambiarClave. Además de Diego (revisión del PR #46): la clave actual errada cuenta como intento fallido
    (el mismo contador de COORD_ENTRAR, persona + cuenta) y se respeta su espera; cambiarla cierra las OTRAS sesiones
    de la cuenta. Es la única acción que admite una sesión con clave temporal.

    La clave vive en la base `default` y la línea en la clínica: no hay transacción común. Orden elegido (también en
    `restablecer` y `pin_restablecer`): dentro de la transacción de la clave se escribe y confirma la línea, y recién
    entonces se confirma la clave. Si la línea falla, la clave no cambia. Límite: si la base `default` cae justo al
    confirmar, queda una línea de un cambio que no ocurrió (y la respuesta es error); nunca un cambio sin línea."""
    from coordinacion.models import SesionRce
    g = exigir_sesion(datos.get("token"), ahora, quien, permitir_temporal=True)
    if not g["ok"]:
        return g
    nueva = s(datos.get("nueva"))
    if len(nueva.encode("utf-16-le", "surrogatepass")) // 2 < 8:
        return err("La clave nueva debe tener al menos 8 caracteres.", VALIDACION)
    cuenta = g["cuenta"]
    if not _temporal(cuenta):
        espera = espera_restante(quien, g["usuario"], ahora)
        if espera > 0:
            return _demasiados(espera)
        if not cuenta.check_password(s(datos.get("actual"))):
            bloqueos = _sumar_fallido(quien, g["usuario"], ahora)
            _auditar_fallo(ahora, quien, g["firma"], g["usuario"], "clave actual incorrecta al cambiarla", bloqueos)
            return err("La clave actual no coincide.", NO_AUTORIZADO)
    try:   # además de los 8 de Diego, las reglas de contraseña de Django (son cuentas con permiso de administrar)
        validate_password(nueva, cuenta)
    except ValidationError as e:
        return err(" ".join(e.messages), VALIDACION)
    with transaction.atomic():
        _guardar_clave(cuenta, nueva, temporal=False)
        SesionRce.objects.filter(usuario=cuenta).exclude(pk=g["id"]).delete()
        _auditar(ahora, quien, g["firma"], "COORD_CAMBIO_CLAVE", g["usuario"], "cambió su clave")
    return ok({"firma": g["firma"]})


def clave_temporal() -> str:
    t = "".join(secrets.choice(_ABC_TEMPORAL) for _ in range(12))
    return f"{t[:4]}-{t[4:8]}-{t[8:]}"


def restablecer(datos: dict, ahora: datetime, quien: str = "") -> dict:
    from coordinacion.models import SesionRce
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    destino = usuario_norm(datos.get("usuario"))
    cuenta = _cuenta(destino)
    firma_destino = _firma(cuenta) if cuenta is not None else ""
    if not firma_destino:
        return err("Ese usuario no existe.", VALIDACION)
    if destino == g["usuario"]:
        return err("Para cambiar tu propia clave usa «Cambiar mi clave».", VALIDACION)
    temporal = clave_temporal()
    with transaction.atomic():   # la línea se confirma antes que la clave (ver cambiar_clave)
        _guardar_clave(cuenta, temporal, temporal=True)
        SesionRce.objects.filter(usuario=cuenta).delete()   # decisión 2b: la clave nueva cierra sus sesiones del RCE
        _auditar(ahora, quien, g["firma"], "COORD_RESTABLECE_CLAVE", destino,
                 f"{g['firma']} le restableció la clave a {firma_destino} ({destino})")
    return ok({"usuario": destino, "firma": firma_destino, "temporal": temporal})


# ---------------------------------------------------------------------------
# Fichas: ubicar, ver y corregir
# ---------------------------------------------------------------------------

def correcciones(obj) -> list:
    if not obj:
        return []
    j = obj.get("CORRECCIONES_JSON")
    if not js.verdad(j):
        return []
    try:
        arr = js.parse(j) if isinstance(j, str) else j
    except (ValueError, TypeError):
        return []
    return arr if isinstance(arr, list) else []


def campo_corregido(obj, campo) -> bool:
    return any(isinstance(x, dict) and x.get("c") == campo for x in correcciones(obj))


def ubicar(patient_id, id_cama) -> "dict | None":
    pid = js.recortar(s(patient_id))
    if pid:
        for c in camas.leer_todos("CAMAS_ESTADO"):
            if config.es_verdadero(c.get("OCUPADA")) and s(c.get("PATIENT_ID")) == pid:
                return {"tipo": "activo", "hoja": "CAMAS_ESTADO", "col": "ID_CAMA", "id": js.texto(c["ID_CAMA"]), "obj": c}
        for a in camas.leer_todos("ARCHIVO_PACIENTES"):
            if s(a.get("PATIENT_ID")) == pid:
                return {"tipo": "egresado", "hoja": "ARCHIVO_PACIENTES", "col": "ID_ARCHIVO",
                        "id": js.texto(a["ID_ARCHIVO"]), "obj": a}
    if js.verdad(id_cama):
        c = camas.buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama))
        if c and config.es_verdadero(c.get("OCUPADA")):
            return {"tipo": "activo", "hoja": "CAMAS_ESTADO", "col": "ID_CAMA", "id": js.texto(c["ID_CAMA"]), "obj": c}
    return None


def _fecha_v8(v: str) -> bool:
    """`new Date(v + 'T12:00:00')` no es NaN: V8 acepta mes 1–12 y día 1–31 (el 30 de febrero lo corre)."""
    return 1 <= int(v[5:7]) <= 12 and 1 <= int(v[8:10]) <= 31


def validar(campo, meta, valor) -> dict:
    v = js.recortar(js.texto("" if valor is None else valor))
    tipo = meta["tipo"]
    if tipo == "fecha":
        if v == "":
            return {"ok": True, "valor": ""}
        if not _FECHA.match(v):
            return {"ok": False, "error": meta["etiqueta"] + ": la fecha debe ser AAAA-MM-DD."}
        if not _fecha_v8(v):
            return {"ok": False, "error": meta["etiqueta"] + ": esa fecha no existe."}
        return {"ok": True, "valor": v}
    if tipo == "entero":
        if v == "":
            return {"ok": True, "valor": ""}
        if not _ENTERO.match(v):
            return {"ok": False, "error": meta["etiqueta"] + ": debe ser un número entero."}
        return {"ok": True, "valor": int(v)}
    if tipo == "rut":
        # RUT obligatorio (13-dic-2026; diferencia con Diego): se corrige, no se vacía. Vale también en el archivo: de
        # ahí sale el RUT si se deshace el egreso.
        if v == "":
            return {"ok": False, "error": "El RUT no se puede borrar: escribe el correcto."}
        if not camas.rut_identifica(v):
            return {"ok": False, "error": "El RUT no es válido (dígito verificador)."}
        return {"ok": True, "valor": camas.rut_normal(v)}
    if len(v.encode("utf-16-le", "surrogatepass")) // 2 > meta.get("max", 500):
        return {"ok": False, "error": f"{meta['etiqueta']}: máximo {meta.get('max', 500)} caracteres."}
    return {"ok": True, "valor": v}


def _for_in(x) -> list:
    """Las llaves que recorre `for (k in x)` con hasOwnProperty, con su valor."""
    if isinstance(x, dict):
        return [(k, x[k]) for k in js.claves(x)]
    if isinstance(x, (list, str)):
        return [(str(i), v) for i, v in enumerate(x)]
    return []


def _recalcular_dias(ubic, campos) -> dict:
    if ubic["tipo"] != "egresado":
        return {}
    a = ubic["obj"]
    ing = campos["FECHA_INGRESO"] if "FECHA_INGRESO" in campos else a.get("FECHA_INGRESO")
    egr = campos["FECHA_EGRESO"] if "FECHA_EGRESO" in campos else a.get("FECHA_EGRESO")

    def iso(x):
        t = s(x)
        return t[:10] if t else ""

    salida = {}
    if iso(ing) and iso(egr):
        salida["DIAS_TOTAL"] = fechas.dias_entre(iso(ing), iso(egr))
        if a.get("DIAS_VM_TOTAL") not in ("", None):
            salida["_avisoVM"] = True
    return salida


def _texto_celda(v) -> str:
    return "" if v is None else js.texto(v)


def corregir(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordCorregirFicha, bajo el candado de escritura del RCE (conLock de Diego)."""
    return camas.con_candado("coordCorregirFicha", lambda: _corregir(datos, ahora, quien))


def _corregir(datos: dict, ahora: datetime, quien: str) -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    ubic = ubicar(datos.get("patientId"), datos.get("idCama"))
    if ubic is None:
        return err("No se encontró ese paciente, ni en cama ni en el archivo.", NO_ENCONTRADO)
    obj = ubic["obj"]
    horas = js.o(datos.get("horas"), {})
    campos, aplicados = {}, []
    for campo, valor in _for_in(js.o(datos.get("cambios"), {})):
        meta = CAMPOS.get(campo)
        if meta is None:
            return err(f"El campo «{campo}» no se puede corregir desde aquí.", VALIDACION)
        if meta.get("soloArchivo") and ubic["tipo"] != "egresado":
            return err(meta["etiqueta"] + " solo existe en un paciente que ya egresó.", VALIDACION)
        val = validar(campo, meta, valor)
        if not val["ok"]:
            return err(val["error"], VALIDACION)
        antes = _texto_celda(obj.get(campo))
        antes_n = antes[:10] if meta["tipo"] == "fecha" else antes
        h = js.recortar(s(horas.get(campo) if isinstance(horas, dict) else None))
        h = h if _HH_MM.match(h) else ""
        a, n = antes_n, js.texto(val["valor"])
        if n == a:
            # Solo la HORA de ingreso también es un cambio (RCE-KINE 7.32): de ella depende qué entra a la hospitalización.
            hora_antes = s(obj.get("TS_INGRESO"))[11:16]
            if campo != "FECHA_INGRESO" or not n or not _HORA_VALIDA.match(h) or h == hora_antes:
                continue
            a, n = js.recortar(a + " " + hora_antes), n + " " + h
        campos[campo] = val["valor"]
        aplicados.append({"c": campo, "a": a, "n": n, "f": g["firma"], "ts": fechas.ts(ahora)})
        if meta.get("ts"):
            if val["valor"] == "":
                campos[meta["ts"]] = ""
            elif h:
                campos[meta["ts"]] = js.texto(val["valor"]) + " " + h
            else:
                ts_ant = s(obj.get(meta["ts"]))
                campos[meta["ts"]] = js.texto(val["valor"]) + " " + (ts_ant[11:16] if len(ts_ant) >= 16 else "08:00")
    if not aplicados:
        return ok({"sinCambios": True, "tipo": ubic["tipo"]})
    f_ing = js.texto(campos["FECHA_INGRESO"] if "FECHA_INGRESO" in campos else js.o(obj.get("FECHA_INGRESO"), ""))[:10]
    f_egr = js.texto(campos["FECHA_EGRESO"] if "FECHA_EGRESO" in campos else js.o(obj.get("FECHA_EGRESO"), ""))[:10]
    if f_ing and f_egr and js.menor(f_egr, f_ing):
        return err(f"La fecha de ingreso ({f_ing}) no puede ser posterior a la de egreso ({f_egr}).", VALIDACION)
    if ubic["tipo"] == "activo" and js.verdad(campos.get("TS_INGRESO")) and _HORA_VALIDA.match(campos["TS_INGRESO"][11:16]) \
            and _fecha_real(f_ing) and camas.ingreso_futuro(campos["TS_INGRESO"], ahora):
        return err(f"El ingreso no puede quedar en el futuro ({campos['TS_INGRESO']}). Revisa la fecha y la hora.", VALIDACION)
    previas = correcciones(obj)
    campos["CORRECCIONES_JSON"] = js.stringify(previas + aplicados)
    salen = rango.evaluaciones_que_salen(s(obj.get("PATIENT_ID")), obj, {**obj, **campos}, ahora)
    if ubic["tipo"] == "activo" and "FECHA_INGRESO" in campos:
        campos.update(rango.espejo_propio({**obj, **campos}, s(obj.get("PATIENT_ID")), ahora))
    recalc = _recalcular_dias(ubic, campos)
    aviso_vm = bool(recalc.pop("_avisoVM", False))
    campos.update(recalc)
    repo.actualizar(ubic["hoja"], ubic["col"], ubic["id"], campos)
    pid = s(obj.get("PATIENT_ID"))
    if ubic["tipo"] == "activo" and "FECHA_INGRESO" in campos:   # y las del celular, que espejo_propio no mira
        from . import kaptus_lote
        kaptus_lote.refrescar_escalas(pid, ahora=ahora)
    for x in aplicados:
        etiqueta = CAMPOS[x["c"]]["etiqueta"] if x["c"] in CAMPOS else x["c"]
        _auditar(ahora, quien, g["firma"], "COORD_CORRIGE_FICHA", ubic["id"], f"{etiqueta}: «{x['a']}» → «{x['n']}»",
                 entidad=ubic["hoja"], patient_id=pid)
    return ok({
        "tipo": ubic["tipo"], "idCama": ubic["id"] if ubic["tipo"] == "activo" else "", "patientId": pid,
        "corregidos": len(aplicados), "diasTotal": recalc.get("DIAS_TOTAL"), "avisoVM": aviso_vm,
        "fueraDeRango": len(salen),   # se avisa, no se frena: la fecha nueva puede ser la buena. Siempre, como Diego (0 = ninguna)
        "correcciones": previas + aplicados, "accion": "corregir_ficha", "entidad": ubic["hoja"],
    })


def ficha(datos: dict, ahora: datetime, quien: str = "") -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    ubic = ubicar(datos.get("patientId"), datos.get("idCama"))
    if ubic is None:
        return err("No se encontró ese paciente, ni en cama ni en el archivo.", NO_ENCONTRADO)
    o, lista = ubic["obj"], []
    for c, meta in CAMPOS.items():
        if meta.get("soloArchivo") and ubic["tipo"] != "egresado":
            continue
        val = _texto_celda(o.get(c))
        tsv = s(o.get(meta["ts"])) if meta.get("ts") else ""
        lista.append({"campo": c, "etiqueta": meta["etiqueta"], "tipo": meta["tipo"],
                      "valor": val[:10] if meta["tipo"] == "fecha" else val,
                      "hora": tsv[11:16] if len(tsv) >= 16 else "", "corregido": campo_corregido(o, c)})
    return ok({
        "tipo": ubic["tipo"], "idCama": ubic["id"] if ubic["tipo"] == "activo" else s(o.get("CAMA_ORIGEN")),
        "patientId": s(o.get("PATIENT_ID")), "nombre": s(o.get("NOMBRE")),
        "dias": o.get("DIAS_TOTAL") if ubic["tipo"] == "egresado" else None,
        "campos": lista, "correcciones": correcciones(o),
    })


# ---------------------------------------------------------------------------
# Supervisiones de la pauta 22, eventos del celular y PIN
# ---------------------------------------------------------------------------

def supervisiones(datos: dict, ahora: datetime, entregados: "list | None" = None) -> dict:
    """coordSupervisiones: no exige sesión de coordinación (Diego, 1-dic-2026)."""
    hoy = fechas.hoy(ahora)
    mes = js.texto(datos["mes"]) if _MES.match(s(datos.get("mes"))) else hoy[:7]
    nombres = {}
    for k in camas.leer_todos("KINESIOLOGOS"):
        if js.verdad(k.get("FIRMA")):
            nombres[js.recortar(js.texto(k["FIRMA"])).upper()] = js.recortar(s(k.get("NOMBRE")))
    rut_de = {}
    for c in camas.leer_todos("CAMAS_ESTADO"):
        if js.verdad(c.get("PATIENT_ID")) and js.verdad(c.get("RUT")):
            rut_de[js.texto(c["PATIENT_ID"])] = js.texto(c["RUT"])
    for a in camas.leer_todos("ARCHIVO_PACIENTES"):
        if js.verdad(a.get("PATIENT_ID")) and js.verdad(a.get("RUT")) and not rut_de.get(js.texto(a["PATIENT_ID"])):
            rut_de[js.texto(a["PATIENT_ID"])] = js.texto(a["RUT"])
    items = []
    for f in camas.leer_donde("KAPTUS_EVENTOS", "CODIGO", "SUPERVISION_SUCCION"):
        if s(f.get("ESTADO")) == "anulado" or s(f.get("HORA"))[:7] != mes:
            continue
        try:
            d = js.parse(js.o(f.get("DATOS_JSON"), "{}"))
        except (ValueError, TypeError):
            d = {}
        d = d if isinstance(d, dict) else {}
        sup = js.recortar(s(f.get("FIRMA")))
        hora = js.texto(f.get("HORA"))
        items.append({"id": js.texto(f.get("ID_EVENTO")), "fecha": hora[:10], "hora": hora[11:16],
                      "cama": s(f.get("ID_CAMA")), "supervisorFirma": sup, "supervisor": js.o(nombres.get(sup.upper()), sup),
                      "supervisado": s(d.get("supervisado")), "resp": s(d.get("resp")),
                      "rut": js.o(rut_de.get(s(f.get("PATIENT_ID"))), "")})
        if items[-1]["rut"] and entregados is not None:
            entregados.append(s(f.get("PATIENT_ID")) or "sin-pid:evento:" + items[-1]["id"])
    items.sort(key=lambda i: (i["fecha"] + i["hora"]))
    return ok({"mes": mes, "items": items, "accion": "consulta supervisiones " + mes, "entidad": "KAPTUS_EVENTOS"})


def _base36(n: int) -> str:
    digitos = "0123456789abcdefghijklmnopqrstuvwxyz"
    salida = ""
    while True:
        n, r = divmod(n, 36)
        salida = digitos[r] + salida
        if n == 0:
            return salida


def _id_evento(prefijo: str, ahora: datetime) -> str:
    """'anul'/'corr' + Date.now().toString(36) + Math.floor(Math.random() * 1e6).toString(36)."""
    return prefijo + _base36(int(ahora.timestamp() * 1000)) + _base36(secrets.randbelow(10 ** 6))


def _pulse_auditar(ahora, quien, firma, accion, resumen, fila: dict):
    """`fila`: el control, evento o gasometría que se corrige; de ahí salen la cama y el paciente (Diego no los anota)."""
    _auditar(ahora, quien, firma, accion, js.texto(js.o(fila.get("ID_CAMA"), "")), js.texto(resumen)[:300],
             entidad="PULSE", patient_id=js.texto(js.o(fila.get("PATIENT_ID"), "")))


def _aplicar_correccion(id_evento, en, motivo, firma) -> bool:
    fila = camas.buscar_completa("KAPTUS_EVENTOS", "ID_EVENTO", id_evento)
    if not fila:
        return False
    try:
        d = js.parse(js.o(fila.get("DATOS_JSON"), "{}"))
    except (ValueError, TypeError):
        d = {}
    d = d if isinstance(d, dict) else {}
    if not js.verdad(d.get("_horaOriginal")):
        d["_horaOriginal"] = s(fila.get("HORA"))
    d["hora"] = en[11:16]
    d["_corregido"] = {"en": en[:16], "motivo": js.texto(motivo)[:200], "firma": js.texto(firma)[:8]}
    t = fechas.turno_logico(en[:10], en[11:16])
    repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", id_evento, {
        "HORA": en[:16], "FECHA": t["FECHA"], "TURNO": t["TURNO"], "TURNO_KEY": t["TURNO_KEY"],
        "DATOS_JSON": js.stringify(d)})
    return True


def corregir_evento(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordCorregirEventoKaptus, bajo el candado de escritura del RCE."""
    return camas.con_candado("coordCorregirEventoKaptus", lambda: _corregir_evento(datos, ahora, quien))


def _fecha_real(v: str) -> bool:
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def _corregir_evento(datos: dict, ahora: datetime, quien: str) -> dict:
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    from . import kaptus_lote
    id_ev = s(datos.get("idEvento"))
    fila = camas.buscar_completa("KAPTUS_EVENTOS", "ID_EVENTO", id_ev) if id_ev else None
    if not fila:
        return err("Ese evento no está en el RCE.", NO_ENCONTRADO)
    hora_fila = s(fila.get("HORA"))
    comun = {"ID_CAMA": s(fila.get("ID_CAMA")), "PATIENT_ID": s(fila.get("PATIENT_ID")), "FECHA": fila.get("FECHA"),
             "TURNO": fila.get("TURNO"), "TURNO_KEY": fila.get("TURNO_KEY")}
    if datos.get("anular") is True:
        motivo_a = js.recortar(s(datos.get("motivo")))
        if len(motivo_a) < 4:
            return err("Escribe por qué se anula.", VALIDACION)
        repo.actualizar("KAPTUS_EVENTOS", "ID_EVENTO", id_ev, {"ESTADO": "anulado"})
        kaptus_lote.refrescar_escalas(fila.get("PATIENT_ID"), ahora=ahora, antes=fila)
        repo.insertar("KAPTUS_EVENTOS", {
            "ID_EVENTO": _id_evento("anul", ahora), **comun, "HORA": hora_fila[:16], "CODIGO": "CORRECCION",
            "FIRMA": g["firma"], "ESTADO": "anulado",
            "DATOS_JSON": js.stringify({"corrige": id_ev, "anula": True, "en": hora_fila[:16], "motivo": motivo_a[:200],
                                        "origen": "RCE"}),
            "RECIBIDO_EN": fechas.ahora_ts(ahora)})
        _pulse_auditar(ahora, quien, g["firma"], "COORD_ANULAR_EVENTO", id_ev + " · " + motivo_a[:80], fila)
        return ok({"idEvento": id_ev, "anulado": True, "firma": g["firma"]})
    hora = s(datos.get("hora"))
    fecha = s(datos.get("fecha")) if js.verdad(datos.get("fecha")) else hora_fila[:10]
    if not _HORA_VALIDA.match(hora) or not _FECHA.match(fecha):
        return err("Escribe la fecha y la hora (HH:mm).", VALIDACION)
    if not _fecha_real(fecha):   # revisión del PR #46: Diego la deja pasar y turno_logico se cae (INTERNO)
        return err("Esa fecha no existe.", VALIDACION)
    en = fecha + " " + hora
    if js.menor(fechas.ts(ahora), en):
        return err("La hora corregida no puede quedar en el futuro.", VALIDACION)
    motivo = js.recortar(s(datos.get("motivo")))
    if len(motivo) < 4:
        return err("Escribe por qué se corrige.", VALIDACION)
    if js.recortar(s(fila.get("CODIGO"))) == "EVALUACION":   # una medición no se saca de la hospitalización
        ep = (ubicar(fila.get("PATIENT_ID"), None) or {"obj": {}})["obj"]
        t = fechas.turno_logico(fecha, hora)
        cual = rango.fuera(ep, t["FECHA"], t["TURNO"], ahora)
        if cual:
            return err(rango.motivo_fuera(ep, "La evaluación", t["FECHA"], t["TURNO"], cual), VALIDACION)
    if _TS_KAPTUS.match(en):
        _aplicar_correccion(id_ev, en, motivo, g["firma"])
        kaptus_lote.refrescar_escalas(fila.get("PATIENT_ID"), ahora=ahora, antes=fila)
    repo.insertar("KAPTUS_EVENTOS", {
        "ID_EVENTO": _id_evento("corr", ahora), **comun, "HORA": en, "CODIGO": "CORRECCION", "FIRMA": g["firma"],
        "ESTADO": "anulado",
        "DATOS_JSON": js.stringify({"corrige": id_ev, "en": en, "motivo": motivo[:200], "origen": "RCE"}),
        "RECIBIDO_EN": fechas.ahora_ts(ahora)})
    _pulse_auditar(ahora, quien, g["firma"], "COORD_CORREGIR_EVENTO",
                   f"{id_ev} · {hora_fila[:16]} → {en} · {motivo[:80]}", fila)
    return ok({"idEvento": id_ev, "hora": en, "firma": g["firma"]})


def pin_restablecer(datos: dict, ahora: datetime, quien: str = "") -> dict:
    """coordPinRestablecer sobre el PIN del celular (movil.Credencial): la firma de KINESIOLOGOS se busca sin
    distinguir mayúsculas y su EMAIL tiene que estar en la dotación (MOVIL_USUARIOS)."""
    from movil import ingreso
    g = exigir_sesion(datos.get("token"), ahora, quien)
    if not g["ok"]:
        return g
    buscada = js.recortar(s(datos.get("firma"))).upper()
    k = next((x for x in camas.leer_todos("KINESIOLOGOS") if buscada and js.recortar(s(x.get("FIRMA"))).upper() == buscada),
             None)
    if k is None:
        return err("Esa firma no existe en KINESIOLOGOS.", VALIDACION)
    firma = js.recortar(s(k.get("FIRMA"))).upper()
    # Las dos líneas (`pin_temporal` y esta) se confirman juntas, y antes que el PIN (ver cambiar_clave).
    with transaction.atomic(), transaction.atomic(using=ALIAS):
        pin = ingreso.emitir_pin_temporal(s(k.get("EMAIL")), ahora)
        if pin is None:
            return err("Esa firma no tiene un correo de la dotación del celular (MOVIL_USUARIOS).", VALIDACION)
        _auditar(ahora, quien, g["firma"], "COORD_PIN_RESTABLECER", firma,
                 f"{g['firma']} restableció el PIN de Pulse de {firma} (temporal entregado en persona)",
                 entidad="PULSE")
    return ok({"firma": firma, "accion": "pin_restablecido", "pinTemporal": pin})
