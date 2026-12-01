#!/usr/bin/env bash
# For each variant (one studio resource removed, then all removed): native edit+save and reopen+render on our own
# scene; first ERS::Push (first error raised) with its call stack from gdb. Output: markdown + details.
set -uo pipefail
DIST="$(realpath "$1")"; SRC="$(realpath "$2")"; OUT="$(mkdir -p "$3" && realpath "$3")"
export SECONDTAKE_FONT_FALLBACK=1
FILES=$(cd "$DIST/Microsoft Kids/3D Movie Maker" && ls *.chk *.3th)
OPS="move:0:0:2:-1:0:0:-4;wait:0:0:13:14"
variant() { # $1 name, $2.. files to remove
  local name="$1"; shift; local d="/tmp/nsv/$name"; mkdir -p /tmp/nsv; rm -rf "$d"; cp -a "$DIST" "$d" || { echo "copy failed"; return; }
  for f in "$@"; do rm -f "$d/Microsoft Kids/3D Movie Maker/$f"; done
  local w="$OUT/$name"; mkdir -p "$w"
  SECONDTAKE_EDIT="$OPS" SECONDTAKE_OUT="$w/take.3mm" timeout 120 xvfb-run -a "$d/3dmovie" -A "$SRC" > "$w/edit.log" 2>&1; local e=$?
  local r=skip fr=0
  if [ -s "$w/take.3mm" ]; then
    mkdir -p "$w/frames"; (cd "$w/frames" && SECONDTAKE_DUMP_FRAMES=1 timeout 120 xvfb-run -a "$d/3dmovie" -A "$w/take.3mm" > "$w/render.log" 2>&1); r=$?
    fr=$(ls "$w/frames" | wc -l)
  fi
  # first error raised during the edit run, with stack
  SECONDTAKE_EDIT="$OPS" SECONDTAKE_OUT=/tmp/nsv-gdb.3mm timeout 180 xvfb-run -a gdb -batch -ex "set pagination off" \
    -ex "rbreak ^ERS::Push" -ex run -ex "bt 14" -ex kill --args "$d/3dmovie" -A "$SRC" > "$w/gdb.log" 2>&1
  local erc=$(grep -m1 -oE "ERS::Push \(this=0x[0-9a-f]+, erc=[0-9]+" "$w/gdb.log" | grep -oE "erc=[0-9]+" || echo "-")
  local where=$(grep -E "^#[1-9] " "$w/gdb.log" | grep -vE "ERS::|APP::_FGenericError|PushErc" | head -3 | sed -E 's/^#[0-9]+ +(0x[0-9a-f]+ in )?//; s/ \(.*\) at /@/; s#/home/runner/work/[^ ]*/kiro-3DMMEx/##' | tr '\n' ';')
  local generr=$(grep -m1 -oE "_FGenericError[^)]*\"[^\"]+\"" "$w/edit.log" "$w/gdb.log" | head -1)
  local warn=$(grep -m1 -aE "\.cpp\([0-9]+\):" "$w/edit.log" | grep -vE "InstallDirectory|mididev2|GLSC" | head -1 | sed 's#/home/runner/work/[^ ]*/kiro-3DMMEx/##')
  printf '| %s | %s | %s | %s | %s | %s |\n' "$name" "$e" "$r" "$fr" "$erc" "${where:-—}" >> "$OUT/table.md"
  echo "$name: edit=$e render=$r frames=$fr erc=$erc where=$where warn=$warn" >> "$OUT/details.txt"
}
echo "| variant | edit exit | render exit | frames | first erc | first raising frames |" > "$OUT/table.md"
echo "|---|---|---|---|---|---|" >> "$OUT/table.md"
variant baseline
for f in $FILES; do variant "no-$f" "$f"; done
variant no-all-chk $(cd "$DIST/Microsoft Kids/3D Movie Maker" && ls *.chk)
variant no-all-3th $(cd "$DIST/Microsoft Kids/3D Movie Maker" && ls *.3th)
variant no-all $FILES
# Headless mode: full pipeline (content build, new movie, edit, reopen + track, render) without studio resources.
headless() { # $1 name, $2.. files to remove
  local name="$1"; shift; local d="/tmp/nsv/$name"; rm -rf "$d"; cp -a "$DIST" "$d" || return
  for f in "$@"; do rm -f "$d/Microsoft Kids/3D Movie Maker/$f"; done
  rm -f "$d/Microsoft Kids/EXPANSIONS/secondtake.3cn"
  local w="$OUT/$name"; mkdir -p "$w/frames"; export SECONDTAKE_HEADLESS=1
  local spec; spec="$(python3 -c 'import json;print(json.load(open("secondtake/scenes/own_column.json"))["movie_spec"])')"
  SECONDTAKE_BUILD="$d/Microsoft Kids/EXPANSIONS/secondtake.3cn" timeout 120 xvfb-run -a "$d/3dmovie" -A /tmp/none.3mm > "$w/build.log" 2>&1; local b=$?
  SECONDTAKE_NEW="$spec" SECONDTAKE_OUT="$w/front.3mm" timeout 120 xvfb-run -a "$d/3dmovie" -A /tmp/none.3mm > "$w/new.log" 2>&1; local n=$?
  SECONDTAKE_EDIT="$OPS" SECONDTAKE_OUT="$w/take.3mm" timeout 120 xvfb-run -a "$d/3dmovie" -A "$w/front.3mm" > "$w/edit.log" 2>&1; local e=$?
  SECONDTAKE_DUMP_EVENTS="$w/events.txt" SECONDTAKE_TRACK=0:0 timeout 120 xvfb-run -a "$d/3dmovie" -A "$w/take.3mm" > "$w/dump.log" 2>&1; local u=$?
  (cd "$w/frames" && SECONDTAKE_DUMP_FRAMES=1 timeout 120 xvfb-run -a "$d/3dmovie" -A "$w/take.3mm" > "$w/render.log" 2>&1); local r=$?
  unset SECONDTAKE_HEADLESS
  local fr=$(ls "$w/frames" | wc -l)
  echo "| $name | build $b, new $n, edit $e, reopen $u, render $r | $fr frames |" >> "$OUT/headless.md"
  grep -aE "secondtake|Assert|erc=" "$w"/*.log | grep -vE "ALSA" | sed "s#^#$name: #" | head -20 >> "$OUT/details.txt"
  # first error raised in the build step (if any), with stack
  SECONDTAKE_HEADLESS=1 SECONDTAKE_BUILD=/tmp/nsv-hb.3cn timeout 180 xvfb-run -a gdb -batch -ex "set pagination off" \
    -ex "rbreak ^ERS::Push" -ex run -ex "bt 14" -ex kill --args "$d/3dmovie" -A /tmp/none.3mm > "$w/gdb.log" 2>&1
}
CHK7=$(cd "$DIST/Microsoft Kids/3D Movie Maker" && ls *.chk | grep -v '^3dmovie.chk$')
TH=$(cd "$DIST/Microsoft Kids/3D Movie Maker" && ls *.3th)
echo "| headless variant | steps (exit codes) | render |" > "$OUT/headless.md"; echo "|---|---|---|" >> "$OUT/headless.md"
headless headless-full
headless headless-no-studio-chk-no-3th $CHK7 $TH
headless headless-no-all $FILES
# same frames as the studio playback of the same edit?
md5sum "$OUT/baseline/frames"/cel*.dib | cut -d' ' -f1 > /tmp/a.md5
md5sum "$OUT/headless-no-studio-chk-no-3th/frames"/cel*.dib 2>/dev/null | cut -d' ' -f1 > /tmp/b.md5
echo "frames identical to studio playback (baseline vs headless-no-studio-chk-no-3th): $(paste /tmp/a.md5 /tmp/b.md5 | awk '$1==$2' | wc -l) of $(wc -l < /tmp/a.md5)" | tee -a "$OUT/headless.md"
cat "$OUT/table.md"; cat "$OUT/headless.md"
