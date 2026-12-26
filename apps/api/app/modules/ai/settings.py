"""Module-local AI configuration. AI stays disabled unless explicitly enabled."""

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AISettings(BaseSettings):
    """AI boundary settings read from AI_* environment variables."""

    model_config = SettingsConfigDict(env_prefix="AI_", env_file=None, extra="ignore")

    enabled: bool = False
    provider: str = "disabled"
    model: str | None = None
    max_snippets: int = Field(default=8, ge=1, le=20)
    max_prompt_chars: int = Field(default=2000, ge=1, le=8000)
    max_draft_chars: int = Field(default=20000, ge=500, le=50000)

    @field_validator("provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        return normalized or "disabled"

    @field_validator("model")
    @classmethod
    def normalize_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @property
    def is_active(self) -> bool:
        return self.enabled and self.provider != "disabled"
