"""Speech recognition behind one small interface (M7; FR-059; ADR-028 as amended).

Providers (setting ASR_PROVIDER):
- "none" (default): no speech recognition; `enabled` is False and voice uploads are
  refused with a clear error, so the doctor writes a plain-text instruction instead.
- "fake": deterministic answers for tests; refused when ENVIRONMENT=production.
- "whisper": a Whisper model run on this computer's CPU with Hugging Face
  `transformers`. The model is ASR_MODEL (a ready-made Egyptian Arabic whisper-small by
  default), optionally with a LoRA adapter from ASR_ADAPTER, so our own fine-tuned model
  can replace it by configuration only. Audio never leaves this computer.

An adapter raises AsrError when it cannot transcribe; the pipeline then marks the
recording failed and the doctor can retry, re-record or write plain text (FR-064).
"""

import io
import logging
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
MAX_SECONDS = 5 * 60  # FR-058
CHUNK_SECONDS = 30  # Whisper reads 30 seconds at a time


class AsrError(Exception):
    """Transcription failed. `code` is a short machine code shown to the doctor."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class AsrAdapter(Protocol):
    enabled: bool
    provider: str
    model_id: str

    def transcribe(self, audio: bytes) -> str:
        """The text spoken in an M4A recording (Arabic, English or both)."""


class NoAsr:
    enabled = False
    provider = "none"
    model_id = "none"

    def transcribe(self, audio: bytes) -> str:
        raise AsrError("asr_not_configured", "No speech recognition is configured.")


@dataclass
class FakeAsr:
    """For tests only: returns `text`, or raises AsrError(`fail`) when it is set."""

    text: str = "اكتب له كونكور اتنين ونص مللي مرة في اليوم بعد الفطار"
    fail: str | None = None
    calls: int = 0
    enabled: bool = True
    provider: str = "fake"
    model_id: str = "fake-asr"
    seen: list[bytes] = field(default_factory=list)

    def transcribe(self, audio: bytes) -> str:
        self.calls += 1
        self.seen.append(audio)
        if self.fail:
            raise AsrError(self.fail)
        return self.text


def decode_audio(data: bytes):
    """M4A (AAC) bytes -> mono float32 samples at 16 kHz. PyAV bundles its own FFmpeg,
    so no system install is needed."""
    import av  # optional "voice" packages
    import numpy as np

    try:
        container = av.open(io.BytesIO(data))
    except av.error.FFmpegError as exc:
        raise AsrError("audio_unreadable", "The recording cannot be read.") from exc
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
    parts = []
    with container:
        for frame in container.decode(audio=0):
            parts.extend(f.to_ndarray().reshape(-1) for f in resampler.resample(frame))
        parts.extend(f.to_ndarray().reshape(-1) for f in resampler.resample(None))
    if not parts:
        raise AsrError("audio_empty", "The recording has no sound.")
    samples = np.concatenate(parts).astype("float32")
    if len(samples) > (MAX_SECONDS + 1) * SAMPLE_RATE:
        raise AsrError("audio_too_long", "Recordings can be at most 5 minutes.")
    return samples


class WhisperAsr:
    """A Whisper model on the CPU, loaded on first use (a few seconds) and then kept."""

    enabled = True
    provider = "whisper"

    def __init__(self, model: str, adapter: str | None) -> None:
        self._model_name = model
        self._adapter = adapter
        self.model_id = model if adapter is None else f"{model}+{adapter}"
        self._lock = threading.Lock()
        self._loaded = None

    def _load(self):
        with self._lock:
            if self._loaded is None:
                from transformers import WhisperForConditionalGeneration, WhisperProcessor

                processor = WhisperProcessor.from_pretrained(self._model_name)
                model = WhisperForConditionalGeneration.from_pretrained(self._model_name)
                if self._adapter is not None:
                    from peft import PeftModel

                    model = PeftModel.from_pretrained(model, self._adapter)
                model.eval()
                self._loaded = (processor, model)
            return self._loaded

    def transcribe(self, audio: bytes) -> str:
        try:
            import torch

            samples = decode_audio(audio)
            processor, model = self._load()
        except ImportError as exc:  # the optional "voice" packages are not installed
            raise AsrError("asr_unavailable", "Speech recognition is not installed.") from exc
        except OSError as exc:  # the model could not be downloaded or read
            raise AsrError("asr_unavailable", "The speech model cannot be loaded.") from exc
        step = CHUNK_SECONDS * SAMPLE_RATE
        texts = []
        try:
            for start in range(0, len(samples), step):
                chunk = samples[start : start + step]
                features = processor.feature_extractor(
                    chunk, sampling_rate=SAMPLE_RATE, return_tensors="pt"
                ).input_features
                with torch.no_grad():
                    ids = model.generate(
                        input_features=features,
                        language="ar",
                        task="transcribe",
                        max_new_tokens=225,
                    )
                texts.append(processor.batch_decode(ids, skip_special_tokens=True)[0].strip())
        except Exception as exc:  # the model failed: report it, never crash the job
            raise AsrError("asr_failed", "Speech recognition failed.") from exc
        return " ".join(t for t in texts if t)


@lru_cache
def _whisper() -> AsrAdapter:
    settings = get_settings()
    return WhisperAsr(settings.asr_model, settings.asr_adapter)


def warm_up() -> threading.Thread | None:
    """With ASR_PROVIDER=whisper, load the model in a background thread at startup, so
    the first recording does not wait for it (the first load imports PyTorch and reads
    about 1 GB: minutes on a laptop). The server answers requests meanwhile; a failure
    here is only logged, and the job tries again on first use."""
    if get_settings().asr_provider != "whisper":
        return None

    def load() -> None:
        try:
            _whisper()._load()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - logged; the job reports its own failure
            logger.exception("speech model warm-up failed")

    thread = threading.Thread(target=load, name="asr-warm-up", daemon=True)
    thread.start()
    return thread


def get_asr() -> AsrAdapter:
    """FastAPI dependency: the configured provider. Tests override it."""
    provider = get_settings().asr_provider
    if provider == "fake":
        return FakeAsr()
    if provider == "whisper":
        return _whisper()
    return NoAsr()
