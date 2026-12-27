#!/usr/bin/env bash
# Checks a running deployment from the outside: ingress, frontend, API, database.
# Usage: ADMIN_PASSWORD=... scripts/smoke-test.sh [base-url]
set -euo pipefail

base_url="${1:-http://localhost:8080}"
username="${ADMIN_USERNAME:-admin}"
: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD}"

fail() { echo "FAIL: $*" >&2; exit 1; }

login() { # prints the body, then the status code on the last line
  printf '{"username":"%s","password":"%s"}' "$username" "$1" |
    curl -sS --max-time 10 -H 'Content-Type: application/json' \
      --data-binary @- -w '\n%{http_code}' "$base_url/api/auth/login"
}

# The ingress can need a few seconds after the rollout before it routes traffic.
for attempt in $(seq 1 30); do
  code=$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' "$base_url/login" || true)
  [[ "$code" == 200 ]] && break
  [[ "$attempt" == 30 ]] && fail "frontend /login returned $code"
  sleep 2
done
echo "ok: frontend serves /login"

response=$(login "$ADMIN_PASSWORD")
[[ "${response##*$'\n'}" == 200 ]] || fail "valid login returned ${response##*$'\n'}"
case "$response" in *'"access_token":"'*) ;; *) fail "valid login returned no token" ;; esac
echo "ok: valid login returns a token"

response=$(login "definitely-wrong")
[[ "${response##*$'\n'}" == 401 ]] || fail "wrong password returned ${response##*$'\n'}, expected 401"
echo "ok: wrong password is rejected"
