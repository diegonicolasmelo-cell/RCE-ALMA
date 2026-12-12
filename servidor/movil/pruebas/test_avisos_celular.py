"""entradaHuella y errorCelular: dos avisos del celular que solo dejan una fila en MOVIL_AUDITORIA, como
`mov_entradaHuella` y `mov_errorCelular` de `svc_movil.gs` (RCE-KINE 891edfa, 9-dic-2026, l. 421-437):

- entradaHuella(correo || rut): si el correo está en MOVIL_USUARIOS anota (correo normalizado, "login_huella", "")
  y responde {ok:true}; si no, USUARIO_NO_ENCONTRADO sin anotar nada. No da sesión ni pase.
- errorCelular(correo || rut, detalle): igual, con acción "error_celular" y detalle
  `String(detalle || "").replace(/\\d{6,}/g, "#").slice(0, 200)`.

Nada de lo recibido va al log del servidor. Todo inventado."""
import logging

import pytest

from movil.models import Sesion
from movil.pruebas.conftest import AHORA, KINE, KINE2, MEDICO, auditoria, con_bases

NADIE = "nadie@inventado.test"


def _huella(pedir, **kw):
    return pedir({"accion": "entradaHuella", **kw})


def _error(pedir, **kw):
    return pedir({"accion": "errorCelular", **kw})


# --- entradaHuella ------------------------------------------------------------------------------------------------

@con_bases
def test_huella_anota_la_entrada(pedir, dotacion):
    assert _huella(pedir, correo=" KINE.UNO@inventado.test ") == {"ok": True}
    assert _huella(pedir, rut=KINE2) == {"ok": True}                    # campo legado `rut`
    assert _huella(pedir, correo="", rut=MEDICO) == {"ok": True}         # `correo || rut`
    assert auditoria() == [(KINE, "login_huella", ""), (KINE2, "login_huella", ""), (MEDICO, "login_huella", "")]
    assert not Sesion.objects.exists()                                    # no abre sesión
    # mov_filaUsuario busca en toda la hoja (también una fila sin «@», que la dotación de la app no muestra), igual
    # que login: si esa fila existe en MOVIL_USUARIOS, se anota.
    assert _huella(pedir, correo="SIN-ARROBA") == {"ok": True}
    assert auditoria()[-1] == ("sin-arroba", "login_huella", "")


@con_bases
@pytest.mark.parametrize("cuerpo", [{}, {"correo": NADIE}, {"correo": ""}, {"correo": None}, {"correo": 12345},
                                    {"correo": ["x"]}, {"correo": {"a": 1}}, {"correo": "a" * 100_000}])
def test_huella_de_quien_no_esta_no_se_anota(pedir, dotacion, cuerpo):
    assert _huella(pedir, **cuerpo) == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert auditoria() == []


@con_bases
def test_huella_lo_que_sobra_del_pedido_no_se_guarda(pedir, dotacion):
    assert _huella(pedir, correo=KINE, detalle="no debería quedar", rol="ADMIN", pin="1234") == {"ok": True}
    assert auditoria() == [(KINE, "login_huella", "")]


# --- errorCelular -------------------------------------------------------------------------------------------------

@con_bases
def test_error_anota_el_codigo(pedir, dotacion):
    assert _error(pedir, correo=KINE, detalle="guardar_control: SIN_ESPACIO") == {"ok": True}
    assert _error(pedir, rut=KINE2, detalle="guardar_control: TIEMPO") == {"ok": True}
    assert auditoria() == [(KINE, "error_celular", "guardar_control: SIN_ESPACIO"),
                           (KINE2, "error_celular", "guardar_control: TIEMPO")]


@con_bases
@pytest.mark.parametrize("detalle, guardado", [
    (None, ""), ("", ""), (0, ""), (False, ""),                                   # `detalle || ""`
    (123, "123"), (1234567, "#"), (True, "true"), (["a", 1], "a,1"), ({"x": 1}, "[object Object]"),  # String(...)
    ("rut 12345678 y ficha 123456 y 12345", "rut # y ficha # y 12345"),          # 6 o más dígitos seguidos → «#»
    ("tel +56912345678", "tel +#"),
    ("١٢٣٤٥٦٧", "١٢٣٤٥٦٧"),                                                      # \d de JS es solo 0-9
    ("x" * 250, "x" * 200),                                                        # se recorta a 200
    ("1" * 300, "#"),                                                              # primero «#», después el recorte
    ("x" * 199 + "😀", "x" * 199),                                                 # sin dejar medio carácter
])
def test_error_limpia_y_recorta_el_detalle(pedir, dotacion, detalle, guardado):
    assert _error(pedir, correo=KINE, detalle=detalle) == {"ok": True}
    assert auditoria() == [(KINE, "error_celular", guardado)]


@con_bases
@pytest.mark.parametrize("detalle, guardado", [
    # Diferencia deliberada (más estricta que Diego, que deja pasar el RUT con puntos o guion): todo RUT → «#».
    ("guardar falló con 12.345.678-9 en la cama 3", "guardar falló con # en la cama 3"),
    ("rut 9.876.543-k", "rut #"),
    ("RUT 19.333.444-K.", "RUT #."),
    ("id 12345678-9", "id #"),                 # sin el RUT primero quedaría «#-9»
    ("pegado:12.345.678-9abc", "pegado:#abc"),   # sin \b: tampoco se escapa pegado a letras
    ("1.234.567-8", "#"),
    ("12.345.6789", "#"),                      # 1+3+4 dígitos con puntos: el dígito final cuenta como verificador
    # lo que no es RUT queda igual
    ("versión 7.31 a las 10:30", "versión 7.31 a las 10:30"),
    ("lote 123.456", "lote 123.456"),
    ("cama 12-3", "cama 12-3"),
])
def test_error_enmascara_rut_con_puntos_o_guion(pedir, dotacion, detalle, guardado):
    assert _error(pedir, correo=KINE, detalle=detalle) == {"ok": True}
    assert auditoria() == [(KINE, "error_celular", guardado)]


@con_bases
def test_error_sin_detalle(pedir, dotacion):
    assert _error(pedir, correo=KINE) == {"ok": True}
    assert auditoria() == [(KINE, "error_celular", "")]


@con_bases
def test_error_enorme_no_pasa_de_200(pedir, dotacion):
    assert _error(pedir, correo=KINE, detalle="a b " * 500_000) == {"ok": True}
    assert len(auditoria()[0][2]) == 200


@con_bases
@pytest.mark.parametrize("cuerpo", [{"detalle": "x"}, {"correo": NADIE, "detalle": "x"}, {"correo": 7, "detalle": "x"}])
def test_error_de_quien_no_esta_no_se_anota(pedir, dotacion, cuerpo):
    assert _error(pedir, **cuerpo) == {"ok": False, "error": "USUARIO_NO_ENCONTRADO"}
    assert auditoria() == []


@con_bases
def test_el_detalle_no_va_al_log(pedir, dotacion, caplog):
    caplog.set_level(logging.DEBUG)
    _error(pedir, correo=KINE, detalle="SECRETO-INVENTADO 12.345.678-5")
    _error(pedir, correo=NADIE, detalle="SECRETO-INVENTADO")
    assert "SECRETO-INVENTADO" not in caplog.text and NADIE not in caplog.text


# --- puerta: llave, sesión e interruptor de solo lectura ----------------------------------------------------------

@con_bases
@pytest.mark.parametrize("accion", ["entradaHuella", "errorCelular"])
def test_sin_llave_o_con_la_de_estacion(pedir, dotacion, accion):
    from movil.pruebas.conftest import LLAVE_ESTACION
    assert pedir({"accion": accion, "correo": KINE}, token=None) == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({"accion": accion, "correo": KINE}, token="otra") == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({"accion": accion, "correo": KINE}, token=LLAVE_ESTACION) == {"ok": False, "error": "TOKEN_INVALIDO"}
    assert auditoria() == []


@con_bases
@pytest.mark.parametrize("accion", ["entradaHuella", "errorCelular"])
def test_con_sesion_exigida(pedir, dotacion, settings, accion):
    from datetime import timedelta

    from movil import ingreso
    settings.MOVIL_EXIGIR_SESION = True
    sesion, _ = ingreso.abrir_sesion(KINE, AHORA)
    invalida = {"ok": False, "error": "SESION_INVALIDA"}
    assert pedir({"accion": accion, "correo": KINE}) == invalida                               # sin sesión
    assert pedir({"accion": accion, "correo": KINE, "sesion": "f" * 64}) == invalida           # sesión inventada
    assert pedir({"accion": accion, "correo": KINE, "sesion": sesion},
                 ahora=AHORA + timedelta(hours=9)) == invalida                                   # sesión vencida
    assert pedir({"accion": accion, "correo": KINE2, "sesion": sesion}) == invalida            # a nombre de otro
    assert pedir({"accion": accion, "rut": KINE2, "sesion": sesion}) == invalida               # ídem por `rut`
    assert pedir({"accion": accion, "sesion": sesion}) == invalida                              # sin correo
    assert auditoria() == []
    assert pedir({"accion": accion, "correo": KINE, "sesion": sesion, "detalle": "x"}) == {"ok": True}
    assert len(auditoria()) == 1 and auditoria()[0][0] == KINE


@con_bases
def test_entrada_huella_sigue_con_el_interruptor_de_solo_lectura(pedir, dotacion, settings):
    """Solo escribe la auditoría (no es dato clínico), como login: durante el corte se sigue anotando (está en
    `_MOV_ACCIONES_LECTURA` de Diego, svc_solo_lectura.gs 8e73e64)."""
    settings.RCE_SOLO_LECTURA = True
    assert pedir({"accion": "entradaHuella", "correo": KINE}) == {"ok": True}
    assert len(auditoria()) == 1


@con_bases
def test_error_celular_se_corta_con_el_interruptor_como_en_diego(pedir, dotacion, settings):
    """Diego (svc_solo_lectura.gs, 8e73e64, después de 891edfa) no pone errorCelular en `_MOV_ACCIONES_LECTURA`: en el
    corte responde OCUPADO_REINTENTAR y no anota nada."""
    settings.RCE_SOLO_LECTURA = True
    assert pedir({"accion": "errorCelular", "correo": KINE, "detalle": "x"}) == {"ok": False,
                                                                                 "error": "OCUPADO_REINTENTAR"}
    assert auditoria() == []
