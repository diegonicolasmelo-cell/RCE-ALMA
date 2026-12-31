"""El TENS dentro de RCE Kaptus, etapa 1 (PRD_TENS_EN_RCE_KAPTUS R1, R2, R3, R13).

Tarea 1: el rol TENS de MOVIL_USUARIOS (primera fila del correo) no escribe registros de kinesiología: el control por
perfil lo trata como Supervisión (SOLO_LECTURA). Tarea 2: una sesión TENS solo usa su lista de acciones (SOLO_TENS).

El rol sale siempre de la dotación del servidor, nunca de lo que diga el teléfono. Todo inventado."""
import json

import pytest

from movil import acciones, dotacion as dot, ingreso, registros
from movil.models import Sesion
from movil.pruebas.conftest import AHORA, KINE, LLAVE_APP, auditoria, con_bases, filas
from rce.logica import repo

TENS = "tens.uno@inventado.test"


@pytest.fixture
def con_tens(dotacion):
    repo.insertar("MOVIL_USUARIOS", {"correo": " Tens.Uno@Inventado.test ", "nombre": "Tens Uno Inventada",
                                     "turno": "", "rol": " tens "})
    return dotacion


@pytest.fixture
def encendido(db):
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_ENLACE_ACTIVO", "VALOR": "TRUE"})


def _nada_escrito():
    return all(filas(h) == [] for h in registros.HOJAS.values())


# ---------------------------------------------------------------------------
# Tarea 1: el rol en la dotación y en el control por perfil
# ---------------------------------------------------------------------------

@con_bases
def test_es_tens_normaliza(con_tens):
    assert dot.es_tens("tens.uno@inventado.test") is True
    assert dot.es_tens(" TENS.UNO@inventado.test ") is True
    assert dot.es_tens(KINE) is False
    assert dot.es_tens("") is False and dot.es_tens(None) is False
    assert dot.es_tens("nadie@inventado.test") is False
    assert dot.tens() == {TENS}


@con_bases
@pytest.mark.parametrize("rol", ["TENS", "Tens", "TENS ", " tens", "TENS NOCHE"])
def test_rol_escrito_a_mano_cuenta(dotacion, rol):
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": rol})
    assert dot.es_tens(TENS) is True


@con_bases
@pytest.mark.parametrize("rol", ["", "KINE_CLINICO", "TEN", "ENFERMERIA TENS"])
def test_rol_vacio_o_distinto_no_es_tens(dotacion, rol):
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": rol})
    assert dot.es_tens(TENS) is False


@con_bases
@pytest.mark.parametrize("tabla, fila", [
    ("episodios", {"id": "ep1", "rutAutor": TENS}),
    ("controles", {"id": "c1", "rutTitular": " TENS.UNO@inventado.test"}),
    ("apk", {"id": "a1", "autor": TENS}),
    ("eventos", {"id": "e1", "autor": TENS, "tipo": "NOTA"}),
    ("paraRce", {"id": "p1", "autor": TENS, "evento": "NOTA"}),
])
def test_lote_con_autor_tens_se_rechaza(con_tens, tabla, fila):
    """La capa de abajo (registros.sincronizar): aunque la puerta no lo viera como TENS, el lote no entra."""
    assert registros.sincronizar({tabla: [fila]}, AHORA) == {"ok": False, "error": "SOLO_LECTURA"}
    assert _nada_escrito()
    assert auditoria() == [(TENS, "rechazo_solo_lectura", tabla)]


@con_bases
def test_ingreso_rce_de_tens_es_solo_lectura(con_tens, encendido):
    assert acciones.ingreso_rce(TENS, {"cama": 3}, AHORA, []) == {"ok": False, "error": "SOLO_LECTURA"}
    assert dot.es_medico(TENS) is True   # el atajo de ingresoRce, egresoRce y altaEquipo


@con_bases
def test_primera_fila_manda_tens_primero(dotacion):
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": "TENS"})
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": "KINE_CLINICO"})
    assert dot.es_tens(TENS) is True
    assert registros.sincronizar({"controles": [{"id": "c1", "rutAutor": TENS}]}, AHORA)["error"] == "SOLO_LECTURA"
    assert _nada_escrito()


@con_bases
def test_primera_fila_manda_kine_primero(dotacion, pedir):
    """Con KINE_CLINICO en la primera fila y TENS en la segunda, el kine NO queda bloqueado."""
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": "KINE_CLINICO"})
    repo.insertar("MOVIL_USUARIOS", {"correo": TENS, "nombre": "Tens Uno Inventada", "rol": "TENS"})
    assert dot.es_tens(TENS) is False and dot.tens() == set()
    assert dot.es_medico(TENS) is False
    r = pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": TENS}]})
    assert r["ok"] is True, r
    assert [f["id"] for f in filas(registros.HOJAS["controles"])] == ["c1"]


@con_bases
def test_login_tens_y_bloqueo(pedir, con_tens):
    """R1: el TENS entra con la misma cuenta y PIN que los kines, con su bloqueo al 5.º fallo."""
    assert pedir({"accion": "definirPin", "correo": TENS, "pinNuevo": "4826"}) == {"ok": True}
    r = pedir({"accion": "login", "correo": TENS, "pin": "4826"})
    assert r["ok"] is True and r["correo"] == TENS and r["sesion"]
    assert ingreso.sesion_vigente(r["sesion"], AHORA) == TENS
    for _ in range(4):
        assert pedir({"accion": "login", "correo": TENS, "pin": "0000"}) == {"ok": False, "error": "PIN_INCORRECTO"}
    assert pedir({"accion": "login", "correo": TENS, "pin": "0000"}) == {
        "ok": False, "error": "USUARIO_BLOQUEADO", "minutos": 15}
    assert pedir({"accion": "login", "correo": TENS, "pin": "4826"})["error"] == "USUARIO_BLOQUEADO"
    assert Sesion.objects.filter(correo=TENS).count() == 1


# ---------------------------------------------------------------------------
# Tarea 2: una sesión TENS solo usa su lista de acciones (SOLO_TENS)
# ---------------------------------------------------------------------------

SOLO_TENS = {"ok": False, "error": "SOLO_TENS"}

# Lo que pediría la pantalla para cada acción de kinesiología, firmado por el TENS (con la sesión exigida, los autores
# declarados tienen que ser el de la sesión).
_KINE = {
    "sincronizar": {"controles": [{"id": "c1", "rutAutor": TENS}]},
    "guardarHistoria": {"correo": TENS, "cama": 3, "pid": "pid-inventado-0003", "texto": "Texto inventado"},
    "ingresoRce": {"correo": TENS, "datos": {"cama": 4}},
    "egresoRce": {"correo": TENS, "cama": 3, "pid": "pid-inventado-0003", "destino": "Sala"},
    "misCamas": {"correo": TENS, "camas": [3]},
    "examenes": {"pid": "pid-inventado-0003"},
    "leer": {"desde": ""},
    "inventario": {},
    "pautaListar": {"mes": "2026-12"},
    "auditoriaLeer": {},
    "altaEquipo": {"correo": TENS, "nombre": "VM inventado"},
    "coordPendiente": {},
}


def _sesion_tens():
    token, _ = ingreso.abrir_sesion(TENS, AHORA)
    return token


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
@pytest.mark.parametrize("accion", list(_KINE))
def test_tens_no_puede_acciones_de_kine(pedir, con_tens, encendido, settings, exigir, accion):
    settings.MOVIL_EXIGIR_SESION = exigir
    r = pedir({"accion": accion, "sesion": _sesion_tens(), **_KINE[accion]})
    assert r == SOLO_TENS
    assert _nada_escrito() and repo.leer("VENTILADORES") == []
    assert auditoria() == [(TENS, "rechazo_rol_tens", accion)]


@con_bases
def test_lista_permitida():
    from movil import puerta
    assert puerta.PERMITIDAS_TENS == frozenset((
        "login", "cerrarSesion", "definirPin", "pedirCodigo", "definirConCodigo",
        "opcionesRegistroHuella", "registrarHuella", "opcionesIngresoHuella", "ingresarHuella", "listarHuellas",
        "quitarHuella", "entradaHuella", "errorCelular", "historias", "tensSincronizar", "dotacion"))
    assert not {"leer", "sincronizar"} & puerta.PERMITIDAS_TENS


@con_bases
def test_sin_sesion_el_correo_declarado_cuenta_si_no_se_exige(pedir, con_tens, settings):
    """La app de hoy no manda sesión: entonces el TENS se reconoce por el correo que declara."""
    settings.MOVIL_EXIGIR_SESION = False
    assert pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": TENS}]}) == SOLO_TENS
    assert pedir({"accion": "guardarHistoria", "correo": TENS, "cama": 3, "texto": "x"}) == SOLO_TENS
    # con un kine y un TENS en el mismo lote tampoco pasa
    assert pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": KINE},
                                                         {"id": "c2", "rutAutor": TENS}]}) == SOLO_TENS
    assert _nada_escrito()


@con_bases
def test_con_sesion_exigida_solo_manda_la_sesion(pedir, con_tens, settings):
    """Con la sesión exigida un correo TENS declarado sin sesión no da SOLO_TENS (no hay oráculo de roles): el pedido
    cae igual, por SESION_INVALIDA."""
    settings.MOVIL_EXIGIR_SESION = True
    assert pedir({"accion": "sincronizar", "controles": [{"id": "c1", "rutAutor": TENS}]}) == {
        "ok": False, "error": "SESION_INVALIDA"}
    assert _nada_escrito()


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_get_con_sesion_tens(leer, con_tens, settings, exigir):
    settings.MOVIL_EXIGIR_SESION = exigir
    s = _sesion_tens()
    assert leer(token=LLAVE_APP, desde="", sesion=s) == SOLO_TENS
    assert [a for _, a, _ in auditoria()] == ["rechazo_rol_tens"]


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_dotacion_de_un_tens_es_solo_su_fila(pedir, leer, con_tens, settings, exigir):
    """Sin su fila la app no sabe quién entró en un teléfono nuevo; los correos de los demás no le hacen falta."""
    settings.MOVIL_EXIGIR_SESION = exigir
    s = _sesion_tens()
    respuestas = [leer(token=LLAVE_APP, recurso="dotacion", sesion=s)]
    if exigir:   # por POST solo existe con la sesión exigida
        respuestas.append(pedir({"accion": "dotacion", "sesion": s}))
    for d in respuestas:
        assert d["ok"] is True and d["parcial"] is True
        assert [(u["correo"], u["rol"]) for u in d["dotacion"]] == [(TENS, "TENS")]
    assert auditoria() == []


@con_bases
def test_get_con_sesion_kine_responde_como_hoy(leer, con_tens, settings):
    settings.MOVIL_EXIGIR_SESION = True
    s, _ = ingreso.abrir_sesion(KINE, AHORA)
    d = leer(token=LLAVE_APP, recurso="dotacion", sesion=s)
    assert d["ok"] is True and TENS in [u["correo"] for u in d["dotacion"]] and "parcial" not in d
    assert leer(token=LLAVE_APP, desde="", sesion=s)["ok"] is True


@con_bases
@pytest.mark.parametrize("exigir", [True, False])
def test_tens_con_correo_de_kine_en_el_cuerpo(pedir, con_tens, settings, exigir):
    """La pantalla miente: sesión TENS que firma como un kine."""
    from rce.pruebas.test_logica_camas import sembrar
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE"})
    settings.MOVIL_EXIGIR_SESION = exigir
    antes = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["HISTORIA_ENTREGA"]
    r = pedir({"accion": "guardarHistoria", "sesion": _sesion_tens(), "correo": KINE, "cama": 3,
               "pid": "pid-inventado-0003", "texto": "Historia inventada por la pantalla"})
    assert r == SOLO_TENS
    assert pedir({"accion": "sincronizar", "sesion": _sesion_tens(),
                  "controles": [{"id": "c1", "rutAutor": KINE}]}) == SOLO_TENS
    assert repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")["HISTORIA_ENTREGA"] == antes
    assert _nada_escrito()


def _rce_real(**config):
    from rce.pruebas.test_logica_camas import sembrar
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE", "KAPTUS_NOMBRES_CELULAR": "TRUE", **config})


@con_bases
def test_historias_de_tens_sin_textos_de_kine(pedir, con_tens):
    _rce_real()
    r = pedir({"accion": "historias", "sesion": _sesion_tens(), "camas": [3, 5]})
    assert r["ok"] is True
    assert r["historias"] == []
    assert {p["cama"]: p["nombre"] for p in r["pacientes"]} == {3: "Paciente Ficticio Tres", 5: "Paciente Ficticia Cinco"}
    assert "enlaces" not in r
    for c in r["censo"]:
        assert "va" not in c and "filtros" not in c
        assert set(c) <= {"cama", "ocupada", "pid", "ingreso", "sexo", "edad"}
    assert {c["pid"] for c in r["censo"] if c["ocupada"]} == {"pid-inventado-0003", "pid-inventado-0005"}
    assert "neumonía grave" not in json.dumps(r, ensure_ascii=False)


@con_bases
def test_historias_de_tens_sin_datos_de_mas(pedir, con_tens):
    _rce_real(KAPTUS_RUT_CELULAR="TRUE", SYNAPSE_URL="https://synapse.inventado.test/visor?rut=")
    r = pedir({"accion": "historias", "sesion": _sesion_tens(), "camas": [3, 5]})
    assert r["pacientes"] and all(set(p) == {"cama", "nombre"} for p in r["pacientes"])
    texto = json.dumps(r, ensure_ascii=False)
    for dato in ("20111222-2", "19.333.444-K", "19333444-K", "Neumonía (inventado)", "Pancreatitis (inventado)",
                 "synapse"):
        assert dato not in texto, dato


@con_bases
def test_historias_de_tens_con_el_correo_declarado(pedir, con_tens, settings):
    """Sin sesión (no exigida), un TENS que se declara por su correo recibe el mismo recorte."""
    settings.MOVIL_EXIGIR_SESION = False
    _rce_real()
    r = pedir({"accion": "historias", "correo": TENS, "camas": [3]})
    assert r["historias"] == [] and all(set(p) == {"cama", "nombre"} for p in r["pacientes"])


@con_bases
def test_kine_sigue_igual(pedir, con_tens):
    _rce_real(KAPTUS_RUT_CELULAR="TRUE", SYNAPSE_URL="https://synapse.inventado.test/visor?rut=")
    s, _ = ingreso.abrir_sesion(KINE, AHORA)
    r = pedir({"accion": "historias", "sesion": s, "camas": [3, 5]})
    assert [h["cama"] for h in r["historias"]] == [3]
    assert any("rut" in p for p in r["pacientes"]) and "enlaces" in r
    assert any("va" in c and "filtros" in c for c in r["censo"])


@con_bases
def test_lo_permitido_sigue(pedir, con_tens, settings):
    """El TENS cierra su sesión y anota errores del celular como cualquiera."""
    settings.MOVIL_EXIGIR_SESION = True
    s = _sesion_tens()
    assert pedir({"accion": "errorCelular", "sesion": s, "correo": TENS, "mensaje": "inventado"})["ok"] is True
    assert pedir({"accion": "cerrarSesion", "sesion": s}) == {"ok": True}
    assert Sesion.objects.filter(correo=TENS).count() == 0


@con_bases
def test_la_auditoria_no_guarda_lo_que_inventa_el_telefono(pedir, con_tens):
    """Revisión independiente: una acción inventada (larga, con un RUT) no llega tal cual a MOVIL_AUDITORIA."""
    larga = "x" * 50000 + " 12.345.678-5"
    assert pedir({"accion": larga, "sesion": _sesion_tens()}) == SOLO_TENS
    assert auditoria() == [(TENS, "rechazo_rol_tens", "ACCION_DESCONOCIDA")]


@con_bases
def test_historias_de_tens_deja_pasar_solo_lo_permitido(monkeypatch, pedir, con_tens):
    from movil import acciones as acc
    monkeypatch.setattr(acc, "historias", lambda camas, ahora, e: {
        "ok": True, "historias": [{"cama": 3, "texto": "inventado"}], "llaveNueva": "dato de kine inventado",
        "pacientes": [{"cama": 3, "nombre": "Paciente Inventado Uno", "edad": 50, "otra": 1}],
        "censo": [{"cama": 3, "ocupada": True, "pid": "pid-inventado-0003", "va": "TOT", "nueva": 1}]})
    r = pedir({"accion": "historias", "sesion": _sesion_tens(), "camas": [3]})
    assert r == {"ok": True, "historias": [], "pacientes": [{"cama": 3, "nombre": "Paciente Inventado Uno"}],
                 "censo": [{"cama": 3, "ocupada": True, "pid": "pid-inventado-0003"}]}
