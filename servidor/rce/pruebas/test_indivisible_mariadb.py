"""Concurrencia real de las escrituras indivisibles: varias conexiones a la vez. Solo con MariaDB (trabajo
`pruebas-mariadb` de CI, KAPTUS_PRUEBAS_DB=mysql://…): SQLite tiene un solo escritor. Todo inventado."""
import threading
from datetime import datetime, timezone

import pytest
from django.db import connections, transaction

from movil import ingreso
from rce.api import despachador
from rce.enrutador import ALIAS
from rce.logica import auditoria, config, indivisible, repo

AHORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
KINE = "kine.uno@inventado.test"
pytestmark = [
    pytest.mark.skipif(connections[ALIAS].vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…"),
    pytest.mark.django_db(transaction=True, databases=["default", ALIAS]),
]


def en_hilos(*tareas) -> list:
    """Corre cada tarea en su hilo (y su conexión); devuelve los resultados en orden, o la excepción."""
    salida = [None] * len(tareas)

    def correr(i, tarea):
        try:
            salida[i] = tarea()
        except Exception as e:  # noqa: BLE001
            salida[i] = e
        finally:
            connections.close_all()

    hilos = [threading.Thread(target=correr, args=(i, t)) for i, t in enumerate(tareas)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(120)
    return salida


@pytest.fixture
def sesion():
    repo.insertar("KINESIOLOGOS", {"FIRMA": "KU1", "NOMBRE": "Kine Uno Inventada", "EMAIL": KINE, "ACTIVO": True})
    return ingreso.abrir_sesion(KINE, AHORA)[0]


def test_muchas_escrituras_a_la_vez_cada_cambio_con_su_linea(sesion):
    def tarea(h):
        return lambda: [despachador.api("AGREGAR_FASE", {"nombre": f"Fase {h}-{i}"}, sesion, AHORA) for i in range(5)]
    respuestas = [r for lista in en_hilos(*[tarea(h) for h in range(8)]) for r in lista]
    bien = sum(r["ok"] for r in respuestas)
    assert all(r["ok"] or r["codigo"] == "LOCK_TIMEOUT" for r in respuestas) and bien > 0
    fases = [f for f in repo.leer("CATALOGOS") if str(f.get("VALOR", "")).startswith("Fase ")]
    lineas = [f for f in repo.leer("AUDIT_LOG") if f["ACCION"] == "AGREGAR_FASE"]
    assert len(fases) == len(lineas) == bien


def test_interbloqueo_de_verdad_se_repite_y_quedan_los_dos():
    """Dos escrituras que toman las mismas dos filas en orden contrario (sin el candado común, para provocarlo)."""
    for clave in ("A", "B"):
        config.escribir(clave, "0")
    encuentro, vueltas = threading.Barrier(2), []

    def tarea(nombre, orden):
        def hacer():
            vueltas.append(nombre)
            config.escribir(orden[0], nombre)
            if vueltas.count(nombre) == 1:
                encuentro.wait(30)
            config.escribir(orden[1], nombre)
            auditoria.auditar(AHORA, accion="CRUCE", resumen=nombre)
            return {"ok": True}
        return lambda: indivisible.todo_o_nada(hacer, con_candado=False)

    assert en_hilos(tarea("uno", "AB"), tarea("dos", "BA")) == [{"ok": True}] * 2
    assert len(vueltas) == 3   # la víctima repitió
    assert sorted(f["RESUMEN"] for f in repo.leer("AUDIT_LOG")) == ["dos", "uno"]
    assert config.valor("A", "") == config.valor("B", "")   # quedó entera la última, no una mezcla


def test_si_la_linea_no_obtiene_su_lugar_a_tiempo_no_queda_el_cambio(sesion):
    """Otra conexión retiene el número de fila que tocaría en AUDIT_LOG: la espera se agota (1205)."""
    tomado, soltar = threading.Event(), threading.Event()

    def otra():
        with transaction.atomic(using=ALIAS):
            repo.insertar("AUDIT_LOG", {"ID": "AUD_otra", "ACCION": "OTRA"})
            tomado.set()
            soltar.wait(60)
        return True

    def escribir():
        assert tomado.wait(30)
        try:
            with connections[ALIAS].cursor() as c:
                c.execute("SET SESSION innodb_lock_wait_timeout = 1")
            return despachador.api("SET_BANNER", {"tab": "G", "valor": "azul"}, sesion, AHORA)
        finally:
            soltar.set()

    _, r = en_hilos(otra, escribir)
    assert r["ok"] is False and config.valor("BANNER_G", "") == ""
    assert [f["ACCION"] for f in repo.leer("AUDIT_LOG")] == ["OTRA"]
    assert despachador.api("SET_BANNER", {"tab": "G", "valor": "azul"}, sesion, AHORA)["ok"] is True
