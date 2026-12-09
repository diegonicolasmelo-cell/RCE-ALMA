"""Límite de intentos por tiempo y por origen (etapa 2, Tarea 3; diferencia deliberada 6). Logica.gs no lo tiene.

Tres contadores, cada uno con su (máximo, ventana) en settings:
- `p:o:<origen>`: toda petición que llega con origen (KAPTUS_LIMITE_PETICIONES_ORIGEN).
- `f:o:<origen>` y `f:c:#<sha256 del correo>`: respuestas PIN, CODIGO y SIN_ACTIVAR de entrar/activar
  (KAPTUS_LIMITE_FALLOS_ORIGEN y KAPTUS_LIMITE_FALLOS_CORREO).
Pasado un límite la petición responde OCUPADO_REINTENTAR (la app ya lo muestra) antes de revisar la llave de una
acción, el PIN o el código, y se audita «limite» sin PIN, código, llave ni correo desconocido. Un corte no suma al
contador de fallos de la persona.

Las filas viven en la base (tabla Intento) para valer entre procesos de Passenger, y se escriben bajo el candado
global (acceso.bajo_candado). Se olvidan a las 24 h (limpiar). Sin origen (`procesar(cuerpo, ahora)`, la paridad y
las pruebas de la etapa 1) no se cuenta nada."""
from datetime import datetime, timedelta

from django.conf import settings

from tens.formato import cabe_en_la_base
from tens.models import Intento
from tens.servicio import acceso, config

HORAS_LIMPIEZA = 24
LARGO_VALOR = 150  # más largo (o con NUL / sustituto suelto) → se guarda su sha256
ACCIONES_CON_FALLO = ("entrar", "activar")
FALLOS = ("PIN", "CODIGO", "SIN_ACTIVAR")
VENTANA_AUDITORIA = timedelta(minutes=1)  # un mismo corte se audita a lo más una vez por minuto


def clave(prefijo: str, valor: str) -> str:
    """prefijo + valor; si el valor no cabe (largo o no codificable) prefijo + "#" + sha256(valor)."""
    if len(valor) <= LARGO_VALOR and cabe_en_la_base(valor):
        return prefijo + valor
    return prefijo + "#" + acceso.sha256(valor)


def excedido(clave: str, ahora: datetime, maximo: int, ventana: timedelta) -> bool:
    """¿Ya hay `maximo` intentos con esta clave en [ahora − ventana, ahora]?"""
    return Intento.objects.filter(clave=clave, en__gte=ahora - ventana, en__lte=ahora).count() >= maximo


def anotar(clave: str, ahora: datetime) -> None:
    Intento.objects.create(clave=clave, en=ahora)


def limpiar(ahora: datetime) -> int:
    """Borra los intentos de más de 24 h; devuelve cuántos."""
    borrados, _ = Intento.objects.filter(en__lt=ahora - timedelta(hours=HORAS_LIMPIEZA)).delete()
    return borrados


def clave_correo(correo: str) -> str:
    """`f:c:#<sha256 del correo normalizado>`: el correo nunca se guarda en claro en Intento (minimización de datos;
    el límite solo compara igualdad)."""
    return "f:c:#" + acceso.sha256(correo)


def _correo(cuerpo: object) -> str:
    return acceso.normalizar_correo(cuerpo.get("correo")) if isinstance(cuerpo, dict) else ""


def _auditar_corte(ahora: datetime, motivo: str, origen: str, correo: str) -> None:
    """quien = el correo solo si es de una persona de la dotación (como fallo/bloqueo); nunca PIN ni código.
    Un mismo corte (motivo + origen) se audita a lo más una vez por minuto; se deduplica con una fila
    `a:<motivo>|<origen>` en Intento (indexada), no recorriendo Auditoria."""
    marca = clave("a:", f"{motivo}|{origen}")
    if excedido(marca, ahora, 1, VENTANA_AUDITORIA):
        return
    anotar(marca, ahora)
    persona = acceso.buscar_persona(correo) if correo else None
    quien = persona.correo if persona is not None else ""
    config.auditar(ahora, quien, "limite", f"{motivo}; origen {clave('', origen)[:80]}")


def revisar(cuerpo: object, ahora: datetime, origen: str, llave_ok: bool) -> "dict | None":
    """Antes de despachar: cuenta la petición y dice si hay que cortarla (OCUPADO_REINTENTAR) o seguir (None)."""
    ahora = acceso.a_ms(ahora)
    accion = cuerpo.get("accion") if isinstance(cuerpo, dict) else None
    revisa_fallos = llave_ok and accion in ACCIONES_CON_FALLO
    correo = _correo(cuerpo) if revisa_fallos else ""

    def dentro():
        limpiar(ahora)
        peticiones = clave("p:o:", origen)
        maximo, ventana = settings.KAPTUS_LIMITE_PETICIONES_ORIGEN
        cortar = excedido(peticiones, ahora, maximo, ventana)
        anotar(peticiones, ahora)  # toda petición cuenta, también la cortada
        motivo = "peticiones por origen" if cortar else None
        if motivo is None and revisa_fallos:
            maximo, ventana = settings.KAPTUS_LIMITE_FALLOS_ORIGEN
            if excedido(clave("f:o:", origen), ahora, maximo, ventana):
                motivo = "fallos por origen"
            else:
                maximo, ventana = settings.KAPTUS_LIMITE_FALLOS_CORREO
                if correo and excedido(clave_correo(correo), ahora, maximo, ventana):
                    motivo = "fallos por correo"
        if motivo is None:
            return None
        _auditar_corte(ahora, motivo, origen, correo)
        return acceso.error("OCUPADO_REINTENTAR")

    return acceso.bajo_candado(dentro)


def contar_fallo(respuesta: dict, cuerpo: dict, ahora: datetime, origen: str) -> None:
    """Después de entrar/activar: si respondió PIN, CODIGO o SIN_ACTIVAR, suma a `f:o:<origen>` y `f:c:<correo>`.
    Si la base está ocupada el fallo no se cuenta (la respuesta ya está decidida)."""
    if not (isinstance(respuesta, dict) and respuesta.get("ok") is False and respuesta.get("error") in FALLOS):
        return
    ahora = acceso.a_ms(ahora)
    correo = _correo(cuerpo)

    def dentro():
        anotar(clave("f:o:", origen), ahora)
        if correo:
            anotar(clave_correo(correo), ahora)

    acceso.bajo_candado(dentro)
