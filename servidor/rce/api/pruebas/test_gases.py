"""Familia 2j (gases): lo que la paridad no cubre. Todo inventado.

1. La puerta del importador (POST /rce/gases): cerrada sin llave, llave equivocada o de otra app, informes mal
   formados, solo POST.
2. Idempotencia del importador: un PDF que vuelve después de asignarlo o descartarlo, o que no se alcanzó a mover.
3. Nombre y RUT del informe no quedan en claro en ninguna tabla ni en la respuesta.
4. Endurecimientos de la pantalla: paciente desde la cama (patientId distinto), fechas y horas imposibles, valores
   que no son número, topes, `pids` que no es lista.
5. Todo o nada: si una escritura falla a mitad de la corrida no queda nada y se audita el error.
6. GET_GSA_DIA deja el registro de accesos.
7. El lector del texto (gsaParsear) en los casos de Diego."""
import hashlib
import json

import pytest
from django.db import connections

from rce import esquema
from rce.api.importador import TOPE_TEXTO
from rce.api.pruebas.test_despachador import AHORA, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import gases, repo
from rce.models import RegistroAcceso

LLAVE = "llave-gases-inventada"
NOMBRE, RUT = "NOMBRE SECRETO INVENTADO", "11.111.111-1"


def _informe(rut=RUT, peticion="900001", ingreso="10/12/2026 04:12:33"):
    return (f"LABORATORIO INVENTADO\nNombre : {NOMBRE}\nRUT : {rut}\nPetición : {peticion}\n"
            f"Fecha de Ingreso : {ingreso}\nGases Arteriales\npH 7.35\nPresión O2 80 mmHg\nFIO2 40 %\n")


@pytest.fixture
def llave(settings):
    settings.RCE_GASES_LLAVE_HASH = hashlib.sha256(LLAVE.encode()).hexdigest()
    return LLAVE


@pytest.fixture
def unidad(db):
    for i in range(1, 4):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})
    fila = repo.buscar_fila("CAMAS_ESTADO", "ID_CAMA", "1")
    repo.escribir_fila("CAMAS_ESTADO", fila, {"ID_CAMA": "1", "OCUPADA": True, "PATIENT_ID": "pid-inventado-1",
                                              "NOMBRE": NOMBRE, "RUT": RUT, "FECHA_INGRESO": "2026-12-01"})


@pytest.fixture
def importar(client, monkeypatch):
    from tens import reloj

    def _importar(informes, llave_=LLAVE, crudo=None):
        monkeypatch.setattr(reloj, "ahora", lambda: AHORA)
        cuerpo = crudo if crudo is not None else json.dumps({"llave": llave_, "informes": informes})
        r = client.post("/rce/gases", data=cuerpo, content_type="text/plain;charset=utf-8")
        assert r.status_code == 200
        return r.json()
    return _importar


def _crudo(hoja: str) -> str:
    conexion = connections[ALIAS]
    with conexion.cursor() as c:
        c.execute(f"SELECT * FROM {conexion.ops.quote_name(esquema.hoja(hoja).tabla)}")
        return json.dumps(c.fetchall(), default=str, ensure_ascii=False)


# --- 1. La puerta del importador -------------------------------------------------------------------------------------

@con_bases
def test_sin_llave_configurada_la_puerta_esta_cerrada(importar, unidad, settings):
    settings.RCE_GASES_LLAVE_HASH = ""
    r = importar([{"archivo": "a.pdf", "archivoId": "d1", "texto": _informe()}])
    assert r == {"ok": False, "error": "PUERTA_CERRADA", "codigo": "NO_AUTORIZADO"}
    assert repo.leer("GSA_IMPORTADAS") == []


@con_bases
@pytest.mark.parametrize("otra", ["otra-llave-inventada", "", None, 5])
def test_llave_equivocada_no_escribe(importar, unidad, llave, otra):
    r = importar([{"archivo": "a.pdf", "archivoId": "d1", "texto": _informe()}], llave_=otra)
    assert r == {"ok": False, "error": "Llave no válida.", "codigo": "NO_AUTORIZADO"}
    assert repo.leer("GSA_IMPORTADAS") == [] and repo.leer("AUDIT_LOG") == []


@con_bases
def test_la_llave_del_celular_no_abre_los_gases(importar, unidad, llave, settings):
    settings.MOVIL_LLAVE_HASH = hashlib.sha256(b"llave-movil-inventada").hexdigest()
    r = importar([{"archivo": "a.pdf", "archivoId": "d1", "texto": _informe()}], llave_="llave-movil-inventada")
    assert r["codigo"] == "NO_AUTORIZADO"


@con_bases
@pytest.mark.parametrize("informes", [
    None, [], "texto", [{"archivo": "a.pdf", "texto": "x"}], [{"archivo": "a.pdf", "archivoId": " ", "texto": "x"}],
    [{"archivo": "a.pdf", "archivoId": "d1", "texto": 5}], [{"archivo": ["a"], "archivoId": "d1", "texto": "x"}],
    [{"archivo": "a.pdf", "archivoId": "d1", "texto": "x" * (TOPE_TEXTO + 1)}], ["no es objeto"],
    [{"archivo": f"{i}.pdf", "archivoId": f"d{i}", "texto": "x"} for i in range(41)],
])
def test_informes_mal_formados_se_rechazan_sin_escribir(importar, unidad, llave, informes):
    r = importar(informes)
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r
    assert repo.leer("GSA_IMPORTADAS") == [] and repo.leer("AUDIT_LOG") == []


@con_bases
def test_solo_post_y_cuerpo_ilegible(client, importar, unidad, llave):
    assert client.get("/rce/gases").status_code == 405
    assert importar(None, crudo="{no es json")["codigo"] == "VALIDACION"


# --- 2. Idempotencia -------------------------------------------------------------------------------------------------

@con_bases
def test_un_pdf_asignado_o_descartado_que_vuelve_va_a_copiados_sin_escribir(importar, pedir, sesion, unidad, llave):
    sin = [{"archivo": "gsa1.pdf", "archivoId": "d1", "texto": _informe(rut="22.222.222-2")},
           {"archivo": "gsa2.pdf", "archivoId": "d2", "texto": _informe(rut="22.222.222-2", peticion="900002")}]
    r = importar(sin)
    assert [a["destino"] for a in r["data"]["archivos"]] == ["sin emparejar", "sin emparejar"]
    filas = repo.leer("GSA_IMPORTADAS")
    assert pedir("GSA_ASIGNAR", {"idGsa": filas[0]["ID_GSA"], "idCama": "1"}, token=sesion)["ok"] is True
    assert pedir("GSA_DESCARTAR", {"idGsa": filas[1]["ID_GSA"]}, token=sesion)["ok"] is True
    r = importar(sin)   # el Apps Script no los alcanzó a sacar de «sin emparejar»
    assert [a["destino"] for a in r["data"]["archivos"]] == ["copiados", "copiados"]
    assert r["data"]["repetidos"] == 2 and r["data"]["importados"] == []
    assert len(repo.leer("GSA_IMPORTADAS")) == 2


@con_bases
def test_un_pdf_sin_emparejar_que_vuelve_de_la_entrada_no_duplica_la_fila(importar, unidad, llave):
    item = [{"archivo": "gsa1.pdf", "archivoId": "d1", "texto": _informe(rut="22.222.222-2", peticion="")}]
    importar(item)
    r = importar(item)   # la respuesta anterior se perdió y el PDF sigue en la entrada
    assert r["data"]["sinEmparejar"] == [] and r["data"]["archivos"][0]["destino"] == "sin emparejar"
    assert len(repo.leer("GSA_IMPORTADAS")) == 1


@con_bases
def test_un_pdf_emparejado_sin_peticion_que_vuelve_no_se_carga_dos_veces(importar, unidad, llave):
    item = [{"archivo": "gsa1.pdf", "archivoId": "d1", "texto": _informe(peticion="")}]
    assert len(importar(item)["data"]["importados"]) == 1
    r = importar(item)
    assert r["data"]["importados"] == [] and r["data"]["archivos"][0]["destino"] == "copiados"
    assert len(repo.leer("GSA_IMPORTADAS")) == 1


# --- 3. Nombre y RUT -------------------------------------------------------------------------------------------------

@con_bases
def test_nombre_y_rut_del_informe_no_quedan_en_claro(importar, unidad, llave):
    r = importar([{"archivo": "gsa1.pdf", "archivoId": "d1", "texto": _informe()},
                  {"archivo": "gsa2.pdf", "archivoId": "d2", "texto": _informe(rut="22.222.222-2", peticion="9")}])
    assert r["ok"] is True and len(r["data"]["importados"]) == 1
    texto = json.dumps(r, ensure_ascii=False)
    assert NOMBRE not in texto and "11.111.111" not in texto and "22.222.222" not in texto
    for hoja in ("GSA_IMPORTADAS", "NOTIFICACIONES", "AUDIT_LOG"):
        crudo = _crudo(hoja)
        assert NOMBRE not in crudo and "111111" not in crudo.replace(".", "") and "222222" not in crudo.replace(".", "")


# --- 4. Endurecimientos de la pantalla -------------------------------------------------------------------------------

@con_bases
def test_pegar_con_otro_paciente_se_rechaza_sin_escribir(pedir, sesion, unidad):
    r = pedir("GSA_PEGAR", {"idCama": "1", "patientId": "pid-inventado-otro", "valores": {"PH": 7.3}}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and "cambió de paciente" in r["error"]
    assert repo.leer("GSA_IMPORTADAS") == []
    r = pedir("GSA_PEGAR", {"idCama": "1", "patientId": "pid-inventado-1", "valores": {"PH": 7.3}}, token=sesion)
    assert r["ok"] is True and repo.leer("GSA_IMPORTADAS")[0]["PATIENT_ID"] == "pid-inventado-1"


@con_bases
@pytest.mark.parametrize("datos, trozo", [
    ({"fecha": "2026-02-30"}, "fecha"), ({"hora": "25:10"}, "hora"), ({"valores": {"PH": True}}, "PH"),
    ({"valores": {"PH": [7.3]}}, "PH"), ({"valores": {"PH": {"v": 7}}}, "PH"),
    ({"valores": {"PH": "7" * 41}}, "valores"), ({"idCama": {"a": 1}}, "idCama"), ({"patientId": 5}, "patientId"),
])
def test_pegar_rechaza_lo_imposible(pedir, sesion, unidad, datos, trozo):
    r = pedir("GSA_PEGAR", {"idCama": "1", "valores": {"PH": 7.3}, **datos}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and trozo in r["error"], r
    assert repo.leer("GSA_IMPORTADAS") == []


def _sin_emparejar(**extra):
    repo.insertar("GSA_IMPORTADAS", {"ID_GSA": "gsa_inventado_1", "FECHA": "2026-12-10", "HORA": "04:00",
                                     "PH": 7.3, "ARCHIVO": "gsa1.pdf", "ARCHIVO_ID": "d1",
                                     "ESTADO": "sin_emparejar", **extra})


@con_bases
@pytest.mark.parametrize("datos, trozo", [
    ({"patientId": "pid-inventado-otro"}, "cambió de paciente"), ({"fecha": "2026-13-01"}, "fecha"),
    ({"hora": "24:00"}, "hora"), ({"motivo": 5}, "motivo"),
])
def test_asignar_rechaza_sin_escribir(pedir, sesion, unidad, datos, trozo):
    _sin_emparejar()
    r = pedir("GSA_ASIGNAR", {"idGsa": "gsa_inventado_1", "idCama": "1", **datos}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION" and trozo in r["error"], r
    assert repo.leer("GSA_IMPORTADAS")[0]["ESTADO"] == "sin_emparejar"


@con_bases
def test_descartar_topes_y_firma_de_la_sesion(pedir, sesion, unidad):
    _sin_emparejar()
    r = pedir("GSA_DESCARTAR", {"idGsa": "gsa_inventado_1", "motivo": "m" * 501}, token=sesion)
    assert r["codigo"] == "VALIDACION"
    r = pedir("GSA_DESCARTAR", {"idGsa": "gsa_inventado_1", "motivo": "no es de la unidad", "firma": "OTRO"},
              token=sesion)
    assert r["ok"] is True
    assert repo.leer("GSA_IMPORTADAS")[0]["DETALLE"] == "descartado por KU1: no es de la unidad"


@con_bases
@pytest.mark.parametrize("pids", ["pid-inventado-1", {"a": 1}, [{"a": 1}], ["p"] * 201, [True]])
def test_gsa_dia_pids_tiene_que_ser_lista(pedir, sesion, unidad, pids):
    r = pedir("GET_GSA_DIA", {"fecha": "2026-12-10", "pids": pids}, token=sesion)
    assert r["ok"] is False and r["codigo"] == "VALIDACION", r


# --- 5. Todo o nada --------------------------------------------------------------------------------------------------

@con_bases
def test_si_una_escritura_falla_la_corrida_entera_se_deshace(importar, unidad, llave, monkeypatch):
    real, llamadas = repo.insertar, []

    def falla_en_la_segunda(hoja, celdas):
        if hoja == "GSA_IMPORTADAS":
            llamadas.append(1)
            if len(llamadas) == 2:
                raise RuntimeError("falla inventada")
        return real(hoja, celdas)
    monkeypatch.setattr(repo, "insertar", falla_en_la_segunda)
    r = importar([{"archivo": "gsa1.pdf", "archivoId": "d1", "texto": _informe()},
                  {"archivo": "gsa2.pdf", "archivoId": "d2", "texto": _informe(peticion="900002")}])
    assert r == {"ok": False, "error": "gsaImportarPendientes: RuntimeError", "codigo": "INTERNO"}
    monkeypatch.setattr(repo, "insertar", real)
    assert repo.leer("GSA_IMPORTADAS") == [] and repo.leer("NOTIFICACIONES") == []
    audit = repo.leer("AUDIT_LOG")
    assert [(a["USUARIO_EMAIL"], a["RESUMEN"]) for a in audit] == [
        ("importador-gases", "ERROR gsaImportarPendientes: RuntimeError")]


# --- 6. Registro de accesos ------------------------------------------------------------------------------------------

@con_bases
def test_gsa_dia_deja_el_registro_de_accesos(pedir, sesion, unidad):
    assert pedir("GSA_PEGAR", {"idCama": "1", "valores": {"PH": 7.3}}, token=sesion)["ok"] is True
    r = pedir("GET_GSA_DIA", {"fecha": "2026-12-10"}, token=sesion)
    assert list(r["data"]) == ["pid-inventado-1"]
    filas = list(RegistroAcceso.objects.using(ALIAS).values_list("accion", "episodios"))
    assert filas == [("rce:GET_GSA_DIA", ["pid-inventado-1"])]


# --- 7. El lector del texto ------------------------------------------------------------------------------------------

def test_desdoblar_como_diego():
    assert gases.desdoblar("55", False) == "55"          # un número válido no se toca
    assert gases.desdoblar("5555", True) == "55"         # salvo que venga marcado crítico
    assert gases.desdoblar("9.99.9", False) == "9.9"     # no es número: se desdobla
    assert gases.desdoblar("14.314.3", False) == "14.3"
    assert gases.desdoblar("abc", False) == "abc"


def test_parsear_casos_de_diego():
    p = gases.parsear("RUT : 12.345.678-5\nPetición: 123456\nFecha de Ingreso :\n04/09/2026\n03:41:37\n"
                      "PH Y GASES\npH ** 7.17.1\nPresión O2\n\n60 mmHg\nFIO2 50 %\nLactato mmol/L\n"
                      "PO2/FIO2 1.2\nK+ 3,5\n")
    assert p["rut"] == "12.345.678-5" and p["peticion"] == "123456"
    assert (p["fecha"], p["hora"], p["horaOrigen"]) == ("2026-09-04", "03:41", "ingreso")
    assert p["valores"] == {"PH": 7.1, "PAO2": 60.0, "FIO2": 50.0, "PAFI": 120, "K": 3.5}
    assert gases.parsear("Fecha de Informe: 04/09/2026 6:05\nGases Venosos")["hora"] == "06:05"
    assert gases.parsear("Gases Venosos\nGases Arteriales")["venoso"] is False
    assert gases.parsear(None)["valores"] == {}
    assert gases.cama_del_nombre("GSA 07.PDF") == "7" and gases.cama_del_nombre("otro.pdf") == ""


# --- 8. Revisión de seguridad del PR #59: un informe malicioso no cuelga el lector ni el candado ---------------------

_PATOLOGICOS = {   # lo que hacía tardar al lector (tiempo cuadrático en las expresiones)
    "saltos": ("", "\n"),             # `^\s*pH` con re.M: cada inicio de línea recorría todos los saltos siguientes
    "saltos y espacios": ("", "\n "),
    "RUT y espacios": ("RUT", " "),   # `\s*:?\s*`: dos `\s*` seguidos se reparten el mismo blanco de n² formas
    "Petición y espacios": ("Petición", " "),
    "Fecha de Ingreso y espacios": ("Fecha de Ingreso", " "),
    "Fecha de Informe y tabs": ("Fecha de Informe", "\t"),
}


@pytest.mark.parametrize("nombre", list(_PATOLOGICOS))
def test_un_informe_patologico_del_tope_se_lee_en_menos_de_medio_segundo(nombre):
    import time
    cabeza, relleno = _PATOLOGICOS[nombre]
    texto = cabeza + relleno * ((TOPE_TEXTO - len(cabeza)) // len(relleno))
    t0 = time.perf_counter()
    gases.parsear(texto)
    assert time.perf_counter() - t0 < 0.5, nombre


def test_el_tope_del_texto_de_un_informe_es_razonable():
    assert 20_000 <= TOPE_TEXTO <= 50_000   # un informe real pesa unos pocos KB


def test_el_arreglo_no_cambia_lo_que_se_lee():
    # La etiqueta sigue valiendo con renglones en blanco (y blancos) antes, en medio del texto o al principio.
    p = gases.parsear("\n\n  \n\t pH 7.30\nx\n\n \n  Lactato 2,1\n\n\nK+ 4\nRUT\n\n:\n\n12.345.678-5\n"
                      "Petición \n:\n 123456\nFecha de Ingreso \n\n 04/09/2026 03:41\n")
    assert p["valores"] == {"PH": 7.3, "LACTATO": 2.1, "K": 4.0}
    assert (p["rut"], p["peticion"], p["fecha"], p["hora"]) == ("12.345.678-5", "123456", "2026-09-04", "03:41")
    # Y sigue sin valer si la etiqueta no abre su renglón (el `^` de Diego).
    assert gases.parsear("x pH 7.30\nfoo Lactato 2\n")["valores"] == {}


def test_las_expresiones_nuevas_encuentran_lo_mismo_que_las_de_diego():
    import random
    import re
    _S, SP = gases._S, gases._SIN_PALABRA
    pares = [(re.compile("^" + _S + "*" + et, fl), patron) for (et, fl), (_, patron) in zip(
        ((f"pH{_S}", re.M), (f"FIO2{SP}", re.M | re.I), (f"INR{SP}", re.M), (r"K\+", re.M)),   # orden de _CAMPOS
        [c for c in gases._CAMPOS if c[0] in ("PH", "FIO2", "K", "INR")])]
    pares += [(re.compile(rf"RUT{_S}*:?{_S}*([0-9][0-9.]{{4,}}{_S}?-?{_S}?[0-9kK]){SP}"), gases._RUT),
              (re.compile(rf"Petici[oó]n{_S}*:?{_S}*([0-9]{{4,}})", re.I), gases._PETICION)]
    piezas = ["\n", " ", "\t", " ", "pH", "PH", "FIO2", "K+", "INR", ":", "RUT", "Petición", "12.345.678", "1",
              "-", "5", "k", "x"]
    azar = random.Random(7)
    for _ in range(20_000):
        t = "".join(azar.choice(piezas) for _ in range(azar.randint(0, 14)))
        for viejo, nuevo in pares:
            a, b = viejo.search(t), nuevo.search(t)
            assert (a and (a.end(), a.groups())) == (b and (b.end(), b.groups())), (nuevo.pattern, t)


@con_bases
def test_el_texto_se_lee_fuera_del_candado(importar, unidad, llave, monkeypatch):
    dentro = {"si": False}
    original_candado, original_parsear = gases.con_candado, gases.parsear

    def candado(nombre, hacer):
        def envuelto():
            dentro["si"] = True
            try:
                return hacer()
            finally:
                dentro["si"] = False
        return original_candado(nombre, envuelto)

    def parsear(texto):
        assert not dentro["si"], "parsear corrió bajo el candado"
        return original_parsear(texto)

    monkeypatch.setattr(gases, "con_candado", candado)
    monkeypatch.setattr(gases, "parsear", parsear)
    r = importar([{"archivo": "gsa1.pdf", "archivoId": "d1", "texto": _informe()}])
    assert r["ok"] is True and len(r["data"]["importados"]) == 1, r
