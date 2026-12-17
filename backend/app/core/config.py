from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Defaults that only make sense on a developer's machine.
REQUIRED_OUTSIDE_LOCAL = ("database_url", "redis_url", "google_client_id")


class Settings(BaseSettings):
    """Runtime settings, read from environment variables (prefix PROVEIT_) or .env."""

    model_config = SettingsConfigDict(
        env_prefix="PROVEIT_",
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,  # settings hold passwords
    )

    env: Literal["local", "staging", "production"] = "local"
    database_url: str = "postgresql+psycopg://proveit:proveit@localhost:5432/proveit"
    redis_url: str = "redis://localhost:6379/0"

    google_client_id: str = ""
    google_keys_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    sign_in_attempts_per_minute: int = 30  # for each address; a whole school can share one
    session_days: int = 30

    @model_validator(mode="after")
    def _require_settings_outside_local(self) -> Self:
        missing = [
            name
            for name in REQUIRED_OUTSIDE_LOCAL
            if name not in self.model_fields_set or not getattr(self, name)
        ]
        if self.env != "local" and missing:
            names = ", ".join(f"PROVEIT_{name.upper()}" for name in missing)
            raise ValueError(f"Set these before starting in {self.env}: {names}")
        return self


settings = Settings()
