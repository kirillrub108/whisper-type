"""Конфигурация приложения: пути, дефолты, загрузка и валидация config.json."""

from __future__ import annotations

import dataclasses
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_NAME = "WhisperType"


# Сколько логических процессоров оставить свободными под захват звука, хук
# хоткея и трей: инференс не должен занимать машину целиком, иначе эти лёгкие,
# но чувствительные к задержкам потоки ждут своей очереди у планировщика.
RESERVED_CPUS = 2


def resolve_cpu_threads(configured: int | None) -> int:
    """Число потоков инференса; None — подобрать по числу логических процессоров.

    Замеры на Ryzen 5 7500F (6 ядер / 12 потоков, turbo, int8_float32, фраза
    5.5 с): 6 потоков — 1.37 с, 8 — 1.22 с, 10 — 1.06 с, 12 — 1.10 с. Занимать
    все логические потоки невыгодно: SMT-сосед делит с ядром одни и те же
    исполнительные блоки, а матричные умножения их и так насыщают, поэтому
    сверх физических ядер прирост даёт только частичную загрузку SMT.
    Проверено на одной машине — на других формула может быть неоптимальной,
    поэтому значение всегда можно задать явно.
    """
    if configured is not None:
        return configured
    logical = os.cpu_count() or 4
    return max(1, logical - RESERVED_CPUS)


def appdata_dir() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME


def localappdata_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME


def config_path() -> Path:
    return appdata_dir() / "config.json"


def history_path() -> Path:
    return appdata_dir() / "history.json"


def models_dir() -> Path:
    return localappdata_dir() / "models"


def logs_dir() -> Path:
    return localappdata_dir() / "logs"


def ensure_dirs() -> None:
    for directory in (appdata_dir(), localappdata_dir(), models_dir(), logs_dir()):
        directory.mkdir(parents=True, exist_ok=True)


DEFAULT_HALLUCINATION_PATTERNS: tuple[str, ...] = (
    "субтитры сделал",
    "субтитры делал",
    "субтитры подготовил",
    "субтитры создавал",
    "редактор субтитров",
    "продолжение следует",
    "спасибо за просмотр",
    "подписывайтесь на канал",
    "ставьте лайк",
    "до новых встреч",
    "dimatorzok",
    "thank you for watching",
    "thanks for watching",
    "subtitles by",
    "amara.org",
    "переведено сообществом",
)


@dataclass
class ModelConfig:
    # null — подобрать по числу логических процессоров (см. resolve_cpu_threads).
    cpu_threads: int | None = None
    normalize_audio: bool = True


@dataclass
class OverlayConfig:
    enabled: bool = True


@dataclass
class StreamingConfig:
    """Обработка длинной диктовки кусками прямо во время записи.

    Куски режутся начиная с chunk_seconds и только по настоящей паузе: при
    сплошной речи буфер копится до предела окна, поэтому слово не разрывается.
    Порог заметно влияет на ожидание: при 25 с запись на 20 с не режется вовсе
    и ждёт целиком (4.2 с), при 8 с ожидание падает до 1.4 с.
    """

    enabled: bool = True
    chunk_seconds: int = 8


@dataclass
class AudioConfig:
    input_device: int | str | None = None
    max_record_seconds: int = 120
    min_record_ms: int = 300
    silence_threshold: float = 0.005


@dataclass
class HotkeyConfig:
    mode: str = "toggle"  # push_to_talk | toggle
    combo: str = "ctrl + space"
    cancel: str = "esc"


@dataclass
class InjectConfig:
    method: str = "clipboard"  # clipboard | type
    clipboard_restore_delay_ms: int = 150
    type_batch_size: int = 16
    type_batch_delay_ms: int = 5
    append_space: bool = True
    strip_final_period: bool = False


@dataclass
class Config:
    log_level: str = "INFO"
    sounds: bool = True
    model: ModelConfig = field(default_factory=ModelConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    streaming: StreamingConfig = field(default_factory=StreamingConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)
    inject: InjectConfig = field(default_factory=InjectConfig)
    hallucination_patterns: list[str] = field(
        default_factory=lambda: list(DEFAULT_HALLUCINATION_PATTERNS)
    )


# Допустимые JSON-типы каждого листового поля (bool проверяется отдельно,
# т.к. bool — подкласс int).
_FIELD_TYPES: dict[str, tuple[type, ...]] = {
    "log_level": (str,),
    "sounds": (bool,),
    "hallucination_patterns": (list,),
    "cpu_threads": (int, type(None)),
    "normalize_audio": (bool,),
    "enabled": (bool,),
    "chunk_seconds": (int,),
    "input_device": (int, str, type(None)),
    "max_record_seconds": (int,),
    "min_record_ms": (int,),
    "silence_threshold": (int, float),
    "mode": (str,),
    "combo": (str,),
    "cancel": (str,),
    "method": (str,),
    "clipboard_restore_delay_ms": (int,),
    "type_batch_size": (int,),
    "type_batch_delay_ms": (int,),
    "append_space": (bool,),
    "strip_final_period": (bool,),
}


def _type_ok(name: str, value: Any) -> bool:
    expected = _FIELD_TYPES[name]
    if isinstance(value, bool) and bool not in expected:
        return False
    return isinstance(value, expected)


def _apply(target: Any, data: dict[str, Any], prefix: str, warnings: list[str]) -> None:
    for f in dataclasses.fields(target):
        if f.name not in data:
            continue
        value = data[f.name]
        current = getattr(target, f.name)
        if dataclasses.is_dataclass(current):
            if isinstance(value, dict):
                _apply(current, value, f"{prefix}{f.name}.", warnings)
            else:
                warnings.append(f"{prefix}{f.name}: ожидался объект, получено {type(value).__name__}")
            continue
        if not _type_ok(f.name, value):
            warnings.append(
                f"{prefix}{f.name}: неверный тип {type(value).__name__}, оставлен дефолт {current!r}"
            )
            continue
        setattr(target, f.name, value)


def _validate(cfg: Config, warnings: list[str]) -> None:
    if cfg.hotkey.mode not in ("push_to_talk", "toggle"):
        warnings.append(f"hotkey.mode: неизвестный режим {cfg.hotkey.mode!r}, использован toggle")
        cfg.hotkey.mode = "toggle"
    if cfg.inject.method not in ("clipboard", "type"):
        warnings.append(f"inject.method: неизвестный метод {cfg.inject.method!r}, использован clipboard")
        cfg.inject.method = "clipboard"
    # Лимит синхронизирован с stt.MAX_STREAM_CHUNK_SECONDS: он ограничивает
    # ожидание общего замка инференса при завершении записи.

    if not 5 <= cfg.streaming.chunk_seconds <= 25:
        warnings.append(
            f"streaming.chunk_seconds: {cfg.streaming.chunk_seconds} вне диапазона 5–25, использовано 8"
        )
        cfg.streaming.chunk_seconds = 8
    if cfg.model.cpu_threads is not None and cfg.model.cpu_threads < 1:
        warnings.append("model.cpu_threads: значение < 1, включён автоподбор")
        cfg.model.cpu_threads = None
    if not 1 <= cfg.audio.max_record_seconds <= 600:
        warnings.append("audio.max_record_seconds: вне диапазона 1–600, использовано 120")
        cfg.audio.max_record_seconds = 120
    if cfg.audio.min_record_ms < 0:
        warnings.append("audio.min_record_ms: отрицательное значение, использовано 300")
        cfg.audio.min_record_ms = 300
    if not 0.0 <= cfg.audio.silence_threshold <= 1.0:
        warnings.append(
            f"audio.silence_threshold: {cfg.audio.silence_threshold} вне диапазона 0–1, "
            "использовано 0.005"
        )
        cfg.audio.silence_threshold = 0.005
    if cfg.inject.clipboard_restore_delay_ms < 0:
        cfg.inject.clipboard_restore_delay_ms = 150
    if cfg.inject.type_batch_size < 1:
        cfg.inject.type_batch_size = 16
    if cfg.log_level.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        warnings.append(f"log_level: неизвестный уровень {cfg.log_level!r}, использован INFO")
        cfg.log_level = "INFO"
    bad = [p for p in cfg.hallucination_patterns if not isinstance(p, str)]
    if bad:
        warnings.append("hallucination_patterns: нестроковые элементы отброшены")
        cfg.hallucination_patterns = [p for p in cfg.hallucination_patterns if isinstance(p, str)]


_LEGACY_MODEL_FIELDS = {
    "repo", "compute_type", "beam_size", "language", "languages", "initial_prompt",
    "hotwords", "temperature_fallback", "compression_ratio_threshold", "log_prob_threshold",
    "no_speech_threshold", "adaptive_window",
}


def _warn_legacy(raw: dict[str, Any], warnings: list[str]) -> None:
    model = raw.get("model")
    if isinstance(model, dict) and (legacy := sorted(_LEGACY_MODEL_FIELDS.intersection(model))):
        warnings.append(
            "model: устаревшие параметры Whisper проигнорированы: "
            + ", ".join(legacy)
            + "; используется GigaAM-v4 RNN-T E2E INT8"
        )
    if "vad" in raw:
        warnings.append("vad: настройка удалена; тишина отсекается audio.silence_threshold")


def load_config(path: Path | None = None) -> tuple[Config, list[str]]:
    """Читает конфиг; при отсутствии создаёт с дефолтами, при ошибках не падает."""
    path = path if path is not None else config_path()
    cfg = Config()
    warnings: list[str] = []
    if not path.exists():
        write_config(cfg, path)
        return cfg, warnings
    try:
        # utf-8-sig, а не utf-8: Блокнот и PowerShell сохраняют файл с BOM,
        # на которой json падает — и весь конфиг молча заменяется дефолтами.
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        warnings.append(f"не удалось прочитать {path.name}: {exc}; использованы дефолты")
        return cfg, warnings
    if not isinstance(raw, dict):
        warnings.append(f"{path.name}: корень не объект; использованы дефолты")
        return cfg, warnings
    _warn_legacy(raw, warnings)
    _apply(cfg, raw, "", warnings)
    _validate(cfg, warnings)
    return cfg, warnings


def write_config(cfg: Config, path: Path | None = None) -> None:
    path = path if path is not None else config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(dataclasses.asdict(cfg), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
