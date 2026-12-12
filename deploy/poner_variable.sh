#!/usr/bin/env bash
# Agrega o cambia una variable del .env.
#   bash deploy/poner_variable.sh NOMBRE valor   -> valor visible (opciones que no son secretas)
#   bash deploy/poner_variable.sh NOMBRE         -> pide el valor sin mostrarlo (claves y secretos)
set -euo pipefail
cd "$(dirname "$0")/.."
NOMBRE=${1:?Uso: bash deploy/poner_variable.sh NOMBRE [valor]}
if [ $# -ge 2 ]; then
  VALOR=$2
else
  read -rs -p "Pega el valor de $NOMBRE (no se verá) y da Enter: " VALOR
  echo
fi
if [ -z "$VALOR" ]; then
  echo "Valor vacío: no cambié nada." >&2
  exit 1
fi
# Con $, espacios, # o comillas dobles, va entre comillas simples para que Compose no lo interprete.
if [[ "$VALOR" =~ [\$\ \#\"] ]]; then
  VALOR="'$VALOR'"
fi
umask 077
{ grep -v "^$NOMBRE=" .env || true; printf '%s=%s\n' "$NOMBRE" "$VALOR"; } > .env.nuevo
mv .env.nuevo .env
chmod 600 .env
echo "$NOMBRE guardada en .env (${#VALOR} caracteres)."
