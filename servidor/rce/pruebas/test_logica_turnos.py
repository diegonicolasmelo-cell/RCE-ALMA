"""Pruebas de rce.logica.turnos (asignación de camas del turno en propiedades ASIG_TURNO_*). Datos inventados."""
from rce.logica import config, turnos
from rce.pruebas.conftest import con_base
from rce.pruebas.test_logica_camas import AHORA


@con_base
def test_obtener_asignacion():
    assert turnos.obtener_asignacion_turno("2026-07-01-Dia") == {"ok": True, "data": {"team": [], "assign": {}}}
    config.fijar_propiedad("ASIG_TURNO_2026-07-01-Dia", '{"team":["APF"],"assign":{"3":"APF"}}', AHORA)
    assert turnos.obtener_asignacion_turno("2026-07-01-Dia")["data"] == {"team": ["APF"], "assign": {"3": "APF"}}
    config.fijar_propiedad("ASIG_TURNO_2026-07-02-Dia", "no es json", AHORA)
    assert turnos.obtener_asignacion_turno("2026-07-02-Dia")["data"] == {"team": [], "assign": {}}
    assert turnos.obtener_asignacion_turno("2026-07-01-Tarde") == {
        "ok": False, "error": "Clave de turno inválida: 2026-07-01-Tarde", "codigo": "VALIDACION"}


@con_base
def test_podar_deja_las_30_mas_recientes():
    for dia in range(1, 33):
        config.fijar_propiedad(f"ASIG_TURNO_2026-06-{dia:02d}-Dia", "{}", AHORA)
    config.fijar_propiedad("MOVIL_DATOS_EPOCA", "x", AHORA)
    turnos.asig_podar_viejas()
    quedan = sorted(config.propiedades_con_prefijo(turnos.ASIG_PREFIX))
    assert len(quedan) == 30 and quedan[0] == "ASIG_TURNO_2026-06-03-Dia"
    assert config.propiedad("MOVIL_DATOS_EPOCA") == "x"
