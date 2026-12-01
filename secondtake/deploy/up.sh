#!/usr/bin/env bash
# One command on a Linux host (x86_64 or arm64) with Docker: build the image from this checkout, (re)start
# the container with a restart policy, and wait until /healthz reports ready.
#   secondtake/deploy/up.sh [port]        default port 8080
set -euo pipefail
PORT="${1:-8080}"; ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
docker build -f "$ROOT/secondtake/deploy/Dockerfile" -t secondtake "$ROOT"
docker rm -f secondtake >/dev/null 2>&1 || true
t0=$(date +%s)
docker run -d --name secondtake --restart unless-stopped -p "$PORT:7860" --memory 6g secondtake >/dev/null
for i in $(seq 1 300); do
  if curl -fsS "http://localhost:$PORT/healthz" >/dev/null 2>&1; then
    echo "ready on http://localhost:$PORT after $(( $(date +%s) - t0 )) s"; curl -fsS "http://localhost:$PORT/healthz"; echo; exit 0
  fi
  sleep 1
done
echo "not ready after 300 s"; docker logs --tail 40 secondtake; exit 1
