#!/usr/bin/env python3
"""One live Muse Image edit (T10 poster path) on a synthetic 160x120 frame. Prints status only: no key, no image bytes.
Reads MODEL_API_KEY from the environment or ./.env.   python3 scripts/secondtake-live-smoke-image.py"""
import os, struct, sys, time, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if not os.environ.get("MODEL_API_KEY") and Path(".env").exists():
    for line in Path(".env").read_text().splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "MODEL_API_KEY" and v.strip():
            os.environ["MODEL_API_KEY"] = v.strip().strip("'\"")
from secondtake import nlu, post


def png(w=160, h=120):
    rows = b""
    for y in range(h):
        rows += b"\0" + b"".join((bytes((60, 60, 90)) if not (60 < x < 100 and 50 < y < 90) else bytes((200, 60, 60))) for x in range(w))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


print("key set:", bool(nlu.api_key()), "| image model:", post.image_model(), "| base:", nlu.api_base())
t = time.time()
try:
    blob, ext = post.muse_image_edit(png())
except RuntimeError as e:
    print(f"Image API: FAIL after {time.time() - t:.1f}s ->", e); sys.exit(1)
print(f"Image API: ok in {time.time() - t:.1f}s, {len(blob)} bytes, format {ext}")
