"""MariaDB con la misma conducta que SQLite (etapa 2, Tarea 1; foco de revisión 1 y 5).

Las pruebas marcadas `solo_mariadb` corren solo si la base de pruebas es MariaDB/MySQL
(`KAPTUS_PRUEBAS_DB=mysql://…`, como el trabajo `pruebas-mariadb` de CI); en SQLite se saltan.
Las demás (lectura de `DATABASE_URL`, SQL de la migración 0004, candado ocupado) corren en cualquier base.
"""
import importlib
import os
import sys
import threading

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError, connection, connections, transaction

from tens.models import Registro
from tens.servicio import acceso

solo_mariadb = pytest.mark.skipif(connection.vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")

COLACION = "utf8mb4_nopad_bin"
CLAVE_RARA = "p@ss:w/rd%#?"  # ficticia, para probar que la contraseña url-encoded se decodifica
URL_MYSQL = "mysql://kaptus_app:p%40ss%3Aw%2Frd%25%23%3F@db.e.test:3307/kaptus_tens"


# ---------------------------------------------------------------------------
# DATABASE_URL=mysql://… (corren en cualquier base)
# ---------------------------------------------------------------------------

def test_mysql_url_completa(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", URL_MYSQL)
    base = settings_sin_secretos().DATABASES["default"]
    assert base["ENGINE"] == "django.db.backends.mysql"
    assert base["NAME"] == "kaptus_tens"
    assert base["USER"] == "kaptus_app"
    assert base["PASSWORD"] == CLAVE_RARA
    assert base["HOST"] == "db.e.test"
    assert base["PORT"] == 3307
    assert base["CONN_MAX_AGE"] == 60
    assert base["OPTIONS"]["charset"] == "utf8mb4"
    assert base["OPTIONS"]["isolation_level"] == "read committed"
    assert base["OPTIONS"]["connect_timeout"] == 5
    assert "SET sql_mode='STRICT_TRANS_TABLES'" in base["OPTIONS"]["init_command"]
    # La espera por el candado no pasa de 10 s (como el `timeout` de SQLite), no los 50 s por defecto de InnoDB.
    assert "innodb_lock_wait_timeout=10" in base["OPTIONS"]["init_command"]
    # Sin COLLATION: la base de pruebas nace como la de producción y solo la 0004 la deja binaria.
    assert base["TEST"] == {"CHARSET": "utf8mb4"}


def test_mysql_sin_puerto_queda_vacio(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", "mysql://kaptus_app:clave@localhost/kaptus_tens")
    base = settings_sin_secretos().DATABASES["default"]
    assert base["PORT"] == "" and base["HOST"] == "localhost" and base["PASSWORD"] == "clave"


@pytest.mark.parametrize("url", [
    "mysql://kaptus_app:p%40ss%3Aw%2Frd%25%23%3F@db.e.test:3307/",      # sin nombre de base
    "mysql://kaptus_app:p%40ss%3Aw%2Frd%25%23%3F@db.e.test:puerto/kt",  # puerto que no es número
    "oracle://kaptus_app:p%40ss%3Aw%2Frd%25%23%3F@db.e.test:3307/kt",   # esquema no soportado
])
def test_mysql_url_mala_no_muestra_la_clave(settings_sin_secretos, monkeypatch, url):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    texto = str(e.value) + repr(e.value.__cause__) + repr(e.value.__context__)
    assert "DATABASE_URL" in str(e.value)
    assert "p%40ss" not in texto and "p@ss" not in texto


def test_pruebas_respetan_kaptus_pruebas_db(monkeypatch):
    monkeypatch.setenv("KAPTUS_PRUEBAS_DB", URL_MYSQL)
    try:
        sys.modules.pop("kaptus.settings", None)
        sys.modules.pop("kaptus.settings_pruebas", None)
        m = importlib.import_module("kaptus.settings_pruebas")
        base = m.DATABASES["default"]
        assert base["ENGINE"] == "django.db.backends.mysql" and base["NAME"] == "kaptus_tens"
        assert base["TEST"] == {"CHARSET": "utf8mb4"}
    finally:
        sys.modules.pop("kaptus.settings", None)
        sys.modules.pop("kaptus.settings_pruebas", None)


def test_pruebas_sin_kaptus_pruebas_db_usan_sqlite(monkeypatch):
    monkeypatch.delenv("KAPTUS_PRUEBAS_DB", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        sys.modules.pop("kaptus.settings", None)
        sys.modules.pop("kaptus.settings_pruebas", None)
        m = importlib.import_module("kaptus.settings_pruebas")
        assert m.DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3"
    finally:
        sys.modules.pop("kaptus.settings", None)
        sys.modules.pop("kaptus.settings_pruebas", None)


# ---------------------------------------------------------------------------
# Candado ocupado en MariaDB → OCUPADO_REINTENTAR (corre en cualquier base)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("args", [
    (1205, "Lock wait timeout exceeded; try restarting transaction"),
    (1213, "Deadlock found when trying to get lock; try restarting transaction"),
])
def test_mariadb_candado_ocupado_es_ocupado_reintentar(args):
    assert acceso.base_ocupada(OperationalError(*args)) is True


def test_otro_error_de_mariadb_no_es_ocupado():
    assert acceso.base_ocupada(OperationalError(2006, "MySQL server has gone away")) is False


# ---------------------------------------------------------------------------
# Migración 0004 (SQL revisado sin MariaDB: se espía el schema_editor)
# ---------------------------------------------------------------------------

class _EditorEspia:
    def __init__(self, vendor):
        self.sql = []
        comillas = "`{}`" if vendor == "mysql" else '"{}"'
        self.connection = type("C", (), {"vendor": vendor,
                                          "ops": type("O", (), {"quote_name": staticmethod(comillas.format)})()})()

    def execute(self, sql, params=()):
        self.sql.append(sql)


def _migracion_0004():
    return importlib.import_module("tens.migrations.0004_colacion_mariadb")


def test_0004_no_hace_nada_fuera_de_mysql():
    from django.apps import apps

    editor = _EditorEspia("sqlite")
    _migracion_0004().colacion_binaria(apps, editor)
    assert editor.sql == []


def test_0004_convierte_todas_las_tablas_de_tens_en_mysql():
    from django.apps import apps

    editor = _EditorEspia("mysql")
    _migracion_0004().colacion_binaria(apps, editor)
    tablas = sorted(m._meta.db_table for m in apps.get_app_config("tens").get_models())
    # con tens_intento (0005), tens_pertenencia (0006) y tens_estadia (0007); la 0004 real ve solo las 8 de entonces
    assert len(tablas) == 11
    assert editor.sql == (
        ["SET FOREIGN_KEY_CHECKS = 0"]
        + [f"ALTER TABLE `{t}` CONVERT TO CHARACTER SET utf8mb4 COLLATE {COLACION}" for t in tablas]
        + ["SET FOREIGN_KEY_CHECKS = 1"]
    )


def test_0004_corre_fuera_de_transaccion():
    """MariaDB no deshace DDL: Django lanza TransactionManagementError si el ALTER va dentro de un atomic."""
    assert _migracion_0004().Migration.operations[0].atomic is False


def test_0004_reactiva_las_llaves_aunque_falle_un_alter():
    from django.apps import apps

    editor = _EditorEspia("mysql")

    def falla(sql, params=()):
        editor.sql.append(sql)
        if sql.startswith("ALTER"):
            raise OperationalError(1846, "ficticio")

    editor.execute = falla
    with pytest.raises(OperationalError):
        _migracion_0004().colacion_binaria(apps, editor)
    assert editor.sql[-1] == "SET FOREIGN_KEY_CHECKS = 1"


# ---------------------------------------------------------------------------
# Migración 0005: tens_intento nace con la colación por defecto; se convierte como la 0004
# ---------------------------------------------------------------------------

def _migracion_0005():
    return importlib.import_module("tens.migrations.0005_intento_y_permiso")


def test_0005_no_hace_nada_fuera_de_mysql():
    from django.apps import apps

    editor = _EditorEspia("sqlite")
    _migracion_0005().colacion_intento(apps, editor)
    assert editor.sql == []


def test_0005_convierte_solo_tens_intento_en_mysql():
    from django.apps import apps

    editor = _EditorEspia("mysql")
    _migracion_0005().colacion_intento(apps, editor)
    assert editor.sql == [
        "SET FOREIGN_KEY_CHECKS = 0",
        f"ALTER TABLE `tens_intento` CONVERT TO CHARACTER SET utf8mb4 COLLATE {COLACION}",
        "SET FOREIGN_KEY_CHECKS = 1",
    ]


def test_0005_corre_fuera_de_transaccion_y_despues_de_crear_la_tabla():
    from django.db import migrations

    ops = _migracion_0005().Migration.operations
    assert isinstance(ops[0], migrations.CreateModel) and ops[0].name == "Intento"
    assert isinstance(ops[-1], migrations.RunPython) and ops[-1].atomic is False


# ---------------------------------------------------------------------------
# Migración 0006: tens_pertenencia también nace con la colación por defecto; se convierte como la 0004
# ---------------------------------------------------------------------------

def _migracion_0006():
    return importlib.import_module("tens.migrations.0006_pertenencia")


def test_0006_no_hace_nada_fuera_de_mysql():
    from django.apps import apps

    editor = _EditorEspia("sqlite")
    _migracion_0006().colacion_pertenencia(apps, editor)
    assert editor.sql == []


def test_0006_convierte_solo_tens_pertenencia_en_mysql():
    from django.apps import apps

    editor = _EditorEspia("mysql")
    _migracion_0006().colacion_pertenencia(apps, editor)
    assert editor.sql == [
        "SET FOREIGN_KEY_CHECKS = 0",
        f"ALTER TABLE `tens_pertenencia` CONVERT TO CHARACTER SET utf8mb4 COLLATE {COLACION}",
        "SET FOREIGN_KEY_CHECKS = 1",
    ]


def test_0006_corre_fuera_de_transaccion_y_despues_de_crear_la_tabla():
    from django.db import migrations

    ops = _migracion_0006().Migration.operations
    assert isinstance(ops[0], migrations.CreateModel) and ops[0].name == "Pertenencia"
    assert isinstance(ops[-1], migrations.RunPython) and ops[-1].atomic is False


# ---------------------------------------------------------------------------
# Migración 0007: tens_estadia también nace con la colación por defecto; se convierte como la 0004
# ---------------------------------------------------------------------------

def _migracion_0007():
    return importlib.import_module("tens.migrations.0007_estadia")


def test_0007_no_hace_nada_fuera_de_mysql():
    from django.apps import apps

    editor = _EditorEspia("sqlite")
    _migracion_0007().colacion_estadia(apps, editor)
    assert editor.sql == []


def test_0007_convierte_solo_tens_estadia_en_mysql():
    from django.apps import apps

    editor = _EditorEspia("mysql")
    _migracion_0007().colacion_estadia(apps, editor)
    assert editor.sql == [
        "SET FOREIGN_KEY_CHECKS = 0",
        f"ALTER TABLE `tens_estadia` CONVERT TO CHARACTER SET utf8mb4 COLLATE {COLACION}",
        "SET FOREIGN_KEY_CHECKS = 1",
    ]


def test_0007_corre_fuera_de_transaccion_y_despues_de_crear_la_tabla():
    from django.db import migrations

    ops = _migracion_0007().Migration.operations
    assert isinstance(ops[0], migrations.CreateModel) and ops[0].name == "Estadia"
    assert isinstance(ops[-1], migrations.RunPython) and ops[-1].atomic is False


# ---------------------------------------------------------------------------
# Solo en MariaDB
# ---------------------------------------------------------------------------

def test_con_kaptus_pruebas_db_mysql_ninguna_prueba_de_mariadb_se_salta():
    """En el trabajo `pruebas-mariadb` de CI las pruebas de abajo deben correr, no saltarse en silencio."""
    if os.environ.get("KAPTUS_PRUEBAS_DB", "").startswith("mysql"):
        assert connection.vendor == "mysql"


@solo_mariadb
def test_id_distingue_mayusculas_y_espacio_final(sesion_tens1, censo_de_seis, sincronizar_con, registro):
    r1 = sincronizar_con(sesion_tens1, [registro(id="a1")])
    r2 = sincronizar_con(sesion_tens1, [registro(id="A1")])
    r3 = sincronizar_con(sesion_tens1, [registro(id="a1 ")])
    assert (r1["aceptados"], r2["aceptados"], r3["aceptados"]) == (["a1"], ["A1"], ["a1 "])
    assert Registro.objects.count() == 3
    assert sorted(Registro.objects.values_list("id", flat=True)) == sorted(["a1", "A1", "a1 "])


@solo_mariadb
@pytest.mark.django_db
def test_conexion_utf8mb4_estricta():
    with connection.cursor() as c:
        c.execute("SELECT @@character_set_connection, @@sql_mode")
        juego, modo = c.fetchone()
    assert juego == "utf8mb4" and "STRICT_TRANS_TABLES" in modo


@solo_mariadb
def test_texto_fuera_del_plano_basico_vuelve_igual(sesion_tens1, censo_de_seis, sincronizar_con, registro):
    r = sincronizar_con(sesion_tens1, [registro(id="emoji", obs="🙂 ok")])
    assert r["aceptados"] == ["emoji"]
    assert Registro.objects.get(pk="emoji").obs == "🙂 ok"


@solo_mariadb
@pytest.mark.django_db
def test_tablas_y_columnas_de_tens_con_colacion_binaria_sin_relleno():
    with connection.cursor() as c:
        c.execute("SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES "
                  "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE 'tens\\_%%'")
        tablas = dict(c.fetchall())
        c.execute("SELECT TABLE_NAME, COLUMN_NAME, COLLATION_NAME FROM information_schema.COLUMNS "
                  "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE 'tens\\_%%' AND COLLATION_NAME IS NOT NULL")
        columnas = c.fetchall()
    # la 0005, la 0006 y la 0007 convierten las nuevas
    assert len(tablas) == 11 and {"tens_intento", "tens_pertenencia", "tens_estadia"} <= set(tablas)
    assert set(tablas.values()) == {COLACION}
    assert columnas and {col for _, _, col in columnas} == {COLACION}


@solo_mariadb
@pytest.mark.django_db(transaction=True)
def test_candado_tomado_por_otro_proceso_responde_ocupado():
    """Foco 5: el candado serializa en MariaDB como en SQLite; quien no lo obtiene a tiempo recibe
    OCUPADO_REINTENTAR (no un error interno)."""
    from tens.models import Candado

    tomado, soltar, fallas = threading.Event(), threading.Event(), []

    def otro():
        try:
            with transaction.atomic():
                Candado.objects.select_for_update().get_or_create(pk=1)
                tomado.set()
                soltar.wait(30)
        except Exception as e:  # pragma: no cover - solo si el hilo falla
            fallas.append(e)
        finally:
            tomado.set()
            connections.close_all()

    hilo = threading.Thread(target=otro)
    hilo.start()
    try:
        assert tomado.wait(30)
        with connection.cursor() as c:
            c.execute("SET SESSION innodb_lock_wait_timeout = 1")
        r = acceso.bajo_candado(lambda: {"ok": True})
    finally:
        soltar.set()
        hilo.join(30)
        with connection.cursor() as c:
            c.execute("SET SESSION innodb_lock_wait_timeout = 10")
    assert fallas == []
    assert r == acceso.error("OCUPADO_REINTENTAR")
    assert acceso.bajo_candado(lambda: {"ok": True}) == {"ok": True}


@solo_mariadb
@pytest.mark.django_db
def test_clave_de_intento_distingue_mayusculas_y_espacio_final():
    """Foco 1 y 5: «p:o:host-a», «p:o:HOST-A» y «p:o:host-a » son tres contadores distintos."""
    from datetime import timedelta

    from tens.pruebas.fabrica import AHORA
    from tens.servicio import limite

    limite.anotar("p:o:host-a", AHORA)
    ventana = timedelta(minutes=15)
    assert limite.excedido("p:o:host-a", AHORA, 1, ventana) is True
    assert limite.excedido("p:o:HOST-A", AHORA, 1, ventana) is False
    assert limite.excedido("p:o:host-a ", AHORA, 1, ventana) is False
