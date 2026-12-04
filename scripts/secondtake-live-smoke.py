#!/usr/bin/env python3
"""One live request to the Meta Model API with the real json_schema (2-beat cube/column script).
Reads MODEL_API_KEY from the environment or from ./.env (git-ignored). Prints status only, never the key or the body.
  python3 scripts/secondtake-live-smoke.py"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if not os.environ.get("MODEL_API_KEY") and Path(".env").exists():
    for line in Path(".env").read_text().splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "MODEL_API_KEY" and v.strip():
            os.environ["MODEL_API_KEY"] = v.strip().strip("'\"")
from secondtake import nlu
from secondtake.plan import plan_script
from secondtake.scene import load
M, CFG = load("own_column")
TEXT = "Куб идёт как обычно. Через 1 секунду он замирает на 1 секунду. Потом на 4 секунде пусть уйдёт за колонну."
print("key set:", bool(nlu.api_key()), "| model:", nlu.model_name(), "| base:", nlu.api_base())
try:
    script, raw = nlu.parse(TEXT, CFG)
except (nlu.MissingApiKey, nlu.ProviderError) as e:
    print("HTTP/provider: FAIL ->", e); sys.exit(1)
except nlu.Unsupported as e:
    print("HTTP ok; model answered, but parse refused ->", e.reason); sys.exit(2)
print("HTTP ok; valid JSON; beats:", len(script.beats), "| dropped numbers:", raw.get("_dropped_unstated_numbers"))
for i, b in enumerate(script.beats, 1):
    print(f"  beat {i}:", {k: str(v) for k, v in b.__dict__.items() if v not in (None, 0)})
try:
    print("ops:", plan_script(script, M).ops)
except Exception as e:
    print("plan_script refused:", e)
