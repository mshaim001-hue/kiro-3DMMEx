#!/usr/bin/env bash
# Second Take: restore the public demo on a Mac from a fresh clone (Guest session, nothing cached).
#   git clone https://github.com/mshaim001-hue/kiro-3DMMEx.git
#   cd kiro-3DMMEx
#   bash secondtake/deploy/recover.sh
# Offline, from a USB bundle (secondtake/deploy/make-usb.sh): no registry, no build (the text model is the Meta API, so the
# network is still needed for takes):
#   bash /Volumes/<USB>/second-take/repo/secondtake/deploy/recover.sh --from-usb /Volumes/<USB>/second-take
# Options: --local-only  stop after the local /healthz (no tunnel)
#          --quick-tunnel  no domain: cloudflared Quick Tunnel (random https://*.trycloudflare.com, no token, not stable:
#                        the address changes on every run and the tunnel dies with the container)
#          --build       build the image from this checkout instead of pulling the pinned one (image.lock). Use it while
#                        image.lock points to an image older than this branch (v0.3.0 still bundles Ollama).
#
# 1. Docker Desktop: find it, start it if needed, wait for the daemon.
# 2. Pull the pinned image (secondtake/deploy/image.lock), start the app on 127.0.0.1:8080 via up.sh,
#    wait for /healthz (engine ready + MODEL_API_KEY configured).
#    The Meta API key comes from $MODEL_API_KEY or ~/.secondtake/model-api-key (mode 600), otherwise asked with hidden
#    input; it is passed to the container by variable name, never printed or put on a command line.
#    To rotate the key: docker rm -f secondtake, update the file, re-run.
# 3. Tunnel token: read from $SECONDTAKE_TOKEN_FILE or ~/.secondtake/tunnel-token, otherwise asked with hidden
#    input. It is written only to that file (mode 600) and passed to cloudflared as --token-file; it is never
#    printed, put on a command line, or stored in shell history.
# 4. Start cloudflared (container "secondtake-tunnel") for the existing named tunnel and check the public
#    /healthz at the address in secondtake/deploy/public-url.txt.
# Re-running replaces the two fixed-name containers; it never creates duplicates.
set -uo pipefail
USB=""; LOCAL_ONLY=0; BUILD=0; QUICK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --from-usb) USB="${2:-}"; shift 2 || { echo "--from-usb <путь>"; exit 2; } ;;
    --local-only) LOCAL_ONLY=1; shift ;;
    --build) BUILD=1; shift ;;
    --quick-tunnel) QUICK=1; shift ;;
    *) echo "неизвестный параметр: $1 (есть --from-usb <путь>, --local-only, --build, --quick-tunnel)"; exit 2 ;;
  esac
done
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STATE="$HOME/.secondtake"; LOGDIR="$HOME/Library/Logs/SecondTake"
mkdir -p "$LOGDIR"; install -d -m 700 "$STATE"
LOG="$LOGDIR/recover-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
T0=$(date +%s)
step() { echo "[$(( $(date +%s) - T0 ))s] $*"; }
fail() { echo "ОШИБКА: $*"; echo "Лог: $LOG"; exit 1; }

IMAGE="$(grep -vE '^\s*(#|$)' "$ROOT/secondtake/deploy/image.lock" | head -1)"
URL="$(grep -vE '^\s*(#|$)' "$ROOT/secondtake/deploy/public-url.txt" | head -1)"
CLOUDFLARED="$(grep -vE '^\s*(#|$)' "$ROOT/secondtake/deploy/cloudflared.lock" | head -1)"
[ -n "$IMAGE" ] || fail "нет образа в secondtake/deploy/image.lock"
if [ -n "$USB" ]; then
  USB="$(cd "$USB" 2>/dev/null && pwd)" || { echo "нет каталога USB"; exit 2; }
  [ -s "$USB/images/IMAGES.tsv" ] || { echo "в $USB нет images/IMAGES.tsv (подготовьте make-usb.sh)"; exit 2; }
  IMAGE="$(awk -F'\t' '$1 ~ /^second-take/ {print $2}' "$USB/images/IMAGES.tsv")"
  CLOUDFLARED="$(awk -F'\t' '$1 ~ /^cloudflared/ {print $2}' "$USB/images/IMAGES.tsv")"
fi

# --- 1. Docker -------------------------------------------------------------------------------------------
step "Docker"
if ! command -v docker >/dev/null 2>&1; then
  if [ -x /Applications/Docker.app/Contents/Resources/bin/docker ]; then
    export PATH="/Applications/Docker.app/Contents/Resources/bin:$HOME/.docker/bin:$PATH"
  else
    fail "Docker Desktop не установлен. Администратор должен установить /Applications/Docker.app (см. secondtake/deploy/MAC.md)."
  fi
fi
if ! docker info >/dev/null 2>&1; then
  step "запускаю Docker Desktop"
  open -a Docker || fail "не удалось запустить Docker Desktop"
  for i in $(seq 1 90); do docker info >/dev/null 2>&1 && break; sleep 2; done
  docker info >/dev/null 2>&1 || fail "Docker не ответил за 180 с. Откройте Docker Desktop: возможно, нужно принять соглашение в его окне."
fi
step "Docker готов: $(docker info --format '{{.ServerVersion}} {{.Architecture}}, память {{.MemTotal}}')"
# keep the Mac awake for the rest of the session (the demo stops when the Mac sleeps)
command -v caffeinate >/dev/null && { pgrep -fx "caffeinate -dims" >/dev/null || (nohup caffeinate -dims >/dev/null 2>&1 &); }

# --- 2. Image and app ------------------------------------------------------------------------------------
step "образ $IMAGE"
if [ -n "$USB" ]; then
  # offline: load from the bundle; never pull, never build
  # Image identity that does not depend on the image store (classic vs containerd): hash of the layer diff IDs.
  # Archive integrity itself is checked with SHA256SUMS computed where the archive was made.
  layers() { docker image inspect -f '{{json .RootFS.Layers}}' "$1" 2>/dev/null | shasum -a 256 | cut -c1-64; }
  while IFS=$'\t' read -r stem ref id lh; do
    if docker image inspect "$ref" >/dev/null 2>&1 && [ -n "${lh:-}" ] && [ "$(layers "$ref")" = "$lh" ]; then
      step "$ref уже загружен"; continue
    fi
    step "проверяю контрольные суммы $stem"
    (cd "$USB/images" && grep " $stem.tar.part" SHA256SUMS | shasum -a 256 -c --quiet -) || fail "архив $stem повреждён"
    step "docker load $stem"
    cat "$USB/images/$stem.tar.part"* | docker load -q >/dev/null || fail "docker load $stem"
    docker image inspect "$ref" >/dev/null 2>&1 || fail "после загрузки нет $ref"
    if [ -n "${lh:-}" ] && [ "$(layers "$ref")" != "$lh" ]; then fail "слои $ref не совпадают с комплектом"; fi
    step "загружен $ref (слои $(layers "$ref" | cut -c1-12))"
  done < "$USB/images/IMAGES.tsv"
  export SECONDTAKE_PULL=never
elif [ "$BUILD" = 1 ]; then
  step "--build: образ соберётся из этого каталога (первый раз ~5-10 минут)"
elif ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  if ! docker pull -q "$IMAGE" >/dev/null 2>"$STATE/pull.err"; then
    if grep -qiE "denied|unauthorized|authentication" "$STATE/pull.err"; then
      echo "Образ приватный. Нужен GitHub-токен с правом read:packages (https://github.com/settings/tokens)."
      read -rsp "Вставьте токен GHCR (ввод скрыт): " GHTOK; echo
      TMPCFG="$(mktemp -d)"; printf '{}' > "$TMPCFG/config.json"   # temporary config: no keychain, deleted below
      printf '%s' "$GHTOK" | DOCKER_CONFIG="$TMPCFG" docker login ghcr.io -u mshaim001-hue --password-stdin >/dev/null \
        || { rm -rf "$TMPCFG"; unset GHTOK; fail "вход в ghcr.io не удался"; }
      unset GHTOK
      DOCKER_CONFIG="$TMPCFG" docker pull -q "$IMAGE" >/dev/null; rc=$?; rm -rf "$TMPCFG"
      [ $rc -eq 0 ] || fail "не удалось скачать образ"
    else
      cat "$STATE/pull.err"; fail "не удалось скачать образ"
    fi
  fi
fi
[ "$BUILD" = 1 ] && step "образ будет собран up.sh" || step "образ скачан"
# --- 2b. Meta API key (no local LLM) ---------------------------------------------------------------------
KEYFILE="${SECONDTAKE_KEY_FILE:-$STATE/model-api-key}"
if [ -z "${MODEL_API_KEY:-}" ] && [ -s "$KEYFILE" ]; then MODEL_API_KEY="$(cat "$KEYFILE")"; fi
if [ -z "${MODEL_API_KEY:-}" ]; then
  [ -t 0 ] || fail "нет MODEL_API_KEY и нет терминала для скрытого ввода; задайте переменную или $KEYFILE"
  read -rsp "Вставьте ключ Meta API (MODEL_API_KEY, ввод скрыт): " MODEL_API_KEY; echo
  [ -n "$MODEL_API_KEY" ] || fail "пустой ключ"
  ( umask 177; printf '%s' "$MODEL_API_KEY" > "$KEYFILE" )
  step "ключ сохранён в $KEYFILE (права 600, вне репозитория)"
fi
export MODEL_API_KEY
running="$(docker inspect -f '{{.State.Running}} {{.Image}}' secondtake 2>/dev/null || true)"
want="$(docker image inspect -f '{{.Id}}' "$IMAGE" 2>/dev/null || true)"
if [ "$BUILD" = 1 ]; then
  bash "$ROOT/secondtake/deploy/up.sh" 8080 || fail "сборка или запуск не удались (docker logs secondtake)"
elif [ "$running" = "true $want" ] && curl -fsS -m 5 http://127.0.0.1:8080/healthz 2>/dev/null | grep -q '"ready": true'; then
  step "приложение уже работает с этим образом"
else
  SECONDTAKE_IMAGE="$IMAGE" bash "$ROOT/secondtake/deploy/up.sh" 8080 || fail "приложение не поднялось (docker logs secondtake)"
fi
step "локально: $(curl -fsS -m 5 http://127.0.0.1:8080/healthz)"
if [ "$LOCAL_ONLY" = 1 ]; then
  step "--local-only: туннель не запускаю"; echo "Время: $(( $(date +%s) - T0 )) с; лог: $LOG"; exit 0
fi

# --- 3q. Quick Tunnel (no domain, no token) --------------------------------------------------------------
if [ "$QUICK" = 1 ]; then
  step "Quick Tunnel (cloudflared, без домена и токена)"
  docker rm -f secondtake-tunnel >/dev/null 2>&1 || true
  docker run -d --pull "${SECONDTAKE_PULL:-missing}" --name secondtake-tunnel --restart unless-stopped --network secondtake-net \
    "$CLOUDFLARED" tunnel --no-autoupdate --url http://secondtake:7860 >/dev/null || fail "cloudflared не запустился"
  QURL=""
  for i in $(seq 1 60); do
    QURL="$(docker logs secondtake-tunnel 2>&1 | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | grep -v '^https://api\.' | head -1)"
    [ -n "$QURL" ] && break; sleep 2
  done
  [ -n "$QURL" ] || { docker logs --tail 20 secondtake-tunnel 2>&1; fail "адрес trycloudflare.com не появился в логах cloudflared"; }
  body=""
  for i in $(seq 1 60); do   # a fresh quick-tunnel hostname can take a while to resolve
    body="$(curl -fsS -m 10 "$QURL/healthz" 2>/dev/null)" && echo "$body" | grep -q '"ready": true' && break; sleep 3
  done
  echo "$body" | grep -q '"ready": true' || fail "публичный $QURL/healthz не отвечает (докер-лог: docker logs secondtake-tunnel)"
  step "ГОТОВО: $QURL/healthz → $body"
  echo "Публичный адрес для судей: $QURL"
  echo "Адрес временный: он меняется при каждом запуске и исчезает, если контейнер или Mac остановятся."
  if [ -t 0 ]; then
    read -rp "Записать адрес в secondtake/deploy/public-url.txt (потом закоммитить)? [y/N] " ANS
    case "$ANS" in y|Y) printf '%s\n' "# Quick Tunnel address of the last recover.sh --quick-tunnel run (temporary)" "$QURL" > "$ROOT/secondtake/deploy/public-url.txt"
                        step "записано в public-url.txt" ;; esac
  fi
  echo "Время: $(( $(date +%s) - T0 )) с; лог: $LOG"; exit 0
fi
# --- 3. Tunnel token -------------------------------------------------------------------------------------
TOKFILE="${SECONDTAKE_TOKEN_FILE:-$STATE/tunnel-token}"
if [ -n "$USB" ]; then
  case "$(cd "$(dirname "$TOKFILE")" 2>/dev/null && pwd)/" in "$USB"/*) fail "токен нельзя хранить на USB ($TOKFILE)";; esac
fi
if [ ! -s "$TOKFILE" ] && [ ! -t 0 ]; then
  fail "нет токена туннеля и нет терминала для скрытого ввода; запустите скрипт в Терминале"
fi
if [ ! -s "$TOKFILE" ]; then
  cat <<'TXT'
Нужен токен существующего именованного Cloudflare Tunnel:
  Cloudflare dashboard → Zero Trust → Networks → Tunnels → туннель Second Take → Configure →
  блок «Install and run connector», команда вида «cloudflared tunnel run --token eyJ...».
  Скопируйте только длинную строку после --token.
  Public hostname этого туннеля должен вести на: http://secondtake:7860
TXT
  read -rsp "Вставьте токен туннеля (ввод скрыт): " TTOK; echo
  [ ${#TTOK} -ge 100 ] || { unset TTOK; fail "строка слишком короткая для токена туннеля"; }
  ( umask 177; printf '%s' "$TTOK" > "$TOKFILE" ); unset TTOK
  step "токен сохранён в $TOKFILE (права 600, вне репозитория)"
fi
chmod 600 "$TOKFILE"

# --- 4. cloudflared --------------------------------------------------------------------------------------
step "туннель"
docker rm -f secondtake-tunnel >/dev/null 2>&1 || true
docker run -d --pull "${SECONDTAKE_PULL:-missing}" --name secondtake-tunnel --restart unless-stopped --network secondtake-net \
  -v "$TOKFILE:/etc/secondtake/tunnel-token:ro" "$CLOUDFLARED" \
  tunnel --no-autoupdate run --token-file /etc/secondtake/tunnel-token >/dev/null || fail "cloudflared не запустился"
for i in $(seq 1 60); do docker logs secondtake-tunnel 2>&1 | grep -q "Registered tunnel connection" && break; sleep 2; done
docker logs secondtake-tunnel 2>&1 | grep -q "Registered tunnel connection" \
  || { docker logs --tail 20 secondtake-tunnel 2>&1 | grep -viE "token"; fail "туннель не подключился"; }
step "туннель подключён"
if [ -z "$URL" ]; then
  step "адрес не задан в secondtake/deploy/public-url.txt — публичная проверка пропущена"
else
  for i in $(seq 1 60); do body="$(curl -fsS -m 10 "$URL/healthz" 2>/dev/null)" && echo "$body" | grep -q '"ready": true' && break; sleep 3; done
  echo "$body" | grep -q '"ready": true' || fail "публичный $URL/healthz не отвечает"
  step "ГОТОВО: $URL/healthz → $body"
fi
cat <<TXT
Время восстановления: $(( $(date +%s) - T0 )) с
Логи: $LOG
      docker logs secondtake          (приложение)
      docker logs secondtake-tunnel   (туннель)
TXT
