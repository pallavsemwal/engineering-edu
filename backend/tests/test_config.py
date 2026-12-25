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
    monkeypatch.setenv("PROVEIT_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PROVEIT_EMAIL_FROM", "hello@example.com")
    monkeypatch.setenv("PROVEIT_WEB_APP_URL", "https://app.example.com")
    monkeypatch.setenv("PROVEIT_SMTP_SECURITY", "starttls")
    monkeypatch.setenv("PROVEIT_STORAGE", "s3")
    monkeypatch.setenv("PROVEIT_STORAGE_BUCKET", "content")
    settings = Settings(_env_file=None)
    assert settings.env == "staging"
    assert settings.database_url == "postgresql+psycopg://u:p@db:5432/x"


@pytest.mark.parametrize(
    "missing",
    [
        "PROVEIT_DATABASE_URL",
        "PROVEIT_REDIS_URL",
        "PROVEIT_GOOGLE_CLIENT_ID",
        "PROVEIT_SMTP_HOST",
        "PROVEIT_EMAIL_FROM",
        "PROVEIT_WEB_APP_URL",
        "PROVEIT_SMTP_SECURITY",
        "PROVEIT_STORAGE",
        "PROVEIT_STORAGE_BUCKET",
    ],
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
        "PROVEIT_SMTP_HOST": "smtp.example.com",
        "PROVEIT_EMAIL_FROM": "hello@example.com",
        "PROVEIT_WEB_APP_URL": "https://app.example.com",
        "PROVEIT_SMTP_SECURITY": "starttls",
        "PROVEIT_STORAGE": "s3",
        "PROVEIT_STORAGE_BUCKET": "content",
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


def test_reads_the_model_for_each_job_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVEIT_LLM_TUTOR__PROVIDER", "openai")
    monkeypatch.setenv("PROVEIT_LLM_TUTOR__MODEL", "qwen3")
    monkeypatch.setenv("PROVEIT_LLM_TUTOR__BASE_URL", "http://localhost:11434/v1")

    settings = Settings(_env_file=None)

    assert settings.llm_tutor.provider == "openai"
    assert settings.llm_tutor.model == "qwen3"
    assert settings.llm_tutor.base_url == "http://localhost:11434/v1"
    assert settings.llm_draft.provider == "stand-in"


def test_gemini_needs_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVEIT_LLM_DRAFT__PROVIDER", "gemini")
    monkeypatch.setenv("PROVEIT_LLM_DRAFT__MODEL", "gemini-3.5-flash")
    with pytest.raises(ValueError, match="PROVEIT_GEMINI_API_KEY"):
        Settings(_env_file=None)


def test_the_stand_in_model_is_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVEIT_ENV", "production")
    monkeypatch.setenv("PROVEIT_DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    monkeypatch.setenv("PROVEIT_REDIS_URL", "redis://cache:6379/0")
    monkeypatch.setenv("PROVEIT_GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("PROVEIT_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("PROVEIT_EMAIL_FROM", "hello@example.com")
    monkeypatch.setenv("PROVEIT_WEB_APP_URL", "https://app.example.com")
    monkeypatch.setenv("PROVEIT_SMTP_SECURITY", "starttls")
    monkeypatch.setenv("PROVEIT_STORAGE", "s3")
    monkeypatch.setenv("PROVEIT_STORAGE_BUCKET", "content")
    with pytest.raises(ValueError, match="PROVEIT_LLM_TUTOR"):
        Settings(_env_file=None)


def test_openai_needs_a_key_but_a_local_copy_of_it_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROVEIT_LLM_CHECK__PROVIDER", "openai")
    monkeypatch.setenv("PROVEIT_LLM_CHECK__MODEL", "some-model")
    with pytest.raises(ValueError, match="PROVEIT_OPENAI_API_KEY"):
        Settings(_env_file=None)

    monkeypatch.setenv("PROVEIT_LLM_CHECK__BASE_URL", "http://localhost:11434/v1")
    Settings(_env_file=None)


def test_a_real_provider_needs_a_model_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVEIT_LLM_CHECK__PROVIDER", "openai")
    with pytest.raises(ValueError, match="PROVEIT_LLM_CHECK__MODEL"):
        Settings(_env_file=None)


def test_the_tutors_daily_rules_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "REPLIES_FREE": "20",
        "REPLIES_PREMIUM": "80",
        "NOTICE_FREE": "15",
        "NOTICE_PREMIUM": "null",
        "RESET_TIMEZONE": "Asia/Dubai",
        "COUNT_PARTIAL_REPLIES": "true",
    }.items():
        monkeypatch.setenv(f"PROVEIT_TUTOR_{name}", value)

    settings = Settings(_env_file=None)

    assert (settings.tutor_replies_free, settings.tutor_replies_premium) == (20, 80)
    assert (settings.tutor_notice_free, settings.tutor_notice_premium) == (15, None)
    assert settings.tutor_reset_timezone.key == "Asia/Dubai"
    assert settings.tutor_count_partial_replies

    monkeypatch.setenv("PROVEIT_TUTOR_RESET_TIMEZONE", "India")
    with pytest.raises(ValueError, match="tutor_reset_timezone"):
        Settings(_env_file=None)


def test_a_job_can_have_its_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROVEIT_GEMINI_API_KEY", "shared")
    for job in ("TUTOR", "DRAFT"):
        monkeypatch.setenv(f"PROVEIT_LLM_{job}__PROVIDER", "gemini")
        monkeypatch.setenv(f"PROVEIT_LLM_{job}__MODEL", "some-model")
    monkeypatch.setenv("PROVEIT_LLM_DRAFT__API_KEY", "its-own")

    settings = Settings(_env_file=None)

    assert settings.key_for(settings.llm_tutor) == "shared"
    assert settings.key_for(settings.llm_draft) == "its-own"
    assert "its-own" not in repr(settings)
