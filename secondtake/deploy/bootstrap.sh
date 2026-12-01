#!/usr/bin/env bash
# bootstrap.sh <dist> <out>: build own content and the source movie with the engine (no boot movie), run one
# full take under strace, and copy only the engine files that were actually used into <out>/dist.
set -euo pipefail
DIST="$(realpath "$1")"; OUT="$2"; mkdir -p "$OUT"
EXE="$DIST/3dmovie"; CDIR="$DIST/Microsoft Kids/EXPANSIONS"; mkdir -p "$CDIR"
export SECONDTAKE_FONT_FALLBACK=1 HOME=/tmp
BOOT=/tmp/secondtake-boot-does-not-exist.3mm   # -A with a missing file opens a blank movie
run() { timeout 180 xvfb-run -a "$@" 2>&1 | grep -E "secondtake|erc=|Assert|Could not find font" || true; }
TRACE=/tmp/st-trace; rm -rf "$TRACE"; mkdir -p "$TRACE"
SECONDTAKE_BUILD="$CDIR/secondtake.3cn" xvfb-run -a strace -f -qq -e trace=%file -o "$TRACE/build" "$EXE" -A "$BOOT" > /tmp/b.log 2>&1 || true
grep -E "secondtake|erc=|Assert|font" /tmp/b.log || true
test -s "$CDIR/secondtake.3cn"
SPEC="$(python3 -c 'import json;print(json.load(open("/src/secondtake/scenes/own_column.json"))["movie_spec"])')"
SECONDTAKE_NEW="$SPEC" SECONDTAKE_OUT="$OUT/front.3mm" xvfb-run -a strace -f -qq -e trace=%file -o "$TRACE/new" \
  "$EXE" -A "$BOOT" 2>&1 | grep -E "secondtake|erc=|Assert" || true
test -s "$OUT/front.3mm"
# one full take (edit, save, reopen, render) under strace
cat > /tmp/3dmovie-traced <<SH
#!/bin/sh
exec strace -f -qq -e trace=%file -o "$TRACE/take.\$\$" "$EXE" "\$@"
SH
chmod +x /tmp/3dmovie-traced
/src/scripts/secondtake-take.sh /tmp/3dmovie-traced "$OUT/front.3mm" "move:0:0:2:-1:0:0:-4;wait:0:0:13:14" /tmp/st-boot-take
# files under DIST that were opened/stat'ed successfully
python3 - "$DIST" "$TRACE" "$OUT/needed.txt" <<'PY'
import os, re, sys
dist, trace, out = sys.argv[1:]
used = set()
for fn in os.listdir(trace):
    for line in open(os.path.join(trace, fn), errors="replace"):
        if "= -1" in line:
            continue
        for p in re.findall(r'"([^"]+)"', line):
            p = os.path.normpath(p)
            if p.startswith(dist + "/") and os.path.isfile(p):
                used.add(os.path.relpath(p, dist))
used.add("3dmovie")
open(out, "w").write("\n".join(sorted(used)) + "\n")
PY
mkdir -p "$OUT/dist"
(cd "$DIST" && while IFS= read -r f; do mkdir -p "$OUT/dist/$(dirname "$f")"; cp -p "$f" "$OUT/dist/$f"; done < "$OUT/needed.txt")
echo "== engine files used by the full pipeline ($(wc -l < "$OUT/needed.txt")):"; (cd "$OUT/dist" && find . -type f -printf '%s\t%p\n' | sort -k2)
echo "== all installed files: $(find "$DIST" -type f | wc -l), $(du -sh "$DIST" | cut -f1); kept: $(du -sh "$OUT/dist" | cut -f1)"
ldd "$EXE" | awk '{print $1}' | sort > "$OUT/libs.txt"
