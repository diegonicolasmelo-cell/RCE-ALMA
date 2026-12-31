from tens.logica.registro import normalizar

from .fabrica import iso


def perdida(**p):
    b = {"id": "r1", "pid": "pid-01", "cama": 7, "tipo": "PERDIDA", "horaControl": iso(8, 14, 50),
         "clase": "DIURESIS", "ml": 300}
    b.update(p)
    return b


def temp(**p):
    b = {"id": "t1", "pid": "pid-01", "cama": 7, "tipo": "TEMPERATURA", "horaControl": iso(8, 14, 50),
         "tempC": 37.2}
    b.update(p)
    return b


def test_pierde_valida_queda_con_todos_los_campos_y_valores_por_defecto():
    assert normalizar(perdida()) == {
        "id": "r1", "pid": "pid-01", "cama": 7, "tipo": "PERDIDA", "horaControl": iso(8, 14, 50),
        "tempC": None, "clase": "DIURESIS", "ml": 300, "detalle": None, "noMedida": None, "obs": None, "autor": "",
        "corrige": None, "anulado": False, "motivo": None, "recibidoEn": None, "revisar": False}


def test_descarta_campos_ajenos_y_no_deja_pasar_autor_ni_recibido_en():
    r = normalizar(perdida(nombre="X", autor="otro@x.cl", recibidoEn=iso(1, 1), revisar=True))
    assert "nombre" not in r and r["autor"] == "" and r["recibidoEn"] is None and r["revisar"] is False


def test_normalizar_redondea_temp_a_un_decimal():
    # misma regla que Math.round(x*10)/10: 36.55 → 36.6 (el round de Python daría 36.5 o 36.6 según el par)
    assert normalizar(temp(tempC=36.55))["tempC"] == 36.6
    assert normalizar(temp(tempC=36.54))["tempC"] == 36.5
    assert normalizar(temp(tempC=37))["tempC"] == 37 and isinstance(normalizar(temp(tempC=37.0))["tempC"], int)
    assert normalizar(temp(tempC=36.25))["tempC"] == 36.3  # JS: Math.round(362.5)=363


def test_numeros_salen_como_json_de_la_app():
    r = normalizar(perdida(cama=1.0, ml=300.0))
    assert r["cama"] == 1 and isinstance(r["cama"], int) and isinstance(r["ml"], int)


def test_hora_se_normaliza_a_utc_con_milisegundos():
    assert normalizar(perdida(horaControl="2026-12-10T09:00:00-03:00"))["horaControl"] == "2026-12-10T12:00:00.000Z"


def test_normalizar_hora_sin_zona_es_none():  # Foco 4 / diferencia deliberada 5
    assert normalizar(perdida(horaControl="2026-12-10T09:00:00")) is None
    assert normalizar(perdida(horaControl="ayer")) is None
    assert normalizar(perdida(horaControl=None)) is None
    assert normalizar(perdida(horaControl=12345)) is None


def test_forma_invalida_es_none():
    assert normalizar(None) is None and normalizar([]) is None and normalizar("x") is None
    assert normalizar(perdida(pid="")) is None
    assert normalizar(perdida(pid="x" * 65)) is None
    assert normalizar(perdida(pid=5)) is None
    assert normalizar(perdida(cama="7")) is None
    assert normalizar(perdida(cama=True)) is None
    assert normalizar(perdida(tipo="OTRO")) is None
    assert normalizar(perdida(clase="XX")) is None
    assert normalizar(perdida(corrige="")) is None
    assert normalizar(perdida(corrige="x" * 65)) is None
    assert normalizar(temp(tempC="37")) is None
    assert normalizar(perdida(obs=5)) is None
    assert normalizar(perdida(motivo=[])) is None
    assert normalizar(perdida(noMedida=1)) is None


def test_ml_debe_ser_entero_positivo():
    for malo in (12.5, 0, -5, "300", True):
        assert normalizar(perdida(ml=malo)) is None, malo
    # Logica.gs no pone tope a ml ni a tempC: eso lo decide la app (confirmar), no el servidor.
    assert normalizar(perdida(ml=2001))["ml"] == 2001
    assert normalizar(temp(tempC=46))["tempC"] == 46


def test_normalizar_perdida_sin_ml_ni_no_medida_es_none():
    assert normalizar(perdida(ml=None)) is None
    assert normalizar(perdida(ml=None, noMedida="   ")) is None
    assert normalizar(perdida(clase=None)) is None


def test_perdida_sin_medir_con_texto_es_valida():
    r = normalizar(perdida(ml=None, noMedida="abundante", clase="DEPOSICION"))
    assert r["noMedida"] == "abundante" and r["ml"] is None


def test_temperatura_sin_valor_es_none():
    assert normalizar(temp(tempC=None)) is None


def test_normalizar_anulacion_sin_corrige_es_none():
    assert normalizar(perdida(anulado=True, ml=None, motivo="x")) is None


def test_anulacion_con_corrige_no_pide_valores():
    r = normalizar(perdida(anulado=True, ml=None, clase=None, corrige="a", motivo="otra cama"))
    assert r["anulado"] is True and r["corrige"] == "a" and r["motivo"] == "otra cama"
    # anulado solo vale si es exactamente true
    assert normalizar(perdida(anulado="true"))["anulado"] is False


def test_textos_se_recortan_y_vacios_son_none():
    r = normalizar(perdida(ml=None, noMedida="y" * 100, obs="  " + "x" * 200, motivo="   "))
    assert r["noMedida"] == "y" * 60 and r["obs"] == "x" * 140 and r["motivo"] is None


def test_recorte_cuenta_unidades_utf16_como_js():
    r = normalizar(perdida(obs="😀" * 100))  # cada emoji pesa 2 en JS: caben 70 en 140
    assert r["obs"] == "😀" * 70


def test_texto_largo_con_sustituto_suelto_no_lanza():  # revisión final, Important 1
    r = normalizar(perdida(ml=None, noMedida="y" * 59 + "\ud83d", obs="x" * 139 + "\ud83d"))
    assert r["obs"] == "x" * 139 + "\ud83d" and r["noMedida"] == "y" * 59 + "\ud83d"  # sincronizar lo rechaza


def test_numero_gigante_es_rechazo_limpio_no_excepcion():
    assert normalizar(perdida(cama=10 ** 400)) is None
    assert normalizar(perdida(ml=10 ** 400)) is None
    assert normalizar(temp(tempC=10 ** 400)) is None


def test_hora_fuera_de_rango_es_none():
    assert normalizar(perdida(horaControl="0001-01-01T00:00:00+01:00")) is None


def test_largo_de_pid_y_corrige_en_unidades_utf16():
    assert normalizar(perdida(pid="😀" * 32))["pid"] == "😀" * 32       # 64 unidades: cabe
    assert normalizar(perdida(pid="😀" * 33)) is None                   # 66 unidades
    assert normalizar(perdida(corrige="😀" * 33, anulado=True, ml=None)) is None


def test_texto_se_recorta_con_trim_de_js():
    assert normalizar(perdida(obs="﻿ x ﻿"))["obs"] == "x"
    assert normalizar(perdida(obs="\x1cx\x1c"))["obs"] == "\x1cx\x1c"
    assert normalizar(perdida(obs="﻿  ")) ["obs"] is None


def test_temp_que_redondeada_es_infinita_se_rechaza_sin_excepcion():
    # Logica.gs daría Infinity (que JSON vuelve null); el servidor rechaza (ver LEEME).
    assert normalizar(temp(tempC=1e308)) is None
    assert normalizar(temp(tempC=2 ** 1023)) is None
    assert normalizar(temp(tempC=2 ** 1024 - 1)) is None


def test_ints_que_en_js_serian_infinity_no_son_numero():
    assert normalizar(perdida(cama=2 ** 1024 - 1)) is None
    assert normalizar(perdida(ml=2 ** 1024 - 1)) is None
    assert normalizar(perdida(cama=10 ** 300))["cama"] == 10 ** 300  # cabe en double


# --- R6: otra pérdida con detalle obligatorio ---

def otra(**p):
    return perdida(**{"clase": "OTRA", "detalle": "ostomía inventada", **p})


def test_otra_con_detalle_y_ml():
    r = normalizar(otra(detalle="  ostomía inventada "))
    assert r["clase"] == "OTRA" and r["ml"] == 300 and r["detalle"] == "ostomía inventada"


def test_otra_exige_detalle():
    assert normalizar(perdida(clase="OTRA")) is None
    for vacio in (None, "", "   ", "\ufeff \n"):
        assert normalizar(otra(detalle=vacio)) is None, repr(vacio)


def test_otra_exige_ml():
    assert normalizar(otra(ml=None)) is None
    assert normalizar(otra(ml=None, noMedida="abundante")) is None


def test_detalle_de_tipo_equivocado_es_none():
    for malo in (5, True, False, [], {}, ["x"]):
        assert normalizar(otra(detalle=malo)) is None, malo
        assert normalizar(perdida(detalle=malo)) is None, malo


def test_detalle_solo_con_otra():
    for clase in ("DIURESIS", "VOMITO", "DEPOSICION", "DRENAJE", "SNG"):
        assert normalizar(perdida(clase=clase, detalle="algo")) is None, clase
        assert normalizar(perdida(clase=clase, detalle="  "))["detalle"] is None, clase  # vacío = ausente
    assert normalizar(temp(detalle="algo")) is None
    assert normalizar(temp(detalle="algo", clase="OTRA")) is None  # una temperatura no lleva detalle


def test_detalle_con_rut_se_rechaza():
    for malo in ("drenaje 12.345.678-5", "12345678-5", "12345678K", "x 1.234.567 – k"):
        assert normalizar(otra(detalle=malo)) is None, malo
    assert normalizar(otra(detalle="drenaje 2 de 12"))["detalle"] == "drenaje 2 de 12"


def test_detalle_con_rut_partido_por_el_recorte_se_rechaza():
    # El recorte a 40 dejaría «…12.345.6»: la regla se mira sobre el texto completo.
    assert normalizar(otra(detalle="x" * 31 + " 12.345.678-5")) is None
    assert normalizar(otra(detalle="x" * 60 + " 12.345.678-5")) is None
    assert normalizar(otra(detalle=" " * 50 + "12.345.678-5")) is None


def test_detalle_que_parece_rut_solo_despues_del_recorte_se_rechaza():
    # Completo no calza (sigue una letra tras el dígito verificador); recortado a 40 sí.
    assert normalizar(otra(detalle="x" * 27 + " 12.345.678-5abc")) is None


def test_detalle_se_recorta_a_40():
    assert normalizar(otra(detalle="y" * 41))["detalle"] == "y" * 40
    assert normalizar(otra(detalle="y" * 40))["detalle"] == "y" * 40
    assert normalizar(otra(detalle="😀" * 30))["detalle"] == "😀" * 20  # 40 unidades UTF-16


def test_vomito_viejo_se_lee():
    for clase in ("VOMITO", "DEPOSICION", "DRENAJE", "SNG"):
        r = normalizar(perdida(clase=clase))
        assert r["clase"] == clase and r["ml"] == 300 and r["detalle"] is None
        assert normalizar(perdida(clase=clase, ml=None, noMedida="abundante"))["noMedida"] == "abundante"


def test_anular_una_otra_antigua_sin_detalle_ni_ml():
    b = perdida(clase="OTRA", ml=None, anulado=True, corrige="a", motivo="error")
    assert normalizar(b)["anulado"] is True and normalizar(b)["detalle"] is None
    assert normalizar({**b, "detalle": "ostomía inventada"})["detalle"] == "ostomía inventada"
    assert normalizar({**b, "detalle": "12.345.678-5"}) is None
    assert normalizar({**b, "detalle": "algo", "clase": "DIURESIS"}) is None
    assert normalizar({**b, "detalle": "algo", "clase": None}) is None
    assert normalizar({**b, "detalle": 5}) is None


def test_otra_medida_no_lleva_sin_medir():
    """Las sumas cuentan como «sin medir» todo lo que trae noMedida: esos mL se perderían del total sin aviso."""
    assert normalizar(otra(noMedida="abundante")) is None
    assert normalizar(otra(noMedida="  "))["ml"] == 300  # en blanco = ausente
    assert normalizar(perdida(noMedida="aprox"))["ml"] == 300  # las demás clases siguen como en Logica.gs
