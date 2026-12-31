"""Tarea 7: respaldo diario cifrado fuera del servidor (30 diarios, 12 mensuales).

Nada de esto necesita `mariadb-dump`, `age` ni `rclone` reales: la fixture `programas_falsos` escribe scripts de
shell en tmp_path que anotan sus argumentos (y su entorno) y apunta los ajustes KAPTUS_RESPALDO_* a ellos. El
«remoto» falso es la carpeta tmp_path/nube."""
import gzip
import json
import os
import stat
import textwrap
from datetime import date, timedelta
from pathlib import Path

import pytest
from django.conf import settings as ajustes
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from tens import reloj
from tens.formato import iso
from tens.models import Registro
from tens.pruebas.fabrica import f
from tens.servicio import config, respaldo
from tens.servicio.respaldo import que_borrar

# El volcado de SQLite (alternativa B) solo se prueba sobre SQLite; en MariaDB lo cubren los programas falsos.
solo_sqlite = pytest.mark.skipif(connection.vendor != "sqlite", reason="volcado de SQLite: solo con base SQLite")

CLAVE = "clave-secreta-de-prueba-9f3"
TABLAS = ("tens_registro", "tens_paciente", "tens_censoensayo", "tens_persona", "tens_sesion", "tens_ajuste",
          "tens_auditoria", "tens_candado", "tens_intento", "tens_pertenencia", "tens_estadia")
VOLCADO_BUENO = (b"-- MariaDB dump 10.19\n--\n"
                 + b"".join(f"CREATE TABLE `{t}` (\n  `id` int\n);\n".encode() for t in TABLAS)
                 + b"INSERT INTO `tens_ajuste` VALUES ('a');\n-- Dump completed on 2026-12-09  3:45:01\n")
LLAVE = "age1ensayo0000000000000000000000000000000000000000000000000"


def dias(desde: date, n: int):
    return [desde + timedelta(days=i) for i in range(n)]


def meses(desde: str, n: int):
    anio, mes = (int(x) for x in desde.split("-"))
    salida = []
    for _ in range(n):
        salida.append(f"{anio:04d}-{mes:02d}")
        mes += 1
        if mes == 13:
            anio, mes = anio + 1, 1
    return salida


# --------------------------------------------------------------------------------------------- que_borrar (pura)

def test_conserva_30_diarios_y_12_mensuales():
    nombres = [f"diarios/{d:%Y-%m-%d}.sql.gz.age" for d in dias(date(2026, 1, 1), 400)] + \
              [f"mensuales/{m}.sql.gz.age" for m in meses("2025-01", 24)]
    borrar = que_borrar(nombres, date(2027, 2, 4))
    assert len([n for n in nombres if n not in borrar and n.startswith("diarios/")]) == 30
    assert len([n for n in nombres if n not in borrar and n.startswith("mensuales/")]) == 12
    # Se quedan los más nuevos.
    assert "diarios/2027-02-04.sql.gz.age" not in borrar and "diarios/2027-01-06.sql.gz.age" not in borrar
    assert "diarios/2027-01-05.sql.gz.age" in borrar
    assert "mensuales/2026-01.sql.gz.age" not in borrar and "mensuales/2025-12.sql.gz.age" in borrar


def test_no_borra_nombres_ajenos():
    assert "diarios/otra-cosa.txt" not in que_borrar(["diarios/otra-cosa.txt"], date(2027, 1, 1))
    ajenos = ["diarios/2026-13-01.sql.gz.age", "mensuales/2026-1.sql.gz.age", "LEEME.txt",
              "otra/2020-01-01.sql.gz.age", "diarios/2020-01-01.sql.gz", "diarios/sub/2020-01-01.sql.gz.age"]
    viejos = [f"diarios/{d:%Y-%m-%d}.sql.gz.age" for d in dias(date(2020, 1, 1), 40)]
    assert set(que_borrar(ajenos + viejos, date(2027, 1, 1))) <= set(viejos)


def test_nunca_borra_el_de_hoy_ni_si_hay_pocos():
    hoy = date(2026, 12, 9)
    assert que_borrar([f"diarios/{d:%Y-%m-%d}.sql.gz.age" for d in dias(date(2026, 11, 10), 30)], hoy) == []
    # Aunque hubiera nombres «del futuro», el de hoy se queda.
    futuros = [f"diarios/{d:%Y-%m-%d}.sql.gz.age" for d in dias(date(2027, 1, 1), 40)]
    assert "diarios/2026-12-09.sql.gz.age" not in que_borrar(futuros + ["diarios/2026-12-09.sql.gz.age"], hoy)


def test_la_huella_se_borra_con_su_respaldo():
    nombres = []
    for d in dias(date(2026, 1, 1), 31):
        nombres += [f"diarios/{d:%Y-%m-%d}.sql.gz.age", f"diarios/{d:%Y-%m-%d}.huella.json"]
    borrar = que_borrar(nombres, date(2026, 1, 31))
    assert sorted(borrar) == ["diarios/2026-01-01.huella.json", "diarios/2026-01-01.sql.gz.age"]


# --------------------------------------------------------------------------------------------- programas falsos

class _Programa:
    def __init__(self, nombre, carpeta):
        self.nombre = nombre
        self.registro = carpeta / f"{nombre}.llamadas"

    @property
    def llamadas(self):
        if not self.registro.exists():
            return []
        bloques = self.registro.read_text().split("\x1e\n")
        return [b.split("\x1f")[:-1] for b in bloques if b]


class ProgramasFalsos:
    def __init__(self, tmp_path):
        self.raiz = tmp_path
        self.bin = tmp_path / "bin"
        self.nube = tmp_path / "nube" / "respaldos"
        self.tmp = tmp_path / "data" / "tmp"
        self.predeploy = tmp_path / "data" / "predeploy"
        self.llave = tmp_path / "kaptus-respaldo" / "llave-publica.txt"
        self.mycnf = tmp_path / "my.cnf"
        for d in (self.bin, self.nube, self.llave.parent):
            d.mkdir(parents=True)
        self.llave.write_text(f"# llave pública de ensayo\n{LLAVE}\n")
        self.fijada = tmp_path / "repo" / "kaptus-respaldo.age.pub"
        self.fijada.parent.mkdir()
        self.fijada.write_text(f"# fijada en el repo (otro comentario)\n\n{LLAVE}\n")
        self.mycnf.write_text(f"[client]\nuser=kaptus\npassword={CLAVE}\n")
        self.mycnf.chmod(0o600)
        self.volcado_prog = _Programa("volcado", self.bin)
        self.age = _Programa("age", self.bin)
        self.rclone = _Programa("rclone", self.bin)
        self.volcado(salida=VOLCADO_BUENO)
        self._escribir()

    def volcado(self, salida=VOLCADO_BUENO, codigo=0, base="default"):
        """Lo que entrega el volcado falso de cada base («rce» = la clínica, por el nombre que recibe al final)."""
        (self.bin / f"volcado.salida.{base}").write_bytes(salida)
        (self.bin / f"volcado.codigo.{base}").write_text(str(codigo))

    def falla(self, programa, subcomando="*"):
        """Hace fallar `age` o un subcomando de `rclone` (copyto, lsf, deletefile; «*» = todos)."""
        (self.bin / f"falla.{programa}.{subcomando}").write_text("1")

    def _escribir(self):
        anotar = textwrap.dedent(f"""\
            anotar() {{
              for a in "$@"; do printf '%s\\037' "$a" >> "{self.bin}/$NOMBRE.llamadas"; done
              printf '\\036\\n' >> "{self.bin}/$NOMBRE.llamadas"
              env >> "{self.bin}/$NOMBRE.entorno"
            }}
            """)
        scripts = {
            "volcado": f"""\
                NOMBRE=volcado; anotar "$@"
                for a in "$@"; do ultimo="$a"; done
                case "$ultimo" in *rce*) base=rce;; *) base=default;; esac
                [ -e "{self.bin}/volcado.error" ] && cat "{self.bin}/volcado.error" >&2
                cat "{self.bin}/volcado.salida.$base"
                exit $(cat "{self.bin}/volcado.codigo.$base")
                """,
            "age": f"""\
                NOMBRE=age; anotar "$@"
                [ -e "{self.bin}/falla.age.*" ] && {{ echo "age: error de prueba" >&2; exit 1; }}
                destinatario=""; salida=""; entrada=""
                while [ $# -gt 0 ]; do
                  case "$1" in
                    -R) destinatario="$2"; shift 2;;
                    -o) salida="$2"; shift 2;;
                    *) entrada="$1"; shift;;
                  esac
                done
                ls -l "$entrada" | cut -c1-10 >> "{self.bin}/age.permisos"
                [ -e "{self.bin}/falla.age.cabecera" ] && {{ cat "$entrada" > "$salida"; exit 0; }}
                {{ printf 'age-encryption.org/v1\\n'; cat "$entrada"; }} > "$salida"
                """,
            "rclone": f"""\
                NOMBRE=rclone; anotar "$@"
                [ "$1" = "--config" ] && shift 2
                sub="$1"; shift
                [ -e "{self.bin}/falla.rclone.*" ] && {{ echo "rclone: error de prueba" >&2; exit 1; }}
                [ -e "{self.bin}/falla.rclone.$sub" ] && {{ echo "rclone: error de prueba en $sub" >&2; exit 1; }}
                ruta() {{ echo "{self.nube.parent}/${{1#falso:}}"; }}
                case "$sub" in
                  copyto) d=$(ruta "$2"); mkdir -p "$(dirname "$d")"; cp "$1" "$d";;
                  lsf)
                    if [ "$1" = "--format" ]; then wc -c < "$(ruta "$3")" | tr -d ' '
                    else d=$(ruta "$3"); (cd "$d" && find . -type f | sed 's|^\\./||' | sort); fi;;
                  deletefile) rm "$(ruta "$1")";;
                  *) echo "subcomando desconocido $sub" >&2; exit 2;;
                esac
                """,
        }
        for nombre, cuerpo in scripts.items():
            ruta = self.bin / nombre
            ruta.write_text("#!/bin/sh\n" + anotar + textwrap.dedent(cuerpo))
            ruta.chmod(0o755)

    def entorno(self, programa):
        ruta = self.bin / f"{programa}.entorno"
        return ruta.read_text() if ruta.exists() else ""

    def en_la_nube(self):
        return sorted(str(p.relative_to(self.nube)) for p in self.nube.rglob("*") if p.is_file())

    def poner_en_la_nube(self, nombre, contenido=b"x"):
        p = self.nube / nombre
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(contenido)


def sin_base_clinica(monkeypatch):
    """DATABASES sin el alias `rce`. Otro diccionario, no el mismo cambiado: ese lo comparte `connections` y
    pytest-django no podría soltar el bloqueo de la base `rce` al terminar la prueba."""
    monkeypatch.setattr(ajustes, "DATABASES", {"default": ajustes.DATABASES["default"]})


@pytest.fixture
def programas_falsos(db, tmp_path, settings, monkeypatch):
    p = ProgramasFalsos(tmp_path)
    # Instalación sin base clínica: todo lo de este archivo vale igual que antes de que existiera el alias `rce`.
    # Con las dos bases: test_respaldo_clinica.py.
    sin_base_clinica(monkeypatch)
    settings.KAPTUS_RESPALDO_VOLCADO = str(p.bin / "volcado")
    settings.KAPTUS_RESPALDO_AGE = str(p.bin / "age")
    settings.KAPTUS_RESPALDO_RCLONE = str(p.bin / "rclone")
    settings.KAPTUS_RESPALDO_DESTINATARIO = str(p.llave)
    settings.KAPTUS_RESPALDO_DESTINATARIO_FIJADO = str(p.fijada)
    settings.KAPTUS_RESPALDO_RCLONE_CONF = ""
    settings.KAPTUS_RESPALDO_REMOTO = "falso:respaldos"
    settings.KAPTUS_RESPALDO_MYCNF = str(p.mycnf)
    settings.KAPTUS_RESPALDO_MYCNF_RCE = ""
    settings.KAPTUS_RESPALDO_TMP = str(p.tmp)
    settings.KAPTUS_RESPALDO_PREDEPLOY = str(p.predeploy)
    # Las pruebas corren en SQLite: el camino de MariaDB se fuerza. La contraseña también está en DATABASE_URL
    # (como en el .env del servidor) para comprobar que no pasa al entorno de los programas.
    monkeypatch.setattr(respaldo, "_motor", lambda alias: "mysql")
    monkeypatch.setenv("DATABASE_URL", f"mysql://kaptus:{CLAVE}@localhost/kaptus_kaptus")
    monkeypatch.setenv("MYSQL_PWD", CLAVE)
    reloj.fijar(iso(f(9, 3, 45)))
    yield p
    reloj.fijar(None)


def _sin_temporales(p):
    return not p.tmp.exists() or [x.name for x in p.tmp.iterdir()] in ([], [respaldo.CANDADO])


# --------------------------------------------------------------------------------------------- camino feliz

def test_respaldo_sube_cifrado_con_huella_y_marca_respaldo_en(programas_falsos, capsys):
    p = programas_falsos
    antes = respaldo.huella()  # RESPALDO_EN se escribe después: la huella es la de la base volcada
    call_command("kaptus_respaldo")
    assert p.en_la_nube() == ["diarios/2026-12-09.huella.json", "diarios/2026-12-09.sql.gz.age",
                              "mensuales/2026-12.huella.json", "mensuales/2026-12.sql.gz.age"]
    cifrado = (p.nube / "diarios/2026-12-09.sql.gz.age").read_bytes()
    assert cifrado.startswith(b"age-encryption.org/v1\n")
    assert gzip.decompress(cifrado[len(b"age-encryption.org/v1\n"):]) == VOLCADO_BUENO
    huella = json.loads((p.nube / "diarios/2026-12-09.huella.json").read_text())
    assert huella == antes and huella != respaldo.huella()
    assert config.prop("RESPALDO_EN").startswith("2026-12-09T06:45:0")  # el reloj fijado sigue corriendo
    # age recibe la llave pública con -R y nunca una llave privada.
    llamada_age = p.age.llamadas[0]
    assert llamada_age[:2] == ["-R", str(p.llave)] and "-i" not in llamada_age
    assert _sin_temporales(p)
    assert capsys.readouterr().out.strip().count("\n") == 0


def test_volcado_usa_defaults_extra_file_y_el_nombre_de_la_base(programas_falsos, settings):
    call_command("kaptus_respaldo")
    (args,) = programas_falsos.volcado_prog.llamadas
    assert args[0] == f"--defaults-file={programas_falsos.mycnf}"
    assert {"--single-transaction", "--routines", "--default-character-set=utf8mb4"} <= set(args)
    assert args[-1] == str(settings.DATABASES["default"]["NAME"])


def test_contraseña_no_aparece_en_argumentos(programas_falsos):
    p = programas_falsos
    call_command("kaptus_respaldo")
    llamadas = p.volcado_prog.llamadas + p.age.llamadas + p.rclone.llamadas
    assert llamadas
    for args in llamadas:
        for a in args:
            assert CLAVE not in a
            assert not a.startswith("-p") and not a.startswith("--password")
    # Ni en el entorno de los programas (DATABASE_URL y MYSQL_PWD la traían).
    for programa in ("volcado", "age", "rclone"):
        entorno = p.entorno(programa)
        assert entorno and CLAVE not in entorno
        assert "DATABASE_URL=" not in entorno and "MYSQL_PWD=" not in entorno


def test_el_temporal_tiene_permisos_600(programas_falsos):
    call_command("kaptus_respaldo")
    permisos = (programas_falsos.bin / "age.permisos").read_text().split()
    assert permisos and all(x == "-rw-------" for x in permisos)


def test_el_primero_del_mes_tambien_va_a_mensuales(programas_falsos):
    p = programas_falsos
    p.poner_en_la_nube("mensuales/2026-12.sql.gz.age", b"del dia 9 de otro ensayo")
    reloj.fijar(iso(f(1, 3, 45, mes=1, anio=2027)))
    call_command("kaptus_respaldo")
    assert "diarios/2027-01-01.sql.gz.age" in p.en_la_nube()
    assert "mensuales/2027-01.sql.gz.age" in p.en_la_nube()
    assert "mensuales/2027-01.huella.json" in p.en_la_nube()


def test_el_mensual_del_mes_no_se_pisa_despues_del_primero(programas_falsos):
    p = programas_falsos
    p.poner_en_la_nube("mensuales/2026-12.sql.gz.age", b"el del primero")
    call_command("kaptus_respaldo")
    assert (p.nube / "mensuales/2026-12.sql.gz.age").read_bytes() == b"el del primero"
    assert not any(a[0] == "copyto" and a[2].startswith("falso:respaldos/mensuales/") for a in p.rclone.llamadas)


def test_rota_solo_lo_que_dice_que_borrar(programas_falsos):
    p = programas_falsos
    viejos = [f"diarios/{d:%Y-%m-%d}.sql.gz.age" for d in dias(date(2026, 11, 1), 38)]  # 1-nov … 8-dic
    for n in viejos:
        p.poner_en_la_nube(n)
    p.poner_en_la_nube("diarios/no-tocar.txt")
    call_command("kaptus_respaldo")
    quedan = [n for n in p.en_la_nube() if n.startswith("diarios/") and n.endswith(".sql.gz.age")]
    assert len(quedan) == 30 and quedan[-1] == "diarios/2026-12-09.sql.gz.age"
    assert quedan[0] == "diarios/2026-11-10.sql.gz.age"
    assert "diarios/no-tocar.txt" in p.en_la_nube()
    borrados = [a[1] for a in p.rclone.llamadas if a[0] == "deletefile"]
    assert sorted(borrados) == [f"falso:respaldos/diarios/2026-11-{d:02d}.sql.gz.age" for d in range(1, 10)]


def test_huella_del_comando_es_json_por_stdout(programas_falsos, capsys):
    call_command("kaptus_huella")
    assert json.loads(capsys.readouterr().out) == respaldo.huella()


# --------------------------------------------------------------------------------------------- fallas en voz alta

def _falla_sin_subir_ni_rotar(p, texto=None):
    with pytest.raises(CommandError) as e:
        call_command("kaptus_respaldo")
    assert p.rclone.llamadas == []
    assert p.en_la_nube() == []
    assert config.prop("RESPALDO_EN") is None
    assert _sin_temporales(p)
    if texto:
        assert texto in str(e.value)
    assert CLAVE not in str(e.value)
    return e.value


def test_volcado_vacio_falla_sin_subir_ni_rotar(programas_falsos, tmp_path):
    programas_falsos.volcado(salida=b"")
    _falla_sin_subir_ni_rotar(programas_falsos, "vacío")


def test_volcado_sin_marca_de_fin_falla(programas_falsos):
    programas_falsos.volcado(salida=VOLCADO_BUENO.replace(b"-- Dump completed on 2026-12-09  3:45:01\n", b""))
    _falla_sin_subir_ni_rotar(programas_falsos, "Dump completed")


def test_volcado_cortado_a_la_mitad_falla(programas_falsos):
    programas_falsos.volcado(salida=VOLCADO_BUENO + b"INSERT INTO `tens_registro` VALUES ('r-1',")
    _falla_sin_subir_ni_rotar(programas_falsos, "Dump completed")


def test_volcado_con_codigo_de_error_falla(programas_falsos):
    programas_falsos.volcado(codigo=2)
    _falla_sin_subir_ni_rotar(programas_falsos)


def test_age_falla_no_sube(programas_falsos):
    programas_falsos.falla("age")
    _falla_sin_subir_ni_rotar(programas_falsos, "age")


def test_age_que_no_cifra_no_sube(programas_falsos):
    programas_falsos.falla("age", "cabecera")
    _falla_sin_subir_ni_rotar(programas_falsos, "age")


def test_gzip_falla_no_sube(programas_falsos, monkeypatch):
    def romper(*a, **k):
        raise OSError("disco lleno (prueba)")

    monkeypatch.setattr(gzip.GzipFile, "write", romper)
    _falla_sin_subir_ni_rotar(programas_falsos, "gzip")


def test_llave_privada_en_el_servidor_falla(programas_falsos):
    programas_falsos.llave.write_text("AGE-SECRET-KEY-1ENSAYO0000000000000000000000000000000000000000000000000000\n")
    _falla_sin_subir_ni_rotar(programas_falsos, "privada")


def test_destinatario_que_falta_o_no_es_llave_falla(programas_falsos):
    programas_falsos.llave.write_text("no es una llave\n")
    _falla_sin_subir_ni_rotar(programas_falsos)
    programas_falsos.llave.unlink()
    _falla_sin_subir_ni_rotar(programas_falsos)


def test_mycnf_legible_por_otros_falla(programas_falsos):
    programas_falsos.mycnf.chmod(0o644)
    _falla_sin_subir_ni_rotar(programas_falsos, "600")
    programas_falsos.mycnf.unlink()
    _falla_sin_subir_ni_rotar(programas_falsos)


def test_sin_remoto_falla(programas_falsos, settings):
    settings.KAPTUS_RESPALDO_REMOTO = ""
    _falla_sin_subir_ni_rotar(programas_falsos, "KAPTUS_RESPALDO_REMOTO")


def test_base_que_cambia_durante_el_volcado_reintenta_y_falla(programas_falsos, monkeypatch):
    contador = iter(range(1000))
    monkeypatch.setattr(respaldo, "huella", lambda *a: {"tablas": {"x": {"filas": next(contador)}}})
    _falla_sin_subir_ni_rotar(programas_falsos, "cambió")
    assert len(programas_falsos.volcado_prog.llamadas) == respaldo.INTENTOS_VOLCADO


def test_copyto_falla_no_rota_ni_marca(programas_falsos):
    p = programas_falsos
    for d in dias(date(2026, 10, 1), 40):
        p.poner_en_la_nube(f"diarios/{d:%Y-%m-%d}.sql.gz.age")
    p.falla("rclone", "copyto")
    with pytest.raises(CommandError):
        call_command("kaptus_respaldo")
    assert not any(a[0] in ("deletefile", "lsf") for a in p.rclone.llamadas)
    assert config.prop("RESPALDO_EN") is None and _sin_temporales(p)


def test_lsf_falla_deja_el_subido_y_sale_con_error(programas_falsos):
    p = programas_falsos
    for d in dias(date(2026, 10, 1), 40):
        p.poner_en_la_nube(f"diarios/{d:%Y-%m-%d}.sql.gz.age")
    p.falla("rclone", "lsf")
    with pytest.raises(CommandError):
        call_command("kaptus_respaldo")
    assert "diarios/2026-12-09.sql.gz.age" in p.en_la_nube()
    assert not any(a[0] == "deletefile" for a in p.rclone.llamadas)
    assert config.prop("RESPALDO_EN") is None and _sin_temporales(p)


def test_subida_que_no_calza_en_tamaño_no_rota(programas_falsos, monkeypatch):
    p = programas_falsos
    for d in dias(date(2026, 10, 1), 40):
        p.poner_en_la_nube(f"diarios/{d:%Y-%m-%d}.sql.gz.age")
    original = respaldo._tamano_remoto
    monkeypatch.setattr(respaldo, "_tamano_remoto", lambda *a: original(*a) - 1)
    with pytest.raises(CommandError) as e:
        call_command("kaptus_respaldo")
    assert "tamaño" in str(e.value)
    assert not any(a[0] == "deletefile" for a in p.rclone.llamadas)
    assert config.prop("RESPALDO_EN") is None


def test_falla_de_borrado_sale_con_error_sin_marcar(programas_falsos):
    p = programas_falsos
    for d in dias(date(2026, 10, 1), 40):
        p.poner_en_la_nube(f"diarios/{d:%Y-%m-%d}.sql.gz.age")
    p.falla("rclone", "deletefile")
    with pytest.raises(CommandError):
        call_command("kaptus_respaldo")
    assert "diarios/2026-12-09.sql.gz.age" in p.en_la_nube()
    assert config.prop("RESPALDO_EN") is None


# --------------------------------------------------------------------------------------------- --solo-local

def test_solo_local_cifra_a_predeploy_sin_subir_ni_rotar(programas_falsos):
    p = programas_falsos
    for d in dias(date(2026, 10, 1), 40):
        p.poner_en_la_nube(f"diarios/{d:%Y-%m-%d}.sql.gz.age")
    antes = p.en_la_nube()
    call_command("kaptus_respaldo", "--solo-local")
    assert p.rclone.llamadas == [] and p.en_la_nube() == antes
    archivos = sorted(x.name for x in p.predeploy.iterdir())
    assert archivos == ["2026-12-09_034500.huella.json", "2026-12-09_034500.sql.gz.age"]
    cifrado = p.predeploy / "2026-12-09_034500.sql.gz.age"
    assert cifrado.read_bytes().startswith(b"age-encryption.org/v1\n")
    assert stat.S_IMODE(cifrado.stat().st_mode) == 0o600
    assert config.prop("RESPALDO_EN") is None
    assert _sin_temporales(p)


def test_solo_local_falla_si_age_falla(programas_falsos):
    p = programas_falsos
    p.falla("age")
    with pytest.raises(CommandError):
        call_command("kaptus_respaldo", "--solo-local")
    assert not p.predeploy.exists() or list(p.predeploy.iterdir()) == []
    assert _sin_temporales(p)


def test_solo_local_no_necesita_remoto(programas_falsos, settings):
    settings.KAPTUS_RESPALDO_REMOTO = ""
    call_command("kaptus_respaldo", "--solo-local")
    assert len(list(programas_falsos.predeploy.glob("*.sql.gz.age"))) == 1


# --------------------------------------------------------------------------------------------- SQLite y huella

@solo_sqlite
def test_sqlite_vuelca_sql_completo(db, tmp_path):
    destino = tmp_path / "volcado.sql"
    destino.touch(mode=0o600)
    config.poner_prop("RESPALDO_PRUEBA", "1")
    respaldo._volcar_sqlite(destino)
    texto = destino.read_text()
    assert "CREATE TABLE" in texto and "prop:RESPALDO_PRUEBA" in texto
    assert texto.rstrip().endswith("COMMIT;")


@solo_sqlite
def test_sqlite_de_punta_a_punta_sin_mariadb_dump(programas_falsos, monkeypatch):
    p = programas_falsos
    monkeypatch.setattr(respaldo, "_motor", lambda alias: "sqlite")
    call_command("kaptus_respaldo")
    assert p.volcado_prog.llamadas == []
    cifrado = (p.nube / "diarios/2026-12-09.sql.gz.age").read_bytes()
    texto = gzip.decompress(cifrado[len(b"age-encryption.org/v1\n"):]).decode()
    assert "CREATE TABLE" in texto and texto.rstrip().endswith("COMMIT;")


def test_huella_no_contiene_textos_de_registros(sesion_tens1, censo_de_seis):
    Registro.objects.create(id="r-huella-1", pid="pid-01", cama=1, tipo="PERDIDA", hora_control=f(9, 2),
                            obs="texto clínico que no debe salir", autor="tens1@ensayo.cl",
                            recibido_en=f(9, 2), cursor_en=f(9, 2))
    h = respaldo.huella()
    texto = json.dumps(h, ensure_ascii=False)
    for prohibido in ("pid-0", "tens1@", "TENS Uno", "texto clínico", "r-huella-1", "ensayo.cl"):
        assert prohibido not in texto.replace("filas", "").replace("sha256", "")
    tablas = h["tablas"]
    assert tablas["tens_registro"]["filas"] == 1 and len(tablas["tens_registro"]["sha256"]) == 64
    # pid puede ser un dato personal: Paciente va solo con su conteo.
    assert tablas["tens_paciente"] == {"filas": 6}
    assert tablas["tens_persona"]["filas"] == 2
    assert "tens_intento" not in tablas  # efímera: cambia con cada petición


def test_huella_cambia_si_cambia_un_pk_y_no_si_cambia_un_valor(db):
    config.poner_prop("A", "1")
    h1 = respaldo.huella()
    config.poner_prop("A", "2")
    assert respaldo.huella() == h1
    config.poner_prop("B", "1")
    assert respaldo.huella() != h1


def test_crontab_trae_el_respaldo_con_stderr_al_correo():
    ruta = Path(__file__).resolve().parents[2] / "despliegue" / "crontab.txt"
    lineas = [l for l in ruta.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")]
    (linea,) = [l for l in lineas if "kaptus_respaldo" in l]
    assert linea == ("45 3 * * * cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py "
                     "kaptus_respaldo >> ~/kaptus-data/cron.log")


def test_ajustes_por_defecto():
    from kaptus import settings as s

    assert s.KAPTUS_RESPALDO_VOLCADO == "mariadb-dump"
    assert s.KAPTUS_RESPALDO_AGE == "age" and s.KAPTUS_RESPALDO_RCLONE == "rclone"
    assert s.KAPTUS_RESPALDO_MYCNF == "~/.my.cnf" and s.KAPTUS_RESPALDO_MYCNF_RCE == ""
    assert s.KAPTUS_RESPALDO_TMP == "~/kaptus-data/tmp" and s.KAPTUS_RESPALDO_PREDEPLOY == "~/kaptus-data/predeploy"
    assert s.KAPTUS_RESPALDO_DESTINATARIO == "~/kaptus-respaldo/llave-publica.txt"
    assert s.KAPTUS_RESPALDO_DESTINATARIO_FIJADO == str(s.BASE_DIR / "despliegue" / "kaptus-respaldo.age.pub")
    assert s.KAPTUS_RESPALDO_RCLONE_CONF == ""


# --------------------------------------------------------------------------------------------- ronda 1 de arreglos

def test_llave_fijada_ausente_no_respalda(programas_falsos):
    programas_falsos.fijada.unlink()
    _falla_sin_subir_ni_rotar(programas_falsos, "fijada")
    with pytest.raises(CommandError):
        call_command("kaptus_respaldo", "--solo-local")
    assert not programas_falsos.predeploy.exists() or list(programas_falsos.predeploy.iterdir()) == []
    assert programas_falsos.volcado_prog.llamadas == []


def test_llave_del_servidor_distinta_de_la_fijada_no_respalda(programas_falsos):
    programas_falsos.llave.write_text("age1otrallave000000000000000000000000000000000000000000000000\n")
    _falla_sin_subir_ni_rotar(programas_falsos, "no es la fijada")
    with pytest.raises(CommandError):
        call_command("kaptus_respaldo", "--solo-local")
    assert programas_falsos.volcado_prog.llamadas == []
    # Una llave de más en el servidor también es distinta.
    programas_falsos.llave.write_text(f"{LLAVE}\nage1otrallave000000000000000000000000000000000000000000000000\n")
    _falla_sin_subir_ni_rotar(programas_falsos, "no es la fijada")


def test_llaves_iguales_con_otros_comentarios_respalda(programas_falsos):
    programas_falsos.llave.write_text(f"\n{LLAVE}\n# comentario distinto\n")
    call_command("kaptus_respaldo")
    assert "diarios/2026-12-09.sql.gz.age" in programas_falsos.en_la_nube()
    call_command("kaptus_respaldo", "--solo-local")
    assert len(list(programas_falsos.predeploy.glob("*.sql.gz.age"))) == 1


def test_borra_restos_de_una_corrida_que_murio(programas_falsos):
    p = programas_falsos
    viejo = p.tmp / "respaldo-abc123"
    viejo.mkdir(parents=True)
    (viejo / "volcado.sql").write_text("datos en claro de una corrida matada")
    (p.tmp / "volcado.sql.gz").write_bytes(b"resto")
    (p.tmp / "otra-cosa.txt").write_text("no es del respaldo")
    call_command("kaptus_respaldo", "--solo-local")
    assert sorted(x.name for x in p.tmp.iterdir()) == [respaldo.CANDADO, "otra-cosa.txt"]


def test_otro_respaldo_en_curso_falla_sin_tocar_sus_temporales(programas_falsos):
    import fcntl

    p = programas_falsos
    p.tmp.mkdir(parents=True)
    en_curso = p.tmp / "respaldo-en-curso"
    en_curso.mkdir()
    fd = os.open(p.tmp / respaldo.CANDADO, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(CommandError) as e:
            call_command("kaptus_respaldo")
        assert "otro respaldo" in str(e.value)
        assert en_curso.exists() and p.volcado_prog.llamadas == []
    finally:
        os.close(fd)


def test_volcado_sin_create_table_de_una_tabla_falla(programas_falsos):
    sin_tabla = VOLCADO_BUENO.replace(b"CREATE TABLE `tens_registro` (\n  `id` int\n);\n", b"")
    programas_falsos.volcado(salida=sin_tabla)
    _falla_sin_subir_ni_rotar(programas_falsos, "tens_registro")


def test_volcado_de_una_base_vacia_falla(programas_falsos):
    programas_falsos.volcado(salida=b"-- MariaDB dump 10.19\n--\n-- Dump completed on 2026-12-09  3:45:01\n")
    _falla_sin_subir_ni_rotar(programas_falsos, "CREATE TABLE")


def test_rclone_recibe_la_configuracion(programas_falsos, settings):
    settings.KAPTUS_RESPALDO_RCLONE_CONF = str(programas_falsos.raiz / "rclone.conf")
    call_command("kaptus_respaldo")
    llamadas = programas_falsos.rclone.llamadas
    assert llamadas and all(a[:2] == ["--config", str(programas_falsos.raiz / "rclone.conf")] for a in llamadas)
