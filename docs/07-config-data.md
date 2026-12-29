# 07. Конфигурация и файлы данных

## Что где лежит

```
%APPDATA%\WhisperType\
├── config.json      настройки пользователя
└── history.json     последние 10 фраз

%LOCALAPPDATA%\WhisperType\
├── models\
│   └── gigaam-v4-e2e-rnnt-int8\  пять обязательных файлов, 252 558 494 байт
└── logs\
    ├── app.log      текущий лог
    └── app.log.1…5  ротация, по 2 МБ
```

Пути вычисляются в [config.py](../whispertype/config.py), каталоги создаются через `ensure_dirs()`.
Настройки и история остаются в roaming-профиле, модель и логи — в локальном. Старый Whisper-кэш
не удаляется и не считается кэшем GigaAM.

Инсталлятор при удалении не трогает конфиг, историю и модели.

---

## Модель конфигурации

`config.json` — JSON-отображение вложенных dataclass'ов из [config.py](../whispertype/config.py):

```mermaid
classDiagram
    class Config {
        log_level: str = "INFO"
        sounds: bool = true
        hallucination_patterns: list[str]
    }
    class ModelConfig {
        cpu_threads: int|None = null
        normalize_audio: bool = true
    }
    class StreamingConfig {
        enabled: bool = true
        chunk_seconds: int = 8
    }
    class AudioConfig {
        input_device: int|str|None = null
        max_record_seconds: int = 120
        min_record_ms: int = 300
        silence_threshold: float = 0.005
    }
    class HotkeyConfig {
        mode: str = "toggle"
        combo: str = "ctrl + space"
        cancel: str = "esc"
    }
    class InjectConfig {
        method: str = "clipboard"
        clipboard_restore_delay_ms: int = 150
        type_batch_size: int = 16
        type_batch_delay_ms: int = 5
        append_space: bool = true
        strip_final_period: bool = false
    }
    class OverlayConfig {
        enabled: bool = true
    }
    Config *-- ModelConfig
    Config *-- OverlayConfig
    Config *-- StreamingConfig
    Config *-- AudioConfig
    Config *-- HotkeyConfig
    Config *-- InjectConfig
```

Модель, backend и квантизация настраиваются константами в `stt.py`, а не пользовательским JSON:
`gigaam-v4-e2e-rnnt`, ONNX Runtime CPU, INT8. Полная таблица редактируемых параметров — в
[README](../README.md#все-параметры).

---

## Совместимость с конфигом 1.3.x

`load_config()` читает старый файл без падения и **не перезаписывает его**. Независимые настройки,
`model.cpu_threads` и `model.normalize_audio` применяются. Поля `repo`, `compute_type`, `beam_size`,
`language`, `languages`, `initial_prompt`, `hotwords`, температурный fallback, пороги качества и
`adaptive_window` игнорируются с одним понятным предупреждением. Секция `vad` также игнорируется
с предупреждением.

Новый файл, созданный с нуля, содержит только поддерживаемые поля. Запись существующего файла
происходит по прежнему явному действию пользователя в меню через `App._persist`, а не при чтении.

Пустые записи проверяются по `audio.silence_threshold` в `app.py`; `postprocess` удаляет пустой
текст. Отдельные настройки VAD больше не поддерживаются.

---

## Как читается конфиг

```mermaid
flowchart TD
    A["load_config(path)"] --> B{"файл есть?"}
    B -->|нет| C["write_config(дефолты)<br/>вернуть дефолты"]
    B -->|да| D["read_text(utf-8-sig)<br/>json.loads"]
    D -->|OSError / JSONDecodeError| E["предупреждение<br/>вернуть дефолты"]
    D --> F{"корень — объект?"}
    F -->|нет| E
    F -->|да| G["_warn_legacy<br/>предупреждения о Whisper/vad"]
    G --> H["_apply: рекурсивно<br/>по dataclass-полям"]
    H --> I["_validate: диапазоны<br/>и допустимые значения"]
    I --> J["Config + warnings"]
```

### Три уровня защиты

1. **Неизвестные ключи игнорируются.** `_apply` идёт по полям dataclass'а, а не по ключам JSON.
2. **Проверка типов.** `_FIELD_TYPES` задаёт допустимые JSON-типы; `bool` отдельно не принимается
   за `int`, хотя в Python является его подклассом.
3. **Проверка диапазонов.** Основные правила:

| Параметр | Правило | При нарушении |
|---|---|---|
| `hotkey.mode` | `push_to_talk` / `toggle` | → `toggle` |
| `inject.method` | `clipboard` / `type` | → `clipboard` |
| `model.cpu_threads` | ≥ 1 или `null` | → `null` |
| `streaming.chunk_seconds` | 5–25 | → 8 |
| `audio.max_record_seconds` | 1–600 | → 120 |
| `audio.silence_threshold` | 0.0–1.0 | → 0.005 |
| `log_level` | DEBUG…CRITICAL | → INFO |
| `hallucination_patterns` | только строки | остальное отбрасывается |

Верхняя граница `chunk_seconds` дублирует `stt.MAX_STREAM_CHUNK_SECONDS`. Это прикладной предел
ожидания общего замка; full-context GigaAM поддерживает сегменты до ~400 с.

JSON читается как `utf-8-sig`, поэтому BOM от Блокнота/PowerShell не ломает загрузку. То же правило
действует для `history.json`.

---

## Как пишется конфиг

- Файла нет → `write_config` создаёт дефолтный.
- Изменение из меню → `App._persist` применяет одно изменение к снимку в памяти и к свежепрочитанному
  файлу на диске, затем вызывает `write_config`.

Перечитывание нужно, чтобы не затереть ручные правки, сделанные во время работы приложения. Формат
записи — `indent=2`, `ensure_ascii=False`, UTF-8 без BOM.

---

## `history.json`

Плоский список строк, максимум 10 последних фраз (`deque(maxlen=10)`). Файл переписывается целиком
при каждой добавленной фразе. Битый JSON, BOM, неверный корень или нестроковые элементы дают пустую
историю и запись в лог, но не падение.

---

## Логи

Формат включает имя потока:

```
2026-12-29 23:00:00,000 INFO [worker] whispertype.app: распознано 5.3 с аудио за 0.40 с: 'Привет...'
```

Ротация: `app.log`, 2 МБ, 5 бэкапов. stderr добавляется только при запуске из исходников.

Полезные строки:

| Строка | О чём говорит |
|---|---|
| `скачивание istupakov/gigaam-v4-onnx, ревизия ...` | идёт первичная загрузка pinned INT8 |
| `загрузка gigaam-v4-e2e-rnnt ... offline=True/False` | найден ли полный кэш до загрузки |
| `конфиг: model: устаревшие параметры Whisper ...` | старые поля проигнорированы |
| `конфиг: vad: настройка удалена ...` | применяется `audio.silence_threshold` |
| `распознано N с аудио за M с` | производительность финального хвоста |
| `промежуточный кусок N с` | работает фоновая нарезка |

## Проверь себя

1. Перезаписывается ли старый `config.json` при запуске версии 1.4.0?
   *(Нет; устаревшие поля только дают предупреждения.)*
2. Почему `cpu_threads: true` не принимается за число?
   *(Отдельная проверка исключает `bool` из целочисленных полей.)*
3. Какая запись означает, что повторный запуск использует локальный кэш?
   *(`offline=True` до вызова загрузчика; далее модель читается по локальному `path`.)*
