# Задачи: script-to-film
## Sprint 0 (NLU + ввод сценария + docs, закрыт)
- [x] T1 Ветка `feat/script-muse-pipeline` от main, запушена
- [x] T2 requirements.md, tasks.md, decisions/005
- [x] T3 `nlu.py`: провайдер Meta Chat Completions, `MODEL_API_KEY` / `MODEL_API_BASE` / `MUSE_MODEL`, явная ошибка без ключа
- [x] T4a Ollama убран из happy-path: start.sh, up.sh, /healthz (остаток переехал в Sprint 1 / T4)
- [x] T5 `.env.example` и `secondtake/README.md`: запуск с ключом
- [x] T6 UI: textarea под сценарий, кнопка «Снять дубль», статус итераций сохранён
- [x] T7 Тесты: моки HTTP к Meta; `pytest -q secondtake/tests` зелёный без ключа
## Sprint 1 (сценарий → биты → ops; доводка Meta-провайдера)
- [x] S1.1 Доки: decisions/005 (muse-ember-1.0, json_schema, Ollama вон), эта секция
- [x] S1.2 nlu.py: устаревший docstring, дефолт `muse-ember-1.0`
- [x] S1.3 Провайдер: `response_format=json_schema`, `reasoning_effort="low"`, понятные ошибки в сервере (без traceback и ключа)
- [x] T4 Ollama вон из deploy: Dockerfile, make-usb.sh, recover.sh, workflows, README. Образ не собирался (на этой машине нет Docker)
- [x] T8 План из сценария: до 3 битов за дубль, валидация каждого бита, склейка ops в один прогон
- [x] S1.4 UI: подсказка про сценарий из нескольких действий, примеры на 2 бита
- [x] S1.5 Тесты без сети: 1 бит (регрессия), 2–3 бита, отказ при >3, unsupported, grounding чисел по всему тексту
- [x] T8b Живой smoke с ключом: 1 запрос, json_schema + reasoning_effort=low, 2 бита
- [x] S1.6 CI chain-e2e: цепочки 2–3 битов на движке (run 46934224767), image-build с dummy-ключом (run 46932497927)
- [x] Секрет Actions `MODEL_API_KEY` есть; `demo-e2e` с реальным ключом прошёл (см. decision 005, п. 12)
- [x] T11b `recover.sh --quick-tunnel` (Quick Tunnel без домена и токена); на Mac не гонялось
- [x] T9b Фон Muse Image в движке: палитра движка (`data/engine.palette`), квант, `SECONDTAKE_BKGD_BMP`, overlay на job, CI bkgd-e2e; актёр остаётся концептом (partial)
- [x] T9c Актёр: текстура куба из concept_actor в движке (вариант A, `SECONDTAKE_ACTOR_BMP`), статус in_engine; вырез с прозрачностью (билборд) не делали
- [x] T9d Билборд-актёр (вырез + спрайт), промпты, дизеринг стены, modern: 3 перерисованных кадра
- [x] T13 Качество (4 итерации): «столб», рамка стены, дизеринг 14/6, белый заяц, modern-композит, ключкадры с деревом и тенями
- [x] T14 Пустой центр стены для любого сценария; английская минимальная страница; Upscale по запросу
- [x] T15 Пакет действий: rotate/pull в движке, verbs.py (13 глаголов), метки сцены, мягкое отображение, тесты, CI
## Позже
- [x] T9 Muse Image (этап 2, degraded): concept_bg + concept_actor по сценарию и labels, параллельно рендеру; в движок не вставляются (decision 005, п. 16)
- [x] T12 Soft remap актёра/объекта в слоты куб/колонна, label, блок «Как поняли» в UI
- [x] T10 Modern post (MVP): ffmpeg 2x/unsharp/30 fps CFR → take-modern.mp4; опционально Muse Image: 1 ключевой кадр → постер; files.modern_mp4, UI, ZIP, тесты, CI (ffprobe)
- [~] T11 Деплой Mac + туннель: `recover.sh --build`, MAC.md чек-лист готовы; **на Mac не гонялось**; публичный URL не задан (`public-url.txt` пуст); `image.lock` → v0.9.0 (publish-image run 47134502898); на учебной сети только pull, `--build` падает (apt Hash Sum mismatch)
## Вне объёма
- T27 из `specs/second-take` (палитра) не трогаем.
