#!/usr/bin/env bash
# Create .env from .env.example with freshly generated random secrets.
#
#   ./scripts/init-env.sh             # development defaults (simulator + Mailpit enabled)
#   ./scripts/init-env.sh --production  # no simulator, no Mailpit, no sample data
#
# Refuses to overwrite an existing .env. Secrets are written only to .env (mode 600) and are
# never printed. Read the initial administrator password with:  grep INITIAL_ADMIN_PASSWORD .env
set -euo pipefail

cd "$(dirname "$0")/.."
MODE="development"
[[ "${1:-}" == "--production" ]] && MODE="production"

if [[ -e .env ]]; then
  echo "error: .env already exists; remove it first if you really want new secrets" >&2
  echo "       (changing POSTGRES_PASSWORD or MQTT_* after the first start requires resetting volumes)" >&2
  exit 1
fi

# head closing the pipe makes tr exit with SIGPIPE; that is expected, so pipefail is off here.
random() ( set +o pipefail; LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1" )

umask 077
cp .env.example .env

set_value() {
  # set_value KEY VALUE: replace the KEY=... line (values contain only [A-Za-z0-9!_-.:/,])
  local key="$1" value="$2"
  sed -i.bak "s|^${key}=.*|${key}=${value}|" .env && rm -f .env.bak
}

POSTGRES_PASSWORD="$(random 32)"
set_value POSTGRES_PASSWORD "$POSTGRES_PASSWORD"
set_value DATABASE_URL "postgresql+psycopg://coldchain:${POSTGRES_PASSWORD}@127.0.0.1:5432/coldchain"
set_value JWT_SECRET "$(random 64)"
# The suffix guarantees the password policy (upper, lower, digit, symbol) whatever the random part.
set_value INITIAL_ADMIN_PASSWORD "$(random 20)-Aa1"
set_value MQTT_DYNSEC_ADMIN_PASSWORD "$(random 32)"
set_value MQTT_INGESTOR_PASSWORD "$(random 32)"
set_value SIMULATOR_CONTROL_TOKEN "$(random 40)"

if [[ "$MODE" == "production" ]]; then
  set_value ENVIRONMENT production
  set_value COMPOSE_PROFILES ""
  set_value SIMULATOR_CONTROL_URL ""
  set_value SIMULATOR_CONTROL_TOKEN ""
else
  set_value SMTP_HOST mailpit
  set_value SMTP_PORT 1025
  set_value SMTP_STARTTLS false
fi
chmod 600 .env

echo "created .env ($MODE) with random secrets"
echo "initial administrator: $(grep '^INITIAL_ADMIN_USERNAME=' .env | cut -d= -f2)  (password: grep INITIAL_ADMIN_PASSWORD .env)"
echo "next: docker compose up -d --build   then open http://localhost:$(grep '^WEB_PORT=' .env | cut -d= -f2)"
