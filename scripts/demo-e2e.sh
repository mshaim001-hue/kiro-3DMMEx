#!/usr/bin/env bash
# Sends director's notes to a running Second Take server and saves each job (JSON, mp4, 3mm).
# Usage: demo-e2e.sh <base-url> <outdir> "<note>" ["<note>" ...]
# A note that starts with "{" is sent as the request body as is (the page's beat builder, {"beats": [...]}); such a take is then
# also Rendered (Pixar restyle, POST /api/render) like the page's second button.
set -euo pipefail
BASE="$1"; OUT="$2"; shift 2; mkdir -p "$OUT"; i=0
for note in "$@"; do i=$((i+1))
  id=$(curl -sf -X POST "$BASE/api/take" -H 'Content-Type: application/json' \
       -d "$(python3 -c 'import json,sys; print(sys.argv[1] if sys.argv[1].startswith("{") else json.dumps({"command": sys.argv[1]}))' "$note")" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
  t0=$(date +%s.%N); for t in $(seq 1 400); do
    curl -sf "$BASE/api/job/$id" > "$OUT/job$i.json"
    st=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$OUT/job$i.json")
    case "$st" in готово|"не применено"|ошибка) echo " client seconds: $(python3 -c "import time;print(round(time.time()-$t0,1))")"; break;; esac; sleep 1
  done
  if grep -q '"state": "done"' "$OUT/job$i.json" && [ "${note:0:1}" = "{" ]; then
    curl -sf -X POST "$BASE/api/render" -H 'Content-Type: application/json' -d "{\"id\": \"$id\"}" >/dev/null || echo " render request failed"
    for t in $(seq 1 900); do
      curl -sf "$BASE/api/job/$id" > "$OUT/job$i.json"
      us=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("pixar",{}).get("state","idle"))' "$OUT/job$i.json")
      case "$us" in done|error) echo " render: $us after $t s"; break;; esac; sleep 1
    done
  fi
  # the page's second button: build the modern version from the finished take (no new engine render), only for the hare script
  if grep -q '"state": "done"' "$OUT/job$i.json" && echo "$note" | grep -qiE 'hare|заяц'; then
    curl -sf -X POST "$BASE/api/upscale" -H 'Content-Type: application/json' -d "{\"id\": \"$id\"}" >/dev/null || echo " upscale request failed"
    for t in $(seq 1 300); do
      curl -sf "$BASE/api/job/$id" > "$OUT/job$i.json"
      us=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("upscale",{}).get("state","idle"))' "$OUT/job$i.json")
      case "$us" in done|error) echo " upscale: $us after $t s"; break;; esac; sleep 1
    done
  fi
  python3 - "$OUT/job$i.json" <<'PY'
import json, sys
j = json.load(open(sys.argv[1]))
print(f"--- {j['command']}\n status: {j['status']}")
for k in ("state", "message", "note", "upscale", "pixar", "ops", "error", "source_unchanged", "labels", "assets", "modern"):
    if k in j: print(f" {k}: {json.dumps(j[k], ensure_ascii=False)}")
if "render" in j: print(f" render: {j['render']['frames']} frames in {j['render']['seconds']} s")
if "track" in j:
    t = j["track"]; print(" track x,z: " + " ".join(f"{f}:{v[0]:g},{v[1]:g}" for f, v in sorted((int(k), v) for k, v in t.items()) if f in (1,2,12,13,14,20,22,23,27,28,30,34,39,45)))
PY
  if grep -q '"files"' "$OUT/job$i.json"; then curl -sf "$BASE/files/jobs/$id/take.mp4" -o "$OUT/job$i.mp4"; curl -sf "$BASE/files/jobs/$id/second-take.zip" -o "$OUT/job$i.zip"
    python3 - "$OUT/job$i.json" > "$OUT/.m$i" <<'PY'
import json, sys
f = json.load(open(sys.argv[1])).get("files", {})
print(f.get("modern_mp4", "-"), f.get("poster", "-"), ",".join(f.get("modern_stills", [])) or "-")
PY
    read -r m p stills < "$OUT/.m$i" || true; rm -f "$OUT/.m$i"
    if command -v ffmpeg >/dev/null; then   # stills for a visual check: retro (engine) and modern (post) at the same moment
      for t in 1.0 3.5; do ffmpeg -loglevel error -y -ss $t -i "$OUT/job$i.mp4" -frames:v 1 "$OUT/job$i-retro-$t.png" || true; done
    fi
    [ "${m:--}" != "-" ] && curl -sf "$BASE$m" -o "$OUT/job$i-modern.mp4" && command -v ffmpeg >/dev/null && for t in 1.0 3.5; do ffmpeg -loglevel error -y -ss $t -i "$OUT/job$i-modern.mp4" -frames:v 1 "$OUT/job$i-modern-$t.png" || true; done; [ "${p:--}" != "-" ] && curl -sf "$BASE$p" -o "$OUT/job$i-poster.${p##*.}"
    if [ "${stills:--}" != "-" ]; then n=1; for u in ${stills//,/ }; do n=$((n+1)); curl -sf "$BASE$u" -o "$OUT/job$i-still$n.${u##*.}" || true; done; fi; fi
done
curl -sf "$BASE/files/orig/take.mp4" -o "$OUT/orig.mp4"; curl -sf "$BASE/" -o "$OUT/index.html"; ls -l "$OUT"
