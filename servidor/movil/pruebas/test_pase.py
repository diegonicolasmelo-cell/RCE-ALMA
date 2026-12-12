"""El pase del login (svc_pautas.gs `pau_crearPase`/`pau_sesion`, svc_movil_auditoria.gs `mau_sesion`; RCE-KINE
0b22283) y cómo convive con la sesión de turno (MOVIL_EXIGIR_SESION) y el interruptor de solo lectura. Todo inventado.

- `mov_login` (svc_movil.gs l. 412-417): Supervisión, Coordinación y administradores reciben `pase` y `paseVence`
  (90 días); los demás, no. La pantalla del RCE no recibe pase.
- `pau_sesion` (l. 97-108): pase de texto ≥ 20, existente, no vencido, y rol SUPERV…/COORD… vigente → si no,
  SESION_PAUTAS. `mau_sesion` (l. 27-36): pase vigente y «admin» vigente → si no, NO_AUTORIZADO."""
from datetime import timedelta

import pytest

from movil import ingreso
from movil.models import Pase
from movil.pruebas.conftest import AHORA, KINE, LLAVE_ESTACION, MEDICO, auditoria, con_bases
from rce.logica import repo
from tens.formato import iso

SUPERV = "supervision.uno@inventado.test"
COORD = "coordinacion.uno@inventado.test"
ADMIN = "admin.kine@inventado.test"
PIN = "4321"


@pytest.fixture
def equipo(dotacion):
    for f in [
        {"correo": SUPERV, "nombre": "Supervisión Uno Inventada", "rol": "SUPERVISION"},
        {"correo": COORD, "nombre": "Coordinación Uno Inventada", "rol": " coordinacion "},
        {"correo": ADMIN, "nombre": "Admin Kine Inventado", "rol": "KINE", "admin": "SÍ"},
    ]:
        repo.insertar("MOVIL_USUARIOS", f)
    return dotacion


def entrar(pedir, correo, ahora=AHORA):
    """Define el PIN (primer PIN libre en estas pruebas) y entra. Devuelve la respuesta del login."""
    assert pedir({"accion": "definirPin", "correo": correo, "pinNuevo": PIN}, ahora=ahora) == {"ok": True}
    return pedir({"accion": "login", "correo": correo, "pin": PIN}, ahora=ahora)


def cambiar_fila(correo, **cambios):
    fila = next(n for n, c in repo.leer_con_fila("MOVIL_USUARIOS") if c.get("correo") == correo)
    repo.escribir_fila("MOVIL_USUARIOS", fila, {**repo.leer_fila("MOVIL_USUARIOS", fila), **cambios})


@con_bases
@pytest.mark.parametrize("correo", [SUPERV, COORD, ADMIN])
def test_supervision_coordinacion_y_admin_reciben_pase_de_90_dias(pedir, equipo, correo):
    r = entrar(pedir, correo)
    assert r["ok"] is True and r["correo"] == correo
    assert isinstance(r["pase"], str) and len(r["pase"]) == 64
    assert r["paseVence"] == iso(AHORA + timedelta(days=90))
    # Solo la huella queda en la base: el pase no se vuelve a ver.
    p = Pase.objects.get()
    assert p.correo == correo and r["pase"] not in (p.huella, p.correo, p.nombre)


@con_bases
@pytest.mark.parametrize("correo", [KINE, MEDICO])
def test_los_demas_no_reciben_pase(pedir, equipo, correo):
    r = entrar(pedir, correo)
    assert r["ok"] is True and "pase" not in r and "paseVence" not in r
    assert not Pase.objects.exists()


@con_bases
def test_el_rol_del_pedido_no_da_pase(pedir, equipo):
    assert pedir({"accion": "definirPin", "correo": KINE, "pinNuevo": PIN})["ok"]
    r = pedir({"accion": "login", "correo": KINE, "pin": PIN, "rol": "SUPERVISION", "admin": True})
    assert "pase" not in r


@con_bases
def test_la_pantalla_del_rce_no_recibe_pase(pedir, equipo):
    assert pedir({"accion": "definirPin", "correo": SUPERV, "pinNuevo": PIN})["ok"]
    r = ingreso.login({"correo": SUPERV, "pin": PIN}, AHORA, pantalla=True, admitir=lambda c: {"firma": "X"})
    assert r["ok"] is True and "pase" not in r


@con_bases
def test_un_login_fallido_no_da_pase(pedir, equipo):
    assert pedir({"accion": "definirPin", "correo": SUPERV, "pinNuevo": PIN})["ok"]
    assert pedir({"accion": "login", "correo": SUPERV, "pin": "0000"}) == {"ok": False, "error": "PIN_INCORRECTO"}
    assert not Pase.objects.exists()


def _listar(pedir, pase, ahora=AHORA, **extra):
    return pedir({"accion": "pautaListar", "pase": pase, "mes": "2026-12", **extra}, ahora=ahora)


@con_bases
@pytest.mark.parametrize("pase", [None, "", "corto", 12345678901234567890123, ["x" * 30], {"a": "x" * 30},
                                  "x" * 64, "x" * 201])
def test_pase_ausente_raro_o_inventado_no_sirve(pedir, equipo, pase):
    entrar(pedir, SUPERV)
    assert _listar(pedir, pase) == {"ok": False, "error": "SESION_PAUTAS"}
    assert pedir({"accion": "auditoriaLeer", "pase": pase}) == {"ok": False, "error": "NO_AUTORIZADO"}


@con_bases
def test_pase_vencido_no_sirve(pedir, equipo):
    pase = entrar(pedir, SUPERV)["pase"]
    assert _listar(pedir, pase, ahora=AHORA + timedelta(days=89))["ok"] is True
    assert _listar(pedir, pase, ahora=AHORA + timedelta(days=90)) == {"ok": False, "error": "SESION_PAUTAS"}


@con_bases
def test_crear_un_pase_borra_los_vencidos(pedir, equipo):
    entrar(pedir, SUPERV)
    entrar(pedir, COORD, ahora=AHORA + timedelta(days=91))
    assert list(Pase.objects.values_list("correo", flat=True)) == [COORD]


@con_bases
def test_si_coordinacion_le_quita_el_rol_el_pase_deja_de_servir(pedir, equipo):
    pase = entrar(pedir, SUPERV)["pase"]
    cambiar_fila(SUPERV, rol="KINE")
    assert _listar(pedir, pase) == {"ok": False, "error": "SESION_PAUTAS"}
    cambiar_fila(SUPERV, rol="supervision")
    assert _listar(pedir, pase)["ok"] is True


@con_bases
def test_si_sale_de_la_dotacion_el_pase_deja_de_servir(pedir, equipo):
    pase = entrar(pedir, ADMIN)["pase"]
    fila = next(n for n, c in repo.leer_con_fila("MOVIL_USUARIOS") if c.get("correo") == ADMIN)
    repo.borrar_filas("MOVIL_USUARIOS", [fila])
    assert pedir({"accion": "auditoriaLeer", "pase": pase}) == {"ok": False, "error": "NO_AUTORIZADO"}


@con_bases
def test_admin_sin_rol_de_pautas_no_hace_pautas_y_supervision_sin_admin_no_lee_la_auditoria(pedir, equipo):
    pase_admin = entrar(pedir, ADMIN)["pase"]
    pase_sup = entrar(pedir, SUPERV)["pase"]
    assert _listar(pedir, pase_admin) == {"ok": False, "error": "SESION_PAUTAS"}
    assert pedir({"accion": "auditoriaLeer", "pase": pase_sup}) == {"ok": False, "error": "NO_AUTORIZADO"}
    assert pedir({"accion": "auditoriaLeer", "pase": pase_admin})["ok"] is True


@con_bases
def test_quitar_la_marca_admin_corta_la_auditoria_al_instante(pedir, equipo):
    pase = entrar(pedir, ADMIN)["pase"]
    assert pedir({"accion": "auditoriaLeer", "pase": pase})["ok"] is True
    cambiar_fila(ADMIN, admin="")
    assert pedir({"accion": "auditoriaLeer", "pase": pase}) == {"ok": False, "error": "NO_AUTORIZADO"}


@con_bases
def test_cambiar_el_pin_borra_el_pase(pedir, equipo):
    pase = entrar(pedir, SUPERV)["pase"]
    assert pedir({"accion": "definirPin", "correo": SUPERV, "pinActual": PIN, "pinNuevo": "9876"}) == {"ok": True}
    assert _listar(pedir, pase) == {"ok": False, "error": "SESION_PAUTAS"}


@con_bases
def test_un_pin_temporal_de_coordinacion_borra_el_pase(pedir, equipo):
    pase = entrar(pedir, SUPERV)["pase"]
    assert ingreso.emitir_pin_temporal(SUPERV, AHORA)
    assert _listar(pedir, pase) == {"ok": False, "error": "SESION_PAUTAS"}


@con_bases
@pytest.mark.parametrize("accion", ["pautaGuardar", "pautaListar", "pautaAnular", "auditoriaLeer"])
def test_sin_la_llave_de_la_app_no_hay_pase_que_valga(pedir, equipo, accion):
    pase = entrar(pedir, ADMIN if accion == "auditoriaLeer" else SUPERV)["pase"]
    assert pedir({"accion": accion, "pase": pase}, token="llave-mala") == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({"accion": accion, "pase": pase}, token=None) == {"ok": False, "error": "PUERTA_CERRADA"}
    assert pedir({"accion": accion, "pase": pase}, token=LLAVE_ESTACION) == {"ok": False, "error": "TOKEN_INVALIDO"}


# ---------------------------------------------------------------------------
# Convivencia con la sesión de turno (MOVIL_EXIGIR_SESION)
# ---------------------------------------------------------------------------

@con_bases
def test_con_sesion_exigida_el_pase_tiene_que_ser_de_la_persona_de_la_sesion(pedir, equipo, settings):
    r_sup, r_coord = entrar(pedir, SUPERV), entrar(pedir, COORD)
    settings.MOVIL_EXIGIR_SESION = True
    invalida = {"ok": False, "error": "SESION_INVALIDA"}
    assert _listar(pedir, r_sup["pase"]) == invalida                                     # sin sesión
    assert _listar(pedir, r_sup["pase"], sesion=r_coord["sesion"]) == invalida           # pase de otra persona
    assert _listar(pedir, r_sup["pase"], sesion=r_sup["sesion"])["ok"] is True          # el suyo
    # Un pase que no sirve sigue su camino: la acción responde como Diego.
    assert _listar(pedir, "x" * 64, sesion=r_sup["sesion"]) == {"ok": False, "error": "SESION_PAUTAS"}


@con_bases
def test_con_sesion_exigida_la_sesion_sola_no_reemplaza_al_pase(pedir, equipo, settings):
    r = entrar(pedir, SUPERV)
    settings.MOVIL_EXIGIR_SESION = True
    assert _listar(pedir, None, sesion=r["sesion"]) == {"ok": False, "error": "SESION_PAUTAS"}


@con_bases
def test_la_sesion_vence_en_el_turno_y_el_pase_sigue(pedir, equipo, settings):
    """Sin la sesión exigida (como hoy), el pase dura sus 90 días aunque la sesión del turno venza."""
    r = entrar(pedir, SUPERV)
    assert _listar(pedir, r["pase"], ahora=AHORA + timedelta(days=3))["ok"] is True
    settings.MOVIL_EXIGIR_SESION = True
    assert _listar(pedir, r["pase"], sesion=r["sesion"], ahora=AHORA + timedelta(days=3)) == {
        "ok": False, "error": "SESION_INVALIDA"}


# ---------------------------------------------------------------------------
# Interruptor de solo lectura
# ---------------------------------------------------------------------------

@con_bases
def test_solo_lectura_corta_las_escrituras_de_pautas_y_deja_las_lecturas(pedir, equipo, settings):
    pase_sup, pase_admin = entrar(pedir, SUPERV)["pase"], entrar(pedir, ADMIN)["pase"]
    settings.RCE_SOLO_LECTURA = True
    ocupado = {"ok": False, "error": "OCUPADO_REINTENTAR"}
    registro = {"id": "pauta-inventada-1", "pagina": 21, "fecha": "2026-12-10", "cama": 1, "respuestas": ["S", "S"]}
    assert pedir({"accion": "pautaGuardar", "pase": pase_sup, "registro": registro}) == ocupado
    assert pedir({"accion": "pautaAnular", "pase": pase_sup, "id": "pauta-inventada-1"}) == ocupado
    assert repo.leer("PAUTAS_APLICADAS") == []
    assert _listar(pedir, pase_sup)["ok"] is True
    assert pedir({"accion": "auditoriaLeer", "pase": pase_admin})["ok"] is True
    # login sigue dando el pase durante el corte (escribe la base default, no la clínica)
    assert "pase" in pedir({"accion": "login", "correo": SUPERV, "pin": PIN})
    assert ("supervision.uno@inventado.test", "pautas_consulta", "2026-12") in auditoria()


@con_bases
def test_si_la_emision_del_pase_falla_el_login_sigue_sin_pase_y_con_sesion(pedir, equipo, monkeypatch, caplog):
    """Revisión del PR #108: una falla al crear el pase (tabla sin migrar, base) no rompe el login."""
    from movil import pases as modulo
    from django.db import DatabaseError

    def revienta(*a, **k):
        raise DatabaseError("tabla movil_pase inexistente")

    assert pedir({"accion": "definirPin", "correo": SUPERV, "pinNuevo": PIN})["ok"]
    monkeypatch.setattr(modulo.Pase.objects, "create", revienta)
    r = pedir({"accion": "login", "correo": SUPERV, "pin": PIN})
    assert r["ok"] is True and "pase" not in r and "paseVence" not in r
    assert ingreso.sesion_vigente(r["sesion"], AHORA) == SUPERV
    assert "DatabaseError" in caplog.text and PIN not in caplog.text and r["sesion"] not in caplog.text


@con_bases
def test_nombre_y_rol_mas_largos_que_el_campo_no_rompen_el_login(pedir, equipo):
    largo = "SUPERVISION" + "X" * 200
    repo.insertar("MOVIL_USUARIOS", {"correo": "larga@inventado.test", "nombre": "N" * 500, "rol": largo})
    r = entrar(pedir, "larga@inventado.test")
    assert r["ok"] is True and len(r["pase"]) == 64
    p = Pase.objects.get()
    assert len(p.rol) <= 100 and len(p.nombre) <= 200


@con_bases
def test_cada_login_deja_otro_pase_vivo_como_diego(pedir, equipo):
    """pau_crearPase solo borra los vencidos: los pases vigentes anteriores de la misma persona siguen sirviendo."""
    primero = entrar(pedir, SUPERV)["pase"]
    segundo = pedir({"accion": "login", "correo": SUPERV, "pin": PIN})["pase"]
    assert _listar(pedir, primero)["ok"] is True and _listar(pedir, segundo)["ok"] is True
