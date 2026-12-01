#!/usr/bin/env bash
# Start Second Take on a host with Docker and wait until /healthz reports ready.
#   secondtake/deploy/up.sh [port]                      build the image from this checkout
#   SECONDTAKE_IMAGE=<ref> secondtake/deploy/up.sh      pull a prebuilt image instead (see image.lock)
# The app port is bound to 127.0.0.1 only; the container joins the docker network "secondtake-net" so a
# tunnel container can reach it as http://secondtake:7860. Re-running replaces the container (no duplicates).
set -euo pipefail
PORT="${1:-8080}"; ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DOCKER="${DOCKER:-docker}"
if [ -n "${SECONDTAKE_IMAGE:-}" ]; then
  IMAGE="$SECONDTAKE_IMAGE"
  "$DOCKER" image inspect "$IMAGE" >/dev/null 2>&1 || "$DOCKER" pull "$IMAGE"
else
  IMAGE=secondtake
  "$DOCKER" build -f "$ROOT/secondtake/deploy/Dockerfile" -t "$IMAGE" "$ROOT"
fi
"$DOCKER" network inspect secondtake-net >/dev/null 2>&1 || "$DOCKER" network create secondtake-net >/dev/null
"$DOCKER" rm -f secondtake >/dev/null 2>&1 || true
t0=$(date +%s)
"$DOCKER" run -d --name secondtake --network secondtake-net --restart unless-stopped \
  -p "127.0.0.1:$PORT:7860" --memory 6g "$IMAGE" >/dev/null
for i in $(seq 1 300); do
  if curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then
    echo "ready on http://127.0.0.1:$PORT after $(( $(date +%s) - t0 )) s"; curl -fsS "http://127.0.0.1:$PORT/healthz"; echo; exit 0
  fi
  sleep 1
done
echo "not ready after 300 s"; "$DOCKER" logs --tail 40 secondtake; exit 1
