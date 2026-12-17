#!/usr/bin/env bash
# Mira, solo con GET de lectura, cómo responden las direcciones que se le pasan (las otras apps de la cuenta y
# /salud de Kaptus): código HTTP y tiempo total, tres veces cada una. No manda datos ni cookies.
#   bash servidor/carga/vecinas.sh https://una.direccion/ https://otra.direccion/salud
set -u
for url in "$@"; do
  for _ in 1 2 3; do
    curl -sS -o /dev/null -m 20 -w "$(date -u +%H:%M:%S) %{http_code} %{time_total}s $url\n" "$url" || echo "$(date -u +%H:%M:%S) ERROR $url"
  done
done
