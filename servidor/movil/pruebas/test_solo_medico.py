"""Qué sube cada perfil en `sincronizar` (RCE-KINE 0b22283, svc_movil.gs `mov_rechazoPorPerfil_` l. 597-636 y
`mov_sincronizar` l. 652-660; regla del 6-dic-2026):

- Médico (rol MED…/MÉD… de MOVIL_USUARIOS): sube SOLO eventos de su historia clínica (`HISTORIA_MEDICA`) y de sus
  tres escalas (`EVALUACION_PUNTUAL` con escala APACHE_II, SOFA o CHARLSON) y, hacia el RCE, solo ítems de evento
  `EVALUACION`. Nada de episodios, controles ni APK (SOLO_LECTURA con la tabla como detalle), ningún otro evento
  (SOLO_LECTURA con el tipo) ni otro ítem de paraRce (SOLO_LECTURA, «paraRce <evento o tipo>»).
- Esas cuatro cosas solo las sube el médico: firmadas por otro perfil (o sin autor) y registradas desde el corte
  2026-12-07T00:00:00.000Z (comparación de texto), SOLO_MEDICO («<tipo> <escala>»); lo anterior al corte pasa.
- Auditoría: `rechazo_solo_medico` o `rechazo_solo_lectura` con autor y detalle. Nada queda escrito.

El rol sale de la dotación del servidor, nunca del pedido. Todo inventado."""
import pytest

from movil import registros
from movil.pruebas.conftest import KINE, MEDICO, auditoria, con_bases, filas

DESPUES = "2026-12-10T14:00:00.000Z"
ANTES = "2026-12-06T23:59:59.999Z"


def _sinc(pedir, **lote):
    return pedir({"accion": "sincronizar", **lote})


def _nada_escrito():
    return all(filas(h) == [] for h in registros.HOJAS.values())


def _historia(autor, registrado=DESPUES, **extra):
    return {"id": "h1", "episodioId": "ep1", "tipo": "HISTORIA_MEDICA", "rutAutor": autor, "registradoEn": registrado,
            **extra}


def _escala(autor, escala, registrado=DESPUES):
    return {"id": "s-" + escala, "episodioId": "ep1", "tipo": "EVALUACION_PUNTUAL", "escala": escala,
            "rutAutor": autor, "registradoEn": registrado}


@con_bases
def test_el_medico_sube_su_historia_y_sus_tres_escalas(pedir, dotacion):
    eventos = [_historia(MEDICO)] + [_escala(MEDICO, e) for e in ("APACHE_II", "SOFA", "CHARLSON")]
    r = _sinc(pedir, eventos=eventos, paraRce=[{"id": "p1", "autor": MEDICO, "evento": "EVALUACION"}])
    assert r["ok"] is True and r["eventos"] == {"insertados": 4, "duplicados": 0}
    assert [f["id"] for f in filas("MOVIL_EVENTOS")] == ["h1", "s-APACHE_II", "s-SOFA", "s-CHARLSON"]
    assert [a for _, a, _ in auditoria()] == ["registros_guardados"]


@con_bases
@pytest.mark.parametrize("lote, detalle", [
    ({"episodios": [{"id": "ep1", "rutAutor": MEDICO}]}, "episodios"),
    ({"controles": [{"id": "c1", "rutAutor": " MEDICO.UNO@inventado.test"}]}, "controles"),
    ({"apk": [{"id": "a1", "autor": MEDICO}]}, "apk"),
    ({"eventos": [{"id": "e1", "rutTitular": MEDICO, "tipo": "NOTA"}]}, "NOTA"),
    ({"eventos": [{"id": "e1", "rutTitular": MEDICO}]}, ""),
    # una escala que no es de las tres del médico es un evento más
    ({"eventos": [_escala(MEDICO, "MRC")]}, "EVALUACION_PUNTUAL"),
    ({"paraRce": [{"id": "p1", "autor": MEDICO, "evento": "CONTROL"}]}, "paraRce CONTROL"),
    ({"paraRce": [{"id": "p1", "autor": MEDICO, "tipo": "CONTROL"}]}, "paraRce CONTROL"),
    ({"paraRce": [{"id": "p1", "autor": MEDICO}]}, "paraRce "),
    # su historia en el lote no salva un control suyo
    ({"eventos": [_historia(MEDICO)], "controles": [{"id": "c1", "rutAutor": MEDICO}]}, "controles"),
])
def test_el_medico_no_sube_nada_mas(pedir, dotacion, lote, detalle):
    assert _sinc(pedir, **lote) == {"ok": False, "error": "SOLO_LECTURA"}
    assert _nada_escrito()
    assert auditoria() == [(MEDICO, "rechazo_solo_lectura", detalle)]


@con_bases
@pytest.mark.parametrize("ev, detalle", [
    (_historia(KINE), "HISTORIA_MEDICA "),
    (_escala(KINE, "SOFA"), "EVALUACION_PUNTUAL SOFA"),
    (_escala(KINE, "APACHE_II"), "EVALUACION_PUNTUAL APACHE_II"),
    (_escala(KINE, "CHARLSON"), "EVALUACION_PUNTUAL CHARLSON"),
    # justo en el corte también se rechaza («>=» de texto)
    (_historia(KINE, "2026-12-07T00:00:00.000Z"), "HISTORIA_MEDICA "),
])
def test_solo_el_medico_sube_esas_cuatro_cosas(pedir, dotacion, ev, detalle):
    assert _sinc(pedir, eventos=[ev]) == {"ok": False, "error": "SOLO_MEDICO"}
    assert _nada_escrito()
    assert auditoria() == [(KINE, "rechazo_solo_medico", detalle)]


@con_bases
def test_sin_autor_tambien_es_solo_medico(pedir, dotacion):
    ev = {"id": "h1", "tipo": "HISTORIA_MEDICA", "registradoEn": DESPUES}
    assert _sinc(pedir, eventos=[ev]) == {"ok": False, "error": "SOLO_MEDICO"}
    assert auditoria() == [("", "rechazo_solo_medico", "HISTORIA_MEDICA ")]


@con_bases
@pytest.mark.parametrize("registrado", [ANTES, "", None])
def test_lo_anterior_al_corte_pasa(pedir, dotacion, registrado):
    """Lo registrado antes del 7-dic (o sin registradoEn: "" < corte) queda como estaba: entra aunque no sea del
    médico (el relleno de lo que cada celular ya tenía)."""
    ev = _historia(KINE, registrado)
    assert _sinc(pedir, eventos=[ev])["ok"] is True
    assert len(filas("MOVIL_EVENTOS")) == 1


@con_bases
def test_el_primer_evento_que_falla_decide(pedir, dotacion):
    """Se recorre en orden: un evento clínico del médico antes que una historia de un kine da SOLO_LECTURA."""
    eventos = [{"id": "e1", "rutAutor": MEDICO, "tipo": "NOTA"}, _historia(KINE)]
    assert _sinc(pedir, eventos=eventos) == {"ok": False, "error": "SOLO_LECTURA"}
    eventos = [_historia(KINE), {"id": "e1", "rutAutor": MEDICO, "tipo": "NOTA"}]
    assert _sinc(pedir, eventos=eventos) == {"ok": False, "error": "SOLO_MEDICO"}


@con_bases
def test_el_kine_sigue_subiendo_todo_lo_demas(pedir, dotacion):
    r = _sinc(pedir, controles=[{"id": "c1", "rutAutor": KINE}], eventos=[{"id": "e1", "rutAutor": KINE, "tipo": "NOTA"}],
              paraRce=[{"id": "p1", "autor": KINE, "evento": "NOTA"}])
    assert r["ok"] is True
    # rutAutor gana sobre autor, como `rutAutor || rutTitular || autor`
    assert _sinc(pedir, controles=[{"id": "c9", "rutAutor": KINE, "autor": MEDICO}])["ok"] is True


@con_bases
def test_en_paraRce_solo_cuenta_autor(pedir, dotacion):
    """En paraRce Diego mira solo `autor` para el médico (no rutAutor): un ítem con rutAutor de médico y autor de kine
    pasa."""
    assert _sinc(pedir, paraRce=[{"id": "p1", "rutAutor": MEDICO, "autor": KINE, "evento": "NOTA"}])["ok"] is True


@con_bases
def test_el_rol_del_pedido_no_cuenta(pedir, dotacion):
    """Un kine que se declara médico en el pedido no sube una historia médica: el rol es el de la dotación."""
    ev = _historia(KINE, rol="MEDICO")
    assert _sinc(pedir, eventos=[ev], rol="MEDICO") == {"ok": False, "error": "SOLO_MEDICO"}


@con_bases
def test_supervision_sigue_antes_que_el_medico(pedir, dotacion):
    from rce.logica import repo
    repo.insertar("MOVIL_USUARIOS", {"correo": "superv.uno@inventado.test", "nombre": "Superv Uno", "rol": "SUPERVISION"})
    lote = {"eventos": [_historia(KINE)], "paraRce": [{"id": "p1", "autor": "superv.uno@inventado.test"}]}
    assert _sinc(pedir, **lote) == {"ok": False, "error": "SOLO_LECTURA"}
    assert auditoria() == [("superv.uno@inventado.test", "rechazo_solo_lectura", "paraRce")]
