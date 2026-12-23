"""The speech adapter (M7; ADR-028 as amended). No model is loaded here: tests and CI
use the fake adapter, and the real Whisper model is checked by hand (milestone record)."""

import pytest
from pydantic import ValidationError

from app.adapters import asr
from app.core.config import Settings


def settings(tmp_path, **values) -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql://x",
        jwt_secret_key="k" * 32,
        storage_dir=tmp_path,
        **values,
    )


def test_no_provider_is_disabled_and_explains(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "get_settings", lambda: settings(tmp_path))
    adapter = asr.get_asr()
    assert adapter.enabled is False
    with pytest.raises(asr.AsrError) as caught:
        adapter.transcribe(b"x")
    assert caught.value.code == "asr_not_configured"


def test_fake_provider_is_refused_in_production(tmp_path):
    with pytest.raises(ValidationError, match="ASR_PROVIDER=fake"):
        settings(tmp_path, environment="production", asr_provider="fake")


def test_whisper_model_and_adapter_come_from_settings(tmp_path, monkeypatch):
    """Our own fine-tuned model replaces the ready-made one by configuration only."""
    monkeypatch.setattr(
        asr,
        "get_settings",
        lambda: settings(
            tmp_path,
            asr_provider="whisper",
            asr_model="openai/whisper-small",
            asr_adapter="models/eldercare-lora",
        ),
    )
    asr._whisper.cache_clear()
    try:
        adapter = asr.get_asr()
        assert isinstance(adapter, asr.WhisperAsr)
        assert adapter.model_id == "openai/whisper-small+models/eldercare-lora"
        assert adapter is asr.get_asr()  # loaded once, then kept
    finally:
        asr._whisper.cache_clear()


def test_the_default_model_is_the_chosen_egyptian_whisper(tmp_path):
    assert settings(tmp_path).asr_model == "IbrahimAmin/code-switched-egyptian-arabic-whisper-small"


def test_missing_voice_packages_are_a_clear_failure(monkeypatch):
    """Without the optional "voice" packages the job fails with a code, never crashes."""
    import builtins

    real_import = builtins.__import__

    def no_torch(name, *args, **kwargs):
        if name in ("torch", "av"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_torch)
    with pytest.raises(asr.AsrError) as caught:
        asr.WhisperAsr("openai/whisper-small", None).transcribe(b"x")
    assert caught.value.code == "asr_unavailable"


def test_warm_up_runs_only_for_whisper(tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "get_settings", lambda: settings(tmp_path))
    assert asr.warm_up() is None  # no thread, nothing loaded

    loaded = []

    class Model:
        def _load(self):
            loaded.append(True)

    monkeypatch.setattr(asr, "get_settings", lambda: settings(tmp_path, asr_provider="whisper"))
    monkeypatch.setattr(asr, "_whisper", lambda: Model())
    thread = asr.warm_up()
    thread.join(timeout=5)
    assert loaded == [True]
