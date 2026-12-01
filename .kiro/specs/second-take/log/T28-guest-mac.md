# T28: восстановление на учебном Mac в гостевой сессии

## Проверено на этом Mac (Guest, macOS 15.6 arm64, 16 ГБ)
- Git 2.39.5 (Command Line Tools) доступен.
- Docker Desktop 4.100.1 в /Applications запускается из Guest без пароля администратора, демон готов за 10 с;
  сокет ~/.docker/run, ВМ: 10 CPU, 7,7 ГБ. admin-settings.json нет. Процесс запущен с --name=new-license —
  вероятно, окно соглашения Docker при первом запуске.
- Guest включён (GuestEnabled=1): домашний каталог стирается при выходе, вместе с образом и настройками Docker.
- Mac засыпает через 1 мин простоя (pmset sleep 1); recover.sh держит сессию бодрой через caffeinate.
- Локальная сборка образа на Mac падает: apt «Hash Sum mismatch» по HTTP (учебная сеть) — поэтому образ
  только скачивается из GHCR по HTTPS.

## Образ — publish-image, прогон 46682382272
ghcr.io/mshaim001-hue/second-take:v0.3.0@sha256:b8ddd3a761945e1ca2fbfe548a9ced3a6bb6a4bee58941d04827fddb3a68f27b
(amd64 + arm64, 5,4 ГБ). Проверка на свежем раннере, пустой кеш, `--network none`: pull 169 с (amd64) /
148 с (arm64), ready через 12–17 с, `ollama list` → qwen2.5:7b, /licenses: 3DMMEx, THIRD_PARTY, модель, Ollama;
команда с паузой 2,25 с → готово, ZIP с take.3mm и secondtake.3cn. Пакет GHCR приватный (по умолчанию).

## Модель
qwen2.5:3b — Qwen Research License (некоммерческое использование, распространение с копией лицензии и Notice).
Замена на qwen2.5:7b (Apache-2.0). Проверочный набор из 6 команд (Metal на Mac): 7b 6/6; 3b 4/6 (ложный отказ и
лишняя правка «за колонной»); 1.5b — потеря паузы. Добавлена обратная сверка: число из команды, не попавшее
ни в одно поле, — отказ вместо частичной правки.

## recover.sh
secondtake/deploy/recover.sh: Docker (поиск, запуск, ожидание) → pull закреплённого образа (при приватном
пакете — токен GHCR скрытым вводом во временный DOCKER_CONFIG) → up.sh на 127.0.0.1:8080 → /healthz →
токен туннеля из ~/.secondtake/tunnel-token или скрытый ввод → cloudflared (закреплённый digest) в контейнере
secondtake-tunnel в сети secondtake-net, --token-file → публичный /healthz из public-url.txt.
Не проверено на этом Mac: образ приватный, токена туннеля и адреса нет.
