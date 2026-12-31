"""Familia 2b: Coordinación (v2/api.gs, bloque «MODO COORDINACIÓN»; commit de Diego 499358a).

Como en Diego, ninguna pasa por `_auditar`: se auditan solas, con la firma de quien entró al modo, y la sesión de
coordinación (`datos.token`) se exige DENTRO de cada acción, después de `autorizar`. La lógica vive en
`rce/logica/coordinacion.py`; todas reciben el correo de la sesión de persona (`ctx["email"]`, el kine
que actuó): la sesión de coordinación vale solo para quien la abrió, y va a USUARIO_EMAIL (revisión de seguridad del PR #46). Las que entregan nombre o RUT (FICHA, CORREGIR, SUPERVISIONES, MOVIL_DUPLICADOS) y COORD_ANULADOS (los gases traen
el archivo del laboratorio) van con `identidad`: dejan su fila en el registro de accesos.

COORD_SOLICITAR y COORD_SOLICITUD (Manuel, 17-dic-2026; `rce/logica/coordinacion_telefono.py`): entrar confirmando en
el teléfono, otra puerta junto a COORD_ENTRAR.

Modo edición (7.22, `rce/logica/coordinacion_edicion.py`) y unir estadías del celular (7.17,
`rce/logica/coordinacion_movil.py`): acciones nuevas de 0b22283. El motivo libre de anular o restaurar se revisa aquí
(`topes.texto_libre_seguro`, revisión del PR #76): sin `< > " ' ` \\` ni caracteres de control, VALIDACION sin escribir.
Diego lo guarda tal cual y confía en que su pantalla lo escape al pintarlo."""
from rce.logica import coordinacion as coord
from rce.logica import coordinacion_edicion as edicion
from rce.logica import coordinacion_movil as movil_unir
from rce.logica import coordinacion_telefono as telefono
from rce.logica import js

from .. import topes
from ..registro import accion

_MOTIVO = ("motivo",)


def _con_pid(r: dict, entregados: list) -> dict:
    """Una ficha (o su corrección) trae nombre y RUT: deja el episodio en el registro de accesos."""
    if isinstance(r, dict) and r.get("ok") and isinstance(r.get("data"), dict) and "patientId" in r["data"]:
        d = r["data"]
        entregados.append(js.texto(d["patientId"]) or f"sin-pid:cama:{js.texto(js.o(d.get('idCama'), '?'))}")
    return r


@accion("COORD_ESTADO")
def coord_estado(datos, ctx, ahora):
    return coord.estado(datos, ahora, ctx["email"])


@accion("COORD_ENTRAR")
def coord_entrar(datos, ctx, ahora):
    return coord.entrar(datos, ahora, ctx["email"])


@accion("COORD_SOLICITAR")
def coord_solicitar(datos, ctx, ahora):
    """Entrar confirmando en el teléfono (Manuel, 17-dic-2026): sin usuario ni clave, la cuenta es la de la persona."""
    return telefono.solicitar(datos, ahora, ctx["email"])


@accion("COORD_SOLICITUD")
def coord_solicitud(datos, ctx, ahora):
    return telefono.consultar(datos, ahora, ctx["email"])


@accion("COORD_SALIR")
def coord_salir(datos, ctx, ahora):
    return coord.cerrar(datos, ahora, ctx["email"])


@accion("COORD_PEDIR_CODIGO")
def coord_pedir_codigo(datos, ctx, ahora):
    return coord.pedir_codigo(datos, ahora)


@accion("COORD_RECUPERAR")
def coord_recuperar(datos, ctx, ahora):
    return coord.recuperar(datos, ahora)


@accion("COORD_CAMBIAR_CLAVE")
def coord_cambiar_clave(datos, ctx, ahora):
    return coord.cambiar_clave(datos, ahora, ctx["email"])


@accion("COORD_RESTABLECER")
def coord_restablecer(datos, ctx, ahora):
    return coord.restablecer(datos, ahora, ctx["email"])


@accion("COORD_FICHA", identidad=True)
def coord_ficha(datos, ctx, ahora, entregados):
    return _con_pid(coord.ficha(datos, ahora, ctx["email"]), entregados)


@accion("COORD_CORREGIR", identidad=True)
def coord_corregir(datos, ctx, ahora, entregados):
    return _con_pid(coord.corregir(datos, ahora, ctx["email"]), entregados)


@accion("COORD_SUPERVISIONES", identidad=True)
def coord_supervisiones(datos, ctx, ahora, entregados):
    return coord.supervisiones(datos, ahora, entregados)


@accion("COORD_CORREGIR_EVENTO")
def coord_corregir_evento(datos, ctx, ahora):
    return coord.corregir_evento(datos, ahora, ctx["email"])


@accion("COORD_PIN_RESTABLECER")
def coord_pin_restablecer(datos, ctx, ahora):
    return coord.pin_restablecer(datos, ahora, ctx["email"])


@accion("COORD_ANULAR_CONTROL")
def coord_anular_control(datos, ctx, ahora):
    return topes.texto_libre_seguro(datos, _MOTIVO) or edicion.anular_control(datos, ahora, ctx["email"])


@accion("COORD_RESTAURAR_EVENTO")
def coord_restaurar_evento(datos, ctx, ahora):
    return topes.texto_libre_seguro(datos, _MOTIVO) or edicion.restaurar_evento(datos, ahora, ctx["email"])


@accion("COORD_ANULAR_GSA")
def coord_anular_gsa(datos, ctx, ahora):
    return topes.texto_libre_seguro(datos, _MOTIVO) or edicion.anular_gsa(datos, ahora, ctx["email"])


@accion("COORD_CORREGIR_VALOR")
def coord_corregir_valor(datos, ctx, ahora):
    return edicion.corregir_valor(datos, ahora, ctx["email"])


@accion("COORD_ANULADOS", identidad=True)
def coord_anulados(datos, ctx, ahora, entregados):
    return edicion.anulados(datos, ahora, entregados, ctx["email"])


@accion("COORD_MOVIL_DUPLICADOS", identidad=True)
def coord_movil_duplicados(datos, ctx, ahora, entregados):
    return movil_unir.duplicados(datos, ahora, entregados, ctx["email"])


@accion("COORD_MOVIL_UNIR")
def coord_movil_unir(datos, ctx, ahora):
    return movil_unir.unir(datos, ahora, ctx["email"])
