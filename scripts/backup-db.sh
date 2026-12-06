#!/usr/bin/env bash
# Back up the ColdChain Guardian database from the running docker compose stack.
#
#   ./scripts/backup-db.sh [output-directory]      (default: ./backups)
#   ENV_FILE=/path/to/env ./scripts/backup-db.sh   (default: ./.env)
#
# Produces a compressed custom-format dump (pg_dump -Fc) plus a SHA-256 checksum file.
# Restore: see documentation/troubleshooting.md, "Backups and restore" (TimescaleDB needs
# timescaledb_pre_restore()/timescaledb_post_restore() around pg_restore).
# Store backups off the host; they contain the full audit trail and user accounts (password hashes).
set -euo pipefail

cd "$(dirname "$0")/.."
OUT_DIR="${1:-backups}"
ENV_FILE="${ENV_FILE:-.env}"
[[ -f "$ENV_FILE" ]] || { echo "error: $ENV_FILE not found" >&2; exit 1; }
DB_USER="$(grep '^POSTGRES_USER=' "$ENV_FILE" | cut -d= -f2)"
DB_NAME="$(grep '^POSTGRES_DB=' "$ENV_FILE" | cut -d= -f2)"
compose() { docker compose --env-file "$ENV_FILE" "$@"; }

mkdir -p "$OUT_DIR"
umask 077
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="$OUT_DIR/coldchain-${DB_NAME}-${STAMP}.dump"

compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner > "$FILE.partial"
mv "$FILE.partial" "$FILE"
( cd "$OUT_DIR" && sha256sum "$(basename "$FILE")" > "$(basename "$FILE").sha256" )

# Sanity check: the archive must list the audit table.
# (The listing is captured first: grep -q stopping early would otherwise fail the pipe under pipefail.)
LISTING="$(compose exec -T db pg_restore --list < "$FILE")"
if ! grep -q "TABLE DATA public audit_events" <<<"$LISTING"; then
  echo "error: backup $FILE does not look complete" >&2
  exit 1
fi
echo "backup written: $FILE ($(du -h "$FILE" | cut -f1))"
