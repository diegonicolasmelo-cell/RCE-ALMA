"""Ingreso con PIN del celular (`mov_login`, `mov_definirPin`) con lo que el diseño (6.5) agrega y hoy no existe:
bloqueo a los 5 fallos seguidos (15 minutos, como Pulse), límite de intentos por origen y por correo (`tens.limite`,
con claves propias `m…`), y sesión hasta el próximo corte de turno (decisiones 1 y 2 del plan).

- El correo tiene que estar en MOVIL_USUARIOS (base clínica); el PIN vive en `movil.Credencial` (base default) con
  `make_password(pin + MOVIL_PIMIENTA)`. Sin credencial: PIN_NO_DEFINIDO, y el primer PIN lo define quien tenga la
  llave de la app (como hoy).
- `login` devuelve además `sesion` (64 hex) y `vence` (ISO). En la base solo queda la huella SHA-256 del token.
- `definirPin` respeta el bloqueo y un PIN actual errado cuenta como fallo (si no, sería una puerta trasera para
  probar PIN); cerrar las sesiones del correo al cambiarlo.
- Con MOVIL_SIN_LLAVE (ingreso sin enlace) el correo y la clave son la única puerta: todo rechazo de `login` es
  PIN_INCORRECTO y todo rechazo de `definirPin` es PIN_ACTUAL_INCORRECTO (correo inexistente, sin PIN, errado,
  temporal vencido o bloqueado), con los mismos hash y sumando igual a los límites; la clave nueva lleva 8 caracteres.
Nunca se registra un PIN ni un token."""
import math
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import OperationalError, transaction

from rce.logica import fechas, js
from rce.logica.candado import bajo_candado
from tens.formato import iso, largo_utf16
from tens.models import Intento
from tens.servicio import acceso, limite

from . import auditoria, dotacion, llaves, pases
from .models import CodigoCorreo, Credencial, Sesion

MAX_FALLOS = 5
MINUTOS_BLOQUEO = 15
HORAS_PURGA = 24
HORAS_TEMPORAL = 24
LARGO_MINIMO = 4
LARGO_MINIMO_SIN_LLAVE = 8


def largo_minimo() -> int:
    """Caracteres de una clave nueva: 4 como hoy; 8 cuando la clave es lo único que protege la puerta."""
    return LARGO_MINIMO_SIN_LLAVE if llaves.modo_sin_llave() else LARGO_MINIMO


def sesion_exigida() -> bool:
    """El único lugar que decide si se exige la sesión: MOVIL_EXIGIR_SESION, o MOVIL_SIN_LLAVE (siempre)."""
    return bool(getattr(settings, "MOVIL_EXIGIR_SESION", False)) or llaves.modo_sin_llave()


def _primer_pin() -> str:
    return "libre" if getattr(settings, "MOVIL_PRIMER_PIN", "temporal") == "libre" else "temporal"


def emitir_pin_temporal(correo_pedido: str, ahora: datetime) -> "str | None":
    """PIN temporal de 8 dígitos para definir el primer PIN (o uno olvidado), válido 24 h. Guarda solo su hash con la
    pimienta, cierra las sesiones del correo, borra su bloqueo y sus fallos (el PIN sirve de inmediato) y audita sin el
    PIN. None si el correo no está en la dotación."""
    correo = dotacion.fila_usuario(dotacion.correo_normal(correo_pedido))
    if correo is None:
        return None
    pin = f"{secrets.randbelow(10 ** 8):08d}"
    codificado = make_password(pin + _pimienta())
    with transaction.atomic():
        cred, _ = Credencial.objects.select_for_update().get_or_create(correo=correo)
        cred.pin_hash, cred.temporal = codificado, True
        cred.temporal_vence, cred.actualizado = ahora + timedelta(hours=HORAS_TEMPORAL), ahora
        cred.fallos, cred.bloqueado_hasta = 0, None   # si no, quien llama porque quedó bloqueado seguiría 15 min fuera
        cred.save()
        cerrar_sesiones(correo)
        pases.revocar(correo)   # como pau_revocarPases de supervisionCrearUsuarios: la clave nueva corta el pase
        anular_codigos(correo)
        Intento.objects.filter(clave=_clave_correo(correo)).delete()
        # La línea vive en la base clínica y se confirma antes que el PIN: sin ella no hay PIN nuevo (el orden y su
        # límite, en rce.logica.coordinacion.cambiar_clave).
        auditoria.registrar(ahora, correo, "pin_temporal", "", obligatoria=True)
    return pin


def anular_codigos(correo: str, salvo: "int | None" = None) -> None:
    """Los códigos por correo de esta persona dejan de valer, y los pedidos en espera ya no salen (salvo el `salvo`)."""
    if getattr(settings, "MOVIL_CODIGO_CORREO", False):   # apagado no hay códigos: ni una consulta de más
        CodigoCorreo.objects.filter(correo=correo, estado__in=CodigoCorreo.ABIERTOS).exclude(pk=salvo or 0).update(
            estado=CodigoCorreo.ANULADO, codigo_hash="")


def _pimienta() -> str:
    return getattr(settings, "MOVIL_PIMIENTA", "") or ""


def _texto_pin(pin) -> "str | None":
    """El PIN como lo concatena JS (`sal + ":" + pin`); None si no hay PIN (nunca coincide)."""
    if pin is None or isinstance(pin, (dict, list)):
        return None
    texto = js.texto(pin)
    try:
        (texto + _pimienta()).encode("utf-8")
    except UnicodeEncodeError:
        return None
    return texto


def _pin_correcto(pin, codificado: str) -> bool:
    texto = _texto_pin(pin)
    return bool(codificado) and texto is not None and check_password(texto + _pimienta(), codificado)


# Se crea al cargar el módulo (menor 1 de la revisión del PR #69): si naciera en el primer correo inexistente, esa
# respuesta haría dos hashes y sería una señal única por proceso.
_RELLENO: str = make_password(secrets.token_hex(32))


def _gastar_hash_de_relleno(pin) -> None:
    """Ingreso m1 (revisión del PR #64): un correo inexistente, sin PIN o bloqueado verifica el PIN contra un hash de
    relleno (mismo hasher que los PIN de verdad, sal y secreto al azar del proceso), para tardar lo mismo que un PIN
    errado y que el tiempo no delate qué correos existen. Nunca coincide y su resultado no se usa; la respuesta (texto
    y código) no cambia."""
    _pin_correcto(pin, _RELLENO)


# ---------------------------------------------------------------------------
# Límite de intentos (tens.limite, con claves propias)
# ---------------------------------------------------------------------------

def _cupo_origen(pantalla: bool) -> tuple:
    """(prefijo, tope) del contador de fallos por origen. El hospital sale por una sola IP y 20 errores entre todos dejarían a
    todos fuera: la pantalla del RCE y, con MOVIL_SIN_LLAVE, el celular tienen cada uno el suyo, de 300, y ninguno gasta el
    cupo del otro. Con la llave de la app, el celular sigue con el de siempre."""
    if pantalla:
        return "mf:p:", settings.RCE_LIMITE_FALLOS_ORIGEN
    if llaves.modo_sin_llave():
        return "mf:m:", settings.MOVIL_LIMITE_FALLOS_ORIGEN
    return "mf:o:", settings.KAPTUS_LIMITE_FALLOS_ORIGEN


def _clave_correo(correo: str) -> str:
    return "mf:c:#" + acceso.sha256(correo)


def _claves(origen: str, correo: str, pantalla: bool) -> list:
    claves = [limite.clave(_cupo_origen(pantalla)[0], origen)]
    if correo:
        claves.append(_clave_correo(correo))
    return claves


def _limite_excedido(origen: str, correo: str, ahora: datetime, pantalla: bool) -> bool:
    if not origen:
        return False
    maximo_o, ventana_o = _cupo_origen(pantalla)[1]
    maximo_c, ventana_c = settings.KAPTUS_LIMITE_FALLOS_CORREO
    por_origen, *por_correo = _claves(origen, correo, pantalla)
    if limite.excedido(por_origen, ahora, maximo_o, ventana_o):
        return True
    return bool(por_correo) and limite.excedido(por_correo[0], ahora, maximo_c, ventana_c)


def _contar_fallo(origen: str, correo: str, ahora: datetime, pantalla: bool) -> None:
    if not origen:
        return

    def dentro():
        limite.limpiar(ahora)
        for clave in _claves(origen, correo, pantalla):
            limite.anotar(clave, ahora)

    acceso.bajo_candado(dentro)


# ---------------------------------------------------------------------------
# Sesiones
# ---------------------------------------------------------------------------

def _huella(token: str) -> str:
    return acceso.sha256(token)


def purgar_sesiones(ahora: datetime) -> None:
    Sesion.objects.filter(vence__lt=ahora - timedelta(hours=HORAS_PURGA)).delete()


def abrir_sesion(correo: str, ahora: datetime, pantalla: bool = False) -> tuple:
    """(token, vence): el token se entrega una vez; vence en el próximo corte de turno (09:00 o 21:00). Con
    `pantalla`, la sesión nace marcada como de la pantalla del RCE y con uso ahora, en una sola escritura (Ingreso m4:
    nunca existe, ni un instante, como sesión del celular)."""
    token = secrets.token_hex(32)
    vence = fechas.fin_del_turno(ahora)
    Sesion.objects.create(huella=_huella(token), correo=correo, creada=ahora, vence=vence, pantalla=pantalla,
                          ultimo_uso=ahora if pantalla else None)
    return token, vence


def sesion_vigente(token, ahora: datetime) -> "str | None":
    """El correo de una sesión abierta y no vencida cuyo correo sigue en la dotación (revisión m2), o None."""
    if not isinstance(token, str) or not token or len(token) > 200:
        return None
    # Bloque 4a: una sesión de la pantalla del RCE no sirve en el celular (vive en una cookie HttpOnly).
    s = Sesion.objects.filter(huella=_huella(token), vence__gt=ahora, pantalla=False).first()
    return s.correo if s and dotacion.fila_usuario(s.correo) is not None else None


def cerrar_sesiones(correo: str) -> None:
    Sesion.objects.filter(correo=correo).delete()


def cerrar_sesion(cuerpo: dict) -> dict:
    """«Cerrar sesión» en el equipo: borra solo la sesión que se presenta (`revisar_sesion` ya comprobó que vale)."""
    Sesion.objects.filter(huella=_huella(cuerpo["sesion"]), pantalla=False).delete()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Bloqueo
# ---------------------------------------------------------------------------

def _bloqueo_restante(cred: "Credencial | None", ahora: datetime) -> int:
    if cred is None or cred.bloqueado_hasta is None or cred.bloqueado_hasta <= ahora:
        return 0
    return max(1, math.ceil((cred.bloqueado_hasta - ahora).total_seconds() / 60))


def _sumar_fallo(correo: str, ahora: datetime) -> bool:
    """+1 fallo seguido; al quinto, bloqueo de 15 minutos y el contador vuelve a 0. True si bloqueó."""
    with transaction.atomic():
        cred = Credencial.objects.select_for_update().get(correo=correo)
        cred.fallos += 1
        bloquea = cred.fallos >= MAX_FALLOS
        if bloquea:
            cred.fallos = 0
            cred.bloqueado_hasta = ahora + timedelta(minutes=MINUTOS_BLOQUEO)
        cred.actualizado = ahora
        cred.save()
    return bloquea


def _bloqueado(minutos: int) -> dict:
    return {"ok": False, "error": "USUARIO_BLOQUEADO", "minutos": minutos}


# ---------------------------------------------------------------------------
# Acciones
# ---------------------------------------------------------------------------

SIN_PERMISO = "SIN_PERMISO"


def _abrir_si_sigue_igual(cred: Credencial, ficha: "dict | None", ahora: datetime, pantalla: bool) -> "dict | None":
    """La sesión (y el pase) de quien acaba de probar su clave, o None si esa clave ya no es la vigente. Verificar el hash
    es lento: en medio pudo cambiar y cerrar las sesiones que había. La fila bloqueada ordena los dos: o el cambio se ve
    aquí, o espera y cierra lo que aquí se abre."""
    # Las limpiezas borran filas de otras personas: antes de bloquear, para no cruzarse con otro ingreso.
    purgar_sesiones(ahora)
    pases.limpiar(ahora)
    with transaction.atomic():
        hoy = Credencial.objects.select_for_update().filter(pk=cred.pk).first()
        if hoy is None or hoy.pin_hash != cred.pin_hash or hoy.temporal or _bloqueo_restante(hoy, ahora):
            return None
        hoy.fallos, hoy.bloqueado_hasta, hoy.actualizado = 0, None, ahora
        hoy.save(update_fields=["fallos", "bloqueado_hasta", "actualizado"])
        token, vence = abrir_sesion(cred.correo, ahora, pantalla=pantalla)
        r = {"sesion": token, "vence": iso(vence)}
        if ficha is not None and pases.recibe_pase(ficha):
            r.update(pases.emitir(ficha, ahora))   # si falla, login ok sin pase (y la sesión queda)
            if transaction.get_rollback():   # el fallo se llevó la transacción entera: la sesión no va a quedar
                raise OperationalError(_INTERBLOQUEO, "deadlock")
    return r


_INTERBLOQUEO = 1213
INTENTOS_ABRIR = 3


def _abrir_con_reintento(cred: Credencial, ficha: "dict | None", ahora: datetime, pantalla: bool) -> "dict | None":
    """Un interbloqueo se resuelve al instante y se reintenta; una espera vencida ya gastó 10 segundos y no."""
    for intento in range(1, INTENTOS_ABRIR + 1):
        try:
            return _abrir_si_sigue_igual(cred, ficha, ahora, pantalla)
        except OperationalError as e:
            if intento == INTENTOS_ABRIR or not e.args or e.args[0] != _INTERBLOQUEO:
                raise
    raise AssertionError("inalcanzable")


def _verificar_clave(correo: str, pin, ahora: datetime, origen: str, pantalla: bool) -> tuple:
    """(credencial, None) si es la clave de esta persona de la dotación; si no, (None, respuesta), ya contado y anotado."""
    parejo = llaves.modo_sin_llave()

    def rechazo(respuesta: dict) -> dict:
        return {"ok": False, "error": "PIN_INCORRECTO"} if parejo else respuesta

    cred = Credencial.objects.filter(correo=correo).first()
    espera = _bloqueo_restante(cred, ahora)
    if espera:
        _gastar_hash_de_relleno(pin)
        if parejo:
            _contar_fallo(origen, correo, ahora, pantalla)
        auditoria.registrar(ahora, correo, "login_bloqueado", "")
        return None, rechazo(_bloqueado(espera))
    if cred is None or not cred.pin_hash or cred.temporal:  # un PIN temporal no sirve para entrar (G2)
        _gastar_hash_de_relleno(pin)
        if parejo:
            _contar_fallo(origen, correo, ahora, pantalla)
        return None, rechazo({"ok": False, "error": "PIN_NO_DEFINIDO"})
    if not _pin_correcto(pin, cred.pin_hash):
        _contar_fallo(origen, correo, ahora, pantalla)
        if _sumar_fallo(correo, ahora):
            auditoria.registrar(ahora, correo, "login_fallido", f"bloqueo {MINUTOS_BLOQUEO} min")
            return None, rechazo(_bloqueado(MINUTOS_BLOQUEO))
        auditoria.registrar(ahora, correo, "login_fallido", "")
        return None, {"ok": False, "error": "PIN_INCORRECTO"}
    return cred, None


def probar_clave(correo: str, pin, ahora: datetime, origen: str) -> tuple:
    """La clave de quien ya tiene sesión, para activar la huella: mismos topes, bloqueo y líneas que `login`."""
    if _limite_excedido(origen, correo, ahora, False):
        return None, acceso.error("OCUPADO_REINTENTAR")
    cred, negado = _verificar_clave(correo, pin, ahora, origen, False)
    if cred is not None:
        Credencial.objects.filter(pk=cred.pk, pin_hash=cred.pin_hash).update(fallos=0, actualizado=ahora)
    return cred, negado


def login(cuerpo: dict, ahora: datetime, origen: str = "", pantalla: bool = False, admitir=None) -> dict:
    """`pantalla` y `admitir` son de la pantalla del RCE (Ingreso m4): con el PIN correcto, si `admitir(correo)` es
    falso responde SIN_PERMISO sin abrir sesión (y lo anota como `login_sin_permiso`); si no, la sesión nace marcada
    como de pantalla y la respuesta trae en `admitido` lo que `admitir` devolvió."""
    correo_pedido = dotacion.correo_normal(js.o(cuerpo.get("correo"), cuerpo.get("rut")))
    if _limite_excedido(origen, correo_pedido, ahora, pantalla):
        return acceso.error("OCUPADO_REINTENTAR")
    correo = dotacion.fila_usuario(correo_pedido)
    parejo = llaves.modo_sin_llave()   # sin llave: todo rechazo se ve, se cuenta y tarda igual (no delata el correo)

    def rechazo(respuesta: dict) -> dict:
        return {"ok": False, "error": "PIN_INCORRECTO"} if parejo else respuesta

    if correo is None:
        _gastar_hash_de_relleno(cuerpo.get("pin"))
        _contar_fallo(origen, correo_pedido if parejo else "", ahora, pantalla)
        return rechazo({"ok": False, "error": "USUARIO_NO_ENCONTRADO"})
    cred, negado = _verificar_clave(correo, cuerpo.get("pin"), ahora, origen, pantalla)
    if negado:
        return negado
    admitido = admitir(correo) if admitir is not None else None
    if admitir is not None and not admitido:
        auditoria.registrar(ahora, correo, "login_sin_permiso", "")   # menor 4 de la revisión del PR #69
        Credencial.objects.filter(pk=cred.pk, pin_hash=cred.pin_hash).update(fallos=0, bloqueado_hasta=None,
                                                                             actualizado=ahora)
        return {"ok": False, "error": SIN_PERMISO}
    # mov_login (svc_movil.gs l. 412-417): Supervisión, Coordinación y administradores reciben además el pase.
    # La pantalla del RCE no lo recibe: las pautas y la auditoría son del celular.
    ficha = None if pantalla else dotacion.ficha(correo)
    try:
        abierta = _abrir_con_reintento(cred, ficha, ahora, pantalla)
    except OperationalError as e:
        if not acceso.base_ocupada(e):
            raise
        return acceso.error("OCUPADO_REINTENTAR")   # no quedó ninguna sesión
    if abierta is None:   # la clave cambió, o la cuenta se bloqueó, mientras se verificaba: no es un error de tipeo
        auditoria.registrar(ahora, correo, "login_fallido", "la clave o el bloqueo cambió al entrar")
        return {"ok": False, "error": "PIN_INCORRECTO"}
    auditoria.registrar(ahora, correo, "login", "")
    r = {"ok": True, "correo": correo, **abierta}
    if not pantalla:
        from . import huella   # aquí y no arriba: huella usa este módulo
        r.update(huella.para_el_ingreso(correo))
    if admitir is not None:
        r["admitido"] = admitido   # lo que `admitir` validó (la firma, en la pantalla): no se vuelve a consultar
    return r


def definir_pin(cuerpo: dict, ahora: datetime, origen: str = "", exigir_temporal: bool = False) -> dict:
    """`exigir_temporal` (pantalla del RCE, bloque 4a): el primer PIN exige el temporal de coordinación sea cual sea
    MOVIL_PRIMER_PIN (la pantalla no tiene la llave de la app)."""
    pin_nuevo = cuerpo.get("pinNuevo")
    if not js.verdad(pin_nuevo) or largo_utf16(js.texto(pin_nuevo)) < largo_minimo():
        return {"ok": False, "error": "PIN_DEMASIADO_CORTO"}
    parejo = llaves.modo_sin_llave()   # como en login: ni la respuesta ni el costo delatan si el correo existe
    if parejo and _texto_pin(pin_nuevo) is None:
        return {"ok": False, "error": "PIN_DEMASIADO_CORTO"}

    def rechazo(respuesta: dict) -> dict:
        return {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"} if parejo else respuesta

    correo_pedido = dotacion.correo_normal(js.o(cuerpo.get("correo"), cuerpo.get("rut")))
    if _limite_excedido(origen, correo_pedido, ahora, exigir_temporal):
        return acceso.error("OCUPADO_REINTENTAR")
    correo = dotacion.fila_usuario(correo_pedido)
    if correo is None:
        if parejo:   # lo mismo que hace un correo que existe: crear un hash, tomar el candado y verificar otro
            make_password(_texto_pin(pin_nuevo) + _pimienta())
            with bajo_candado("movil", 20):
                pass
            _gastar_hash_de_relleno(cuerpo.get("pinActual"))
        _contar_fallo(origen, correo_pedido if parejo else "", ahora, exigir_temporal)
        return rechazo({"ok": False, "error": "USUARIO_NO_ENCONTRADO"})
    texto_nuevo = _texto_pin(pin_nuevo)
    if texto_nuevo is None:
        return {"ok": False, "error": "PIN_DEMASIADO_CORTO"}
    nuevo_hash = make_password(texto_nuevo + _pimienta())  # lento a propósito: fuera de la transacción
    # waitLock(20000) de hoy: sin candado lanza (→ ERROR_INTERNO), igual que en Apps Script.
    # El orden de los dos bloques importa: la base clínica (la línea) se confirma antes que el PIN.
    with transaction.atomic(), bajo_candado("movil", 20):
        cred, _ = Credencial.objects.select_for_update().get_or_create(correo=correo)
        espera = _bloqueo_restante(cred, ahora)
        vigente = not cred.temporal or (cred.temporal_vence is not None and cred.temporal_vence > ahora)
        actual_errado = bool(cred.pin_hash) and not (vigente and _pin_correcto(cuerpo.get("pinActual"), cred.pin_hash))
        # Revisión G2: sin PIN, con MOVIL_PRIMER_PIN=temporal, el primero exige un temporal (no hay nada que adivinar:
        # no cuenta como fallo).
        sin_temporal = not cred.pin_hash and (exigir_temporal or _primer_pin() == "temporal")
        sin_verificar = not cred.pin_hash or not vigente   # no llegó a verificar ningún hash
        if not espera and not actual_errado and not sin_temporal:
            cred.pin_hash, cred.fallos, cred.bloqueado_hasta, cred.actualizado = nuevo_hash, 0, None, ahora
            cred.temporal, cred.temporal_vence = False, None
            cred.save()
            cerrar_sesiones(correo)
            pases.revocar(correo)   # diferencia deliberada: cambiar el PIN corta también el pase de 90 días
            anular_codigos(correo)
            auditoria.registrar(ahora, correo, "pin_definido", "", obligatoria=True)
    if parejo and sin_verificar:
        _gastar_hash_de_relleno(cuerpo.get("pinActual"))
    if espera:
        if parejo:
            _contar_fallo(origen, correo, ahora, exigir_temporal)
        auditoria.registrar(ahora, correo, "pin_bloqueado", "")
        return rechazo(_bloqueado(espera))
    if sin_temporal:
        if parejo:
            _contar_fallo(origen, correo, ahora, exigir_temporal)
        return {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    if actual_errado:
        _contar_fallo(origen, correo, ahora, exigir_temporal)
        if _sumar_fallo(correo, ahora):
            auditoria.registrar(ahora, correo, "pin_fallido", f"bloqueo {MINUTOS_BLOQUEO} min")
            return rechazo(_bloqueado(MINUTOS_BLOQUEO))
        return {"ok": False, "error": "PIN_ACTUAL_INCORRECTO"}
    return {"ok": True}


# ---------------------------------------------------------------------------
# Sesión exigida (MOVIL_EXIGIR_SESION o MOVIL_SIN_LLAVE)
# ---------------------------------------------------------------------------

def _autores_declarados(cuerpo: dict) -> set:
    """Los correos con que el pedido dice firmar: `correo`, `rut` (el campo legado que leen login, entradaHuella y
    errorCelular como `correo || rut`), `rutAutor`, los autores de cada registro y de paraRce."""
    autores = [cuerpo.get("correo"), cuerpo.get("rut"), cuerpo.get("rutAutor")]
    for tabla in ("episodios", "controles", "eventos", "apk", "paraRce"):
        filas = cuerpo.get(tabla)
        for f in filas if isinstance(filas, list) else []:
            if isinstance(f, dict):
                # El titular de un episodio es de quién es la cama, no quién lo sube (marcar_quien_sube pone a ese).
                autores += [f.get("rutAutor"), f.get("autor"), None if tabla == "episodios" else f.get("rutTitular")]
    # Uno en blanco (« », []) cuenta como «»: no es el de la sesión, y el lote se rechaza.
    return {dotacion.correo_normal(a) for a in autores if js.verdad(a)}


# Acciones que firman con el `correo` del cuerpo: con la sesión exigida, tiene que venir y ser el de la sesión.
ACCIONES_CON_CORREO = ("ubicarEquipos", "ingresoRce", "egresoRce", "altaEquipo", "fichaEquipo", "misCamas",
                       "guardarHistoria", "entradaHuella", "errorCelular")


def _reflejo_del_rce(f) -> bool:
    """La fecha de etiqueta de un filtro que la app copió sola del RCE (`src/celular/reflejoRce.ts`, FILTRO): sin autor, con
    su origen, su tipo y su id. Es lo único que se acepta sin firma, y queda anotado quién lo subió."""
    return (isinstance(f, dict) and f.get("origen") == "RCE" and f.get("tipo") in ("CAMBIO_HMEF", "CAMBIO_FILTRO")
            and js.texto(js.o(f.get("id"), "")).startswith("rce-f-")
            and not any(js.verdad(f.get(c)) for c in ("rutAutor", "rutTitular", "autor")))


def _falta_autor(cuerpo: dict) -> bool:
    """Revisión M1: con la sesión exigida, todo ítem de paraRce trae `autor`, todo registro trae algún autor
    (`rutAutor`, `rutTitular` o `autor`) y las acciones que firman traen `correo`. Dos excepciones, en que el servidor
    anota quién sube (`marcar_quien_sube`): los episodios y lo que la app refleja sola del RCE."""
    if cuerpo.get("accion") in ACCIONES_CON_CORREO and not js.verdad(cuerpo.get("correo")):
        return True
    for tabla in ("episodios", "controles", "eventos", "apk", "paraRce"):
        filas = cuerpo.get(tabla)
        for f in filas if isinstance(filas, list) else []:
            campos = ("autor",) if tabla == "paraRce" else ("rutAutor", "rutTitular", "autor")
            if isinstance(f, dict) and (tabla == "episodios" or (tabla == "eventos" and _reflejo_del_rce(f))):
                continue
            if not isinstance(f, dict) or not any(js.verdad(f.get(c)) for c in campos):
                return True
    return False


def revisar_sesion(cuerpo: dict, ahora: datetime) -> "dict | None":
    """Con la sesión exigida (`sesion_exigida`): None si la sesión vale, no falta ningún autor y todo autor declarado es
    el de la sesión; si no, SESION_INVALIDA. Sin el ajuste no revisa nada (la app de hoy no manda sesión)."""
    if not sesion_exigida():
        return None
    correo = sesion_vigente(cuerpo.get("sesion"), ahora)
    if correo is None or _falta_autor(cuerpo) or any(a != correo for a in _autores_declarados(cuerpo)):
        return acceso.error("SESION_INVALIDA")
    quitar_firmas(cuerpo)
    return marcar_quien_sube(cuerpo, correo)


def marcar_quien_sube(cuerpo: dict, correo: str) -> "dict | None":
    """Deja constancia de quién subió lo que no va firmado: `rutAutor` en cada episodio (el titular no se toca) y
    `subidoPor` en cada reflejo del RCE. Con ese `rutAutor` el control por perfil mira a quien sube y no al titular; un
    reflejo no lleva autor, así que su perfil se revisa aquí."""
    def filas(tabla):
        return [f for f in (cuerpo.get(tabla) if isinstance(cuerpo.get(tabla), list) else []) if isinstance(f, dict)]

    for f in filas("episodios"):
        f["rutAutor"] = correo
    reflejos = [f for f in filas("eventos") if _reflejo_del_rce(f)]
    for f in filas("eventos"):
        f.pop("subidoPor", None)   # lo pone el servidor
    for f in reflejos:
        f["subidoPor"] = correo
    if reflejos and dotacion.es_medico(correo):   # también Supervisión
        return acceso.error("SOLO_LECTURA")
    return None


def quitar_firmas(cuerpo: dict) -> None:
    """Con la sesión exigida, la firma no la pone el cliente: el servidor la saca del autor (enlace.con_firma)."""
    filas = cuerpo.get("paraRce")
    for f in filas if isinstance(filas, list) else []:
        if isinstance(f, dict):
            f.pop("firma", None)
