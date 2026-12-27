#!/usr/bin/env bash
# Checks that cameras get checked in the background, although the API does not do it.
# Adds a camera with an unreachable address, waits for its status, and removes it.
# Usage: ADMIN_PASSWORD=... scripts/test-status-worker.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

token=$(printf '{"username":"%s","password":"%s"}' "$username" "$ADMIN_PASSWORD" |
  curl -fsS --max-time 10 -H 'Content-Type: application/json' --data-binary @- "$base_url/api/auth/login" |
  sed -E 's/.*"access_token":"([^"]+)".*/\1/')

api() { curl -fsS --max-time 10 -H "Authorization: Bearer $token" -H 'Content-Type: application/json' "$@"; }

camera_id=$(api -d '{"name":"worker-test","room":"test","rtsp_url":"rtsp://camera.invalid:554/x"}' \
  "$base_url/api/cameras" | sed -E 's/^\{"id":([0-9]+).*/\1/')
trap 'api -X DELETE "$base_url/api/cameras/$camera_id"' EXIT

# /cameras/{id}/status would check the camera itself. /cameras/{id} only reads the result.
for _ in $(seq 1 30); do
  camera=$(api "$base_url/api/cameras/$camera_id" || true)
  case "$camera" in
    *'"status":"offline"'*) echo "ok: the worker checked the camera"; exit 0 ;;
  esac
  sleep 2
done
echo "FAIL: no background check within 60 seconds: $camera" >&2
exit 1
