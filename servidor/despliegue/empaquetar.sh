#!/usr/bin/env bash
# Empaqueta servidor/ de un commit para desplegarlo (servidor/despliegue/GUION.md).
#
#   bash servidor/despliegue/empaquetar.sh <commit> [carpeta de salida]
#
# Escribe en la carpeta de salida (por defecto, la carpeta actual):
#   kaptus-<commit corto>.tar.gz          git archive de servidor/ en ese commit + servidor/VERSION (commit corto)
#   kaptus-<commit corto>.tar.gz.sha256   su suma, en el formato que lee `sha256sum -c` en Linux
#
# Solo entran archivos versionados en ese commit: nunca .env, *.sqlite3, .venv ni __pycache__ (además se
# comprueba en la lista del tar y, si aparece alguno, se borra el paquete y falla). En el servidor se extrae con
# `tar -xzf … --strip-components=1`, así VERSION queda junto a manage.py, donde lo lee /salud.
set -euo pipefail

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ] || [ -z "${1:-}" ]; then
  echo "Uso: bash servidor/despliegue/empaquetar.sh <commit> [carpeta de salida]" >&2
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
NOMBRE="kaptus-$CORTO.tar.gz"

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

if ! git -C "$REPO" cat-file -e "$COMPLETO:servidor/manage.py" 2>/dev/null; then
  echo "El commit $CORTO no tiene servidor/manage.py." >&2
  exit 1
fi

TRABAJO="$(mktemp -d)"
trap 'rm -rf "$TRABAJO"' EXIT

git -C "$REPO" archive --format=tar -o "$TRABAJO/paquete.tar" "$COMPLETO" servidor/
mkdir -p "$TRABAJO/extra/servidor"
printf '%s\n' "$CORTO" > "$TRABAJO/extra/servidor/VERSION"
chmod 644 "$TRABAJO/extra/servidor/VERSION"
# Misma hora que el commit (el paquete no cambia entre corridas); `touch -t` vale en macOS y en Linux.
TZ=UTC0 touch -t "$(TZ=UTC0 git -C "$REPO" log -1 --format=%cd --date=format-local:%Y%m%d%H%M.%S "$COMPLETO")" "$TRABAJO/extra/servidor/VERSION"
# Sin metadatos del Mac: ni archivos ._ (COPYFILE_DISABLE) ni cabeceras pax de xattr (LIBARCHIVE.xattr.*), que
# el GNU tar del servidor avisaría al extraer. Dueño numérico 0, como las entradas de git archive.
case "$(tar --version 2>/dev/null || true)" in
  *bsdtar*)
    COPYFILE_DISABLE=1 tar --format ustar --no-xattrs --no-mac-metadata --no-acls --uid 0 --gid 0 --uname root \
      --gname root -rf "$TRABAJO/paquete.tar" -C "$TRABAJO/extra" servidor/VERSION ;;
  *)
    tar --format=ustar --no-xattrs --no-acls --owner=0 --group=0 --numeric-owner \
      -rf "$TRABAJO/paquete.tar" -C "$TRABAJO/extra" servidor/VERSION ;;
esac
# Pantalla del RCE (bloque 4a, opcional): con RCE_KINE_DIR, la copia congelada del index.html de Diego entra al paquete
# desde el commit y con el sha256 de servidor/rce/pantalla/diego/HUELLA (git show, nunca la carpeta de trabajo).
if [ -n "${RCE_KINE_DIR:-}" ]; then
  if ! HUELLA="$(git -C "$REPO" show "$COMPLETO:servidor/rce/pantalla/diego/HUELLA" 2>/dev/null)"; then
    echo "El commit $CORTO no trae servidor/rce/pantalla/diego/HUELLA: sin pantalla del RCE." >&2
    exit 1
  fi
  read -r D_COMMIT D_RUTA D_SHA <<< "$HUELLA"
  mkdir -p "$TRABAJO/extra/servidor/rce/pantalla/diego"
  D_ARCHIVO="$TRABAJO/extra/servidor/rce/pantalla/diego/index.html"
  git -C "$RCE_KINE_DIR" show "$D_COMMIT:$D_RUTA" > "$D_ARCHIVO"
  if command -v sha256sum >/dev/null 2>&1; then D_OBT="$(sha256sum "$D_ARCHIVO" | cut -d' ' -f1)"
  else D_OBT="$(shasum -a 256 "$D_ARCHIVO" | cut -d' ' -f1)"; fi
  if [ "$D_OBT" != "$D_SHA" ]; then
    echo "La copia de $D_RUTA ($D_COMMIT) no calza con HUELLA: no se escribe el paquete." >&2
    exit 1
  fi
  chmod 644 "$D_ARCHIVO"
  TZ=UTC0 touch -t "$(TZ=UTC0 git -C "$REPO" log -1 --format=%cd --date=format-local:%Y%m%d%H%M.%S "$COMPLETO")" "$D_ARCHIVO"
  case "$(tar --version 2>/dev/null || true)" in
    *bsdtar*)
      COPYFILE_DISABLE=1 tar --format ustar --no-xattrs --no-mac-metadata --no-acls --uid 0 --gid 0 --uname root \
        --gname root -rf "$TRABAJO/paquete.tar" -C "$TRABAJO/extra" servidor/rce/pantalla/diego/index.html ;;
    *)
      tar --format=ustar --no-xattrs --no-acls --owner=0 --group=0 --numeric-owner \
        -rf "$TRABAJO/paquete.tar" -C "$TRABAJO/extra" servidor/rce/pantalla/diego/index.html ;;
  esac
fi
gzip -n -9 "$TRABAJO/paquete.tar"

# Nada que no deba viajar: secretos, bases, entornos ni cachés.
tar -tzf "$TRABAJO/paquete.tar.gz" > "$TRABAJO/lista.txt"
PROHIBIDO='(^|/)(\.env(\..*)?|[^/]*\.sqlite3|\.venv|__pycache__)(/|$)'
if grep -E "$PROHIBIDO" "$TRABAJO/lista.txt" | grep -vE '(^|/)\.env\.example$' >&2; then
  echo "El paquete trae archivos que no deben viajar (arriba): no se escribe." >&2
  exit 1
fi
if ! grep -qx 'servidor/VERSION' "$TRABAJO/lista.txt"; then
  echo "El paquete no trae servidor/VERSION: no se escribe." >&2
  exit 1
fi
if grep -vqE '^servidor(/|$)' "$TRABAJO/lista.txt"; then
  echo "El paquete trae rutas fuera de servidor/: no se escribe." >&2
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
