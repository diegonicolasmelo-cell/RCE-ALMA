"""La bitácora de repuesto: se anota ahí si la normal está dañada, en la misma transacción del cambio, y vuelve sola a su
lugar. También con la tabla quitada de verdad, en SQLite y en MariaDB. Todo inventado."""
import json
import re
import threading
from contextlib import contextmanager
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings as ajustes
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.db import OperationalError, connections, transaction

from movil import accesos, auditoria as auditoria_movil
from rce import identidad
from rce.api import despachador
from rce.api.pruebas.test_bitacora_junto_al_cambio import (bitacora_rota, falla_al_insertar, interbloqueo_al_insertar)
from rce.api.pruebas.test_despachador import AHORA, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.enrutador import ALIAS
from rce.logica import auditoria, candado, config, indivisible, repo, repuesto
from rce.models import BitacoraRepuesto, RegistroAcceso
from rce.pruebas.test_indivisible_mariadb import en_hilos

VACIO = {"traspasadas": 0, "sin_traspasar": 0, "no_calzan": 0, "quedan": 0}
solo_mariadb = pytest.mark.skipif(connections[ALIAS].vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")
con_transacciones = pytest.mark.django_db(transaction=True, databases=["default", ALIAS])


@pytest.fixture(autouse=True)
def _sin_cache():
    cache.clear()
    yield
    cache.clear()


def en_repuesto() -> list:
    return [(x.destino, json.loads(identidad.descifrar(x.linea))) for x in BitacoraRepuesto.objects.using(ALIAS).all()]


def resumenes() -> list:
    return [f["RESUMEN"] for f in repo.leer("AUDIT_LOG")]


def anotar(n, desde=0, **campos):
    for i in range(desde, desde + n):
        auditoria.auditar(AHORA, accion="X", resumen=f"línea {i}", **campos)


# --- 1. Anotar ------------------------------------------------------------------------------------------------------------

@con_bases
def test_con_la_normal_sana_el_repuesto_ni_se_toca(pedir, sesion):
    assert pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)["ok"] is True
    assert len(repo.leer("AUDIT_LOG")) == 1 and en_repuesto() == []


@con_bases
def test_con_la_normal_rota_se_guarda_con_su_linea_completa_y_cifrada(pedir, sesion, caplog):
    with bitacora_rota(con_repuesto=True):
        assert pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)["ok"] is True
        auditoria.auditar(AHORA, email="kine.uno@inventado.test", firma="KU1", accion="X", patient_id="pid-inventado-1",
                          resumen="Paciente Inventada 😀")
    assert config.valor("BANNER_G", "") == "azul" and repo.leer("AUDIT_LOG") == []
    (_, banner), (_, otra) = en_repuesto()
    assert banner["ACCION"] == "SET_BANNER" and banner["USUARIO_EMAIL"] and banner["TIMESTAMP"] and banner["ID"]
    assert otra["PATIENT_ID"] == "pid-inventado-1" and otra["RESUMEN"].endswith("😀")
    crudo = repr(list(BitacoraRepuesto.objects.using(ALIAS).values()))
    assert "nventad" not in crudo and "SET_BANNER" not in crudo
    assert "BITACORA_REPUESTO" in caplog.text and "nventad" not in caplog.text


@con_bases
def test_el_celular_y_los_accesos_tambien(db):
    with bitacora_rota(con_repuesto=True), falla_al_insertar(RegistroAcceso._meta.db_table, 9, OperationalError("rota")):
        auditoria_movil.registrar(AHORA, "kine.uno@inventado.test", "x", "detalle", obligatoria=True)
        accesos.registrar(ahora=AHORA, quien="kine.uno@inventado.test", desde="1.2.3.4", accion="historias", episodios=["a", "b"])
    assert [d for d, _ in en_repuesto()] == ["MOVIL_AUDITORIA", repuesto.ACCESOS]
    assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": 2}
    assert repo.leer("MOVIL_AUDITORIA")[0]["usuario"] == "kine.uno@inventado.test"
    acceso = RegistroAcceso.objects.using(ALIAS).get()
    assert (acceso.en, acceso.desde, acceso.episodios) == (AHORA, "1.2.3.4", ["a", "b"])


@con_bases
def test_si_el_cambio_se_deshace_su_linea_del_repuesto_tambien(db):
    def hacer():
        config.escribir("A", "1")
        anotar(1)
        raise ValueError("x")

    with bitacora_rota(con_repuesto=True), pytest.raises(ValueError):
        indivisible.todo_o_nada(hacer)
    assert en_repuesto() == [] and repo.leer("CONFIG") == []


@con_bases
@pytest.mark.parametrize("codigo", [1205, 1213])
def test_un_choque_no_es_una_bitacora_danada(db, codigo):
    """Ni el candado ocupado ni el interbloqueo se desvían al repuesto."""
    with bitacora_rota(error=OperationalError(codigo, "x"), con_repuesto=True), pytest.raises(indivisible.BitacoraFallo):
        indivisible.todo_o_nada(lambda: anotar(1))
    assert en_repuesto() == []


@con_bases
@pytest.mark.parametrize("veces, ok", [(1, True), (99, False)])
def test_interbloqueo_al_escribir_el_repuesto_se_reintenta(pedir, sesion, monkeypatch, veces, ok):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    with bitacora_rota(con_repuesto=True), interbloqueo_al_insertar("rce_x_bitacora_repuesto", veces):
        r = pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)
    assert r["ok"] is ok and len(en_repuesto()) == int(ok) and (config.valor("BANNER_G", "") == "azul") is ok
    assert ok or r["codigo"] == "LOCK_TIMEOUT"


@con_transacciones
def test_si_la_base_ya_deshizo_la_transaccion_no_se_anota_un_cambio_que_no_esta(monkeypatch):
    """Un error que deshace la transacción entera se lleva los puntos de guardado: no puede quedar la línea sola."""
    def insertar(hoja, fila):
        with connections[ALIAS].cursor() as c:
            c.execute("ROLLBACK")
        raise OperationalError(1206, "The total number of locks exceeds the lock table size")

    def hacer():
        config.escribir("A", "1")
        with monkeypatch.context() as m:
            m.setattr(repo, "insertar", insertar)
            anotar(1)
        return {"ok": True}

    with pytest.raises(indivisible.BitacoraFallo):
        indivisible.todo_o_nada(hacer)
    assert en_repuesto() == [] and repo.leer("CONFIG") == []
    assert config.escribir("A", "2") is None and config.valor("A", "") == "2"   # la conexión sigue sirviendo


@con_bases
def test_un_emoji_partido_se_limpia_antes_y_entra_en_la_normal(client, db):
    """La app corta con `slice` y puede mandar medio emoji. Si el repuesto lo aceptara tal cual, la línea no volvería nunca."""
    accesos.registrar(ahora=AHORA, quien="kine\ud83d@inventado.test", desde="1.2.3.4", accion="historias", episodios=["a\ude00"])
    auditoria_movil.registrar(AHORA, "kine.uno\ud83d", "x", "falló 😀\ud83d", obligatoria=True)
    auditoria.auditar(AHORA, accion="X", resumen="texto\ude00 y más")
    assert en_repuesto() == []
    assert resumenes() == ["texto\ufffd y más"]
    assert [(f["usuario"], f["detalle"]) for f in repo.leer("MOVIL_AUDITORIA")] == [("kine.uno\ufffd", "falló 😀\ufffd")]
    acceso = RegistroAcceso.objects.using(ALIAS).get()
    assert (acceso.quien, acceso.episodios) == ("kine\ufffd@inventado.test", ["a\ufffd"])


@con_bases
def test_un_emoji_partido_con_la_normal_rota_vuelve_a_su_lugar(client, db):
    with bitacora_rota(con_repuesto=True):
        auditoria_movil.registrar(AHORA, "kine.uno", "x", "falló \ud83d", obligatoria=True)
        anotar(1, email="kine\ud83d")
    assert len(en_repuesto()) == 2
    assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": 2}
    assert client.get("/salud").json()["bitacora"] == "ok"


def _anidado(n):
    x = []
    for _ in range(n):
        x = [x]
    return x


RAROS = [float("inf"), float("-inf"), float("nan"), 1e300, 2 ** 70, 10 ** 400, _anidado(60), {"a": [float("inf"), "x\ud83d"]}]


@con_bases
@pytest.mark.parametrize("raro", RAROS, ids=lambda x: str(x)[:12])
@pytest.mark.parametrize("rota", [False, True])
def test_un_valor_que_la_base_no_acepta_se_anota_como_texto(db, raro, rota):
    """Un rechazo anota lo que llegó tal cual (`idCama: 1e400`, `rutAutor` con una lista): tampoco puede quedar atrapado."""
    with bitacora_rota(() if not rota else ("AUDIT_LOG", "MOVIL_AUDITORIA"), con_repuesto=True):
        auditoria.auditar(AHORA, accion="X_RECHAZADO", id_entidad=raro, patient_id=raro)
        auditoria_movil.registrar(AHORA, raro, "rechazo_identidad", "nombre", obligatoria=True)
    assert len(en_repuesto()) == (2 if rota else 0)
    assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": 2 if rota else 0}
    fila, movil = repo.leer("AUDIT_LOG")[0], repo.leer("MOVIL_AUDITORIA")[0]
    assert isinstance(fila["ID_ENTIDAD"], str) and fila["ID_ENTIDAD"] == fila["PATIENT_ID"] != ""
    assert isinstance(movil.get("usuario", ""), str)   # una lista ya se descartaba antes de llegar aquí


@con_bases
def test_un_numero_corriente_no_cambia_y_el_borde_es_2_53(db):
    for n in (7, 2 ** 53 - 1, 2 ** 53):
        auditoria.auditar(AHORA, accion="X", id_entidad=n)
    assert [f["ID_ENTIDAD"] for f in repo.leer("AUDIT_LOG")] == [7, 2 ** 53 - 1, str(2 ** 53)]


@con_bases
def test_un_acceso_con_un_episodio_raro_entra_igual(db):
    accesos.registrar(ahora=AHORA, quien="x", desde="", accion="historias", episodios=["a", float("inf")])
    assert en_repuesto() == [] and RegistroAcceso.objects.using(ALIAS).get().episodios == ["a", "inf"]


# --- 2. Reglas que se deciden leyendo la bitácora -----------------------------------------------------------------------------

@con_bases
def test_un_desegreso_anotado_en_el_repuesto_tambien_cuenta(db):
    from rce.logica.kaptus_lote import _ultimo_desegreso
    with bitacora_rota(con_repuesto=True):
        auditoria.auditar(AHORA, accion="DESEGRESO", patient_id="pid-inventado-1")
        auditoria.auditar(AHORA, accion="DESEGRESO", patient_id="pid-inventado-2")
    cuando = en_repuesto()[0][1]["TIMESTAMP"]
    assert _ultimo_desegreso("pid-inventado-1") == cuando and _ultimo_desegreso("pid-inventado-3") == ""
    repuesto.traspasar(AHORA)
    assert en_repuesto() == [] and _ultimo_desegreso("pid-inventado-1") == cuando


def test_nadie_escribe_ni_lee_la_bitacora_por_fuera():
    """Quien inserte directo no tiene repuesto; quien decida algo leyéndola tiene que mirar también el repuesto."""
    escriben, leen = set(), set()
    for ruta in Path(ajustes.BASE_DIR).rglob("*.py"):
        relativa = ruta.relative_to(ajustes.BASE_DIR)
        if {"pruebas", "migrations", ".venv"} & set(relativa.parts):
            continue
        for funcion in re.findall(r"(\w+)\(\s*\"(?:AUDIT_LOG|MOVIL_AUDITORIA)\"", ruta.read_text(encoding="utf-8")):
            (escriben if funcion in ("insertar", "upsert", "actualizar", "borrar", "borrar_filas", "escribir_fila", "anotar")
             else leen if funcion.startswith(("leer", "buscar", "ultimas", "_ultimas", "columna")) else set()).add(str(relativa))
    assert escriben == {"rce/logica/auditoria.py", "movil/auditoria.py"}
    assert leen == {"rce/logica/kaptus_lote.py", "movil/codigo.py",   # deciden: miran también `repuesto.lineas`
                    "movil/auditoria_admin.py"}                       # solo muestra


# --- 3. Traspasar ----------------------------------------------------------------------------------------------------------------

@con_bases
def test_traspaso_en_orden_completo_y_repetible(db):
    anotar(1)
    with bitacora_rota(con_repuesto=True):
        anotar(repuesto.LOTE + 5, desde=1, email="kine.uno@inventado.test", patient_id="pid-inventado-1")
    esperadas = [f for _, f in en_repuesto()]
    assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": repuesto.LOTE + 5}
    filas = repo.leer("AUDIT_LOG")
    assert filas[1:] == [{k: v for k, v in f.items() if v != ""} for f in esperadas]
    assert repuesto.traspasar(AHORA) == VACIO and repo.leer("AUDIT_LOG") == filas


@con_bases
def test_con_la_normal_todavia_rota_no_se_mueve_nada(db):
    with bitacora_rota(con_repuesto=True):
        anotar(3)
        assert repuesto.traspasar(AHORA) == {**VACIO, "sin_traspasar": 3, "quedan": 3}
    assert len(en_repuesto()) == 3 and repo.leer("AUDIT_LOG") == []


@con_bases
def test_una_linea_que_no_entra_no_frena_a_las_demas_ni_se_pierde(db, monkeypatch):
    with bitacora_rota(con_repuesto=True):
        anotar(3)
    real = repo.insertar
    monkeypatch.setattr(repo, "insertar", lambda h, f: (_ for _ in ()).throw(ValueError("no cabe"))
                        if f.get("RESUMEN") == "línea 1" else real(h, f))
    assert repuesto.traspasar(AHORA) == {"traspasadas": 2, "sin_traspasar": 1, "no_calzan": 0, "quedan": 1}
    assert resumenes() == ["línea 0", "línea 2"]   # la línea de prueba no queda
    monkeypatch.setattr(repo, "insertar", real)
    assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": 1}
    assert resumenes() == ["línea 0", "línea 2", "línea 1"]


@con_bases
def test_cortado_entre_copiar_y_borrar_no_duplica(db, monkeypatch):
    with bitacora_rota(con_repuesto=True):
        anotar(3)
    with monkeypatch.context() as m:
        m.setattr(repuesto, "_comprobar_y_borrar", lambda: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            repuesto.traspasar(AHORA)
    assert len(en_repuesto()) == 3 and len(repo.leer("AUDIT_LOG")) == 3
    assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": 3}
    assert en_repuesto() == [] and resumenes() == ["línea 0", "línea 1", "línea 2"]


@con_bases
def test_cortado_a_mitad_de_un_lote_no_deja_nada_a_medias(db, monkeypatch):
    with bitacora_rota(con_repuesto=True):
        anotar(3)
    real, van = repuesto._copiar_una, []

    def corta(linea):
        van.append(1)
        if len(van) == 3:
            raise KeyboardInterrupt()
        return real(linea)

    with monkeypatch.context() as m:
        m.setattr(repuesto, "_copiar_una", corta)
        with pytest.raises(KeyboardInterrupt):
            repuesto.traspasar(AHORA)
    assert repo.leer("AUDIT_LOG") == [] and len(en_repuesto()) == 3
    repuesto.traspasar(AHORA)
    assert resumenes() == ["línea 0", "línea 1", "línea 2"]


@con_bases
@pytest.mark.parametrize("dano", ["distinta", "borrada"])
def test_si_lo_copiado_no_quedo_igual_no_se_borra_del_repuesto(db, monkeypatch, dano):
    with bitacora_rota(con_repuesto=True):
        anotar(2)
    real = repuesto._comprobar_y_borrar

    def primero_dana():
        if dano == "distinta":
            repo.escribir_fila("AUDIT_LOG", 2, {**repo.leer_fila("AUDIT_LOG", 2), "RESUMEN": "otra cosa"})
        else:
            repo.borrar_filas("AUDIT_LOG", [2])
        return real()

    with monkeypatch.context() as m:
        m.setattr(repuesto, "_comprobar_y_borrar", primero_dana)
        assert repuesto.traspasar(AHORA) == {"traspasadas": 1, "sin_traspasar": 0, "no_calzan": 1, "quedan": 1}
    assert [f["RESUMEN"] for _, f in en_repuesto()] == ["línea 0"]
    n = len(repo.leer("AUDIT_LOG"))
    assert repuesto.traspasar(AHORA)["no_calzan"] == 1 and len(repo.leer("AUDIT_LOG")) == n   # ni se copia otra vez


@con_bases
def test_interbloqueo_en_el_traspaso_no_duplica_ni_cuenta_dos_veces(db, monkeypatch):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    with bitacora_rota(con_repuesto=True):
        anotar(3)
    with interbloqueo_al_insertar("rce_audit_log", 1):
        assert repuesto.traspasar(AHORA) == {**VACIO, "traspasadas": 3}
    assert resumenes() == ["línea 0", "línea 1", "línea 2"]


@con_bases
def test_con_el_espejo_encendido_el_traspaso_tambien_va_a_la_planilla(db, settings):
    from rce.models import TareaEspejo
    settings.RCE_ESPEJO = True
    with bitacora_rota(con_repuesto=True):
        anotar(2)
    assert not TareaEspejo.objects.using(ALIAS).exists()
    repuesto.traspasar(AHORA)
    assert list(TareaEspejo.objects.using(ALIAS).values_list("hoja", flat=True)) == ["AUDIT_LOG"] * 2


def rechaza(monkeypatch, *resumenes_malos):
    """La normal anda, pero no acepta esas líneas."""
    real, pedidas = repo.insertar, []

    def insertar(hoja, fila):
        pedidas.append(fila.get("RESUMEN"))
        if fila.get("RESUMEN") in resumenes_malos:
            raise ValueError("no cabe")
        return real(hoja, fila)

    monkeypatch.setattr(repo, "insertar", insertar)
    return pedidas


@con_bases
def test_las_trabadas_no_tapan_a_las_nuevas(db, monkeypatch):
    monkeypatch.setattr(repuesto, "LOTE", 1)
    monkeypatch.setattr(repuesto, "LOTES_POR_CORRIDA", 2)
    with bitacora_rota(con_repuesto=True):
        anotar(4)
    rechaza(monkeypatch, "línea 0", "línea 1", "línea 2")
    repuesto.traspasar(AHORA)
    assert resumenes() == []
    repuesto.traspasar(AHORA)
    assert resumenes() == ["línea 3"]


@con_bases
def test_las_que_no_calzan_no_tapan_a_las_nuevas(db, monkeypatch):
    monkeypatch.setattr(repuesto, "LOTE", 1)
    monkeypatch.setattr(repuesto, "LOTES_POR_CORRIDA", 3)
    with bitacora_rota(con_repuesto=True):
        anotar(3)
    with monkeypatch.context() as m:
        m.setattr(repuesto, "_comprobar_y_borrar", lambda: (0, 0))
        repuesto.traspasar(AHORA)
    repo.borrar_filas("AUDIT_LOG", [2, 3])
    monkeypatch.setattr(repuesto, "LOTES_POR_CORRIDA", 2)
    assert repuesto.traspasar(AHORA)["no_calzan"] == 2
    assert repuesto.traspasar(AHORA)["traspasadas"] == 1


@con_bases
def test_en_una_corrida_cada_linea_se_intenta_una_vez(db, monkeypatch):
    with bitacora_rota(con_repuesto=True):
        anotar(2)
    pedidas = rechaza(monkeypatch, "línea 0", "línea 1")
    repuesto.traspasar(AHORA)
    assert [p for p in pedidas if p != "prueba"] == ["línea 0", "línea 1"]


@con_bases
def test_si_la_normal_vuelve_a_mitad_de_un_lote_las_demas_conservan_su_orden(db, monkeypatch):
    with bitacora_rota(con_repuesto=True):
        anotar(3)
    real, fallan = repo.insertar, [2]   # la primera línea y la prueba que le sigue

    def insertar(hoja, fila):
        if fallan[0]:
            fallan[0] -= 1
            raise RuntimeError("todavía rota")
        return real(hoja, fila)

    monkeypatch.setattr(repo, "insertar", insertar)
    assert repuesto.traspasar(AHORA)["sin_traspasar"] == 3 and resumenes() == []
    assert repuesto.traspasar(AHORA)["traspasadas"] == 3 and resumenes() == ["línea 0", "línea 1", "línea 2"]


@con_bases
def test_una_bitacora_rota_no_hace_esperar_a_la_otra(db, monkeypatch):
    monkeypatch.setattr(repuesto, "LOTE", 1)
    monkeypatch.setattr(repuesto, "LOTES_POR_CORRIDA", 2)
    with bitacora_rota(con_repuesto=True):
        anotar(3)
        auditoria_movil.registrar(AHORA, "kine.uno", "x", "", obligatoria=True)
    with bitacora_rota(("AUDIT_LOG",), con_repuesto=True):
        assert repuesto.traspasar(AHORA)["traspasadas"] == 1
    assert len(repo.leer("MOVIL_AUDITORIA")) == 1


@con_bases
def test_un_acceso_que_no_quedo_igual_no_se_borra(db, monkeypatch):
    with falla_al_insertar(RegistroAcceso._meta.db_table, 1, OperationalError("rota")):
        accesos.registrar(ahora=AHORA, quien="kine.uno@inventado.test", desde="1.2.3.4", accion="historias", episodios=["a"])
    real = repuesto._comprobar_y_borrar

    def dana():
        RegistroAcceso.objects.using(ALIAS).update(quien="otra@inventado.test")
        return real()

    monkeypatch.setattr(repuesto, "_comprobar_y_borrar", dana)
    assert repuesto.traspasar(AHORA) == {**VACIO, "no_calzan": 1, "quedan": 1}


@con_bases
@pytest.mark.parametrize("donde", ["insertar", "leer_fila"])
@pytest.mark.parametrize("codigo", [1205, 1213])
def test_un_choque_al_traspasar_sube_y_no_cuenta_como_linea_mala(db, monkeypatch, donde, codigo):
    """1205 no pasa por el reintento de `indivisible`: si se tragara, la línea quedaría como rechazada o distinta."""
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    with bitacora_rota(con_repuesto=True):
        anotar(2)
    real, fallan = getattr(repo, donde), [1]   # una sola vez: la línea de prueba que sigue entraría

    def una_vez(*a):
        if fallan and fallan.pop():
            raise OperationalError(codigo, "x")
        return real(*a)

    with monkeypatch.context() as m:
        m.setattr(repo, donde, una_vez)
        with pytest.raises(candado.Ocupado):
            repuesto.traspasar(AHORA)
    assert not BitacoraRepuesto.objects.using(ALIAS).filter(intentos__gt=0).exists()
    assert repuesto.traspasar(AHORA)["traspasadas"] == 2 and resumenes() == ["línea 0", "línea 1"]


@con_bases
def test_copiar_y_borrar_van_con_el_candado_de_las_escrituras(db, monkeypatch):
    with bitacora_rota(con_repuesto=True):
        anotar(1)
    con_candado = []
    for nombre in ("_copiar_una", "_calza"):
        real = getattr(repuesto, nombre)
        monkeypatch.setattr(repuesto, nombre, lambda x, real=real: con_candado.append(
            indivisible.tiene_candado("movil")) or real(x))
    repuesto.traspasar(AHORA)
    assert con_candado == [True, True]


# --- 4. El cron y el comando -------------------------------------------------------------------------------------------------------

def _minuto(monkeypatch) -> tuple:
    from tens import ensayo
    monkeypatch.setattr(ensayo, "refrescar", lambda: {"ok": True})
    salida, errores = StringIO(), StringIO()
    call_command("kaptus_minuto", stdout=salida, stderr=errores)
    return salida.getvalue(), errores.getvalue()


@con_bases
def test_el_minuto_lo_devuelve_solo_y_calla_si_no_hay_nada(db, monkeypatch):
    assert _minuto(monkeypatch) == ("", "")
    with bitacora_rota(con_repuesto=True):
        anotar(2)
    assert "2 línea(s) traspasadas" in _minuto(monkeypatch)[0]
    assert en_repuesto() == [] and _minuto(monkeypatch) == ("", "")


@con_bases
def test_una_falla_del_traspaso_no_tapa_el_minuto(db, monkeypatch):
    monkeypatch.setattr(repuesto, "traspasar", lambda a: (_ for _ in ()).throw(OperationalError("Paciente Inventado")))
    _, errores = _minuto(monkeypatch)
    assert "OperationalError" in errores and "nventad" not in errores
    monkeypatch.setattr(repuesto, "traspasar", lambda a: (_ for _ in ()).throw(candado.Ocupado("movil")))
    assert _minuto(monkeypatch) == ("", "")


@con_bases
def test_comando(db):
    salida = StringIO()
    call_command("rce_bitacora_repuesto", stdout=salida)
    assert "Repuesto vacío" in salida.getvalue()
    with bitacora_rota(con_repuesto=True):
        anotar(2)
    salida = StringIO()
    with pytest.raises(CommandError):
        call_command("rce_bitacora_repuesto", stdout=salida)
    assert "AUDIT_LOG: 2 línea(s)" in salida.getvalue() and len(en_repuesto()) == 2   # sin la opción solo mira
    call_command("rce_bitacora_repuesto", "--traspasar", stdout=salida)
    assert en_repuesto() == [] and len(repo.leer("AUDIT_LOG")) == 2


# --- 5. Con la tabla quitada de verdad ------------------------------------------------------------------------------------------------

@contextmanager
def sin_tabla(*tablas):
    def renombrar(de, a):
        with connections[ALIAS].cursor() as c:
            c.execute(f"ALTER TABLE {de} RENAME TO {a}")

    for t in tablas:
        renombrar(t, t + "_fuera")
    try:
        yield
    finally:
        for t in tablas:
            renombrar(t + "_fuera", t)


NORMALES = ("rce_audit_log", "rce_movil_auditoria", "rce_x_registro_acceso")


@con_transacciones
def test_sin_las_tablas_de_bitacora_se_guarda_y_al_volver_se_traspasa(client, pedir, sesion):
    antes = len(repo.leer("AUDIT_LOG"))
    with sin_tabla(*NORMALES):
        assert pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)["ok"] is True
        r = client.get("/salud")
        assert (r.status_code, r.json()["ok"], r.json()["bitacora"]) == (200, True, "repuesto")
        assert repuesto.traspasar(AHORA)["quedan"] == 1
    assert config.valor("BANNER_G", "") == "azul" and len(repo.leer("AUDIT_LOG")) == antes
    assert repuesto.traspasar(AHORA)["traspasadas"] == 1
    assert repo.leer("AUDIT_LOG")[-1]["ACCION"] == "SET_BANNER" and en_repuesto() == []


@con_transacciones
def test_sin_ninguna_de_las_dos_no_se_guarda(client, pedir, sesion):
    with sin_tabla(*NORMALES, "rce_x_bitacora_repuesto"):
        r = pedir("SET_BANNER", {"tab": "G", "valor": "azul"}, token=sesion)
        assert r["ok"] is False and "No se guardó nada" in r["error"]
        assert client.get("/salud").status_code == 503
    assert config.valor("BANNER_G", "") == ""


@solo_mariadb
@con_transacciones
def test_escrituras_y_traspasos_a_la_vez_ni_duplican_ni_pierden(sesion):
    """Con la normal fallando a ratos, 6 personas guardan y 2 corridas traspasan a la vez."""
    real, n = repo.insertar, [0]
    traba = threading.Lock()

    def a_ratos(hoja, fila):
        if hoja == "AUDIT_LOG" and fila.get("ACCION") == "AGREGAR_FASE":
            with traba:
                n[0] += 1
                falla = n[0] % 2
            if falla:
                raise RuntimeError("a ratos")
        return real(hoja, fila)

    def traspasar():
        for _ in range(10):
            try:
                repuesto.traspasar(AHORA)
            except candado.Ocupado:
                pass

    repo.insertar = a_ratos
    try:
        personas = [lambda h=h: [despachador.api("AGREGAR_FASE", {"nombre": f"Fase {h}-{i}"}, sesion, AHORA)
                                 for i in range(5)] for h in range(6)]
        salidas = en_hilos(*personas, traspasar, traspasar)
    finally:
        repo.insertar = real
    assert salidas[6:] == [None, None]
    respuestas = [r for lista in salidas[:6] for r in lista]
    assert all(r["ok"] or r["codigo"] == "LOCK_TIMEOUT" for r in respuestas)
    repuesto.traspasar(AHORA)
    ids = [f["ID"] for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "AGREGAR_FASE"]
    assert len(ids) == len(set(ids)) == sum(r["ok"] for r in respuestas) and en_repuesto() == []


@solo_mariadb
@con_transacciones
def test_fila_de_la_bitacora_retenida_no_se_desvia_al_repuesto(sesion):
    """1205 de verdad: es un choque, no una bitácora dañada."""
    tomado, soltar = threading.Event(), threading.Event()

    def otra():
        with transaction.atomic(using=ALIAS):
            repo.insertar("AUDIT_LOG", {"ID": "AUD_otra", "ACCION": "OTRA"})
            tomado.set()
            soltar.wait(60)

    def escribir():
        assert tomado.wait(30)
        try:
            with connections[ALIAS].cursor() as c:
                c.execute("SET SESSION innodb_lock_wait_timeout = 1")
            return despachador.api("SET_BANNER", {"tab": "G", "valor": "azul"}, sesion, AHORA)
        finally:
            soltar.set()

    assert en_hilos(otra, escribir)[1]["ok"] is False and en_repuesto() == []
