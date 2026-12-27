#!/usr/bin/env bash
# Checks the way of the picture: camera, media server, login check, browser.
# Needs the demo camera, see scripts/add-demo-camera.sh.
# Usage: ADMIN_PASSWORD=... scripts/test-video.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

fail() { echo "FAIL: $*" >&2; exit 1; }

token=$(printf '{"username":"%s","password":"%s"}' "$username" "$ADMIN_PASSWORD" |
  curl -fsS --max-time 10 -H 'Content-Type: application/json' --data-binary @- "$base_url/api/auth/login" |
  sed -E 's/.*"access_token":"([^"]+)".*/\1/')

# Newest camera first, and the id is the first field of each camera.
camera_id=$(curl -fsS -H "Authorization: Bearer $token" "$base_url/api/cameras" | tr '{' '\n' |
  sed -n -E 's/^"id":([0-9]+),"name":"Front Door \(demo\)".*/\1/p' | head -n 1)
[[ -n "$camera_id" ]] || fail "the demo camera is missing, run scripts/add-demo-camera.sh first"
stream="$base_url/hls/camera-$camera_id"

code=$(curl -s -o /dev/null --max-time 10 -w '%{http_code}' "$stream/index.m3u8")
[[ "$code" == 401 ]] || fail "without a login the video answered $code, expected 401"
echo "ok: no video without a login"

video() { curl -sS -L --max-time 15 -b "auth_token=$token" "$@"; }

# The first viewer makes the media server contact the camera, which takes a moment.
for attempt in $(seq 1 20); do
  playlist=$(video "$stream/index.m3u8" || true)
  case "$playlist" in *'#EXT-X-STREAM-INF'*) break ;; esac
  [[ "$attempt" == 20 ]] && fail "no playlist: $playlist"
  sleep 2
done
echo "ok: the media server sends a playlist"

variant=$(printf '%s\n' "$playlist" | tr -d '\r' | grep -v '^#' | grep . | head -n 1)
for attempt in $(seq 1 15); do
  segment=$(video "$stream/$variant" | tr -d '\r' | grep -E '^[^#].*\.(mp4|m4s|ts)' | tail -n 1 || true)
  [[ -n "$segment" ]] && break
  [[ "$attempt" == 15 ]] && fail "the playlist lists no video"
  sleep 1
done
size=$(video -o /dev/null -w '%{size_download}' "$stream/$segment")
[[ "$size" -gt 1000 ]] || fail "a video segment has only $size bytes"
echo "ok: a video segment arrives ($size bytes)"
