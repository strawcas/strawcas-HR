from unittest.mock import Mock

import pytest
from backend.config import Settings

from backend import reset_db


def test_reset_refuses_wrong_target_or_confirmation(monkeypatch) -> None:
    settings = Settings.isolated()
    connect = Mock()
    monkeypatch.setattr(reset_db, "engine_for", connect)

    with pytest.raises(ValueError, match="development"):
        reset_db.run(settings, "example", None)

    settings.app_env = "development"
    settings.database_url = "postgresql://postgres@db.example.supabase.co/postgres"
    settings.dev_database_host = "db.example.supabase.co"
    settings.dev_database_user = "postgres"
    settings.dev_supabase_project_ref = "example"
    settings.supabase_url = "https://example.supabase.co"

    with pytest.raises(ValueError, match="confirmation"):
        reset_db.run(settings, "different-project", None)

    monkeypatch.setenv("PGHOSTADDR", "127.0.0.1")
    with pytest.raises(ValueError, match="PGHOSTADDR"):
        reset_db.run(settings, "example", None)
    connect.assert_not_called()
