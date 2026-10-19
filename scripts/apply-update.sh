#!/usr/bin/env sh
# Unpack update.zip over the project and rebuild Docker.
# .env, data/, logs/ are not in the archive - they are kept.
#
# Usage on host (from project root):
#   sh scripts/apply-update.sh
#   sh scripts/apply-update.sh /path/to/update.zip

set -e

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ZIP="${1:-$ROOT/update.zip}"
if [ ! -f "$ZIP" ]; then
  echo "File not found: $ZIP" >&2
  exit 1
fi

echo "Unpacking $ZIP -> $ROOT"
unzip -o "$ZIP" -d "$ROOT"

if [ -f "$ROOT/docker-compose.yaml" ] || [ -f "$ROOT/docker-compose.yml" ]; then
  echo "Rebuilding container..."
  if command -v docker >/dev/null 2>&1; then
    docker compose up -d --build
  else
    echo "docker not found - files updated, restart the bot yourself." >&2
  fi
else
  echo "docker-compose not found - files updated."
fi

echo "Done."