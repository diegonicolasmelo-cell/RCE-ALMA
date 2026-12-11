"""Diego 7.23 (734cdd5): las dosis del celular en el texto de la evolución.

KAP_OTRAS_DETALLE (el resto de las bombas) entra por el mismo filtro del lote que KAP_SED_DETALLE y KAP_DVA_DETALLE
(tope de 200, sin RUT), vale la del ÚLTIMO control del turno como las otras infusiones, y el texto la trocea igual
que _textoBombasKaptus. La paridad de punta a punta del texto está en 2d/2_02_vm_texto.
"""
from rce.logica import evoluciones_lectura as el
from rce.logica import kaptus_lote as kl
from rce.logica import texto_clinico as tc


def test_otras_bombas_pasan_por_el_filtro_del_lote():
    assert "KAP_OTRAS_DETALLE" in kl.KAPTUS_CAMPOS
    assert kl.KAPTUS_CAMPOS.index("KAP_OTRAS_DETALLE") == kl.KAPTUS_CAMPOS.index("KAP_SED_DETALLE") + 1
    limpio = kl.limpiar_datos({"KAP_OTRAS_DETALLE": "  Nitroglicerina 0,5 mcg/kg/min " + "x" * 300})
    assert limpio == {"KAP_OTRAS_DETALLE": ("Nitroglicerina 0,5 mcg/kg/min " + "x" * 300)[:200]}
    assert kl.limpiar_datos({"KAP_OTRAS_DETALLE": "Amiodarona 20.111.222-2"}) == {}


def test_otras_bombas_valen_las_del_ultimo_control(monkeypatch):
    def control(hora, datos):
        return {"TURNO_KEY": "2026-12-12-Dia", "ESTADO": "vigente", "HORA_TOMA": f"2026-12-12 {hora}",
                "FIRMA": "KU1", "datos": datos}
    controles = [control("09:00", {"KAP_OTRAS_DETALLE": "Nitroglicerina 1 mcg/kg/min", "KAP_FC": 90}),
                 control("11:00", {"KAP_FC": 95})]
    monkeypatch.setattr(el, "controles_de_episodio", lambda pid: controles)
    monkeypatch.setattr(el, "eventos_de_episodio", lambda pid: [])
    assert "KAP_OTRAS_DETALLE" not in el._kaptus_del_turno("pid-inventado-1", "2026-12-12-Dia")["datos"]
    controles[1]["datos"]["KAP_OTRAS_DETALLE"] = "Amiodarona 900 mg/24h"
    assert el._kaptus_del_turno("pid-inventado-1", "2026-12-12-Dia")["datos"]["KAP_OTRAS_DETALLE"] == \
        "Amiodarona 900 mg/24h"


def test_bombas_kaptus_como_diego():
    assert tc.bombas_kaptus("Fentanilo 1,2 mcg/kg/h (esc. 2) · Propofol 2 mg/kg/h") == \
        ["fentanilo 1,2 mcg/kg/h", "propofol 2 mg/kg/h"]
    assert tc.bombas_kaptus("  ·  · Cisatracurio 2 mcg/kg/min  ") == ["cisatracurio 2 mcg/kg/min"]
    assert tc.bombas_kaptus("Insulina (esc. 1)\n") == ["insulina"]
    assert tc.bombas_kaptus(None) == [] and tc.bombas_kaptus(0) == [] and tc.bombas_kaptus("") == []
    assert tc.bombas_kaptus(7) == []   # revisión del PR #77: lo que no es texto no se narra (Diego: «7»)
    assert tc.y_lista([]) == "" and tc.y_lista(["a"]) == "a" and tc.y_lista(["a", "b", "c"]) == "a, b y c"


def test_texto_con_dosis_y_sin_dosis_baja_media_alta():
    d = {"TURNO": "Dia", "DIA_ESTADIA": 3, "SED_TIPO": "Escalón 2", "SED_SAS": "3",
         "KAP_SED_DETALLE": "Fentanilo 1,2 mcg/kg/h · Propofol 2 mg/kg/h", "HEMO_ESTADO": "Estable",
         "HEMO_DVA": "DVA dosis media", "KAP_DVA_DETALLE": "Noradrenalina 0,1 mcg/kg/min",
         "KAP_OTRAS_DETALLE": "Nitroglicerina 0,5 mcg/kg/min"}
    t = tc.generar_texto_evolucion(d)
    assert "Sedado con fentanilo 1,2 mcg/kg/h y propofol 2 mg/kg/h, SAS 3." in t
    assert "HDN estable con noradrenalina 0,1 mcg/kg/min." in t
    assert "\nNitroglicerina en BIC a 0,5 mcg/kg/min.\n" in t
    d.pop("KAP_DVA_DETALLE")
    t = tc.generar_texto_evolucion(d)
    assert "HDN estable c/DVA." in t and "dosis media" not in t


# --- Revisión del PR #77 ----------------------------------------------------------------------------------------------

def test_bombas_kaptus_descarta_lo_que_no_es_texto():
    """Un entero > 1e308 daba OverflowError en js.texto; ahora lo que no es str no se narra (Diego: String(x))."""
    for raro in (10 ** 400, 7, 1.5, True, ["a"], {"a": 1}, float("inf")):
        assert tc.bombas_kaptus(raro) == []
    d = {"TURNO": "Dia", "HEMO_ESTADO": "Estable", "HEMO_DVA": "DVA dosis alta", "KAP_DVA_DETALLE": 10 ** 400,
         "KAP_OTRAS_DETALLE": 10 ** 400, "SED_TIPO": "Escalón 1", "KAP_SED_DETALLE": 10 ** 400}
    t = tc.generar_texto_evolucion(d)
    assert "HDN estable c/DVA." in t and "BIC" not in t


def test_detalle_con_codigo_o_rut_no_entra_al_lote_del_celular():
    for k in ("KAP_SED_DETALLE", "KAP_DVA_DETALLE", "KAP_OTRAS_DETALLE"):
        for malo in ("<b>Amiodarona 1 mg/h</b>", 'Nitro "0,5"', "Nitro '0,5'", "Nitro `x`", "Nitro \\ 1",
                     "Nitro\n1 mg/h", "Nitro\x7f", "Amiodarona 12.345.678-5"):
            assert kl.limpiar_datos({k: malo}) == {}, (k, malo)
        for no_texto in (10 ** 400, 7, 1.5, True):
            assert kl.limpiar_datos({k: no_texto}) == {}, (k, no_texto)
        assert kl.limpiar_datos({k: "Nitroglicerina 0,5 mcg/kg/min · Amiodarona 900 mg/24h"}) == \
            {k: "Nitroglicerina 0,5 mcg/kg/min · Amiodarona 900 mg/24h"}


def test_detalle_con_codigo_o_rut_no_llega_al_texto_por_guardar_evolucion():
    """Por GUARDAR_EVOLUCION el KAP_*_DETALLE lo manda el cliente sin pasar por el lote: el texto aplica el mismo filtro."""
    base = {"TURNO": "Dia", "HEMO_ESTADO": "Estable", "HEMO_DVA": "DVA dosis baja", "SED_TIPO": "Escalón 2"}
    for malo in ("<b>Amiodarona 1 mg/h</b>", "Noradrenalina 12345678-5", "Nitro\" onmouseover=x"):
        t = tc.generar_texto_evolucion({**base, "KAP_SED_DETALLE": malo, "KAP_DVA_DETALLE": malo,
                                        "KAP_OTRAS_DETALLE": malo})
        assert "<" not in t and "12345678" not in t and '"' not in t and "BIC" not in t
        assert "HDN estable c/DVA." in t


def test_guardar_evolucion_rechaza_detalle_con_codigo_rut_o_no_texto():
    from rce.api.acciones import evoluciones_escritura as acc
    base = {"ID_CAMA": "1", "TURNO_KEY": "2026-12-12-Dia", "PLAN_FIRMA_KINE": "KU1"}
    for k in ("KAP_SED_DETALLE", "KAP_DVA_DETALLE", "KAP_OTRAS_DETALLE"):
        for malo, frase in (("<b>Amiodarona</b>", "no acepta <"), (7, "debe ser texto"),
                            ("Nitro 12.345.678-5", "no acepta un RUT")):
            r = acc.guardar_evolucion({**base, k: malo}, {"email": "kine.uno@inventado.test"}, None)
            assert r["ok"] is False and k in r["error"] and frase in r["error"], (k, malo, r)
            assert "12.345.678" not in r["error"] and "Amiodarona" not in r["error"]
    assert acc._revisar_detalles({**base, "KAP_OTRAS_DETALLE": "Nitroglicerina 0,5 mcg/kg/min"}) is None
