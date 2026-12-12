#!/usr/bin/env bash
# Restaura un respaldo hecho con respaldar.sh:
#   bash deploy/restaurar.sh ~/respaldos-volante/volante-2026-12-12.sql.gz [~/respaldos-volante/media-2026-12-12.tgz]
# Reemplaza los datos actuales: antes hace un respaldo de lo que hay, por si acaso.
set -euo pipefail
cd "$(dirname "$0")/.."
BASE=${1:?Uso: bash deploy/restaurar.sh volante-FECHA.sql.gz [media-FECHA.tgz]}
MEDIA=${2:-}
[ -f "$BASE" ] || { echo "No existe $BASE" >&2; exit 1; }

echo "Respaldo de seguridad de lo actual..."
bash ~/respaldar-volante.sh >/dev/null

echo "Restaurando la base de datos desde $BASE..."
docker compose stop web
gunzip -c "$BASE" | docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres postgres

if [ -n "$MEDIA" ]; then
  echo "Restaurando los archivos desde $MEDIA..."
  TEMPORAL=$(mktemp -d)
  tar xzf "$MEDIA" -C "$TEMPORAL"
  docker compose start web
  docker compose cp "$TEMPORAL/media/." web:/code/media/
  rm -rf "$TEMPORAL"
fi
docker compose up -d
echo "Listo. Revisa el sitio."
