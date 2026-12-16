from datetime import UTC, datetime, timedelta

from backend.application_models import Application, Document
from backend.audit import Audit
from backend.config import Settings
from backend.documents import retry_cleanup
from backend.offline import ADMIN, RECRUITER
from backend.seed import populate, setup
from backend.staff_models import Membership, Organization
from pilot_helpers import CONTACT, JOB, OUTSIDER, A, R, docx, headers, make_job, pdf, register
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend import dashboard, forms, jobs


def test_join_approval_roles_and_scoping(pilot):
    client, _, _ = pilot
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer x"}).status_code == 401
    guest = headers("new@example.com")
    assert client.get("/api/me", headers=guest).json()["member"] is None
    assert client.get("/api/settings/staff", headers=R).status_code == 200
    assert (
        client.patch(
            "/api/settings/organization", headers=A, json={"name": "Studio HR"}
        ).status_code
        == 200
    )
    assert (
        client.patch("/api/me/profile", headers=guest, json={"name": "New Recruiter"}).status_code
        == 200
    )
    code = client.post("/api/settings/join-codes", headers=A).json()["code"]
    payload = {"code": code}
    pending = client.post("/api/join-requests", headers=guest, json=payload).json()
    assert client.post("/api/join-requests", headers=guest, json=payload).json() == pending
    assert client.get("/api/settings/staff", headers=guest).status_code == 403
    assert (
        client.get("/api/settings/join-requests", headers=A).json()[0]["email"] == "new@example.com"
    )
    approval = f"/api/settings/join-requests/{pending['id']}/approved"
    assert client.post(approval, headers=A).status_code == 204
    assert client.post(approval, headers=A).status_code == 204
    created = client.get("/api/me", headers=guest).json()["member"]
    assert created["role"] is None
    assert (
        client.patch(
            f"/api/settings/staff/{created['id']}", headers=OUTSIDER, json={"role": "admin"}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/settings/staff/{created['id']}", headers=A, json={"role": "admin"}
        ).status_code
        == 200
    )
    assert client.get("/api/me", headers=guest).json()["member"]["role"] == "admin"
    assert client.delete(f"/api/settings/staff/{created['id']}", headers=A).status_code == 200
    assert client.get("/api/me", headers=guest).json()["member"] is None
    admin = client.get("/api/me", headers=A).json()["member"]["id"]
    assert client.delete(f"/api/settings/staff/{admin}", headers=A).status_code == 403
    assert (
        client.patch(
            f"/api/settings/staff/{admin}", headers=A, json={"role": "recruiter"}
        ).status_code
        == 403
    )
    assert {
        event["action"] for event in client.get("/api/settings/activity", headers=A).json()
    } >= {
        "staff.join_code_created",
        "staff.role_changed",
        "staff.removed",
        "staff.join_approved",
        "organization.updated",
    }


def test_jobs_deadlines_and_manual_registration(pilot, monkeypatch):
    client, _, _ = pilot
    now = datetime(2026, 12, 7, tzinfo=UTC)
    monkeypatch.setattr(jobs, "utcnow", lambda: now)
    draft = make_job(client, publish=False, deadline=(now + timedelta(seconds=1)).isoformat())
    root = f"/api/jobs/{draft['id']}"
    public = f"/api/public/jobs/{draft['public_id']}"
    assert client.get(public).status_code == 404
    assert register(client, draft["id"]).status_code == 409
    assert client.get(root, headers=OUTSIDER).status_code == 404
    assert client.put(root, headers=OUTSIDER, json=JOB).status_code == 404
    assert client.put(root, headers=R, json={"title": " "}).status_code == 422
    assert (
        client.put(root, headers=R, json={**JOB, "deadline": draft["deadline"]}).status_code == 200
    )
    assert client.post(f"{root}/publication/publish", headers=R).status_code == 200
    assert client.post(f"{root}/publication/publish", headers=R).status_code == 409
    assert set(client.get(public).json()) == (set(JOB) | {"deadline"})
    assert register(client, draft["id"], "open@example.com").status_code == 201
    now += timedelta(seconds=1)
    assert client.get(public).status_code == 404
    assert (
        client.post(
            f"{public}/applications", data=CONTACT, files={"resume": ("cv.pdf", pdf())}
        ).status_code
        == 404
    )
    assert register(client, draft["id"], "expired@example.com").status_code == 201
    assert client.post(f"{root}/publication/close", headers=R).status_code == 200
    assert client.post(f"{root}/publication/close", headers=R).status_code == 409
    assert client.get(public).status_code == 404
    assert register(client, draft["id"], "closed@example.com").status_code == 201
    assert register(client, draft["id"], staff=OUTSIDER).status_code == 404
    assert client.get("/api/jobs", headers=R).json()[0]["status"] == "closed"
    assert client.get("/api/applications", headers=OUTSIDER).json() == []


def test_intake_notes_documents_and_duplicates(pilot):
    client, _, storage = pilot
    first, second = make_job(client), make_job(client, title="Researcher")
    path = f"/api/public/jobs/{first['public_id']}/applications"
    original = pdf()
    result = client.post(path, data=CONTACT, files={"resume": ("cv.pdf", original)})
    assert result.status_code == 200, result.text
    assert (
        result.json()
        == client.post(path, data=CONTACT, files={"resume": ("cv.pdf", original)}).json()
    )
    other = {**CONTACT, "email": "second@example.com"}
    assert client.post(path, data=other, files={"resume": ("cv.docx", docx())}).status_code == 200
    assert client.post(path, data=other, files={"resume": ("cv.docx", original)}).status_code == 422
    assert client.post(path, data=other, files={"resume": ("cv.pdf", b"%PDF-x")}).status_code == 422
    assert client.post(path, data=CONTACT).status_code == 422
    assert client.post(path, data={"name": "Only name"}).status_code == 422
    assert (
        client.post(
            path, data=CONTACT, files={"resume": ("cv.pdf", b"x" * (10 * 1024 * 1024 + 1))}
        ).status_code
        == 413
    )
    assert client.post(path, content=iter([b"x" * (11 * 1024 * 1024)])).status_code == 413
    assert register(client, first["id"], "CANDIDATE@example.com").status_code == 409
    assert register(client, second["id"]).status_code == 201
    rows = client.get("/api/applications?search=candidate%40example.com", headers=R).json()
    assert len(rows) == 2
    current = next(row for row in rows if row["job_id"] == first["id"])
    assert current["source"] == "Public application form"
    route = f"/api/applications/{current['id']}"
    assert client.get(route, headers=R).json()["stage_label"] == "Applied"
    for staff, expected in [({}, 401), (OUTSIDER, 404), (headers("revoked@example.com"), 403)]:
        assert client.get(f"{route}/resume", headers=staff).status_code == expected
    assert client.get(f"{route}/resume", headers=R).content == original
    assert (
        client.post(f"{route}/notes", headers=OUTSIDER, json={"text": "private"}).status_code == 404
    )
    assert client.post(f"{route}/notes", headers=R, json={"text": "Reviewed"}).status_code == 201
    assert client.put(route, headers=R, json=other).status_code == 409
    assert client.put(route, headers=R, json={**CONTACT, "name": "Updated"}).status_code == 200
    storage.fail_upload = True
    storage.fail_delete = True
    assert (
        client.put(f"{route}/resume", headers=R, files={"resume": ("cv.docx", docx())}).status_code
        == 503
    )
    assert client.get(f"{route}/resume", headers=R).content == original
    storage.fail_upload = False
    assert (
        client.put(f"{route}/resume", headers=R, files={"resume": ("cv.docx", docx())}).status_code
        == 204
    )
    assert client.get(f"{route}/resume", headers=R).content.startswith(b"PK")
    with client.app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Document)) == 4
        storage.fail_delete = False
        assert retry_cleanup(db, storage) == 0
        assert db.scalar(select(func.count()).select_from(Document)) == 2
    assert {"application.updated", "application.note_added", "application.resume_updated"} <= {
        event["action"] for event in client.get(route, headers=R).json()["history"]
    }


def test_rate_limit_expires(pilot, monkeypatch):
    client, _, _ = pilot
    job = make_job(client)
    clock = 1000
    monkeypatch.setattr(forms, "monotonic", lambda: clock)
    client.app.state.rate_limit.count = 1
    path = f"/api/public/jobs/{job['public_id']}/applications"
    body = {"data": CONTACT, "files": {"resume": ("cv.pdf", pdf())}}
    assert client.post(path, **body).status_code == 200
    assert client.post(path, **body).status_code == 429
    clock += 600
    assert client.post(path, **body).status_code == 200


def test_resume_finalization_failure_preserves_previous_document(pilot):
    client, _, storage = pilot
    job = make_job(client)
    created = client.post(
        f"/api/jobs/{job['id']}/applications",
        headers=R,
        data={**CONTACT, "source": "Referral"},
        files={"resume": ("", b"")},
    )
    assert created.status_code == 201
    path = f"/api/applications/{created.json()['id']}/resume"
    original = pdf()
    assert client.put(path, headers=R, files={"resume": ("cv.pdf", original)}).status_code == 204

    def fail_finalization(db):
        if any(isinstance(row, Document) and row.state == "current" for row in db.dirty):
            raise OperationalError(None, None, RuntimeError("synthetic finalization failure"))

    event.listen(Session, "before_commit", fail_finalization)
    try:
        assert client.put(path, headers=R, files={"resume": ("cv.docx", docx())}).status_code == 503
    finally:
        event.remove(Session, "before_commit", fail_finalization)
    assert client.get(path, headers=R).content == original
    assert list(storage.documents.values()) == [original]


def test_pipeline_corrections_and_dashboard(pilot, monkeypatch):
    client, _, storage = pilot
    now = datetime.now(UTC)
    monkeypatch.setattr(dashboard, "utcnow", lambda: now + timedelta(seconds=10))
    job = make_job(client)
    foreign = make_job(client, staff=OUTSIDER, title="Foreign")
    prefix = f"/api/jobs/{job['id']}"
    stages = client.get(f"{prefix}/stages", headers=R).json()
    assert [stage["label"] for stage in stages] == [
        "Applied",
        "Screening",
        "Interview",
        "Offer",
        "Hired",
        "Rejected",
    ]
    applied, screening, interview, offer, hired, rejected = [stage["id"] for stage in stages]
    custom = client.post(f"{prefix}/stages", headers=R, json={"label": "Portfolio"}).json()["id"]
    assert (
        client.patch(f"{prefix}/stages/{applied}", headers=R, json={"label": "New"}).status_code
        == 409
    )
    assert (
        client.put(
            f"{prefix}/stages", headers=R, json={"stage_ids": [custom, offer, interview, screening]}
        ).status_code
        == 200
    )
    assert (
        client.put(f"{prefix}/stages", headers=R, json={"stage_ids": [custom, custom]}).status_code
        == 409
    )
    first = register(client, job["id"]).json()
    second = register(client, job["id"], "second@example.com").json()
    assert client.post(f"{prefix}/publication/close", headers=R).status_code == 200
    late = register(client, job["id"], "late@example.com").json()
    assert late["stage_id"] == applied
    foreign_stages = client.get(f"/api/jobs/{foreign['id']}/stages", headers=OUTSIDER).json()
    before = client.get("/api/dashboard", headers=R).json()
    assert (
        before["active_jobs"] == 0 and before["total_applicants"] == before["new_applications"] == 3
    )
    for row, destination in [(first, hired), (second, rejected)]:
        path = f"/api/applications/{row['id']}/decision"
        initial = {"revision": 0, "stage_id": destination}
        assert client.post(f"{path}/reopen", headers=R, json=initial).status_code == 409
        assert client.post(f"{path}/move", headers=R, json=initial).status_code == 200
        assert client.post(f"{path}/move", headers=R, json=initial).status_code == 200
        assert (
            client.post(
                f"{path}/move", headers=R, json={"revision": 1, "stage_id": applied}
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"{path}/reopen",
                headers=R,
                json={"revision": 1, "stage_id": foreign_stages[0]["id"]},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"{path}/reopen", headers=OUTSIDER, json={"revision": 1, "stage_id": custom}
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"{path}/reopen", headers=R, json={"revision": 1, "stage_id": destination}
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"{path}/reopen", headers=R, json={"revision": 0, "stage_id": custom}
            ).status_code
            == 409
        )
        counted = client.get("/api/dashboard", headers=R).json()
        assert counted["hired" if destination == hired else "rejected"] == 1
        correction = {"revision": 1, "stage_id": custom}
        assert client.post(f"{path}/reopen", headers=R, json=correction).status_code == 200
        assert client.post(f"{path}/reopen", headers=R, json=correction).status_code == 409
    assert client.delete(f"{prefix}/stages/{custom}", headers=R).status_code == 409
    assert (
        client.patch(
            f"{prefix}/stages/{custom}", headers=R, json={"label": "Work sample"}
        ).status_code
        == 200
    )
    path = f"/api/applications/{first['id']}"
    history = client.get(path, headers=R).json()["history"]
    assert [event["action"] for event in history] == [
        "application.reopened",
        "application.moved",
        "application.received",
    ]
    assert history[0]["actor"] == RECRUITER and history[0]["details"]["stage"] == "Portfolio"
    assert history[0]["details"]["previous_stage"] == "Hired" and history[0]["created_at"]
    assert client.delete(f"{prefix}/stages/{screening}", headers=R).status_code == 200
    assert (
        client.post(
            f"{path}/decision/move", headers=R, json={"revision": 2, "stage_id": screening}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{path}/decision/move", headers=R, json={"revision": 0, "stage_id": applied}
        ).status_code
        == 409
    )
    after = client.get("/api/dashboard", headers=R).json()
    assert after["total_applicants"] == 3 and after["hired"] == after["rejected"] == 0
    assert any("Work sample" in stage["label"] and stage["count"] == 2 for stage in after["stages"])
    assert any(event["action"] == "application.reopened" for event in after["activity"])
    assert client.get("/api/dashboard", headers=OUTSIDER).json()["total_applicants"] == 0
    assert storage.documents == {}
    with client.app.state.session_factory() as db:
        row = db.get(Application, late["id"])
        row.created_at = now + timedelta(seconds=10, days=-7)
        db.commit()
    assert client.get("/api/dashboard", headers=R).json()["new_applications"] == 3


def test_setup_and_repeatable_seed(pilot):
    client, _, _ = pilot
    with client.app.state.session_factory() as db:
        settings = Settings.isolated()
        settings.dev_supabase_project_ref = "pilot-test"
        settings.dev_organization_name = "Studio People"
        manager = setup(db, settings, ADMIN)
        assert setup(db, settings, ADMIN).id == manager.id
        assert db.scalar(select(func.count()).select_from(Organization)) == 2
        assert db.scalar(select(func.count()).select_from(Membership)) == 3
        populate(db, "pilot-test")
        count = db.scalar(select(func.count()).select_from(Audit))
        populate(db, "pilot-test")
        assert db.scalar(select(func.count()).select_from(Audit)) == count
        assert db.scalar(select(func.count()).select_from(Application)) == 6
    assert client.get("/api/me", headers=headers(ADMIN)).status_code == 200
