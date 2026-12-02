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
- [ ] Секрет Actions `MODEL_API_KEY` есть (проверено `gh secret list`); `demo-e2e` с реальным ключом ещё не запускался
## Позже
- [ ] T9 Muse Image: генерация ассетов
- [ ] T10 Modern post: стилизация готового MP4
- [ ] T11 Деплой Mac + туннель: скрипт и инструкция
## Вне объёма
- T27 из `specs/second-take` (палитра) не трогаем.
