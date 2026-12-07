from pathlib import Path
from typing import Self

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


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
    submission_limit: int = 12
    submission_window_seconds: int = 600

    @classmethod
    def isolated(cls, database: str | Path = ":memory:") -> Self:
        return cls.model_construct(
            app_env="test",
            database_url=URL.create("sqlite+pysqlite", database=str(database)).render_as_string(),
        )
