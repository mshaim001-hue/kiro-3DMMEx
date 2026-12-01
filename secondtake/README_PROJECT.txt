Second Take: изменённый проект 3D Movie Maker
=============================================

Состав архива
  take.3mm         изменённый фильм (правка: {applied})
  secondtake.3cn   контент сцены: фон с колонной, камера, куб, построенные процедурно проектом
                   Second Take. Палитра (256 цветов) скопирована из 3D Movie Maker (3dmovie.chk),
                   цвет куба — штатный цветовой диапазон этой палитры.
  README.txt       этот файл

Исходная команда: {command}

Что нужно
  3DMMEx (https://github.com/benstone/3DMMEx), проверено на сборке v0.8.0+ (commit ab92ad1).
  Фильм ссылается на контент через слот расширений «Expansions» (каталог EXPANSIONS),
  который есть в каждой сборке 3DMMEx. Без secondtake.3cn фильм не откроется.

Шаги
  1. Распакуйте архив.
  2. Найдите каталог «Microsoft Kids» вашей установки 3DMMEx:
       Linux (сборка из исходников):  dist/<preset>/Microsoft Kids
       Windows (ZIP-релиз):           каталог, куда распакован 3DMMEx, подкаталог «Microsoft Kids»
     Внутри него создайте подкаталог EXPANSIONS (именно так, заглавными буквами).
     Если там уже лежит «3DMM Expansion Pack», просто добавьте файл рядом.
  3. Скопируйте secondtake.3cn в «Microsoft Kids/EXPANSIONS/».
  4. Откройте фильм:
       Linux/macOS:  3dmovie /путь/к/take.3mm
       Windows:      3DMOVIE.EXE C:\путь\к\take.3mm
     или запустите 3DMMEx, войдите в студию и откройте take.3mm через «Открыть».
  5. Нажмите «Воспроизвести». Проект можно дальше редактировать и сохранять в студии.

Проверено
  Linux: чистая сборка upstream 3DMMEx (commit ab92ad1) под Xvfb, шаги 2–5. Результат — в отчёте проекта.
  Windows и macOS вручную не проверялись. Расположение «Microsoft Kids» в macOS-пакете не проверено.
