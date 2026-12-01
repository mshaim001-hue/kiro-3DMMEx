#!/bin/sh
# Container entrypoint: local LLM + Second Take server.
mkdir -p "${HOME:-/tmp}/.config"  # 3DMMEx creates ~/.config/3DMMEx without parents
ollama serve > /tmp/ollama.log 2>&1 &
for i in $(seq 1 60); do curl -sf http://localhost:11434/api/tags >/dev/null && break; sleep 1; done
cd /app && exec python3 -m secondtake.server
