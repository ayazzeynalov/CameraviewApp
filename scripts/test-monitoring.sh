#!/usr/bin/env bash
# Checks that Prometheus reaches every part of the application and that Grafana runs.
# Usage: scripts/test-monitoring.sh
set -euo pipefail

port="${PORT:-19090}"
fail() { echo "FAIL: $*" >&2; exit 1; }

kubectl -n cameraview port-forward service/prometheus "$port:9090" >/dev/null &
forward=$!
trap 'kill "$forward" 2>/dev/null || true' EXIT

query() { curl -fsS --max-time 5 -G "http://localhost:$port/api/v1/query" --data-urlencode "query=$1"; }

# Counts parts, not pods: after an update, Prometheus remembers the old pods for a while.
# New pods need a scrape or two.
for attempt in $(seq 1 30); do
  result=$(query 'count(count by (job) (up == 1))' 2>/dev/null || true)
  [[ "$result" == *'"4"]'* ]] && break
  [[ "$attempt" == 30 ]] && fail "not every target answers: $(query up || true)"
  sleep 3
done
echo "ok: Prometheus reaches the backend, the worker, the motion detector and the media server"

rules=$(curl -fsS --max-time 5 "http://localhost:$port/api/v1/rules")
[[ "$rules" == *CameraOffline* ]] || fail "the alert rules are not loaded"
echo "ok: the alert rules are loaded"

for attempt in $(seq 1 20); do
  result=$(query 'cameraview_last_camera_check_timestamp_seconds > 0' || true)
  [[ "$result" == *status-worker* ]] && break
  [[ "$attempt" == 20 ]] && fail "the status worker reports no camera checks"
  sleep 3
done
echo "ok: the status worker reports its camera checks"

# Asks the way the dashboard does. A healthy Grafana can still be unable to read data.
# The password stays inside the pod.
for attempt in $(seq 1 20); do
  result=$(kubectl -n cameraview exec deployment/grafana -- sh -c '
    login=$(printf "admin:%s" "$GF_SECURITY_ADMIN_PASSWORD" | base64 | tr -d "\n")
    wget -q -O - --header "Authorization: Basic $login" --header "Content-Type: application/json" \
      --post-data "{\"queries\":[{\"refId\":\"A\",\"datasource\":{\"uid\":\"prometheus\"},\"expr\":\"cameraview_camera_up\",\"instant\":true}],\"from\":\"now-5m\",\"to\":\"now\"}" \
      http://localhost:3000/api/ds/query' 2>&1 || true)
  [[ "$result" == *cameraview_camera_up* ]] && break
  [[ "$attempt" == 20 ]] && fail "Grafana gets no data: ${result:0:300}"
  sleep 3
done
echo "ok: Grafana shows data from Prometheus"
