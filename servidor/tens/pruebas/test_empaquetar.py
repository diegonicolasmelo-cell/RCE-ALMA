"""servidor/despliegue/empaquetar.sh sobre un commit real del repo (Tarea 9, Paso 2)."""
import hashlib
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

SERVIDOR = Path(__file__).resolve().parents[2]
GUION = SERVIDOR / "despliegue" / "empaquetar.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None
    or subprocess.run(["git", "-C", str(SERVIDOR), "rev-parse", "HEAD"], capture_output=True).returncode != 0,
    reason="hace falta git, bash y un repo con commits",
)

PROHIBIDO = re.compile(r"(^|/)(\.env(\..*)?|[^/]*\.sqlite3|\.venv|__pycache__)(/|$)")


def _corto(commit="HEAD"):
    return subprocess.run(["git", "-C", str(SERVIDOR), "rev-parse", "--short", commit],
                          capture_output=True, text=True, check=True).stdout.strip()


def _empaquetar(*argumentos, cwd):
    return subprocess.run(["bash", str(GUION), *argumentos], cwd=cwd, capture_output=True, text=True)


def test_empaqueta_servidor_con_version_y_suma_valida(tmp_path):
    corto = _corto()
    r = _empaquetar("HEAD", cwd=tmp_path)
    assert r.returncode == 0, r.stderr

    paquete = tmp_path / f"kaptus-{corto}.tar.gz"
    suma = tmp_path / f"kaptus-{corto}.tar.gz.sha256"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([paquete.name, suma.name])

    # Formato de `sha256sum -c`: «<64 hex>  <nombre>», nombre sin carpeta, y la suma calza con el archivo.
    linea = suma.read_text()
    m = re.fullmatch(r"([0-9a-f]{64})  (\S+)\n", linea)
    assert m, linea
    assert m.group(2) == paquete.name
    assert m.group(1) == hashlib.sha256(paquete.read_bytes()).hexdigest()

    with tarfile.open(paquete, "r:gz") as tar:
        nombres = tar.getnames()
        version = tar.extractfile("servidor/VERSION").read().decode()
    assert version == corto + "\n"
    assert all(n == "servidor" or n.startswith("servidor/") for n in nombres)
    for esperado in ("servidor/manage.py", "servidor/passenger_wsgi.py", "servidor/requirements.txt",
                     "servidor/despliegue/crontab.txt", "servidor/.env.example"):
        assert esperado in nombres
    assert [n for n in nombres if PROHIBIDO.search(n) and not n.endswith("/.env.example")] == []
    assert not any(Path(n).name.startswith("._") for n in nombres)
    # Sin metadatos del Mac: el GNU tar del servidor avisaría «unknown extended header keyword» al extraer.
    # tarfile deja en pax_headers las claves LIBARCHIVE.xattr.* / SCHILY.xattr.* (no se buscan en los bytes
    # crudos: el contenido versionado, este archivo incluido, nombra esas claves).
    with tarfile.open(paquete, "r:gz") as tar:
        for miembro in tar.getmembers():
            assert not any("xattr" in k or k in ("atime", "ctime") for k in miembro.pax_headers), \
                (miembro.name, sorted(miembro.pax_headers))
        version_miembro = tar.getmember("servidor/VERSION")
    assert set(version_miembro.pax_headers) <= {"comment"}  # «comment» es la cabecera global de git archive
    assert (version_miembro.uid, version_miembro.gid, version_miembro.mode) == (0, 0, 0o644)


def test_el_paquete_es_reproducible(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert _empaquetar("HEAD", str(tmp_path / "a"), cwd=tmp_path).returncode == 0
    assert _empaquetar("HEAD", str(tmp_path / "b"), cwd=tmp_path).returncode == 0
    nombre = f"kaptus-{_corto()}.tar.gz"
    assert (tmp_path / "a" / nombre).read_bytes() == (tmp_path / "b" / nombre).read_bytes()


def test_carpeta_de_salida_inexistente_falla(tmp_path):
    r = _empaquetar("HEAD", str(tmp_path / "no-existe"), cwd=tmp_path)
    assert r.returncode != 0
    assert "no existe" in r.stderr
    assert list(tmp_path.iterdir()) == []


def test_salida_dentro_del_repo_sin_ignorar_falla(tmp_path):
    # Repo de juguete sin .gitignore: el guion (copiado adentro) se niega a dejar el paquete en su árbol.
    repo = tmp_path / "repo"
    (repo / "servidor" / "despliegue").mkdir(parents=True)
    (repo / "servidor" / "manage.py").write_text("# juguete\n")
    shutil.copy(GUION, repo / "servidor" / "despliegue" / "empaquetar.sh")
    git = ["git", "-C", str(repo), "-c", "user.name=prueba", "-c", "user.email=prueba@e.test"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "juguete"], check=True)
    r = subprocess.run(["bash", str(repo / "servidor" / "despliegue" / "empaquetar.sh"), "HEAD", str(repo)],
                       cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode != 0
    assert "dentro del repo" in r.stderr
    assert not list(repo.glob("kaptus-*"))
    # Fuera del repo, el mismo commit sí se empaqueta.
    afuera = tmp_path / "afuera"
    afuera.mkdir()
    r = subprocess.run(["bash", str(repo / "servidor" / "despliegue" / "empaquetar.sh"), "HEAD", str(afuera)],
                       cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_usa_la_carpeta_de_salida_indicada(tmp_path):
    salida = tmp_path / "salida"
    salida.mkdir()
    r = _empaquetar("HEAD", str(salida), cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert (salida / f"kaptus-{_corto()}.tar.gz").is_file()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["salida"]


def test_commit_inexistente_falla_sin_escribir_nada(tmp_path):
    r = _empaquetar("no-existe-este-commit", cwd=tmp_path)
    assert r.returncode != 0
    assert "no existe" in r.stderr
    assert list(tmp_path.iterdir()) == []


def test_sin_argumentos_falla(tmp_path):
    r = _empaquetar(cwd=tmp_path)
    assert r.returncode != 0
    assert "Uso:" in r.stderr
    assert list(tmp_path.iterdir()) == []
