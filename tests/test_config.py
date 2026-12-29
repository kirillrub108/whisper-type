from __future__ import annotations

import json
from pathlib import Path

from whispertype.config import Config, load_config, write_config


def test_missing_file_creates_defaults(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    cfg, warnings = load_config(path)
    assert warnings == []
    assert path.exists()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert set(raw["model"]) == {"cpu_threads", "normalize_audio"}
    assert "vad" not in raw
    assert cfg.model.cpu_threads is None
    assert cfg.model.normalize_audio is True
    assert cfg.hotkey.mode == "toggle"


def test_broken_json_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    cfg, warnings = load_config(path)
    assert len(warnings) == 1
    assert cfg == Config()


def test_partial_override(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"model": {"normalize_audio": False}, "hotkey": {"combo": "ctrl+alt+space"}}),
        encoding="utf-8",
    )
    cfg, warnings = load_config(path)
    assert warnings == []
    assert cfg.model.normalize_audio is False
    assert cfg.hotkey.combo == "ctrl+alt+space"
    assert cfg.model.cpu_threads is None  # остальное — дефолты


def test_wrong_type_keeps_default(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"model": {"cpu_threads": "six"}, "sounds": 1}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.model.cpu_threads is None  # дефолт — автоподбор
    assert cfg.sounds is True
    assert len(warnings) == 2


def test_out_of_range_values_clamped(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"streaming": {"chunk_seconds": 99}, "hotkey": {"mode": "weird"}}),
        encoding="utf-8",
    )
    cfg, warnings = load_config(path)
    assert cfg.streaming.chunk_seconds == 8
    assert cfg.hotkey.mode == "toggle"
    assert len(warnings) == 2


def test_non_dict_root(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("[1, 2]", encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg == Config()
    assert len(warnings) == 1


def test_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    cfg = Config()
    cfg.inject.append_space = True
    cfg.audio.input_device = "Микрофон (USB)"
    write_config(cfg, path)
    loaded, warnings = load_config(path)
    assert warnings == []
    assert loaded == cfg


def test_bad_hallucination_items_dropped(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"hallucination_patterns": ["ok", 5, None]}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.hallucination_patterns == ["ok"]
    assert len(warnings) == 1


def test_cpu_threads_explicit_value_wins(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from whispertype import config as cfg_mod

    monkeypatch.setattr(cfg_mod.os, "cpu_count", lambda: 12)
    assert cfg_mod.resolve_cpu_threads(4) == 4


def test_cpu_threads_auto_leaves_cpus_free(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from whispertype import config as cfg_mod

    monkeypatch.setattr(cfg_mod.os, "cpu_count", lambda: 12)
    assert cfg_mod.resolve_cpu_threads(None) == 10
    monkeypatch.setattr(cfg_mod.os, "cpu_count", lambda: 8)
    assert cfg_mod.resolve_cpu_threads(None) == 6


def test_cpu_threads_auto_never_below_one(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from whispertype import config as cfg_mod

    # Одноядерная машина: logical - 2 ушло бы в ноль
    monkeypatch.setattr(cfg_mod.os, "cpu_count", lambda: 1)
    assert cfg_mod.resolve_cpu_threads(None) == 1


def test_cpu_threads_auto_when_cpu_count_unknown(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from whispertype import config as cfg_mod

    monkeypatch.setattr(cfg_mod.os, "cpu_count", lambda: None)
    assert cfg_mod.resolve_cpu_threads(None) == 2


def test_cpu_threads_null_stays_auto(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"model": {"cpu_threads": None}}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert warnings == []
    assert cfg.model.cpu_threads is None


def test_cpu_threads_zero_falls_back_to_auto(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"model": {"cpu_threads": 0}}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.model.cpu_threads is None
    assert len(warnings) == 1


def test_chunk_seconds_above_stream_ceiling_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"streaming": {"chunk_seconds": 29}}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.streaming.chunk_seconds == 8
    assert len(warnings) == 1


def test_silence_threshold_default() -> None:
    assert Config().audio.silence_threshold == 0.005


def test_silence_threshold_out_of_range_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"audio": {"silence_threshold": 1.5}}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.audio.silence_threshold == 0.005
    assert len(warnings) == 1


def test_silence_threshold_zero_allowed(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"audio": {"silence_threshold": 0.0}}), encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.audio.silence_threshold == 0.0
    assert warnings == []


def test_legacy_whisper_config_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    original = json.dumps(
        {
            "model": {
                "repo": "deepdml/faster-whisper-large-v3-turbo-ct2",
                "compute_type": "int8_float32",
                "cpu_threads": 8,
                "beam_size": 5,
                "language": "ru",
                "languages": ["ru", "en"],
                "initial_prompt": "Docker",
                "hotwords": None,
                "temperature_fallback": True,
                "compression_ratio_threshold": 2.4,
                "log_prob_threshold": -1.0,
                "no_speech_threshold": 0.6,
                "normalize_audio": False,
                "adaptive_window": True,
            },
            "vad": {"enabled": True, "threshold": 0.35},
            "hotkey": {"combo": "f9"},
        },
        ensure_ascii=False,
    )
    path.write_text(original, encoding="utf-8")
    cfg, warnings = load_config(path)
    assert cfg.model.cpu_threads == 8
    assert cfg.model.normalize_audio is False
    assert cfg.hotkey.combo == "f9"
    assert len(warnings) == 2
    assert "GigaAM-v4" in warnings[0]
    assert "vad" in warnings[1]
    assert path.read_text(encoding="utf-8") == original


def test_config_with_utf8_bom_is_read(tmp_path: Path) -> None:
    # Блокнот Windows и PowerShell сохраняют UTF-8 с BOM
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"model": {"cpu_threads": 8}, "hotkey": {"combo": "f9"}}),
        encoding="utf-8-sig",
    )
    cfg, warnings = load_config(path)
    assert warnings == []
    assert cfg.model.cpu_threads == 8
    assert cfg.hotkey.combo == "f9"
