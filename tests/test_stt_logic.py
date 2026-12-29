from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from whispertype.config import ModelConfig
from whispertype.stt import MODEL_DIR_NAME, MODEL_FILES, Transcriber, normalize_audio


def test_quiet_audio_amplified() -> None:
    quiet = (np.sin(np.linspace(0, 20, 1000)) * 0.02).astype(np.float32)
    result = normalize_audio(quiet)
    assert 0.9 < float(np.max(np.abs(result))) <= 0.96


def test_loud_audio_scaled_down() -> None:
    loud = (np.sin(np.linspace(0, 20, 1000)) * 3.0).astype(np.float32)
    assert float(np.max(np.abs(normalize_audio(loud)))) <= 0.96


def test_dc_offset_removed() -> None:
    offset = (np.sin(np.linspace(0, 20, 1000)) * 0.1 + 0.5).astype(np.float32)
    assert abs(float(np.mean(normalize_audio(offset)))) < 1e-3


def test_silence_not_amplified() -> None:
    silence = np.zeros(1000, dtype=np.float32)
    assert float(np.max(np.abs(normalize_audio(silence)))) < 1e-4


def test_empty_audio() -> None:
    assert normalize_audio(np.zeros(0, dtype=np.float32)).size == 0


def test_normalize_keeps_float32() -> None:
    assert normalize_audio(np.array([0.1, -0.2], dtype=np.float32)).dtype == np.float32


def test_cache_requires_every_onnx_file(tmp_path: Path) -> None:
    transcriber = Transcriber(ModelConfig(), tmp_path)
    model_dir = tmp_path / MODEL_DIR_NAME
    model_dir.mkdir()
    assert not transcriber.is_cached()
    for name in MODEL_FILES:
        (model_dir / name).write_bytes(b"model")
    assert transcriber.is_cached()


def test_cache_rejects_empty_required_file(tmp_path: Path) -> None:
    transcriber = Transcriber(ModelConfig(), tmp_path)
    model_dir = tmp_path / MODEL_DIR_NAME
    model_dir.mkdir()
    for name in MODEL_FILES:
        (model_dir / name).write_bytes(b"model")
    (model_dir / MODEL_FILES[0]).write_bytes(b"")
    assert not transcriber.is_cached()


def test_whisper_model_bin_does_not_mark_gigaam_cached(tmp_path: Path) -> None:
    transcriber = Transcriber(ModelConfig(), tmp_path)
    (tmp_path / "old").mkdir()
    (tmp_path / "old" / "model.bin").write_bytes(b"old")
    assert not transcriber.is_cached()


def test_transcribe_requires_loaded_model(tmp_path: Path) -> None:
    transcriber = Transcriber(ModelConfig(), tmp_path)
    with pytest.raises(RuntimeError, match="модель не загружена"):
        transcriber.transcribe(np.zeros(16000, dtype=np.float32))
