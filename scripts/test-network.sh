#!/usr/bin/env bash
# Checks from inside the pods that forbidden connections fail. That the allowed ones
# work is shown by the other tests, and by one example here: without it, a pod
# without any network would pass.
# Usage: scripts/test-network.sh
set -euo pipefail

fail() { echo "FAIL: $*" >&2; exit 1; }

# Answers "open" or "closed". Something listens at every address tested below, so a
# refused connection comes from the network policy: k3s rejects instead of staying silent.
from_python() {
  kubectl -n cameraview exec "deployment/$1" -- python -c '
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 3).close()
    print("open")
except OSError:
    print("closed")' "$2" "$3"
}
from_node() {
  kubectl -n cameraview exec "deployment/$1" -- node -e '
const socket = require("net").connect(Number(process.argv[2]), process.argv[1]);
const end = (word) => { console.log(word); process.exit(); };
socket.on("connect", () => end("open"));
socket.on("error", () => end("closed"));
setTimeout(() => end("closed"), 3000);' "$2" "$3"
}
address() { kubectl -n cameraview get service "$1" -o jsonpath='{.spec.clusterIP}'; }

postgres=$(address postgres)
grafana=$(address grafana)
prometheus=$(address prometheus)
kubernetes=$(kubectl get service kubernetes -o jsonpath='{.spec.clusterIP}')

[[ "$(from_python backend "$postgres" 5432)" == open ]] || fail "the backend cannot reach the database"
echo "ok: the backend reaches the database"

[[ "$(from_node frontend "$postgres" 5432)" == closed ]] || fail "the frontend can reach the database"
[[ "$(from_node frontend 1.1.1.1 443)" == closed ]] || fail "the frontend can reach the internet"
echo "ok: the frontend reaches neither the database nor the internet"

# What an attacker would enter as a camera address.
[[ "$(from_python backend "$grafana" 3000)" == closed ]] || fail "the backend can reach Grafana"
[[ "$(from_python backend "$prometheus" 9090)" == closed ]] || fail "the backend can reach Prometheus"
[[ "$(from_python backend "$kubernetes" 443)" == closed ]] || fail "the backend can reach the Kubernetes API"
node=$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
[[ "$(from_python backend "$node" 10250)" == closed ]] || fail "the backend can reach the kubelet"
echo "ok: the backend cannot be used to reach other services"
