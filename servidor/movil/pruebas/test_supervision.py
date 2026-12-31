"""Supervisión (Enfermería) en solo lectura, como `svc_movil.gs` de Diego (RCE-KINE 891edfa, 9-dic-2026):

- `mov_rechazoPorPerfil_` (l. 597-609): un lote de `sincronizar` con un autor de rol SUPERV… en la dotación
  (`rutAutor || rutTitular || autor` de episodios, controles, apk, eventos y paraRce, en ese orden) se rechaza con
  SOLO_LECTURA, sin escribir nada, y deja `rechazo_solo_lectura` en MOVIL_AUDITORIA con la tabla como detalle.
- `mov_autorSoloLectura_` (l. 562-580): SUPERV… cuenta como de solo lectura en ingresoRce, egresoRce y altaEquipo.
- Las lecturas (dotación, descarga, historias, inventario) no miran el rol: Supervisión lee igual que todos. Solo
  `historias` le agrega el diagnóstico del RCE, para su hoja de pacientes (Manuel, 30-dic-2026).

El rol sale de la dotación del servidor (MOVIL_USUARIOS), nunca de lo que diga el pedido. Todo inventado."""
import pytest

from movil import enlace, ingreso, registros
from movil.pruebas.conftest import AHORA, KINE, LLAVE_APP, auditoria, con_bases, filas
from rce.logica import repo

SUPERV = "supervision.uno@inventado.test"


@pytest.fixture
def con_supervision(dotacion):
    repo.insertar("MOVIL_USUARIOS", {"correo": " Supervision.Uno@Inventado.test ", "nombre": "Supervisión Uno",
                                     "turno": "", "rol": " supervision "})
    return dotacion


@pytest.fixture
def encendido(db):
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": "TRUE"})


def _sinc(pedir, **lote):
    return pedir({"accion": "sincronizar", **lote})


def _nada_escrito():
    return all(filas(h) == [] for h in registros.HOJAS.values())


@con_bases
@pytest.mark.parametrize("lote, tabla", [
    ({"episodios": [{"id": "ep1", "rutAutor": SUPERV}]}, "episodios"),
    ({"controles": [{"id": "c1", "rutTitular": " SUPERVISION.UNO@inventado.test"}]}, "controles"),
    ({"apk": [{"id": "a1", "autor": SUPERV}]}, "apk"),
    ({"eventos": [{"id": "e1", "autor": SUPERV, "tipo": "NOTA"}]}, "eventos"),
    ({"paraRce": [{"id": "p1", "autor": SUPERV, "evento": "NOTA"}]}, "paraRce"),
    # un solo registro de Supervisión tumba el lote entero, aunque el resto sea de un kine
    ({"controles": [{"id": "c1", "rutAutor": KINE}], "eventos": [{"id": "e1", "rutAutor": SUPERV}]}, "eventos"),
])
def test_supervision_no_sube_nada_clinico(pedir, con_supervision, lote, tabla):
    assert _sinc(pedir, **lote) == {"ok": False, "error": "SOLO_LECTURA"}
    assert _nada_escrito()
    assert auditoria() == [(SUPERV, "rechazo_solo_lectura", tabla)]


@con_bases
def test_el_orden_de_las_tablas_es_el_de_diego(pedir, con_supervision):
    """episodios, controles, apk, eventos, paraRce: el detalle es la primera tabla con un registro de Supervisión."""
    lote = {"paraRce": [{"id": "p1", "autor": SUPERV}], "eventos": [{"id": "e1", "autor": SUPERV}],
            "apk": [{"id": "a1", "autor": SUPERV}]}
    assert _sinc(pedir, **lote)["error"] == "SOLO_LECTURA"
    assert auditoria() == [(SUPERV, "rechazo_solo_lectura", "apk")]


@con_bases
def test_supervision_se_revisa_antes_que_el_medico(pedir, con_supervision):
    from movil.pruebas.conftest import MEDICO
    lote = {"episodios": [{"id": "ep1", "rutAutor": MEDICO}], "paraRce": [{"id": "p1", "autor": SUPERV}]}
    assert _sinc(pedir, **lote) == {"ok": False, "error": "SOLO_LECTURA"}
    assert auditoria() == [(SUPERV, "rechazo_solo_lectura", "paraRce")]


@con_bases
def test_el_rol_sale_de_la_dotacion_y_no_del_pedido(pedir, con_supervision):
    # Lo que el pedido diga del rol no cuenta: ni para dejar pasar a Supervisión...
    lote = {"rol": "KINE", "controles": [{"id": "c1", "rutAutor": SUPERV, "rol": "KINE"}]}
    assert _sinc(pedir, **lote) == {"ok": False, "error": "SOLO_LECTURA"}
    # ...ni para frenar a un kine que diga ser de Supervisión.
    assert _sinc(pedir, rol="SUPERVISION", controles=[{"id": "c2", "rutAutor": KINE, "rol": "SUPERVISION"}])["ok"]
    # Si sale de la dotación, ya no es de solo lectura (su rol vive en el servidor).
    repo.borrar("MOVIL_USUARIOS", "correo", " Supervision.Uno@Inventado.test ")
    assert _sinc(pedir, controles=[{"id": "c3", "rutAutor": SUPERV}])["ok"] is True


@con_bases
def test_otros_roles_que_empiezan_distinto_suben(pedir, con_supervision):
    repo.insertar("MOVIL_USUARIOS", {"correo": "enf@inventado.test", "nombre": "Enf", "rol": "ENFERMERIA SUPERV"})
    assert _sinc(pedir, controles=[{"id": "c1", "rutAutor": "enf@inventado.test"}])["ok"] is True


@con_bases
def test_supervision_con_sesion_exigida(pedir, con_supervision, settings):
    """Con MOVIL_EXIGIR_SESION todo autor es el de la sesión: el rol se toma de la dotación para ESE correo."""
    from movil import ingreso
    from movil.pruebas.conftest import AHORA
    settings.MOVIL_EXIGIR_SESION = True
    sesion, _ = ingreso.abrir_sesion(SUPERV, AHORA)
    assert pedir({"accion": "sincronizar", "sesion": sesion,
                  "controles": [{"id": "c1", "rutAutor": SUPERV}]}) == {"ok": False, "error": "SOLO_LECTURA"}
    # firmar como un kine con la sesión de Supervisión no sirve
    assert pedir({"accion": "sincronizar", "sesion": sesion,
                  "controles": [{"id": "c1", "rutAutor": KINE}]}) == {"ok": False, "error": "SESION_INVALIDA"}
    assert pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": SUPERV}]}) == {
        "ok": False, "error": "SESION_INVALIDA"}
    assert _nada_escrito()


@con_bases
def test_supervision_tampoco_ingresa_egresa_ni_da_de_alta_equipos(pedir, con_supervision, encendido):
    for cuerpo in ({"accion": "ingresoRce", "correo": SUPERV, "datos": {"cama": 3}},
                   {"accion": "egresoRce", "correo": SUPERV, "cama": 3, "pid": "pid-inventado-1"},
                   {"accion": "altaEquipo", "correo": SUPERV, "nombre": "VM 9"}):
        assert pedir(cuerpo) == {"ok": False, "error": "SOLO_LECTURA"}, cuerpo["accion"]
    assert repo.leer("VENTILADORES") == []


@con_bases
def test_supervision_lee_como_todos(pedir, leer, con_supervision, encendido):
    assert _sinc(pedir, controles=[{"id": "c1", "rutAutor": KINE, "registradoEn": "2026-12-10T14:00:00.000Z"}])["ok"]
    bajada = leer(token=LLAVE_APP, desde="")
    assert bajada["ok"] is True and [c["id"] for c in bajada["controles"]] == ["c1"]
    dot = leer(token=LLAVE_APP, recurso="dotacion")
    assert {"correo": SUPERV, "nombre": "Supervisión Uno", "turno": "", "rol": "SUPERVISION", "museo": False,
            "tester": False, "admin": False} in dot["dotacion"]
    assert pedir({"accion": "historias", "camas": [1]})["ok"] is True
    assert pedir({"accion": "inventario"})["ok"] is True


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_diagnostico_solo_con_la_sesion_de_supervision(pedir, con_supervision, encendido, settings, monkeypatch, exigir):
    settings.MOVIL_EXIGIR_SESION = exigir
    monkeypatch.setattr(enlace, "historias_entrega", lambda camas, ahora: {"ok": True, "historias": [], "pacientes": [
        {"cama": 1, "nombre": "Paciente Inventado Uno", "edad": 60, "diagnostico": "Neumonía (inventado)"},
        {"cama": 2, "nombre": "Paciente Inventado Dos", "edad": 61, "diagnostico": "traslado de 12.345.678-5"}]})

    def dx(**quien):
        r = pedir({"accion": "historias", "camas": [1, 2], **quien})
        return [p.get("diagnostico") for p in r.get("pacientes", [])]

    assert dx(sesion=ingreso.abrir_sesion(SUPERV, AHORA)[0]) == ["Neumonía (inventado)", None]   # con un RUT dentro no sale
    assert dx(sesion=ingreso.abrir_sesion(KINE, AHORA)[0]) == [None, None]
    assert not any(dx(correo=SUPERV))   # decir que se es Supervisión no basta
    repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine Uno Inventada", "turno": "", "rol": "SUPERVISION"})
    assert dx(sesion=ingreso.abrir_sesion(KINE, AHORA)[0]) == [None, None]   # una segunda fila no cambia su perfil
