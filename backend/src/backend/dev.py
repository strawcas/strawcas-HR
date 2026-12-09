import uvicorn
from sqlalchemy.exc import ArgumentError

from backend.api import create_app
from backend.config import Settings
from backend.openrouter import OpenRouter


def main() -> None:
    try:
        settings = Settings()
        router = OpenRouter(settings)
        if settings.uses_free_model() and settings.openrouter_key.get_secret_value():
            settings.openrouter_free_account_daily_limit = router.daily_limit()
        app = create_app(settings, openrouter=router)
    except ArgumentError:
        raise SystemExit("Set DATABASE_URL to a valid development PostgreSQL URL.") from None
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False, proxy_headers=False)
