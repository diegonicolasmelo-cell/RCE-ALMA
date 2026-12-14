"""T10: el ensayo de traslado carga, comprueba, repite, informa y deja la base de ensayo vacía."""
import sqlite3
from urllib.parse import quote

import pytest
from django.conf import settings as ajustes
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections

from rce import models
from rce.enrutador import ALIAS, ALIAS_ENSAYO
from rce.pruebas.conftest import con_base
from rce.traslado import ensayo

# El ensayo abre su propia base, pero pytest-django bloquea toda conexión si la prueba no pide base.
pytestmark = pytest.mark.django_db

solo_mariadb = pytest.mark.skipif(connection.vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")


@pytest.fixture(autouse=True)
def base_de_ensayo_permitida(monkeypatch, django_db_blocker):
    """Django prohíbe en las pruebas toda base que no esté declarada al empezar, y la de ensayo se registra
    después. Solo en estas pruebas se repone la conexión de verdad."""
    from django.db.backends.base.base import BaseDatabaseWrapper

    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", django_db_blocker._real_ensure_connection)


@pytest.fixture
def base_sqlite(tmp_path, settings):
    """Una base de ensayo SQLite en un archivo que la prueba puede mirar después."""
    ruta = tmp_path / "ensayo.sqlite3"
    settings.RCE_BASE_ENSAYO_URL = f"sqlite:///{ruta}"
    return ruta


def _tablas(ruta) -> list:
    with sqlite3.connect(ruta) as conexion:
        # `sqlite_sequence` es interna de SQLite (no se puede borrar ni guarda datos de la planilla).
        return [fila[0] for fila in conexion.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'")]


def test_ensayo_limpio_sobre_los_datos_inventados(carpeta_inventada, settings):
    settings.RCE_BASE_ENSAYO_URL = ""
    limpio, lineas = ensayo.ensayar(carpeta_inventada)
    texto = "\n".join(lineas)
    assert limpio, texto
    for esperado in ("Base de ensayo: SQLite temporal", "1. Base de ensayo vacía al empezar: sí", "2. Tablas creadas: 49",
                     "creadas 574, cambiadas 0, borradas 0, sin cambio 0", "[OK] Celda por celda",
                     "creadas 0, cambiadas 0, borradas 0, sin cambio 574) → sin cambios: sí",
                     "6. Comprobaciones tras la segunda carga: LIMPIO",
                     "7. Base de ensayo borrada: sí (0 tablas quedan)", "RESULTADO DEL ENSAYO: LIMPIO"):
        assert esperado in texto, esperado
    assert ALIAS_ENSAYO not in connections.settings  # el alias de ensayo no queda registrado


def test_el_ensayo_deja_la_base_vacia(carpeta_inventada, base_sqlite):
    limpio, lineas = ensayo.ensayar(carpeta_inventada)
    assert limpio and "Base de ensayo: sqlite3 «" in "\n".join(lineas)
    assert _tablas(base_sqlite) == []


def test_se_puede_repetir_tres_veces_seguidas(carpeta_inventada, base_sqlite):
    for _ in range(3):
        limpio, _lineas = ensayo.ensayar(carpeta_inventada)
        assert limpio and _tablas(base_sqlite) == []


@con_base
def test_el_ensayo_no_toca_la_base_clinica_ni_la_de_tens(carpeta_inventada, settings):
    settings.RCE_BASE_ENSAYO_URL = ""
    models.Config.objects.create(fila=2, CLAVE="ESTABA_ANTES")
    limpio, _ = ensayo.ensayar(carpeta_inventada)
    assert limpio
    assert list(models.Config.objects.values_list("CLAVE", flat=True)) == ["ESTABA_ANTES"]
    assert not models.Evoluciones.objects.exists() and not models.CorridaTraslado.objects.exists()


def test_se_niega_si_la_base_de_ensayo_ya_tiene_tablas(carpeta_inventada, base_sqlite):
    with sqlite3.connect(base_sqlite) as conexion:
        conexion.execute("CREATE TABLE algo_que_no_es_del_ensayo (x)")
    limpio, lineas = ensayo.ensayar(carpeta_inventada)
    texto = "\n".join(lineas)
    assert not limpio and "no está vacía (1 tablas): el ensayo no la toca" in texto
    assert "RESULTADO DEL ENSAYO: NO LIMPIO" in texto
    assert _tablas(base_sqlite) == ["algo_que_no_es_del_ensayo"]  # no borró lo que no creó


def test_se_niega_sobre_una_base_configurada_del_servidor(carpeta_inventada, settings, tmp_path, monkeypatch):
    clave = "clave-de-prueba-no-secreta"
    del_servidor = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": tmp_path / "tens.sqlite3"},
        ALIAS: {"ENGINE": "django.db.backends.mysql", "NAME": "kaptus_rce", "HOST": "127.0.0.1", "PORT": 3306,
                "USER": "u", "PASSWORD": clave},
    }
    monkeypatch.setattr(ensayo, "_bases_del_servidor", lambda: del_servidor)
    for alias, url in (("default", f"sqlite:///{tmp_path}/tens.sqlite3"),
                       (ALIAS, f"mysql://u:{clave}@127.0.0.1:3306/kaptus_rce")):
        settings.RCE_BASE_ENSAYO_URL = url
        limpio, lineas = ensayo.ensayar(carpeta_inventada)
        texto = "\n".join(lineas)
        assert not limpio and f"es la misma que la base «{alias}» del servidor" in texto
        assert clave not in texto and "1. Base de ensayo vacía" not in texto  # ni siquiera se conectó
    assert not (tmp_path / "tens.sqlite3").exists()


def test_con_diferencias_no_queda_limpio_y_igual_borra_la_base(copia, base_sqlite):
    copia.guardar("HOJA_DE_BORRADOR", [["a"], ["b"]])
    limpio, lineas = ensayo.ensayar(copia.carpeta)
    texto = "\n".join(lineas)
    assert not limpio
    assert "EL ENSAYO NO SE PUDO COMPLETAR: La exportación trae hojas que el esquema no conoce" in texto
    assert "HOJA_DE_BORRADOR" in texto
    assert "7. Base de ensayo borrada: sí (0 tablas quedan)" in texto and "RESULTADO DEL ENSAYO: NO LIMPIO" in texto
    assert _tablas(base_sqlite) == []
    # Declarada como hoja que no se traslada, el mismo ensayo queda limpio.
    limpio, _ = ensayo.ensayar(copia.carpeta, ignorar=["HOJA_DE_BORRADOR"])
    assert limpio


def test_si_la_carga_falla_a_medias_tambien_borra_la_base(copia, base_sqlite):
    copia.guardar("MOVIL_PENDIENTES_RCE", [["id", "creado", "json"], ["p1", "2026-12-01T00:00:00.000Z", "{}"]])
    limpio, lineas = ensayo.ensayar(copia.carpeta)
    texto = "\n".join(lineas)
    assert not limpio and "EL ENSAYO NO SE PUDO COMPLETAR: La hoja MOVIL_PENDIENTES_RCE trae filas" in texto
    assert "7. Base de ensayo borrada: sí" in texto and _tablas(base_sqlite) == []


def test_un_error_inesperado_no_arrastra_datos_al_informe(copia, base_sqlite, monkeypatch):
    def reventar(*args, **kwargs):
        raise ValueError("Ñandú Güemes 99.990.001-5")

    monkeypatch.setattr(ensayo.comprobaciones, "comprobar", reventar)
    limpio, lineas = ensayo.ensayar(copia.carpeta)
    texto = "\n".join(lineas)
    assert not limpio and "EL ENSAYO FALLÓ: ValueError" in texto and "Ñandú" not in texto and "99.990" not in texto
    assert _tablas(base_sqlite) == []


def test_carpeta_que_no_es_una_exportacion(tmp_path, settings):
    settings.RCE_BASE_ENSAYO_URL = ""
    limpio, lineas = ensayo.ensayar(tmp_path)
    assert not limpio and "EL ENSAYO FALLÓ: ErrorDeExportacion — Falta el archivo manifiesto.json." in "\n".join(lineas)


def test_el_ensayo_usa_llaves_de_un_solo_uso(carpeta_inventada, settings, monkeypatch):
    settings.RCE_BASE_ENSAYO_URL = ""
    vistas = []
    original = ensayo.carga.trasladar

    def espiar(*args, **kwargs):
        vistas.append((ajustes.RCE_LLAVE_IDENTIDAD, ajustes.RCE_LLAVE_HUELLA_RUT))
        return original(*args, **kwargs)

    monkeypatch.setattr(ensayo.carga, "trasladar", espiar)
    antes = (ajustes.RCE_LLAVE_IDENTIDAD, ajustes.RCE_LLAVE_HUELLA_RUT)
    assert ensayo.ensayar(carpeta_inventada)[0] and ensayo.ensayar(carpeta_inventada)[0]
    assert (ajustes.RCE_LLAVE_IDENTIDAD, ajustes.RCE_LLAVE_HUELLA_RUT) == antes  # se reponen al terminar
    assert vistas[0] == vistas[1] and vistas[0] != antes and vistas[0][0] != vistas[0][1]
    assert vistas[2] != vistas[0]  # otro ensayo, otras llaves


def test_el_informe_del_ensayo_no_trae_valores(carpeta_inventada, settings):
    settings.RCE_BASE_ENSAYO_URL = ""
    texto = "\n".join(ensayo.ensayar(carpeta_inventada)[1])
    for en_claro in ("Ñandú", "99.990", "FICHA-INV", "@inventado", "Sin nombre ·", "token-inventado"):
        assert en_claro not in texto


def test_el_ensayo_no_deja_ignorar_una_hoja_clinica(carpeta_inventada, base_sqlite):
    """Con EVOLUCIONES ignorada el ensayo daba LIMPIO con la tabla vacía (revisión del PR #41)."""
    limpio, lineas = ensayo.ensayar(carpeta_inventada, ignorar=["EVOLUCIONES", "ARCHIVO_PACIENTES"])
    texto = "\n".join(lineas)
    assert not limpio and "No se puede ignorar una hoja del esquema: ARCHIVO_PACIENTES, EVOLUCIONES" in texto
    assert _tablas(base_sqlite) == []


# ── el comando ──

def test_comando_con_inventados(settings, capsys, tmp_path):
    settings.RCE_BASE_ENSAYO_URL = ""
    informe = tmp_path / "informe.txt"
    call_command("rce_ensayo_traslado", inventados=True, informe=str(informe))
    salida = capsys.readouterr().out
    assert "RESULTADO DEL ENSAYO: LIMPIO" in salida
    assert informe.read_text(encoding="utf-8").strip() == salida.strip()


def test_comando_con_carpeta_y_muestra(carpeta_inventada, settings, capsys):
    settings.RCE_BASE_ENSAYO_URL = ""
    call_command("rce_ensayo_traslado", str(carpeta_inventada), muestra=5, semilla=3)
    assert "muestra de 5 filas por hoja, semilla 3" in capsys.readouterr().out


def test_comando_sale_con_error_si_no_queda_limpio(copia, settings, capsys):
    settings.RCE_BASE_ENSAYO_URL = ""
    copia.guardar("HOJA_DE_BORRADOR", [["a"], ["b"]])
    with pytest.raises(CommandError, match="NO quedó limpio"):
        call_command("rce_ensayo_traslado", str(copia.carpeta))
    assert "RESULTADO DEL ENSAYO: NO LIMPIO" in capsys.readouterr().out
    call_command("rce_ensayo_traslado", str(copia.carpeta), ignorar_hoja=["HOJA_DE_BORRADOR"])


def test_comando_pide_carpeta_o_inventados_pero_no_las_dos(carpeta_inventada):
    with pytest.raises(CommandError, match="una de las dos"):
        call_command("rce_ensayo_traslado")
    with pytest.raises(CommandError, match="una de las dos"):
        call_command("rce_ensayo_traslado", str(carpeta_inventada), inventados=True)


# ── en MariaDB, como en el hosting ──

@solo_mariadb
@pytest.mark.django_db(transaction=True)
def test_ensayo_limpio_en_mariadb_y_deja_la_base_vacia(carpeta_inventada, settings):
    base = ajustes.DATABASES["default"]
    nombre = "rce_ensayo_de_prueba"
    with connection.cursor() as cursor:
        cursor.execute(f"DROP DATABASE IF EXISTS {nombre}")
        cursor.execute(f"CREATE DATABASE {nombre} CHARACTER SET utf8mb4")
    try:
        settings.RCE_BASE_ENSAYO_URL = (f"mysql://{quote(base['USER'])}:{quote(base['PASSWORD'])}@{base['HOST']}"
                                        f":{base['PORT']}/{nombre}")
        limpio, lineas = ensayo.ensayar(carpeta_inventada)
        texto = "\n".join(lineas)
        assert limpio, texto
        assert f"Base de ensayo: mysql «{nombre}»" in texto and "7. Base de ensayo borrada: sí (0 tablas quedan)" in texto
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s", [nombre])
            assert cursor.fetchone()[0] == 0
    finally:
        with connection.cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS {nombre}")
