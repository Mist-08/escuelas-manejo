#!/usr/bin/env bash
# Respaldo diario de Volante: base de datos y archivos subidos, con la fecha en el nombre.
# Conserva 7 días. Se programa con cron (ver deploy/crontab).
set -euo pipefail
PROYECTO=/srv/escuelas-manejo
DESTINO="$HOME/respaldos-volante"
FECHA=$(date +%F)
mkdir -p "$DESTINO"
cd "$PROYECTO"

# Base de datos: -T para que la salida no pase por una terminal.
docker compose exec -T db pg_dump -U postgres --clean --if-exists postgres | gzip > "$DESTINO/volante-$FECHA.sql.gz"

# Fotos, logos y tarjetas de circulación.
TEMPORAL=$(mktemp -d)
docker compose cp web:/code/media "$TEMPORAL/media"
tar czf "$DESTINO/media-$FECHA.tgz" -C "$TEMPORAL" media
rm -rf "$TEMPORAL"

find "$DESTINO" -maxdepth 1 \( -name 'volante-*.sql.gz' -o -name 'media-*.tgz' \) -mtime +7 -delete

echo "$(date '+%F %T') respaldo listo:"
ls -lh "$DESTINO"
