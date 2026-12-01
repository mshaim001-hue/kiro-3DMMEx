#!/usr/bin/env bash
# Prepare the offline recovery bundle (run on a machine with gh access to this repository).
#   bash secondtake/deploy/make-usb.sh <dest-dir> <usb-bundle run id> [already downloaded artifact .zip]
# Result: <dest-dir>/second-take/{images/,repo/,README.txt}. Copy that folder to the USB stick, e.g.
#   cp -R <dest-dir>/second-take /Volumes/<USB>/
# The bundle contains no tokens. The images are the private GHCR package: keep the stick private too.
set -euo pipefail
DEST="${1:?dest dir}"; RUN="${2:?usb-bundle run id}"; ZIP="${3:-}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; B="$DEST/second-take"; REPO=mshaim001-hue/kiro-3DMMEx
rm -rf "$B"; mkdir -p "$B/images"
if [ -z "$ZIP" ]; then
  # gh run download stalls on slow links for multi-GB artifacts; use curl with resume.
  AID=$(gh api "repos/$REPO/actions/runs/$RUN/artifacts" -q '.artifacts[]|select(.name=="usb-images-arm64")|.id')
  WANT=$(gh api "repos/$REPO/actions/artifacts/$AID" -q .size_in_bytes)
  ZIP="$DEST/usb-images-arm64.zip"
  while [ "$(stat -f %z "$ZIP" 2>/dev/null || stat -c %s "$ZIP" 2>/dev/null || echo 0)" -lt "$WANT" ]; do
    H=$(mktemp); chmod 600 "$H"; printf 'Authorization: Bearer %s\n' "$(gh auth token)" > "$H"   # not on the command line
    URL=$(curl -sS -o /dev/null -w '%{redirect_url}' -H @"$H" "https://api.github.com/repos/$REPO/actions/artifacts/$AID/zip"); rm -f "$H"
    curl -sS -L --retry 5 -C - -o "$ZIP" "$URL" || sleep 5   # the signed URL expires; loop resumes with a new one
  done
fi
unzip -q -o "$ZIP" -d "$B/images"
(cd "$B/images" && shasum -a 256 -c --quiet SHA256SUMS) && echo "checksums OK"
# model for the host Ollama (Metal): manifest + blobs of the model pinned in the Dockerfile
MODEL="$(grep -oE 'qwen[0-9.]+:[0-9a-z.]+' "$ROOT/secondtake/deploy/Dockerfile" | head -1)"
SRC="${OLLAMA_MODELS:-$HOME/.ollama/models}"; MREL="manifests/registry.ollama.ai/library/${MODEL%%:*}/${MODEL##*:}"
[ -s "$SRC/$MREL" ] || ollama pull "$MODEL"
mkdir -p "$B/ollama-models/$(dirname "$MREL")" "$B/ollama-models/blobs"; cp "$SRC/$MREL" "$B/ollama-models/$MREL"
for d in $(python3 -c "import json,sys;m=json.load(open(sys.argv[1]));print(' '.join(l['digest'] for l in [m['config']]+m['layers']))" "$SRC/$MREL"); do
  f="$SRC/blobs/${d/:/-}"
  if [ "$(stat -f %z "$f" 2>/dev/null || stat -c %s "$f")" -gt 1992294400 ]; then   # FAT32: < 4 GB per file
    split -b 1900m -d -a 2 "$f" "$B/ollama-models/blobs/${d/:/-}.part"
  else
    cp "$f" "$B/ollama-models/blobs/"
  fi
done
echo "model $MODEL copied ($(du -sh "$B/ollama-models" | cut -f1))"
git clone -q --no-hardlinks "$ROOT" "$B/repo"
git -C "$B/repo" remote set-url origin https://github.com/mshaim001-hue/kiro-3DMMEx.git
cat > "$B/README.txt" <<'TXT'
Second Take: офлайн-восстановление на Mac (Apple Silicon)

Нужно: Docker Desktop в /Applications. Сеть нужна только для публичного туннеля.
Образы и модель загружаются с флешки, без GHCR, без сборки и без скачивания модели.

В Терминале (замените USB на имя флешки):

bash /Volumes/USB/second-take/repo/secondtake/deploy/recover.sh --from-usb /Volumes/USB/second-take

Скрипт проверит контрольные суммы, выполнит docker load, запустит приложение и проверит
http://127.0.0.1:8080/healthz, затем спросит токен Cloudflare Tunnel (ввод скрыт) и проверит HTTPS.
Токен сохраняется только в ~/.secondtake/tunnel-token на этом Mac, не на флешке.
Только локальная проверка, без туннеля: добавьте --local-only.
TXT
echo "bundle: $B ($(du -sh "$B" | cut -f1))"
echo "copy:   cp -R \"$B\" /Volumes/<USB>/"
