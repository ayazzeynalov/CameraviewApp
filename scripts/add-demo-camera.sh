#!/usr/bin/env bash
# Adds the virtual camera to the dashboard, unless it is already there.
# Usage: ADMIN_PASSWORD=... scripts/add-demo-camera.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

token=$(printf '{"username":"%s","password":"%s"}' "$username" "$ADMIN_PASSWORD" |
  curl -fsS --max-time 10 -H 'Content-Type: application/json' --data-binary @- "$base_url/api/auth/login" |
  sed -E 's/.*"access_token":"([^"]+)".*/\1/')

api() { curl -fsS --max-time 10 -H "Authorization: Bearer $token" -H 'Content-Type: application/json' "$@"; }

if api "$base_url/api/cameras" | grep '"name":"Front Door (demo)"' >/dev/null; then
  echo "ok: the demo camera is already there"
  exit 0
fi

api -o /dev/null -d '{
  "name": "Front Door (demo)",
  "room": "Entrance",
  "rtsp_url": "rtsp://camera:demo@demo-camera:8554/stream",
  "onvif_host": "demo-camera",
  "onvif_port": 8000,
  "onvif_username": "camera",
  "onvif_password": "demo",
  "motion_detection": true
}' "$base_url/api/cameras"
echo "ok: demo camera added"
