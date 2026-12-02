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
