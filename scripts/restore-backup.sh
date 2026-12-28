#!/usr/bin/env bash
# Replaces the database with a backup. Everything that happened after the backup is lost.
# Usage: scripts/restore-backup.sh             lists the backups
#        scripts/restore-backup.sh <name>      restores one of them
#        scripts/restore-backup.sh latest      restores the newest one
set -euo pipefail

name="${1:-}"
k() { kubectl -n cameraview "$@"; }

# A pod with the backups and the PostgreSQL tools, only for this script. It takes its
# settings from the backup job, so there is no second place that has to be kept right.
pod="restore-$RANDOM"
clean_up() {
  k delete pod "$pod" --ignore-not-found --wait=false >/dev/null
}
trap clean_up EXIT

k create job "$pod" --from=cronjob/backup --dry-run=client -o json |
  python3 -c '
import json, sys
template = json.load(sys.stdin)["spec"]["template"]
template["spec"]["containers"][0]["command"] = ["sleep", "3600"]
template["metadata"] = {"name": sys.argv[1], "namespace": "cameraview", "labels": {"app": "backup"}}
json.dump({"apiVersion": "v1", "kind": "Pod", **template}, sys.stdout)' "$pod" |
  k create -f - >/dev/null
k wait --for=condition=Ready "pod/$pod" --timeout=120s >/dev/null
k exec "$pod" -- sh -c 'for i in $(seq 1 30); do pg_isready -q && exit 0; sleep 2; done; exit 1' ||
  { echo "The database does not answer." >&2; exit 1; }

backups=$(k exec "$pod" -- sh -c 'cd /backups && ls -1 camera_monitor-*.dump 2>/dev/null | sort -r' || true)
[[ -n "$backups" ]] || { echo "There are no backups yet." >&2; exit 1; }
if [[ -z "$name" ]]; then
  echo "$backups"
  exit 0
fi
[[ "$name" == latest ]] && name=$(head -n 1 <<<"$backups")
grep -Fx -- "$name" <<<"$backups" >/dev/null || { echo "No such backup: $name" >&2; exit 1; }

echo "Restoring $name"
api_replicas=$(k get deployment backend -o jsonpath='{.spec.replicas}')
# Nothing may write while the database is replaced.
k scale deployment backend status-worker motion-detector --replicas=0 >/dev/null
restart() {
  k scale deployment backend --replicas="$api_replicas" >/dev/null
  k scale deployment status-worker motion-detector --replicas=1 >/dev/null
  clean_up
}
trap restart EXIT
k wait --for=delete pod -l 'app in (backend,status-worker,motion-detector)' --timeout=60s >/dev/null 2>&1 || true

# First into a new database. The old one stays until this has worked.
k exec "$pod" -- sh -eu -c '
  dropdb --if-exists --force restored 2>/dev/null
  createdb restored
  pg_restore --exit-on-error --no-owner --dbname=restored "/backups/$1"
  dropdb --if-exists --force before_restore 2>/dev/null' sh "$name"

# Then exchange both, in one transaction: either everything happens or nothing. Whoever
# is still connected, for example a forgotten psql, would block the renaming.
k exec -i "$pod" -- psql --quiet --output=/dev/null --dbname=postgres --single-transaction --set=ON_ERROR_STOP=1 <<'SQL'
select pg_terminate_backend(pid) from pg_stat_activity where datname = 'camera_monitor';
alter database camera_monitor rename to before_restore;
alter database restored rename to camera_monitor;
SQL

restart
trap - EXIT
k rollout status deployment/backend --timeout=120s | tail -n 1
echo "ok: restored. The previous database is still there under the name before_restore."
