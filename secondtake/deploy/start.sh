#!/bin/sh
# Container entrypoint: Second Take server. The text model is a remote API (MODEL_API_KEY); no local LLM.
mkdir -p "${HOME:-/tmp}/.config"  # 3DMMEx creates ~/.config/3DMMEx without parents
[ -n "${MODEL_API_KEY:-}" ] || echo "WARNING: MODEL_API_KEY is not set; takes will fail until it is" >&2
cd /app && exec python3 -m secondtake.server
