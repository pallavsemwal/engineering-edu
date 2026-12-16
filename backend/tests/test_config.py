import pytest

from app.core.config import Settings


def test_defaults_point_at_local_stack(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PROVEIT_ENV", "PROVEIT_DATABASE_URL", "PROVEIT_REDIS_URL"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.env == "local"
    assert "localhost:5432" in settings.database_url
    assert settings.redis_url.startswith("redis://")


def test_env_vars_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVEIT_ENV", "staging")
    monkeypatch.setenv("PROVEIT_DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    settings = Settings(_env_file=None)
    assert settings.env == "staging"
    assert settings.database_url == "postgresql+psycopg://u:p@db:5432/x"
