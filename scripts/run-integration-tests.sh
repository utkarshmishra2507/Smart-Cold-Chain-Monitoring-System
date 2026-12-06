#!/usr/bin/env bash
# Run the automated test suites against throw-away infrastructure (Docker required).
#
#   ./scripts/run-integration-tests.sh             backend (PostgreSQL + real Mosquitto), simulator, frontend
#   ./scripts/run-integration-tests.sh backend     backend only
#   ./scripts/run-integration-tests.sh simulator   simulator only (no Docker needed)
#   ./scripts/run-integration-tests.sh frontend    frontend only (no Docker needed)
#
# Starts a temporary PostgreSQL on 127.0.0.1:55432 and a temporary Mosquitto (dynamic security)
# on 127.0.0.1:51883 with random credentials, and removes them afterwards. Requires
# backend/.venv (pip install -r backend/requirements-dev.txt; the simulator's dependencies are a subset
# and its tests run in the same virtualenv) and frontend/node_modules (npm ci).
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$PWD"
WHAT="${1:-all}"
SUFFIX="$$"
PG="cc-it-db-$SUFFIX"
MQ="cc-it-mqtt-$SUFFIX"
# head closing the pipe makes tr exit with SIGPIPE; that is expected, so pipefail is off here.
random() ( set +o pipefail; LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1" )

cleanup() {
  docker rm -f "$PG" "$MQ" >/dev/null 2>&1 || true
}
trap cleanup EXIT

run_backend() {
  local db_pw dyn_pw ing_pw
  db_pw="$(random 24)"; dyn_pw="$(random 24)"; ing_pw="$(random 24)"
  echo "== starting temporary PostgreSQL and Mosquitto"
  docker run -d --name "$PG" -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data \
    -e POSTGRES_USER=coldchain -e POSTGRES_PASSWORD="$db_pw" -e POSTGRES_DB=coldchain_test postgres:16-alpine >/dev/null
  docker build -q -t coldchain-guardian/mqtt:test infrastructure/mosquitto >/dev/null
  docker run -d --name "$MQ" -p 127.0.0.1:51883:1883 \
    -e MQTT_DYNSEC_ADMIN_USERNAME=dynsec-admin -e MQTT_DYNSEC_ADMIN_PASSWORD="$dyn_pw" \
    -e MQTT_INGESTOR_USERNAME=ingestor -e MQTT_INGESTOR_PASSWORD="$ing_pw" coldchain-guardian/mqtt:test >/dev/null
  for _ in $(seq 1 60); do docker exec "$PG" pg_isready -U coldchain -d coldchain_test >/dev/null 2>&1 && break; sleep 1; done
  for _ in $(seq 1 60); do docker logs "$MQ" 2>&1 | grep -q "dynamic security ready" && break; sleep 1; done

  echo "== backend tests (pytest)"
  (
    cd "$ROOT/backend"
    TEST_DATABASE_URL="postgresql+psycopg://coldchain:${db_pw}@127.0.0.1:55432/coldchain_test" \
    MQTT_TEST_HOST=127.0.0.1 MQTT_TEST_PORT=51883 \
    MQTT_TEST_DYNSEC_ADMIN_USERNAME=dynsec-admin MQTT_TEST_DYNSEC_ADMIN_PASSWORD="$dyn_pw" \
    MQTT_TEST_INGESTOR_USERNAME=ingestor MQTT_TEST_INGESTOR_PASSWORD="$ing_pw" \
      .venv/bin/python -m pytest -q
  )
}

run_simulator() {
  echo "== simulator tests (pytest)"
  ( cd "$ROOT/simulator" && "$ROOT/backend/.venv/bin/python" -m pytest -q )
}

run_frontend() {
  echo "== frontend typecheck, unit/component tests and build"
  ( cd "$ROOT/frontend" && npm run typecheck && npm test && npm run build )
}

case "$WHAT" in
  backend) run_backend ;;
  simulator) run_simulator ;;
  frontend) run_frontend ;;
  all) run_backend; run_simulator; run_frontend ;;
  *) echo "usage: $0 [all|backend|simulator|frontend]" >&2; exit 2 ;;
esac
echo "== all requested test suites passed"
