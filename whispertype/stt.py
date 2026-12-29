"""Распознавание речи: GigaAM-v4 RNN-T E2E в ONNX Runtime на CPU."""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from .config import ModelConfig, resolve_cpu_threads

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
MODEL_ID = "gigaam-v4-e2e-rnnt"
MODEL_REPO = "istupakov/gigaam-v4-onnx"
MODEL_REVISION = "ca06ac6f19de8e321a12e6a7804fc0975a04d293"
MODEL_DIR_NAME = "gigaam-v4-e2e-rnnt-int8"
MODEL_FILES = (
    "config.json",
    "v4_rnnt_encoder.int8.onnx",
    "v4_rnnt_e2e_decoder.int8.onnx",
    "v4_rnnt_e2e_joint.int8.onnx",
    "v4_rnnt_e2e_vocab.txt",
)
MODEL_DOWNLOAD_BYTES = 252_558_494
MODEL_DOWNLOAD_MB = round(MODEL_DOWNLOAD_BYTES / 1_000_000)
MODEL_INFO = f"GigaAM-v4 RNN-T E2E (ONNX Runtime, CPU, INT8, ~{MODEL_DOWNLOAD_MB} МБ)"

# Full-context экспорт принимает до ~400 с. Предел 25 с здесь ограничивает не модель,
# а ожидание общего замка между фоновым куском и финальным хвостом записи.
MAX_STREAM_CHUNK_SECONDS = 25


def normalize_audio(audio: np.ndarray, target_peak: float = 0.95) -> np.ndarray:
    """Снимает постоянную составляющую и подтягивает пик к target_peak."""
    if audio.size == 0:
        return audio
    centred = audio - float(np.mean(audio))
    peak = float(np.max(np.abs(centred)))
    if peak < 1e-4:  # практически тишина: усиливать нечего, вылезет только шум
        return centred.astype(np.float32, copy=False)
    return (centred * (target_peak / peak)).astype(np.float32, copy=False)


class Transcriber:
    def __init__(self, cfg: ModelConfig, models_dir: Path) -> None:
        self._cfg = cfg
        self._model_dir = models_dir / MODEL_DIR_NAME
        self._model: Any = None
        self._lock = threading.Lock()

    def is_cached(self) -> bool:
        """В каталоге есть все файлы выбранного INT8-экспорта, и они непустые."""
        return all(
            (path := self._model_dir / name).is_file() and path.stat().st_size > 0
            for name in MODEL_FILES
        )

    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
        # Тяжёлые импорты откладываем, чтобы трей появлялся мгновенно.
        import onnx_asr
        import onnxruntime as ort

        offline = self.is_cached()
        if not offline:
            from huggingface_hub import snapshot_download

            self._model_dir.mkdir(parents=True, exist_ok=True)
            log.info("скачивание %s, ревизия %s", MODEL_REPO, MODEL_REVISION)
            snapshot_download(
                repo_id=MODEL_REPO,
                revision=MODEL_REVISION,
                allow_patterns=list(MODEL_FILES),
                local_dir=self._model_dir,
            )
            if not self.is_cached():
                raise RuntimeError("после загрузки не найден полный набор файлов модели")

        threads = resolve_cpu_threads(self._cfg.cpu_threads)
        log.info(
            "загрузка %s (INT8, threads=%d%s, offline=%s)",
            MODEL_ID, threads, " авто" if self._cfg.cpu_threads is None else "", offline,
        )
        started = time.perf_counter()
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        ort.disable_telemetry_events()
        self._model = onnx_asr.load_model(
            MODEL_ID,
            path=self._model_dir,
            quantization="int8",
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        log.info("модель загружена за %.1f с", time.perf_counter() - started)

    def warm_up(self) -> None:
        started = time.perf_counter()
        self.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32))
        log.info("прогрев модели завершён за %.1f с", time.perf_counter() - started)

    def transcribe(self, audio: np.ndarray) -> str:
        if self._cfg.normalize_audio:
            audio = normalize_audio(audio)
        audio = np.ascontiguousarray(audio, dtype=np.float32)
        with self._lock:
            if self._model is None:
                raise RuntimeError("модель не загружена")
            return self._model.recognize(audio, sample_rate=SAMPLE_RATE).strip()

    def unload(self) -> None:
        with self._lock:
            self._model = None
