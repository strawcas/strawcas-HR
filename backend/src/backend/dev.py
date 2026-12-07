import uvicorn
from sqlalchemy.exc import ArgumentError

from backend.api import create_app
from backend.config import Settings


def main() -> None:
    try:
        app = create_app(Settings())
    except ArgumentError:
        raise SystemExit("Set DATABASE_URL to a valid development PostgreSQL URL.") from None
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False, proxy_headers=False)
