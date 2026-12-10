import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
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
from backend.demo_models import Confirmation, DemoRequest
from backend.documents import object_key
from backend.errors import Problem
from backend.intake_ai import NOTICE
from backend.job_models import Job, Publication, Stage, StageKind
from backend.jobs import new_job
from backend.offline import RECRUITER, OfflineAuth, OfflineStorage, demo_staff
from backend.openrouter import RateLimited
from backend.reset_db import reset_contents
from backend.screening_models import ScreeningRun, Status
from backend.screening_worker import Worker, claim_one
from backend.staff_models import Membership
from fastapi.testclient import TestClient
from pilot_helpers import CONTACT, JOB, A, R, make_job, pdf, register
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

LEGACY_APPLICANT = "legacy-pilot-applicant"


@pytest.fixture(scope="module")
def pg_app(postgres_url):
    config = Config("alembic.ini")
    config.attributes["database_url"] = postgres_url
    command.upgrade(config, "head")
    engine = engine_for(postgres_url)
    with engine.connect() as connection:
        assert connection.scalar(text("select version_num from alembic_version")) == "0009"
    command.downgrade(config, "base")
    command.upgrade(config, "0005")
    with Session(engine) as db:
        demo_staff(db)
        org = db.scalars(
            select(Membership.organization_id).where(Membership.email == RECRUITER)
        ).one()
        job = new_job(db, org, dict[str, object](JOB))
        job.status = Publication.PUBLISHED
        stage = db.scalars(
            select(Stage.id).where(Stage.job_id == job.id, Stage.kind == StageKind.APPLIED)
        ).one()
        db.execute(
            text("""
            INSERT INTO applications (id, job_id, stage_id, stage_revision, name, email, phone, additional_info, source, created_at)
            VALUES (:id, :job, :stage, 0, 'Legacy Applicant', 'legacy@example.com', '5550100', '', 'Referral', now())
        """),
            {"id": LEGACY_APPLICANT, "job": job.id, "stage": stage},
        )
        db.execute(
            text("""
            INSERT INTO documents (id, job_id, application_id, kind, state, created_at)
            VALUES ('legacy-pilot-resume', :job, :id, 'pdf', 'current', now())
        """),
            {"id": LEGACY_APPLICANT, "job": job.id},
        )
        db.commit()
    command.upgrade(config, "0008")
    with Session(engine) as db:
        application = db.get_one(Application, LEGACY_APPLICANT)
        job = db.get_one(Job, application.job_id)
        run = ScreeningRun(
            application_id=application.id,
            organization_id=job.organization_id,
            job_id=job.id,
            request_key="migration-verification",
            status=Status.COMPLETED,
            input_versions={},
            configuration={},
        )
        db.add(run)
        db.flush()
        run_id = run.id
        db.execute(text("create role anon nologin"))
        db.execute(text("create role authenticated nologin"))
        db.execute(text("alter default privileges grant all on tables to anon, authenticated"))
        db.commit()
    command.upgrade(config, "head")
    with Session(engine) as db:
        assert db.get_one(Application, LEGACY_APPLICANT).name == "Legacy Applicant"
        run = db.get_one(ScreeningRun, run_id)
        assert run.status == Status.COMPLETED and run.application_id == LEGACY_APPLICANT
        db.delete(run)
        db.execute(text("alter default privileges revoke all on tables from anon, authenticated"))
        db.commit()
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
def test_development_reset_previews_and_clears_only_app_data(pg_app, postgres_url, tmp_path):
    settings = Settings.isolated()
    settings.dev_supabase_project_ref = "example"
    settings.supabase_bucket = "pilot-resumes"
    manifest = tmp_path / "document-keys.json"
    engine = engine_for(postgres_url)
    try:
        with engine.begin() as db:
            counts = reset_contents(db, settings, apply=False)
            assert counts["applications"] > 0
            assert counts["documents"] > 0
            assert db.scalar(text("SHOW transaction_read_only")) == "on"

        with engine.connect() as db:
            staff_count = db.scalar(text("SELECT count(*) FROM public.memberships"))
            db.execute(
                text("CREATE TABLE public.reset_protected (job_id text REFERENCES jobs(id))")
            )
            with pytest.raises(DBAPIError), db.begin_nested():
                reset_contents(db, settings, apply=True, manifest=manifest)
            assert not manifest.exists()
            assert (
                db.scalar(text("SELECT count(*) FROM public.applications"))
                == counts["applications"]
            )
            db.execute(text("DROP TABLE public.reset_protected"))

            with pytest.raises(ValueError, match="Documents exist"), db.begin_nested():
                reset_contents(db, settings, apply=True)
            manifest.write_text("existing file", encoding="utf-8")
            with pytest.raises(FileExistsError), db.begin_nested():
                reset_contents(db, settings, apply=True, manifest=manifest)
            assert db.scalar(text("SELECT count(*) FROM public.documents")) == counts["documents"]
            assert manifest.read_text(encoding="utf-8") == "existing file"

            manifest = tmp_path / "saved-document-keys.json"
            assert reset_contents(db, settings, apply=True, manifest=manifest) == counts
            for table in counts:
                assert db.scalar(text(f"SELECT count(*) FROM public.{table}")) == 0
            assert db.scalar(text("SELECT count(*) FROM public.memberships")) == staff_count
            assert db.scalar(text("SELECT version_num FROM public.alembic_version")) == "0009"
            saved = json.loads(manifest.read_text(encoding="utf-8"))
            assert saved["bucket"] == "pilot-resumes"
            assert "resumes/legacy-pilot-resume" in saved["object_keys"]
    finally:
        engine.dispose()


@pytest.mark.postgres
def test_demo_request_table_access_and_uniqueness(pg_app):
    factory = pg_app.state.session_factory

    def insert_demo(email: str) -> bool:
        try:
            with factory.begin() as db:
                db.add(
                    DemoRequest(
                        full_name="Demo Contact",
                        work_email=email,
                        company_name="Example Studio",
                        company_size="11-50",
                        job_title="Recruiter",
                    )
                )
        except IntegrityError:
            return False
        return True

    email = "database-demo@example.com"
    assert sum(together(lambda: insert_demo(email), lambda: insert_demo(email))) == 1
    other_email = "second-database-demo@example.com"
    assert insert_demo(other_email)
    with factory() as db:
        assert db.scalar(
            text("select relrowsecurity from pg_class where oid = 'demo_requests'::regclass")
        )
        rows = db.scalars(
            select(DemoRequest).where(DemoRequest.work_email.in_([email, other_email]))
        ).all()
        assert len(rows) == 2
        assert all(row.confirmation_status == Confirmation.PENDING for row in rows)
        assert all(row.submitted_at.utcoffset() == timedelta(0) for row in rows)
        assert all(utcnow() - timedelta(minutes=1) < row.submitted_at <= utcnow() for row in rows)

    for role in ("anon", "authenticated"):
        for statement in (
            "select * from demo_requests",
            "insert into demo_requests default values",
        ):
            with factory() as db, pytest.raises(ProgrammingError, match="permission denied"):
                db.execute(text(f"set local role {role}"))
                db.execute(text(statement))


@pytest.mark.postgres
def test_concurrent_demo_posts_send_once(pg_app, monkeypatch):
    confirmations: list[str] = []
    monkeypatch.setattr(pg_app.state, "send_demo_confirmation", confirmations.append)
    request = {
        "full_name": "Demo Contact",
        "company_name": "Example Studio",
        "company_size": "11-50",
        "job_title": "Recruiter",
    }
    email = "concurrent-demo@example.com"
    with TestClient(pg_app) as client:

        def post(address: str):
            return client.post("/api/demo-requests", json={**request, "work_email": address})

        first, second = together(lambda: post(email), lambda: post(f"  {email.upper()}  "))
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert len(confirmations) == 1 and confirmations[0].casefold() == email
    with pg_app.state.session_factory() as db:
        saved = db.scalars(select(DemoRequest).where(DemoRequest.work_email == email)).one()
        assert saved.confirmation_status == Confirmation.ACCEPTED


@pytest.mark.postgres
def test_screening_migration_preserves_legacy_application_and_requires_opt_in(pg_app):
    path = f"/api/applications/{LEGACY_APPLICANT}/screening"
    with TestClient(pg_app) as client:
        assert client.get(path, headers=R).json()["ai_screening"] is None
        key = {"request_key": "legacy-opt-in"}
        assert client.post(path, headers=R, json=key).status_code == 409
        assert (
            client.put(
                f"{path}/permission", headers=R, json={"opted_in": True, "notice": NOTICE}
            ).status_code
            == 200
        )
        assert client.post(path, headers=R, json=key).status_code == 202
        worker = Worker(
            pg_app.state.session_factory,
            pg_app.state.openrouter,
            pg_app.state.storage,
            lambda _: None,
        )
        with worker.factory() as db:
            document = db.get(Document, "legacy-pilot-resume")
            assert document is not None
            pg_app.state.storage.documents[object_key(document)] = pdf()
        assert worker.process_one(application_id=LEGACY_APPLICANT)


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

        factory = pg_app.state.session_factory

        def claim():
            with factory.begin() as db:
                return claim_one(db, utcnow())

        (initial,) = [row for row in together(claim, claim) if row is not None]
        with factory.begin() as db:
            old = db.get(ScreeningRun, initial.id)
            assert old is not None
            old.lease_until = utcnow() - timedelta(seconds=1)

        worker = Worker(factory, pg_app.state.openrouter, pg_app.state.storage, lambda _: None)

        def stale(run: ScreeningRun) -> dict[str, object]:
            assert run.id == initial.id and run.claim != initial.claim
            with factory.begin() as db, pytest.raises(Problem, match="valid claim"):
                worker.owned(db, initial)
            assert (
                client.put(
                    f"/api/jobs/{job['id']}",
                    headers=R,
                    json={**job, "qualifications": "New requirement"},
                ).status_code
                == 200
            )
            return {"result": "stale"}

        worker.execute = stale
        assert worker.process_one()
        with factory() as db:
            failed = db.get(ScreeningRun, initial.id)
            assert (
                failed is not None and failed.status == Status.FAILED and failed.assessment is None
            )
            assert failed.attempts[0]["outcome"] == "interrupted"

        def retry(key):
            return client.post(
                f"/api/screening/executions/{initial.id}/retry",
                headers=R,
                json={"request_key": key},
            )

        replies = together(lambda: retry("first-retry"), lambda: retry("second-retry"))
        assert sorted(reply.status_code for reply in replies) == [202, 409]
        (accepted,) = [reply.json() for reply in replies if reply.status_code == 202]
        worker.execute = lambda run: {"result": "current"}
        assert sum(together(worker.process_one, worker.process_one)) == 1
        with factory() as db:
            rows = list(
                db.scalars(
                    select(ScreeningRun).where(
                        ScreeningRun.application_id == initial.application_id
                    )
                )
            )
            assert len(rows) == 2
            assert [(r.id, r.assessment) for r in rows if r.assessment] == [
                (accepted["id"], {"result": "current"})
            ]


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
