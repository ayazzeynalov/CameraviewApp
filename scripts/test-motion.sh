#!/usr/bin/env bash
# Waits until the visitor in front of the demo camera is noticed. He comes once a minute.
# Needs the demo camera, see scripts/add-demo-camera.sh.
# Usage: ADMIN_PASSWORD=... scripts/test-motion.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

fail() { echo "FAIL: $*" >&2; exit 1; }

token=$(printf '{"username":"%s","password":"%s"}' "$username" "$ADMIN_PASSWORD" |
  curl -fsS --max-time 10 -H 'Content-Type: application/json' --data-binary @- "$base_url/api/auth/login" |
  sed -E 's/.*"access_token":"([^"]+)".*/\1/')
api() { curl -fsS --max-time 10 -H "Authorization: Bearer $token" "$@"; }

camera_id=$(api "$base_url/api/cameras" | tr '{' '\n' |
  sed -n -E 's/^"id":([0-9]+),"name":"Front Door \(demo\)".*/\1/p' | head -n 1)
[[ -n "$camera_id" ]] || fail "the demo camera is missing, run scripts/add-demo-camera.sh first"

for attempt in $(seq 1 40); do
  snapshot=$(api "$base_url/api/cameras/$camera_id/snapshots" | tr '{' '\n' | grep '"trigger":"motion"' | head -n 1 || true)
  [[ -n "$snapshot" ]] && break
  [[ "$attempt" == 40 ]] && fail "nobody was noticed within two minutes"
  sleep 3
done
echo "ok: the visitor was noticed"

file=$(sed -E 's/.*"file_url":"([^"]+)".*/\1/' <<<"$snapshot")
size=$(api -o /dev/null -w '%{size_download}' "$base_url$file")
[[ "$size" -gt 2000 ]] || fail "the picture has only $size bytes"
echo "ok: there is a picture of him ($size bytes)"
