#!/usr/bin/env bash
# Compila la app del celular (y Kaptus TENS) de un commit para servirla en https://kaptus.kaironda.com/app/
# (servidor/despliegue/GUION.md, «Publicar la app en /app/»). Paquete APARTE del de Django (empaquetar.sh).
#
#   bash servidor/despliegue/empaquetar-app.sh <commit> [carpeta de salida]
#
# Escribe en la carpeta de salida (por defecto, la carpeta actual):
#   kaptus-app-web-<commit corto>.tar.gz          dist/ compilado con base /app/, bajo app/ (+ app/VERSION)
#   kaptus-app-web-<commit corto>.tar.gz.sha256   su suma, en el formato que lee `sha256sum -c` en Linux
#
# Se compila desde el commit (git archive a una carpeta temporal + npm ci), nunca desde la carpeta de trabajo, con lo
# mismo que .github/workflows/desplegar.yml: `npm run build` con VITE_BASE=/app/ y VITE_EXIGIR_CONFIG=1, y después
# `npm run build:tens` con VITE_BASE=/app/ (sale en app/tens/). Sin VITE_SINAPSE_URL (el repo no tiene esa variable)
# y sin VITE_SERVIDOR_LOCAL (solo para pruebas en el Mac). Necesita red para `npm ci`.
set -euo pipefail

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ] || [ -z "${1:-}" ]; then
  echo "Uso: bash servidor/despliegue/empaquetar-app.sh <commit> [carpeta de salida]" >&2
  exit 2
fi

AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(git -C "$AQUI" rev-parse --show-toplevel)"

if ! COMPLETO="$(git -C "$REPO" rev-parse --verify --quiet "$1^{commit}")"; then
  echo "El commit «$1» no existe en este repo." >&2
  exit 1
fi
CORTO="$(git -C "$REPO" rev-parse --short "$COMPLETO")"

SALIDA="${2:-$PWD}"
if [ ! -d "$SALIDA" ]; then
  echo "La carpeta de salida «${SALIDA}» no existe." >&2
  exit 1
fi
SALIDA="$(cd "$SALIDA" && pwd -P)"
NOMBRE="kaptus-app-web-$CORTO.tar.gz"

# Si la salida cae dentro del repo, el paquete tiene que quedar ignorado (.gitignore: kaptus-*.tar.gz*).
REPO_REAL="$(cd "$REPO" && pwd -P)"
case "$SALIDA/" in
  "$REPO_REAL"/*)
    if ! git -C "$REPO" check-ignore -q --no-index "$SALIDA/$NOMBRE" \
       || ! git -C "$REPO" check-ignore -q --no-index "$SALIDA/$NOMBRE.sha256"; then
      echo "La salida «${SALIDA}» está dentro del repo y el paquete no quedaría ignorado: usa otra carpeta." >&2
      exit 1
    fi
    ;;
esac

for f in package.json package-lock.json vite.config.ts vite.tens.config.ts servidor/despliegue/app.htaccess; do
  if ! git -C "$REPO" cat-file -e "$COMPLETO:$f" 2>/dev/null; then
    echo "El commit $CORTO no tiene $f." >&2
    exit 1
  fi
done

TRABAJO="$(mktemp -d)"
trap 'rm -rf "$TRABAJO"' EXIT
mkdir -p "$TRABAJO/fuente" "$TRABAJO/extra"

git -C "$REPO" archive --format=tar "$COMPLETO" | tar -xf - -C "$TRABAJO/fuente"
(
  cd "$TRABAJO/fuente"
  unset VITE_SINAPSE_URL VITE_SERVIDOR_LOCAL
  npm ci --no-audit --no-fund
  VITE_BASE=/app/ VITE_EXIGIR_CONFIG=1 npm run build
  # Kaptus TENS (segunda PWA) en dist/tens; después de build, que vacía dist.
  VITE_BASE=/app/ npm run build:tens
) >&2

DIST="$TRABAJO/fuente/dist"
# Lo mínimo para que la app funcione en /app/: si falta algo, no se escribe el paquete.
for f in index.html manifest.webmanifest sw.js servidor.json tens/index.html tens/manifest.webmanifest tens/sw.js; do
  if [ ! -s "$DIST/$f" ]; then
    echo "El build no trae $f: no se escribe el paquete." >&2
    exit 1
  fi
done
if ! grep -q 'src="/app/assets/' "$DIST/index.html" || ! grep -q 'src="/app/tens/assets/' "$DIST/tens/index.html"; then
  echo "index.html no apunta a /app/assets/ (o tens a /app/tens/assets/): ¿VITE_BASE equivocado? No se escribe." >&2
  exit 1
fi

mv "$DIST" "$TRABAJO/extra/app"
printf '%s\n' "$CORTO" > "$TRABAJO/extra/app/VERSION"
# Reglas del hosting para la carpeta (página de /app/ y /app/tens/, tipo del manifest, sin caché en sw.js e index).
cp "$TRABAJO/fuente/servidor/despliegue/app.htaccess" "$TRABAJO/extra/app/.htaccess"
find "$TRABAJO/extra/app" -type d -exec chmod 755 {} +
find "$TRABAJO/extra/app" -type f -exec chmod 644 {} +
# Misma hora que el commit en todos los archivos; `touch -t` vale en macOS y en Linux.
HORA="$(TZ=UTC0 git -C "$REPO" log -1 --format=%cd --date=format-local:%Y%m%d%H%M.%S "$COMPLETO")"
find "$TRABAJO/extra/app" -exec env TZ=UTC0 touch -t "$HORA" {} +
# Sin metadatos del Mac (ver empaquetar.sh). Dueño numérico 0.
case "$(tar --version 2>/dev/null || true)" in
  *bsdtar*)
    COPYFILE_DISABLE=1 tar --format ustar --no-xattrs --no-mac-metadata --no-acls --uid 0 --gid 0 --uname root \
      --gname root -cf "$TRABAJO/paquete.tar" -C "$TRABAJO/extra" app ;;
  *)
    tar --format=ustar --no-xattrs --no-acls --owner=0 --group=0 --numeric-owner --sort=name \
      -cf "$TRABAJO/paquete.tar" -C "$TRABAJO/extra" app ;;
esac
gzip -n -9 "$TRABAJO/paquete.tar"

# Solo la app compilada: nada fuera de app/, ni secretos, mapas de fuente, bases ni archivos del Mac.
tar -tzf "$TRABAJO/paquete.tar.gz" > "$TRABAJO/lista.txt"
if grep -vqE '^app(/|$)' "$TRABAJO/lista.txt"; then
  echo "El paquete trae rutas fuera de app/: no se escribe." >&2
  exit 1
fi
PROHIBIDO='(^|/)(\.env(\..*)?|[^/]*\.sqlite3|[^/]*\.map|\.DS_Store|\._[^/]*|node_modules)(/|$)'
if grep -E "$PROHIBIDO" "$TRABAJO/lista.txt" >&2; then
  echo "El paquete trae archivos que no deben viajar (arriba): no se escribe." >&2
  exit 1
fi
if ! grep -qx 'app/VERSION' "$TRABAJO/lista.txt"; then
  echo "El paquete no trae app/VERSION: no se escribe." >&2
  exit 1
fi
if ! grep -qx 'app/.htaccess' "$TRABAJO/lista.txt"; then
  echo "El paquete no trae app/.htaccess: no se escribe." >&2
  exit 1
fi

mv "$TRABAJO/paquete.tar.gz" "$SALIDA/$NOMBRE"
cd "$SALIDA"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "$NOMBRE" > "$NOMBRE.sha256"
else
  shasum -a 256 "$NOMBRE" > "$NOMBRE.sha256"
fi

echo "Paquete: $SALIDA/$NOMBRE"
echo "Suma:    $SALIDA/$NOMBRE.sha256"
echo "Versión: $CORTO"
echo "Archivos: $(grep -c '[^/]$' "$TRABAJO/lista.txt")"
