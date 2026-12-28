#!/usr/bin/env bash
# Moves the demo camera over ONVIF, in every direction and back.
# Needs the demo camera, see scripts/add-demo-camera.sh.
# Usage: ADMIN_PASSWORD=... scripts/test-ptz.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

fail() { echo "FAIL: $*" >&2; exit 1; }

token=$(printf '{"username":"%s","password":"%s"}' "$username" "$ADMIN_PASSWORD" |
  curl -fsS --max-time 10 -H 'Content-Type: application/json' --data-binary @- "$base_url/api/auth/login" |
  sed -E 's/.*"access_token":"([^"]+)".*/\1/')

camera_id=$(curl -fsS -H "Authorization: Bearer $token" "$base_url/api/cameras" | tr '{' '\n' |
  sed -n -E 's/^"id":([0-9]+),"name":"Front Door \(demo\)".*/\1/p' | head -n 1)
[[ -n "$camera_id" ]] || fail "the demo camera is missing, run scripts/add-demo-camera.sh first"

for action in left right up down zoom-in zoom-out; do
  answer=$(curl -sS --max-time 20 -X POST -H "Authorization: Bearer $token" "$base_url/api/cameras/$camera_id/ptz/$action")
  [[ "$answer" == *'"accepted":true'* ]] || fail "$action: $answer"
done
echo "ok: the camera moves in every direction"
