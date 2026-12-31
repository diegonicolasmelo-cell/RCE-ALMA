from tens.logica.sumas import CLASES, totales

from .fabrica import ZONA, PACIENTE, f, iso, reg
from tens.logica.tiempo import CONFIG_POR_DEFECTO as C

AHORA = f(8, 15)  # turno día del 8
TRES = [reg(id="a", ml=100, horaControl=iso(8, 9)), reg(id="b", ml=200, horaControl=iso(8, 11)),
        reg(id="c", ml=350, horaControl=iso(8, 14))]


def tot(regs, ahora=AHORA, config=C):
    return totales(regs, PACIENTE, ahora, config, ZONA)


def test_clases():
    assert CLASES == ["DIURESIS", "VOMITO", "DEPOSICION", "DRENAJE", "SNG", "OTRA"]


def test_tres_diuresis_suman_650():
    t = tot(TRES)
    assert t["turno"]["ml"] == 650 and t["turno"]["porClase"]["DIURESIS"] == 650
    assert t["turno"]["porClase"]["VOMITO"] == 0 and t["dia"]["ml"] == 650 and t["ingreso"]["ml"] == 650


def test_deposicion_sin_medir_se_cuenta_aparte():
    t = tot(TRES + [reg(id="d", clase="DEPOSICION", ml=None, noMedida="abundante", horaControl=iso(8, 12))])
    assert t["turno"]["sinMedir"]["DEPOSICION"] == 1 and t["turno"]["ml"] == 650
    assert t["turno"]["porClase"]["DEPOSICION"] == 0


def test_corregir_350_a_150_deja_450():
    assert tot(TRES + [reg(id="c2", corrige="c", ml=150, horaControl=iso(8, 14))])["turno"]["ml"] == 450


def test_anulacion_se_descuenta():
    t = tot(TRES + [reg(id="x", corrige="b", anulado=True, ml=None, motivo="otra cama", horaControl=iso(8, 11))])
    assert t["turno"]["ml"] == 450


def test_cadena_de_dos_correcciones_vale_la_ultima():
    assert tot(TRES + [reg(id="c2", corrige="c", ml=150), reg(id="c3", corrige="c2", ml=50)])["turno"]["ml"] == 350


def test_rivales_vale_recibido_en_mayor_sin_suma_doble():
    t = tot(TRES + [reg(id="c2", corrige="c", ml=150, recibidoEn=iso(8, 14, 30)),
                    reg(id="c3", corrige="c", ml=10, recibidoEn=iso(8, 14, 20))])
    assert t["turno"]["ml"] == 450


def test_foco_2_dos_telefonos_corrigen_el_mismo_registro():
    original = reg(id="c", ml=350, horaControl=iso(8, 14), recibidoEn=iso(8, 14, 1))
    sin_subir = tot([original, reg(id="tel-a", corrige="c", ml=150, horaControl=iso(8, 14)),
                     reg(id="tel-b", corrige="c", ml=250, horaControl=iso(8, 14))])
    assert sin_subir["turno"]["ml"] in (150, 250)
    subidas = tot([original,
                   reg(id="tel-a", corrige="c", ml=150, horaControl=iso(8, 14), recibidoEn=iso(8, 14, 40)),
                   reg(id="tel-b", corrige="c", ml=250, horaControl=iso(8, 14), recibidoEn=iso(8, 14, 30))])
    assert subidas["turno"]["ml"] == 150


def test_foco_1_con_ahora_0810_un_registro_de_0750_no_entra_en_turno_ni_dia():
    t = tot([reg(id="n", ml=300, horaControl=iso(8, 7, 50))], f(8, 8, 10))
    assert (t["turno"]["ml"], t["dia"]["ml"], t["ingreso"]["ml"]) == (0, 0, 300)


def test_registro_anterior_al_ingreso_no_suma():
    assert tot([reg(id="v", ml=500, horaControl=iso(5, 13))])["ingreso"]["ml"] == 0


def test_dia_de_balance_incluye_la_noche_anterior():
    regs = [reg(id="d1", ml=100, horaControl=iso(7, 10)), reg(id="n1", ml=200, horaControl=iso(8, 2)),
            reg(id="n2", ml=300, horaControl=iso(7, 22))]
    t = tot(regs, f(8, 2, 10))
    assert t["turno"]["ml"] == 500 and t["dia"]["ml"] == 600


def test_solo_suma_al_paciente_pedido_y_temperaturas_no_suman():
    t = tot([reg(id="o", pid="pid-02", ml=900),
             reg(id="t", tipo="TEMPERATURA", tempC=38.2, clase=None, ml=None)])
    assert t["ingreso"]["ml"] == 0


def test_no_suma_ante_la_duda():
    t = tot([reg(id="q1", ml=10.5), reg(id="q2", ml=0), reg(id="q3", ml=-20),
             reg(id="q4", ml=80, noMedida="aprox")])
    assert t["turno"]["ml"] == 0 and t["turno"]["sinMedir"]["DIURESIS"] == 1


def test_ml_float_entero_cuenta_y_sale_entero():
    t = tot([reg(id="q", ml=120.0)])
    assert t["turno"]["ml"] == 120 and isinstance(t["turno"]["ml"], int)


def test_en_cero_cuando_no_hay_perdidas():
    t = tot([])
    assert t["turno"]["ml"] == 0 and all(n == 0 for n in t["dia"]["sinMedir"].values())


def test_totales_igual_que_el_nucleo():
    """Los 12 registros de «tensTotales = totales del núcleo»; esperados generados con src/tens/core/sumas.ts."""
    paciente = {"pid": "pid-01", "cama": 1, "ingreso": iso(6, 14), "sexo": "F", "rangoEdad": "60–64",
                "ocupando": True, "vistoEn": iso(8, 10)}

    def r(id, h, **p):
        return reg(id=id, horaControl=h, **p)

    regs = [
        r("01", iso(8, 9), ml=100, recibidoEn=iso(8, 9, 5)),
        r("02", iso(8, 9, 30), ml=200, recibidoEn=iso(8, 9, 35)),
        r("03", iso(8, 9, 40), ml=350, recibidoEn=iso(8, 9, 45)),
        r("04", iso(8, 9, 40), ml=150, corrige="03", recibidoEn=iso(8, 9, 50)),
        r("05", iso(8, 9, 40), ml=120, corrige="04", recibidoEn=iso(8, 9, 55)),
        r("06", iso(8, 9, 30), ml=250, corrige="02", recibidoEn=iso(8, 9, 58)),
        r("07", iso(8, 9, 30), ml=180, corrige="02", recibidoEn=iso(8, 9, 57)),
        r("08", iso(8, 8, 30), clase="VOMITO", ml=80, recibidoEn=iso(8, 8, 35)),
        r("09", iso(8, 8, 30), clase="VOMITO", ml=80, corrige="08", anulado=True, motivo="duplicado",
          recibidoEn=iso(8, 8, 40)),
        r("10", iso(8, 9, 10), clase="DEPOSICION", ml=None, noMedida="abundante", recibidoEn=None),
        r("11", iso(8, 7, 50), clase="DRENAJE", ml=60, recibidoEn=iso(8, 8, 10)),
        r("12", iso(6, 10), ml=500, recibidoEn=iso(6, 10, 5)),
    ]

    def S(ml, dic, sin=None):
        s = {"ml": ml, "porClase": {c: 0 for c in CLASES}, "sinMedir": {c: 0 for c in CLASES}}
        s["porClase"].update(dic)
        s["sinMedir"].update(sin or {})
        return s

    dep = {"DEPOSICION": 1}
    ing = S(530, {"DIURESIS": 470, "DRENAJE": 60}, dep)
    dia = S(470, {"DIURESIS": 470}, dep)
    vacio = S(0, {})
    # 8-dic 10:00
    assert totales(regs, paciente, f(8, 10), C, ZONA) == {"turno": dia, "dia": dia, "ingreso": ing}
    # 9-dic 03:00 (noche; el día de balance sigue siendo el del 8)
    assert totales(regs, paciente, f(9, 3), C, ZONA) == {"turno": vacio, "dia": dia, "ingreso": ing}
    # 9-dic 08:00 con turnos de 9 y 21
    otras = {**C, "horaDia": 9, "horaNoche": 21}
    assert totales(regs, paciente, f(9, 8), otras, ZONA) == {"turno": vacio, "dia": dia, "ingreso": ing}


def test_config_parcial_se_completa_con_los_valores_por_defecto():
    # horaDia 10: el turno de día va de 10 a 20 y deja fuera el registro de las 09:00.
    t = totales(TRES, PACIENTE, AHORA, {"horaDia": 10}, ZONA)
    assert t["turno"]["ml"] == 550


def test_no_medida_solo_espacios_de_js_cuenta_como_vacia():
    t = tot([reg(id="e", ml=50, noMedida="﻿  "), reg(id="f", ml=70, noMedida="\x1c")])
    assert t["turno"]["ml"] == 50 and t["turno"]["sinMedir"]["DIURESIS"] == 1


def test_ml_gigante_no_lanza():
    assert tot([reg(id="g", ml=10 ** 400)])["turno"]["ml"] == 0


def test_revisar_no_suma():
    """R5: un control a revisar no se suma a nadie, ni en turno, ni en día, ni desde el ingreso."""
    t = tot(TRES + [reg(id="r", ml=300, horaControl=iso(8, 12), revisar=True)])
    assert (t["turno"]["ml"], t["dia"]["ml"], t["ingreso"]["ml"]) == (650, 650, 650)
    # Una anulación a revisar SÍ reemplaza a su original (650 → 450): `revisar` se filtra después de la vigencia, no
    # antes. Ella misma no suma nada (LEEME, diferencia 1).
    t = tot(TRES + [reg(id="x", corrige="b", anulado=True, ml=None, motivo="otra cama", revisar=True)])
    assert t["turno"]["ml"] == 450
