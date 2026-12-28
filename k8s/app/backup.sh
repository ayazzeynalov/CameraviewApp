#!/bin/sh
# Makes a database backup and restores it once into a second database. Only a backup
# that passed this test gets its final name.
set -eu
umask 077
cd /backups

keep="${KEEP:-14}"
name="camera_monitor-$(date -u +%Y%m%d-%H%M%S).dump"
check=backup_check

clean_up() {
  rm -f -- *.part
  dropdb --if-exists --force "$check" 2>/dev/null || true
}
trap clean_up EXIT

# The network rules take a few seconds to include a new pod.
for attempt in $(seq 1 30); do
  pg_isready -q && break
  sleep 2
done

pg_dump --format=custom --file="$name.part"

dropdb --if-exists --force "$check" 2>/dev/null
createdb "$check"
pg_restore --exit-on-error --no-owner --dbname="$check" "$name.part"
users=$(psql -At -d "$check" -c "select count(*) from users")
cameras=$(psql -At -d "$check" -c "select count(*) from cameras")
# There is always at least one user, so zero means that something went wrong.
[ "$users" -gt 0 ] || { echo "The restored backup contains no users" >&2; exit 1; }

mv "$name.part" "$name"
# The names contain the time, so sorting by name is sorting by age.
ls -1 camera_monitor-*.dump | sort -r | tail -n "+$((keep + 1))" | xargs -r rm --

size=$(du -h "$name" | cut -f1)
psql -q -c "insert into activity_events (event_type, severity, message, details, created_at)
  values ('backup.created', 'info', 'Database backup created and tested', '$name, $size, $cameras cameras', now())"
echo "ok: $name ($size), restored with $users users and $cameras cameras"
