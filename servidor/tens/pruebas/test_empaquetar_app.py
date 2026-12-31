"""servidor/despliegue/empaquetar-app.sh: solo las salidas tempranas (sin npm ni red).

El armado completo (npm ci + build con base /app/) se prueba a mano: ver GUION.md, «Publicar la app en /app/»."""
import shutil
import subprocess
from pathlib import Path

import pytest

SERVIDOR = Path(__file__).resolve().parents[2]
GUION = SERVIDOR / "despliegue" / "empaquetar-app.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None
    or subprocess.run(["git", "-C", str(SERVIDOR), "rev-parse", "HEAD"], capture_output=True).returncode != 0,
    reason="hace falta git, bash y un repo con commits",
)


def _empaquetar(*argumentos, cwd):
    return subprocess.run(["bash", str(GUION), *argumentos], cwd=cwd, capture_output=True, text=True)


def test_sin_argumentos_falla(tmp_path):
    r = _empaquetar(cwd=tmp_path)
    assert r.returncode == 2 and "Uso:" in r.stderr
    assert list(tmp_path.iterdir()) == []


def test_commit_inexistente_falla_sin_escribir_nada(tmp_path):
    r = _empaquetar("no-existe-este-commit", str(tmp_path), cwd=tmp_path)
    assert r.returncode == 1 and "no existe" in r.stderr
    assert list(tmp_path.iterdir()) == []


def test_carpeta_de_salida_inexistente_falla(tmp_path):
    r = _empaquetar("HEAD", str(tmp_path / "no-hay"), cwd=tmp_path)
    assert r.returncode == 1 and "no existe" in r.stderr


def test_el_paquete_queda_ignorado_en_el_repo():
    # .gitignore (kaptus-*.tar.gz y su .sha256) cubre también el nombre del paquete de la app.
    raiz = Path(subprocess.run(["git", "-C", str(SERVIDOR), "rev-parse", "--show-toplevel"],
                               capture_output=True, text=True, check=True).stdout.strip())
    for nombre in ("kaptus-app-web-abc1234.tar.gz", "kaptus-app-web-abc1234.tar.gz.sha256"):
        r = subprocess.run(["git", "-C", str(raiz), "check-ignore", "-q", "--no-index", nombre], capture_output=True)
        assert r.returncode == 0, nombre


def test_las_reglas_del_hosting_viajan_en_el_paquete():
    """Sin app/.htaccess, /app/ cae en Django (404) y sw.js sale con caché de 7 días (visto el 12-dic-2026)."""
    reglas = (SERVIDOR / "despliegue" / "app.htaccess").read_text(encoding="utf-8")
    for esperado in ("RewriteRule ^$ index.html", "RewriteRule ^tens(/.*)?$ /app/ [R=302,L]",
                     "AddType application/manifest+json .webmanifest", 'Cache-Control "no-cache"'):
        assert esperado in reglas, esperado
    guion = GUION.read_text(encoding="utf-8")
    assert 'app.htaccess" "$TRABAJO/extra/app/.htaccess"' in guion
    assert "grep -qx 'app/.htaccess'" in guion
