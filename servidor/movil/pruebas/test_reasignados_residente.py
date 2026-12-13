"""Tanda 3 (RCE-KINE 0b22283): `reasignados` de la descarga y la reasignación de lo que sube un celular atrasado
(svc_movil_unir.gs l. 23-56), `residente` del censo (svc_kaptus.gs l. 1131-1132; svc_movil.gs l. 1160-1161) y el
`rce_rechazo` con contexto y sin el relleno «de antes» (svc_movil.gs l. 811-820). Todo inventado."""
import json

from movil import enlace, registros
from movil.pruebas.conftest import AHORA, LLAVE_APP, con_bases, filas
from rce.logica import config, kaptus_acciones as ka, repo


def _reasignados(lista):
    config.fijar_propiedad("MOVIL_REASIGNADOS", json.dumps(lista), AHORA)


@con_bases
def test_mapa_sigue_la_cadena_y_descarta_lo_incompleto(dotacion):
    _reasignados([{"de": "A", "a": "B"}, {"de": "B", "a": "C"}, {"de": "X"}, {"a": "Y"}, None, "basura",
                  {"de": "D", "a": "E", "en": "2026-12-09T10:00:00.000Z"}])
    assert registros.mapa_reasignados() == {"A": "C", "B": "C", "D": "E"}
    assert registros.lista_reasignados() == [{"de": "A", "a": "C"}, {"de": "B", "a": "C"}, {"de": "D", "a": "E"}]


@con_bases
def test_mapa_con_ciclo_no_se_cuelga(dotacion):
    _reasignados([{"de": "A", "a": "B"}, {"de": "B", "a": "A"}])
    assert set(registros.mapa_reasignados()) == {"A", "B"}


@con_bases
def test_propiedad_ilegible_vale_vacio(dotacion):
    config.fijar_propiedad("MOVIL_REASIGNADOS", "{roto", AHORA)
    assert registros.lista_reasignados() == []


@con_bases
def test_lo_atrasado_del_origen_va_al_destino(pedir, dotacion):
    _reasignados([{"de": "ep-viejo", "a": "ep-nuevo"}])
    r = pedir({"accion": "sincronizar", "episodios": [{"id": "v1", "episodioId": "ep-viejo"}, {"id": "v2", "episodioId": "ep-otro"}],
               "controles": [{"id": "c1", "episodioId": "ep-viejo", "datos": {"fc": 80}}],
               "eventos": [{"id": "e1", "episodioId": "ep-otro"}]})
    # la versión del episodio origen no se guarda ni cuenta como duplicada
    assert r["episodios"] == {"insertados": 1, "duplicados": 0}
    assert [f["episodioId"] for f in filas("MOVIL_EPISODIOS")] == ["ep-otro"]
    assert filas("MOVIL_CONTROLES")[0]["episodioId"] == "ep-nuevo"
    assert json.loads(filas("MOVIL_CONTROLES")[0]["json"]) == {"id": "c1", "episodioId": "ep-nuevo", "datos": {"fc": 80}}
    assert filas("MOVIL_EVENTOS")[0]["episodioId"] == "ep-otro"


@con_bases
def test_la_descarga_trae_reasignados(leer, dotacion):
    _reasignados([{"de": "ep-viejo", "a": "ep-nuevo"}])
    assert leer(token=LLAVE_APP)["reasignados"] == [{"de": "ep-viejo", "a": "ep-nuevo"}]


@con_bases
def test_residente_del_censo(dotacion):
    from rce.pruebas.test_logica_camas import sembrar
    sembrar()
    casos = {" r2 ": "R2", "R12": "R12", "R123": "", "X1": "", "": "", "R": ""}
    for valor, esperado in casos.items():
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "3", {"RESIDENTE": valor})
        assert ka.censo([3])[0]["residente"] == esperado, valor


def test_rce_rechazo_sin_relleno_de_antes_y_con_contexto():
    items = [{"id": "a", "cama": 3, "tipo": "CONTROL", "horaToma": "2026-12-10 09:00", "relleno": True, "datos": {"x": 1}},
             {"id": "b", "cama": 4, "tipo": "EVENTO", "evento": "NOTA", "horaToma": "2026-12-10 09:05", "firma": "APF"},
             {"id": "c", "cama": 5, "tipo": "CONTROL", "horaToma": "2026-12-10 09:10", "relleno": True}]
    rech = [{"id": "a", "motivo": "ANTES_DEL_INGRESO"}, {"id": "b", "motivo": "CAMA_VACIA"},
            {"id": "c", "motivo": "HORA_INVALIDA"}, {"id": "z", "motivo": "CAMA_VACIA"}]
    reales = enlace.rechazos_a_anotar(rech, items)
    # «a» es relleno con motivo de antes: no se anota; «c» es relleno pero por otro motivo: sí
    assert [x["id"] for x in reales] == ["b", "c", "z"]
    assert enlace.con_contexto(reales, items) == [
        {"id": "b", "cama": "4", "tipo": "EVENTO", "evento": "NOTA", "hora": "2026-12-10 09:05", "firma": "APF",
         "motivo": "CAMA_VACIA", "autor": "no declarado"},
        {"id": "c", "cama": "5", "tipo": "CONTROL", "evento": "", "hora": "2026-12-10 09:10", "firma": "",
         "motivo": "HORA_INVALIDA", "relleno": True, "autor": "no declarado"},
        {"id": "z", "cama": "", "tipo": "", "evento": "", "hora": "", "firma": "", "motivo": "CAMA_VACIA",
         "autor": "no declarado"}]
    # nada clínico en el contexto
    assert "datos" not in json.dumps(enlace.con_contexto(rech, items))
