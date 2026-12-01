# T25: образ для Linux-хоста, ARM64, рендер без ресурсов студии

## Образ и запуск (прогон 46597498452)
Одна команда на хосте с Docker: `secondtake/deploy/up.sh [port]` — сборка образа из checkout, `docker run
--restart unless-stopped`, ожидание `GET /healthz` (ready = исходный дубль отрендерен + модель отвечает).
HEALTHCHECK в Dockerfile по тому же адресу.

| | x86_64 (ubuntu-24.04) | arm64 (ubuntu-24.04-arm) |
|---|---|---|
| up.sh (сборка + запуск + готовность) | 227 с | 165 с |
| образ | 2,69 ГБ | 2,68 ГБ |
| холодный старт нового контейнера → ready | 11,4 с | 11,3 с |
| команда с паузой 2,25 с (первый вызов модели) | 51,4 с, рендер 14,4 с | 40,4 с, рендер 14,3 с |
| 2,25 с → 14 кадров → 2,33 с, исходник цел | да | да |
Это раннеры GitHub (сборка и тест), не хост демо.

## Ресурсы студии (прогоны 46592156738, 46595984143)
Обычный режим, по одному файлу удалено (правка + повторное открытие + рендер на собственной сцене):
- все 7 .3th (actor, actresl, bkgds, mtrl, prop, sound, tbox) — не нужны: 45 кадров, exit 0;
- 3dmovie.chk — нужен: APP::_FOpenResourceFile (utest.cpp:1154) → _FReadStringTables (utest.cpp:1761) читает
  таблицы строк, Assert «missing termination byte» kauai/src/utilstr.cpp:1149, exit 134;
- shared, sharecd, building, bldghd, help, helpaud, studio .chk — каждый нужен: APP::_FInitCrm → _FAddToCrm →
  FFindFile (utest.cpp:1183 «could not find file») → подавленный диалог → exit 1.

Безголовый режим `SECONDTAKE_HEADLESS=1` (src/studio/secondtake_headless.cpp): APP::_FInit останавливается перед
_FInitCrm; MVIE::PmvieNew с базовым MCC, те же нативные операции правки и сохранения, рендер циклом
FGotoFrm → BWLD::Render → FWriteBmp. Найдено: BRender стартует лениво в BWLD::_FInit (bren/bwld.cpp:69); без
студии материал создавался раньше → SIGSEGV в BrMemAllocate; исправлено явным BWLD в начале.
- без 7 .chk студии и всех .3th: сборка контента, новый фильм, правка, повторное открытие, рендер — exit 0;
- 45 из 45 кадров совпадают по md5 с рендером через студию;
- рендер 14 с вместо 33 с;
- скачанный ZIP из этого режима открыт в чистом upstream ab92ad1 (прогон 46598338098): без контента erc=100043,
  с контентом exit 0, сцена на экране.

## Остаётся: 3dmovie.chk (один файл Microsoft)
До точки отключения читается: GST kcnoGstApp/StudioFiles/BuildingFiles/SharedFiles/Action, GLCR kcnoGlcrInit
(палитра), MBMP kcnoMbmpHomeLogo и kcnoMbmpSplash, MIDI kcnoMidiSplash (только со звуком запуска), TMAP 0
(таблица оттенков). Для рендера нужны палитра и таблица оттенков; остальное — инициализация интерфейса.
Права: файл собирается из src/ репозитория Microsoft (LICENSE MIT, явного заявления о ресурсах нет) —
статус «не подтверждено», decisions/002.
Уточнение происхождения: secondtake.3cn содержит копию палитры из 3dmovie.chk; материал куба использует её
штатный диапазон. Формулировки в README_PROJECT.txt и own_column.json исправлены.
Следующий шаг без 3dmovie.chk: безголовая инициализация до _FOpenResourceFile со своей палитрой и таблицей
оттенков (генерируются) — не делалось.

## Постоянная ссылка
Не развёрнута: доступного бесплатного Linux-хоста нет, платные не подключались.
