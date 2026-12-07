import os
import re
from collections.abc import Iterator
from time import monotonic, sleep

import pytest
from backend.api import create_app
from backend.config import Settings
from backend.db import Base, engine_for
from backend.offline import OfflineAuth, OfflineStorage, demo_staff
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError


@pytest.fixture
def pilot() -> Iterator[tuple[TestClient, OfflineAuth, OfflineStorage]]:
    auth, storage = OfflineAuth(), OfflineStorage()
    app = create_app(Settings.isolated(), auth, storage)
    with app.state.session_factory() as db:
        Base.metadata.create_all(db.get_bind())
        demo_staff(db)
    with TestClient(app) as client:
        yield client, auth, storage
    with app.state.session_factory() as db:
        db.get_bind().dispose()


@pytest.fixture(scope="session")
def postgres_url() -> str:
    url = os.environ.get("PILOT_TEST_POSTGRES", "")
    pattern = r"postgresql\+psycopg://postgres:[a-f0-9]{32}@127\.0\.0\.1:\d+/pilot_[a-f0-9]{32}"
    if not re.fullmatch(pattern, url):
        pytest.fail("Run the PostgreSQL suite with npm run check:postgres.")
    engine = engine_for(url)
    deadline = monotonic() + 50
    while True:
        try:
            with engine.connect() as connection:
                assert connection.scalar(text("select 1")) == 1
            break
        except OperationalError:
            if monotonic() >= deadline:
                raise
            sleep(1)
    engine.dispose()
    return url
