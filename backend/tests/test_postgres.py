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
from backend.billing_models import BillingEvent, Customer, Purchase, Subscription
from backend.billing_store import Envelope, receive
from backend.billing_worker import process_one
from backend.config import Settings
from backend.db import engine_for, utcnow
from backend.demo_models import Confirmation, DemoRequest
from backend.documents import object_key
from backend.errors import Problem
from backend.intake_ai import NOTICE
from backend.job_models import Job
from backend.offline import (
    ADMIN,
    OTHER,
    RECRUITER,
    OfflineAuth,
    OfflineStorage,
    add_staff,
    staff_id,
)
from backend.openrouter import RateLimited
from backend.reset_db import reset_contents
from backend.screening_models import ScreeningRun, Status
from backend.screening_worker import Worker, claim_one
from backend.seed import renew_monthly
from backend.staff_models import Organization, Role
from backend.subscriptions import GRACE
from billing_helpers import SandboxAPI, deliver, notification, provider, reserve, sandbox
from fastapi.testclient import TestClient
from pilot_helpers import CONTACT, JOB, OUTSIDER, A, R, headers, make_job, pdf, register
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

LEGACY_APPLICANT = "legacy-pilot-applicant"


@pytest.mark.postgres
def test_billing_uniqueness(pg_app):
    with pg_app.state.session_factory() as db:
        now = utcnow()
        shared = dict(environment="sandbox", organization_id="pilot-primary")
        for model, fields in (
            (Customer, dict(occurred_at=now, email="test@example.com")),
            (
                Purchase,
                dict(admin_id=ADMIN, offer="monthly", price_id="price", product_id="product"),
            ),
            (
                Subscription,
                dict(
                    transaction_id="txn",
                    started_at=now,
                    occurred_at=now,
                    offer="monthly",
                    price_id="price",
                    product_id="product",
                    customer_id="customer",
                    status="active",
                    currency="USD",
                    amount=1000,
                ),
            ),
        ):
            db.add(model(id="one", **shared, **fields))
            db.flush()
            with pytest.raises(IntegrityError), db.begin_nested():
                db.add(model(id="two", **shared, **fields))
                db.flush()
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(
                Customer(
                    id="one",
                    environment="sandbox",
                    organization_id="pilot-secondary",
                    occurred_at=now,
                    email="other@example.com",
                )
            )
            db.flush()


@pytest.fixture(scope="module")
def pg_app(postgres_url):
    config = Config("alembic.ini")
    config.attributes["database_url"] = postgres_url
    command.upgrade(config, "head")
    engine = engine_for(postgres_url)
    with engine.connect() as connection:
        assert connection.scalar(text("select version_num from alembic_version")) == "0016"
    command.downgrade(config, "base")
    command.upgrade(config, "0005")
    with engine.begin() as db:
        db.execute(
            text("""
            INSERT INTO organizations (id, name) VALUES ('pilot-primary', 'Studio People'), ('pilot-secondary', 'Separate Studio')
        """)
        )
        for email, org, role in (
            (ADMIN, "pilot-primary", "admin"),
            (RECRUITER, "pilot-primary", "recruiter"),
            (OTHER, "pilot-secondary", "admin"),
        ):
            db.execute(
                text("""
                INSERT INTO memberships (id, organization_id, email, role, state, user_id)
                VALUES (:email, :org, :email, :role, 'active', :user_id)
            """),
                {"email": email, "org": org, "role": role, "user_id": staff_id(email)},
            )
        db.execute(
            text("""
            INSERT INTO jobs (id, organization_id, public_id, title, department, location, employment_type,
                description, responsibilities, qualifications, status, created_at)
            VALUES ('legacy-job', 'pilot-primary', 'legacy-public', :title, :department, :location,
                :employment_type, :description, :responsibilities, :qualifications, 'published', now())
        """),
            JOB,
        )
        db.execute(
            text("""
            INSERT INTO stages (id, job_id, label, kind, position, archived, is_default)
            VALUES ('legacy-stage', 'legacy-job', 'Applied', 'applied', 0, false, true)
        """)
        )
        db.execute(
            text("""
            INSERT INTO audit_events (id, organization_id, actor_id, action, entity_type, entity_id, details, created_at)
            VALUES ('legacy-job-audit', 'pilot-primary', :email, 'job.created', 'job', 'legacy-job', '{}', now())
        """),
            {"email": RECRUITER},
        )
        db.execute(
            text("""
            INSERT INTO applications (id, job_id, stage_id, stage_revision, name, email, phone, additional_info, source, created_at)
            VALUES (:id, :job, :stage, 0, 'Legacy Applicant', 'legacy@example.com', '5550100', '', 'Referral', now())
        """),
            {"id": LEGACY_APPLICANT, "job": "legacy-job", "stage": "legacy-stage"},
        )
        db.execute(
            text("""
            INSERT INTO documents (id, job_id, application_id, kind, state, created_at)
            VALUES ('legacy-pilot-resume', :job, :id, 'pdf', 'current', now())
        """),
            {"id": LEGACY_APPLICANT, "job": "legacy-job"},
        )
    command.upgrade(config, "0008")
    run_id = "legacy-screening"
    with engine.begin() as db:
        db.execute(
            text("""
            INSERT INTO screening_runs (id, application_id, job_id, organization_id, request_key, status,
                input_versions, configuration, created_at, available_at, attempts, active_ms, model_calls,
                tool_calls, reserved_tokens)
            VALUES (:id, :application, 'legacy-job', 'pilot-primary', 'migration-verification',
                'completed', '{}', '{}', now(), now(), '[]', 0, 0, 0, 0)
        """),
            {"id": run_id, "application": LEGACY_APPLICANT},
        )
        db.execute(text("create role anon nologin"))
        db.execute(text("create role authenticated nologin"))
        db.execute(text("alter default privileges grant all on tables to anon, authenticated"))
    command.upgrade(config, "0009")
    with engine.begin() as db:
        db.execute(
            text("""
            INSERT INTO memberships (id, organization_id, email, role, state, user_id)
            VALUES ('ambiguous-admin', 'pilot-secondary', 'ambiguous@example.com', 'admin', 'active', 'ambiguous')
        """)
        )
    with pytest.raises(RuntimeError, match="Identify the management membership"):
        command.upgrade(config, "head")
    with engine.begin() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0009"
        db.execute(text("DELETE FROM memberships WHERE id = 'ambiguous-admin'"))
    command.upgrade(config, "0013")
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE organizations SET subscription_plan = 'monthly', subscription_expires_at = now() + interval '1 year'"
            )
        )
    command.upgrade(config, "head")
    with Session(engine) as db:
        assert db.get_one(Organization, "pilot-primary").subscription_plan == "monthly"
        assert db.get_one(Application, LEGACY_APPLICANT).name == "Legacy Applicant"
        assert db.get_one(Job, "legacy-job").creator_id == RECRUITER
        run = db.get_one(ScreeningRun, run_id)
        assert run.status == Status.COMPLETED and run.application_id == LEGACY_APPLICANT
        db.delete(run)
        db.execute(
            text("""
            UPDATE organizations SET subscription_plan = 'monthly', subscription_expires_at = now() + interval '1 year'
        """)
        )
        db.execute(text("alter default privileges revoke all on tables from anon, authenticated"))
        db.commit()
    with engine.connect() as connection:
        assert connection.scalar(text("select count(*) from memberships")) == 3
        for table in (
            "staff_profiles",
            "organization_join_codes",
            "organization_join_requests",
            "viewer_recruiters",
            "subscription_lockouts",
            "billing_customers",
            "billing_purchases",
            "billing_subscriptions",
            "billing_transactions",
            "billing_adjustments",
            "billing_events",
        ):
            assert connection.scalar(
                text("""
                SELECT relrowsecurity FROM pg_class
                WHERE relnamespace = 'public'::regnamespace AND relname = :table
            """),
                {"table": table},
            )
            for role in ("anon", "authenticated"):
                assert not connection.scalar(
                    text("""
                    SELECT has_table_privilege(:role, :table, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
                """),
                    {"role": role, "table": table},
                )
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
def test_join_approvals_are_atomic_for_seats_and_affiliation(pg_app):
    with TestClient(pg_app) as client:
        manager = headers("seat-owner@example.com")
        one = client.post("/api/organizations", headers=manager, json={"name": "Seat limits"})
        assert one.status_code == 201
        shared = client.post("/api/settings/join-codes", headers=manager).json()["code"]
        foreign = client.post("/api/settings/join-codes", headers=OUTSIDER).json()["code"]

        def submit(guest, code):
            assert (
                client.patch(
                    "/api/me/profile", headers=guest, json={"name": "Test Staff"}
                ).status_code
                == 200
            )
            result = client.post("/api/join-requests", headers=guest, json={"code": code})
            assert result.status_code == 201
            return result.json()["id"]

        def approve(admin, request_id):
            return client.post(
                f"/api/settings/join-requests/{request_id}/approved", headers=admin
            ).status_code

        for index in range(9):
            assert approve(manager, submit(headers(f"seat-{index}@example.com"), shared)) == 204
        roster = "/api/settings/staff"
        members = client.get(roster, headers=manager).json()
        admin, suspended = [row["id"] for row in members if row["role"] is None][:2]
        assert client.patch(f"{roster}/{admin}", headers=manager, json={"role": "admin"}).is_success
        assert client.patch(
            f"{roster}/{suspended}/state", headers=manager, json={"state": "suspended"}
        ).is_success
        a = submit(headers("seat-a@example.com"), shared)
        b = submit(headers("seat-b@example.com"), shared)
        assert len(client.get(roster, headers=manager).json()) == 10
        results = together(lambda: approve(manager, a), lambda: approve(manager, b))
        assert sorted(results) == [204, 409]
        waiting = (a, b)[results.index(409)]
        assert approve(manager, waiting) == 409
        assert client.delete(f"{roster}/{suspended}", headers=manager).is_success
        assert approve(manager, waiting) == 204
        remaining = client.get(roster, headers=manager).json()
        assert len(remaining) == 11
        assert suspended not in {row["id"] for row in remaining}
        events = client.get("/api/settings/activity", headers=manager).json()
        assert {row["action"] for row in events if row["entity_id"] == suspended} == {
            "staff.suspended",
            "staff.removed",
        }

        shared_guest = headers("two-approvals@example.com")
        primary = client.post("/api/settings/join-codes", headers=A).json()["code"]
        first = submit(shared_guest, primary)
        second = submit(shared_guest, foreign)
        approvals = together(lambda: approve(A, first), lambda: approve(OUTSIDER, second))
        assert sorted(approvals) == [204, 409]
        winner = (A, OUTSIDER)[approvals.index(204)]
        expected = client.get("/api/me", headers=winner).json()["organization"]
        assert client.get("/api/me", headers=shared_guest).json()["organization"] == expected
        assert approve(A, first) == approvals[0]
        assert approve(OUTSIDER, second) == approvals[1]

        guest = headers("affiliation-race@example.com")
        pending = submit(guest, foreign)
        result = together(
            lambda: approve(OUTSIDER, pending),
            lambda: (
                client.post(
                    "/api/organizations", headers=guest, json={"name": "Affiliation race"}
                ).status_code
            ),
        )
        assert sorted(result) in ([201, 409], [204, 409])
        assert client.get("/api/me", headers=guest).json()["member"] is not None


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
                text(
                    "INSERT INTO billing_customers VALUES ('billing@example.com','sandbox','fixture','pilot-primary',now())"
                )
            )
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
            assert db.scalar(text("SELECT version_num FROM public.alembic_version")) == "0016"
            assert db.scalar(text("SELECT count(*) FROM billing_customers WHERE id='fixture'")) == 1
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
            db.get_one(Organization, initial.organization_id).subscription_expires_at = (
                utcnow() - GRACE
            )
        assert together(claim, claim) == [None, None]
        assert client.get(path, headers=R).status_code == 403
        with factory.begin() as db:
            renew_monthly(db, db.get_one(Organization, initial.organization_id))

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
        assert results == [403, 403]
        assert (
            client.patch(
                f"/api/settings/staff/{recruiter}", headers=A, json={"role": "recruiter"}
            ).status_code
            == 200
        )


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


@pytest.mark.postgres
def test_concurrent_billing_claim_and_receipt(pg_app):
    factory = pg_app.state.session_factory
    cat = provider(sandbox())[0].catalog
    with factory.begin() as db:
        db.add(Organization(id="paddle-race", name="Paddle race"))
    reserve(factory, cat, org="paddle-race")
    event = Envelope.model_validate(notification(cat))
    barrier = Barrier(2)

    def record():
        with factory() as db:
            barrier.wait()
            receive(db, "sandbox", event)

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(record) for _ in range(2)]
        for future in futures:
            future.result()
    with factory() as db:
        assert process_one(db, cat)
        with factory.begin() as other:
            assert not process_one(other, cat)
        db.rollback()
    with factory.begin() as db:
        assert process_one(db, cat)
        assert db.get_one(Purchase, "attempt").outcome == "confirmed"
    for index, key in enumerate(("monthly_trial", "yearly")):
        name = f"start{index}"
        sub, txn = f"sub_{index}", f"txn_{index}"
        with factory.begin() as db:
            db.add(
                Purchase(
                    id=name,
                    currency="USD",
                    quoted_amount=0 if not index else 7200,
                    customer_id="ctm_test",
                    organization_id="paddle-race",
                    environment="sandbox",
                    price_id=cat.ids[key],
                    product_id=cat.product,
                    offer=cat.price(cat.ids[key]).offer,
                    transaction_id=txn,
                    admin_id="admin",
                )
            )
        purchase = notification(
            cat, key, event_id=txn, id=txn, subscription_id=sub, custom_data={"purchase": name}
        )
        started = notification(
            cat, key, "subscription.created", event_id=name, id=sub, transaction_id=txn
        )
        for item in [started, purchase] if not index else [purchase, started]:
            deliver(factory, cat, item)
        with factory.begin() as db:
            db.get_one(BillingEvent, ("sandbox", name)).available_at = utcnow()
        deliver(factory, cat)
        with factory() as db:
            assert db.get_one(Purchase, name).outcome == "confirmed"
        deliver(
            factory,
            cat,
            notification(
                cat, key, "subscription.canceled", event_id="end" + name, id=sub, status="canceled"
            ),
        )


@pytest.mark.postgres
def test_checkout_race_two_admins(pg_app, postgres_url):
    fake = SandboxAPI()
    fake.settings.database_url = postgres_url
    app = create_app(fake.settings, OfflineAuth(), paddle=fake.paddle)
    emails = ["admin-one@example.com", "admin-two@example.com"]
    with app.state.session_factory.begin() as db:
        org = Organization(name="Two billing admins")
        db.add(org)
        db.flush()
        for email in emails:
            add_staff(db, org, email, Role.ADMIN)
    barrier = Barrier(2)
    with TestClient(app) as client:

        def checkout(email):
            barrier.wait()
            return client.post(
                "/api/billing/checkout",
                headers=headers(email),
                json={"offer": "day_pass", "trial": False, "currency": "USD"},
            )

        fake.paddle.verify_configuration()
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(checkout, emails))
        assert 201 in [r.status_code for r in responses]
        assert all(r.status_code in (201, 409) for r in responses)
        assert len(fake.transactions) == len(fake.customers) == 1
