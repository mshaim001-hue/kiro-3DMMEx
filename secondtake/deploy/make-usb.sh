#!/usr/bin/env bash
# Prepare the offline recovery bundle (run on a machine with gh access to this repository).
#   bash secondtake/deploy/make-usb.sh <dest-dir> <usb-bundle run id>
# Result: <dest-dir>/second-take/{images/,repo/,README.txt}. Copy that folder to the USB stick, e.g.
#   cp -R <dest-dir>/second-take /Volumes/<USB>/
# The bundle contains no tokens. The images are the private GHCR package: keep the stick private too.
set -euo pipefail
DEST="${1:?dest dir}"; RUN="${2:?usb-bundle run id}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; B="$DEST/second-take"
rm -rf "$B"; mkdir -p "$B"
gh run download "$RUN" -R mshaim001-hue/kiro-3DMMEx -n usb-images-arm64 -D "$B/images"
(cd "$B/images" && shasum -a 256 -c --quiet SHA256SUMS) && echo "checksums OK"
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
