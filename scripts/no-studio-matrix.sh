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
cat "$OUT/table.md"
