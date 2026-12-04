#!/usr/bin/env bash
# Start Second Take on a host with Docker and wait until /healthz reports ready.
#   secondtake/deploy/up.sh [port]                      build the image from this checkout
#   SECONDTAKE_IMAGE=<ref> secondtake/deploy/up.sh      pull a prebuilt image instead (see image.lock)
#   SECONDTAKE_PULL=never                               never contact a registry (image must be loaded)
#   MODEL_API_KEY=...                                   required for takes; passed to the container by name
#   MODEL_API_BASE, MUSE_IMAGE_MODEL, SECONDTAKE_RENDER_MAX_CALLS   optional, passed through when set
# The app port is bound to 127.0.0.1 only; the container joins the docker network "secondtake-net" so a
# tunnel container can reach it as http://secondtake:7860. Re-running replaces the container (no duplicates).
set -euo pipefail
PORT="${1:-8080}"; ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DOCKER="${DOCKER:-docker}"
PULL="${SECONDTAKE_PULL:-missing}"
if [ -n "${SECONDTAKE_IMAGE:-}" ]; then
  IMAGE="$SECONDTAKE_IMAGE"
  if ! "$DOCKER" image inspect "$IMAGE" >/dev/null 2>&1; then
    [ "$PULL" = never ] && { echo "image $IMAGE is not loaded and pulling is disabled"; exit 1; }
    "$DOCKER" pull "$IMAGE"
  fi
else
  IMAGE=secondtake
  "$DOCKER" build -f "$ROOT/secondtake/deploy/Dockerfile" -t "$IMAGE" "$ROOT"
fi
"$DOCKER" network inspect secondtake-net >/dev/null 2>&1 || "$DOCKER" network create secondtake-net >/dev/null
"$DOCKER" rm -f secondtake >/dev/null 2>&1 || true
t0=$(date +%s)
RUNARGS=()
for v in MODEL_API_KEY MODEL_API_BASE MUSE_IMAGE_MODEL SECONDTAKE_RENDER_MAX_CALLS; do
  [ -n "${!v:-}" ] && RUNARGS+=(-e "$v")   # name only: the value is not placed on the command line
done
"$DOCKER" run -d --pull "$PULL" --name secondtake --network secondtake-net --restart unless-stopped \
  -p "127.0.0.1:$PORT:7860" ${RUNARGS[@]+"${RUNARGS[@]}"} "$IMAGE" >/dev/null
# Docker Desktop on macOS accepts TCP on the published port before the app listens; without -m curl hangs.
for i in $(seq 1 300); do
  if curl -fsS -m 3 "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then
    echo "ready on http://127.0.0.1:$PORT after $(( $(date +%s) - t0 )) s"; curl -fsS -m 3 "http://127.0.0.1:$PORT/healthz"; echo; exit 0
  fi
  sleep 1
done
echo "not ready after 300 s"; "$DOCKER" logs --tail 40 secondtake; exit 1
