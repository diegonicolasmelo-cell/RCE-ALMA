"""sincronizar (las 4 hojas, duplicados, identidad, médico, lote > 200, candado), lectura con `desde`, dotación y
canal de identidad (referencia)."""
import json

from movil import enlace, registros
from movil.pruebas.conftest import (AHORA, KINE, LLAVE_APP, LLAVE_ESTACION, MEDICO, auditoria, con_bases, filas)
from rce.enrutador import ALIAS
from rce.logica import config, repo
from rce.logica.candado import Ocupado
from rce.models import modelo


def _sinc(pedir, **lote):
    return pedir({"accion": "sincronizar", **lote})


VACIO = {"insertados": 0, "duplicados": 0}


@con_bases
def test_sincronizar_escribe_las_cuatro_hojas(pedir, dotacion):
    ep = {"id": "ep-1", "episodioId": "ep-1", "registradoEn": "2026-12-10T14:00:00.000Z", "cama": 3, "temp": 36.0}
    r = _sinc(pedir, episodios=[ep], controles=[{"id": "c1", "episodioId": "ep-1", "rutAutor": KINE}],
              eventos=[{"id": "e1"}], apk=[{"id": "a1", "registradoEn": "hora rara"}])
    assert r == {"ok": True, "episodios": {"insertados": 1, "duplicados": 0},
                 "controles": {"insertados": 1, "duplicados": 0}, "eventos": {"insertados": 1, "duplicados": 0},
                 "apk": {"insertados": 1, "duplicados": 0}, "servidorEn": "2026-12-10T15:00:00.000Z",
                 "rce": {"estado": "apagado"}}
    assert filas("MOVIL_EPISODIOS") == [{"id": "ep-1", "episodioId": "ep-1", "registradoEn": "2026-12-10T14:00:00.000Z",
                                         "json": '{"id":"ep-1","episodioId":"ep-1","registradoEn":'
                                                 '"2026-12-10T14:00:00.000Z","cama":3,"temp":36}'}]
    assert filas("MOVIL_EVENTOS") == [{"id": "e1", "json": '{"id":"e1"}'}]
    assert filas("MOVIL_APK")[0]["registradoEn"] == "hora rara"  # fuera de tipo: queda tal cual (x_crudo)


@con_bases
def test_dos_envios_iguales_no_duplican_y_el_primero_gana(pedir, dotacion):
    lote = {"controles": [{"id": "c1", "v": 1}, {"id": "c1", "v": 2}, {"id": "c2"}]}
    assert _sinc(pedir, **lote)["controles"] == {"insertados": 2, "duplicados": 1}
    assert _sinc(pedir, **lote)["controles"] == {"insertados": 0, "duplicados": 3}
    assert [json.loads(f["json"]) for f in filas("MOVIL_CONTROLES")] == [{"id": "c1", "v": 1}, {"id": "c2"}]


@con_bases
def test_ids_se_comparan_como_texto(pedir, dotacion):
    _sinc(pedir, eventos=[{"id": 5}])
    assert _sinc(pedir, eventos=[{"id": "5"}])["eventos"] == {"insertados": 0, "duplicados": 1}


@con_bases
def test_llave_prohibida_anidada_rechaza_todo_el_lote(pedir, dotacion):
    lote = {"rutAutor": KINE, "controles": [{"id": "c1", "rutAutor": KINE, "datos": {"signos": {"extra": {"Rut": "x"}}}}],
            "paraRce": [{"id": "p1", "datos": {"edad": 70}}], "episodios": [{"id": "ep1"}]}
    r = _sinc(pedir, **lote)
    assert r == {"ok": False, "error": "PAYLOAD_CON_IDENTIDAD",
                 "llaves": ["controles[0].datos.signos.extra.Rut", "paraRce[0].datos.edad"]}
    assert filas("MOVIL_EPISODIOS") == [] and filas("MOVIL_CONTROLES") == []
    assert auditoria() == [(KINE, "rechazo_identidad", "controles[0].datos.signos.extra.Rut,paraRce[0].datos.edad")]


@con_bases
def test_medico_es_solo_lectura(pedir, dotacion):
    casos = [{"controles": [{"id": "c1", "rutAutor": " MEDICO.UNO@inventado.test"}]},
             {"eventos": [{"id": "e1", "rutTitular": MEDICO}]},
             {"apk": [{"id": "a1", "autor": MEDICO}]},
             {"episodios": [{"id": "ep1", "rutAutor": KINE}], "paraRce": [{"id": "p1", "autor": MEDICO}]}]
    for lote in casos:
        assert _sinc(pedir, **lote) == {"ok": False, "error": "SOLO_LECTURA"}
    assert all(f == "[]" for f in (json.dumps(filas(h)) for h in registros.HOJAS.values()))
    # 0b22283: el detalle es la tabla, el tipo del evento o «paraRce <evento>» (regla completa en test_solo_medico.py)
    assert auditoria() == [(MEDICO, "rechazo_solo_lectura", d) for d in ("controles", "", "apk", "paraRce ")]
    # rutAutor gana sobre autor, como `rutAutor || rutTitular || autor`
    assert _sinc(pedir, controles=[{"id": "c9", "rutAutor": KINE, "autor": MEDICO}])["ok"] is True


@con_bases
def test_lote_de_mas_de_200_no_deja_nada_escrito(pedir, dotacion):
    r = _sinc(pedir, episodios=[{"id": "ep1"}], controles=[{"id": f"c{i}"} for i in range(201)])
    assert r == {"ok": False, "error": "ERROR_INTERNO"}
    assert filas("MOVIL_EPISODIOS") == []  # hoy quedaría escrito ep1 (diferencia deliberada: una transacción)
    assert _sinc(pedir, episodios=[{"id": "ep1"}], eventos=[{"id": "e1"}, {"sinId": 1}]) == {"ok": False,
                                                                                         "error": "ERROR_INTERNO"}
    assert filas("MOVIL_EPISODIOS") == []
    assert _sinc(pedir, controles=[{"id": f"c{i}"} for i in range(200)])["controles"]["insertados"] == 200


@con_bases
def test_candado_ocupado(pedir, dotacion, monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def ocupado(nombre, espera_s):
        raise Ocupado(nombre)
        yield

    monkeypatch.setattr(registros, "bajo_candado", ocupado)
    assert _sinc(pedir, eventos=[{"id": "e1"}]) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    assert pedir({"accion": "purgarReferencia", "episodioIds": ["x"]}, token=LLAVE_ESTACION) == {
        "ok": False, "error": "OCUPADO_REINTENTAR"}


@con_bases
def test_el_reenvio_al_rce_no_tumba_el_guardado(pedir, dotacion, monkeypatch):
    def falla(para_rce, ahora):
        raise RuntimeError("Paciente Inventado")

    monkeypatch.setattr(enlace, "reenviar_al_rce", falla)
    r = _sinc(pedir, eventos=[{"id": "e1"}])
    assert r["eventos"] == {"insertados": 1, "duplicados": 0} and r["rce"] == {"estado": "error"}


@con_bases
def test_sincronizar_vacio(pedir, dotacion):
    assert _sinc(pedir) == {"ok": True, "episodios": VACIO, "controles": VACIO, "eventos": VACIO, "apk": VACIO,
                            "servidorEn": "2026-12-10T15:00:00.000Z", "rce": {"estado": "apagado"}}


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

@con_bases
def test_dotacion(leer, dotacion):
    assert leer(token=LLAVE_APP, recurso="dotacion") == {"ok": True, "dotacion": [
        {"correo": KINE, "nombre": "Kine Uno Inventada", "turno": "T1", "rol": "KINE_CLINICO", "museo": True,
         "tester": False, "admin": False},
        {"correo": "kine.dos@inventado.test", "nombre": "Kine Dos", "turno": "T2", "rol": "INTERNO", "museo": False,
         "tester": True, "admin": False},
        {"correo": MEDICO, "nombre": "Médico Uno Inventado", "turno": "", "rol": "MÉDICO", "museo": True,
         "tester": False, "admin": False},
    ]}


@con_bases
def test_lectura_incremental_compara_texto(pedir, leer, dotacion, monkeypatch):
    llamadas = []
    monkeypatch.setattr(enlace, "traer_correcciones_rce", lambda ahora: llamadas.append(ahora) or 0)
    _sinc(pedir, controles=[{"id": "c1", "registradoEn": "2026-12-10T08:00:00.000Z"},
                            {"id": "c2", "registradoEn": "2026-12-10T10:00:00.000Z"},
                            {"id": "c3"}])
    repo.insertar("MOVIL_CONTROLES", {"id": "roto", "registradoEn": "2026-12-10T11:00:00.000Z", "json": "{roto"})
    config.fijar_propiedad("MOVIL_DATOS_EPOCA", "epoca-2", AHORA)
    config.fijar_propiedad("MOVIL_EPISODIOS_BORRADOS", '["ep-viejo"]', AHORA)
    r = leer(token=LLAVE_APP, desde="2026-12-10T09")
    assert r == {"ok": True, "epoca": "epoca-2", "borrados": ["ep-viejo"], "reasignados": [], "episodios": [],
                 "controles": [{"id": "c2", "registradoEn": "2026-12-10T10:00:00.000Z"}, {"id": "c3"}],
                 "eventos": [], "apk": [], "servidorEn": "2026-12-10T15:00:00.000Z"}
    assert len(llamadas) == 1
    assert len(leer(token=LLAVE_APP)["controles"]) == 3


@con_bases
def test_la_ronda_completa_vuelve_a_los_demas_telefonos(pedir, leer, dotacion):
    """La marca `completa` (revisión de equipos del turno noche) viaja tal cual: sin ella, cada teléfono la pediría de nuevo."""
    ronda = {"id": "r1", "episodioId": "ep-1", "tipo": "RONDA_EQUIPOS", "registradoEn": "2026-12-11T00:30:00.000Z",
             "rutAutor": KINE, "hallazgos": [], "completa": True}
    assert _sinc(pedir, eventos=[ronda])["eventos"] == {"insertados": 1, "duplicados": 0}
    assert leer(token=LLAVE_APP)["eventos"] == [ronda]


@con_bases
def test_lectura_sin_propiedades(leer, dotacion):
    r = leer(token=LLAVE_APP, desde="")
    assert r["epoca"] == "" and r["borrados"] == []


# ---------------------------------------------------------------------------
# Referencia (llave de estación)
# ---------------------------------------------------------------------------

BLOQUE = "v1.aW52ZW50YWRv.ZGF0by1pbnZlbnRhZG8="


def _guardar(pedir, referencias):
    return pedir({"accion": "guardarReferencia", "referencias": referencias}, token=LLAVE_ESTACION)


@con_bases
def test_referencia_guardar_leer_actualizar_y_purgar(pedir, leer, dotacion):
    assert _guardar(pedir, [{"episodioId": "ep-1", "registradoEn": "2026-12-10T14:00:00.000Z", "dato": BLOQUE,
                             "nombre": "no se guarda"}, {"episodioId": "ep-2", "dato": BLOQUE}]) == {"ok": True,
                                                                                                    "guardadas": 2}
    crudo = modelo("MOVIL_REFERENCIA").objects.using(ALIAS).order_by("fila").first().dato
    assert BLOQUE not in crudo  # la columna dato va cifrada en la base
    assert leer(token=LLAVE_ESTACION, recurso="referencia") == {"ok": True, "referencias": [
        {"episodioId": "ep-1", "registradoEn": "2026-12-10T14:00:00.000Z", "dato": BLOQUE},
        {"episodioId": "ep-2", "registradoEn": "", "dato": BLOQUE}]}
    otro = "v1.b3Rybw==.b3Rybw=="
    assert _guardar(pedir, [{"episodioId": "ep-1", "dato": otro}]) == {"ok": True, "guardadas": 1}
    referencias = leer(token=LLAVE_ESTACION, recurso="referencia")["referencias"]
    assert len(referencias) == 2 and referencias[0]["dato"] == otro
    assert pedir({"accion": "purgarReferencia", "episodioIds": ["ep-1", "ep-1", "no-esta"]},
                 token=LLAVE_ESTACION) == {"ok": True, "purgadas": 1}
    assert [x["episodioId"] for x in leer(token=LLAVE_ESTACION, recurso="referencia")["referencias"]] == ["ep-2"]
    assert [a[1:] for a in auditoria()] == [("referencia_guardada", "2 · ids: ep-1,ep-2"), ("referencia_guardada", "1 · ids: ep-1"),
                                            ("referencia_purgada", "1 · ids: ep-1,no-esta")]


@con_bases
def test_referencia_sin_cifrar_no_deja_nada(pedir, leer, dotacion):
    r = _guardar(pedir, [{"episodioId": "ep-1", "dato": BLOQUE}, {"episodioId": "ep-2", "dato": "Paciente Inventado"}])
    assert r == {"ok": False, "error": "DATO_NO_CIFRADO"}
    assert leer(token=LLAVE_ESTACION, recurso="referencia")["referencias"] == []
    assert _guardar(pedir, [{"dato": BLOQUE}]) == {"ok": False, "error": "ERROR_INTERNO"}
    assert _guardar(pedir, [{"episodioId": f"e{i}", "dato": BLOQUE} for i in range(201)]) == {
        "ok": False, "error": "ERROR_INTERNO"}
    assert pedir({"accion": "purgarReferencia", "episodioIds": []}, token=LLAVE_ESTACION) == {"ok": True,
                                                                                            "purgadas": 0}


@con_bases
def test_purgar_borra_todas_las_filas_del_episodio(pedir, dotacion):
    """Revisión m6: si la planilla traía dos filas del mismo episodio, el alta no deja el bloque cifrado de la otra."""
    for _ in range(2):
        repo.insertar("MOVIL_REFERENCIA", {"id": "ep-dup", "episodioId": "ep-dup", "dato": BLOQUE})
    repo.insertar("MOVIL_REFERENCIA", {"id": "ep-otro", "episodioId": "ep-otro", "dato": BLOQUE})
    r = pedir({"accion": "purgarReferencia", "episodioIds": ["ep-dup"]}, token=LLAVE_ESTACION)
    assert r == {"ok": True, "purgadas": 2}
    assert [f["id"] for f in filas("MOVIL_REFERENCIA")] == ["ep-otro"]


def test_ajuste_rce_registrado_en_sale_de_la_hora_del_rce():
    """svc_movil.gs l. 1386-1388: registradoEn = `recibido` (hora de Santiago) + j ms; si no se puede leer, la hora del
    servidor (el oráculo no cubre la rama de falla: su parseDate es más permisivo que el de Apps Script)."""
    servidor = "2026-12-10T15:00:00.000Z"
    assert enlace._hora_del_rce("2026-07-01 09:40:00", 0, servidor) == "2026-07-01T13:40:00.000Z"
    assert enlace._hora_del_rce("2026-12-01 08:30:15", 3, servidor) == "2026-12-01T11:30:15.003Z"  # verano: UTC-3
    for malo in ("", "2026-07-01 09:40", "ayer", "2026-13-01 09:40:00", "2026-07-01T09:40:00"):
        assert enlace._hora_del_rce(malo, 1, servidor) == servidor
