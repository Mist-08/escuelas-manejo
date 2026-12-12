#!/usr/bin/env bash
# Crea el .env de producción con claves nuevas. Se ejecuta UNA vez en el servidor:
#   bash deploy/preparar_env.sh volante.tu-zona
set -euo pipefail
cd "$(dirname "$0")/.."
DOMINIO=${1:?Uso: bash deploy/preparar_env.sh volante.tu-zona}
if [ -e .env ]; then
  echo ".env ya existe; no lo sobrescribo." >&2
  exit 1
fi
clave() { python3 -c "import secrets; print(secrets.token_urlsafe(50))"; }
SECRET=$(clave)
PG=$(clave)
ADMIN="panel-$(python3 -c 'import secrets; print(secrets.token_hex(5))')/"
umask 077
cat > .env <<FIN
COMPOSE_FILE=compose.prod.yaml
DEBUG=False
SECRET_KEY=$SECRET
ALLOWED_HOSTS=$DOMINIO
CSRF_TRUSTED_ORIGINS=https://$DOMINIO
SITIO_URL=https://$DOMINIO
POSTGRES_PASSWORD=$PG
DATABASE_URL=postgres://postgres:$PG@db:5432/postgres
CACHE_URL=redis://redis:6379/0
ALLAUTH_TRUSTED_PROXY_COUNT=1
ADMIN_URL=$ADMIN
DEFAULT_FROM_EMAIL="Volante <no-responder@${DOMINIO#*.}>"
FIN
# El correo de OCI es el mismo que ya usa el Periódico en este servidor.
if [ -f /srv/periodico/.env ]; then
  grep -E '^(EMAIL_BACKEND|EMAIL_HOST|EMAIL_PORT|EMAIL_USE_SSL|EMAIL_USE_TLS|EMAIL_HOST_USER|EMAIL_HOST_PASSWORD)=' /srv/periodico/.env >> .env || true
fi
chmod 600 .env
echo "Listo: .env creado con SECRET_KEY y contraseña de PostgreSQL nuevas."
echo "Tu admin estará en https://$DOMINIO/$ADMIN  (anótalo; no lo publiques)."
echo "Variables: $(cut -d= -f1 .env | tr '\n' ' ')"
