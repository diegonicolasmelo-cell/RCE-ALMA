"""Pruebas de rce.logica.kaptus_lote: el lote `desdeKaptus` del enlace Kaptus → RCE (svc_kaptus.gs de Diego) y las
lecturas de la sábana. Una prueba por regla. Las funciones de camas y equipos (las porta otro módulo) se reemplazan
aquí con dobles que registran cada llamada; la reproducción de los escenarios grabados está en
`test_logica_kaptus_lote_paridad.py`. Todo inventado (`@inventado.test`)."""
import json
from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from rce.logica import autoria, candado, kaptus_lote as kl, repo
from rce.pruebas.conftest import con_base

SCL = ZoneInfo("America/Santiago")
AHORA = datetime(2026, 7, 1, 10, 0, tzinfo=SCL)
PID3, PID5 = "pid-inventado-0003", "pid-inventado-0005"
ANA, BRUNO, ZOE = "ana.prueba@inventado.test", "bruno.ensayo@inventado.test", "zoe.quinta@inventado.test"


# ---------------------------------------------------------------------------
# Siembra y dobles
# ---------------------------------------------------------------------------

def _sembrar(camas=14):
    repo.insertar("CONFIG", {"CLAVE": "NUM_CAMAS", "VALOR": "12"})
    for n in range(1, camas + 1):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(n), "OCUPADA": False})
    for k in ({"FIRMA": "APF", "NOMBRE": "Ana Prueba Ficticia", "EMAIL": ANA, "ACTIVO": True},
              {"FIRMA": "BES", "NOMBRE": "Bruno Ensayo Simulado", "EMAIL": "", "ACTIVO": True},
              {"FIRMA": "ZZQ", "NOMBRE": "Zoe Quinta Ficticia", "EMAIL": ZOE, "ACTIVO": True}):
        repo.insertar("KINESIOLOGOS", k)
    ocupar(3, PID3, VIA_AEREA="TOT", SOPORTE="VM", MODO="VC-AC", TOT_NUMERO="7.5", TOT_CM_LABIO="22",
           FECHA_INGRESO="2026-06-28", TS_INGRESO="2026-06-28 15:00", FECHA_INICIO_VA="2026-06-28",
           TS_INICIO_VA="2026-06-28 15:00", FECHA_INICIO_SOPORTE="2026-06-28", TS_INICIO_SOPORTE="2026-06-28 15:00")
    ocupar(5, PID5, VIA_AEREA="Natural", SOPORTE="CNAF", MODO="Alto flujo", FECHA_INGRESO="2026-07-01",
           TS_INGRESO="2026-07-01 08:00", FECHA_INICIO_SOPORTE="2026-07-01", TS_INICIO_SOPORTE="2026-07-01 08:00")


def ocupar(n, pid, **celdas):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", str(n), {"OCUPADA": True, "PATIENT_ID": pid, **celdas})


def cama(n):
    return repo.buscar("CAMAS_ESTADO", "ID_CAMA", str(n))


class Dobles:
    """Lo que el lote pide a camas.py y equipos.py: registra cada llamada y hace lo mínimo sobre las hojas."""

    def __init__(self):
        self.llamadas = []
        self.respuesta_mover = None
        self.respuesta_lote = {"ok": True, "data": {}}
        self.falla_check = False
        self.camas = SimpleNamespace(mover_a_cama_vacia=self.mover_a_cama_vacia,
                                     dar_alta_paciente=self.dar_alta_paciente)
        self.equipos = SimpleNamespace(mover_ventiladores_lote=self.mover_ventiladores_lote,
                                       vm_categoria=lambda v: v.get("CATEGORIA", ""),
                                       equipo_filtro_fecha=self.equipo_filtro_fecha, equipo_check=self.equipo_check)

    def de(self, nombre):
        return [tuple(args) for n, *args in self.llamadas if n == nombre]

    def mover_a_cama_vacia(self, desde, hasta, ctx, *, ahora):
        self.llamadas.append(("mover_a_cama_vacia", desde, hasta, ctx))
        if self.respuesta_mover is not None:
            return self.respuesta_mover
        origen = cama(desde)
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", hasta),
                           {**origen, "ID_CAMA": hasta})
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", desde),
                           {"ID_CAMA": desde, "OCUPADA": False})
        return {"ok": True, "data": {}}

    def dar_alta_paciente(self, datos, ctx, *, ahora):
        self.llamadas.append(("dar_alta_paciente", datos, ctx))
        repo.escribir_fila("CAMAS_ESTADO", repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", datos["idCama"]),
                           {"ID_CAMA": datos["idCama"], "OCUPADA": False})
        return {"ok": True, "data": {}}

    def mover_ventiladores_lote(self, datos, ctx, *, ahora):
        self.llamadas.append(("mover_ventiladores_lote", datos, ctx))
        return self.respuesta_lote

    def equipo_filtro_fecha(self, datos, ctx, *, ahora):
        self.llamadas.append(("equipo_filtro_fecha", datos, ctx))
        return {"ok": True, "data": {}}

    def equipo_check(self, datos, ctx, *, ahora):
        self.llamadas.append(("equipo_check", datos, ctx))
        if self.falla_check:
            raise ValueError("cama de prueba")
        return {"ok": True, "data": {}}


@pytest.fixture
def dobles(monkeypatch):
    d = Dobles()
    monkeypatch.setattr(kl, "_camas", lambda: d.camas)
    monkeypatch.setattr(kl, "_equipos", lambda: d.equipos)
    return d


@pytest.fixture
def base(db, dobles):
    _sembrar()
    return dobles


def ctl(id_, cama_=3, hora="2026-07-01 09:55", autor=ANA, **kw):
    return {"id": id_, "tipo": "CONTROL", "cama": cama_, "horaToma": hora, "autor": autor, **kw}


def ev(id_, evento, cama_=3, hora="2026-07-01 09:55", autor=ANA, **kw):
    return {"id": id_, "tipo": "EVENTO", "evento": evento, "cama": cama_, "horaToma": hora, "autor": autor, **kw}


def correr(*items, ahora=AHORA):
    return kl.desde_servidor(list(items), ahora=ahora)


def controles():
    return {f["ID_CONTROL"]: f for f in repo.leer("KAPTUS_CONTROLES")}


def eventos():
    return {f["ID_EVENTO"]: f for f in repo.leer("KAPTUS_EVENTOS")}


def auditorias(accion):
    """Sin lo que Django agrega a la línea (quién y de qué paciente: movil/pruebas/test_bitacora_autor.py)."""
    return [f["RESUMEN"].split(autoria.CORTE)[0] for f in repo.leer("AUDIT_LOG") if f.get("ACCION") == accion]


# ---------------------------------------------------------------------------
# Lista
# ---------------------------------------------------------------------------

@con_base
def test_lista_vacia_o_ausente_sirve_para_probar_el_enlace(base):
    listo = {"ok": True, "recibidos": [], "rechazados": [], "enlace": "listo"}
    assert kl.desde_servidor([], ahora=AHORA) == listo
    assert kl.desde_servidor(None, ahora=AHORA) == listo
    assert auditorias("KAPTUS_ENLACE") == []


@con_base
def test_lista_que_no_es_lista_o_demasiado_larga(base):
    assert kl.desde_servidor({"id": "x"}, ahora=AHORA) == {"ok": False, "error": "PETICION_INVALIDA"}
    assert kl.desde_servidor("abc", ahora=AHORA) == {"ok": False, "error": "PETICION_INVALIDA"}
    muchos = [ctl(f"ctl-dem-{i:04d}") for i in range(201)]
    assert kl.desde_servidor(muchos, ahora=AHORA) == {"ok": False, "error": "DEMASIADOS"}
    assert kl.desde_servidor(muchos[:200], ahora=AHORA)["ok"] is True


# ---------------------------------------------------------------------------
# Validación de cada ítem
# ---------------------------------------------------------------------------

@con_base
def test_rechazos_por_item_en_orden_y_con_motivo(base):
    r = correr(
        ctl("x1"),
        ctl("ctl-val-0002", cama_=15),
        ctl("ctl-val-0003", cama_=0),
        ctl("ctl-val-0004", hora="2026-07-01 9:55"),
        ctl("ctl-val-0005", hora="2026-07-01 10:11"),
        ctl("ctl-val-0006", cama_=4),
        ctl("ctl-val-0007", cama_=5, hora="2026-07-01 07:59"),
        ev("ev-val-0008", "BAILE"),
        {"id": "ev-val-0009", "tipo": "OTRO", "cama": 3, "horaToma": "2026-07-01 09:55"},
        ctl("ctl-val-0010", pid="pid-que-ya-no-esta"),
        None,
        ctl("ctl-val-0012", hora="2026-07-01 09:55\n"),
    )
    assert r["recibidos"] == []
    assert r["rechazados"] == [
        {"id": "x1", "motivo": "ID_INVALIDO"}, {"id": "ctl-val-0002", "motivo": "CAMA_INVALIDA"},
        {"id": "ctl-val-0003", "motivo": "CAMA_INVALIDA"}, {"id": "ctl-val-0004", "motivo": "HORA_INVALIDA"},
        {"id": "ctl-val-0005", "motivo": "HORA_FUTURA"}, {"id": "ctl-val-0006", "motivo": "CAMA_VACIA"},
        {"id": "ctl-val-0007", "motivo": "ANTES_DEL_INGRESO"}, {"id": "ev-val-0008", "motivo": "EVENTO_DESCONOCIDO"},
        {"id": "ev-val-0009", "motivo": "TIPO_INVALIDO"}, {"id": "ctl-val-0010", "motivo": "PACIENTE_YA_NO_ESTA"},
        {"id": "", "motivo": "ID_INVALIDO"}, {"id": "ctl-val-0012", "motivo": "HORA_INVALIDA"},
    ]
    assert controles() == {} and eventos() == {}
    assert auditorias("KAPTUS_ENLACE") == ["0 recibidos, 12 rechazados"]


@con_base
def test_hora_futura_tolera_diez_minutos_inclusive_y_camas_de_prueba(base):
    ocupar(14, "pid-inventado-0014")
    r = correr(ctl("ctl-fut-0001", hora="2026-07-01 10:10"), ctl("ctl-fut-0002", cama_=14, hora="2026-07-01 09:00"))
    assert r["recibidos"] == ["ctl-fut-0001", "ctl-fut-0002"] and r["rechazados"] == []


@con_base
def test_tipo_invalido_se_ve_despues_del_episodio(base):
    """El tipo se mira al final: en una cama vacía un tipo raro da CAMA_VACIA (como en Diego)."""
    r = correr({"id": "ev-tip-0001", "tipo": "OTRO", "cama": 4, "horaToma": "2026-07-01 09:55"})
    assert r["rechazados"] == [{"id": "ev-tip-0001", "motivo": "CAMA_VACIA"}]


@con_base
def test_cama_con_ocupada_falso_en_texto_esta_vacia(base):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "6", {"OCUPADA": "FALSE", "PATIENT_ID": "pid-inventado-0006"})
    assert correr(ctl("ctl-ocu-0001", cama_=6))["rechazados"] == [{"id": "ctl-ocu-0001", "motivo": "CAMA_VACIA"}]


@con_base
def test_pid_del_celular_manda_sobre_la_cama(base):
    r = correr(ctl("ctl-pid-0001", cama_=3, hora="2026-07-01 09:58", pid=PID5))
    assert r["recibidos"] == ["ctl-pid-0001"]
    fila = controles()["ctl-pid-0001"]
    assert (fila["ID_CAMA"], fila["PATIENT_ID"]) == ("5", PID5)


@con_base
def test_pid_igual_al_de_la_cama_no_busca_otra(base):
    correr(ctl("ctl-pid-0002", pid=PID3))
    assert controles()["ctl-pid-0002"]["ID_CAMA"] == "3"


# ---------------------------------------------------------------------------
# Idempotencia y turno
# ---------------------------------------------------------------------------

@con_base
def test_reenvio_con_mismo_id_confirma_y_no_reescribe(base):
    correr(ctl("ctl-rep-0001", datos={"KAP_FC": 80}), ev("ev-rep-0001", "KTM"))
    r = correr(ctl("ctl-rep-0001", cama_=99, datos={"KAP_FC": 120}), ev("ev-rep-0001", "BAILE", cama_=99))
    assert r == {"ok": True, "recibidos": ["ctl-rep-0001", "ev-rep-0001"], "rechazados": [], "avisosEquipos": []}
    assert controles()["ctl-rep-0001"]["DATOS_JSON"] == '{"KAP_FC":80}'
    assert eventos()["ev-rep-0001"]["CODIGO"] == "KTM"


@con_base
def test_mismo_id_dos_veces_en_un_lote_se_reescribe(base):
    """`vistos` se calcula al empezar: dentro del mismo lote el segundo reescribe al primero (Diego)."""
    r = correr(ctl("ctl-dob-0001", datos={"KAP_FC": 80}), ctl("ctl-dob-0001", datos={"KAP_FC": 81}))
    assert r["recibidos"] == ["ctl-dob-0001", "ctl-dob-0001"]
    assert list(controles()) == ["ctl-dob-0001"]
    assert controles()["ctl-dob-0001"]["DATOS_JSON"] == '{"KAP_FC":81}'


@con_base
def test_turno_logico_con_la_madrugada(base):
    madrugada = datetime(2026, 7, 2, 9, 30, tzinfo=SCL)
    correr(ctl("ctl-tur-0001", hora="2026-07-02 02:30"), ctl("ctl-tur-0002", hora="2026-07-01 21:30"),
           ctl("ctl-tur-0003", hora="2026-07-02 08:59"), ctl("ctl-tur-0004", hora="2026-07-02 09:00"),
           ctl("ctl-tur-0005", hora="2026-07-01 20:59"), ahora=madrugada)
    claves = {k: (f["FECHA"], f["TURNO"], f["TURNO_KEY"]) for k, f in controles().items()}
    assert claves == {
        "ctl-tur-0001": ("2026-07-01", "Noche", "2026-07-01-Noche"),
        "ctl-tur-0002": ("2026-07-01", "Noche", "2026-07-01-Noche"),
        "ctl-tur-0003": ("2026-07-01", "Noche", "2026-07-01-Noche"),
        "ctl-tur-0004": ("2026-07-02", "Dia", "2026-07-02-Dia"),
        "ctl-tur-0005": ("2026-07-01", "Dia", "2026-07-01-Dia"),
    }
    assert {f["RECIBIDO_EN"] for f in controles().values()} == {"2026-07-02 09:30"}


# ---------------------------------------------------------------------------
# CONTROL
# ---------------------------------------------------------------------------

@con_base
def test_control_guarda_la_fila_completa(base):
    correr(ctl("ctl-fil-0001", datos={"KAP_FC": 98}, eventos=[{"tipo": "prono", "hora": "09:40"}]))
    assert controles()["ctl-fil-0001"] == {
        "ID_CONTROL": "ctl-fil-0001", "ID_CAMA": "3", "PATIENT_ID": PID3, "FECHA": "2026-07-01", "TURNO": "Dia",
        "TURNO_KEY": "2026-07-01-Dia", "HORA_TOMA": "2026-07-01 09:55", "FIRMA": "APF", "ESTADO": "vigente",
        "DATOS_JSON": '{"KAP_FC":98}', "EVENTOS_JSON": '[{"tipo":"PRONO","hora":"09:40"}]',
        "RECIBIDO_EN": "2026-07-01 10:00"}


def test_limpiar_datos_lista_rangos_rut_topes_y_orden():
    datos = {"KAP_OBS": "x" * 350, "VENT_VT": 26, "VENT_PEEP": 8, "VENT_FIO2": 40, "KAP_FC": 98.5,
             "VENT_MODO": "  PC-AC  ", "SED_FARMACOS": "rut 20.111.222-2", "CAMPO_QUE_NO_EXISTE": 5,
             "KAP_ASINCRONICO": False, "KAP_DVA_DETALLE": "d" * 250, "SED_TIPO": "s" * 90, "VENT_TI": 0.1,
             "VENT_FR": "", "VENT_PS": None, "KAP_PIC": {"a": 1}, "KAP_TOS": [1], "SED_SAS": 7, "VENT_EPAP": "   "}
    assert kl.limpiar_datos(datos) == {
        "VENT_MODO": "PC-AC", "VENT_PEEP": 8, "VENT_FIO2": 40, "SED_TIPO": "s" * 80, "SED_SAS": 7, "KAP_FC": 98.5,
        "KAP_DVA_DETALLE": "d" * 200, "KAP_ASINCRONICO": False, "KAP_OBS": "x" * 300}
    assert list(kl.limpiar_datos(datos)) == ["VENT_MODO", "VENT_PEEP", "VENT_FIO2", "SED_SAS", "SED_TIPO",
                                              "KAP_FC", "KAP_DVA_DETALLE", "KAP_ASINCRONICO", "KAP_OBS"]
    assert kl.limpiar_datos(None) == {} and kl.limpiar_datos("abc") == {} and kl.limpiar_datos([1]) == {}


def test_limpiar_eventos_del_control():
    evs = [{"tipo": "prono", "hora": "09:40"}, {"tipo": "BAILE", "hora": "09:41"}, {"tipo": "KTM", "hora": "9:5"},
           None, "PRONO", {"tipo": "EGRESO"}] + [{"tipo": "KTM", "hora": "10:00"}] * 10
    limpio = kl.limpiar_eventos(evs)
    assert limpio[:3] == [{"tipo": "PRONO", "hora": "09:40"}, {"tipo": "KTM", "hora": ""},
                          {"tipo": "EGRESO", "hora": ""}]
    assert len(limpio) == 3 + 4  # solo los 10 primeros de la lista
    assert kl.limpiar_eventos("x") == [] and kl.limpiar_eventos(None) == []


def test_rut_de_pulse():
    for texto in ("20.111.222-2", "rut 19.333.444-K", "x7.654.321-k", "20111222 - 2"):
        assert kl.PULSE_RE_RUT.search(texto), texto
    for texto in ("20111222-2a", "120.111.222-2", "20111222", "noradrenalina 0,1"):
        assert not kl.PULSE_RE_RUT.search(texto), texto


@con_base
def test_modo_del_control_pasa_a_la_cama_si_via_y_soporte_calzan(base):
    correr(ctl("ctl-mod-0001", datos={"VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "VENT_MODO": "PC-AC"}))
    assert cama(3)["MODO"] == "PC-AC"
    correr(ctl("ctl-mod-0002", datos={"VENT_VIA_AEREA": "TQT", "VENT_SOPORTE": "VM", "VENT_MODO": "SIMV"}),
           ctl("ctl-mod-0003", datos={"VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "VENT_MODO": "PSV"}, relleno=True),
           ctl("ctl-mod-0004", hora="2026-06-28 14:00",
               datos={"VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "VENT_MODO": "VIEJO"}))
    assert cama(3)["MODO"] == "PC-AC"
    assert set(controles()) == {"ctl-mod-0001", "ctl-mod-0002", "ctl-mod-0003"}  # 0004 es antes del ingreso


@con_base
def test_modo_no_pisa_lo_registrado_despues_y_se_corta_a_40(base):
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"TS_INICIO_SOPORTE": "2026-07-01 09:56"})
    correr(ctl("ctl-mod-0005", datos={"VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "VENT_MODO": "PC-AC"}))
    assert cama(3)["MODO"] == "VC-AC"
    correr(ctl("ctl-mod-0006", hora="2026-07-01 09:56",
               datos={"VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "VENT_MODO": "m" * 50}))
    assert cama(3)["MODO"] == "m" * 40


# ---------------------------------------------------------------------------
# Firma
# ---------------------------------------------------------------------------

@con_base
def test_firma_por_correo_por_iniciales_o_kaptus(base):
    correr(ev("ev-fir-0001", "KTM", autor=" ANA.Prueba@inventado.test "),
           ev("ev-fir-0002", "KTM", autor=BRUNO, firma="bes"),
           ev("ev-fir-0003", "KTM", autor="dario.sinrce@inventado.test", firma="DSF"),
           ev("ev-fir-0004", "KTM", autor="alguien.externo@inventado.test"),
           ev("ev-fir-0005", "KTM", autor=ZOE, firma="BES"))
    assert {k: f["FIRMA"] for k, f in eventos().items()} == {
        "ev-fir-0001": "APF", "ev-fir-0002": "BES", "ev-fir-0003": "KAPTUS", "ev-fir-0004": "KAPTUS",
        "ev-fir-0005": "ZZQ"}


# ---------------------------------------------------------------------------
# EVENTO
# ---------------------------------------------------------------------------

@con_base
def test_evento_guarda_la_fila_con_codigo_en_mayusculas(base):
    correr(ev("ev-gua-0001", "prono", hora="2026-07-01 09:40", datos={"texto": "Inicio de prono", "hora": "09:40"}))
    assert eventos()["ev-gua-0001"] == {
        "ID_EVENTO": "ev-gua-0001", "ID_CAMA": "3", "PATIENT_ID": PID3, "FECHA": "2026-07-01", "TURNO": "Dia",
        "TURNO_KEY": "2026-07-01-Dia", "HORA": "2026-07-01 09:40", "CODIGO": "PRONO", "FIRMA": "APF",
        "ESTADO": "vigente", "DATOS_JSON": '{"texto":"Inicio de prono","hora":"09:40"}',
        "RECIBIDO_EN": "2026-07-01 10:00"}


def test_datos_de_evento_sin_identidad_y_cortos():
    datos = {"descripcion": "d" * 200, "texto": "t" * 200, "otro": "o" * 100, "nombre": "x", "RUT": "x",
             "Apellidos": "x", "run": "x", "Apellido_x": "pasa", "clave con espacio": 1, "rut2": "19.333.444-K",
             "n": 3, "b": True, "lista": [1], "obj": {}, "vacio": "  ", "nulo": None, "7": "siete"}
    assert kl.datos_evento(datos) == {
        "7": "siete", "descripcion": "d" * 140, "texto": "t" * 140, "otro": "o" * 80, "Apellido_x": "pasa", "n": 3,
        "b": True}
    assert list(kl.datos_evento(datos))[0] == "7"  # JS pone primero las llaves que son índices
    assert kl.datos_evento({f"k{i:02d}": i for i in range(40)}) == {f"k{i:02d}": i for i in range(30)}
    assert kl.datos_evento(["a"]) == {"0": "a"} and kl.datos_evento(None) == {} and kl.datos_evento("x") == {}


@con_base
def test_metas_pasan_a_la_cama_y_manda_la_mas_nueva(base):
    correr(ev("ev-met-0001", "METAS", hora="2026-07-01 09:30",
              datos={"pamMin": "65", "spo2Min": 92, "spo2Max": "x", "sasMin": "", "picMax": True, "protPulm": "true",
                     "otra": "rut 20.111.222-2", "fase": "  Destete  ", "plan": " Plan inventado "}))
    c = cama(3)
    assert json.loads(c["METAS_JSON"]) == {"pamMin": 65, "spo2Min": 92, "picMax": 1, "protPulm": True,
                                           "fase": "Destete", "plan": "Plan inventado"}
    assert (c["TS_METAS"], c["FASE_JSON"]) == ("2026-07-01 09:30", '["Destete"]')
    correr(ev("ev-met-0002", "METAS", hora="2026-07-01 09:30", datos={"pamMin": 70}),
           ev("ev-met-0003", "METAS", hora="2026-07-01 09:00", datos={"pamMin": 60}))
    assert json.loads(cama(3)["METAS_JSON"])["pamMin"] == 65
    correr(ev("ev-met-0004", "METAS", hora="2026-07-01 09:45", datos={"pamMin": 70}))
    c = cama(3)
    assert (c["METAS_JSON"], c["TS_METAS"], c["FASE_JSON"]) == ('{"pamMin":70}', "2026-07-01 09:45", '["Destete"]')
    assert {"ev-met-0001", "ev-met-0002", "ev-met-0003", "ev-met-0004"} <= set(eventos())


@con_base
def test_via_aerea_del_celular_cambia_la_cama_y_guarda_como_estaba(base):
    correr(ev("ev-via-0001", "EXTUBACION", hora="2026-07-01 09:20",
              datos={"vaFin": "Natural", "sopFin": "CNAF", "modoFin": "Alto flujo"}))
    c = cama(3)
    assert (c["VIA_AEREA"], c["SOPORTE"], c["MODO"]) == ("Natural", "CNAF", "Alto flujo")
    assert c.get("FECHA_INICIO_VA", "") == "" and c.get("TS_INICIO_VA", "") == ""
    assert (c["FECHA_INICIO_SOPORTE"], c["TS_INICIO_SOPORTE"]) == ("2026-07-01", "2026-07-01 09:20")
    antes = json.loads(c["VA_KAPTUS_JSON"])
    assert antes == {"turnoKey": "2026-07-01-Dia", "ev": "ev-via-0001", "antes": {
        "VIA_AEREA": "TOT", "SOPORTE": "VM", "MODO": "VC-AC", "FECHA_INICIO_VA": "2026-06-28",
        "TS_INICIO_VA": "2026-06-28 15:00", "FECHA_INICIO_SOPORTE": "2026-06-28", "TS_INICIO_SOPORTE": "2026-06-28 15:00"}}
    # Reintubación en el mismo turno: cambia la vía, la marca conserva la primera llegada.
    correr(ev("ev-via-0002", "REINTUBACION", hora="2026-07-01 09:40",
              datos={"vaFin": "TOT", "sopFin": "VM", "modoFin": "VC-AC", "calibre": "8.0", "fijacionCm": "23"}))
    c = cama(3)
    assert (c["VIA_AEREA"], c["TS_INICIO_VA"], c["FECHA_INICIO_VA"]) == ("TOT", "2026-07-01 09:40", "2026-07-01")
    assert (c["SOPORTE"], c["TS_INICIO_SOPORTE"], c["MODO"]) == ("VM", "2026-07-01 09:40", "VC-AC")
    assert (c["TOT_NUMERO"], c["TOT_CM_LABIO"]) == ("8.0", "23")
    assert json.loads(c["VA_KAPTUS_JSON"]) == antes


@con_base
def test_via_aerea_no_pisa_lo_mas_nuevo_ni_con_relleno_ni_invalida(base):
    correr(ev("ev-via-0003", "EXTUBACION", hora="2026-06-28 15:00", datos={"vaFin": "Natural"}),
           ev("ev-via-0004", "EXTUBACION", hora="2026-07-01 09:00", datos={"vaFin": "Natural"}, relleno=True),
           ev("ev-via-0005", "EXTUBACION", hora="2026-07-01 09:05", datos={"vaFin": "Nariz"}))
    c = cama(3)
    assert (c["VIA_AEREA"], c.get("VA_KAPTUS_JSON", "")) == ("TOT", "")
    assert {"ev-via-0003", "ev-via-0004", "ev-via-0005"} <= set(eventos())


@con_base
def test_via_aerea_tqt_y_soporte_sin_cambio(base):
    correr(ev("ev-via-0006", "TQT", hora="2026-07-01 09:10", datos={"vaFin": "TQT", "calibre": "8.0 extra largo",
                                                                    "fijacionCm": "9"}))
    c = cama(3)
    assert (c["VIA_AEREA"], c["TQT_CALIBRE"], c["TOT_CM_LABIO"], c["MODO"], c["SOPORTE"]) == (
        "TQT", "8.0 ex", "22", "VC-AC", "VM")


# ---------------------------------------------------------------------------
# FILTRO, RONDA y equipos
# ---------------------------------------------------------------------------

@con_base
def test_filtros_y_ronda_van_por_hora_a_la_cama_del_episodio(base):
    r = correr(ev("ev-fil-0001", "FILTRO", hora="2026-07-01 09:50", datos={"k": "hme", "fecha": "2026-07-01"}),
               ev("ev-fil-0002", "FILTRO", hora="2026-07-01 09:30", datos={"k": "hme", "fecha": "2026-06-30"}),
               ev("ev-fil-0003", "FILTRO", datos={"k": "nariz", "fecha": "2026-07-01"}),
               ev("ev-fil-0004", "FILTRO", datos={"k": "tc", "fecha": "1-7-2026"}),
               ev("ev-fil-0005", "RONDA", hora="2026-07-01 09:55", cama_=3, pid=PID5, autor=BRUNO, firma="BES",
                  datos={"hallazgos": "sin novedad"}),
               ev("ev-fil-0006", "RONDA", cama_=4),
               ev("ev-fil-0007", "ronda", cama_=3, pid="pid-que-ya-no-esta"),
               ev("ev-fil-0008", "FILTRO", datos={"k": "hepa", "fecha": "2026-07-01"}, relleno=True))
    assert base.de("equipo_filtro_fecha") == [
        ({"k": "hme", "idCama": "3", "fecha": "2026-06-30", "origen": "kaptus"}, {"firma": "APF", "email": ""}),
        ({"k": "hme", "idCama": "3", "fecha": "2026-07-01", "origen": "kaptus"}, {"firma": "APF", "email": ""})]
    assert base.de("equipo_check") == [
        ({"idCama": "5", "detalle": {"origen": "kaptus", "hallazgos": "sin novedad"}}, {"firma": "BES", "email": ""})]
    assert r["rechazados"] == [{"id": "ev-fil-0006", "motivo": "CAMA_VACIA"},
                               {"id": "ev-fil-0007", "motivo": "PACIENTE_YA_NO_ESTA"}]


@con_base
@pytest.mark.parametrize("hora", ["2026-06-31 08:00", "2026-06-31 09:50", "2026-07-00 09:00"])
def test_hora_de_toma_que_no_existe_es_hora_invalida(base, hora):
    """Revisión del PR #72 (M2 por otra puerta): RE_TS solo mira la forma y `_futura` no ve una fecha que no existe
    (la corre al día siguiente), así que «2026-06-31 08:00» pasaba como 1 de julio y su vía aérea fijaba
    TS_INICIO_VA/TS_INICIO_SOPORTE (Diego igual: `new Date` la corre al mes siguiente)."""
    antes = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    r = correr(ctl("ctl-inx-0001", hora=hora),
               ev("ev-inx-0002", "INTUBACION", hora=hora, datos={"vaFin": "TOT", "sopFin": "VM", "modoFin": "VC-AC"}))
    assert r["recibidos"] == []
    assert r["rechazados"] == [{"id": "ctl-inx-0001", "motivo": "HORA_INVALIDA"},
                               {"id": "ev-inx-0002", "motivo": "HORA_INVALIDA"}]
    assert controles() == {} and eventos() == {} and repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3") == antes


@con_base
def test_error_de_ronda_no_tumba_el_lote(base):
    base.falla_check = True
    r = correr(ev("ev-ron-0001", "RONDA"), ctl("ctl-ron-0002"))
    assert r["recibidos"] == ["ev-ron-0001", "ctl-ron-0002"]


@con_base
def test_efectos_no_se_repiten_con_reenvio_ni_relleno_ni_item_invalido(base):
    correr(ev("ev-efe-0001", "RONDA"))
    base.llamadas.clear()
    r = correr(ev("ev-efe-0001", "RONDA"),
               ev("ev-efe-0002", "RONDA", relleno=True),
               ev("ev-efe-0003", "RONDA", hora="2026-07-01 11:00"),
               ctl("ctl-efe-0004", equipos=[{"equipo": "PB 840 2", "enUso": True}], relleno=True),
               ev("ev-efe-0005", "TRASLADO", relleno=True, datos={"desde": 3, "hasta": 4}))
    assert base.llamadas == []
    assert r["rechazados"] == [{"id": "ev-efe-0003", "motivo": "HORA_FUTURA"}]


def _vm(id_, nombre, categoria, ubic="BODEGA", detalle="", en_uso=False, activo=True):
    repo.insertar("VENTILADORES", {"ID_VM": id_, "NOMBRE": nombre, "CATEGORIA": categoria, "ACTIVO": activo,
                                   "ESTADO": "Operativo", "UBIC_TIPO": ubic, "UBIC_DETALLE": detalle,
                                   "EN_USO": en_uso})


@pytest.fixture
def sala(base):
    _vm("vm-inv-01", "PB 840 1", "VM", "CAMA", "3", True)
    _vm("vm-inv-02", "PB 840 2", "VM")
    _vm("vm-inv-03", "V60 1", "VNI")
    _vm("vm-inv-04", "Airvo 2 1", "CNAF", "CAMA", "5", True)
    _vm("vm-inv-06", "PB 840 7", "VM", activo=False)
    return base


@con_base
def test_equipos_manda_la_lista_mas_reciente_y_entra_otro_vm(sala):
    r = correr(ctl("ctl-equ-0001", hora="2026-07-01 09:40", equipos=[{"equipo": "PB 840 1", "enUso": True}]),
               ev("ev-equ-0002", "EQUIPOS", hora="2026-07-01 09:50",
                  equipos=[{"equipo": "pb 2", "enUso": True}, {"equipo": "Equipo Fantasma 9"},
                           {"equipo": "PB 840 7"}]),
               ctl("ctl-equ-0003", cama_=5, hora="2026-07-01 09:45", autor=BRUNO, firma="BES",
                   equipos=[{"equipo": "V60 Nº1", "enUso": 1}]))
    assert sala.de("mover_ventiladores_lote") == [
        ({"movimientos": [{"idVm": "vm-inv-02", "tipo": "CAMA", "detalle": "3", "enUso": True, "motivo": "Kaptus"},
                          {"idVm": "vm-inv-01", "tipo": "PASILLO", "motivo": "Kaptus: ya no está en la sala"}]},
         {"firma": "APF", "email": ""}),
        ({"movimientos": [{"idVm": "vm-inv-03", "tipo": "CAMA", "detalle": "5", "enUso": True, "motivo": "Kaptus"},
                          {"idVm": "vm-inv-04", "tipo": "PASILLO", "motivo": "Kaptus: ya no está en la sala"}]},
         {"firma": "KAPTUS", "email": ""})]  # la firma de los equipos sale solo del correo
    assert r["avisosEquipos"] == ["Cama 3: «Equipo Fantasma 9» no está en el inventario del RCE",
                                  "Cama 3: «PB 840 7» no está en el inventario del RCE"]
    assert auditorias("KAPTUS_ENLACE") == [
        "3 recibidos, 0 rechazados · equipos: Cama 3: «Equipo Fantasma 9» no está en el inventario del RCE | "
        "Cama 3: «PB 840 7» no está en el inventario del RCE"]


@con_base
def test_equipos_vm_sin_reemplazo_queda_sin_uso_y_en_uso_de_los_que_ya_estan(sala):
    correr(ctl("ctl-equ-0004", equipos=[{"equipo": "Airvo 2 1", "enUso": True}]),
           ctl("ctl-equ-0005", cama_=5, equipos=[{"equipo": "Airvo2 Nº1", "enUso": False}]))
    vms = {v["ID_VM"]: v for v in repo.leer("VENTILADORES")}
    assert vms["vm-inv-01"]["EN_USO"] is False and vms["vm-inv-01"]["UBIC_DETALLE"] == "3"
    assert vms["vm-inv-04"]["EN_USO"] is False
    assert sala.de("mover_ventiladores_lote") == [
        ({"movimientos": [{"idVm": "vm-inv-04", "tipo": "CAMA", "detalle": "3", "enUso": True, "motivo": "Kaptus"}]},
         {"firma": "APF", "email": ""})]


@con_base
def test_equipos_lote_rechazado_es_aviso_y_cama_vacia_no_se_toca(sala):
    sala.respuesta_lote = {"ok": False, "error": "Dos VM a una cama", "codigo": "VALIDACION"}
    r = correr(ctl("ctl-equ-0006", equipos=[{"equipo": "PB 840 2", "enUso": True}]),
               ctl("ctl-equ-0007", cama_=4, equipos=[{"equipo": "V60 1", "enUso": True}]),
               ctl("ctl-equ-0008", cama_=3, pid=PID5, hora="2026-07-01 09:57",
                   equipos=[{"equipo": "Airvo 2 1", "enUso": True}]))
    assert r["avisosEquipos"] == ["Cama 3: no se pudo mover: Dos VM a una cama"]
    assert [d["movimientos"][0]["idVm"] for d, _ in sala.de("mover_ventiladores_lote")] == ["vm-inv-02"]
    assert {v["ID_VM"]: v["EN_USO"] for v in repo.leer("VENTILADORES")}["vm-inv-04"] is True


def test_clave_de_equipo():
    pares = [("Meckis 12", "mek12"), ("Mek 12", "mek12"), ("Mekics 012", "mek12"), ("PB 840 1", "pb1"),
             ("PB 1", "pb1"), ("V60 1", "v601"), ("V60 Nº1", "v601"), ("Airvo 2 n.º 3", "airvo3"),
             ("Airvo2 Nº3", "airvo3"), ("Servo U", "servou"), ("Servo-u", "servou"), ("PB 980 1", "pb980"),
             ("PB 980", "pb980"), ("Hamilton C1", "hamiltonc1"), ("Equipo raro", "equiporaro"), (None, ""),
             ("Ventilación", "ventilacion")]
    for nombre, clave in pares:
        assert kl.eq_clave(nombre) == clave, nombre


# ---------------------------------------------------------------------------
# TRASLADO
# ---------------------------------------------------------------------------

def _tras(id_, desde, hasta, **kw):
    return ev(id_, "TRASLADO", cama_=kw.pop("cama_", desde if isinstance(desde, int) else 3),
              datos={"desde": desde, "hasta": hasta}, **kw)


@con_base
def test_traslado_con_pid_va_primero_y_el_control_llega_a_la_cama_nueva(base):
    r = correr(ctl("ctl-tra-0002", cama_=4, hora="2026-07-01 09:58"), _tras("ev-tra-0001", 3, 4, pid=PID3))
    assert base.de("mover_a_cama_vacia") == [("3", "4", {"firma": "APF", "email": ""})]
    assert r["recibidos"] == ["ctl-tra-0002", "ev-tra-0001"] and r["rechazados"] == []
    assert controles()["ctl-tra-0002"]["PATIENT_ID"] == PID3
    assert (eventos()["ev-tra-0001"]["ID_CAMA"], eventos()["ev-tra-0001"]["PATIENT_ID"]) == ("4", PID3)


@con_base
def test_traslado_ya_aplicado_y_texto_de_cama(base):
    ocupar(4, "pid-inventado-0004")
    r = correr(_tras("ev-tra-0003", "UCI-05", " 6 ", cama_=5, pid="pid-inventado-0004"))
    assert r["rechazados"] == [{"id": "ev-tra-0003", "motivo": "TRASLADO_OTRO_PACIENTE"}]
    r = correr(_tras("ev-tra-0004", "UCI-03", "uci 5", cama_=5, pid=PID5))
    assert base.de("mover_a_cama_vacia") == []  # ya estaba en la 5
    assert r["recibidos"] == ["ev-tra-0004"] and eventos()["ev-tra-0004"]["ID_CAMA"] == "5"


@con_base
def test_traslado_ramas_de_rechazo(base):
    ocupar(4, "pid-inventado-0004")
    r = correr(_tras("ev-tra-0005", 3, 3),
               _tras("ev-tra-0006", 3, 15),
               _tras("ev-tra-0007", "sin número", 4),
               _tras("ev-tra-0008", 6, 7),
               _tras("ev-tra-0009", 3, 4),
               _tras("ev-tra-0010", 3, 7, pid=PID5),
               _tras("ev-tra-0011", 6, 3))
    assert r["rechazados"] == [
        {"id": "ev-tra-0005", "motivo": "TRASLADO_CAMAS_INVALIDAS"},
        {"id": "ev-tra-0006", "motivo": "TRASLADO_CAMAS_INVALIDAS"},
        {"id": "ev-tra-0007", "motivo": "TRASLADO_CAMAS_INVALIDAS"},
        {"id": "ev-tra-0008", "motivo": "TRASLADO_ORIGEN_VACIA"},
        {"id": "ev-tra-0009", "motivo": "TRASLADO_DESTINO_OCUPADA"},
        {"id": "ev-tra-0010", "motivo": "TRASLADO_OTRO_PACIENTE"},
        {"id": "ev-tra-0011", "motivo": "CAMA_VACIA"},  # origen vacío y destino ocupado: se da por hecho
    ]
    assert base.de("mover_a_cama_vacia") == [] and eventos() == {}


@con_base
def test_traslado_sin_pid_mueve_y_el_evento_queda_en_cama_vacia(base):
    r = correr(_tras("ev-tra-0012", 5, 9, autor=BRUNO, firma="BES"))
    assert base.de("mover_a_cama_vacia") == [("5", "9", {"firma": "BES", "email": ""})]
    assert r["rechazados"] == [{"id": "ev-tra-0012", "motivo": "CAMA_VACIA"}]
    assert cama(9)["PATIENT_ID"] == PID5


@con_base
def test_traslado_fallido_y_reenvio_de_uno_guardado(base):
    base.respuesta_mover = {"ok": False, "error": "La cama 14 no existe", "codigo": "NO_ENCONTRADO"}
    r = correr(_tras("ev-tra-0013", 3, 14, pid=PID3))
    assert r["rechazados"] == [{"id": "ev-tra-0013", "motivo": "TRASLADO_FALLO"}] and eventos() == {}
    base.respuesta_mover = None
    correr(_tras("ev-tra-0014", 3, 4, pid=PID3, cama_=4))
    assert eventos()["ev-tra-0014"]["ID_CAMA"] == "4"
    base.llamadas.clear()
    assert correr(_tras("ev-tra-0014", 4, 3, pid=PID3))["recibidos"] == ["ev-tra-0014"]
    assert base.llamadas == []


# ---------------------------------------------------------------------------
# EGRESO
# ---------------------------------------------------------------------------

@con_base
def test_egreso_da_el_alta_despues_del_lote_y_no_se_guarda(base):
    ocupar(7, "pid-inventado-0007", TS_INGRESO="2026-06-25 11:00")
    ocupar(8, "pid-inventado-0008", TS_INGRESO="2026-06-29 11:00")
    r = correr(ev("ev-egr-0001", "EGRESO", cama_=5, datos={"destino": " Domicilio "}),
               ctl("ctl-egr-0002", cama_=5),
               ev("ev-egr-0003", "egreso", cama_=7, autor=BRUNO, firma="BES", datos={"motivo": "FALLECIMIENTO"}),
               ev("ev-egr-0004", "EGRESO", cama_=8, datos={"motivo": "OTROS", "destino": "Lejos"}),
               ev("ev-egr-0005", "EGRESO", cama_=3, relleno=True),
               ev("ev-egr-0006", "EGRESO", cama_=3, hora="2026-07-01 22:00", datos={}))
    assert r["recibidos"] == ["ev-egr-0001", "ctl-egr-0002", "ev-egr-0003", "ev-egr-0004", "ev-egr-0005"]
    assert r["rechazados"] == [{"id": "ev-egr-0006", "motivo": "HORA_FUTURA"}]
    assert eventos() == {} and set(controles()) == {"ctl-egr-0002"}
    obs = "Alta registrada desde Kaptus (celular)"
    assert base.de("dar_alta_paciente") == [
        ({"idCama": "5", "patientId": PID5, "motivoEgreso": "Alta a domicilio", "destinoEgreso": "Domicilio", "firmaKine": "APF",
          "turno": "Dia", "observaciones": obs}, {"firma": "APF", "email": ""}),
        ({"idCama": "7", "patientId": "pid-inventado-0007", "motivoEgreso": "Fallecimiento", "destinoEgreso": "Anatomía patológica", "firmaKine": "BES",
          "turno": "Dia", "observaciones": obs}, {"firma": "BES", "email": ""}),
        ({"idCama": "8", "patientId": "pid-inventado-0008", "motivoEgreso": "Traslado a otro establecimiento", "destinoEgreso": "Lejos",
          "firmaKine": "APF", "turno": "Dia", "observaciones": obs}, {"firma": "APF", "email": ""})]
    assert auditorias("KAPTUS_EGRESO") == ["cama 5 egresada desde el celular", "cama 7 egresada desde el celular",
                                          "cama 8 egresada desde el celular"]
    # El reenvío del egreso se reconoce por id y hora (revisión del PR #128): se confirma sin otra alta. Con otra hora es
    # otra alta, y el episodio ya no está.
    r = correr(ev("ev-egr-0001", "EGRESO", cama_=5, pid=PID5, datos={"destino": "Domicilio"}))
    assert r["recibidos"] == ["ev-egr-0001"] and r["rechazados"] == []
    r = correr(ev("ev-egr-0001", "EGRESO", cama_=5, pid=PID5, hora="2026-07-01 09:58", datos={"destino": "Domicilio"}))
    assert r["rechazados"] == [{"id": "ev-egr-0001", "motivo": "PACIENTE_YA_NO_ESTA"}]
    assert len(base.de("dar_alta_paciente")) == 3


@con_base
def test_egreso_sin_destino_y_alta_que_falla(base, monkeypatch):
    monkeypatch.setattr(base.camas, "dar_alta_paciente",
                        lambda datos, ctx, *, ahora: {"ok": False, "error": "x" * 200, "codigo": "VALIDACION"})
    correr(ev("ev-egr-0007", "EGRESO", cama_=5, hora="2026-07-01 09:00"))
    assert auditorias("KAPTUS_EGRESO") == ["cama 5 · no se pudo egresar: " + "x" * 120]


@con_base
def test_egreso_de_noche_usa_el_turno_de_la_hora_de_toma(base):
    correr(ev("ev-egr-0008", "EGRESO", cama_=3, hora="2026-07-02 03:00", datos={"destino": "UTI"}),
           ahora=datetime(2026, 7, 2, 3, 5, tzinfo=SCL))
    datos, _ = base.de("dar_alta_paciente")[0]
    assert (datos["turno"], datos["motivoEgreso"], datos["destinoEgreso"]) == ("Noche", "Traslado a sala", "UTI")


# ---------------------------------------------------------------------------
# ANULACION y CORRECCION
# ---------------------------------------------------------------------------

@con_base
def test_anulacion_y_correccion_del_mismo_episodio(base):
    correr(ev("ev-ac-0001", "PRONO", hora="2026-07-01 09:00"), ev("ev-ac-0002", "SUPINO", hora="2026-07-01 09:30"),
           ev("ev-ac-0003", "KTM", cama_=5, hora="2026-07-01 09:30"))
    correr(ev("ev-ac-0101", "ANULACION", datos={"anula": "ev-ac-0001", "motivo": "error"}),
           ev("ev-ac-0102", "CORRECCION", autor=BRUNO, firma="BES",
              datos={"corrige": "ev-ac-0002", "en": "2026-07-01 08:50", "motivo": "m" * 250}),
           ev("ev-ac-0103", "ANULACION", datos={"anula": "ev-ac-0003"}),
           ev("ev-ac-0104", "CORRECCION", datos={"corrige": "ev-ac-0003", "en": "2026-07-01 08:00"}),
           ev("ev-ac-0105", "CORRECCION", datos={"corrige": "ev-ac-0002", "en": "ayer"}))
    e = eventos()
    assert e["ev-ac-0001"]["ESTADO"] == "anulado"
    assert (e["ev-ac-0002"]["HORA"], e["ev-ac-0002"]["FECHA"], e["ev-ac-0002"]["TURNO_KEY"]) == (
        "2026-07-01 08:50", "2026-06-30", "2026-06-30-Noche")
    assert json.loads(e["ev-ac-0002"]["DATOS_JSON"]) == {
        "_horaOriginal": "2026-07-01 09:30", "hora": "08:50",
        "_corregido": {"en": "2026-07-01 08:50", "motivo": "m" * 200, "firma": "BES"}}
    assert (e["ev-ac-0003"]["ESTADO"], e["ev-ac-0003"]["HORA"]) == ("vigente", "2026-07-01 09:30")
    assert {k: e[k]["ESTADO"] for k in ("ev-ac-0101", "ev-ac-0102", "ev-ac-0103", "ev-ac-0104", "ev-ac-0105")} == \
        dict.fromkeys(("ev-ac-0101", "ev-ac-0102", "ev-ac-0103", "ev-ac-0104", "ev-ac-0105"), "anulado")


@con_base
def test_segunda_correccion_conserva_la_hora_original(base):
    correr(ev("ev-ac-0201", "SUPINO", hora="2026-07-01 09:30"))
    correr(ev("ev-ac-0202", "CORRECCION", datos={"corrige": "ev-ac-0201", "en": "2026-07-01 09:10"}))
    correr(ev("ev-ac-0203", "CORRECCION", datos={"corrige": "ev-ac-0201", "en": "2026-07-01 09:20"}))
    datos = json.loads(eventos()["ev-ac-0201"]["DATOS_JSON"])
    assert (datos["_horaOriginal"], datos["hora"]) == ("2026-07-01 09:30", "09:20")


@con_base
def test_marcas_que_llegan_antes_que_su_evento(base):
    correr(ev("ev-ac-0301", "ANULACION", datos={"anula": "ev-ac-0401"}),
           ev("ev-ac-0302", "CORRECCION", datos={"corrige": "ev-ac-0402", "en": "2026-07-01 09:05", "motivo": "a"}),
           ev("ev-ac-0303", "CORRECCION", datos={"corrige": "ev-ac-0402", "en": "2026-07-01 09:07", "motivo": "b"}),
           ev("ev-ac-0304", "CORRECCION", cama_=5, datos={"corrige": "ev-ac-0402", "en": "2026-07-01 09:09"}),
           ev("ev-ac-0305", "CORRECCION", datos={"corrige": "ev-ac-0403", "anula": True, "en": "2026-07-01 09:00"}))
    correr(ev("ev-ac-0401", "PRONO", hora="2026-07-01 09:00"), ev("ev-ac-0402", "SUPINO", hora="2026-07-01 09:30"),
           ev("ev-ac-0403", "KTM", hora="2026-07-01 09:31"))
    e = eventos()
    assert e["ev-ac-0401"]["ESTADO"] == "anulado"
    assert (e["ev-ac-0402"]["ESTADO"], e["ev-ac-0402"]["HORA"]) == ("vigente", "2026-07-01 09:07")
    assert json.loads(e["ev-ac-0402"]["DATOS_JSON"])["_corregido"]["motivo"] == "b"
    assert (e["ev-ac-0403"]["ESTADO"], e["ev-ac-0403"]["HORA"]) == ("anulado", "2026-07-01 09:31")


@con_base
def test_marca_en_el_mismo_lote_antes_que_su_evento(base):
    correr(ev("ev-ac-0501", "ANULACION", datos={"anula": "ev-ac-0502"}), ev("ev-ac-0502", "KTM"),
           ev("ev-ac-0503", "CORRECCION", datos={"corrige": "ev-ac-0504", "en": "2026-07-01 09:01"}),
           ev("ev-ac-0504", "KTM", hora="2026-07-01 09:30"))
    e = eventos()
    assert e["ev-ac-0502"]["ESTADO"] == "anulado" and e["ev-ac-0504"]["HORA"] == "2026-07-01 09:01"


# ---------------------------------------------------------------------------
# Candado y relleno
# ---------------------------------------------------------------------------

@con_base
def test_candado_ocupado_no_guarda_nada(base, monkeypatch):
    @contextmanager
    def ocupado(nombre, espera_s=30):
        raise candado.Ocupado(nombre)
        yield  # pragma: no cover

    monkeypatch.setattr(candado, "bajo_candado", ocupado)
    assert correr(ctl("ctl-cdo-0001"), ev("ev-cdo-0002", "EGRESO", cama_=5)) == {"ok": False, "error": "OCUPADO"}
    assert controles() == {} and base.de("dar_alta_paciente") == [] and auditorias("KAPTUS_ENLACE") == []


@con_base
def test_relleno_se_guarda_sin_efectos(base):
    r = correr(ctl("ctl-rel-0001", relleno=True,
                   datos={"VENT_VIA_AEREA": "TOT", "VENT_SOPORTE": "VM", "VENT_MODO": "PSV"}),
               ev("ev-rel-0002", "EXTUBACION", relleno=True, datos={"vaFin": "Natural"}),
               ev("ev-rel-0003", "METAS", relleno=True, datos={"pamMin": 60}))
    assert r["recibidos"] == ["ctl-rel-0001", "ev-rel-0002", "ev-rel-0003"]
    c = cama(3)
    assert (c["MODO"], c["VIA_AEREA"]) == ("VC-AC", "TOT")
    assert c["METAS_JSON"] == '{"pamMin":60}'  # METAS no mira el relleno (como en Diego)


# ---------------------------------------------------------------------------
# Lecturas de la sábana
# ---------------------------------------------------------------------------

@con_base
def test_lecturas_de_la_sabana(base):
    correr(ctl("ctl-lec-0002", hora="2026-07-01 09:50", datos={"KAP_FC": 90}, eventos=[{"tipo": "KTM"}]),
           ctl("ctl-lec-0001", hora="2026-07-01 09:00"),
           ev("ev-lec-0001", "NOTA", hora="2026-07-01 09:45", autor=BRUNO, firma="BES", datos={"descripcion": "Nota"}),
           ev("ev-lec-0002", "APK", hora="2026-07-01 09:40", datos={"resultado": "CUMPLE"}),
           ev("ev-lec-0003", "PRONO", hora="2026-07-01 09:41", datos={"texto": "Prono a las 9"}),
           ev("ev-lec-0004", "SUPINO", hora="2026-07-01 09:42"),
           ev("ev-lec-0005", "SUPERVISION_SUCCION", hora="2026-07-01 09:43"),
           ev("ev-lec-0006", "ANULACION", hora="2026-07-01 09:44", datos={"anula": "ev-lec-0004"}),
           ev("ev-lec-0007", "KTM", hora="2026-07-01 09:46"))
    repo.insertar("KAPTUS_CONTROLES", {"ID_CONTROL": "ctl-lec-0003", "PATIENT_ID": f" {PID3} ", "TURNO_KEY":
                                       "2026-07-01-Dia", "HORA_TOMA": "2026-07-01 09:30", "ESTADO": "anulado",
                                       "DATOS_JSON": "no es json", "EVENTOS_JSON": "0"})
    # 0b22283 (modo edición): lo anulado ya no sale en la sábana; solo la lista de anulados de Coordinación lo pide.
    anulado = {"ID_CONTROL": "ctl-lec-0003", "ID_CAMA": "", "TURNO_KEY": "2026-07-01-Dia",
               "HORA_TOMA": "2026-07-01 09:30", "FIRMA": "", "ESTADO": "anulado", "datos": {}, "eventos": []}
    assert kl.controles_de_filas(kl._filas_donde("KAPTUS_CONTROLES", "PATIENT_ID", PID3), con_anulados=True)[1] == anulado
    assert kl.controles_de_episodio(PID3) == [
        {"ID_CONTROL": "ctl-lec-0001", "ID_CAMA": "3", "TURNO_KEY": "2026-07-01-Dia", "HORA_TOMA": "2026-07-01 09:00",
         "FIRMA": "APF", "ESTADO": "vigente", "datos": {}, "eventos": []},
        {"ID_CONTROL": "ctl-lec-0002", "ID_CAMA": "3", "TURNO_KEY": "2026-07-01-Dia", "HORA_TOMA": "2026-07-01 09:50",
         "FIRMA": "APF", "ESTADO": "vigente", "datos": {"KAP_FC": 90}, "eventos": [{"tipo": "KTM", "hora": ""}]}]
    assert [(e["ID_EVENTO"], e["NOMBRE"]) for e in kl.eventos_de_episodio(PID3)] == [
        ("ev-lec-0002", "APK cumple"), ("ev-lec-0003", "Prono a las 9"), ("ev-lec-0001", "Nota"),
        ("ev-lec-0007", "Terapia física (KTM)")]
    assert kl.eventos_de_episodio(PID3)[2] == {
        "ID_EVENTO": "ev-lec-0001", "CODIGO": "NOTA", "NOMBRE": "Nota", "HORA": "2026-07-01 09:45",
        "TURNO_KEY": "2026-07-01-Dia", "FIRMA": "BES", "datos": {"descripcion": "Nota"}}
    assert kl.controles_del_turno(PID3, "2026-07-01-Dia") == 2
    assert kl.controles_del_turno(PID3, "2026-07-01-Noche") == 0
    assert kl.controles_del_turno("", "2026-07-01-Dia") == 0 and kl.controles_del_turno(PID3, "") == 0
    assert kl.controles_de_episodio("") == [] and kl.eventos_de_episodio(None) == []
    assert kl.controles_de_episodio("pid-sin-nada") == []
