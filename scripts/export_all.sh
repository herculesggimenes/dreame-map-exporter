#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONTAINER="${CONTAINER_NAME:-dreame-map-exporter-ha}"

if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

required=(DREAME_USERNAME DREAME_PASSWORD DREAME_COUNTRY DREAME_ACCOUNT_TYPE)
for name in "${required[@]}"; do
  if [[ -z "${!name:-}" ]]; then
    echo "Missing $name. Copy .env.example to .env and fill it in." >&2
    exit 1
  fi
done

docker compose -f "$ROOT/docker-compose.yml" up -d

docker exec \
  -e DREAME_ACCOUNT_TYPE="$DREAME_ACCOUNT_TYPE" \
  -e DREAME_USERNAME="$DREAME_USERNAME" \
  -e DREAME_PASSWORD="$DREAME_PASSWORD" \
  -e DREAME_COUNTRY="$DREAME_COUNTRY" \
  -e DREAME_DEVICE_ID="${DREAME_DEVICE_ID:-}" \
  "$CONTAINER" python /config/dreame_export/export_dreame_map.py

docker exec \
  -e DREAME_ACCOUNT_TYPE="$DREAME_ACCOUNT_TYPE" \
  -e DREAME_USERNAME="$DREAME_USERNAME" \
  -e DREAME_PASSWORD="$DREAME_PASSWORD" \
  -e DREAME_COUNTRY="$DREAME_COUNTRY" \
  -e DREAME_DEVICE_ID="${DREAME_DEVICE_ID:-}" \
  "$CONTAINER" python /config/dreame_export/export_librecad_dxf.py

docker exec \
  -e DREAME_ACCOUNT_TYPE="$DREAME_ACCOUNT_TYPE" \
  -e DREAME_USERNAME="$DREAME_USERNAME" \
  -e DREAME_PASSWORD="$DREAME_PASSWORD" \
  -e DREAME_COUNTRY="$DREAME_COUNTRY" \
  -e DREAME_DEVICE_ID="${DREAME_DEVICE_ID:-}" \
  "$CONTAINER" python /config/dreame_export/clean_live_map.py

echo
echo "Done. Outputs are under:"
echo "$ROOT/dreame_export/output"

