"""INTUBACION del celular (RCE-KINE d0b7613, 7.26; el teléfono la manda así desde abcca92): llega al RCE como
«Intubación» (KAPTUS_EVENTOS.CODIGO = INTUBACION, que la pantalla de Diego 0b22283 lleva al bloque «Intubación» del
formulario en `_kaptusEventosAlFormulario`), cambia la vía aérea de la cama y NO cuenta como reintubación ni como
fracaso de extubación en los indicadores desde el celular (`_indicadoresDesdeCelular` solo cuenta REINTUBACION).
La paridad de punta a punta está en el escenario 22_pid_intubacion. Datos inventados."""
from datetime import datetime, timezone

from rce.logica import indicadores_celular, kaptus_lote as kl, repo
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_camas import cama, ids_fijos, sembrar  # noqa: F401 — ids_fijos es autouse

AHORA = datetime(2026, 7, 1, 14, 0, tzinfo=timezone.utc)  # 10:00 en Santiago


def _evento(id_, cod, hora, datos=None):
    return {"id": id_, "tipo": "EVENTO", "evento": cod, "cama": 3, "horaToma": hora,
            "autor": "ana.prueba@inventado.test", "datos": datos or {}}


@con_base
def test_intubacion_llega_como_intubacion_y_no_como_reintubacion():
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE"})
    items = [_evento("ev-ext-0001", "EXTUBACION", "2026-07-01 08:00", {"vaFin": "Natural", "sopFin": "CNAF"}),
             _evento("ev-int-0001", "INTUBACION", "2026-07-01 09:00", {"vaFin": "TOT", "sopFin": "VM"})]
    r = kl.desde_servidor(items, ahora=AHORA)
    assert r["ok"] is True and r["rechazados"] == []
    assert {f["ID_EVENTO"]: f["CODIGO"] for f in repo.leer("KAPTUS_EVENTOS")} == {
        "ev-ext-0001": "EXTUBACION", "ev-int-0001": "INTUBACION"}
    assert cama(3)["VIA_AEREA"] == "TOT"
    cifras = indicadores_celular.desde_celular("2026-06-30", "2026-07-01")["cifras"]
    assert cifras["extubaciones"] == 1
    assert cifras["reintubaciones"] == 0 and cifras["fracaso"] == 0


@con_base
def test_la_reintubacion_si_cuenta():
    """Contraprueba: el mismo par con REINTUBACION sí es fracaso precoz (dentro de 24 h)."""
    sembrar({"KAPTUS_ENLACE_ACTIVO": "TRUE"})
    items = [_evento("ev-ext-0002", "EXTUBACION", "2026-07-01 08:00", {"vaFin": "Natural", "sopFin": "CNAF"}),
             _evento("ev-rei-0002", "REINTUBACION", "2026-07-01 09:00", {"vaFin": "TOT", "sopFin": "VM"})]
    assert kl.desde_servidor(items, ahora=AHORA)["rechazados"] == []
    cifras = indicadores_celular.desde_celular("2026-06-30", "2026-07-01")["cifras"]
    assert cifras["reintubaciones"] == 1 and cifras["fracaso"] == 1
