import os
import subprocess
import sys
from pathlib import Path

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
    monkeypatch.setenv("PROVEIT_REDIS_URL", "redis://cache:6379/0")
    monkeypatch.setenv("PROVEIT_GOOGLE_CLIENT_ID", "client-id")
    settings = Settings(_env_file=None)
    assert settings.env == "staging"
    assert settings.database_url == "postgresql+psycopg://u:p@db:5432/x"


@pytest.mark.parametrize(
    "missing", ["PROVEIT_DATABASE_URL", "PROVEIT_REDIS_URL", "PROVEIT_GOOGLE_CLIENT_ID"]
)
def test_refuses_to_start_outside_local_when_a_setting_is_missing(
    missing: str, tmp_path: Path
) -> None:
    """Start the app as a deployment would, from a folder with no .env file to fall back on."""
    env = os.environ | {
        "PYTHONPATH": str(Path(__file__).resolve().parent.parent),
        "PROVEIT_ENV": "production",
        "PROVEIT_DATABASE_URL": "postgresql+psycopg://u:hunter2@db:5432/x",
        "PROVEIT_REDIS_URL": "redis://:hunter2@cache:6379/0",
        "PROVEIT_GOOGLE_CLIENT_ID": "client-id",
    }
    del env[missing]

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", "import app.main"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert missing in result.stderr
    assert "hunter2" not in result.stderr


def test_rejects_an_unknown_environment_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """A typo such as "prod" must not quietly switch off the production checks."""
    monkeypatch.setenv("PROVEIT_ENV", "prod")
    with pytest.raises(ValueError, match="env"):
        Settings(_env_file=None)
