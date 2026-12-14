"""Respaldo de las dos bases: la de TENS (`default`) y la clínica (`rce`). Todo con datos inventados.

Usa los programas falsos de test_respaldo.py. La restauración va de verdad: en SQLite con el volcado propio y en
MariaDB (trabajo `pruebas-mariadb` del CI) con `mariadb-dump` y `mariadb` reales."""
import gzip
import json
import os
import re
import sqlite3
import stat
import subprocess
import time
from datetime import date

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connections
from django.utils import timezone

from rce import identidad
from rce.enrutador import ALIAS
from rce.logica import repo
from rce.models import RegistroAcceso, TareaEspejo, modelo
from rce.pruebas.conftest import carpeta_inventada, exportacion  # noqa: F401  (fixtures)
from rce.traslado import carga
from tens.models import Persona
from tens.pruebas.test_respaldo import VOLCADO_BUENO, dias, programas_falsos, solo_sqlite  # noqa: F401
from tens.pruebas.test_respaldo import _sin_temporales
from tens.servicio import config, respaldo
from tens.servicio.respaldo import que_borrar

con_bases = pytest.mark.django_db(databases=["default", ALIAS])
solo_mariadb = pytest.mark.skipif(connections["default"].vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")

CLAVE_RCE = "otra-clave-secreta-7c1"
TABLAS_RCE = sorted(m._meta.db_table for m in apps.get_app_config("rce").get_models())
VOLCADO_RCE = (b"-- MariaDB dump 10.19\n" + b"".join(f"CREATE TABLE `{t}` (\n  `id` int\n);\n".encode() for t in TABLAS_RCE)
               + b"-- Dump completed on 2026-12-09  3:45:02\n")
CABECERA = b"age-encryption.org/v1\n"
DE_TENS = ["diarios/2026-12-09.huella.json", "diarios/2026-12-09.sql.gz.age",
           "mensuales/2026-12.huella.json", "mensuales/2026-12.sql.gz.age"]
DE_LA_CLINICA = ["rce/diarios/rce-2026-12-09.huella.json", "rce/diarios/rce-2026-12-09.sql.gz.age",
                 "rce/mensuales/rce-2026-12.huella.json", "rce/mensuales/rce-2026-12.sql.gz.age"]


@pytest.fixture
def dos_bases(request, settings, monkeypatch):
    """Los programas falsos con la base clínica configurada (test_respaldo.py la quita)."""
    clinica = settings.DATABASES[ALIAS]
    p = request.getfixturevalue("programas_falsos")
    monkeypatch.setitem(settings.DATABASES, ALIAS, {**clinica, "PASSWORD": CLAVE_RCE})  # ya es una copia
    p.volcado(salida=VOLCADO_RCE, base="rce")
    return p


def _abrir(archivo) -> bytes:
    datos = archivo.read_bytes()
    assert datos.startswith(CABECERA)
    return gzip.decompress(datos[len(CABECERA):])


def _falla(*args) -> str:
    with pytest.raises(CommandError) as e:
        call_command("kaptus_respaldo", *args)
    assert CLAVE_RCE not in str(e.value)
    return str(e.value)


# --------------------------------------------------------------------------------------------- camino feliz

@con_bases
def test_sube_las_dos_bases_con_nombres_distintos(dos_bases, capsys):
    p = dos_bases
    huella_rce = respaldo.huella(ALIAS)
    call_command("kaptus_respaldo")
    assert p.en_la_nube() == sorted(DE_TENS + DE_LA_CLINICA)
    assert _abrir(p.nube / "diarios/2026-12-09.sql.gz.age") == VOLCADO_BUENO
    assert _abrir(p.nube / "rce/diarios/rce-2026-12-09.sql.gz.age") == VOLCADO_RCE
    assert json.loads((p.nube / "rce/diarios/rce-2026-12-09.huella.json").read_text()) == huella_rce
    assert config.prop("RESPALDO_EN").startswith("2026-12-09T06:45:0")
    assert config.prop("RESPALDO_RCE_EN").startswith("2026-12-09T06:45:0")
    assert len(capsys.readouterr().out.strip().splitlines()) == 2
    assert _sin_temporales(p)


@con_bases
def test_solo_local_deja_las_dos_en_predeploy(dos_bases):
    call_command("kaptus_respaldo", "--solo-local")
    assert sorted(x.name for x in dos_bases.predeploy.iterdir()) == [
        "2026-12-09_034500.huella.json", "2026-12-09_034500.sql.gz.age",
        "rce-2026-12-09_034500.huella.json", "rce-2026-12-09_034500.sql.gz.age"]
    cifrado = dos_bases.predeploy / "rce-2026-12-09_034500.sql.gz.age"
    assert stat.S_IMODE(cifrado.stat().st_mode) == 0o600 and _abrir(cifrado) == VOLCADO_RCE
    assert dos_bases.rclone.llamadas == [] and config.prop("RESPALDO_RCE_EN") is None


@con_bases
def test_cada_base_usa_su_archivo_de_opciones(dos_bases, settings):
    propio = dos_bases.raiz / "my-rce.cnf"
    propio.write_text("[client]\n")
    propio.chmod(0o600)
    settings.KAPTUS_RESPALDO_MYCNF_RCE = str(propio)
    call_command("kaptus_respaldo")
    de_tens, de_rce = dos_bases.volcado_prog.llamadas
    assert de_tens[0] == f"--defaults-file={dos_bases.mycnf}" and de_rce[0] == f"--defaults-file={propio}"
    assert de_rce[-1] == str(settings.DATABASES[ALIAS]["NAME"])


@con_bases
def test_sin_archivo_propio_usa_el_de_siempre(dos_bases):
    call_command("kaptus_respaldo")
    assert {a[0] for a in dos_bases.volcado_prog.llamadas} == {f"--defaults-file={dos_bases.mycnf}"}


# --------------------------------------------------------------------------------------------- una falla, la otra sigue

@con_bases
@pytest.mark.parametrize("args", [(), ("--solo-local",)])
def test_si_falla_la_clinica_la_de_tens_se_respalda_igual(dos_bases, args, capsys):
    p = dos_bases
    p.volcado(salida=b"", base="rce")
    texto = _falla(*args)
    assert "clínica (rce)" in texto and "vacío" in texto and "TENS (default)" not in texto
    if args:
        assert len(list(p.predeploy.glob("*.sql.gz.age"))) == 1
    else:
        assert p.en_la_nube() == DE_TENS
        assert config.prop("RESPALDO_EN") and config.prop("RESPALDO_RCE_EN") is None
    assert "2026-12-09" in capsys.readouterr().out  # la que sí quedó se anota en el log
    assert _sin_temporales(p)


@con_bases
def test_si_falla_la_de_tens_la_clinica_se_respalda_igual(dos_bases):
    dos_bases.volcado(codigo=2)
    texto = _falla()
    assert "TENS (default)" in texto and "clínica (rce)" not in texto
    assert dos_bases.en_la_nube() == DE_LA_CLINICA
    assert config.prop("RESPALDO_EN") is None and config.prop("RESPALDO_RCE_EN")


@con_bases
def test_si_fallan_las_dos_se_nombran_las_dos(dos_bases):
    dos_bases.falla("age")
    texto = _falla()
    assert "TENS (default)" in texto and "clínica (rce)" in texto and dos_bases.en_la_nube() == []


@con_bases
def test_una_base_caida_no_impide_la_otra_ni_muestra_el_mensaje_del_motor(dos_bases, monkeypatch):
    real = respaldo.huella

    def huella(alias="default"):
        if alias == "default":
            raise OperationalError(1045, f"Access denied ({CLAVE_RCE}, fila de Paciente Inventado)")
        return real(alias)
    monkeypatch.setattr(respaldo, "huella", huella)
    texto = _falla()
    assert "OperationalError 1045" in texto and "Paciente Inventado" not in texto
    assert dos_bases.en_la_nube() == DE_LA_CLINICA


@con_bases
def test_la_clave_de_la_clinica_no_sale_en_el_error(dos_bases):
    (dos_bases.bin / "volcado.error").write_text(f"mariadb-dump: error con {CLAVE_RCE}\n")
    dos_bases.volcado(codigo=2, base="rce")
    assert "***" in _falla()


@con_bases
def test_permisos_del_archivo_propio_nombran_su_ajuste(dos_bases, settings):
    settings.KAPTUS_RESPALDO_MYCNF_RCE = str(dos_bases.raiz / "no-existe.cnf")
    assert "KAPTUS_RESPALDO_MYCNF_RCE" in _falla()
    assert dos_bases.en_la_nube() == DE_TENS


@con_bases
def test_clinica_sin_tablas_dice_que_falta_migrar(dos_bases, monkeypatch):
    real = respaldo._tablas_en_la_base
    monkeypatch.setattr(respaldo, "_tablas_en_la_base", lambda alias: set() if alias == ALIAS else real(alias))
    assert "migrate --database rce" in _falla()
    assert dos_bases.en_la_nube() == DE_TENS


@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])  # MariaDB no deshace el DDL
@pytest.mark.parametrize("alias, tabla", [(ALIAS, "rce_x_tarea_espejo"), (ALIAS, "rce_x_candado"),
                                          ("default", "tens_candado")])
def test_una_tabla_que_falta_pide_migrar_y_la_nombra(dos_bases, alias, tabla):
    """De verdad, sin imitar el error: la tabla no está (con otro nombre) en el motor que toque."""
    def renombrar(de, a):
        with connections[alias].cursor() as cursor:
            cursor.execute(f"ALTER TABLE {de} RENAME TO {a}")
    renombrar(tabla, "apartada")
    try:
        texto = _falla()
    finally:
        renombrar("apartada", tabla)
    assert f"migrate --database {alias}" in texto and tabla in texto and "inesperado" not in texto
    assert dos_bases.en_la_nube() == (DE_TENS if alias == ALIAS else DE_LA_CLINICA)
    assert len(dos_bases.volcado_prog.llamadas) == 1


# --------------------------------------------------------------------------------------------- la conexión ociosa

@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_la_conexion_se_reabre_antes_de_anotar_la_hora(dos_bases, monkeypatch):
    """Subir puede tardar más que el wait_timeout: se anota con una conexión nueva, no con la que quedó ociosa."""
    pasos = []
    real = config.poner_prop
    cerrar = connections["default"].close
    monkeypatch.setattr(connections["default"], "close", lambda: (pasos.append("cierra"), cerrar()))
    monkeypatch.setattr(config, "poner_prop", lambda *a: (pasos.append(a[0]), real(*a)))
    call_command("kaptus_respaldo")
    for propiedad in ("RESPALDO_EN", "RESPALDO_RCE_EN"):
        assert pasos[pasos.index(propiedad) - 1] == "cierra"


@solo_mariadb
@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_un_wait_timeout_corto_no_informa_falla(dos_bases, monkeypatch):
    real = respaldo._subir

    def subir_lento(*args):
        for alias in ("default", ALIAS):
            connections[alias].close()   # la que dejó muerta la subida anterior
            with connections[alias].cursor() as cursor:
                cursor.execute("SET SESSION wait_timeout=1")
        time.sleep(2)   # el servidor corta las dos: el respaldo tiene que reabrirlas
        real(*args)
    monkeypatch.setattr(respaldo, "_subir", subir_lento)
    try:
        call_command("kaptus_respaldo")
        assert config.prop("RESPALDO_EN") and config.prop("RESPALDO_RCE_EN")
    finally:
        for alias in ("default", ALIAS):   # que ninguna conexión cortada llegue a la prueba siguiente
            connections[alias].close()


@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_cada_base_parte_con_su_conexion_recien_abierta(dos_bases, monkeypatch):
    """La de la clínica pudo quedar ociosa mientras subía la de TENS."""
    pasos = []
    tablas, cerrar = respaldo._tablas_en_la_base, connections[ALIAS].close
    monkeypatch.setattr(connections[ALIAS], "close", lambda: (pasos.append("cierra"), cerrar()))
    monkeypatch.setattr(respaldo, "_tablas_en_la_base", lambda a: (pasos.append(a), tablas(a))[1])
    call_command("kaptus_respaldo")
    assert pasos[pasos.index(ALIAS) - 1] == "cierra"


@con_bases
def test_si_no_se_puede_anotar_dice_que_el_archivo_si_subio(dos_bases, monkeypatch):
    def falla(*a):
        raise OperationalError(2006, "server has gone away")
    monkeypatch.setattr(config, "poner_prop", falla)
    texto = _falla()
    assert texto.count("sí quedó subido") == 2 and "2006" in texto
    assert dos_bases.en_la_nube() == sorted(DE_TENS + DE_LA_CLINICA)


@con_bases
def test_volcado_sin_una_tabla_clinica_falla_aunque_no_este_en_la_huella(dos_bases):
    corto = VOLCADO_RCE.replace(b"CREATE TABLE `rce_x_registro_acceso`", b"-- `rce_x_registro_acceso`")
    dos_bases.volcado(salida=corto, base="rce")
    assert "rce_x_registro_acceso" in _falla()


# --------------------------------------------------------------------------------------------- rotación

def test_que_borrar_mira_una_base_a_la_vez():
    hoy = date(2026, 2, 9)
    de_tens = [f"diarios/{d}.sql.gz.age" for d in dias(date(2026, 1, 1), 40)]
    de_rce = [f"rce/diarios/rce-{d}.sql.gz.age" for d in dias(date(2026, 1, 6), 35)]
    assert que_borrar(de_tens + de_rce, hoy) == de_tens[:10]
    assert que_borrar(de_tens + de_rce, hoy, base=respaldo.CLINICA) == de_rce[:5]
    # Los de la otra base no ocupan cupo ni se borran, aunque sean muchos y más nuevos.
    assert que_borrar(de_tens[:5] + de_rce, hoy) == [] and que_borrar(de_tens, hoy, base=respaldo.CLINICA) == []
    ajenos = ["rce/diarios/2020-01-01.sql.gz.age", "diarios/rce-2020-01-01.sql.gz.age"]
    assert not set(ajenos) & set(que_borrar(ajenos + de_rce, hoy, base=respaldo.CLINICA) + que_borrar(ajenos + de_tens, hoy))


@con_bases
def test_rota_cada_base_por_su_lado_y_su_mensual_es_propio(dos_bases):
    p = dos_bases
    for d in dias(date(2026, 11, 1), 38):  # 1-nov … 8-dic
        p.poner_en_la_nube(f"diarios/{d}.sql.gz.age")
        p.poner_en_la_nube(f"rce/diarios/rce-{d}.sql.gz.age")
    p.poner_en_la_nube("mensuales/2026-12.sql.gz.age", b"el del primero")  # el de TENS ya está; el de la clínica no
    call_command("kaptus_respaldo")
    nube = p.en_la_nube()
    for carpeta in ("diarios/", "rce/diarios/"):
        assert len([n for n in nube if n.startswith(carpeta) and n.endswith(".age")]) == 30
    assert (p.nube / "mensuales/2026-12.sql.gz.age").read_bytes() == b"el del primero"
    assert "rce/mensuales/rce-2026-12.sql.gz.age" in nube


# --------------------------------------------------------------------------------------------- huella

@con_bases
def test_huella_de_la_clinica_sin_valores_y_por_comando(capsys):
    repo.insertar("CAMAS_ESTADO", {"CAMA": 1, "NOMBRE": "Paciente Inventado", "RUT": "11.111.111-1"})
    antes = respaldo.huella(ALIAS)
    assert antes["tablas"][modelo("CAMAS_ESTADO")._meta.db_table]["filas"] == 1
    assert "Inventado" not in json.dumps(antes) and "11.111" not in json.dumps(antes)
    call_command("kaptus_huella", "--base", "rce")
    assert json.loads(capsys.readouterr().out) == antes
    # Las filas que nacen solas (cada lectura con nombre, cada tarea del espejo) no cambian la huella: si no, un
    # respaldo con gente usando la pantalla fallaría siempre por «la base cambió».
    RegistroAcceso.objects.using(ALIAS).create(en=timezone.now(), quien="inventado", accion="X")
    TareaEspejo.objects.using(ALIAS).create(hoja="CONFIG", fila=1, operacion="X", creado=timezone.now())
    despues = respaldo.huella(ALIAS)
    assert despues["tablas"] == antes["tablas"]
    assert antes["aparte"] == {"rce_x_registro_acceso": 0, "rce_x_tarea_espejo": 0, "rce_x_bitacora_repuesto": 0}
    assert despues["aparte"] == {"rce_x_registro_acceso": 1, "rce_x_tarea_espejo": 1, "rce_x_bitacora_repuesto": 0}  # se informa, no decide


@con_bases
def test_la_huella_de_una_hoja_cambia_si_cambia_el_contenido_de_una_fila():
    tabla = modelo("CAMAS_ESTADO")._meta.db_table
    fila = repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "NOMBRE": "Paciente Inventado"})
    antes = respaldo.huella(ALIAS)["tablas"][tabla]
    repo.escribir_fila("CAMAS_ESTADO", fila, {"ID_CAMA": "1", "NOMBRE": "Otra Persona Inventada"})
    despues = respaldo.huella(ALIAS)["tablas"][tabla]
    assert antes["sha256"] == despues["sha256"] and antes["contenido"] != despues["contenido"]


@con_bases
def test_una_correccion_durante_el_volcado_no_lo_hace_fallar(dos_bases, monkeypatch, tmp_path, capsys):
    """El volcado puede traer la fila de antes o la de después: no se sabe, así que esa tabla queda sin contenido que
    comparar (y lo dice), pero hay respaldo y al primer intento."""
    tabla = modelo("CAMAS_ESTADO")._meta.db_table
    fila = repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "NOMBRE": "Paciente Inventado"})
    real = respaldo._volcar_mysql

    def volcar(destino, base):
        real(destino, base)
        if base.alias == ALIAS:
            repo.escribir_fila("CAMAS_ESTADO", fila, {"ID_CAMA": "1", "NOMBRE": "Corregida"})
    monkeypatch.setattr(respaldo, "_volcar_mysql", volcar)
    call_command("kaptus_respaldo")
    assert len(dos_bases.volcado_prog.llamadas) == 2
    guardada = dos_bases.nube / "rce/diarios/rce-2026-12-09.huella.json"
    tablas = json.loads(guardada.read_text())["tablas"]
    assert [t for t, d in tablas.items() if d.get("contenido") == respaldo.CONTENIDO_EN_MOVIMIENTO] == [tabla]
    capsys.readouterr()
    call_command("kaptus_huella", "--base", "rce", "--comparar", str(guardada))
    salida = capsys.readouterr().out
    assert "HUELLA IGUAL" in salida and tabla in salida


@con_bases
def test_comparar_informa_las_aparte_y_falla_si_cambia_el_contenido(tmp_path, capsys):
    fila = repo.insertar("CAMAS_ESTADO", {"ID_CAMA": "1", "NOMBRE": "Paciente Inventado"})
    guardada = tmp_path / "h.json"
    guardada.write_text(respaldo.huella_json(respaldo.huella(ALIAS)))
    RegistroAcceso.objects.using(ALIAS).create(en=timezone.now(), quien="inventado", accion="X")
    call_command("kaptus_huella", "--base", "rce", "--comparar", str(guardada))
    salida = capsys.readouterr().out
    assert "HUELLA IGUAL" in salida and "rce_x_registro_acceso: 0 al respaldar, 1 ahora" in salida
    repo.escribir_fila("CAMAS_ESTADO", fila, {"ID_CAMA": "1", "NOMBRE": "Otra"})
    with pytest.raises(CommandError) as e:
        call_command("kaptus_huella", "--base", "rce", "--comparar", str(guardada))
    assert modelo("CAMAS_ESTADO")._meta.db_table in str(e.value) and "contenido" in str(e.value)
    assert "HUELLA IGUAL" not in capsys.readouterr().out
    guardada.write_text("no es json")
    with pytest.raises(CommandError):
        call_command("kaptus_huella", "--base", "rce", "--comparar", str(guardada))


def test_huella_de_una_base_que_no_esta_configurada(programas_falsos):  # noqa: F811
    with pytest.raises(CommandError):
        call_command("kaptus_huella", "--base", "rce")


# --------------------------------------------------------------------------------------------- restauración

def _llenar(exportacion):  # noqa: F811
    carga.trasladar(exportacion, ALIAS)
    RegistroAcceso.objects.using(ALIAS).create(en=timezone.now(), quien="inventado", accion="X", episodios=["ñ-1"])
    Persona.objects.create(correo="inventada@ensayo.cl", nombre="Persona Ñandú 🙂", turno="T1", rol="TENS", estado="ACTIVA")
    config.poner_prop("PRUEBA", "comilla ' y salto\nde línea")


def _filas(ejecutar, tablas) -> dict:
    """Todas las filas de todas las tablas, para comparar celda por celda."""
    return {t: sorted(map(repr, ejecutar(f"SELECT * FROM {t}"))) for t in sorted(tablas)}


def _consultar(alias):
    def ejecutar(sql):
        with connections[alias].cursor() as cursor:
            cursor.execute(sql)
            return cursor.fetchall()
    return ejecutar


@solo_sqlite
@con_bases
def test_restaurar_las_dos_en_sqlite(dos_bases, exportacion, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(respaldo, "_motor", lambda alias: "sqlite")
    _llenar(exportacion)
    antes = {a: _filas(_consultar(a), respaldo._tablas_en_la_base(a)) for a in ("default", ALIAS)}
    assert sum(map(len, antes[ALIAS].values())) > 50
    call_command("kaptus_respaldo", "--solo-local")
    for alias, nombre in (("default", "2026"), (ALIAS, "rce-2026")):
        (cifrado,) = dos_bases.predeploy.glob(f"{nombre}*.sql.gz.age")
        # Base nueva y vacía, leída con los mismos tipos que Django.
        restaurada = sqlite3.connect(tmp_path / f"{alias}.sqlite3", detect_types=sqlite3.PARSE_DECLTYPES)
        restaurada.executescript(_abrir(cifrado).decode())
        despues = _filas(lambda sql: restaurada.execute(sql).fetchall(), antes[alias])
        restaurada.close()
        assert despues == antes[alias]


@solo_mariadb
@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_restaurar_las_dos_en_mariadb(dos_bases, exportacion, settings, tmp_path, monkeypatch):  # noqa: F811
    """Respaldar con mariadb-dump, vaciar las tablas, restaurar con mariadb y comparar celda por celda. Sin los
    programas (KAPTUS_PRUEBAS_VOLCADO y KAPTUS_PRUEBAS_CLIENTE) falla: no se salta en silencio."""
    ajustes = settings.DATABASES["default"]
    opciones = tmp_path / "real.cnf"
    opciones.write_text(f"[client]\nuser={ajustes['USER']}\npassword={ajustes['PASSWORD']}\n"
                        f"host={ajustes['HOST']}\nport={ajustes['PORT'] or 3306}\n")
    opciones.chmod(0o600)
    settings.KAPTUS_RESPALDO_MYCNF = str(opciones)
    settings.KAPTUS_RESPALDO_VOLCADO = os.environ.get("KAPTUS_PRUEBAS_VOLCADO") or "mariadb-dump"
    cliente = os.environ.get("KAPTUS_PRUEBAS_CLIENTE") or "mariadb"
    # Como en el hosting: un ~/.my.cnf de otro usuario. Con `--defaults-extra-file` ese pisa al archivo indicado.
    casa = tmp_path / "casa"
    casa.mkdir()
    (casa / ".my.cnf").write_text("[client]\nuser=otro_usuario\npassword=equivocada\n")
    (casa / ".my.cnf").chmod(0o600)
    monkeypatch.setenv("HOME", str(casa))
    def ultimo_usuario(opcion):
        r = subprocess.run([cliente, f"--{opcion}={opciones}", "--print-defaults"], capture_output=True, timeout=60)
        return re.findall(r"--user=(\S+)", r.stdout.decode())[-1]
    assert ultimo_usuario("defaults-extra-file") == "otro_usuario"   # la trampa está puesta de verdad
    assert ultimo_usuario("defaults-file") == ajustes["USER"]

    _llenar(exportacion)
    tablas = {a: respaldo._tablas_en_la_base(a) for a in ("default", ALIAS)}
    antes = {a: _filas(_consultar(a), tablas[a]) for a in tablas}
    huellas = {a: respaldo.huella(a) for a in tablas}
    esquema = {a: {t: _consultar(a)(f"SHOW CREATE TABLE {t}") for t in tablas[a]} for a in tablas}
    assert sum(map(len, antes[ALIAS].values())) > 50
    call_command("kaptus_respaldo", "--solo-local")

    for alias, nombre in (("default", "2026"), (ALIAS, "rce-2026")):
        with connections[alias].cursor() as cursor:
            cursor.execute("SET FOREIGN_KEY_CHECKS=0")
            for t in tablas[alias]:
                cursor.execute(f"DELETE FROM {t}")
            cursor.execute("SET FOREIGN_KEY_CHECKS=1")
        assert not any(_filas(_consultar(alias), tablas[alias]).values())  # vacía de verdad
        connections[alias].close()
        (cifrado,) = dos_bases.predeploy.glob(f"{nombre}*.sql.gz.age")
        r = subprocess.run([cliente, f"--defaults-file={opciones}", str(connections[alias].settings_dict["NAME"])],
                           input=_abrir(cifrado), capture_output=True, timeout=120)
        assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-400:]
        assert _filas(_consultar(alias), tablas[alias]) == antes[alias]
        assert respaldo.huella(alias) == huellas[alias]
        # También vuelve el esquema (colación binaria, índices). AUTO_INCREMENT puede variar: no es un dato.
        sin_contador = lambda x: re.sub(r" AUTO_INCREMENT=\d+", "", str(x))  # noqa: E731
        for t in tablas[alias]:
            assert sin_contador(_consultar(alias)(f"SHOW CREATE TABLE {t}")) == sin_contador(esquema[alias][t])
    # Con la misma llave, el nombre cifrado se abre después de restaurar.
    nombres = [f["NOMBRE"] for f in repo.leer("ARCHIVO_PACIENTES")]
    assert any(nombres)
    # Con otra, no: el respaldo sin las llaves del .env no devuelve los nombres.
    crudo = [n for (n,) in _consultar(ALIAS)(f"SELECT NOMBRE FROM {modelo('ARCHIVO_PACIENTES')._meta.db_table}") if n]
    settings.RCE_LLAVE_IDENTIDAD = "otra-llave"
    with pytest.raises(identidad.ErrorDeIdentidad):
        identidad.descifrar(crudo[0])
