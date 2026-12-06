#!/bin/sh
# Initialise dynamic security on first start and (re)apply the ingestor service account on
# every start, so credentials always match the environment. Secrets come from env vars only.
set -eu

: "${MQTT_DYNSEC_ADMIN_USERNAME:?MQTT_DYNSEC_ADMIN_USERNAME is required}"
: "${MQTT_DYNSEC_ADMIN_PASSWORD:?MQTT_DYNSEC_ADMIN_PASSWORD is required}"
: "${MQTT_INGESTOR_USERNAME:?MQTT_INGESTOR_USERNAME is required}"
: "${MQTT_INGESTOR_PASSWORD:?MQTT_INGESTOR_PASSWORD is required}"
TOPIC_PREFIX="${MQTT_TOPIC_PREFIX:-coldchain}"
CONF=/mosquitto/data/dynamic-security.json

if [ ! -f "$CONF" ]; then
  echo "[entrypoint] initialising dynamic security store"
  mosquitto_ctrl dynsec init "$CONF" "$MQTT_DYNSEC_ADMIN_USERNAME" "$MQTT_DYNSEC_ADMIN_PASSWORD" >/dev/null
fi
chown -R 1883:1883 /mosquitto/data

/usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf &
BROKER_PID=$!
trap 'kill -TERM $BROKER_PID 2>/dev/null; wait $BROKER_PID; exit 0' TERM INT

ctrl() { mosquitto_ctrl -h 127.0.0.1 -p 1883 -u "$MQTT_DYNSEC_ADMIN_USERNAME" -P "$MQTT_DYNSEC_ADMIN_PASSWORD" dynsec "$@"; }

i=0
until ctrl getDefaultACLAccess publishClientSend >/dev/null 2>&1; do
  i=$((i + 1)); [ "$i" -gt 60 ] && { echo "[entrypoint] broker did not become ready"; exit 1; }
  sleep 0.5
done

ctrl createRole ingestor >/dev/null 2>&1 || true
ctrl addRoleACL ingestor subscribePattern "${TOPIC_PREFIX}/#" allow >/dev/null 2>&1 || true
ctrl addRoleACL ingestor publishClientReceive "${TOPIC_PREFIX}/#" allow >/dev/null 2>&1 || true
# mosquitto_ctrl exits 0 even on command errors, so use an idempotent create-then-set sequence.
ctrl createClient "$MQTT_INGESTOR_USERNAME" -p "$MQTT_INGESTOR_PASSWORD" >/dev/null 2>&1 || true
ctrl setClientPassword "$MQTT_INGESTOR_USERNAME" "$MQTT_INGESTOR_PASSWORD" >/dev/null
ctrl addClientRole "$MQTT_INGESTOR_USERNAME" ingestor >/dev/null 2>&1 || true
echo "[entrypoint] dynamic security ready (ingestor account '$MQTT_INGESTOR_USERNAME')"

wait $BROKER_PID
