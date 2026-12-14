"""Código de un solo uso por correo para crear la clave o recuperarla (MOVIL_CODIGO_CORREO, apagado por defecto; además
exige MOVIL_SIN_LLAVE). Es otra forma de probar que eres tú, junto al PIN temporal de coordinación.

- `pedirCodigo` no mira la dotación: cuenta los topes, deja un pedido y responde igual exista o no el correo.
- `despachar` (cron `kaptus_minuto`) mira la dotación, crea el código, guarda su hash, confirma y recién envía.
- `definirConCodigo` descuenta el intento antes de verificar, hace siempre el mismo trabajo y, si el código vale, guarda
  la clave y cierra todo lo abierto. Todo rechazo del código es CODIGO_INCORRECTO.
El código nunca queda en claro: ni en la base, ni en el log, ni en la auditoría. Al log, solo conteos y tipos de error
(la excepción de smtplib trae la dirección)."""
import logging
import re
import secrets
import smtplib
import time
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import OperationalError, transaction
from django.db.models import F, Q

from rce.enrutador import ALIAS
from rce import esquema
from rce.logica import js, repo, repuesto
from rce.logica.candado import Ocupado, bajo_candado
from tens.formato import iso, largo_utf16, leer_iso
from tens.models import Intento
from tens.servicio import acceso, limite

from . import auditoria, correo as correos, dotacion, ingreso, llaves, pases
from .models import CodigoCorreo, Credencial

registro_log = logging.getLogger("movil")

MINUTOS_VIGENCIA = 30
MAX_INTENTOS = 5
MAX_ENVIOS = 3
MINUTOS_REINTENTO = 10
MINUTOS_AUDITORIA = 15   # los códigos errados se auditan juntos
MINUTOS_TOMADO = 3       # una fila tomada hace más que esto es de un cron que murió a medias
MAX_POR_TANDA = 20
SEGUNDOS_TANDA = 40
HORAS_PURGA = 24

_FORMA = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")
_RELLENO: str = make_password(secrets.token_hex(32))   # al cargar el módulo, como en ingreso
_monotono = time.monotonic
_ERRORES = "mk:c:#"      # + sha256 del correo: un código errado que falta auditar


def activo() -> bool:
    return bool(getattr(settings, "MOVIL_CODIGO_CORREO", False)) and llaves.modo_sin_llave()


def correo_valido(x) -> str:
    """El correo normalizado, o "" si no tiene forma de correo. Solo ASCII: en MariaDB «josé@» calzaría con «jose@»."""
    c = dotacion.correo_normal(x) if isinstance(x, str) else ""
    return c if len(c) <= 254 and _FORMA.fullmatch(c) else ""


def _con_pimienta(codigo: str) -> str:
    return "codigo:" + codigo + (getattr(settings, "MOVIL_PIMIENTA", "") or "")


def _codigo_correcto(codigo, codificado: str) -> bool:
    """Siempre verifica un hash (el de relleno si no hay código vivo): el tiempo no dice nada."""
    limpio = re.sub(r"\s", "", codigo) if isinstance(codigo, str) and len(codigo) <= 40 else ""
    valido = re.fullmatch(r"[0-9]{8}", limpio) is not None
    calza = check_password(_con_pimienta(limpio if valido else ""), codificado or _RELLENO)
    return calza and valido and bool(codificado)


# ---------------------------------------------------------------------------
# Acciones de la puerta
# ---------------------------------------------------------------------------

def pedir_codigo(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = correo_valido(cuerpo.get("correo"))
    if not correo:
        return acceso.error("CORREO_INVALIDO")
    ahora = acceso.a_ms(ahora)
    por_origen, por_correo = limite.clave("mc:o:", origen), "mc:c:#" + acceso.sha256(correo)

    def dentro():
        if limite.excedido(por_origen, ahora, *settings.MOVIL_CODIGO_LIMITE_ORIGEN):
            return acceso.error("OCUPADO_REINTENTAR")
        limite.anotar(por_origen, ahora)
        # Pasado el tope del correo la respuesta es la misma, y no se encola.
        if not any(limite.excedido(por_correo, ahora, *tope) for tope in settings.MOVIL_CODIGO_LIMITES_CORREO):
            limite.anotar(por_correo, ahora)
            CodigoCorreo.objects.create(correo=correo, pedido_en=ahora)
        return {"ok": True}

    return acceso.bajo_candado(dentro)


def definir_con_codigo(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    nueva = cuerpo.get("pinNuevo")
    texto = ingreso._texto_pin(nueva)
    if texto is None or not js.verdad(nueva) or largo_utf16(texto) < ingreso.largo_minimo():
        return acceso.error("PIN_DEMASIADO_CORTO")
    try:
        return _definir(correo_valido(cuerpo.get("correo")), cuerpo.get("codigo"), texto, ahora, origen)
    except (Ocupado, auditoria.indivisible.BitacoraFallo):
        return acceso.error("OCUPADO_REINTENTAR")
    except OperationalError as e:
        if acceso.base_ocupada(e):
            return acceso.error("OCUPADO_REINTENTAR")
        raise


def _definir(correo: str, codigo, texto: str, ahora: datetime, origen: str) -> dict:
    # Cupo propio (no el de `login`): errar el código no deja a nadie fuera de su clave.
    por_origen = limite.clave("mk:o:", origen)
    if limite.excedido(por_origen, acceso.a_ms(ahora), *settings.MOVIL_LIMITE_FALLOS_ORIGEN):
        return acceso.error("OCUPADO_REINTENTAR")
    en_dotacion = dotacion.fila_usuario(correo) is not None
    nuevo_hash = make_password(texto + ingreso._pimienta())   # lento a propósito: fuera de la transacción, y siempre
    fila = (CodigoCorreo.objects.filter(correo=correo, estado__in=(CodigoCorreo.TOMADO, CodigoCorreo.ENVIADO))
            .order_by("-id").first())
    # El intento se descuenta ANTES de verificar: muchos a la vez no prueban más de cinco.
    vivo = CodigoCorreo.objects.filter(
        pk=fila.pk if fila else 0, estado__in=(CodigoCorreo.TOMADO, CodigoCorreo.ENVIADO),
        codigo_hash=fila.codigo_hash if fila else "-", vence__gt=ahora, fallos__lt=MAX_INTENTOS,
    ).exclude(codigo_hash="").update(fallos=F("fallos") + 1)
    correcto = _codigo_correcto(codigo, fila.codigo_hash if fila and vivo else "")
    if not (correcto and en_dotacion and _consumir(fila, correo, nuevo_hash, ahora)):
        # La petición anota lo mismo sea o no de la unidad; lo separa y lo audita el cron (`_auditar_errores`).
        limite.anotar(por_origen, acceso.a_ms(ahora))
        limite.anotar(_ERRORES + acceso.sha256(correo), acceso.a_ms(ahora))
        return acceso.error("CODIGO_INCORRECTO")
    return {"ok": True}


def _consumir(fila: CodigoCorreo, correo: str, nuevo_hash: str, ahora: datetime) -> bool:
    """Gasta el código y guarda la clave, todo o nada. False si otro lo gastó o lo anuló primero. La línea, que vive en la
    base clínica, se confirma antes que la clave: sin ella no hay clave nueva ni código gastado (como `definir_pin`)."""
    with transaction.atomic(), bajo_candado("movil", 20):
        cred, _ = Credencial.objects.select_for_update().get_or_create(correo=correo)
        gastado = CodigoCorreo.objects.filter(
            pk=fila.pk, estado__in=(CodigoCorreo.TOMADO, CodigoCorreo.ENVIADO), codigo_hash=fila.codigo_hash,
            vence__gt=ahora).update(estado=CodigoCorreo.USADO, usado_en=ahora, codigo_hash="")
        if gastado:
            cred.pin_hash, cred.fallos, cred.bloqueado_hasta, cred.actualizado = nuevo_hash, 0, None, ahora
            cred.temporal, cred.temporal_vence = False, None
            cred.save()
            ingreso.cerrar_sesiones(correo)
            pases.revocar(correo)
            ingreso.anular_codigos(correo)
            Intento.objects.filter(clave=ingreso._clave_correo(correo)).delete()   # si no, la clave nueva no entraría
            auditoria.registrar(ahora, correo, "pin_definido", "codigo", obligatoria=True)
    return bool(gastado)


# ---------------------------------------------------------------------------
# La tanda del minuto
# ---------------------------------------------------------------------------

def despachar(ahora: datetime) -> "dict | None":
    """Envía lo pendiente. None si está apagado (solo audita lo que quedó pendiente). Dos a la vez no mandan lo mismo: cada fila se toma
    con un UPDATE condicional. Devuelve {enviados, fallidos, errores}: conteos y tipos de error, nada más."""
    if ALIAS not in settings.DATABASES:
        return None
    try:
        _auditar_errores(ahora)   # también apagado: se apaga justo ante un ataque
    except Exception as e:  # noqa: BLE001 — quien espera su código no depende de la bitácora; se reintenta al otro minuto
        registro_log.error("CODIGO_AUDITORIA: no se pudieron anotar los códigos errados (%s)", type(e).__name__)
    if not activo():
        return None
    purgar(ahora)
    r = {"enviados": 0, "fallidos": 0, "errores": set()}
    filas = list(CodigoCorreo.objects.filter(_tomable(ahora)).order_by("id")[:1000])
    if not filas:
        return r
    inicio = _monotono()
    de_la_unidad = dotacion.correos()
    CodigoCorreo.objects.filter(pk__in=[f.pk for f in filas if f.correo not in de_la_unidad]).delete()
    filas = [f for f in filas if f.correo in de_la_unidad]
    conexion, intentos = None, 0
    try:
        for fila in filas:
            if fila.envios >= MAX_ENVIOS or fila.pedido_en <= ahora - timedelta(minutes=MINUTOS_REINTENTO):
                _fallo(fila, fila.estado, "no salió a tiempo", ahora, r, final=True)
                continue
            if intentos >= MAX_POR_TANDA or _monotono() - inicio >= SEGUNDOS_TANDA:
                break
            if conexion is not None and not conexion.viva():
                break   # el servidor despidió (421) o se cortó: el otro minuto, sin gastarle un intento a esta persona
            codigo = f"{secrets.randbelow(10 ** 8):08d}"
            if not _tomar(fila, make_password(_con_pimienta(codigo)), ahora, r):
                continue
            intentos += 1
            try:
                if conexion is None:
                    conexion = correos.Conexion()
                conexion.enviar(fila.correo, codigo)
            except Exception as e:  # noqa: BLE001 — cualquiera: se anota solo su tipo y se reintenta
                _fallo(fila, CodigoCorreo.TOMADO, type(e).__name__, ahora, r, final=fila.envios >= MAX_ENVIOS)
                if isinstance(e, (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError)):
                    continue   # rechazó ese correo; la conexión sigue buena
                break
            # Condicional: si ya lo usó, queda usado.
            CodigoCorreo.objects.filter(pk=fila.pk, estado=CodigoCorreo.TOMADO, envios=fila.envios).update(
                estado=CodigoCorreo.ENVIADO)
            r["enviados"] += 1
            auditoria.registrar(ahora, fila.correo, "codigo_enviado", "")
    finally:
        if conexion is not None:
            conexion.cerrar()
    return r


def _tomable(ahora: datetime) -> Q:
    return Q(estado=CodigoCorreo.PENDIENTE) | Q(estado=CodigoCorreo.TOMADO,
                                                tomado_en__lt=ahora - timedelta(minutes=MINUTOS_TOMADO))


def _tomar(fila: CodigoCorreo, codificado: str, ahora: datetime, r: dict) -> bool:
    """La fila queda de esta tanda, con su código nuevo ya guardado y los demás códigos de la persona anulados. Al
    volver, la transacción está confirmada."""
    total = "mc:t"
    with acceso.candado():
        if CodigoCorreo.objects.filter(correo=fila.correo, pk__gt=fila.pk).exclude(
                estado=CodigoCorreo.FALLIDO).exists():   # vale solo el último
            CodigoCorreo.objects.filter(_tomable(ahora), pk=fila.pk).update(estado=CodigoCorreo.ANULADO, codigo_hash="")
            return False
        # El total cuenta pedidos, no reintentos: una casilla con problemas no agota el día de los demás.
        lleno = fila.envios == 0 and limite.excedido(total, ahora, *settings.MOVIL_CODIGO_LIMITE_TOTAL)
        if not lleno:
            tomada = CodigoCorreo.objects.filter(_tomable(ahora), pk=fila.pk, envios=fila.envios).update(
                estado=CodigoCorreo.TOMADO, tomado_en=ahora, envios=fila.envios + 1, codigo_hash=codificado, fallos=0,
                vence=ahora + timedelta(minutes=MINUTOS_VIGENCIA))
            if not tomada:
                return False
            if fila.envios == 0:
                limite.anotar(total, ahora)
            fila.envios += 1
            ingreso.anular_codigos(fila.correo, salvo=fila.pk)
            return True
    _fallo(fila, fila.estado, "tope diario", ahora, r, final=True)
    return False


def _fallo(fila: CodigoCorreo, desde: str, motivo: str, ahora: datetime, r: dict, final: bool) -> None:
    """No salió: vuelve a la cola o, si era el último intento, queda FALLIDO y auditado. Su código deja de valer."""
    r["errores"].add(motivo)
    cambiada = CodigoCorreo.objects.filter(pk=fila.pk, estado=desde, envios=fila.envios).update(
        estado=CodigoCorreo.FALLIDO if final else CodigoCorreo.PENDIENTE, codigo_hash="")
    if cambiada and final:
        r["fallidos"] += 1
        auditoria.registrar(ahora, fila.correo, "codigo_no_enviado", motivo)


def _auditar_errores(ahora: datetime) -> None:
    """Cada tramo de 15 minutos ya cerrado deja una fila por persona con cuántos fueron, y UNA por todos los correos
    ajenos (sin la dirección): quien prueba correos al azar no llena la auditoría.

    Se borra solo lo que ya está escrito. Un tramo cerrado no cambia, así que si el cron muere entre escribir y borrar, la
    vez siguiente arma las mismas filas, las encuentra y no las repite."""
    # El minuto de más es por una petición que leyó la hora antes del corte y anotó después.
    corte = _tramo(ahora - timedelta(minutes=1))
    # Por rango y no con LIKE: en MariaDB así usa el índice de una tabla que junta cientos de miles de filas al día.
    pendientes = Intento.objects.filter(clave__gte=_ERRORES, clave__lt=_ERRORES + "g", en__lt=corte)
    if not pendientes.exists():
        return
    de_la_unidad = {acceso.sha256(c): c for c in dotacion.correos()}
    with acceso.candado():   # dos cron a la vez no los cuentan dos veces
        grupos = {}
        for pk, clave, en in pendientes.values_list("pk", "clave", "en"):
            grupos.setdefault((_tramo(en), de_la_unidad.get(clave[len(_ERRORES):], "")), []).append((en, pk))
        esperadas = {}
        for (_, correo), intentos in grupos.items():
            detalle = f"{len(intentos)} intentos" + ("" if correo else ", correos ajenos a la unidad")
            esperadas[(iso(max(en for en, _ in intentos)), correo, detalle)] = [pk for _, pk in intentos]
        desde = min(tramo for tramo, _ in grupos) if grupos else corte
        escritas = _errores_auditados(desde)
        for cuando, correo, detalle in esperadas.keys() - escritas:
            auditoria.registrar(leer_iso(cuando), correo, "codigo_fallido", detalle)
        escritas = _errores_auditados(desde)   # `registrar` se traga sus errores: lo que no quedó, se reintenta al otro minuto
        Intento.objects.filter(pk__in=[pk for fila, pks in esperadas.items() if fila in escritas for pk in pks]).delete()


def _tramo(t: datetime) -> datetime:
    return t.replace(minute=t.minute - t.minute % MINUTOS_AUDITORIA, second=0, microsecond=0)


def _errores_auditados(desde: datetime) -> set:
    hoja = esquema.hoja("MOVIL_AUDITORIA")
    filtro = Q(**{hoja.columna("accion").atributo: "codigo_fallido",
                  hoja.columna("registradoEn").atributo + "__gte": desde})
    filas = [f for _, f in repo.leer_columnas("MOVIL_AUDITORIA", ("registradoEn", "usuario", "detalle"), filtro=filtro)]
    filas += [f for f in repuesto.lineas("MOVIL_AUDITORIA") if f["accion"] == "codigo_fallido"]
    return {(f["registradoEn"], f["usuario"], f["detalle"]) for f in filas}


def purgar(ahora: datetime) -> None:
    CodigoCorreo.objects.filter(pedido_en__lt=ahora - timedelta(hours=HORAS_PURGA)).delete()


def fallidos(ahora: datetime) -> int:
    """Cuántos códigos no salieron en las últimas 24 h (para el aviso de la noche)."""
    return CodigoCorreo.objects.filter(estado=CodigoCorreo.FALLIDO,
                                       pedido_en__gte=ahora - timedelta(hours=HORAS_PURGA)).count()
