"""Interruptor de solo lectura en la puerta del celular (RCE_SOLO_LECTURA; diseño 7.1, paso 2; bloque 4a): cada
acción que escribe responde OCUPADO_REINTENTAR (la app deja el registro en su cola y reintenta) sin escribir; login,
definirPin y las lecturas siguen. Recorre todas las acciones de la puerta. Todo inventado."""
import pytest

from movil import puerta
from movil.pruebas.conftest import KINE, LLAVE_APP, LLAVE_ESTACION, con_bases, filas
from rce.api import solo_lectura

CUERPOS = {
    "sincronizar": {"episodios": [{"id": "ep-inventado-1", "cama": "1", "rutAutor": KINE}]},
    "guardarHistoria": {"correo": KINE, "cama": "1", "texto": "historia inventada"},
    "misCamas": {"correo": KINE, "camas": ["1"]},
    "guardarReferencia": {"referencias": [{"episodioId": "ep-inventado-1", "nombre": "Inventado"}]},
    "purgarReferencia": {"episodioIds": ["ep-inventado-1"]},
}


def test_toda_accion_de_la_puerta_esta_clasificada():
    """Revisión del PR #64 (M2): cada acción del celular está en exactamente una de MOVIL_LECTURAS o MOVIL_ESCRITURAS.
    Una acción nueva hace fallar esta prueba hasta clasificarla (y mientras tanto el interruptor la corta)."""
    todas = set(puerta.ACCIONES)
    sin_clasificar = todas - solo_lectura.MOVIL_LECTURAS - solo_lectura.MOVIL_ESCRITURAS
    assert not sin_clasificar, f"Clasifica en rce/api/solo_lectura.py: {sorted(sin_clasificar)}"
    assert not (solo_lectura.MOVIL_LECTURAS & solo_lectura.MOVIL_ESCRITURAS)
    assert solo_lectura.MOVIL_LECTURAS | solo_lectura.MOVIL_ESCRITURAS == todas
    # Como _MOV_ACCIONES_LECTURA de Diego (svc_solo_lectura.gs, 8e73e64) más los registros cerrados, login y definirPin.
    assert solo_lectura.MOVIL_LECTURAS == {"registrarLlaves", "registrarEstacion", "login", "definirPin", "historias",
                                           "inventario", "entradaHuella", "pautaListar", "auditoriaLeer",
                                           "leer", "dotacion", "leerReferencia", "cerrarSesion",
                                           "pedirCodigo", "definirConCodigo", "examenes",
                                           "opcionesRegistroHuella", "registrarHuella", "opcionesIngresoHuella",
                                           "ingresarHuella", "listarHuellas", "quitarHuella",
                                           "coordPendiente", "coordOpcionesHuella", "coordAprobar", "coordRechazar",
                                           "respaldoAutorizar", "respaldoListar", "respaldoQuitar",
                                           "respaldoLeer", "respaldoRun"}
    assert {"errorCelular", "pautaGuardar", "pautaAnular", "tensSincronizar"} <= solo_lectura.MOVIL_ESCRITURAS


@pytest.mark.parametrize("accion", ["accionNuevaDelCelular", "guardarAlgoNuevo", "", None])
def test_una_accion_del_celular_sin_clasificar_se_corta(accion, settings):
    settings.RCE_SOLO_LECTURA = True
    assert solo_lectura.corta_movil(accion) == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    settings.RCE_SOLO_LECTURA = False
    assert solo_lectura.corta_movil(accion) is None


@con_bases
@pytest.mark.parametrize("accion", sorted(solo_lectura.MOVIL_ESCRITURAS))
def test_escrituras_del_celular_responden_ocupado(accion, pedir, dotacion, settings):
    settings.RCE_SOLO_LECTURA = True
    llave = LLAVE_ESTACION if accion in ("guardarReferencia", "purgarReferencia") else LLAVE_APP
    antes = {h: filas(h) for h in ("MOVIL_EPISODIOS", "MOVIL_CONTROLES", "MOVIL_EVENTOS", "CAMAS_ESTADO")}
    assert pedir({"accion": accion, **CUERPOS.get(accion, {})}, token=llave) == {"ok": False,
                                                                               "error": "OCUPADO_REINTENTAR"}
    assert {h: filas(h) for h in antes} == antes


@con_bases
def test_lecturas_del_celular_siguen(pedir, leer, dotacion, settings):
    settings.RCE_SOLO_LECTURA = True
    assert pedir({"accion": "inventario"})["ok"] is True
    assert leer(token=LLAVE_APP, recurso="dotacion")["ok"] is True
    assert pedir({"accion": "login", "correo": KINE, "pin": "1234"})["error"] == "PIN_NO_DEFINIDO"
