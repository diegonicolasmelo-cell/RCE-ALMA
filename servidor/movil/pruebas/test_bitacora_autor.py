"""La bitácora de lo que llega del celular dice quién lo hizo y de qué paciente (decisión de Manuel, 13-dic-2026), sin
identidad y sin inundar. El catálogo entero se recorre en rce/api/pruebas/test_bitacora_autor.py. Todo inventado."""
import json
from datetime import timedelta

import pytest
from django.db import transaction

from movil import auditoria_admin, codigo, enlace, ingreso, pases, rastro
from movil.models import CodigoCorreo, Credencial
from movil.pruebas.conftest import con_bases, filas
from movil.pruebas.test_bitacora_junto_al_cambio import cola, egreso, lineas, revienta  # noqa: F401 — fixture
from movil.pruebas.test_revision import ANA, RCE_AHORA, _sinc, control, rce  # noqa: F401 — fixture
from rce.api.pruebas.test_bitacora_junto_al_cambio import bitacora_rota
from rce.enrutador import ALIAS
from rce.logica import autoria, kaptus_lote, repo
from rce.models import PendienteRce

BRUNO = "bruno.ensayo@inventado.test"
PID3, PID5 = "pid-inventado-0003", "pid-inventado-0005"


@pytest.fixture(autouse=True)
def dotacion(db):
    for correo, nombre in ((ANA, "Ana Prueba Ficticia"), (BRUNO, "Bruno Ensayo Simulado")):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": nombre, "rol": "KINE"})


@pytest.fixture
def sesion(rce, settings):  # noqa: F811
    settings.MOVIL_EXIGIR_SESION = True
    return lambda correo: ingreso.abrir_sesion(correo, RCE_AHORA)[0]


def movil(accion=rastro.GUARDADOS) -> list:
    return [(f["usuario"], f["detalle"]) for f in filas("MOVIL_AUDITORIA") if f["accion"] == accion]


# --- Quién -----------------------------------------------------------------------------------------------------------

@con_bases
def test_un_control_con_sesion_dice_quien_y_de_que_paciente(pedir, sesion):
    _sinc(pedir, sesion=sesion(ANA), paraRce=[control("ctl-aut-0001", pid=PID3)],
          episodios=[{"id": "ep-a#1", "episodioId": "ep-a", "cama": "UCI-03", "pidRce": PID3}],
          controles=[{"id": "c-1", "episodioId": "ep-a", "rutAutor": ANA}])
    (f,) = lineas("KAPTUS_ENLACE")
    assert (f["USUARIO_EMAIL"], f["FIRMA"], f["ID_ENTIDAD"], f["PATIENT_ID"]) == (ANA, "APF", "3", PID3)
    assert f["RESUMEN"] == (f"1 recibidos, 0 rechazados · autor: {ANA} (con su sesión) · 1 CONTROL · ids: ctl-aut-0001")
    assert lineas("KAPTUS_REGISTROS") == []   # un paciente y un autor: una sola línea
    assert movil() == [(ANA, f"cama 3 · paciente {PID3} · episodio ep-a · autor: {ANA} (con su sesión) · "
                             "1 episodio, 1 control · ids: ep-a#1,c-1")]


@con_bases
def test_sin_sesion_la_linea_dice_que_es_declarado(pedir, rce):  # noqa: F811
    _sinc(pedir, paraRce=[control("ctl-aut-0002")], controles=[{"id": "c-1", "episodioId": f"rce-{PID3}", "rutAutor": ANA}])
    (f,) = lineas("KAPTUS_ENLACE")
    assert (f["USUARIO_EMAIL"], f["PATIENT_ID"]) == ("declarado:" + ANA, PID3)
    assert "declarado por el teléfono, sin verificar" in f["RESUMEN"]
    ((usuario, detalle),) = movil()
    assert usuario == "declarado:" + ANA and f"paciente {PID3}" in detalle and "sin verificar" in detalle


@con_bases
def test_si_sube_otro_se_ven_los_dos(pedir, rce):  # noqa: F811
    """Sin exigir la sesión, un teléfono con la sesión de Ana puede subir algo firmado por Bruno."""
    s = ingreso.abrir_sesion(ANA, RCE_AHORA)[0]
    _sinc(pedir, sesion=s, paraRce=[control("ctl-aut-0003", autor=BRUNO)],
          controles=[{"id": "c-1", "episodioId": "ep-a", "rutAutor": BRUNO}])
    f = lineas("KAPTUS_ENLACE")[0]
    for usuario, texto in ((f["USUARIO_EMAIL"], f["RESUMEN"]), movil()[0]):
        assert usuario == "declarado:" + BRUNO
        assert f"autor: {BRUNO} (declarado por el teléfono, sin verificar), lo subió {ANA} (con su sesión)" in texto


@con_bases
def test_lo_que_espera_en_la_cola_conserva_a_quien_lo_subio(pedir, sesion):
    """Lo de Ana quedó esperando y lo entrega la subida de Bruno: la línea es de Ana, con su sesión."""
    with bitacora_rota(("AUDIT_LOG",)):
        _sinc(pedir, sesion=sesion(ANA), paraRce=[control("ctl-aut-0004")])
    assert list(PendienteRce.objects.using(ALIAS).values_list("subio", "con_sesion")) == [(ANA, True)]
    _sinc(pedir, sesion=sesion(BRUNO), paraRce=[control("ctl-aut-0005", cama=5, autor=BRUNO)])
    assert {(f["USUARIO_EMAIL"], f["PATIENT_ID"]) for f in lineas("KAPTUS_REGISTROS")} == {(ANA, PID3), (BRUNO, PID5)}
    assert len(lineas("KAPTUS_ENLACE")) == 1


@con_bases
def test_el_telefono_no_puede_poner_quien_sube(pedir, rce):  # noqa: F811
    _sinc(pedir, paraRce=[control("ctl-aut-0006", _sube={"correo": BRUNO, "sesion": True})])
    assert lineas("KAPTUS_ENLACE")[0]["USUARIO_EMAIL"] == "declarado:" + ANA
    assert BRUNO not in lineas("KAPTUS_ENLACE")[0]["RESUMEN"]


@con_bases
def test_accion_directa_con_sesion_y_declarada(pedir, sesion, settings):
    directa = {"accion": "guardarHistoria", "correo": ANA, "cama": 3, "pid": PID3, "texto": "Texto clínico inventado"}
    assert pedir({**directa, "sesion": sesion(ANA)}, ahora=RCE_AHORA)["ok"] is True
    settings.MOVIL_EXIGIR_SESION = False
    assert pedir(directa, ahora=RCE_AHORA)["ok"] is True
    con, sin = lineas("KAPTUS_HISTORIA")
    assert (con["USUARIO_EMAIL"], con["FIRMA"], con["ID_ENTIDAD"], con["PATIENT_ID"]) == (ANA, "APF", "3", PID3)
    assert sin["USUARIO_EMAIL"] == "declarado:" + ANA and "clínico" not in con["RESUMEN"] + sin["RESUMEN"]


@con_bases
def test_egreso_del_lote_y_directo_dicen_el_paciente(pedir, rce):  # noqa: F811
    _sinc(pedir, paraRce=[egreso("alta-aut-01")])
    pedir({"accion": "egresoRce", "correo": ANA, "cama": 5, "pid": PID5, "destino": "Juan Inventado 1-9"}, ahora=RCE_AHORA)
    uno, dos = lineas("KAPTUS_EGRESO")
    assert (uno["ID_ENTIDAD"], uno["PATIENT_ID"]) == ("3", PID3) and (dos["ID_ENTIDAD"], dos["PATIENT_ID"]) == ("5", PID5)
    assert "otro destino" in dos["RESUMEN"] and "Juan" not in dos["RESUMEN"]


@con_bases
def test_traslado_aplicado_queda_anotado_aunque_el_item_se_rechace(pedir, rce):  # noqa: F811
    """Como en Diego, un traslado sin pid mueve al paciente y después se rechaza (su cama de origen quedó vacía)."""
    r = _sinc(pedir, paraRce=[{"id": "ev-tras-01", "tipo": "EVENTO", "evento": "TRASLADO", "cama": 5, "autor": ANA,
                               "horaToma": "2026-07-01 09:54", "datos": {"desde": "5", "hasta": "9"}}])
    assert r["rce"]["rechazados"] == 1 and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "9")["PATIENT_ID"] == PID5
    (f,) = lineas("KAPTUS_ENLACE")
    assert (f["ID_ENTIDAD"], f["PATIENT_ID"]) == ("9", PID5) and "1 TRASLADO" in f["RESUMEN"]


# --- Sin identidad ni texto clínico ----------------------------------------------------------------------------------

@con_bases
def test_nada_de_lo_que_escribe_el_telefono_llega_a_la_bitacora(pedir, rce):  # noqa: F811
    malo = "Rosa Inventada 12.345.678-5"
    item = control("ctl-ide-0001", datos={"KAP_OBS": "dolor torácico inventado"}, pid=malo, autor=malo, firma=malo)
    raro = {"id": malo, "tipo": malo, "evento": malo, "cama": malo, "horaToma": malo, "autor": malo, "pid": malo}
    _sinc(pedir, rutAutor=malo, paraRce=[item, raro],
          controles=[{"id": malo, "episodioId": malo, "rutAutor": malo, "comentario": "dolor torácico inventado"},
                     {"id": "12345678-5", "episodioId": "ep-a", "rutAutor": "12345678-5"}])
    todo = json.dumps(filas("MOVIL_AUDITORIA") + repo.leer("AUDIT_LOG"), ensure_ascii=False)
    assert len(filas("MOVIL_AUDITORIA")) >= 3
    for x in ("Rosa", "12.345", "12345678", "torácico"):
        assert x not in todo


@con_bases
def test_lo_perdido_no_copia_el_registro_y_dice_de_quien_era(pedir, rce, monkeypatch):  # noqa: F811
    monkeypatch.setattr(kaptus_lote, "desde_servidor", lambda *a, **k: None)
    _sinc(pedir, paraRce=[control(f"ctl-per-{i:04d}", pid=PID3, datos={"KAP_OBS": "dolor inventado"}) for i in range(200)])
    _sinc(pedir, ahora=RCE_AHORA + timedelta(minutes=1), paraRce=[control(f"ctl-pes-{i:04d}", pid=PID3) for i in range(200)])
    _sinc(pedir, ahora=RCE_AHORA + timedelta(days=8))
    detalles = [d for _, d in movil("rce_perdido")]
    listas = [auditoria_admin.lista_de(d) for d in detalles]
    assert cola() == [] and len(listas) == 2 and sum(len(x) for x in listas) == 400 and "dolor" not in "".join(detalles)
    assert max(len(d) for d in detalles) < 45_000
    assert listas[0][0] == {"id": "ctl-per-0000", "cama": "3", "tipo": "CONTROL", "evento": "", "hora": "2026-07-01 09:55",
                            "firma": "", "pid": PID3, "autor": "declarado:" + ANA}


@con_bases
def test_lo_perdido_no_sale_de_la_cola_sin_su_linea(pedir, rce, monkeypatch):  # noqa: F811
    monkeypatch.setattr(kaptus_lote, "desde_servidor", lambda *a, **k: None)
    _sinc(pedir, paraRce=[control("ctl-per-9999")])
    with bitacora_rota(("MOVIL_AUDITORIA",)):
        _sinc(pedir, ahora=RCE_AHORA + timedelta(days=8))
    assert cola() == ["ctl-per-9999"]
    _sinc(pedir, ahora=RCE_AHORA + timedelta(days=8))
    assert cola() == [] and len(movil("rce_perdido")) == 1


@con_bases
def test_un_rechazo_dice_de_quien_y_de_que_paciente(pedir, sesion):
    _sinc(pedir, sesion=sesion(ANA), paraRce=[control("ctl-rch-0001", pid="pid-que-no-esta")])
    ((usuario, detalle),) = movil("rce_rechazo")
    (x,) = json.loads(detalle)
    assert usuario == ANA == x["autor"] and x["pid"] == "pid-que-no-esta" and "subio" not in x


# --- Cuántas líneas --------------------------------------------------------------------------------------------------

@con_bases
def test_un_lote_de_un_paciente_deja_una_linea_por_bitacora_y_un_reenvio_ninguna_de_mas(pedir, rce):  # noqa: F811
    lote = {"controles": [{"id": f"c-{i}", "episodioId": "ep-a", "rutAutor": ANA} for i in range(50)],
            "paraRce": [control(f"ctl-cin-{i:04d}") for i in range(50)]}
    _sinc(pedir, **lote)
    (f,), (m,) = lineas("KAPTUS_ENLACE"), movil()
    assert "50 CONTROL" in f["RESUMEN"] and "50 control" in m[1] and "ctl-cin-0049" in f["RESUMEN"]
    _sinc(pedir, **lote)   # nada cambió: solo la línea de siempre de la entrega, sin paciente
    assert len(movil()) == 1 and lineas("KAPTUS_REGISTROS") == []
    assert (lineas("KAPTUS_ENLACE")[1]["PATIENT_ID"] if "PATIENT_ID" in lineas("KAPTUS_ENLACE")[1] else "") == ""


@con_bases
def test_un_relleno_de_muchos_pacientes_tiene_tope_de_lineas_y_no_pierde_a_nadie(pedir, rce):  # noqa: F811
    _sinc(pedir, controles=[{"id": f"c-{i}", "episodioId": f"ep-{i:03d}", "rutAutor": ANA} for i in range(200)],
          eventos=[{"id": f"e-{i}", "episodioId": f"ep-{i:03d}", "rutAutor": BRUNO} for i in range(200)])
    todas = movil()
    assert len(todas) == autoria.MAX_LINEAS
    texto = " ".join(d for _, d in todas)
    assert all(f"ep-{i:03d}" in texto for i in range(200)) and BRUNO in todas[-1][1] and ANA in todas[-1][1]


@con_bases
def test_una_lista_enorme_de_ids_cabe_en_una_celda_de_la_planilla():
    texto = autoria.lista_de_ids(["x" * 100] * 800)
    assert len(texto) < 45_000 and texto.endswith(" más")


# --- Lo que baja `leer` ----------------------------------------------------------------------------------------------

def _correccion():
    repo.insertar("MOVIL_EVENTOS", {"id": "ev-baj-0001", "episodioId": f"rce-{PID3}", "registradoEn": "", "json": "{}"})
    repo.insertar("KAPTUS_EVENTOS", {
        "ID_EVENTO": "corr-inv-1", "CODIGO": "CORRECCION", "FIRMA": "APF", "ESTADO": "anulado", "PATIENT_ID": PID3,
        "RECIBIDO_EN": "2026-07-01 09:58:00",
        "DATOS_JSON": json.dumps({"origen": "RCE", "corrige": "ev-baj-0001", "en": "2026-07-01 09:40", "motivo": "x"})})


@con_bases
def test_una_correccion_del_rce_baja_con_su_linea_o_no_baja(pedir, rce, leer):  # noqa: F811
    from django.core.cache import cache

    from movil.pruebas.conftest import LLAVE_APP
    cache.clear()
    _correccion()
    with bitacora_rota():
        r = leer(ahora=RCE_AHORA, token=LLAVE_APP)
    assert r["ok"] is True and [e.get("id") for e in r["eventos"]] == [None]   # la lectura sigue; la corrección espera
    r = leer(ahora=RCE_AHORA + timedelta(minutes=2), token=LLAVE_APP)
    assert r["eventos"][1]["id"] == "corr-rce-corr-inv-1"
    ((usuario, detalle),) = movil(rastro.CORRECCIONES)
    assert usuario == "rce:APF" and f"paciente {PID3}" in detalle and "corr-rce-corr-inv-1" in detalle
    leer(ahora=RCE_AHORA + timedelta(minutes=4), token=LLAVE_APP)
    assert len(movil(rastro.CORRECCIONES)) == 1


# --- La pantalla de administración -----------------------------------------------------------------------------------

@con_bases
def test_las_lineas_de_rutina_no_desplazan_a_las_demas(rce, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pases, "sesion_admin", lambda pase, ahora: {"correo": ANA})
    monkeypatch.setattr(auditoria_admin, "MAX_FILAS", 3)
    monkeypatch.setattr(auditoria_admin, "MAX_REGISTRO", 5)
    poner = lambda accion, n: [repo.insertar("MOVIL_AUDITORIA", {  # noqa: E731
        "registradoEn": "2026-07-01T13:00:00.000Z", "usuario": ANA, "accion": accion, "detalle": f"{accion} {i}"})
        for i in range(n)]
    poner("login_fallido", 2)
    poner(rastro.GUARDADOS, 20)
    r = auditoria_admin.leer("x", RCE_AHORA)
    assert len(r["claves"]) == 2
    acciones = [f["accion"] for f in r["registro"]]
    assert len(acciones) == 5 and acciones.count("login_fallido") == 2 and acciones.count(rastro.GUARDADOS) == 2


# --- Casos sueltos ---------------------------------------------------------------------------------------------------

@con_bases
def test_definir_con_codigo_sin_bitacora_no_cambia_la_clave_ni_gasta_el_codigo(rce, settings, monkeypatch):  # noqa: F811
    from django.contrib.auth.hashers import make_password
    settings.MOVIL_CODIGO_CORREO = True
    settings.MOVIL_SIN_LLAVE = True
    CodigoCorreo.objects.create(correo=ANA, estado=CodigoCorreo.ENVIADO, pedido_en=RCE_AHORA,
                                codigo_hash=make_password(codigo._con_pimienta("12345678")),
                                vence=RCE_AHORA + timedelta(minutes=30))
    cuerpo = {"correo": ANA, "codigo": "12345678", "pinNuevo": "clave-inventada-1"}
    with bitacora_rota():
        assert codigo.definir_con_codigo(cuerpo, RCE_AHORA) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert not Credencial.objects.filter(correo=ANA).exclude(pin_hash="").exists()
    assert CodigoCorreo.objects.get().estado == CodigoCorreo.ENVIADO
    real, cierres = transaction.Atomic.__exit__, []

    def cerrar(self, *args):
        cierres.append(self.using or "default")
        return real(self, *args)

    monkeypatch.setattr(transaction.Atomic, "__exit__", cerrar)
    assert codigo.definir_con_codigo(cuerpo, RCE_AHORA) == {"ok": True}
    assert ALIAS in cierres and cierres[-1] == "default"   # la línea se confirma antes que la clave
    assert movil("pin_definido") == [(ANA, "codigo")]


@con_bases
def test_referencia_dice_de_que_episodios(rce, pedir):  # noqa: F811
    from movil.pruebas.conftest import LLAVE_ESTACION
    bloque = "v1.QUJD.REVG"
    pedir({"accion": "guardarReferencia", "referencias": [{"episodioId": "ep-a", "dato": bloque}]}, token=LLAVE_ESTACION)
    pedir({"accion": "purgarReferencia", "episodioIds": ["ep-a"], "correo": ANA}, token=LLAVE_ESTACION)
    assert movil("referencia_guardada") == [("estacion", "1 · ids: ep-a")]
    assert movil("referencia_purgada") == [("declarado:" + ANA, "1 · ids: ep-a")]


# --- Apartar ítems malos (última revisión del PR #128) ---------------------------------------------------------------

@con_bases
def test_el_alta_directa_aparta_a_lo_mas_dos_bajo_el_mismo_candado(pedir, rce, revienta, monkeypatch):  # noqa: F811
    """Cada ítem malo cuesta varios ensayos del lote entero, y el alta directa los haría todos con el candado tomado."""
    real, corridas = kaptus_lote._lote, []
    monkeypatch.setattr(kaptus_lote, "_lote", lambda lista, ahora: corridas.append(1) or real(lista, ahora=ahora))
    directa = {"accion": "egresoRce", "correo": ANA, "cama": 3, "pid": PID3, "destino": "Medicina"}

    def encolar(malos):
        PendienteRce.objects.using(ALIAS).all().delete()
        enlace.encolar([control(f"ctl-malo-{malos}{i:02d}") for i in range(malos)]
                       + [control(f"ctl-sano-{malos}{i:02d}") for i in range(20)], RCE_AHORA)
        corridas.clear()

    encolar(6)
    assert pedir(directa, ahora=RCE_AHORA) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert len(corridas) <= 1 + kaptus_lote.MAX_APARTADOS_DENTRO * 6 and len(cola()) == 26
    encolar(2)
    assert pedir(directa, ahora=RCE_AHORA) == {"ok": True, "estado": "egresado"} and cola() == []


@con_bases
def test_un_item_que_solo_falla_acompanado_no_se_condena(pedir, rce, monkeypatch):  # noqa: F811
    """Guarda `if _revienta([m])`: solo, el ítem entra. No se rechaza: sigue esperando y entra en la próxima."""
    real = kaptus_lote._uno

    def uno(it, **kw):
        if it["id"] == "ctl-par-0002" and kw["recibidos"]:
            raise ValueError("solo falla con otro antes")
        return real(it, **kw)

    monkeypatch.setattr(kaptus_lote, "_uno", uno)
    r = _sinc(pedir, paraRce=[control("ctl-par-0001"), control("ctl-par-0002")])
    assert r["rce"]["rechazados"] == 0 and r["rce"]["enEspera"] == 1 and cola() == ["ctl-par-0002"]
    assert movil("rce_rechazo") == []
    _sinc(pedir)
    assert cola() == [] and len(repo.leer("KAPTUS_CONTROLES")) == 2


@con_bases
def test_si_de_lo_demas_no_entra_nada_no_se_aparta_al_que_falla(pedir, rce, revienta):  # noqa: F811
    """Guarda `if not r["recibidos"]`: todo lo demás se rechazó, así que nada prueba que el servidor esté sano."""
    r = _sinc(pedir, paraRce=[control("ctl-malo-0900"), control("ctl-vac-0001", cama=7)])
    assert r["rce"]["estado"] == "en_espera" and cola() == ["ctl-malo-0900", "ctl-vac-0001"]
    assert movil("rce_rechazo") == []


# --- Revisión del PR #129 --------------------------------------------------------------------------------------------

UUID = "3f2b8c1e-12ab-4c3d-9e8f-123456789012"
RUTS = ("12345678-5", "12.345.678-5", "9876543-K", "9.876.543-k", "123456785")


@con_bases
@pytest.mark.solo_ids_de_la_app
@pytest.mark.parametrize("id_", [
    UUID, f"{UUID}#12", f"rce-{UUID}", f"rce-{UUID}#3", f"alta-{UUID}", f"alta-rce-{UUID}", f"auto-eq-{UUID}", f"{UUID}-sed",
    f"{UUID}-dva", f"{UUID}-bnm", f"rce-f-{UUID}-HME-2026-07-01", f"rce-f-rce-{UUID}-TRACHCARE-2026-07-01",
    "id-mi4k2z9x-0f3k9a2b", "alta-id-mi4k2z9x-0f3k9a2b", "corr-rce-corrmi4k2z9xab12", "ajus-rce-anulmi4k2z9x9"])
def test_los_ids_que_genera_la_app_pasan_enteros(id_):
    assert autoria.id_seguro(id_) == id_


@con_bases
@pytest.mark.solo_ids_de_la_app
@pytest.mark.parametrize("id_", [f"{a}{r}{b}" for r in RUTS for a, b in (("", ""), ("c-", ""), ("alta-", ""), ("id-", "-ab"),
                                                                        (f"{UUID}-", ""), ("ep", "#1"))]
                         + ["RosaInventada", "rosa-inventada", "ctl-aut-0001", f"rosa-{UUID}", f"{UUID}-rosa"])
def test_un_id_con_un_rut_o_que_la_app_no_genera_no_se_copia(id_):
    assert autoria.id_seguro(id_) == autoria.ID_ILEGIBLE and autoria.pid_seguro(id_) == ""


@con_bases
@pytest.mark.parametrize("rut", RUTS)
def test_un_rut_en_cualquier_campo_de_un_rechazo_no_llega_a_la_linea(pedir, rce, rut):  # noqa: F811
    _sinc(pedir, paraRce=[{"id": f"c-{rut}", "tipo": rut, "evento": rut, "cama": 99, "horaToma": rut, "autor": ANA,
                           "pid": f"p-{rut}"},
                          control("ctl-hor-0001", hora=f"2026-07-01 {rut}"),
                          {**control("ctl-evt-0001"), "tipo": "EVENTO", "evento": "ROSA_INVENTADA"}],
          controles=[{"id": f"c-{rut}", "episodioId": f"ep-{rut}", "rutAutor": ANA}])
    todo = json.dumps(filas("MOVIL_AUDITORIA") + repo.leer("AUDIT_LOG"), ensure_ascii=False)
    assert rut not in todo and "ROSA" not in todo and "2026-07-01 1" not in todo.replace("2026-07-01 10:00:00", "")
    eventos = [x["evento"] for _, d in movil("rce_rechazo") for x in json.loads(d)]
    assert eventos == ["desconocido", "", "desconocido"]


@con_bases
def test_un_equipo_fuera_del_inventario_no_copia_su_nombre(pedir, rce):  # noqa: F811
    raro = "a» Rosa Inventada"
    _sinc(pedir, paraRce=[control("ctl-equ-0900", equipos=[{"equipo": raro, "enUso": True}])])
    r = pedir({"accion": "ubicarEquipos", "correo": ANA, "movimientos": [{"equipo": raro, "tipo": "BODEGA"}]}, ahora=RCE_AHORA)
    assert "Rosa" in r["avisos"][0]   # al teléfono se le sigue diciendo cuál
    textos = [lineas(a)[0]["RESUMEN"] for a in ("KAPTUS_ENLACE", "KAPTUS_UBICAR")]
    assert all("Rosa" not in t and "un equipo que no está en el inventario del RCE" in t for t in textos)
    assert "Cama 3: un equipo" in textos[0]


@con_bases
def test_el_total_de_varios_autores_lo_dice(pedir, rce):  # noqa: F811
    _sinc(pedir, paraRce=[control("ctl-var-0001"), control("ctl-var-0002", cama=5, autor=BRUNO)])
    (f,) = lineas("KAPTUS_ENLACE")
    assert f["USUARIO_EMAIL"] == autoria.VARIOS and "autor: varios autores" in f["RESUMEN"] and "no declarado" not in str(f)


@con_bases
def test_en_la_linea_que_junta_a_muchos_estan_todos_los_pacientes_y_cabe():
    pids = [f"{i:08x}-12ab-4c3d-9e8f-123456789012" for i in range(800)]
    grupos = [autoria.Grupo(autor="x" * 60 + "@inventado.test", pid=p, cama="12", tipos={"control": 1}) for p in pids]
    texto = autoria.resumen_de_varios(grupos)
    assert all(p in texto for p in pids) and len(texto) < 45_000
    assert "x@inventado.test" in texto   # y el detalle de los que alcanzan


@con_bases
@pytest.mark.solo_ids_de_la_app
def test_el_id_de_un_episodio_trae_la_hora_en_milisegundos():
    """`filaDeEpisodio(e, t.getTime(), t)` (src/datos/repositorio.ts): «<episodio>#<13 cifras>»."""
    for base in ("3f2504e0-4f89-41d3-9a0c-0305e82c3301", "rce-3f2504e0-4f89-41d3-9a0c-0305e82c3301"):
        assert autoria.id_seguro(f"{base}#1797112754312") == f"{base}#1797112754312"
    assert autoria.id_seguro("3f2504e0-4f89-41d3-9a0c-0305e82c3301#123456785") == autoria.ID_ILEGIBLE   # un RUT tras el #


# --- Las lecturas del censo (Tarea 7 del plan TENS en RCE Kaptus) ----------------------------------------------------

TENS = "tens.uno@inventado.test"


@pytest.fixture
def con_tens(dotacion):
    repo.insertar("MOVIL_USUARIOS", {"correo": " Tens.Uno@Inventado.test ", "nombre": "Tens Uno Inventada",
                                     "turno": "", "rol": " tens "})


def _rce_de_historias():
    from rce.pruebas.test_logica_camas import sembrar
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE", "KAPTUS_NOMBRES_CELULAR": "TRUE"})


def _historias_en_audit() -> list:
    return [(f["USUARIO_EMAIL"], f["FIRMA"], f["ENTIDAD"]) for f in lineas("KAPTUS_HISTORIAS")]


@con_bases
def test_historias_anota_la_sesion(pedir, con_tens, settings):
    """Una sesión TENS lee el censo: la línea de AUDIT_LOG lleva su correo, no «pulse»."""
    from movil.pruebas.conftest import AHORA
    settings.MOVIL_EXIGIR_SESION = True
    _rce_de_historias()
    s, _ = ingreso.abrir_sesion(TENS, AHORA)
    assert pedir({"accion": "historias", "sesion": s, "camas": [3, 5]})["ok"] is True
    assert _historias_en_audit() == [(TENS, "KAPTUS", "PULSE")]


@con_bases
def test_historias_declarado(pedir, settings):
    """Sin sesión (no exigida), el correo que declara el teléfono va marcado como declarado."""
    settings.MOVIL_EXIGIR_SESION = False
    _rce_de_historias()
    assert pedir({"accion": "historias", "correo": " Ana.Prueba@Inventado.test ", "camas": [3]})["ok"] is True
    assert _historias_en_audit() == [(autoria.DECLARADO + ANA, "KAPTUS", "PULSE")]


@con_bases
def test_historias_sin_correo_sigue_pulse(pedir, settings):
    """Un teléfono sin sesión ni correo declarado: nadie a quien nombrar."""
    settings.MOVIL_EXIGIR_SESION = False
    _rce_de_historias()
    assert pedir({"accion": "historias", "correo": "no es un correo 12.345.678-5", "camas": [3]})["ok"] is True
    assert _historias_en_audit() == [("pulse", "KAPTUS", "PULSE")]


@con_bases
def test_historias_correo_con_forma_de_rut_sigue_pulse(pedir, settings):
    """M1 (revisión de la Etapa 2): lo que tiene forma de RUT no cuenta como correo, aunque lleve `@`: no llega a
    AUDIT_LOG como `declarado:`."""
    settings.MOVIL_EXIGIR_SESION = False
    _rce_de_historias()
    assert pedir({"accion": "historias", "correo": "12.345.678-5@x", "camas": [3]})["ok"] is True
    assert _historias_en_audit() == [("pulse", "KAPTUS", "PULSE")]


@con_bases
def test_correo_con_forma_de_rut_no_es_correo():
    for rut in ("12.345.678-5@x", "12345678-5@inventado.test", "ana.12.345.678-k@inventado.test"):
        assert autoria.correo(rut) == "", rut
    assert autoria.correo(" Ana.Prueba@Inventado.test ") == "ana.prueba@inventado.test"
