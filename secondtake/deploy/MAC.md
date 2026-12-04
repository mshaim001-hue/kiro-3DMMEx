# Second Take на Mac (в том числе гостевая сессия)
**После `git pull` (образ v0.13.0: конструктор дублей (до 3 действий), Shoot, Render «как Pixar»): `bash secondtake/deploy/recover.sh --quick-tunnel`; адрес trycloudflare сменится, обновите `public-url.txt`.**
## Render (настройка)
По умолчанию перерисовывается каждый 2-й кадр дубля (23 вызова Muse Image на Render, несколько минут). Переменная `SECONDTAKE_RENDER_MAX_CALLS` (2-30) задаёт число вызовов: 12 = каждый 4-й кадр (дешевле, ступенчатее), 30 = ещё плотнее. Задать до запуска: `export SECONDTAKE_RENDER_MAX_CALLS=12` (или другое число), затем `bash secondtake/deploy/recover.sh ...`; `up.sh` передаёт её в контейнер по имени.
## Коротко: поднять демо для судей (один URL, один рендер за раз)
Состояние: `recover.sh --quick-tunnel` на Mac уже запускали (адрес в `public-url.txt`). Образ `v0.13.0` собран и проверен в CI (`publish-image`, run 47426710378, amd64 + arm64), цепочки правок на
движке и Render проверены в CI (`chain-e2e`, `demo-e2e`). На машине разработки Docker нет. Чек-лист:
1. Docker Desktop запущен (см. ниже, что настроить заранее).
2. Ключ Meta API: `export MODEL_API_KEY=...` или скрипт спросит его один раз и сохранит в `~/.secondtake/model-api-key`
   (права 600, вне репозитория; в git не попадает).
3. Токен именованного Cloudflare Tunnel: скрипт спросит и сохранит в `~/.secondtake/tunnel-token`.
4. **На учебной сети только pull, не `--build`.** Сборка на Mac тянет пакеты через apt и падает с `Hash Sum mismatch`
   (прокси сети портит пакеты). Образ уже собран в CI: `git pull`, затем `bash secondtake/deploy/recover.sh`.
   Скрипт скачает закреплённый в `image.lock` образ `v0.13.0` (пакет GHCR приватный: скрипт сам спросит GitHub-токен
   с правом `read:packages`, ввод скрыт), спросит ключ Meta и токен туннеля (скрытый ввод), поднимет приложение
   на `127.0.0.1:8080`, запустит cloudflared и проверит публичный `/healthz`.
   **Нет домена и токена Cloudflare:** `bash secondtake/deploy/recover.sh --quick-tunnel` (после того же pull образа, не `--build`).
   Он поднимает приложение, запускает cloudflared Quick Tunnel, достаёт из логов адрес `https://….trycloudflare.com`,
   проверяет его `/healthz` и печатает адрес (предложит записать в `public-url.txt`). Токен туннеля не спрашивается.
   Адрес случайный и временный: меняется при каждом запуске и пропадает, когда останавливается контейнер или Mac.
   Именованный туннель (с доменом, постоянный адрес) работает как раньше: без `--quick-tunnel`.
5. Публичный адрес записать в `secondtake/deploy/public-url.txt` (одна строка, без токенов) и закоммитить.
6. Открыть адрес: выбрать до 3 действий и секунды (например Hop 2 → Approach 2 → Hide 3) → **Shoot** (дубль движка) → **Render** (версия «как Pixar», несколько минут).
`--build` (сборка из каталога) нужен только на сети без проблем с apt, например дома.
Локальная проверка без туннеля: добавить `--local-only`. Смена ключа: `docker rm -f secondtake`, обновить файл ключа, запустить снова.

## Восстановление из сети (новая сессия или запасной Mac)

Каждая команда — на своей строке:

```bash
git clone https://github.com/mshaim001-hue/kiro-3DMMEx.git
```

```bash
cd kiro-3DMMEx
```

```bash
bash secondtake/deploy/recover.sh
```

Скрипт запускает Docker Desktop, скачивает закреплённый образ (`image.lock`; пакет GHCR приватный — скрипт
спросит GitHub-токен с правом `read:packages`, ввод скрыт), поднимает приложение на `127.0.0.1:8080`, ждёт
готовности (движок и ключ Meta API), спрашивает токен туннеля (ввод скрыт) и запускает cloudflared. В конце проверяет публичный
`/healthz` по адресу из `public-url.txt`. Повторный запуск безопасен.

## Восстановление с USB (без GHCR и без сборки; для дублей нужна сеть до Meta API)

Флешку готовят заранее на машине с доступом к репозиторию (архивы собирает workflow `usb-bundle`):

```bash
bash secondtake/deploy/make-usb.sh ~/SecondTake-USB <id прогона usb-bundle>
```

```bash
cp -R ~/SecondTake-USB/second-take /Volumes/USB/
```

На Mac (замените USB на имя флешки):

```bash
bash /Volumes/USB/second-take/repo/secondtake/deploy/recover.sh --from-usb /Volumes/USB/second-take
```

Скрипт сверяет SHA-256 частей, выполняет `docker load`, запускает образы с `--pull never`, проверяет
`http://127.0.0.1:8080/healthz`, затем спрашивает токен туннеля (ввод скрыт) и проверяет HTTPS.
Токен на флешку не записывается. Только локальная проверка: добавьте `--local-only`.

## Логи
`~/Library/Logs/SecondTake/recover-*.log`, `docker logs secondtake`, `docker logs secondtake-tunnel`.
Токен хранится только в `~/.secondtake/tunnel-token` (права 600) и исчезает вместе с гостевой сессией.

Где взять токен туннеля: Cloudflare dashboard → Zero Trust → Networks → Tunnels → туннель Second Take →
Configure → «Install and run connector», строка после `--token`. Public hostname туннеля → сервис
`http://secondtake:7860`.

## Что должен заранее настроить администратор Mac
1. Docker Desktop в `/Applications` (есть: 4.100.1). В гостевой сессии он запускается без пароля, но
   соглашение Docker может появиться в окне при каждом новом входе: его нужно принять вручную.
   Чтобы не принимать каждый раз: `sudo /Applications/Docker.app/Contents/MacOS/install --accept-license`.
2. Git: есть (Command Line Tools).
3. Сон. Гостевая сессия может держать Mac бодрым (`caffeinate`), пока она открыта. Если гость выходит,
   сессия и всё скачанное удаляются, демо останавливается. Для двух месяцев работы нужен вход в систему без
   выхода и питание от сети; надёжнее — обычная (не гостевая) учётная запись.
4. Сеть: для туннеля — исходящий HTTPS к *.cloudflare.com, *.argotunnel.com (и порт 7844). Для
   восстановления из сети ещё ghcr.io и registry-1.docker.io.
5. Место: около 12 ГБ в домашнем каталоге гостя (ВМ Docker и образ); флешка — от 8 ГБ.
