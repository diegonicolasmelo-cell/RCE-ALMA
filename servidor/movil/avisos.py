"""Avisos del celular que solo dejan una fila en MOVIL_AUDITORIA (9-dic-2026, Diego). Porta `mov_entradaHuella` y
`mov_errorCelular` de svc_movil.gs (RCE-KINE 891edfa, l. 421-437):

- entradaHuella: la huella o Face ID la verifica el teléfono y nunca sale de él; el servidor solo anota que esa persona
  entró así (acción `login_huella`, detalle vacío). No da sesión ni pase.
- errorCelular: un código corto del error («guardar_control: SIN_ESPACIO») con acción `error_celular`. Sin datos
  clínicos: se reemplaza toda corrida de 6 o más dígitos por «#» y se recorta a 200. Además (diferencia deliberada,
  tanda 3) todo RUT con puntos o guion se reemplaza por «#» antes.

Quien no está en MOVIL_USUARIOS no se anota (USUARIO_NO_ENCONTRADO). Nada de lo recibido va al log del servidor."""
import re
from datetime import datetime

from rce.logica import js
from tens.formato import cortar_utf16

from . import auditoria, dotacion

NO_ENCONTRADO = {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
MAX_DETALLE = 200
_DIGITOS_LARGOS = re.compile(r"[0-9]{6,}")  # /\d{6,}/g de JS: solo 0-9 (el \d de Python aceptaría otros dígitos)
# Diferencia deliberada (más estricta que Diego): un RUT con puntos o guion («12.345.678-9», «9.876.543-k») no tiene 6
# dígitos seguidos y pasaba entero. Es el patrón `_RUT` de movil/acciones.py, pero con bordes de DÍGITO en vez de \b,
# para que tampoco pase pegado a letras («…-9abc»). Va antes que la regla de los 6 dígitos («12345678-9» → «#»).
_RUT = re.compile(r"(?<![0-9])[0-9]{1,2}\.?[0-9]{3}\.?[0-9]{3}-?[0-9kK](?![0-9])")


def _correo(cuerpo: dict) -> "str | None":
    """mov_filaUsuario(cuerpo.correo || cuerpo.rut): el correo normalizado si está en la dotación, o None."""
    return dotacion.fila_usuario(js.o(cuerpo.get("correo"), cuerpo.get("rut")))


def limpiar_detalle(detalle) -> str:
    """String(detalle || "").replace(/\\d{6,}/g, "#").slice(0, 200), con el recorte de JS en unidades UTF-16; antes,
    todo RUT (con o sin puntos y guion) → «#» (diferencia deliberada)."""
    texto = _RUT.sub("#", js.texto(js.o(detalle, "")))
    return cortar_utf16(_DIGITOS_LARGOS.sub("#", texto), MAX_DETALLE)


def entrada_huella(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _correo(cuerpo)
    if correo is None:
        return dict(NO_ENCONTRADO)
    auditoria.registrar(ahora, correo, "login_huella", "")
    return {"ok": True}


def error_celular(cuerpo: dict, ahora: datetime, origen: str = "") -> dict:
    correo = _correo(cuerpo)
    if correo is None:
        return dict(NO_ENCONTRADO)
    auditoria.registrar(ahora, correo, "error_celular", limpiar_detalle(cuerpo.get("detalle")),
                        obligatoria=True)   # la línea es todo lo que guarda: sin ella no hay ok
    return {"ok": True}
