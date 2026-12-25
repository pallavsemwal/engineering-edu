from decimal import Decimal
from typing import Literal, Self
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Defaults that only make sense on a developer's machine.
REQUIRED_OUTSIDE_LOCAL = (
    "database_url",
    "redis_url",
    "google_client_id",
    "smtp_host",
    "email_from",
    "web_app_url",
)

LLM_JOBS = ("tutor", "tutor_decide", "draft", "check")


class ModelSettings(BaseModel):
    """The AI model for one job. For example, PROVEIT_LLM_TUTOR__MODEL sets the tutor's model."""

    # "openai" also covers every service that copies OpenAI's format, such as Ollama.
    provider: Literal["stand-in", "gemini", "openai"] = "stand-in"
    model: str = ""
    # Where requests go, so this also decides the region. Empty means the provider's own address.
    base_url: str = ""
    api_key: SecretStr = SecretStr("")  # only if this job needs a different key
    input_price: Decimal = Decimal(0)  # rupees for a million tokens
    output_price: Decimal = Decimal(0)


class Settings(BaseSettings):
    """Runtime settings, read from environment variables (prefix PROVEIT_) or .env."""

    model_config = SettingsConfigDict(
        env_prefix="PROVEIT_",
        env_file=".env",
        env_nested_delimiter="__",
        env_parse_none_str="null",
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

    # We promise deletion within 7 days. At most 6 leaves a day for retries if the job fails.
    deletion_wait_days: float = Field(default=6, ge=0, le=6)

    consent_link_days: float = 7
    consent_requests_per_day: int = 3  # for each student
    guardian_emails_per_day: int = 5  # to each address
    web_app_url: str = "http://localhost:8000/dev"  # links in emails start with this

    # Email. The provider must handle messages in India. Locally, Mailpit catches everything.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_security: Literal["none", "starttls", "tls"] = "none"
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = "ProveIt <no-reply@localhost>"

    attempt_open_days: float = Field(default=30, gt=0)  # without work, then it is read-only

    # The full solution opens after this many Hints, and then this many more tries.
    solution_needs_hints: int = Field(default=4, ge=0, le=4)
    solution_needs_tries: int = Field(default=1, ge=0)

    tutor_turns_remembered: int = Field(default=12, ge=0)  # how many go back to the AI
    tutor_message_length: int = 2000
    tutor_messages_per_minute: int = 10  # for each student
    tutor_reply_seconds: float = 90  # for the whole reply

    # Tutor replies a day. A student is told how many are left once they have had this many, or
    # never if the notice is null.
    tutor_replies_free: int = Field(default=15, ge=0)
    tutor_replies_premium: int = Field(default=60, ge=0)
    tutor_notice_free: int | None = Field(default=None, ge=0)
    tutor_notice_premium: int | None = Field(default=50, ge=0)
    tutor_reset_timezone: ZoneInfo = ZoneInfo("Asia/Kolkata")  # a day starts at midnight here
    tutor_count_partial_replies: bool = False  # ones that failed after something was shown

    content_upload_max_mb: float = 20

    # Where images are kept. "s3" is any service that speaks Amazon S3's format, in an India region.
    storage: Literal["folder", "s3"] = "folder"
    storage_folder: str = "storage"
    storage_bucket: str = ""
    storage_endpoint: str = ""  # empty means Amazon's own
    storage_region: str = "ap-south-1"
    storage_access_key: str = ""  # leave both keys empty to use the machine's own permission
    storage_secret_key: SecretStr = SecretStr("")
    image_link_minutes: int = Field(default=10, ge=1)

    cache_prefix: str = "cache"
    job_queue: str = "arq:queue"

    llm_tutor: ModelSettings = ModelSettings()  # talking with students
    llm_tutor_decide: ModelSettings = ModelSettings()  # choosing what helps next
    llm_draft: ModelSettings = ModelSettings()  # drafting Problems
    llm_check: ModelSettings = ModelSettings()  # checking answers in drafts
    gemini_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: float = 30  # for each try
    llm_retry_seconds: float = 1  # before the second try, then doubles

    def model_for(self, job: Literal["tutor", "tutor_decide", "draft", "check"]) -> ModelSettings:
        model: ModelSettings = getattr(self, f"llm_{job}")
        return model

    def key_for(self, model: ModelSettings) -> str:
        shared = self.gemini_api_key if model.provider == "gemini" else self.openai_api_key
        return (model.api_key or shared).get_secret_value()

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
        if self.env != "local" and self.smtp_security == "none":
            raise ValueError("Set PROVEIT_SMTP_SECURITY to starttls or tls: emails hold names")
        if self.env != "local" and self.storage == "folder":
            raise ValueError("Set PROVEIT_STORAGE to s3: a server's own folder isn't kept")
        if self.storage == "s3" and not self.storage_bucket:
            raise ValueError("Set PROVEIT_STORAGE_BUCKET")
        return self

    @model_validator(mode="after")
    def _require_complete_models(self) -> Self:
        for job in LLM_JOBS:
            model: ModelSettings = getattr(self, f"llm_{job}")
            name = f"PROVEIT_LLM_{job.upper()}"
            if model.provider == "stand-in":
                if self.env == "production":
                    raise ValueError(f"Set {name}__PROVIDER. Production needs a real model")
                continue
            if not model.model:
                raise ValueError(f"Set {name}__MODEL")
            # Services that copy OpenAI's format, such as Ollama, may not need a key.
            needs_key = model.provider == "gemini" or not model.base_url
            if needs_key and not self.key_for(model):
                raise ValueError(f"Set PROVEIT_{model.provider.upper()}_API_KEY for {name}")
        return self


settings = Settings()
