"""Runtime configuration loaded from environment variables and local `.env`."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env"
DEFAULT_CATALOG_PATH = REPO_ROOT / "data" / "catalog.json"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "outputs"


class Settings(BaseSettings):
    """Application settings for HW Architect.

    All paths are computed dynamically relative to the repository root so the
    package works identically from any clone location.
    """

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        allow_inf_nan=False,
    )

    lehmus_a4_api_key: SecretStr | None = Field(
        default=None,
        description="Bearer API key for University of Oulu Lehmus AI.",
    )
    lehmus_base_url: str = Field(
        default="https://api.lehmus-ai.oulu.fi/v1/responses",
        description="Lehmus AI /v1/responses endpoint URL.",
    )
    lehmus_model: str = Field(
        default="jwwqblcgkizlhxjjbkcp",
        description="Default Lehmus model ID (Gemma4 31B).",
    )
    lehmus_guardrail_model: str = Field(
        default="gpt-oss-safeguard-20b",
        description="Lehmus model ID for Tier 2 input safety classification.",
    )
    kicad_cli_path: str | None = Field(
        default=None,
        description="Optional explicit path to the kicad-cli executable.",
    )
    catalog_path: Path = Field(
        default=DEFAULT_CATALOG_PATH,
        description="Path to the local component catalog JSON file.",
    )
    default_output_dir: Path = Field(
        default=DEFAULT_OUTPUT_ROOT,
        description="Default parent directory for generated design bundles.",
    )
    http_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        description="HTTP request timeout in seconds for Lehmus AI calls.",
    )
    http_max_retries: int = Field(
        default=2,
        ge=0,
        le=5,
        description="Maximum bounded retries on transient 429/5xx network errors.",
    )

    def require_api_key(self) -> str:
        """Return the raw Lehmus API key or raise ValueError with setup guidance."""
        if self.lehmus_a4_api_key is None:
            raise ValueError(
                "LEHMUS_A4_API_KEY is not configured. Copy .env.example to .env and "
                "set LEHMUS_A4_API_KEY before running live Lehmus AI requests."
            )
        raw = self.lehmus_a4_api_key.get_secret_value().strip()
        if not raw or raw == "your_key_here":
            raise ValueError(
                "LEHMUS_A4_API_KEY is empty or still set to the placeholder value. "
                "Update .env with a valid Lehmus AI key."
            )
        return raw


def load_settings() -> Settings:
    """Create a fresh Settings instance from the current environment and `.env`."""
    return Settings()
