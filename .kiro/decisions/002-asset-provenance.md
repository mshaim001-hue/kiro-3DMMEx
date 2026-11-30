# Происхождение и права на ассеты

Наличие файла в upstream (benstone/3DMMEx) разрешением не считается.

## Проверено (сверка git blob sha с официальным репозиторием Microsoft)
- Все 37 файлов `content-files/` побайтно совпадают с файлами в https://github.com/microsoft/Microsoft-3D-Movie-Maker
  (`cd3/3DMOVIE/*`, `SETUP/BIN/3DMOVIE.MS`). Среди них bkgds.3cn, tmpls.3cn, mtrls.3cn, snds.3cn, tdfs.3cn.
- `projects/jog.3mm` совпадает с `cd3/SETUP/JOG.3MM` (blob ed3cdd23…) там же.
- `samples/bongo.3mm` совпадает с `cd3/SAMPLES/BONGO.3MM`, `samples/thelodge.3mm` — с `cd3/SAMPLES/THELODGE.3MM`.
- В корне репозитория Microsoft лежит `LICENSE` с MIT («this software and associated documentation files»),
  GitHub определяет его как MIT.

## Чего нет
- Явного заявления Microsoft о лицензии на контент. README репозитория Microsoft говорит о «source code».
  Остаются товарные знаки Microsoft и возможные сторонние права на звуки и музыку.
- Commons хранит скриншот 3DMM под MIT (File:3D_Movie_Maker_-_Airplane.png), но это решение загрузившего,
  а не правообладателя.

## Кандидат для публичного демо: projects/jog.3mm, сцена 0, камера 2 из 32
| Элемент | Источник файла | Основание для использования |
|---|---|---|
| Фон «MY-Street Background» | bkgds.3cn = Microsoft cd3/3DMOVIE/BKGDS.3CN | MIT LICENSE репозитория Microsoft; явного заявления о контенте нет |
| Актёры Fabrice the Rat, Nakita, Wanda | tmpls.3cn, mtrls.3cn = Microsoft cd3/3DMOVIE | то же |
| 3D-текст «JOG» | tdfs.3cn = Microsoft cd3/3DMOVIE/TDFS.3CN | то же |
| Звук актёра Wanda (кадр 39) | snds.3cn = Microsoft cd3/3DMOVIE/SNDS.3CN | то же; в немой MP4 не входит, в .3mm остаётся ссылка |
| Сам фильм | projects/jog.3mm = Microsoft cd3/SETUP/JOG.3MM | то же |
| Шрифты интерфейса | ttf-mscorefonts-installer в CI | EULA Microsoft core fonts, ставятся на раннере, не распространяются |

Статус: **не подтверждено**. Решение за пользователем: принять MIT LICENSE репозитория Microsoft как разрешение
или запросить подтверждение (issue в microsoft/Microsoft-3D-Movie-Maker; репозиторий архивный, ответ маловероятен).
Вариант «своя минимальная сцена»: для фона 3DMM нужны пререндеренное изображение, z-буфер и камера в чанках BKGD.
Инструмента сборки фона в этом репозитории нет (tools/: mktmap, sitobren, pbmtobmp, tdfmake). Не проверено.
