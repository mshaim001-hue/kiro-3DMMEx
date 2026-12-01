# Second Take на Mac (в том числе гостевая сессия)

## Восстановление (каждая новая сессия или запасной Mac)

    git clone https://github.com/mshaim001-hue/kiro-3DMMEx.git
    cd kiro-3DMMEx
    bash secondtake/deploy/recover.sh

Скрипт запускает Docker Desktop, скачивает закреплённый образ (`image.lock`), поднимает приложение на
`127.0.0.1:8080`, ждёт готовности модели, спрашивает токен туннеля (ввод скрыт) и запускает cloudflared.
В конце проверяет публичный `/healthz` по адресу из `public-url.txt`. Повторный запуск безопасен.

Логи: `~/Library/Logs/SecondTake/recover-*.log`, `docker logs secondtake`, `docker logs secondtake-tunnel`.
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
4. Сеть: исходящий HTTPS к ghcr.io, registry-1.docker.io, *.cloudflare.com, *.argotunnel.com.
5. Место: около 12 ГБ в домашнем каталоге гостя (образ, ВМ Docker).
