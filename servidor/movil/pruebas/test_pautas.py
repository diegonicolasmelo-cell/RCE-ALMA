"""📋 Pautas IAAS desde el celular: `pau_guardar`, `pau_listar` y `pau_anular` de svc_pautas.gs (RCE-KINE 0b22283,
l. 149-287) sobre PAUTAS_APLICADAS. Todo inventado (personas @inventado.test, RUT y códigos de juguete)."""
import json
from datetime import timedelta

import pytest

from movil.pruebas.conftest import AHORA, auditoria, con_bases
from movil.pruebas.test_pase import ADMIN, COORD, SUPERV, entrar, equipo  # noqa: F401 — fixture
from rce.enrutador import ALIAS
from rce.logica import repo
from rce.models import RegistroAcceso

SUPERV2 = "supervision.dos@inventado.test"
RUT = "20111222-2"


@pytest.fixture
def pases(pedir, equipo):  # noqa: F811
    repo.insertar("MOVIL_USUARIOS", {"correo": SUPERV2, "nombre": "Supervisión Dos Inventada", "rol": "SUPERVISION"})
    return {c: entrar(pedir, c)["pase"] for c in (SUPERV, SUPERV2, COORD, ADMIN)}


@pytest.fixture
def camas(db):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "3", "OCUPADA": True, "PATIENT_ID": "pid-inventado-3", "RUT": RUT,
                                   "NOMBRE": "Paciente Inventado Tres"})
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "4", "OCUPADA": True, "PATIENT_ID": "pid-inventado-4", "RUT": RUT,
                                   "COD_HOSPITAL": "CP-INV-4"})
    repo.insertar("ARCHIVO_PACIENTES", {"PATIENT_ID": "pid-inventado-9", "RUT": "11111111-1"})


def reg(**cambios):
    base = {"id": "pauta-inventada-0001", "pagina": 5, "fecha": "2026-12-10", "supervisado": "Kine Uno",
            "estamento": "Kinesiología", "respuestas": ["S", "S", "NA", "S", "S"], "observacion": "sin novedad"}
    return {**base, **cambios}


def guardar(pedir, pase, registro, ahora=AHORA):
    return pedir({"accion": "pautaGuardar", "pase": pase, "registro": registro}, ahora=ahora)


def filas():
    return repo.leer("PAUTAS_APLICADAS")


# ---------------------------------------------------------------------------
# pautaGuardar
# ---------------------------------------------------------------------------

@con_bases
def test_guarda_una_observacion(pedir, pases):
    assert guardar(pedir, pases[SUPERV], reg()) == {"ok": True, "id": "pauta-inventada-0001", "cumple": "SI"}
    [f] = filas()
    assert {k: f.get(k, "") for k in ("ID_PAUTA_APL", "TS_REGISTRO", "FECHA", "VERSION", "APLICO", "APLICO_CORREO",
                              "SUPERVISADO", "ESTAMENTO", "ID_CAMA", "PATIENT_ID", "PRODUCTO", "RESPUESTAS", "CUMPLE",
                              "OBSERVACION", "ESTADO")} == {
        "ID_PAUTA_APL": "pauta-inventada-0001", "TS_REGISTRO": "2026-12-10T15:00:00.000Z", "FECHA": "2026-12-10",
        "VERSION": "PCIAAS v0.6", "APLICO": "Supervisión Uno Inventada", "APLICO_CORREO": SUPERV,
        "SUPERVISADO": "Kine Uno", "ESTAMENTO": "Kinesiología", "ID_CAMA": "", "PATIENT_ID": "", "PRODUCTO": "",
        "RESPUESTAS": "S,S,NA,S,S", "CUMPLE": "SI", "OBSERVACION": "sin novedad", "ESTADO": "vigente"}
    assert int(f["PAGINA"]) == 5
    assert (SUPERV, "pauta_guardada", "p.5 pauta-inventada-0001") in auditoria()


@con_bases
def test_quien_aplico_sale_del_pase_y_de_la_dotacion_no_del_pedido(pedir, pases):
    guardar(pedir, pases[SUPERV], reg(aplico="Otra Persona", APLICO_CORREO="otro@inventado.test",
                                      correo="otro@inventado.test"))
    assert (filas()[0]["APLICO"], filas()[0]["APLICO_CORREO"]) == ("Supervisión Uno Inventada", SUPERV)


@con_bases
def test_el_mismo_id_no_se_guarda_dos_veces(pedir, pases):
    guardar(pedir, pases[SUPERV], reg())
    assert guardar(pedir, pases[SUPERV2], reg(respuestas=["N"] * 5)) == {"ok": True, "id": "pauta-inventada-0001",
                                                                          "repetida": True}
    assert len(filas()) == 1 and filas()[0]["APLICO_CORREO"] == SUPERV


@con_bases
@pytest.mark.parametrize("respuestas, cumple", [(["S"] * 5, "SI"), (["S", "N", "S", "S", "S"], "NO"),
                                                (["NA"] * 5, "")])
def test_cumple(pedir, pases, respuestas, cumple):
    assert guardar(pedir, pases[SUPERV], reg(respuestas=respuestas))["cumple"] == cumple


@con_bases
@pytest.mark.parametrize("cambios, error", [
    ({"pagina": 7}, "PAUTA_DESCONOCIDA"), ({"pagina": "abc"}, "PAUTA_DESCONOCIDA"), ({"pagina": None}, "PAUTA_DESCONOCIDA"),
    ({"pagina": 26.5, "respuestas": ["S"] * 5}, "RESPUESTAS_INCOMPLETAS"),   # parseInt(26.5) = 26: sí existe
    ({"id": "corto"}, "ID_INVALIDO"), ({"id": "con espacio 123"}, "ID_INVALIDO"), ({"id": "x" * 65}, "ID_INVALIDO"),
    ({"id": None}, "ID_INVALIDO"), ({"id": "abc1234é9"}, "ID_INVALIDO"),
    ({"respuestas": ["S"] * 4}, "RESPUESTAS_INCOMPLETAS"), ({"respuestas": "SSSSS"}, "RESPUESTAS_INCOMPLETAS"),
    ({"respuestas": ["S"] * 5000}, "RESPUESTAS_INCOMPLETAS"),
    ({"respuestas": ["S", "S", "X", "S", "S"]}, "RESPUESTA_INVALIDA"),
    ({"respuestas": ["S", "S", None, "S", "S"]}, "RESPUESTA_INVALIDA"),
    ({"pagina": 6, "respuestas": ["S"] * 7 + ["NA"]}, "RESPUESTA_INVALIDA"),   # la 6 no admite N/A
    ({"fecha": "10-12-2026"}, "FECHA_INVALIDA"), ({"fecha": None}, "FECHA_INVALIDA"),
    ({"supervisado": "   "}, "FALTA_SUPERVISADO"), ({"supervisado": None}, "FALTA_SUPERVISADO"),
])
def test_validaciones(pedir, pases, cambios, error):
    """En el orden de pau_guardar. El id se recorta antes de validarlo (String(id).trim(), como Diego)."""
    assert guardar(pedir, pases[SUPERV], reg(**cambios)) == {"ok": False, "error": error}
    assert filas() == []


@con_bases
@pytest.mark.parametrize("registro", [None, "texto", ["lista"], 5])
def test_registro_que_no_es_objeto(pedir, pases, registro):
    assert guardar(pedir, pases[SUPERV], registro) == {"ok": False, "error": "PAUTA_DESCONOCIDA"}


@con_bases
def test_pagina_como_parseint(pedir, pases):
    assert guardar(pedir, pases[SUPERV], reg(pagina="5abc"))["ok"] is True


@con_bases
def test_producto_en_la_pauta_11(pedir, pases):
    r = reg(pagina=11, respuestas=["S"] * 4, producto="")
    assert guardar(pedir, pases[SUPERV], r) == {"ok": False, "error": "FALTA_PRODUCTO"}
    assert guardar(pedir, pases[SUPERV], {**r, "producto": "Alcohol gel"})["ok"] is True
    # La 11 no pide supervisado ni estamento: no se guardan aunque vengan.
    f = filas()[0]
    assert (f.get("SUPERVISADO", ""), f.get("ESTAMENTO", ""), f["PRODUCTO"]) == ("", "", "Alcohol gel")


@con_bases
@pytest.mark.parametrize("cama", [None, "", 0, "abc", -3, 41, "41"])
def test_pauta_con_paciente_exige_una_cama_valida(pedir, pases, camas, cama):
    r = reg(pagina=21, respuestas=["S", "S"], cama=cama)
    assert guardar(pedir, pases[SUPERV], r) == {"ok": False, "error": "FALTA_CAMA"}


@con_bases
def test_pauta_con_paciente_guarda_cama_y_episodio_y_nunca_el_rut(pedir, pases, camas):
    assert guardar(pedir, pases[SUPERV], reg(pagina=21, respuestas=["S", "N"], cama="3", rut=RUT))["ok"]
    [f] = filas()
    assert (f["ID_CAMA"], f["PATIENT_ID"], f["CUMPLE"]) == ("3", "pid-inventado-3", "NO")
    assert RUT not in json.dumps(f, ensure_ascii=False, default=str)
    # Una cama libre o inexistente se guarda sin episodio.
    assert guardar(pedir, pases[SUPERV], reg(id="pauta-inventada-0002", pagina=21, respuestas=["S", "S"], cama=12))["ok"]
    assert filas()[1].get("PATIENT_ID", "") == ""


@con_bases
def test_textos_saneados_y_recortados(pedir, pases):
    guardar(pedir, pases[SUPERV], reg(supervisado="Ana\r\n\tPrueba" + "x" * 100, estamento="E" * 50,
                                      observacion="línea uno\nlínea dos " + "o" * 400))
    f = filas()[0]
    assert f["SUPERVISADO"] == ("Ana Prueba" + "x" * 100)[:60]
    assert f["ESTAMENTO"] == "E" * 40
    assert f["OBSERVACION"].startswith("línea uno línea dos ") and len(f["OBSERVACION"]) == 300


# ---------------------------------------------------------------------------
# pautaListar
# ---------------------------------------------------------------------------

def listar(pedir, pase, mes="2026-12", ahora=AHORA):
    return pedir({"accion": "pautaListar", "pase": pase, "mes": mes}, ahora=ahora)


@pytest.fixture
def rut_encendido(db):
    repo.insertar("CONFIG", {"CLAVE": "KAPTUS_RUT_CELULAR", "VALOR": "TRUE"})


@con_bases
def test_lista_el_mes(pedir, pases, camas, rut_encendido):
    guardar(pedir, pases[SUPERV], reg())
    guardar(pedir, pases[SUPERV], reg(id="pauta-inventada-0002", pagina=21, respuestas=["S", "S"], cama=4,
                                      fecha="2026-12-09"))
    guardar(pedir, pases[SUPERV], reg(id="pauta-inventada-0003", fecha="2026-11-30"))
    r = listar(pedir, pases[COORD])
    assert r["ok"] is True and r["mes"] == "2026-12" and r["servicio"] == "UCI Adulto"
    assert [i["id"] for i in r["items"]] == ["pauta-inventada-0002", "pauta-inventada-0001"]
    assert r["items"][1] == {
        "id": "pauta-inventada-0001", "fecha": "2026-12-10", "registrado": "2026-12-10T15:00:00.000Z", "pagina": 5,
        "version": "PCIAAS v0.6", "aplico": "Supervisión Uno Inventada", "supervisado": "Kine Uno",
        "estamento": "Kinesiología", "cama": "", "paciente": "", "producto": "", "respuestas": ["S", "S", "NA", "S", "S"],
        "cumple": "SI", "observacion": "sin novedad", "anulada": False, "origen": "supervision"}
    assert r["items"][0]["paciente"] == "CP-INV-4"   # el código del hospital antes que el RUT
    assert (COORD, "pautas_consulta", "2026-12") in auditoria()
    # Entregó una identidad: queda en el registro de accesos, a nombre del dueño del pase.
    [acceso] = RegistroAcceso.objects.using(ALIAS).all()
    assert (acceso.quien, acceso.accion, acceso.episodios) == (COORD, "pautaListar", ["pid-inventado-4"])


@con_bases
def test_sin_el_interruptor_del_rut_no_sale_rut_ni_cp_ni_queda_acceso(pedir, pases, camas):
    guardar(pedir, pases[SUPERV], reg(pagina=21, respuestas=["S", "S"], cama=3))
    r = listar(pedir, pases[SUPERV])
    assert r["items"][0]["paciente"] == "" and RUT not in json.dumps(r)
    assert not RegistroAcceso.objects.using(ALIAS).exists()


@con_bases
def test_el_rut_cuando_no_hay_codigo(pedir, pases, camas, rut_encendido):
    guardar(pedir, pases[SUPERV], reg(pagina=21, respuestas=["S", "S"], cama=3))
    assert listar(pedir, pases[SUPERV])["items"][0]["paciente"] == RUT


@con_bases
@pytest.mark.parametrize("mes", [None, "", "2026-1", "2026-12-01", 202612, ["x"], {"a": 1}])
def test_mes_raro_es_el_mes_de_hoy(pedir, pases, mes):
    assert listar(pedir, pases[SUPERV], mes=mes)["mes"] == "2026-12"


@con_bases
def test_incluye_la_pagina_26_que_aplica_kinesiologia(pedir, pases, camas, rut_encendido):
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KUI", "NOMBRE": "Kine Uno Inventada"})
    base = {"CODIGO": "SUPERVISION_SUCCION", "ID_CAMA": "3", "PATIENT_ID": "pid-inventado-3", "FIRMA": "kui",
            "HORA": "2026-12-08 10:15", "ESTADO": "vigente"}
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "ev-1",
                                     "DATOS_JSON": json.dumps({"resp": "1,1,0,1,1,1,1", "supervisado": "TENS Uno"})})
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "ev-2", "ESTADO": "anulado",
                                     "DATOS_JSON": json.dumps({"resp": "1,1,1,1,1,1,1"})})
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "ev-3", "DATOS_JSON": json.dumps({"resp": "1,1,1"})})
    repo.insertar("KAPTUS_EVENTOS", {**base, "ID_EVENTO": "ev-4", "HORA": "2026-11-08 10:15",
                                     "DATOS_JSON": json.dumps({"resp": "1,1,1,1,1,1,1"})})
    [k] = listar(pedir, pases[SUPERV])["items"]
    assert k == {"id": "k-ev-1", "fecha": "2026-12-08", "registrado": "2026-12-08 10:15", "pagina": 26,
                 "version": "PCIAAS v0.6", "aplico": "Kine Uno Inventada", "supervisado": "TENS Uno",
                 "estamento": "Kinesiología", "cama": "3", "paciente": RUT, "producto": "",
                 "respuestas": ["S", "S", "N", "S", "S", "S", "S"], "cumple": "NO", "observacion": "", "anulada": False,
                 "origen": "kinesiologia"}


# ---------------------------------------------------------------------------
# pautaAnular
# ---------------------------------------------------------------------------

def anular(pedir, pase, id_="pauta-inventada-0001", ahora=AHORA):
    return pedir({"accion": "pautaAnular", "pase": pase, "id": id_}, ahora=ahora)


@con_bases
def test_quien_la_aplico_la_anula_dentro_de_24_horas(pedir, pases):
    guardar(pedir, pases[SUPERV], reg())
    assert anular(pedir, pases[SUPERV], ahora=AHORA + timedelta(hours=23)) == {"ok": True, "id": "pauta-inventada-0001"}
    f = filas()[0]
    assert (f["ESTADO"], f["ANULADA_POR"]) == ("anulada", SUPERV)
    assert f["TS_ANULACION"] == "2026-12-11T14:00:00.000Z"
    assert (SUPERV, "pauta_anulada", "pauta-inventada-0001") in auditoria()
    assert listar(pedir, pases[SUPERV])["items"][0]["anulada"] is True
    # ya anulada: ok sin volver a escribir
    assert anular(pedir, pases[SUPERV2]) == {"ok": True, "id": "pauta-inventada-0001"}
    assert filas()[0]["ANULADA_POR"] == SUPERV


@con_bases
def test_pasadas_24_horas_o_de_otra_persona_no_puede(pedir, pases):
    guardar(pedir, pases[SUPERV], reg())
    no = {"ok": False, "error": "NO_PUEDE_ANULAR"}
    assert anular(pedir, pases[SUPERV], ahora=AHORA + timedelta(hours=24)) == no
    assert anular(pedir, pases[SUPERV2]) == no
    assert filas()[0]["ESTADO"] == "vigente"


@con_bases
def test_coordinacion_anula_siempre(pedir, pases):
    guardar(pedir, pases[SUPERV], reg())
    assert anular(pedir, pases[COORD], ahora=AHORA + timedelta(days=30))["ok"] is True
    assert filas()[0]["ANULADA_POR"] == COORD


@con_bases
@pytest.mark.parametrize("id_", [None, "", "no-existe-123", {"id": 1}])
def test_no_existe(pedir, pases, id_):
    guardar(pedir, pases[SUPERV], reg())
    assert anular(pedir, pases[SUPERV], id_=id_) == {"ok": False, "error": "NO_EXISTE"}
    # String(["x"]) es "x" en JS: una lista de un id calza, como en Diego.
    assert anular(pedir, pases[SUPERV], id_=["pauta-inventada-0001"])["ok"] is True


@con_bases
def test_sin_pase_valido_nada_se_escribe(pedir, pases):
    assert guardar(pedir, "x" * 64, reg()) == {"ok": False, "error": "SESION_PAUTAS"}
    assert guardar(pedir, pases[ADMIN], reg()) == {"ok": False, "error": "SESION_PAUTAS"}
    guardar(pedir, pases[SUPERV], reg())
    assert anular(pedir, pases[ADMIN]) == {"ok": False, "error": "SESION_PAUTAS"}
    assert len(filas()) == 1 and filas()[0]["ESTADO"] == "vigente"
