#!/usr/bin/env bash
# Practises the emergency: back up, lose a camera, restore, find the camera again.
# It replaces the database with a backup that is a few seconds old, so use it on a
# test cluster and not on one that is in use.
# Usage: ADMIN_PASSWORD=... scripts/test-backup.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

fail() { echo "FAIL: $*" >&2; exit 1; }
k() { kubectl -n cameraview "$@"; }

log_in() {
  token=$(printf '{"username":"%s","password":"%s"}' "$username" "$ADMIN_PASSWORD" |
    curl -fsS --max-time 10 -H 'Content-Type: application/json' --data-binary @- "$base_url/api/auth/login" |
    sed -E 's/.*"access_token":"([^"]+)".*/\1/')
}
api() { curl -fsS --max-time 10 -H "Authorization: Bearer $token" -H 'Content-Type: application/json' "$@"; }

name="backup-test-$RANDOM"
log_in
camera_id=$(api -d "{\"name\":\"$name\",\"room\":\"test\",\"rtsp_url\":\"rtsp://192.0.2.1:554/x\"}" \
  "$base_url/api/cameras" | sed -E 's/^\{"id":([0-9]+).*/\1/')

k create job "$name" --from=cronjob/backup >/dev/null
k wait --for=condition=complete "job/$name" --timeout=120s >/dev/null ||
  fail "the backup did not finish: $(k logs "job/$name" --tail=20)"
k logs "job/$name" --tail=1
k delete job "$name" >/dev/null

api -X DELETE "$base_url/api/cameras/$camera_id"
[[ "$(api "$base_url/api/cameras")" != *"$name"* ]] || fail "the camera was not deleted"

"$(dirname "$0")/restore-backup.sh" latest

for attempt in $(seq 1 20); do
  log_in 2>/dev/null && [[ "$(api "$base_url/api/cameras")" == *"$name"* ]] && break
  [[ "$attempt" == 20 ]] && fail "the camera is still missing after the restore"
  sleep 2
done
echo "ok: the deleted camera is back"
api -X DELETE "$base_url/api/cameras/$camera_id"
