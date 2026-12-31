"""Bloque «entrar y activar» de src/tens/servicio/logica.test.ts, portado caso a caso (docstring = título original).

Donde el original comprueba la sesión con `sincronizar` (Tarea 6), aquí se usa `acceso.sesion_vigente`, que es
lo primero que hace tensSincronizar: si devuelve None, sincronizar responde SESION."""
import hashlib
import re
from datetime import timedelta

import pytest
from django.conf import settings as ajustes
from django.contrib.auth.hashers import check_password

from tens.formato import iso
from tens.models import Ajuste, Auditoria, Persona, Sesion
from tens.pruebas.fabrica import AHORA
from tens.servicio import acceso, coordinacion

PIN = "1234"


def despues(minutos, desde=AHORA):
    return desde + timedelta(minutes=minutos)


def sesion(r):
    assert r.get("ok") is True, r
    assert isinstance(r["sesion"], str)
    return r["sesion"]


def activar(pedir, correo, pin=PIN, ahora=AHORA):
    codigo = coordinacion.codigo_activacion(correo, ahora)
    assert isinstance(codigo, str)
    return pedir({"accion": "activar", "correo": correo, "codigo": codigo, "pin": pin}, ahora)


def test_pin_correcto_sesion_vence_en_13_horas_y_trae_persona_y_config(dotacion, pedir):
    """PIN correcto → sesión, vence en 13 horas y trae persona y config"""
    activar(pedir, "tens1@ensayo.cl")
    r = pedir({"accion": "entrar", "correo": "TENS1@ensayo.cl ", "pin": PIN})
    sesion(r)
    assert list(r) == ["ok", "sesion", "vence", "persona", "config", "servidorEn"]
    assert r["vence"] == iso(despues(13 * 60))
    assert r["persona"] == {"nombre": "TENS Uno", "rol": "TENS"}
    assert {k: r["config"][k] for k in ("horaDia", "horaNoche", "tempMin", "tempMax", "mlMax")} == \
        {"horaDia": 8, "horaNoche": 20, "tempMin": 34, "tempMax": 41, "mlMax": 2000}
    assert r["servidorEn"] == iso(AHORA)


def test_5_pin_errados_bloqueada_y_el_sexto_correcto_sigue_bloqueado(dotacion, pedir):
    """5 PIN errados → BLOQUEADA y el sexto correcto sigue bloqueado"""
    activar(pedir, "tens1@ensayo.cl")
    errores = [pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "9999"}) for _ in range(5)]
    assert all(r == {"ok": False, "error": "PIN"} for r in errores[:4])
    assert errores[4] == {"ok": False, "error": "BLOQUEADA"}
    assert pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN}) == {"ok": False, "error": "BLOQUEADA"}
    assert coordinacion.desbloquear("tens1@ensayo.cl", AHORA) is True
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN}))


def test_el_bloqueo_cierra_la_sesion_abierta_r21(dotacion, pedir):
    """el bloqueo cierra la sesión abierta (R21)"""
    s = sesion(activar(pedir, "tens1@ensayo.cl"))
    assert acceso.sesion_vigente(s, AHORA) is not None
    for _ in range(5):
        pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "0000"})
    assert acceso.sesion_vigente(s, AHORA) is None
    assert Sesion.objects.get(huella=hashlib.sha256(s.encode()).hexdigest()).cerrada == AHORA
    assert Auditoria.objects.filter(accion="bloqueo", quien="tens1@ensayo.cl", detalle="5 intentos fallidos").count() == 1


def test_codigo_de_activacion_usado_dos_veces_codigo(dotacion, pedir):
    """código de activación usado dos veces → CODIGO"""
    codigo = coordinacion.codigo_activacion("tens1@ensayo.cl", AHORA)
    sesion(pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": PIN}))
    assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": "5678"}) == \
        {"ok": False, "error": "CODIGO"}
    # El PIN sigue siendo el primero.
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN}))


def test_sin_activar_sin_activar_correo_desconocido_pin_desactivada_desactivada(dotacion, pedir):
    """sin activar → SIN_ACTIVAR; correo desconocido → PIN; desactivada → DESACTIVADA"""
    assert pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN}) == {"ok": False, "error": "SIN_ACTIVAR"}
    assert pedir({"accion": "entrar", "correo": "nadie@ensayo.cl", "pin": PIN}) == {"ok": False, "error": "PIN"}
    activar(pedir, "tens2@ensayo.cl")
    coordinacion.desactivar("tens2@ensayo.cl", AHORA)
    assert pedir({"accion": "entrar", "correo": "tens2@ensayo.cl", "pin": PIN}) == {"ok": False, "error": "DESACTIVADA"}


def test_el_pin_debe_tener_de_4_a_8_digitos_y_no_se_guarda_ni_se_registra_en_claro(dotacion, pedir):
    """el PIN debe tener de 4 a 8 dígitos y no se guarda ni se registra en claro"""
    codigo = coordinacion.codigo_activacion("tens1@ensayo.cl", AHORA)
    for malo in ("12a4", "123456789", "123", "１２３４", "1234\n", 1234):
        assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": malo}) == \
            {"ok": False, "error": "PIN"}
    sesion(pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": "48151623"}))
    todo = _volcado()
    assert "48151623" not in todo
    assert codigo not in todo
    fila = Persona.objects.get(correo="tens1@ensayo.cl")
    # Diferencia deliberada 3: hash de Django sobre PIN + PIMIENTA (no sha256 con sal).
    assert check_password("48151623" + ajustes.KAPTUS_PIMIENTA, fila.pin)
    assert not check_password("48151623", fila.pin)


def test_llave_equivocada_llave_salir_cierra_la_sesion(dotacion, pedir):
    """llave equivocada → LLAVE; salir cierra la sesión"""
    assert pedir({"llave": "otra", "accion": "entrar"}, con_llave=False) == {"ok": False, "error": "LLAVE"}
    s = sesion(activar(pedir, "tens1@ensayo.cl"))
    assert pedir({"accion": "salir", "sesion": s}) == {"ok": True}
    assert acceso.sesion_vigente(s, AHORA) is None


def test_la_sesion_vence_a_las_13_horas_r16(dotacion, pedir):
    """la sesión vence a las 13 horas (R16)"""
    s = sesion(activar(pedir, "tens1@ensayo.cl"))
    assert acceso.sesion_vigente(s, despues(13 * 60 - 1)) is not None
    assert acceso.sesion_vigente(s, despues(13 * 60)) is None


@pytest.mark.parametrize("cuerpo", [
    None, 42, "x", [1, 2],
    {"llave": "ensayo", "accion": "sincronizar", "sesion": {"raro": 1}, "registros": "no"},
    {"llave": "ensayo", "accion": "entrar", "correo": {"x": 1}, "pin": None},
    {"llave": "ensayo", "accion": "activar", "correo": 5, "codigo": [], "pin": 1234},
    {"llave": "ensayo", "accion": "salir", "sesion": 7},
    {"llave": "ensayo", "accion": "entrar", "correo": "tens1@ensayo.cl\x00", "pin": "1\ud800"},
    {"llave": "\ud800", "accion": "entrar"},
    {"llave": "ensayo", "accion": ["entrar"]},
])
def test_un_cuerpo_invalido_no_filtra_detalles_internos(dotacion, pedir, cuerpo):
    """un cuerpo inválido no filtra detalles internos"""
    r = pedir(cuerpo, con_llave=False)
    assert r["ok"] is False
    assert sorted(r) == ["error", "ok"]
    assert r["error"] != "INTERNO"


# ---------------------------------------------------------------------------
# Propios del servidor
# ---------------------------------------------------------------------------

def _volcado():
    filas = []
    for modelo in (Persona, Sesion, Auditoria, Ajuste):
        filas += [str(v) for v in modelo.objects.values_list()]
    return "\n".join(filas)


_HUELLA = re.compile(r"[0-9a-f]{64}|md5\$[^$]*\$[0-9a-f]{32}|pbkdf2_sha256\$.*")


def _valores_en_claro():
    """Todos los valores de las tablas de ingreso, salvo huellas y hashes (que por azar pueden contener dígitos)."""
    valores = []
    for modelo in (Persona, Sesion, Auditoria, Ajuste):
        for fila in modelo.objects.values_list():
            for v in fila:
                if isinstance(v, str) and _HUELLA.fullmatch(v):
                    continue
                valores.append(v.isoformat() if hasattr(v, "isoformat") else str(v))
    return valores


def test_pin_no_queda_en_claro_en_ninguna_tabla(db, dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl")
    pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "9999"})
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "1234"}))
    for v in _valores_en_claro():
        assert "1234" not in v and "9999" not in v, v
    assert Persona.objects.get(correo="tens1@ensayo.cl").pin.startswith("md5$")  # hasher de pruebas


def test_token_no_se_guarda(db, dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl")
    token = sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN, "equipo": "x" * 80}))
    assert len(token) == 64 and all(c in "0123456789abcdef" for c in token)
    s = Sesion.objects.order_by("-id").first()
    assert s.huella != token and len(s.huella) == 64
    assert s.huella == hashlib.sha256(token.encode()).hexdigest()
    assert token not in _volcado()
    assert s.equipo == "x" * 60
    assert s.vence == AHORA + timedelta(hours=13) and s.abierta == AHORA and s.cerrada is None


def test_equipo_se_corta_a_60_unidades_utf16_sin_dejar_medio_par(db, dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl")
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN, "equipo": "a" * 59 + "😀"}))
    assert Sesion.objects.order_by("-id").first().equipo == "a" * 59
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN, "equipo": 5}))
    assert Sesion.objects.order_by("-id").first().equipo == ""
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN, "equipo": "b\ud800" + "c" * 70}))
    assert Sesion.objects.order_by("-id").first().equipo == "b" + "c" * 58  # slice(0, 60) y sin el sustituto suelto


def test_se_purgan_las_sesiones_vencidas_hace_mas_de_24_horas(db, dotacion, persona_activa, pedir):
    persona_activa("tens1@ensayo.cl", ahora=AHORA - timedelta(hours=40))  # vence a AHORA - 27 h
    persona_activa("tens2@ensayo.cl", ahora=AHORA - timedelta(hours=36))  # vence a AHORA - 23 h
    assert Sesion.objects.count() == 2
    sesion(pedir({"accion": "entrar", "correo": "tens2@ensayo.cl", "pin": PIN}))
    vences = sorted(Sesion.objects.values_list("vence", flat=True))
    assert vences == [AHORA - timedelta(hours=23), AHORA + timedelta(hours=13)]


def test_pin_correcto_pone_fallos_en_cero_y_audita(dotacion, pedir):
    activar(pedir, "tens1@ensayo.cl")
    for _ in range(3):
        pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "0000"})
    assert Persona.objects.get(correo="tens1@ensayo.cl").fallos == 3
    assert Auditoria.objects.filter(accion="fallo", detalle="PIN").count() == 3
    sesion(pedir({"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": PIN}))
    assert Persona.objects.get(correo="tens1@ensayo.cl").fallos == 0
    assert list(Auditoria.objects.filter(quien="tens1@ensayo.cl").order_by("id").values_list("accion", flat=True)) == \
        ["activar", "entrar", "fallo", "fallo", "fallo", "entrar"]


def test_5_codigos_errados_bloquean(dotacion, pedir):
    coordinacion.codigo_activacion("tens1@ensayo.cl", AHORA)
    rs = [pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": "NOPE0000", "pin": PIN}) for _ in range(5)]
    assert [r["error"] for r in rs] == ["CODIGO"] * 4 + ["BLOQUEADA"]
    assert Persona.objects.get(correo="tens1@ensayo.cl").bloqueada is True


def test_activar_orden_de_validacion(dotacion, pedir):
    # correo desconocido → CODIGO sin fallo; el código se valida antes que el PIN; un PIN mal formado no suma fallo
    assert pedir({"accion": "activar", "correo": "nadie@ensayo.cl", "codigo": "X", "pin": PIN}) == \
        {"ok": False, "error": "CODIGO"}
    assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": "X", "pin": "1"}) == \
        {"ok": False, "error": "CODIGO"}
    codigo = coordinacion.codigo_activacion("tens1@ensayo.cl", AHORA)
    assert pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": codigo, "pin": "1"}) == \
        {"ok": False, "error": "PIN"}
    assert Persona.objects.get(correo="tens1@ensayo.cl").fallos == 1
    # el código se compara recortado y en mayúsculas, como tensHuellaCodigo
    sesion(pedir({"accion": "activar", "correo": "tens1@ensayo.cl", "codigo": " " + codigo.lower() + " ", "pin": PIN}))


def test_sesion_vigente_rechaza_bloqueada_desactivada_y_tipos_raros(dotacion, pedir):
    s = sesion(activar(pedir, "tens1@ensayo.cl"))
    assert acceso.sesion_vigente(s, AHORA).correo == "tens1@ensayo.cl"
    for raro in (None, "", 5, {"x": 1}, s.upper()):
        assert acceso.sesion_vigente(raro, AHORA) is None
    Persona.objects.filter(correo="tens1@ensayo.cl").update(bloqueada=True)
    assert acceso.sesion_vigente(s, AHORA) is None
    Persona.objects.filter(correo="tens1@ensayo.cl").update(bloqueada=False, estado=" desactivada ")
    assert acceso.sesion_vigente(s, AHORA) is None


def test_salir_sin_sesion_es_sesion_y_con_sesion_inventada_es_ok(dotacion, pedir):
    assert pedir({"accion": "salir"}) == {"ok": False, "error": "SESION"}
    assert pedir({"accion": "salir", "sesion": ""}) == {"ok": False, "error": "SESION"}
    assert pedir({"accion": "salir", "sesion": "inventada"}) == {"ok": True}
    assert pedir({"accion": "salir", "sesion": "\ud800"}) == {"ok": True}  # sustituto suelto: sin INTERNO
    assert not Auditoria.objects.filter(accion="salir").exists()


def test_llave_valida(settings, llave):
    assert acceso.llave_valida({"llave": "ensayo"}) is True
    for cuerpo in ({"llave": "otra"}, {"llave": ""}, {}, {"llave": 5}, None, "ensayo", []):
        assert acceso.llave_valida(cuerpo) is False
    settings.KAPTUS_LLAVE_HASH = ""
    assert acceso.llave_valida({"llave": "ensayo"}) is False


def test_con_el_censo_real_la_entrada_antigua_queda_cerrada(sesion_tens1, pedir):
    """P02: con origenCenso=RCE responde LLAVE a todos, también a quien tiene la llave y una sesión abierta."""
    from tens.models import Ajuste

    sincronizar = {"accion": "sincronizar", "sesion": sesion_tens1, "registros": [], "desde": None}
    assert pedir(sincronizar)["ok"] is True
    Ajuste.objects.create(clave="origenCenso", valor="RCE")
    for cuerpo in (sincronizar, {"accion": "entrar", "correo": "tens1@ensayo.cl", "pin": "1234"}):
        assert pedir(cuerpo) == {"ok": False, "error": "LLAVE"}
