#!/usr/bin/env bash
# Second Take: one unattended run = edit -> save new .3mm -> reopen -> render frames -> silent MP4.
# Usage: secondtake-take.sh <exe> <source.3mm> <edit-ops|""> <outdir>
set -euo pipefail
EXE="$(realpath "$1")"; SRC="$(realpath "$2")"; OPS="$3"; OUT="$(mkdir -p "$4" && realpath "$4")"
XVFB=(xvfb-run -a -s "-screen 0 1280x960x24")
run() { set +e; timeout 300 "${XVFB[@]}" "$@" 2>&1 | grep -v "ALSA lib" ; local rc=${PIPESTATUS[0]}; set -e; return $rc; }
sha_before=$(sha256sum "$SRC" | cut -d' ' -f1)
TAKE="$SRC"
if [ -n "$OPS" ]; then
  TAKE="$OUT/take.3mm"
  SECONDTAKE_EDIT="$OPS" SECONDTAKE_OUT="$TAKE" run "$EXE" -A "$SRC"
  test -s "$TAKE"
fi
sha_after=$(sha256sum "$SRC" | cut -d' ' -f1)
[ "$sha_before" = "$sha_after" ] || { echo "SOURCE MODIFIED"; exit 3; }
echo "source sha256 unchanged: $sha_before"
# Reopen the saved file in a fresh process and dump its events.
SECONDTAKE_DUMP_EVENTS="$OUT/events.txt" run "$EXE" -A "$TAKE"
# Render: autoplay the reopened file with frame dump.
mkdir -p "$OUT/frames" && pushd "$OUT/frames" >/dev/null
SECONDTAKE_DUMP_FRAMES=1 run "$EXE" -A "$TAKE"
popd >/dev/null
n=$(ls "$OUT"/frames/cel*.dib | wc -l)
echo "frames=$n distinct=$(md5sum "$OUT"/frames/cel*.dib | cut -d' ' -f1 | sort -u | wc -l)"
ffmpeg -loglevel error -y -framerate 6 -f image2 -c:v bmp -i "$OUT/frames/cel%04d.dib" \
  -vf "scale=iw*2:ih*2:flags=neighbor" -pix_fmt yuv420p -an "$OUT/take.mp4"
ls -l "$OUT/take.mp4"
