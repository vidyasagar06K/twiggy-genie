from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


class GenieSettings(BaseSettings):

    genie_llm_api_key: SecretStr

    genie_llm_base_url: str = (
        "https://generativelanguage.googleapis.com/v1beta/openai/"
    )

    genie_llm_model: str = "gemini-3.5-flash-lite"

    genie_llm_timeout_seconds: int = Field(
        default=30,
        ge=5,
        le=120
    )

    genie_state_key: SecretStr | None = None

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env.genie",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True
    )


@lru_cache
def get_genie_settings() -> GenieSettings:

    return GenieSettings()