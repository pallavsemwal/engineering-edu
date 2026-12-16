from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings, read from environment variables (prefix PROVEIT_) or .env."""

    model_config = SettingsConfigDict(env_prefix="PROVEIT_", env_file=".env", extra="ignore")

    env: str = "local"
    database_url: str = "postgresql+psycopg://proveit:proveit@localhost:5432/proveit"
    redis_url: str = "redis://localhost:6379/0"


settings = Settings()
