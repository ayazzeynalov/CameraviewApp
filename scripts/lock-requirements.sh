#!/usr/bin/env bash
# Writes the exact versions and checksums of all Python packages after a change in
# backend/requirements.in or requirements-dev.in. It runs in Linux, like the image does:
# on macOS, packages that only Linux needs would be missing.
# Usage: scripts/lock-requirements.sh [--upgrade]
set -euo pipefail
cd "$(dirname "$0")/../backend"

docker run --rm -v "$PWD:/src" -w /src -e CUSTOM_COMPILE_COMMAND=scripts/lock-requirements.sh python:3.12-slim sh -euc '
  pip install --quiet --root-user-action=ignore --disable-pip-version-check --only-binary :all: pip-tools==7.7.0
  for name in requirements requirements-dev; do
    pip-compile --quiet --generate-hashes --strip-extras --allow-unsafe --output-file "$name.txt" "$@" "$name.in"
  done' sh "$@"
