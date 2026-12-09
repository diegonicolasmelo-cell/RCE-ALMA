"""Pertenencias (R27–R35): tensPertenenciasRecibir / tensPertenenciasVisibles dentro de tensSincronizar.

Los 8 casos del bloque «pertenencias (R27–R35)» de src/tens/servicio/logica.test.ts con el mismo nombre (en el
docstring), más los de borde del servidor: reglas puras contra salidas de Logica.gs (sacadas con Node), orden de
los rechazos, idempotencia, largos UTF-16, candado, colación (MariaDB) y privacidad.
"""
import itertools
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import OperationalError, connection

from tens.formato import iso
from tens.logica import pertenencias as reglas
from tens.models import Ajuste, Auditoria, Paciente, Persona, Pertenencia
from tens.pruebas.fabrica import AHORA, ZONA
from tens.servicio import censo
from tens.servicio import pertenencias as servicio_pert

PIN = "1234"
CLAVES_FILA = {"id", "pid", "cama", "version", "tipo", "texto", "entrega", "recibe", "anticipada", "cerrada",
               "previo", "autor", "escritoEn", "en"}
solo_mariadb = pytest.mark.skipif(connection.vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")


def hace(minutos, desde=AHORA):
    return desde - timedelta(minutes=minutos)


def despues(minutos, desde=AHORA):
    return desde + timedelta(minutes=minutos)


def filas_censo(pids):
    """filasCenso() de logica.test.ts: con datos que el servicio debe descartar (nombre, RUT, edad, diagnóstico)."""
    ingreso = iso(datetime(2026, 12, 5, 9, 0, tzinfo=ZoneInfo(ZONA)))
    return [{
        "pid": pid, "cama": i + 1, "ingreso": ingreso, "sexo": "M" if i % 2 else "F", "edad": 63 + i,
        "nombre": "Paciente Ficticio " + str(i), "rut": "11.111.11" + str(i) + "-1", "diagnostico": "Diagnóstico ficticio",
    } for i, pid in enumerate(pids)]


def preparar(ahora=AHORA):
    assert censo.refrescar(ahora, filas_censo(["pid-01", "pid-02", "pid-03"]))["ok"] is True


_n = itertools.count(1)


def version(previo, texto, **p):
    base = {"id": f"p-{next(_n)}", "pid": "pid-01", "cama": 1, "tipo": "VERSION", "texto": texto, "entrega": [],
            "recibe": None, "anticipada": False, "previo": previo, "escritoEn": iso(hace(5))}
    base.update(p)
    return base


def entrega(previo, items, **p):
    base = {"id": f"p-{next(_n)}", "pid": "pid-01", "cama": 1, "tipo": "ENTREGA", "texto": "",
            "entrega": [{"a": "", **x} for x in items], "recibe": "hija", "anticipada": False, "previo": previo,
            "escritoEn": iso(hace(1))}
    base.update(p)
    return base


def llaves(v, acc=None):
    acc = set() if acc is None else acc
    if isinstance(v, list):
        for x in v:
            llaves(x, acc)
    elif isinstance(v, dict):
        for k, x in v.items():
            acc.add(k)
            llaves(x, acc)
    return acc


@pytest.fixture
def dos(dotacion, persona_activa, pedir):
    """dos() de logica.test.ts: censo pid-01…03 y las sesiones de tens1 (TENS Uno) y tens2 (TENS Dos)."""
    preparar()

    def sesion(correo):
        persona_activa(correo)
        r = pedir({"accion": "entrar", "correo": correo, "pin": PIN})
        assert r["ok"] is True, r
        return r["sesion"]

    return sesion("tens1@ensayo.cl"), sesion("tens2@ensayo.cl")


@pytest.fixture
def pert(pedir):
    """pert(s, filas, ahora=AHORA) -> r["pertenencias"], como pert() de logica.test.ts."""

    def hacer(s, filas, ahora=AHORA):
        r = pedir({"accion": "sincronizar", "sesion": s, "registros": [], "desde": "", "pertenencias": filas}, ahora)
        assert r["ok"] is True, r
        return r["pertenencias"]

    return hacer


def motivo(r):
    return r["rechazados"][0]["motivo"]


def hoja():
    return list(Pertenencia.objects.order_by("orden"))


# ---------------------------------------------------------------------------
# Los 8 casos de logica.test.ts
# ---------------------------------------------------------------------------

def test_sin_el_campo_pertenencias_la_respuesta_no_cambia_telefono_viejo_paridad_con_django(dos, pedir):
    """sin el campo pertenencias la respuesta no cambia (teléfono viejo, paridad con Django)"""
    s1, _ = dos
    r = pedir({"accion": "sincronizar", "sesion": s1, "registros": [], "desde": ""})
    assert r["ok"] is True
    assert "pertenencias" not in r


def test_dos_versiones_quedan_en_el_historial_con_numero_autor_nombre_de_dotacion_y_sin_correo_hacia_el_telefono(
        dos, pert):
    """dos versiones quedan en el historial con número, autor (nombre de DOTACION) y sin correo hacia el teléfono"""
    s1, s2 = dos
    v1 = version(None, "Celular negro\nAnillo dorado")
    assert pert(s1, [v1])["aceptados"] == [v1["id"]]
    v2 = version(v1["id"], "Celular negro\nAnillo dorado\nLentes")
    r = pert(s2, [v2])
    assert r["aceptados"] == [v2["id"]]
    assert [[f["version"], f["autor"], f["tipo"]] for f in r["filas"]] == [[1, "TENS Uno", "VERSION"],
                                                                            [2, "TENS Dos", "VERSION"]]
    assert "correo" not in llaves(r["filas"])
    assert [f.correo for f in hoja()] == ["tens1@ensayo.cl", "tens2@ensayo.cl"]
    assert Auditoria.objects.filter(accion__startswith="pertenencias").count() == 2
    # Reenviar no duplica.
    assert pert(s2, [v2])["aceptados"] == [v2["id"]]
    assert Pertenencia.objects.count() == 2


def test_si_otra_persona_guardo_antes_la_version_basada_en_la_anterior_se_rechaza_con_version_y_la_que_venia_detras_tambien(
        dos, pert):
    """si otra persona guardó antes, la versión basada en la anterior se rechaza con VERSION (y la que venía detrás
    también)"""
    s1, s2 = dos
    v1 = version(None, "Reloj")
    pert(s1, [v1])
    otra = version(v1["id"], "Reloj\nBilletera")
    pert(s2, [otra])
    mia = version(v1["id"], "Reloj\nAudífonos")
    detras = version(mia["id"], "Reloj\nAudífonos\nCargador")
    r = pert(s1, [mia, detras])
    assert r["rechazados"] == [{"id": mia["id"], "motivo": "VERSION"}, {"id": detras["id"], "motivo": "VERSION"}]


def test_rechaza_un_rut_con_y_sin_puntos_con_k_y_lo_largo_no_rechaza_cantidades_ni_modelos(dos, pert):
    """rechaza un RUT (con y sin puntos, con K) y lo largo; no rechaza cantidades ni modelos"""
    s1, _ = dos
    for t in ["Carnet 12.345.678-5", "cédula 12345678-K", "doc 9876543k", "rut 7.654.321 - 1"]:
        assert reglas.parece_rut(t) is True
        assert motivo(pert(s1, [version(None, t)])) == "RUT"
    for t in ["$20.000 en efectivo", "Samsung A54", "2 anillos", "Prótesis dental superior", "tel 9 1234 5678"]:
        assert reglas.parece_rut(t) is False
    assert motivo(pert(s1, [version(None, "x" * 2001)])) == "LARGO"
    assert hoja() == []


def test_paciente_en_el_censo_la_entrega_exige_sale_hoy_fuera_del_censo_se_entrega_y_la_lista_queda_cerrada(
        dos, pert):
    """paciente en el censo: la entrega exige «sale hoy»; fuera del censo se entrega y la lista queda cerrada"""
    s1, _ = dos
    v1 = version(None, "- Celular\n• Anillo\n\nRopa")
    pert(s1, [v1])
    items = [{"item": "Celular", "entregado": True}, {"item": "Anillo", "entregado": False},
             {"item": "Ropa", "entregado": True, "a": "servicio de destino"}]
    assert motivo(pert(s1, [entrega(v1["id"], items)])) == "EN_CENSO"
    # Lista distinta a la vigente → rechazo.
    assert motivo(pert(s1, [entrega(v1["id"], items[:2], anticipada=True)])) == "LISTA_DISTINTA"
    # Egresa pid-01.
    despues1 = despues(60)
    origen = [{**f, "cama": i + 2} for i, f in enumerate(filas_censo(["pid-02", "pid-03"]))]
    assert censo.refrescar(despues1, origen)["ok"] is True
    # Una versión escrita después de la salida ya no entra.
    tarde = version(v1["id"], "Celular", escritoEn=iso(despues(61)))
    assert motivo(pert(s1, [tarde], despues(62))) == "EGRESADO"
    e = entrega(v1["id"], items, escritoEn=iso(despues(61)))
    r = pert(s1, [e], despues(62))
    assert r["aceptados"] == [e["id"]]
    fila = next(f for f in r["filas"] if f["id"] == e["id"])
    assert {k: fila[k] for k in ("tipo", "version", "cerrada", "recibe", "anticipada")} == {
        "tipo": "ENTREGA", "version": 2, "cerrada": True, "recibe": "hija", "anticipada": False}
    assert fila["entrega"] == [
        {"item": "Celular", "entregado": True, "a": "hija"},
        {"item": "Anillo", "entregado": False, "a": ""},
        {"item": "Ropa", "entregado": True, "a": "servicio de destino"},
    ]
    # Cerrada: ni versiones ni otra entrega.
    assert motivo(pert(s1, [version(e["id"], "Otra cosa", escritoEn=iso(despues(1)))], despues(63))) == "CERRADA"


def test_entrega_anticipada_sale_hoy_con_el_paciente_en_el_censo_recibe_con_rut_se_rechaza(dos, pert):
    """entrega anticipada (sale hoy) con el paciente en el censo; recibe con RUT se rechaza"""
    s1, _ = dos
    v1 = version(None, "Bastón")
    pert(s1, [v1])
    con_rut = entrega(v1["id"], [{"item": "Bastón", "entregado": True}], recibe="12.345.678-5", anticipada=True)
    assert motivo(pert(s1, [con_rut])) == "RUT"
    r = pert(s1, [entrega(v1["id"], [{"item": "Bastón", "entregado": True}], anticipada=True)])
    assert r["rechazados"] == []
    assert r["filas"][-1]["anticipada"] is True and r["filas"][-1]["cerrada"] is True


def test_paciente_desconocido_paciente_escritura_apagada_solo_lectura(dos, pert, pedir):
    """paciente desconocido → PACIENTE; escritura apagada → SOLO_LECTURA"""
    s1, _ = dos
    assert motivo(pert(s1, [version(None, "Reloj", pid="pid-99")])) == "PACIENTE"
    Ajuste.objects.create(clave="escritura", valor="false")
    cuerpo = {"accion": "sincronizar", "sesion": s1, "registros": [], "desde": "",
              "pertenencias": [version(None, "Reloj")]}
    assert pedir(cuerpo) == {"ok": False, "error": "SOLO_LECTURA"}


# Salidas de tensPareceRut / tensItemsDeTexto de Logica.gs, sacadas con Node (los textos del caso de
# logica.test.ts y bordes de Unicode: espacios de JS que Python no ve como \s y al revés, guiones, dígitos no ASCII).
REFERENCIA_LOGICA_GS = [
    ("12.345.678-5", True, ["12.345.678-5"]),
    ("a 12345678-k b", True, ["a 12345678-k b"]),
    ("1.234.567-8", True, ["1.234.567-8"]),
    ("123456789", False, ["123456789"]),
    ("N° serie 4455-1", False, ["N° serie 4455-1"]),
    ("$1.250.000", False, ["$1.250.000"]),
    ("- uno\n * dos\n\n•tres\n  · cuatro  ", False, ["uno", "dos", "tres", "cuatro"]),
    ("", False, []),
    ("\r\nx\r\n", False, ["x"]),
    ("12.345.678‐5", True, ["12.345.678‐5"]),
    ("12.345.678‑5", True, ["12.345.678‑5"]),
    ("12.345.678–5", True, ["12.345.678–5"]),
    ("12.345.678—5", False, ["12.345.678—5"]),
    ("12.345.678 - 5", True, ["12.345.678 - 5"]),
    ("12.345.678　-5", True, ["12.345.678　-5"]),
    ("12.345.678﻿-5", True, ["12.345.678﻿-5"]),
    ("12.345.678\x1c-5", False, ["12.345.678\x1c-5"]),
    ("12.345.678\x85-5", False, ["12.345.678\x85-5"]),
    ("12.345.678-5x", False, ["12.345.678-5x"]),
    ("12.345.678-5é", True, ["12.345.678-5é"]),
    ("12.345.678-5\n", True, ["12.345.678-5"]),
    ("x12.345.678-5", True, ["x12.345.678-5"]),
    ("112.345.678-5", False, ["112.345.678-5"]),
    ("1.12.345.678-5", False, ["1.12.345.678-5"]),
    ("\n12345678-5", True, ["12345678-5"]),
    ("12345678k1", False, ["12345678k1"]),
    ("12345678K.", True, ["12345678K."]),
    ("١٢٣٤٥٦٧٨-٥", False, ["١٢٣٤٥٦٧٨-٥"]),
    ("12.345.678-٥", False, ["12.345.678-٥"]),
    ("﻿- uno", False, ["uno"]),
    ("\x1c- uno", False, ["\x1c- uno"]),
    (" • dos ", False, ["dos"]),
    ("\x85· tres", False, ["\x85· tres"]),
    ("-", False, []),
    ("--doble", False, ["-doble"]),
    ("* * x", False, ["* x"]),
    ("a\rb\nc", False, ["a\rb", "c"]),
    ("línea\r\r\nsig", False, ["línea", "sig"]),
    (" x ", False, ["x"]),
]


def test_rut_e_items_logica_gs_dice_lo_mismo_que_el_nucleo_de_la_app():
    """RUT e ítems: Logica.gs dice lo mismo que el núcleo de la app (aquí: Django dice lo mismo que Logica.gs)"""
    for t, rut, items in REFERENCIA_LOGICA_GS:
        assert reglas.parece_rut(t) is rut, repr(t)
        assert reglas.items_de_texto(t) == items, repr(t)


# ---------------------------------------------------------------------------
# Reglas puras: bordes
# ---------------------------------------------------------------------------

def test_parece_rut_y_items_con_none_como_string_de_js():
    assert reglas.parece_rut(None) is False and reglas.items_de_texto(None) == []


def test_limites_de_logica_gs():
    assert reglas.limites() == {"textoMax": 2000, "lineasMax": 60, "recibeMax": 40}


def test_estado_toma_la_ultima_por_version_y_cierra_con_entrega():
    filas = [{"id": "b", "version": 2, "tipo": "VERSION", "cerrada": False, "texto": "B"},
             {"id": "a", "version": 1, "tipo": "VERSION", "cerrada": False, "texto": "A"}]
    e = reglas.estado(filas)
    assert (e["ultimo"]["id"], e["vigente"]["id"], e["cerrada"], e["version"]) == ("b", "b", False, 2)
    e = reglas.estado(filas + [{"id": "c", "version": 3, "tipo": "ENTREGA", "cerrada": True, "texto": "B"}])
    assert (e["ultimo"]["id"], e["vigente"]["id"], e["cerrada"], e["version"]) == ("c", "b", True, 3)
    assert reglas.estado([]) == {"ultimo": None, "vigente": None, "cerrada": False, "version": 0}
    # Number(ultimo.version) || orden.length
    assert reglas.estado([{"id": "x", "version": 0, "tipo": "VERSION", "cerrada": False}])["version"] == 1


def test_limpiar_texto_como_replace_de_js():
    assert reglas.limpiar_texto("a\r\nb  \n﻿") == "a\nb"
    assert reglas.limpiar_texto("a\x1c") == "a\x1c"  # \x1c no es \s en JS


# ---------------------------------------------------------------------------
# Rechazos, orden y forma (servicio)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("b, rid", [
    ({"id": "", "pid": "pid-01"}, ""),
    ({"id": 7, "pid": "pid-01"}, "7"),
    ({"id": None}, "null"),
    ({"id": "x" * 65}, "x" * 64),
    ({"pid": "pid-01"}, ""),
    ("no es objeto", ""),
    (None, ""),
])
def test_id_invalido_formato_con_id_como_string_de_js(dos, pert, b, rid):
    assert pert(dos[0], [b])["rechazados"] == [{"id": rid, "motivo": "FORMATO"}]


@pytest.mark.parametrize("cambio", [
    {"pid": ""}, {"pid": 5}, {"pid": "p" * 65}, {"tipo": "OTRO"}, {"tipo": None},
    {"escritoEn": "ayer"}, {"escritoEn": None}, {"escritoEn": "2026-12-08T10:00:00"},  # sin zona (diferencia 5)
    # Fecha imposible: Date.parse de V8 la corre al 2 de marzo y Logica.gs la acepta; aquí es FORMATO (LEEME).
    {"escritoEn": "2026-02-30T10:00:00.000Z"},
    {"previo": 3}, {"previo": "p" * 65}, {"texto": None}, {"texto": 5},
])
def test_forma_mala_formato(dos, pert, cambio):
    v = {**version(None, "Reloj"), **cambio}
    assert pert(dos[0], [v])["rechazados"] == [{"id": v["id"], "motivo": "FORMATO"}]
    assert hoja() == []


def test_formato_va_antes_que_paciente_y_paciente_antes_que_cerrada(dos, pert):
    s1, _ = dos
    assert motivo(pert(s1, [version(None, "x", pid="pid-99", tipo="OTRO")])) == "FORMATO"
    assert motivo(pert(s1, [version(None, 5, pid="pid-99")])) == "PACIENTE"  # el texto se revisa después
    assert motivo(pert(s1, [version("no-existe", "x" * 3000, pid="pid-99")])) == "PACIENTE"


def test_version_va_antes_que_largo_y_largo_antes_que_rut(dos, pert):
    s1, _ = dos
    assert motivo(pert(s1, [version("otro", "x" * 3000)])) == "VERSION"
    assert motivo(pert(s1, [version(None, "12.345.678-5 " + "x" * 3000)])) == "LARGO"


def test_previo_vacio_sin_filas_es_version(dos, pert):
    assert motivo(pert(dos[0], [version("", "Reloj")])) == "VERSION"


def test_largo_en_unidades_utf16_y_lineas(dos, pert):
    s1, _ = dos
    assert pert(s1, [version(None, "🙂" * 1000)])["rechazados"] == []  # 2000 unidades
    v = Pertenencia.objects.get()
    assert motivo(pert(s1, [version(v.id, "🙂" * 1000 + "x")])) == "LARGO"
    assert motivo(pert(s1, [version(v.id, "\n".join(["a"] * 61))])) == "LARGO"
    assert pert(s1, [version(v.id, "\n".join(["a"] * 60))])["rechazados"] == []


def test_texto_se_guarda_con_saltos_unix_y_sin_espacio_final(dos, pert):
    s1, _ = dos
    r = pert(s1, [version(None, "Reloj\r\nAnillo  \n\n")])
    assert r["filas"][0]["texto"] == "Reloj\nAnillo"
    # 2001 unidades antes de limpiar, 2000 después: entra (Logica.gs mide después del replace).
    v = Pertenencia.objects.get()
    assert pert(s1, [version(v.id, "x" * 2000 + " ")])["rechazados"] == []


def test_texto_con_nul_o_sustituto_suelto_es_formato_sin_tocar_el_resto(dos, pert):
    s1, _ = dos
    malo, bueno = version(None, "Reloj\x00"), version(None, "Reloj", pid="pid-02")
    r = pert(s1, [malo, bueno, version(None, "a\ud800b", pid="pid-03")])
    assert r["aceptados"] == [bueno["id"]]
    assert [x["motivo"] for x in r["rechazados"]] == ["FORMATO", "FORMATO"]


def test_paciente_fuera_del_censo_hace_mas_de_7_dias_es_paciente(dos, pert):
    s1, _ = dos
    Paciente.objects.filter(pid="pid-01").update(ocupando=False, visto_en=AHORA - timedelta(days=7, milliseconds=1))
    assert motivo(pert(s1, [version(None, "Reloj", escritoEn=iso(hace(60 * 24 * 8)))])) == "PACIENTE"
    Paciente.objects.filter(pid="pid-01").update(visto_en=AHORA - timedelta(days=7))
    assert pert(s1, [version(None, "Reloj", escritoEn=iso(hace(60 * 24 * 8)))])["rechazados"] == []


def test_egresado_compara_en_milisegundos(dos, pert):
    s1, _ = dos
    Paciente.objects.filter(pid="pid-01").update(ocupando=False, visto_en=hace(10))
    # Mismo milisegundo que la salida (con más decimales): no es posterior.
    assert pert(s1, [version(None, "Reloj", escritoEn=iso(hace(10))[:-1] + "9Z")])["rechazados"] == []
    v = Pertenencia.objects.get()
    assert v.escrito_en == hace(10)  # guardado como toISOString: con ms
    assert motivo(pert(s1, [version(v.id, "Reloj\nx", escritoEn=iso(hace(10) + timedelta(milliseconds=1)))])) == \
        "EGRESADO"


def test_escrito_en_con_desfase_se_guarda_en_utc(dos, pert):
    r = pert(dos[0], [version(None, "Reloj", escritoEn="2026-12-08T09:55:00.5-03:00")])
    assert r["filas"][0]["escritoEn"] == "2026-12-08T12:55:00.500Z"


def test_entrega_sin_version_es_sin_lista_y_lista_vacia_tambien(dos, pert):
    s1, _ = dos
    assert motivo(pert(s1, [entrega(None, [], anticipada=True)])) == "SIN_LISTA"
    v = version(None, "  \n- \n")
    assert pert(s1, [v])["rechazados"] == []
    # Hay versión, pero sin ítems: SIN_LISTA lo dice tensPertEntrega (después de revisar recibe).
    assert motivo(pert(s1, [entrega(v["id"], [], anticipada=True)])) == "SIN_LISTA"
    assert motivo(pert(s1, [entrega(v["id"], [], anticipada=True, recibe=" ")])) == "FORMATO"


def test_sin_lista_va_antes_que_en_censo(dos, pert):
    assert motivo(pert(dos[0], [entrega(None, [])])) == "SIN_LISTA"


@pytest.mark.parametrize("cambio, esperado", [
    ({"recibe": ""}, "FORMATO"),
    ({"recibe": None}, "FORMATO"),
    ({"recibe": "r" * 41}, "FORMATO"),
    ({"recibe": "  hija  "}, None),
    ({"recibe": "🙂" * 20}, None),
    ({"recibe": "🙂" * 20 + "x"}, "FORMATO"),
    ({"recibe": "hija 12345678-5"}, "RUT"),
    ({"entrega": None}, "LISTA_DISTINTA"),
    ({"entrega": [{"item": "Reloj", "entregado": True, "a": ""}]}, "LISTA_DISTINTA"),
    ({"entrega": [{"item": "Reloj", "entregado": True}, {"item": "Bolso", "entregado": "sí"}]}, "LISTA_DISTINTA"),
    ({"entrega": [{"item": "Bolso", "entregado": True}, {"item": "Reloj", "entregado": True}]}, "LISTA_DISTINTA"),
    ({"entrega": [{"item": "Reloj", "entregado": True}, ["Bolso"]]}, "LISTA_DISTINTA"),
    ({"entrega": [{"item": "Reloj", "entregado": True, "a": "a" * 41}, {"item": "Bolso", "entregado": True}]},
     "FORMATO"),
    ({"entrega": [{"item": "Reloj", "entregado": True, "a": "9876543k"}, {"item": "Bolso", "entregado": True}]},
     "RUT"),
    # Un ítem que no coincide va antes que el `a` largo del ítem siguiente; uno largo antes que uno distinto.
    ({"entrega": [{"item": "Reloj", "entregado": 1}, {"item": "Bolso", "entregado": True, "a": "a" * 41}]},
     "LISTA_DISTINTA"),
    ({"entrega": [{"item": "Reloj", "entregado": True, "a": "a" * 41}, {"item": "X", "entregado": True}]},
     "FORMATO"),
])
def test_validacion_de_la_entrega_en_el_orden_de_tens_pert_entrega(dos, pert, cambio, esperado):
    s1, _ = dos
    v = version(None, "Reloj\nBolso")
    pert(s1, [v])
    items = [{"item": "Reloj", "entregado": True}, {"item": "Bolso", "entregado": False}]
    e = entrega(v["id"], items, anticipada=True, **cambio)
    r = pert(s1, [e])
    if esperado is None:
        assert r["rechazados"] == [] and r["aceptados"] == [e["id"]]
    else:
        assert r["rechazados"] == [{"id": e["id"], "motivo": esperado}]


def test_entrega_guarda_recibe_recortado_y_a_solo_si_se_entrego(dos, pert):
    s1, _ = dos
    v = version(None, "Reloj\nBolso\nLentes")
    pert(s1, [v])
    items = [{"item": "Reloj", "entregado": True, "a": "  "}, {"item": "Bolso", "entregado": False, "a": "nieto"},
             {"item": "Lentes", "entregado": True, "a": " nieto "}]
    pert(s1, [entrega(v["id"], items, anticipada=True, recibe=" hija ")])
    f = Pertenencia.objects.get(tipo="ENTREGA")
    assert f.recibe == "hija" and f.texto == "Reloj\nBolso\nLentes" and f.cerrada is True and f.anticipada is True
    # JSON.stringify(e.items): sin espacios, claves item, entregado, a.
    assert f.entrega == ('[{"item":"Reloj","entregado":true,"a":"hija"},{"item":"Bolso","entregado":false,"a":""},'
                         '{"item":"Lentes","entregado":true,"a":"nieto"}]')


def test_entrega_con_a_que_no_cabe_en_la_base_es_formato(dos, pert):
    s1, _ = dos
    v = version(None, "Reloj")
    pert(s1, [v])
    e = entrega(v["id"], [{"item": "Reloj", "entregado": True, "a": "x\x00"}], anticipada=True)
    assert motivo(pert(s1, [e])) == "FORMATO"
    e = entrega(v["id"], [{"item": "Reloj", "entregado": True}], anticipada=True, recibe="h\ud800")
    assert motivo(pert(s1, [e])) == "FORMATO"


def test_anticipada_solo_si_el_paciente_ocupa_cama(dos, pert):
    s1, _ = dos
    v = version(None, "Reloj")
    pert(s1, [v])
    Paciente.objects.filter(pid="pid-01").update(ocupando=False)
    r = pert(s1, [entrega(v["id"], [{"item": "Reloj", "entregado": True}], anticipada=True)])
    assert r["filas"][-1]["anticipada"] is False
    # anticipada que no es exactamente true no cuenta (b.anticipada === true)
    v2 = version(None, "Reloj", pid="pid-02")
    pert(s1, [v2])
    e = entrega(v2["id"], [{"item": "Reloj", "entregado": True}], pid="pid-02", anticipada=1)
    assert motivo(pert(s1, [e])) == "EN_CENSO"


def test_versiones_en_el_mismo_lote_encadenadas(dos, pert):
    s1, _ = dos
    v1 = version(None, "A")
    v2 = version(v1["id"], "A\nB")
    v3 = version(v2["id"], "A\nB\nC")
    r = pert(s1, [v1, v2, v3, v1])
    assert r["aceptados"] == [v1["id"], v2["id"], v3["id"], v1["id"]]
    assert [f["version"] for f in r["filas"]] == [1, 2, 3]
    assert [f["previo"] for f in r["filas"]] == [None, v1["id"], v2["id"]]


def test_idempotente_aunque_el_reenvio_hoy_seria_rechazado(dos, pert):
    """Un id ya guardado es «aceptado» antes de mirar forma, paciente, versión o cierre."""
    s1, _ = dos
    v1 = version(None, "Reloj")
    pert(s1, [v1])
    e = entrega(v1["id"], [{"item": "Reloj", "entregado": True}], anticipada=True)
    pert(s1, [e])
    assert pert(s1, [{**v1, "pid": "pid-99", "tipo": "OTRO"}, e])["aceptados"] == [v1["id"], e["id"]]
    assert Pertenencia.objects.count() == 2


def test_auditoria_por_fila_con_pid_y_version_y_correo(dos, pert):
    s1, s2 = dos
    v1 = version(None, "Reloj")
    pert(s1, [v1])
    pert(s2, [entrega(v1["id"], [{"item": "Reloj", "entregado": True}], anticipada=True)])
    pert(s1, [version(None, "x", pid="pid-99")])  # rechazado: no se audita
    filas = list(Auditoria.objects.filter(accion__startswith="pertenencias").order_by("id")
                 .values_list("quien", "accion", "detalle", "en"))
    assert filas == [("tens1@ensayo.cl", "pertenencias_version", "pid-01 v1", AHORA),
                     ("tens2@ensayo.cl", "pertenencias_entrega", "pid-01 v2", AHORA)]


def test_autor_es_el_nombre_recortado_a_60_o_el_correo(dos, pert):
    s1, s2 = dos
    Persona.objects.filter(correo="tens1@ensayo.cl").update(nombre="  " + "N" * 59 + "🙂" + "  ")
    Persona.objects.filter(correo="tens2@ensayo.cl").update(nombre="   ")
    v1 = version(None, "Reloj")
    pert(s1, [v1])
    r = pert(s2, [version(v1["id"], "Reloj\nA")])
    assert [f["autor"] for f in r["filas"]] == ["N" * 59, "tens2@ensayo.cl"]  # sin dejar medio emoji


def test_filas_solo_de_pacientes_visibles_ordenadas_por_pid_y_version_con_las_claves_del_contrato(dos, pert):
    s1, _ = dos
    b = version(None, "B", pid="pid-02")
    a1 = version(None, "A", pid="pid-01")
    c = version(None, "C", pid="pid-03")
    pert(s1, [b, a1, c, version(a1["id"], "A\nA2", pid="pid-01")])
    # pid-03 deja de verse (salió hace más de 7 días).
    Paciente.objects.filter(pid="pid-03").update(ocupando=False, visto_en=AHORA - timedelta(days=8))
    r = pert(s1, [])
    assert [(f["pid"], f["version"]) for f in r["filas"]] == [("pid-01", 1), ("pid-01", 2), ("pid-02", 1)]
    for f in r["filas"]:
        assert set(f) == CLAVES_FILA
    assert r["filas"][0] == {
        "id": a1["id"], "pid": "pid-01", "cama": 1, "version": 1, "tipo": "VERSION", "texto": "A", "entrega": [],
        "recibe": None, "anticipada": False, "cerrada": False, "previo": None, "autor": "TENS Uno",
        "escritoEn": iso(hace(5)), "en": iso(AHORA)}
    assert r == {"aceptados": [], "rechazados": [], "filas": r["filas"]}


def test_orden_por_pid_como_js_unidades_utf16(dos, pert):
    """JS compara pid por unidades UTF-16: un pid fuera del plano básico va antes que uno de U+E000–U+FFFF."""
    s1, _ = dos
    origen = [{**f, "pid": pid} for f, pid in zip(filas_censo(["a", "b"]), ["ﬁ", "\U0001f600"])]
    assert censo.refrescar(AHORA, origen)["ok"] is True
    pert(s1, [version(None, "A", pid="ﬁ"), version(None, "B", pid="\U0001f600")])
    assert [f["pid"] for f in pert(s1, [])["filas"]] == ["\U0001f600", "ﬁ"]


def test_cama_es_la_del_censo_no_la_del_telefono(dos, pert):
    r = pert(dos[0], [version(None, "Reloj", pid="pid-02", cama=99)])
    assert r["filas"][0]["cama"] == 2


def test_pertenencias_que_no_es_lista_es_como_sin_campo(dos, pedir):
    for valor in (None, {}, "x", 0):
        r = pedir({"accion": "sincronizar", "sesion": dos[0], "registros": [], "desde": "", "pertenencias": valor})
        assert r["ok"] is True and "pertenencias" not in r


def test_solo_lectura_con_lista_vacia_se_puede_leer(dos, pert):
    s1, _ = dos
    v1 = version(None, "Reloj")
    pert(s1, [v1])
    Ajuste.objects.create(clave="escritura", valor="false")
    r = pert(s1, [])
    assert [f["id"] for f in r["filas"]] == [v1["id"]]


def test_registros_y_pertenencias_en_la_misma_peticion(dos, pedir, registro):
    s1, _ = dos
    v1 = version(None, "Reloj")
    r = pedir({"accion": "sincronizar", "sesion": s1, "registros": [registro(id="r1")], "desde": "",
               "pertenencias": [v1]})
    assert r["aceptados"] == ["r1"] and r["pertenencias"]["aceptados"] == [v1["id"]]


def test_la_respuesta_no_lleva_correo_ni_datos_del_paciente(dos, pert):
    s1, _ = dos
    v1 = version(None, "Reloj")
    pert(s1, [v1])
    r = pert(s1, [entrega(v1["id"], [{"item": "Reloj", "entregado": True}], anticipada=True)])
    texto = json.dumps(r, ensure_ascii=False)
    assert "@" not in texto and "Ficticio" not in texto
    assert not ({"correo", "nombre", "rut", "edad", "diagnostico"} & llaves(r))


def test_base_ocupada_responde_ocupado_reintentar_sin_guardar_nada(dos, pedir, registro, monkeypatch):
    s1, _ = dos

    def ocupada(*_a, **_k):
        raise OperationalError("database is locked")

    monkeypatch.setattr(servicio_pert, "recibir", ocupada)
    r = pedir({"accion": "sincronizar", "sesion": s1, "registros": [registro(id="r1")], "desde": "",
               "pertenencias": [version(None, "Reloj")]})
    assert r == {"ok": False, "error": "OCUPADO_REINTENTAR"}
    # Una sola transacción: tampoco quedó el registro de la misma petición.
    assert not Pertenencia.objects.exists()
    from tens.models import Registro
    assert not Registro.objects.filter(id="r1").exists()


def test_recibir_corre_dentro_del_candado(dos, pert, monkeypatch):
    original = servicio_pert.recibir
    afuera = len(connection.atomic_blocks)
    dentro = []

    def espiar(*a, **k):
        dentro.append(len(connection.atomic_blocks))
        return original(*a, **k)

    monkeypatch.setattr(servicio_pert, "recibir", espiar)
    pert(dos[0], [version(None, "Reloj")])
    assert dentro == [afuera + 1]


def test_todas_lista_las_filas_como_la_hoja_con_correo(dos, pert):
    """Para GET /_ensayo/pertenencias (Tarea 2): las 15 columnas de la hoja PERTENENCIAS, en orden de llegada."""
    s1, s2 = dos
    b = version(None, "B", pid="pid-02")
    a = version(None, "A")
    pert(s1, [b, a])
    pert(s2, [entrega(a["id"], [{"item": "A", "entregado": True}], anticipada=True)])
    filas = servicio_pert.todas()
    assert [f["id"] for f in filas] == [b["id"], a["id"], filas[2]["id"]]
    assert list(filas[0]) == ["id", "pid", "cama", "version", "tipo", "texto", "entrega", "recibe", "anticipada",
                              "cerrada", "previo", "autor", "correo", "escritoEn", "en"]
    assert filas[0]["correo"] == "tens1@ensayo.cl" and filas[2]["correo"] == "tens2@ensayo.cl"
    assert filas[0]["previo"] is None and filas[0]["recibe"] == "" and filas[0]["entrega"] == ""
    assert filas[2]["entrega"] == '[{"item":"A","entregado":true,"a":"hija"}]'


@solo_mariadb
def test_id_y_pid_distinguen_mayusculas_y_espacio_final_en_mariadb(dos, pert):
    s1, _ = dos
    for i, pid in (("p1", "pid-01"), ("P1", "pid-02"), ("p1 ", "pid-03")):
        assert pert(s1, [version(None, "Reloj", id=i, pid=pid)])["aceptados"] == [i]
    assert sorted(Pertenencia.objects.values_list("id", flat=True)) == sorted(["p1", "P1", "p1 "])
    # previo compara byte a byte: "P1 " no es "p1".
    assert motivo(pert(s1, [version("P1", "Reloj\nA")])) == "VERSION"


@solo_mariadb
def test_texto_fuera_del_plano_basico_vuelve_igual_en_mariadb(dos, pert):
    r = pert(dos[0], [version(None, "🙂 Reloj")])
    assert r["filas"][0]["texto"] == "🙂 Reloj"
