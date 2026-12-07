from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from backend.api import create_app
from backend.config import Settings
from backend.db import Base
from backend.offline import OfflineAuth, OfflineStorage, demo_staff


def main() -> None:
    with TemporaryDirectory(prefix="strawcas-browser-") as folder:
        settings = Settings.isolated(Path(folder) / "pilot.sqlite3")
        settings.supabase_url = "http://localhost:5181"
        settings.supabase_publishable_key = "sb_publishable_offline"
        app = create_app(settings, OfflineAuth(), OfflineStorage())
        with app.state.session_factory() as db:
            Base.metadata.create_all(db.get_bind())
            demo_staff(db)
        uvicorn.run(app, host="127.0.0.1", port=8011, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
