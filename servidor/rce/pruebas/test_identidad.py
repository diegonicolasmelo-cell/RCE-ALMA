"""T3: cifrado de nombre y RUT y huellas con llave (diseño de la mudanza, 6.3)."""
import pytest
from django.core.exceptions import ImproperlyConfigured

from rce import identidad

NOMBRE = "Ñandú Güemes-Muñoz 🫁"


def test_cifrar_y_descifrar_devuelve_lo_mismo():
    for valor in (NOMBRE, "99.990.001-5", 99990011, True, 3.5):
        cifrado = identidad.cifrar(valor)
        assert identidad.descifrar(cifrado) == valor
        assert type(identidad.descifrar(cifrado)) is type(valor)


def test_el_cifrado_no_contiene_el_original_y_cambia_cada_vez():
    cifrado = identidad.cifrar(NOMBRE)
    assert "Ñandú" not in cifrado and "Muñoz" not in cifrado
    assert identidad.cifrar(NOMBRE) != cifrado  # con vector aleatorio: dos cifrados del mismo nombre no se parecen


def test_vacio_queda_vacio():
    assert identidad.cifrar("") == "" and identidad.cifrar(None) == ""
    assert identidad.descifrar("") == ""


def test_con_otra_llave_no_abre_y_el_error_no_trae_el_dato(settings):
    cifrado = identidad.cifrar(NOMBRE)
    settings.RCE_LLAVE_IDENTIDAD = "otra-llave-de-prueba"
    with pytest.raises(identidad.ErrorDeIdentidad) as error:
        identidad.descifrar(cifrado)
    assert "Ñandú" not in str(error.value) and cifrado not in str(error.value)
    with pytest.raises(identidad.ErrorDeIdentidad):
        identidad.descifrar("esto-no-es-un-cifrado")


def test_huella_del_rut_iguala_las_formas_de_escribirlo():
    huella = identidad.huella_rut("12.345.678-5")
    assert huella == identidad.huella_rut("12345678-5") == identidad.huella_rut("123456785")
    assert huella == identidad.huella_rut(" 012.345.678-5 ")
    assert identidad.huella_rut("9.999.999-k") == identidad.huella_rut("9999999K")
    assert huella != identidad.huella_rut("12.345.678-6")
    assert identidad.huella_rut("") == "" and identidad.huella_rut(None) == ""
    assert len(huella) == 64 and "12345678" not in huella


def test_la_huella_depende_de_su_llave_y_no_de_la_de_cifrado(settings):
    antes = identidad.huella_rut("12.345.678-5")
    settings.RCE_LLAVE_IDENTIDAD = "otra-llave-de-cifrado"
    assert identidad.huella_rut("12.345.678-5") == antes
    settings.RCE_LLAVE_HUELLA_RUT = "otra-llave-de-huella"
    assert identidad.huella_rut("12.345.678-5") != antes


def test_sin_llave_no_cifra(settings):
    settings.RCE_LLAVE_IDENTIDAD = ""
    with pytest.raises(ImproperlyConfigured, match="RCE_LLAVE_IDENTIDAD"):
        identidad.cifrar(NOMBRE)
    settings.RCE_LLAVE_HUELLA_RUT = ""
    with pytest.raises(ImproperlyConfigured, match="RCE_LLAVE_HUELLA_RUT"):
        identidad.huella_rut("1-9")
