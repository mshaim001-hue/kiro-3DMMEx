#!/bin/sh
# Container entrypoint: local LLM (kept loaded and warmed up) + Second Take server.
mkdir -p "${HOME:-/tmp}/.config"  # 3DMMEx creates ~/.config/3DMMEx without parents
export OLLAMA_KEEP_ALIVE=-1 OLLAMA_NUM_PARALLEL=1
ollama serve > /tmp/ollama.log 2>&1 &
for i in $(seq 1 60); do curl -sf http://localhost:11434/api/tags >/dev/null && break; sleep 1; done
# load the weights now so the first visitor does not wait for it; /healthz is served only after this
curl -sf http://localhost:11434/api/generate -d "{\"model\":\"$SECONDTAKE_LLM_MODEL\",\"prompt\":\"ok\",\"stream\":false,\"keep_alive\":-1,\"options\":{\"num_predict\":1}}" >/dev/null \
  || echo "warm-up failed" >&2
cd /app && exec python3 -m secondtake.server
