"""Application settings, read from environment variables.

Values come from real environment variables first, then from the `.env` file in the
repository root (never committed; see `.env.example`). Nothing secret has a default here.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# eldercare/backend/app/core/config.py -> parents[3] is the repository root (eldercare/)
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ElderCare API"
    environment: Literal["development", "test", "production"] = "development"
    # Required: e.g. postgresql+psycopg://eldercare:<password>@localhost:5432/eldercare
    database_url: str

    # Required: signs access tokens (HS256). At least 32 characters so the key is not
    # guessable; the app refuses to start without it. SecretStr hides it in logs/reprs.
    jwt_secret_key: SecretStr = Field(min_length=32)
    access_token_minutes: int = 15  # NFR-003
    refresh_token_days: int = 7  # architecture section 6

    # Required: private folder for uploaded documents (ADR-013). Checked below.
    storage_dir: Path

    # ADR-042: a doctor or physiotherapist who signs up stays pending (no patient access)
    # until an operator runs python -m app.approve_clinician. True approves them at sign-up;
    # for demonstrations only.
    auto_approve_clinicians: bool = False

    # Only for the demo seed script (never used by the running API).
    seed_demo_password: SecretStr | None = None

    # AI steps of the safety check (M5 point G). "none" switches them off; "fake" gives
    # test answers and is refused in production; "gemini" is the real provider (PR 3).
    llm_provider: Literal["none", "fake", "gemini"] = "none"
    # Google Gemini (LLM_PROVIDER=gemini). The key is personal and never committed; the
    # model is recorded with every AI warning. Only medicine names are ever sent.
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 10.0
    # The "AI warning, unverified" (FR-045a). Switched on on 2026-12-23: on the
    # elderly-relevant evaluation sample gemini-3.5-flash-lite flagged 20/20 Major pairs
    # (target at least 80%) and 2/30 negatives (limit 20%), which meets the ADR-027
    # point-F thresholds. On the earlier random sample, dominated by oncology and
    # biologic pairs, it reached only 45-55%; both results are in the M5 record. It still
    # needs a provider, so it does nothing while LLM_PROVIDER is "none".
    ai_warning_enabled: bool = True

    # Speech recognition for voice instructions (M7, ADR-028 as amended 2026-12-23).
    # "none" switches voice off; "fake" is for tests only; "whisper" runs a Whisper model
    # on this computer (needs the optional "voice" packages: pip install -e ".[voice]").
    # The model is a ready-made Egyptian Arabic whisper-small; our own fine-tuned model
    # can replace it here only: ASR_MODEL for a full model, ASR_ADAPTER for a LoRA adapter
    # folder applied on top of ASR_MODEL. Audio never leaves this computer.
    asr_provider: Literal["none", "fake", "whisper"] = "none"
    asr_model: str = "IbrahimAmin/code-switched-egyptian-arabic-whisper-small"
    asr_adapter: str | None = None

    @field_validator("storage_dir")
    @classmethod
    def _storage_is_private(cls, value: Path) -> Path:
        # Absolute, so it does not depend on where the server is started; outside the
        # repository, so patient files can never be committed by mistake.
        if not value.is_absolute():
            raise ValueError("STORAGE_DIR must be an absolute path.")
        resolved = value.resolve()
        if resolved.is_relative_to(REPO_ROOT):
            raise ValueError("STORAGE_DIR must be outside the repository.")
        return resolved

    @model_validator(mode="after")
    def _no_fake_ai_in_production(self) -> "Settings":
        # The app must never show test answers as if they came from a real model.
        if self.environment == "production" and self.llm_provider == "fake":
            raise ValueError("LLM_PROVIDER=fake is for tests only, not production.")
        if self.environment == "production" and self.asr_provider == "fake":
            raise ValueError("ASR_PROVIDER=fake is for tests only, not production.")
        return self

    @model_validator(mode="after")
    def _gemini_needs_a_key(self) -> "Settings":
        # Fail at startup rather than at the first doctor's search.
        if self.llm_provider == "gemini" and self.gemini_api_key is None:
            raise ValueError("LLM_PROVIDER=gemini needs GEMINI_API_KEY.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the settings object (created once, then reused)."""
    return Settings()
