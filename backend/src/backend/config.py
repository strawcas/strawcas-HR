from pathlib import Path
from typing import Self

from pydantic import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

NEMOTRON_FREE = "nvidia/nemotron-3.5-super-vl:free"
LUNA = "openai/gpt-6-luna-20260922"
JEV = "typesafe/jev-1.14"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_file=".env")

    app_env: str = "development"
    database_url: str = ""
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_service_role_key: str = ""
    supabase_bucket: str = ""
    dev_supabase_project_ref: str = ""
    dev_database_host: str = ""
    dev_database_user: str = ""
    dev_database_name: str = "postgres"
    dev_organization_name: str = "Strawcas Demo"
    dev_admin_email: str = ""
    app_origin: str = "http://localhost:5173"
    paddle_environment: str = ""
    paddle_client_token: str = ""
    paddle_api_key: SecretStr = SecretStr("")
    paddle_webhook_secret: SecretStr = SecretStr("")
    paddle_sandbox_product_id: str = ""
    paddle_sandbox_prices: str = ""
    paddle_sandbox_checkout_url: str = ""
    paddle_sandbox_webhook_url: str = ""
    paddle_sandbox_destination_id: str = ""
    submission_limit: int = 12
    submission_window_seconds: int = 600
    demo_submission_limit: PositiveInt = 5
    demo_submission_window_seconds: PositiveInt = 600
    smtp_host: str = "smtp.hostinger.com"
    smtp_port: PositiveInt = 465
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_use_ssl: bool = True
    smtp_timeout_seconds: PositiveInt = 10
    openrouter_key: SecretStr = SecretStr("")
    openrouter_eval_key: SecretStr = SecretStr("")
    openrouter_extraction_model: str = LUNA
    openrouter_screening_model: str = LUNA
    openrouter_judge_model: str = JEV
    openrouter_provider: str = "openai"
    openrouter_extraction_provider: str = ""
    openrouter_screening_provider: str = ""
    openrouter_requests_per_minute: PositiveInt = 50
    openrouter_requests_per_24_hours: PositiveInt = 900
    openrouter_max_concurrent_requests: PositiveInt = 25
    openrouter_free_account_daily_limit: PositiveInt = 50
    openrouter_verified_extraction_model: str = ""
    openrouter_verified_screening_model: str = ""
    openrouter_verified_provider: str = ""
    openrouter_privacy_verified: bool = False
    screening_synthetic_organization_id: str = ""
    screening_eval_budget_usd: str = "0"
    screening_max_elapsed_seconds: PositiveInt = 172800
    screening_max_active_seconds: PositiveInt = 180
    screening_model_timeout_seconds: PositiveInt = 45
    screening_max_attempts: PositiveInt = 2
    screening_max_model_calls: PositiveInt = 8
    screening_max_tool_calls: PositiveInt = 12
    screening_max_input_tokens_per_call: PositiveInt = 16_000
    screening_max_output_tokens_per_call: PositiveInt = 4_096
    screening_max_total_tokens: PositiveInt = 64_000
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_base_url: str = ""

    def provider_for(self, *, extraction: bool) -> str:
        provider = (
            self.openrouter_extraction_provider
            if extraction
            else self.openrouter_screening_provider
        )
        return provider or self.openrouter_provider

    def uses_free_model(self) -> bool:
        return any(
            model.endswith(":free")
            for model in (self.openrouter_extraction_model, self.openrouter_screening_model)
        )

    @classmethod
    def isolated(cls, database: str | Path = ":memory:") -> Self:
        return cls.model_construct(
            app_env="test",
            database_url=URL.create("sqlite+pysqlite", database=str(database)).render_as_string(),
            openrouter_extraction_model=NEMOTRON_FREE,
            openrouter_screening_model=NEMOTRON_FREE,
            openrouter_provider="nvidia",
        )
