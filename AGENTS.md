# AGENTS.md

## Обзор проекта

**WhisperType** — офлайн голосовой ввод для Windows 10/11 (64-bit): хоткей (по умолчанию `Ctrl+Space`) → речь → распознанный текст вставляется в активное поле любого приложения. Приложение однопроцессное, работает без сети (кроме первичного скачивания модели ~253 МБ) и без БД, устанавливается только для текущего пользователя без прав администратора. Текущая версия — `1.4.0`.

- **Язык и стек:** Python 3.11 (строго; более новые версии не поддерживаются сборкой), GigaAM-v4 RNN-T E2E через `onnx-asr==0.13.0` и ONNX Runtime CPU (INT8), sounddevice (PortAudio), numpy, pystray + Pillow (трей), весь WinAPI — напрямую на `ctypes` (без сторонних WinAPI-обёрток). Torch и Transformers в runtime не используются.
- **Сборка:** PyInstaller `--onedir` (`whispertype.spec`) + Inno Setup 6 (`installer.iss`), упаковывается через `build.bat`. CI — GitHub Actions (`.github/workflows/build.yml`, `windows-latest`).
- **Подробная инженерная документация:** каталог `docs/` (11 документов со ссылками на код: архитектура, рантайм-потоки, модули, слой WinAPI, оптимизация STT, конфиг, релизы, соглашения, техдолг). Пользовательская документация — `README.md`. Родственный файл инструкций — `CLAUDE.md` (при изменении инвариантов обновляй оба файла).

## Структура и архитектура

- `launcher.py` — точка входа для PyInstaller (`freeze_support`).
- `whispertype/app.py` — ядро: класс `App`, оркестрация подсистем и state machine `idle → recording → processing`, точка входа `main()`. Владеет очередью событий `queue.Queue[str]` (`press`/`release`/`cancel`/`limit`/`hook_failed`).
- `whispertype/stt.py` — загрузка закреплённого INT8-экспорта GigaAM, полный кэш, ONNX-инференс NumPy и нормализация аудио. Модель загружается один раз и остаётся в памяти.
- `whispertype/inject.py` — вставка текста: буфер обмена, `SendInput`, UIPI, возврат фокуса окна.
- `whispertype/hotkey.py` — низкоуровневый хук `WH_KEYBOARD_LL` на отдельном потоке с message loop.
- `whispertype/audio.py` — постоянно открытый `InputStream`, буферизация и нарезка записи по паузам.
- `whispertype/overlay.py` — слоёное окно-индикатор состояния записи.
- `whispertype/tray.py` — иконка и контекстное меню в системном трее (`pystray`).
- `whispertype/autostart.py` — автозагрузка Windows; `whispertype/history.py` — история последних фраз; `whispertype/sounds.py` — звуковые сигналы; `whispertype/winutil.py` — общие WinAPI-утилиты.
- `whispertype/config.py` — базовый модуль: дефолты, пути, dataclass-настройки, валидация `config.json` (ни от кого не зависит).
- `whispertype/textproc.py`, `whispertype/keys.py` — чистые функции без WinAPI (постобработка текста и разбор строки хоткея в VK-коды).
- `tests/` — pytest-тесты чистой логики (`test_audio_cut.py`, `test_config.py`, `test_history.py`, `test_inject_helpers.py`, `test_keys.py`, `test_stt_logic.py`, `test_textproc.py`), `conftest.py` намеренно нет.

**Правила зависимостей и потоков:**
- Зависимости строго однонаправленные: `app.py` → подсистемы → `config.py`. Подсистемы не импортируют друг друга напрямую — общение через `App._events` (`queue.Queue[str]`).
- В приложении 9 потоков (main/pystray, hotkey, overlay, worker, stream, foreground, audio-watchdog, аудио-коллбэк PortAudio, beep). Имя потока пишется в каждую строку лога — сохраняй это при изменениях логирования.

## Окружение, сборка и команды проверки

Все команды выполняются из корня репозитория в окружении `.venv` на Python 3.11:

```bash
# Создание окружения (Windows)
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt

# Запуск из исходников
python launcher.py

# Тесты — ТОЛЬКО через python -m pytest (иначе корень не попадает в sys.path и тесты падают с ModuleNotFoundError)
python -m pytest -q
python -m pytest tests/test_stt_logic.py -v   # один файл
python -m pytest -q -k "window"               # выборочно по имени

# Линт и проверка типов (обе команды входят в CI и должны проходить)
ruff check whispertype tests
mypy whispertype

# Полная сборка .exe и инсталлятора (требует Python 3.11 не из Microsoft Store и Inno Setup 6)
build.bat
```

Артефакты сборки: `dist\WhisperType\WhisperType.exe` и `dist_installer\WhisperTypeSetup.exe` (без установленного Inno Setup `build.bat` завершается успешно с одним `.exe`). Если на машине нет Python 3.11 / venv, не ставь новый Python и не переписывай код под другую версию молча — сообщи об ограничении окружения.

## Стандарты кода и стиль

Конфигурация в `pyproject.toml`: ruff `line-length = 105`, `target-version = "py311"`, правила `E, F, W, I, UP, B`; mypy `python_version = "3.11"`, `check_untyped_defs = true`, `no_implicit_optional = true`, `warn_redundant_casts = true`, `ignore_missing_imports = true`.

- **`from __future__ import annotations`** — обязательно в каждом модуле без исключений.
- **Полная типизация** аннотациями. Отступление `# noqa: ANN202` допускается только на генераторах меню pystray.
- **Язык:** русский — в docstring'ах, комментариях, логах и пользовательских уведомлениях; английский — в идентификаторах.
- **Комментарии объясняют «почему», а не «что»**, и только где код неочевиден (особенно плотно в WinAPI-слоях `inject.py`, `hotkey.py`, `overlay.py`, где ловушки ctypes и хендлов неочевидны).
- **Без мусора:** никаких TODO/FIXME, закомментированного и мёртвого кода, лишних абстракций и новых зависимостей без необходимости. Делай минимальные точечные правки по месту существующих паттернов.
- **Логирование:** ленивое форматирование (`log.info("...%s", x)`); ошибки WinAPI — обязательно с `ctypes.get_last_error()`.
- **Фоновые потоки:** только `daemon=True`, явное `name=`, ожидание через `Event.wait(timeout)` вместо `time.sleep`.

## Тестирование

- **Стратегия:** тестами покрывается только чистая логика (`textproc.py`, `keys.py`, валидация `config.py`, нарезка аудио и логика STT/вставки, не требующая WinAPI). WinAPI, реальный микрофон и оркестрация намеренно **не мокаются** — около 62% кода тестами не покрыто.
- **Проверка ручная:** любые изменения в `inject.py`, `hotkey.py`, `overlay.py`, `audio.py`, `app.py` дополнительно проверяются запуском `python launcher.py` руками (проверить захват хоткея, индикатор, запись и вставку в реальное приложение). Если не запускал — скажи прямо, что проверено только тестами/линтом.
- **Инструменты тестов:** только pytest, простые фикстуры уровня `tmp_path`/`monkeypatch`, без сложного `conftest.py`.
- Обязательный минимум перед завершением задачи: `python -m pytest -q`, `ruff check whispertype tests`, `mypy whispertype` (в доступном Python 3.11 окружении).

## Данные и конфигурация на диске

- `%APPDATA%\WhisperType\` — `config.json` (все пользовательские настройки; их значения из переменных окружения не читаются) и `history.json` (последние 10 фраз).
- `%LOCALAPPDATA%\WhisperType\` — модели распознавания (`models\`) и ротируемый лог `logs\app.log`.
- Чтение JSON-файлов — с `encoding="utf-8-sig"` (пользователи сохраняют их Блокнотом/PowerShell с BOM); запись и документация — UTF-8.

## Безопасность и системные ограничения (чего не ломать)

- **Хук-коллбэк `hotkey._ll_proc` ничего не вычисляет** — только `queue.put` и `return`. Любая задержка или файловый/сетевой ввод-вывод в хуке заставляет Windows снять хук и вызывает системные лаги клавиатуры.
- **ctypes только с `argtypes` и `restype`** — без них ctypes портит 64-битные хендлы/указатели. Структуры объявлять явно, ссылку на коллбэк хранить в атрибуте объекта (иначе сборщик мусора удалит коллбэк → падение процесса). Асинхронные вызовы WinAPI проверять опросом результата, а не только кодом возврата.
- **WinAPI без запроса админ-прав:** программа работает под обычным пользователем (UIPI не пропустит вставку в окна, запущенные от администратора — это известное ограничение, не повод молча запрашивать повышение).
- **Модель и ревизия закреплены в `stt.py`:** `gigaam-v4-e2e-rnnt`, INT8-файлы из `istupakov/gigaam-v4-onnx` (экспорт официальной `ai-sage/GigaAM-v4`). `is_cached()` обязан проверять все файлы из `MODEL_FILES`; после загрузки используется только локальный каталог.
- **`streaming.chunk_seconds <= MAX_STREAM_CHUNK_SECONDS` (25 с)** — предел продублирован литералом в `config.py:_validate`, менять только в обоих местах вместе. Это консервативный лимит ожидания `Transcriber._lock`, а не ограничение full-context GigaAM (~400 с).
- **Старый конфиг не перезаписывать при чтении:** применимые `cpu_threads` и `normalize_audio` сохраняются, Whisper-поля и `vad` игнорируются с предупреждением. Тишину отсекает `audio.silence_threshold` в `app.py`.
- **Внешние идентификаторы установщика неизменны:** `AppId` (GUID) в `installer.iss` и mutex `WhisperType.single-instance` (`AppMutex`, он же single-instance mutex приложения) — их смена ломает обновления поверх и защиту от второго экземпляра.
- **При смене версии** меняй её синхронно в двух местах: `whispertype/__init__.py` (`__version__`) и `installer.iss` (`MyAppVersion`). Не забывай проверять таблицу параметров в `README.md` при добавлении поля конфигурации.
- **`.bat` файлы — только с CRLF** (закреплено в `.gitattributes`) и UTF-8 (`chcp 65001` уже есть в `build.bat`): на LF ветки `if (...)` и `||` в `cmd.exe` ломаются.
- **Офлайн и приватность:** программа не отправляет аудио и текст наружу (сеть используется один раз при первичной загрузке модели). Не добавляй телеметрию, сетевые вызовы или отправку логов без явного требования пользователя. Логи могут содержать пути и настройки — не публикуй их без очистки чувствительных данных.
