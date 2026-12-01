#!/usr/bin/env bash
# bootstrap.sh <dist> <out>: build own content and the source movie with the engine (no boot movie), run one
# full take with a file-access logger, and copy only the engine files that were actually used into <out>/dist.
set -euo pipefail
DIST="$(realpath "$1")"; OUT="$2"; mkdir -p "$OUT"
HERE="$(dirname "$(realpath "$0")")"
EXE="$DIST/3dmovie"; CDIR="$DIST/Microsoft Kids/EXPANSIONS"; mkdir -p "$CDIR"
export SECONDTAKE_FONT_FALLBACK=1 HOME=/tmp
export SECONDTAKE_HEADLESS=1   # engine only: no shared/building/studio resources (src/studio/secondtake_headless.cpp)
mkdir -p "$HOME/.config"  # 3DMMEx creates ~/.config/3DMMEx without parents (kauai/src/fniposix.cpp:563)
BOOT=/tmp/secondtake-boot-does-not-exist.3mm   # -A with a missing file opens a blank movie
gcc -shared -fPIC -O2 -o /tmp/filetrace.so "$HERE/filetrace.c" -ldl
export ST_TRACE_LOG=/tmp/st-files.log; rm -f "$ST_TRACE_LOG"
TRACE="LD_PRELOAD=/tmp/filetrace.so"
show() { grep -E "secondtake|erc=|Assert|font|rror" "$1" | grep -vE "ALSA|jack|Jack" || true; }
SECONDTAKE_BUILD="$CDIR/secondtake.3cn" timeout 180 xvfb-run -a env $TRACE "$EXE" -A "$BOOT" > /tmp/b.log 2>&1 || { echo "build exit $?"; tail -40 /tmp/b.log; }
show /tmp/b.log; test -s "$CDIR/secondtake.3cn"
SPEC="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["movie_spec"])' "$HERE/../scenes/own_column.json")"
SECONDTAKE_NEW="$SPEC" SECONDTAKE_OUT="$OUT/front.3mm" timeout 180 xvfb-run -a env $TRACE "$EXE" -A "$BOOT" > /tmp/n.log 2>&1 || { echo "new exit $?"; tail -40 /tmp/n.log; }
show /tmp/n.log; test -s "$OUT/front.3mm"
# one full take (edit, save, reopen, render) with the logger
printf '#!/bin/sh\nLD_PRELOAD=/tmp/filetrace.so exec "%s" "$@"\n' "$EXE" > /tmp/3dmovie-traced; chmod +x /tmp/3dmovie-traced
"$HERE/../../scripts/secondtake-take.sh" /tmp/3dmovie-traced "$OUT/front.3mm" "move:0:0:2:-1:0:0:-4;wait:0:0:13:14" /tmp/st-boot-take
python3 - "$DIST" "$ST_TRACE_LOG" "$OUT/needed.txt" <<'PY'
import os, sys
dist, log, out = sys.argv[1:]
opened, checked = {"3dmovie"}, set()
for line in open(log, errors="replace"):
    kind, _, p = line.rstrip("\n").partition(" ")
    p = os.path.normpath(p)
    if p.startswith(dist + "/") and os.path.isfile(p):
        rel = os.path.relpath(p, dist)
        (opened if kind in ("open", "open64", "openat", "fopen", "fopen64") else checked).add(rel)
open(out, "w").write("\n".join(sorted(opened)) + "\n")
open(out.replace("needed", "checked-only"), "w").write("\n".join(sorted(checked - opened)) + "\n")
PY
mkdir -p "$OUT/dist"
# directory skeleton without files (the engine requires e.g. "Microsoft Kids/Users" to exist)
(cd "$DIST" && find . -type d -exec mkdir -p "$OUT/dist/{}" \;)
(cd "$DIST" && while IFS= read -r f; do mkdir -p "$OUT/dist/$(dirname "$f")"; cp -p "$f" "$OUT/dist/$f"; done < "$OUT/needed.txt")
echo "== engine files opened by the full pipeline ($(wc -l < "$OUT/needed.txt")); stat/access only, not copied: $(wc -l < "$OUT/checked-only.txt")"; (cd "$OUT/dist" && find . -type f -printf '%s\t%p\n' | sort -k2)
echo "== all installed files: $(find "$DIST" -type f | wc -l), $(du -sh "$DIST" | cut -f1); kept: $(du -sh "$OUT/dist" | cut -f1)"
ldd "$EXE" | awk '{print $1}' | sort > "$OUT/libs.txt"
