# Задачи: script-to-film
## Спринт 1 (NLU + ввод сценария + docs)
- [x] T1 Ветка `feat/script-muse-pipeline` от main, запушена
- [x] T2 requirements.md, tasks.md, decisions/005
- [x] T3 `nlu.py`: провайдер Meta Chat Completions, `MODEL_API_KEY` / `MODEL_API_BASE` / `MUSE_MODEL`, явная ошибка без ключа
- [ ] T4 Ollama убран из happy-path: сделано в start.sh, up.sh, /healthz; осталось в Dockerfile, make-usb.sh, recover.sh
- [x] T5 `.env.example` и `secondtake/README.md`: запуск с ключом
- [x] T6 UI: textarea под сценарий, кнопка «Снять дубль», статус итераций сохранён
- [x] T7 Тесты: моки HTTP к Meta; `pytest -q secondtake/tests` зелёный без ключа
## Позже
- [ ] T8 Разбор сценария на несколько правок/сцен (многошаговый план)
- [ ] T9 Muse Image: генерация ассетов
- [ ] T10 Modern post: стилизация готового MP4
- [ ] T11 Деплой Mac + туннель: скрипт и инструкция
## Вне объёма
- T27 из `specs/second-take` (палитра) не трогаем.
