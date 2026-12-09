from tens.logica.vigentes import cadena_anulada, indice, resolver, vigentes

from .fabrica import iso, reg


def ids(rs):
    return sorted(r["id"] for r in rs)


def test_sin_correcciones_deja_todo():
    assert ids(vigentes([reg(id="a"), reg(id="b")])) == ["a", "b"]


def test_una_correccion_reemplaza_al_original():
    assert ids(vigentes([reg(id="a", ml=350), reg(id="a2", corrige="a", ml=150)])) == ["a2"]


def test_cadena_de_dos_correcciones_resuelve_al_ultimo():
    r = vigentes([reg(id="a", ml=350), reg(id="a2", corrige="a", ml=150), reg(id="a3", corrige="a2", ml=250)])
    assert ids(r) == ["a3"]


def test_una_anulacion_hace_desaparecer_la_cadena():
    r = vigentes([reg(id="a"), reg(id="a2", corrige="a", ml=150),
                  reg(id="x", corrige="a2", anulado=True, ml=None, motivo="error")])
    assert r == []


def test_anulado_sin_a_quien_anular_no_queda_vigente():
    assert vigentes([reg(id="x", anulado=True, ml=None)]) == []


def test_rivales_vale_recibido_en_mayor():
    r = vigentes([reg(id="a", recibidoEn=iso(8, 9)),
                  reg(id="b1", corrige="a", ml=111, recibidoEn=iso(8, 10, 5)),
                  reg(id="b2", corrige="a", ml=222, recibidoEn=iso(8, 10, 1))])
    assert ids(r) == ["b1"]


def test_correccion_sin_recibido_en_gana_a_cualquiera_recibida():
    r = vigentes([reg(id="a"), reg(id="b1", corrige="a", recibidoEn=iso(8, 23)),
                  reg(id="b2", corrige="a", recibidoEn=None)])
    assert ids(r) == ["b2"]


def test_mas_nuevo_empate_gana_id_mayor():
    r = vigentes([reg(id="a"), reg(id="z", corrige="a", recibidoEn=iso(8, 10)),
                  reg(id="m", corrige="a", recibidoEn=iso(8, 10))])
    assert ids(r) == ["z"]


def test_si_la_rival_ganadora_es_anulacion_la_cadena_desaparece():
    r = vigentes([reg(id="a"), reg(id="b1", corrige="a", ml=50, recibidoEn=iso(8, 10)),
                  reg(id="b2", corrige="a", anulado=True, ml=None, recibidoEn=iso(8, 11))])
    assert r == []


def test_correccion_a_id_ausente_cuenta_como_raiz():
    assert ids(vigentes([reg(id="b", corrige="no-esta")])) == ["b"]


def test_cadena_con_ciclo_no_se_cuelga():
    # a corrige b, b corrige a: ninguna es raíz, no queda nada ni se cuelga.
    assert vigentes([reg(id="a", corrige="b"), reg(id="b", corrige="a")]) == []


def test_ciclo_colgado_de_una_raiz_termina():
    ix = indice([reg(id="r"), reg(id="a", corrige="r"), reg(id="b", corrige="a")])
    ix.hijos["a"] = [ix.por_id["r"]]  # ciclo fabricado a mano: r → a → r
    assert resolver(ix.por_id["r"], ix.hijos)["id"] == "a"


def test_no_muta_la_entrada():
    entrada = [reg(id="a"), reg(id="a2", corrige="a")]
    copia = [dict(r) for r in entrada]
    vigentes(entrada)
    assert entrada == copia


def test_cadena_anulada():
    ix = indice([reg(id="a"), reg(id="a2", corrige="a"),
                 reg(id="x", corrige="a2", anulado=True, ml=None), reg(id="b")])
    assert cadena_anulada(ix, "a") and cadena_anulada(ix, "a2") and cadena_anulada(ix, "x")
    assert not cadena_anulada(ix, "b")


def test_indice_ultimo_id_repetido_gana():
    ix = indice([reg(id="a", ml=1), reg(id="a", ml=2)])
    assert ix.por_id["a"]["ml"] == 2 and len(ix.raices) == 1
