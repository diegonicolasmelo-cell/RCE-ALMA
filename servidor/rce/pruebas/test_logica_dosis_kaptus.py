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
    assert tc.bombas_kaptus(7) == ["7"]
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
