# Решения: ветка Script → Muse → 3DMMEx → modern MP4
Статус: принято по заданию спринта. Ветка `feat/script-muse-pipeline`.
1. Ollama отвергнут. Локальная модель (qwen2.5:7b) не входит в happy-path демо: медленно на CPU, тяжёлый образ.
2. Провайдер текста: Meta, `https://api.meta.ai/v1`, Chat Completions (OpenAI-compatible).
   Ключ в `MODEL_API_KEY`. Переопределяется `MUSE_MODEL`.
   **Обновлено (Sprint 1):** модель по умолчанию `muse-ember-1.0` (дешёвая «execution»-модель семейства Muse,
   https://dev.meta.ai/docs/muse-ember). Живой вызов с реальным ключом пока не делался.
3. Modern look получается только постобработкой готового MP4. Движок 3DMMEx, .3mm и сцена остаются как есть.
4. Деплой: Mac разработчика + туннель (cloudflared). Постоянный хостинг не делаем.
5. Секреты не коммитятся: `.env.example` без значений, `.env` в `.gitignore`.
6. Структурированный ответ: `response_format={"type":"json_schema","json_schema":{name,schema}}`,
   в схеме `required` + `additionalProperties:false` (рекомендация https://dev.meta.ai/docs/cookbook/structured-output).
   Флаг `strict` не отправляем: в документации Meta его нет, лишний параметр может дать HTTP 400.
   Промпт всё равно требует JSON, ответ дополнительно парсится защитно.
7. `reasoning_effort: "low"` (https://dev.meta.ai/docs/reasoning). `"none"` модель отвергает (HTTP 400), `"minimal"` — запасной вариант.
   Токены рассуждения входят в `max_tokens`, поэтому лимит задан с запасом.
8. Ollama убирается из образа и deploy-скриптов целиком (Dockerfile, make-usb.sh, recover.sh), без qwen.
9. Живая проверка (T8b, один запрос, `scripts/secondtake-live-smoke.py`): `muse-ember-1.0`, `reasoning_effort="low"` и
   `response_format=json_schema` (без `strict`) приняты, HTTP 200, ответ валидный JSON с 2 битами. Запасной вариант
   без этих параметров не понадобился. Ошибки API теперь содержат `error.message` (до 200 символов, ключ вычеркнут).
10. Цепочка битов в runtime: поддерживаем 2–3 бита, ops идут одним списком `op;op;op`. Проверено на движке (CI chain-e2e,
    run 46934224767, сцена own_column): три цепочки (wait→move, wait→wait, move→wait→wait), exit 0, 45 кадров, исходный .3mm
    не изменён, позиции всех 45 кадров совпали с `predict()` (макс. ошибка 0.0).
    Времена в битах считаются от начала исходного дубля; `plan_script` переводит их во время уже изменённого дубля
    (сдвиг на сумму предыдущих пауз того же актёра).
    Находка: пауза, которая после сдвига заканчивается за последним кадром сцены (например `wait:0:0:43:6` при 45 кадрах),
    подвешивает движок (таймаут, диагностический шаг CI). `plan_script` такие цепочки отклоняет.
11. Образ собирается в CI без Ollama (image-build, run 46932497927, amd64 и arm64, ~680 МБ, готов за ~10 с); с dummy-ключом
    `/healthz` ready, без ключа 503, а попытка дубля даёт ошибку про `MODEL_API_KEY` без traceback.
12. demo-e2e с реальным ключом Actions (ветка feat/script-muse-pipeline): run 46935530285 и 46936475583 — success.
    Первый запуск (46935219232) дал HTTP 404 «model not found» на все три фразы, хотя `GET /models` с тем же ключом
    перечисляет `muse-ember-1.0`; повтор через минуты прошёл. Добавлен один повтор на 404/429/5xx.
    Из-за зависшей загрузки msttcorefonts (apt) из workflow убрана установка Microsoft-шрифтов; сервер и так работает с
    `SECONDTAKE_FONT_FALLBACK=1`.
13. Найдено в demo-e2e: модель иногда делит «уйди за столб и постой за ним N с» на два бита [behind] + [pause без времени].
    `nlu` склеивает такую пару в один бит, промпт требует один бит; в промпт добавлены алиасы сцены («столб» = колонна).
14. Modern post (T10) = только постобработка (R5). Основа: ffmpeg (2x Lanczos, unsharp, eq, 30 fps CFR, H.264), CPU.
    Muse Image опционален: один ключевой кадр → `POST /v1/images/edits` (JSON `images[].image_url`, `reasoning_strength=low`,
    поиск и shell выключены) → постер рядом с видео. Видео в Meta не отправляется. Ключ с Image работает
    (`muse-image-1.0`, ~10 с, webp); если Image отвечает ошибкой, статус «ffmpeg only» и дубль всё равно готов.
    Живой тест ключа: `scripts/secondtake-live-smoke-image.py`; на CI: demo-e2e дал `modern: ffmpeg + image`.
15. Туннель на Mac (T11): образ `v0.4.0` опубликован в GHCR (publish-image run 46951726961), `image.lock` закреплён на дайджест.
    На учебной сети Mac только pull: `--build` падает на apt (Hash Sum mismatch). На Mac не гонялось. Публичный URL в `public-url.txt` не задан.
16. Этап 2 = мягкий remap + картинки Muse Image, не генерация 3D-моделей.
    Remap: неизвестный актёр → слот «куб», неизвестный объект «за …» → слот «колонна» (если `occlusion_verified`), label
    сохраняется (`job.understood`, `job.labels`). Живая проверка: «Заяц … за дерево» даёт `wait` + `move` как для куба и колонны.
    Картинки (T9): `secondtake/assets.py`, 2 запроса `images/generations` (фон 1792x1024, актёр 1024x1024), параллельно рендеру,
    ~8-35 с; ключ с Image работает. **Статус всегда `degraded`: в движок картинки не встраиваются.** Блокеры:
    (1) фон и карта глубины `.3cn` строятся в C++ (`secondtake_content.cpp`: плоский MBMP + ZBMP колонны); у сгенерированной
    картинки нет подходящей карты глубины, поэтому `occlusion_verified` для неё не выполняется, а входа для чужого BMP в C++
    нет (нужны правка движка и новый образ); (2) палитра движка (`3dmovie.chk`) доступна только внутри движка, а палитра для
    headless-режима это T27, её не трогаем, поэтому `art.py` нечем квантовать; (3) cut-out актёр требует новой 3D-модели
    куба с текстурой, а не только текстуры. Что сделано вместо этого: картинки в `files.concept_*`, готовый кроп 544x306
    (`concept_bg_544x306`, если есть ffmpeg), постер Muse Image берёт фон как референс и подписи (заяц/дерево) в промпте.
    Без Image-ключа remap и съёмка не меняются.
17. Образ v0.5.0 (remap + concept assets + post) опубликован: publish-image run 47039315218, `image.lock` обновлён. v0.4.0 остаётся в GHCR.
