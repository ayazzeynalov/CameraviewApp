#!/usr/bin/env bash
# Loads the locally built images into the k3d cluster and checks that they arrived.
# "k3d image import" can report success although no node received the images, and the
# pods then fail with ImagePullBackOff. See docs/troubleshooting.md, case 10.
# Usage: scripts/import-images.sh [image...]
set -euo pipefail

cluster="${CLUSTER:-cameraview}"
[[ "$#" -gt 0 ]] || set -- cameraview-backend:dev cameraview-frontend:dev cameraview-demo-camera:dev

nodes=$(docker ps --filter "label=k3d.cluster=$cluster" --format '{{.Label "k3d.role"}} {{.Names}}' |
  awk '$1 == "server" || $1 == "agent" { print $2 }')
[[ -n "$nodes" ]] || { echo "FAIL: no running nodes in cluster '$cluster'" >&2; exit 1; }

all_present() { # compares image IDs, so an older image under the same tag does not count
  local node image expected
  for image in "$@"; do
    expected=$(docker save "$image" | tar -xO manifest.json | sed -E 's/.*"Config":"(blobs\/sha256\/)?([0-9a-f]{64}).*/\2/')
    for node in $nodes; do
      docker exec "$node" crictl inspecti -o json "docker.io/library/$image" 2>/dev/null |
        grep "sha256:$expected" >/dev/null || { echo "missing: $image on $node" >&2; return 1; }
    done
  done
}

for attempt in 1 2 3; do
  k3d image import --mode direct -c "$cluster" "$@"
  if all_present "$@"; then
    echo "ok: all nodes have $*"
    exit 0
  fi
  echo "attempt $attempt did not deliver the images" >&2
done
echo "FAIL: images did not reach the cluster" >&2
exit 1
