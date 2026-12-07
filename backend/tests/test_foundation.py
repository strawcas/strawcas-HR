import sys

import pytest
from backend.api import create_app
from backend.config import Settings
from backend.db import engine_for
from backend.maintenance import development_target
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend import dev, maintenance, postgres_check, test_server


def test_health_and_sqlite(monkeypatch) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "unused")
    settings = Settings.isolated()
    assert not settings.supabase_service_role_key
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
    engine = engine_for(settings.database_url)
    with engine.connect() as conn:
        assert conn.scalar(text("PRAGMA foreign_keys")) == 1
    engine.dispose()


def test_seed_guard(monkeypatch) -> None:
    settings = Settings.isolated()
    with pytest.raises(ValueError, match="development"):
        development_target(settings)
    settings.app_env = "development"
    settings.dev_supabase_project_ref = "example"
    settings.supabase_url = "https://example.supabase.co"
    settings.dev_database_host = "db.example.supabase.co"
    settings.dev_database_user = "postgres"
    settings.database_url = "postgresql://postgres@db.different.supabase.co/postgres"
    with pytest.raises(ValueError, match="development"):
        development_target(settings)
    settings.database_url = "postgresql://postgres@db.example.supabase.co/postgres?host=wrong"
    with pytest.raises(ValueError, match="development"):
        development_target(settings)
    settings.database_url = "postgresql://postgres@db.example.supabase.co/postgres"
    assert development_target(settings).database == "postgres"
    with pytest.raises(ValueError, match="service role"):
        maintenance.run("setup", settings)
    settings.supabase_service_role_key = "unused"
    with pytest.raises(ValueError, match="test inbox"):
        maintenance.run("setup", settings)
    monkeypatch.setattr(maintenance, "Settings", lambda: Settings.isolated())
    monkeypatch.setattr(sys, "argv", ["maintenance", "seed"])
    with pytest.raises(SystemExit) as result:
        maintenance.main()
    assert result.value.code == 1


def test_launch_commands(monkeypatch) -> None:
    servers = []
    commands = []
    monkeypatch.setattr(dev, "Settings", Settings.isolated)

    def exercise_lifespan(app, **options):
        with TestClient(app) as client:
            assert client.get("/api/health").status_code == 200
        servers.append(options)

    monkeypatch.setattr(dev.uvicorn, "run", exercise_lifespan)
    dev.main()
    test_server.main()
    assert [options["port"] for options in servers] == [8000, 8011]
    monkeypatch.setattr(postgres_check.subprocess, "run", lambda args, **kw: commands.append(args))
    monkeypatch.setattr(
        postgres_check.subprocess, "check_output", lambda *args, **kw: "127.0.0.1:54321"
    )
    postgres_check.main()
    assert commands[-1][0:2] == ["docker", "stop"]
