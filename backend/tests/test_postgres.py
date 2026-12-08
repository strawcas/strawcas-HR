from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from alembic import command
from alembic.config import Config
from backend.ai_quota import Quota
from backend.api import create_app
from backend.application_models import Application, Document
from backend.audit import Audit
from backend.config import Settings
from backend.db import engine_for, utcnow
from backend.intake_ai import NOTICE
from backend.offline import OfflineAuth, OfflineStorage, demo_staff
from backend.openrouter import RateLimited
from backend.screening_worker import claim_one
from fastapi.testclient import TestClient
from pilot_helpers import CONTACT, A, R, make_job, pdf, register
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session


@pytest.fixture(scope="module")
def pg_app(postgres_url):
    config = Config("alembic.ini")
    config.attributes["database_url"] = postgres_url
    command.upgrade(config, "head")
    engine = engine_for(postgres_url)
    with engine.connect() as connection:
        assert connection.scalar(text("select version_num from alembic_version")) == "0008"
    command.downgrade(config, "base")
    command.upgrade(config, "0003")
    with Session(engine) as db:
        demo_staff(db)
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.scalar(text("select count(*) from memberships")) == 3
        assert connection.scalar(
            text("select relrowsecurity from pg_class where relname='applications'")
        )
        assert (
            connection.scalar(
                text("""
            SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relrowsecurity AND relname IN
            ('ai_model_requests', 'ai_quota_guard', 'resume_extractions', 'resume_qualifications', 'screening_runs')
        """)
            )
            == 5
        )
        connection.execute(text("create role pilot_reader nologin"))
        connection.execute(text("grant select on memberships to pilot_reader"))
        connection.execute(text("set local role pilot_reader"))
        assert connection.scalar(text("select count(*) from memberships")) == 0
    settings = Settings.isolated()
    settings.database_url = postgres_url
    yield create_app(settings, OfflineAuth(), OfflineStorage())
    engine.dispose()


def together(*actions):
    gate = Barrier(len(actions), timeout=10)

    def run(action):
        gate.wait()
        return action()

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        futures = [pool.submit(run, action) for action in actions]
        return [future.result(timeout=20) for future in futures]


@pytest.mark.postgres
def test_screening_quota_admission_is_shared_between_workers(pg_app):
    settings = pg_app.state.settings.model_copy(update={"openrouter_max_concurrent_requests": 1})
    quota = Quota(pg_app.state.session_factory, settings)
    rejected = Event()

    def admit():
        try:
            with quota.reserve():
                assert rejected.wait(timeout=10)
                return "admitted"
        except RateLimited:
            rejected.set()
            return "limited"

    assert sorted(together(admit, admit)) == ["admitted", "limited"]


@pytest.mark.postgres
def test_screening_admission_and_lease_claim(pg_app):
    with TestClient(pg_app) as client:
        job = make_job(client)
        saved = client.post(
            f"/api/jobs/{job['id']}/applications",
            headers=R,
            data={**CONTACT, "source": "Referral", "ai_notice": NOTICE, "ai_screening": "yes"},
            files={"resume": ("synthetic.pdf", pdf())},
        )
        assert saved.status_code == 201
        path = f"/api/applications/{saved.json()['id']}/screening"

        def admit(key):
            return client.post(path, headers=R, json={"request_key": key}).status_code

        assert sorted(together(lambda: admit("admit-one"), lambda: admit("admit-two"))) == [
            202,
            409,
        ]

        def claim():
            with pg_app.state.session_factory.begin() as db:
                row = claim_one(db, utcnow())
                return row.id if row else None

        assert sum(value is not None for value in together(claim, claim)) == 1


@pytest.mark.postgres
def test_intake_and_close(pg_app):
    with TestClient(pg_app) as client:
        job = make_job(client)
        path = f"/api/public/jobs/{job['public_id']}/applications"

        def public():
            return client.post(path, data=CONTACT, files={"resume": ("cv.pdf", pdf())}).status_code

        def manual():
            return register(client, job["id"]).status_code

        statuses = together(public, manual, public)
        assert statuses[0] == statuses[2] == 200 and statuses[1] in (201, 409)
        with pg_app.state.session_factory() as db:
            rows = list(db.scalars(select(Application).where(Application.job_id == job["id"])))
            assert len(rows) == 1
            documents = list(db.scalars(select(Document).where(Document.job_id == job["id"])))
            assert len(documents) == int(rows[0].source == "Public application form")
            assert all(doc.application_id == rows[0].id for doc in documents)
        new = make_job(client)
        statuses = together(
            lambda: (
                client.post(
                    f"/api/public/jobs/{new['public_id']}/applications",
                    data=CONTACT,
                    files={"resume": ("cv.pdf", pdf())},
                ).status_code
            ),
            lambda: client.post(f"/api/jobs/{new['id']}/publication/close", headers=R).status_code,
            lambda: register(client, new["id"], "late@example.com").status_code,
        )
        assert statuses[0] in (200, 404) and statuses[1:] == [200, 201]
        assert client.get(f"/api/public/jobs/{new['public_id']}").status_code == 404
        with pg_app.state.session_factory() as db:
            count = db.scalar(
                select(func.count()).select_from(Application).where(Application.job_id == new["id"])
            )
            assert count == 1 + (statuses[0] == 200)


@pytest.mark.postgres
def test_archive_reopen_and_final_admin(pg_app):
    with TestClient(pg_app) as client:
        job = make_job(client)
        row = register(client, job["id"]).json()
        stages = client.get(f"/api/jobs/{job['id']}/stages", headers=R).json()
        destination, hired = stages[1]["id"], stages[4]["id"]
        path = f"/api/applications/{row['id']}/decision"
        assert (
            client.post(
                f"{path}/move", headers=R, json={"stage_id": hired, "revision": 0}
            ).status_code
            == 200
        )
        stale, archive = together(
            lambda: (
                client.post(
                    f"{path}/reopen", headers=R, json={"stage_id": destination, "revision": 1}
                ).status_code
            ),
            lambda: (
                client.delete(f"/api/jobs/{job['id']}/stages/{destination}", headers=R).status_code
            ),
        )
        assert {stale, archive} == {200, 409}
        with pg_app.state.session_factory() as db:
            current = db.get(Application, row["id"])
            count = db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(
                    Audit.entity_id == current.id,
                    Audit.action == "application.reopened",
                )
            )
            assert count == (stale == 200)
            assert current.stage_id == (destination if stale == 200 else hired)
        admin_id = client.get("/api/me", headers=A).json()["member"]["id"]
        recruiter = client.get("/api/me", headers=R).json()["member"]["id"]
        assert (
            client.patch(
                f"/api/settings/staff/{recruiter}", headers=A, json={"role": "admin"}
            ).status_code
            == 200
        )
        results = together(
            lambda: (
                client.patch(
                    f"/api/settings/staff/{recruiter}", headers=R, json={"role": "recruiter"}
                ).status_code
            ),
            lambda: client.delete(f"/api/settings/staff/{admin_id}", headers=A).status_code,
        )
        assert sorted(results) == [200, 409]


@pytest.mark.postgres
def test_move_archive_race_and_stale_move(pg_app):
    with TestClient(pg_app) as client:
        job = make_job(client)
        row = register(client, job["id"]).json()
        pipeline = f"/api/jobs/{job['id']}/stages"
        stages = client.get(pipeline, headers=R).json()
        applied, screening, interview, offer, *_ = [stage["id"] for stage in stages]
        path = f"/api/applications/{row['id']}/decision/move"

        def move(stage_id, revision):
            return client.post(
                path,
                headers=R,
                json={"stage_id": stage_id, "revision": revision},
            ).status_code

        moved, archived = together(
            lambda: move(screening, 0),
            lambda: client.delete(f"{pipeline}/{screening}", headers=R).status_code,
        )
        assert {moved, archived} == {200, 409}
        with pg_app.state.session_factory() as db:
            current = db.get(Application, row["id"])
            assert current.stage_id == (screening if moved == 200 else applied)
            revision = current.stage_revision
        assert sorted(
            together(lambda: move(interview, revision), lambda: move(offer, revision))
        ) == [200, 409]
        with pg_app.state.session_factory() as db:
            count = db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(
                    Audit.entity_id == row["id"],
                    Audit.action == "application.moved",
                )
            )
            assert count == revision + 1
