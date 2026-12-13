"""`sincronizar` y lo que el celular escribe en las dos bases, con la bitácora rota: el teléfono borra de su cola lo
que el servidor dio por bueno, así que nada puede darse por bueno sin estar guardado (o en la cola del servidor).
El resto de las acciones del celular se recorre en rce/api/pruebas/test_bitacora_junto_al_cambio.py. Todo inventado."""
from datetime import timedelta

import pytest

from movil import enlace, ingreso
from movil.models import Credencial
from movil.pruebas.conftest import AHORA, KINE, con_bases, filas
from movil.pruebas.test_revision import ANA, RCE_AHORA, _sinc, control, rce  # noqa: F401 — fixture
from rce.api.pruebas.test_bitacora_junto_al_cambio import (bitacora_rota, distintas, foto, interbloqueo_al_insertar)
from rce.enrutador import ALIAS
from rce.logica import indivisible, repo
from rce.models import PendienteRce


DESPUES = RCE_AHORA + timedelta(minutes=2)


def cola() -> list:
    return list(PendienteRce.objects.using(ALIAS).order_by("id").values_list("id_item", flat=True))


def lineas(accion) -> list:
    return [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == accion]


def egreso(id_, cama=3):
    return {"id": id_, "tipo": "EVENTO", "evento": "EGRESO", "cama": cama, "horaToma": "2026-07-01 09:55", "autor": ANA,
            "pid": f"pid-inventado-000{cama}", "datos": {"destino": "Medicina"}}


@con_bases
def test_lote_al_rce_sin_bitacora_espera_en_la_cola_y_entra_una_sola_vez(pedir, rce):
    lote = {"controles": [{"id": "c-1", "episodioId": "ep-1"}], "paraRce": [control("ctl-bit-0001")]}
    with bitacora_rota(("AUDIT_LOG",)):
        r = _sinc(pedir, **lote)
    assert r["ok"] is True and r["rce"] == {"estado": "en_espera", "pendientes": 1}
    assert len(filas("MOVIL_CONTROLES")) == 1 and repo.leer("KAPTUS_CONTROLES") == [] and cola() == ["ctl-bit-0001"]
    r = _sinc(pedir, **lote)   # el mismo lote otra vez: nada se duplica
    assert r["controles"] == {"insertados": 0, "duplicados": 1} and r["rce"]["estado"] == "entregado"
    assert len(repo.leer("KAPTUS_CONTROLES")) == 1 and cola() == [] and len(lineas("KAPTUS_ENLACE")) == 1


@con_bases
def test_egreso_del_lote_sin_bitacora_no_da_el_alta_ni_se_pierde(pedir, rce):
    """El alta del lote se traga sus errores («como Diego») y el egreso igual se confirma: si lo que falla es la
    bitácora, tiene que deshacerse el lote entero para que el egreso vuelva a salir."""
    real, fallas = repo.insertar, [1]

    def falla_una(hoja, fila):
        if hoja == "AUDIT_LOG" and fallas:
            fallas.pop()
            raise RuntimeError("una sola vez")
        return real(hoja, fila)

    repo.insertar = falla_una
    try:
        r = _sinc(pedir, paraRce=[egreso("egr-bit-0001")])
    finally:
        repo.insertar = real
    cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3")
    assert r["rce"]["estado"] == "en_espera" and cama["PATIENT_ID"] == "pid-inventado-0003"
    assert cola() == ["egr-bit-0001"]
    assert _sinc(pedir)["rce"] == {"estado": "nada"}   # recién encolado: podría estar entregándolo otro pedido
    assert _sinc(pedir, ahora=DESPUES)["rce"]["estado"] == "entregado"
    assert not repo.buscar("CAMAS_ESTADO", "ID_CAMA", "3").get("PATIENT_ID") and cola() == []
    assert len(lineas("KAPTUS_EGRESO")) == 1 and len(repo.leer("ARCHIVO_PACIENTES")) == 1


@con_bases
def test_rechazo_del_rce_sin_bitacora_no_se_suelta(pedir, rce):
    """Lo rechazado sale de la cola y su único rastro es `rce_rechazo`: sin esa línea sigue esperando."""
    malo = control("ctl-bit-0002", cama=7)   # cama libre
    with bitacora_rota(("MOVIL_AUDITORIA",)):
        r = _sinc(pedir, paraRce=[malo])
    assert r["ok"] is True and cola() == ["ctl-bit-0002"]
    assert _sinc(pedir, ahora=DESPUES)["rce"]["rechazados"] == 1
    assert cola() == [] and [f["accion"] for f in filas("MOVIL_AUDITORIA")] == ["rce_rechazo"]


@con_bases
def test_lo_que_no_alcanza_a_entregarse_queda_en_la_cola_del_servidor(pedir, rce, monkeypatch):
    """El teléfono borra su cola con ok:true: lo nuevo entra a la cola del servidor en la misma transacción que las
    hojas MOVIL_*, antes de intentar la entrega."""
    monkeypatch.setattr(enlace, "reenviar_al_rce", lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
    r = _sinc(pedir, eventos=[{"id": "e-1"}], paraRce=[control("ctl-bit-0003")])
    assert r["ok"] is True and r["rce"] == {"estado": "error"} and cola() == ["ctl-bit-0003"]


@con_bases
def test_interbloqueo_en_el_lote_se_reintenta(pedir, rce, monkeypatch):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    with interbloqueo_al_insertar("rce_movil_controles", 1), interbloqueo_al_insertar("rce_kaptus_controles", 1):
        r = _sinc(pedir, controles=[{"id": "c-1"}], paraRce=[control("ctl-bit-0004")])
    assert r["controles"]["insertados"] == 1 and r["rce"]["estado"] == "entregado"
    assert len(filas("MOVIL_CONTROLES")) == len(repo.leer("KAPTUS_CONTROLES")) == 1


@con_bases
def test_interbloqueo_que_no_cede_el_celular_reintenta(pedir, rce, monkeypatch):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    antes = foto()
    with interbloqueo_al_insertar("rce_movil_controles", 99):
        assert _sinc(pedir, controles=[{"id": "c-1"}], paraRce=[control("ctl-bit-0005")]) == {
            "ok": False, "error": "OCUPADO_REINTENTAR"}
    assert not distintas(antes, foto())


# --- Clave del celular (base default) --------------------------------------------------------------------------------

@con_bases
def test_definir_pin_sin_bitacora_no_cambia_el_pin(pedir, dotacion):
    cuerpo = {"accion": "definirPin", "correo": KINE, "pinNuevo": "pin-inventado-1"}
    antes = foto()
    with bitacora_rota():
        assert pedir(cuerpo)["ok"] is False
    assert not distintas(antes, foto())
    assert pedir(cuerpo) == {"ok": True}


@con_bases
def test_pin_temporal_sin_bitacora_no_se_emite(dotacion):
    with bitacora_rota(), pytest.raises(indivisible.BitacoraFallo):
        ingreso.emitir_pin_temporal(KINE, AHORA)
    assert not Credencial.objects.exists()


@con_bases
def test_entrar_sigue_funcionando_con_la_bitacora_rota(pedir, dotacion):
    """Entrar no cambia nada clínico: con la bitácora caída se puede mirar (guardar, no)."""
    assert pedir({"accion": "definirPin", "correo": KINE, "pinNuevo": "pin-inventado-1"}) == {"ok": True}
    with bitacora_rota():
        assert pedir({"accion": "login", "correo": KINE, "pin": "pin-inventado-1"})["ok"] is True
