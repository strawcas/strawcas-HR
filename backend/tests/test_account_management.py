from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from backend.application_models import Application
from backend.intake_ai import NOTICE
from backend.job_models import Job
from backend.screening_models import ScreeningRun, Status
from backend.screening_worker import claim_one
from backend.staff_models import JoinRequest, Organization, SubscriptionLockout
from backend.subscriptions import GRACE
from backend.supabase_auth import Identity
from pilot_helpers import CONTACT, JOB, OUTSIDER, A, R, headers, make_job, pdf, register
from sqlalchemy import select

from backend import jobs, offline, recruitment_access, seed, staff


def test_signup_verifies_once_at_ten_minute_boundary(pilot, monkeypatch):
    client, _, _ = pilot
    now = datetime(2026, 12, 16, tzinfo=UTC)
    monkeypatch.setattr(offline, "utcnow", lambda: now)
    email = "signup@example.com"
    guest = headers(email)
    verification = {"email": email, "code": "123456"}
    assert (
        client.post(
            "/api/auth/signup", json={"email": email, "password": "password-123"}
        ).status_code
        == 204
    )
    assert client.get("/api/me", headers=guest).status_code == 403
    assert (
        client.post("/api/organizations", headers=guest, json={"name": "Gated"}).status_code == 403
    )
    assert (
        client.post("/api/join-requests", headers=guest, json={"code": "test"}).status_code == 403
    )
    assert (
        client.post("/api/auth/verify", json={**verification, "code": "000001"}).status_code == 422
    )
    now += timedelta(seconds=600)
    assert client.post("/api/auth/verify", json=verification).status_code == 422
    assert client.post("/api/auth/resend", json={"email": email}).status_code == 204
    now += timedelta(seconds=599, microseconds=999999)
    accepted = client.post("/api/auth/verify", json=verification)
    assert accepted.status_code == 200 and accepted.headers["Cache-Control"] == "no-store"
    assert client.post("/api/auth/verify", json=verification).status_code == 422
    verified = {"Authorization": f"Bearer {accepted.json()['access_token']}"}
    assert client.get("/api/me", headers=verified).json()["profile"]["email"] == email


def test_profile_tracks_confirmed_identity_without_changing_membership(pilot, monkeypatch):
    client, auth, _ = pilot
    before = client.get("/api/me", headers=R).json()
    profile = {"name": "Test Recruiter", "birthday": "1995-01-10"}
    assert client.patch("/api/me/profile", headers=R, json=profile).status_code == 200
    identity = Identity(before["profile"]["id"], "updated@example.com")
    assert client.get("/api/me", headers=R).json()["profile"]["email"] == before["profile"]["email"]
    monkeypatch.setattr(auth, "identity", lambda _: identity)
    after = client.get("/api/me", headers=R).json()
    assert after["profile"] == {"id": identity.id, "email": identity.email, **profile}
    assert after["member"]["id"] == before["member"]["id"]
    assert after["member"]["role"] == "recruiter"
    assert after["organization"]["id"] == before["organization"]["id"]


def submit_request(client, guest, code):
    assert (
        client.patch("/api/me/profile", headers=guest, json={"name": "Test member"}).status_code
        == 200
    )
    response = client.post("/api/join-requests", headers=guest, json={"code": code})
    assert response.status_code == 201
    return response.json()["id"]


def upgrade_member(client, email, role, admin=A):
    guest = headers(email)
    code = client.post("/api/settings/join-codes", headers=admin).json()["code"]
    request_id = submit_request(client, guest, code)
    assert (
        client.post(f"/api/settings/join-requests/{request_id}/approved", headers=admin).status_code
        == 204
    )
    member = client.get("/api/me", headers=guest).json()["member"]
    response = client.patch(
        f"/api/settings/staff/{member['id']}", headers=admin, json={"role": role}
    )
    assert response.status_code == 200
    return guest, member["id"]


def test_new_org_approvals_declines_and_management_protection(pilot, monkeypatch):
    client, _, _ = pilot
    manager = headers("manager@example.com")
    guest = headers("joiner@example.com")
    now = datetime(2026, 12, 16, tzinfo=UTC)
    monkeypatch.setattr(staff, "utcnow", lambda: now)
    org = client.post("/api/organizations", headers=manager, json={"name": "Straw Org"})
    assert org.status_code == 201
    me = client.get("/api/me", headers=manager).json()
    assert me["member"]["id"] == org.json()["management_id"]
    assert me["subscription"]["state"] == "unsubscribed"
    assert client.get("/api/jobs", headers=manager).status_code == 403
    assert (
        client.post("/api/organizations", headers=manager, json={"name": "Second"}).status_code
        == 409
    )
    issued = client.post("/api/settings/join-codes", headers=manager).json()
    assert (
        client.post("/api/join-requests", headers=guest, json={"code": "invalid"}).status_code
        == 404
    )
    assert client.get("/api/settings/join-requests", headers=manager).json() == []
    pending = submit_request(client, guest, issued["code"])
    requests = f"/api/settings/join-requests/{pending}"
    assert client.post(f"{requests}/declined", headers=manager).status_code == 204
    assert client.post(f"{requests}/approved", headers=manager).status_code == 409
    assert client.get("/api/me", headers=guest).json()["join_requests"][0]["state"] == "declined"
    assert client.get("/api/settings/staff", headers=guest).status_code == 403
    separate_code = client.post("/api/settings/join-codes", headers=A).json()["code"]
    separate = submit_request(client, guest, separate_code)
    approved = submit_request(client, guest, issued["code"])
    current = client.get("/api/me", headers=guest).json()["join_requests"]
    assert {item["id"] for item in current} == {approved, separate}
    assert all(item["state"] == "pending" for item in current)
    now += timedelta(days=1)
    assert (
        client.post("/api/join-requests", headers=guest, json={"code": issued["code"]}).status_code
        == 404
    )
    assert (
        client.post(f"/api/settings/join-requests/{approved}/approved", headers=manager).status_code
        == 204
    )
    member = client.get("/api/me", headers=guest).json()["member"]
    assert (
        client.post(f"/api/settings/join-requests/{separate}/approved", headers=A).status_code
        == 409
    )
    assert member["role"] is None
    assert client.get("/api/settings/staff", headers=guest).status_code == 200
    assert client.get("/api/jobs", headers=guest).status_code == 403
    assert client.post("/api/settings/join-codes", headers=guest).status_code == 403
    assert (
        client.patch(
            "/api/settings/organization", headers=guest, json={"name": "Denied"}
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/settings/staff/{member['id']}", headers=manager, json={"role": "admin"}
        ).status_code
        == 200
    )
    protected = f"/api/settings/staff/{org.json()['management_id']}"
    other, other_id = upgrade_member(client, "delegate@example.com", "admin", manager)
    delegate = f"/api/settings/staff/{other_id}"
    assert client.patch(delegate, headers=guest, json={"role": "viewer"}).status_code == 403
    assert (
        client.patch(f"{delegate}/state", headers=guest, json={"state": "suspended"}).status_code
        == 403
    )
    assert client.delete(delegate, headers=guest).status_code == 403
    assert client.patch(delegate, headers=manager, json={"role": "recruiter"}).status_code == 200
    assert client.patch(delegate, headers=guest, json={"role": "admin"}).status_code == 403
    assert client.get("/api/jobs", headers=other).status_code == 403
    assert client.patch(protected, headers=guest, json={"role": "viewer"}).status_code == 403
    assert client.delete(protected, headers=guest).status_code == 403
    assert (
        client.patch(f"{protected}/state", headers=manager, json={"state": "suspended"}).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/settings/staff/{member['id']}/state",
            headers=manager,
            json={"state": "suspended"},
        ).status_code
        == 200
    )
    assert client.get("/api/me", headers=guest).json()["organization"] is None
    assert client.get("/api/settings/staff", headers=guest).status_code == 403
    assert client.delete(f"/api/settings/staff/{member['id']}", headers=manager).status_code == 200
    revoked = client.post("/api/settings/join-codes", headers=manager).json()
    assert (
        client.delete(f"/api/settings/join-codes/{revoked['id']}", headers=manager).status_code
        == 200
    )
    assert (
        client.post("/api/join-requests", headers=guest, json={"code": revoked["code"]}).status_code
        == 404
    )


def test_recruitment_filters_and_viewer_write_denials(pilot):
    client, _, _ = pilot
    second, recruiter_id = upgrade_member(client, "second@example.com", "recruiter")
    viewer, viewer_id = upgrade_member(client, "viewer@example.com", "viewer")
    own = make_job(client, R)
    another = make_job(client, second, title="Second job")
    admin_job = make_job(client, A, title="Admin job")
    applicant = register(client, another["id"], staff=A).json()
    app = f"/api/applications/{applicant['id']}"
    assert client.get(app, headers=second).status_code == 200
    assert client.get(app, headers=R).status_code == 404
    assert client.get(f"{app}/screening", headers=R).status_code == 404
    assert client.get(f"{app}/resume", headers=R).status_code == 404
    assert client.get(f"/api/jobs/{another['id']}/stages", headers=R).status_code == 404
    assert client.get("/api/jobs", headers=viewer).json() == []
    assert client.get("/api/applications", headers=viewer).json() == []
    empty = client.get("/api/dashboard", headers=viewer).json()
    assert empty["activity"] == empty["recent"] == empty["jobs"] == []
    assert empty["total_applicants"] == empty["active_jobs"] == empty["new_applications"] == 0
    assert {job["id"] for job in client.get("/api/jobs", headers=A).json()} == {
        own["id"],
        another["id"],
        admin_job["id"],
    }
    assert [job["id"] for job in client.get("/api/jobs", headers=R).json()] == [own["id"]]
    route = f"/api/settings/staff/{viewer_id}/recruiters"
    outsider = client.get("/api/me", headers=OUTSIDER).json()["member"]["id"]
    assert client.put(route, headers=A, json={"recruiter_ids": [outsider]}).status_code == 422
    assert client.put(route, headers=A, json={"recruiter_ids": [recruiter_id]}).status_code == 204
    assert client.get("/api/dashboard", headers=viewer).json()["total_applicants"] == 1
    assert (
        client.get("/api/applications?search=Sample", headers=viewer).json()[0]["id"]
        == applicant["id"]
    )
    assert client.get(f"{app}/screening", headers=viewer).status_code == 200
    assert client.get(app, headers=OUTSIDER).status_code == 404
    assert client.post("/api/jobs", headers=viewer, json=JOB).status_code == 403
    assert client.put(f"/api/jobs/{another['id']}", headers=viewer, json=JOB).status_code == 403
    assert (
        register(client, another["id"], "viewer-write@example.com", staff=viewer).status_code == 403
    )
    assert client.post(f"{app}/notes", headers=viewer, json={"text": "Denied"}).status_code == 403
    assert (
        client.post(
            f"{app}/screening", headers=viewer, json={"request_key": "test-key"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{app}/decision/move", headers=viewer, json={"revision": 0, "stage_id": "test"}
        ).status_code
        == 403
    )
    first_id = client.get("/api/me", headers=R).json()["member"]["id"]
    assert client.put(route, headers=A, json={"recruiter_ids": [first_id]}).status_code == 204
    assert client.get(app, headers=viewer).status_code == 404
    assert [j["id"] for j in client.get("/api/jobs", headers=viewer).json()] == [own["id"]]
    assert client.put(route, headers=A, json={"recruiter_ids": [recruiter_id]}).status_code == 204
    path = f"/api/settings/staff/{recruiter_id}"
    assert client.patch(path, headers=A, json={"role": "viewer"}).status_code == 200
    assert client.get(app, headers=viewer).status_code == 404
    assert client.patch(path, headers=A, json={"role": "recruiter"}).status_code == 200
    assert client.get(app, headers=viewer).status_code == 404
    assert client.put(route, headers=A, json={"recruiter_ids": [recruiter_id]}).status_code == 204
    assert client.get(app, headers=viewer).status_code == 200
    assert client.patch(f"{path}/state", headers=A, json={"state": "suspended"}).status_code == 200
    assert client.get(app, headers=viewer).status_code == 404
    assert client.get("/api/dashboard", headers=viewer).json()["total_applicants"] == 0


def test_grace_lockout_and_renewal_preserve_public_and_staff_records(pilot, monkeypatch):
    client, _, storage = pilot
    now = datetime(2026, 12, 16, tzinfo=UTC)
    expires = now + timedelta(seconds=1)
    for module in (jobs, recruitment_access, seed):
        monkeypatch.setattr(module, "utcnow", lambda: now)
    org_id = client.get("/api/me", headers=A).json()["organization"]["id"]
    with client.app.state.session_factory() as db:
        db.get_one(Organization, org_id).subscription_expires_at = expires
        db.commit()
    job = make_job(client)
    draft = make_job(client, publish=False)
    expired = make_job(client, deadline=expires.isoformat())
    viewer, viewer_id = upgrade_member(client, "grace-viewer@example.com", "viewer")
    recruiter = client.get("/api/me", headers=R).json()["member"]["id"]
    assert (
        client.put(
            f"/api/settings/staff/{viewer_id}/recruiters",
            headers=A,
            json={"recruiter_ids": [recruiter]},
        ).status_code
        == 204
    )
    closed = make_job(client, title="Closed during grace")
    client.post(f"/api/jobs/{closed['id']}/publication/close", headers=R)
    public = f"/api/public/jobs/{job['public_id']}"
    path = f"{public}/applications"
    assert client.get(public).status_code == 200
    now = expires
    assert client.get(public).status_code == 200
    now += GRACE - timedelta(microseconds=1)
    assert client.get("/api/jobs", headers=A).status_code == 200
    assert client.get("/api/jobs", headers=viewer).status_code == 200
    assert client.post(path, data=CONTACT, files={"resume": ("cv.pdf", pdf())}).status_code == 200
    upload = storage.upload

    def crossing_lockout(key, resume):
        nonlocal now
        upload(key, resume)
        now = expires + GRACE

    monkeypatch.setattr(storage, "upload", crossing_lockout)
    assert (
        client.post(
            path, data={**CONTACT, "email": "late@example.com"}, files={"resume": ("cv.pdf", pdf())}
        ).status_code
        == 404
    )
    assert len(storage.documents) == 1
    files = {"resume": ("cv.pdf", pdf())}
    with monkeypatch.context() as locked:
        blocked_upload, blocked_model = Mock(), Mock()
        locked.setattr(storage, "upload", blocked_upload)
        locked.setattr("backend.extraction_routes.extract", blocked_model)
        assert client.get(public).status_code == 404
        assert (
            client.post(
                f"{public}/resume-extraction",
                data={"ai_autofill": "yes", "ai_notice": NOTICE},
                files=files,
            ).status_code
            == 404
        )
        assert client.post(path, data=CONTACT, files=files).status_code == 404
        blocked_upload.assert_not_called()
        blocked_model.assert_not_called()
    for actor in (A, R, viewer):
        assert client.get("/api/jobs", headers=actor).status_code == 403
        assert client.get("/api/applications", headers=actor).status_code == 403
        assert client.post("/api/jobs", headers=actor, json=JOB).status_code == 403
    assert client.get("/api/settings/staff", headers=R).status_code == 200
    with client.app.state.session_factory() as db:
        assert db.get(Job, job["id"]) is not None
        assert len(list(db.scalars(select(Application)))) == 1
        seed.renew_monthly(db, db.get_one(Organization, org_id))
        db.commit()
    assert client.get(public).status_code == 200
    monkeypatch.setattr(storage, "upload", upload)
    assert (
        client.post(path, data={**CONTACT, "email": "renewed@example.com"}, files=files).status_code
        == 200
    )
    assert len(client.get("/api/applications", headers=viewer).json()) == 2
    for unavailable in (closed, draft, expired):
        url = f"/api/public/jobs/{unavailable['public_id']}"
        assert client.get(url).status_code == 404
        assert client.post(f"{url}/applications", data=CONTACT, files=files).status_code == 404
    for manual in (closed, expired):
        assert register(client, manual["id"]).status_code == 201
    assert len(client.get("/api/applications", headers=R).json()) == 4


def test_queue_preserves_remaining_delay_across_two_lockouts(pilot, monkeypatch):
    client, _, _ = pilot
    primary = make_job(client)
    separate = make_job(client, OUTSIDER)
    first = register(client, primary["id"]).json()
    second = register(client, separate["id"], staff=OUTSIDER).json()
    lock = datetime.now(UTC)
    now = lock + timedelta(days=9)
    monkeypatch.setattr(seed, "utcnow", lambda: now)
    with client.app.state.session_factory() as db:
        org = db.get_one(Organization, db.get_one(Job, primary["id"]).organization_id)
        outsider = db.get_one(Job, separate["id"]).organization_id
        org.subscription_expires_at = lock - GRACE
        run = ScreeningRun(
            organization_id=org.id,
            application_id=first["id"],
            job_id=primary["id"],
            request_key="paused-retry",
            input_versions={},
            configuration={
                "elapsed_seconds": 172800,
                "active_seconds": 60,
                "attempts": 4,
                "model_timeout": 30,
            },
            created_at=lock - timedelta(seconds=30),
            queued_at=lock - timedelta(seconds=3),
            available_at=lock + timedelta(seconds=60),
            status=Status.PENDING,
        )
        other = ScreeningRun(
            organization_id=outsider,
            application_id=second["id"],
            job_id=separate["id"],
            request_key="other-org",
            input_versions={},
            configuration=run.configuration,
            created_at=now - timedelta(seconds=10),
            available_at=now,
        )
        db.add_all([run, other])
        db.flush()
        assert claim_one(db, now, first["id"]) is None
        claimed = claim_one(db, now)
        assert claimed is not None and claimed.id == other.id
        seed.renew_monthly(db, org)
        db.flush()
        assert claim_one(db, now + timedelta(seconds=59), first["id"]) is None
        assert run.available_at == now + timedelta(seconds=60)
        org.subscription_expires_at = now + timedelta(seconds=30) - GRACE
        now += timedelta(days=4, seconds=30)
        seed.renew_monthly(db, org)
        db.flush()
        assert claim_one(db, now + timedelta(seconds=29), first["id"]) is None
        claimed = claim_one(db, now + timedelta(seconds=30), first["id"])
        assert claimed is not None and claimed.id == run.id
        assert claim_one(db, now + timedelta(seconds=30), first["id"]) is None
        assert len(list(db.scalars(select(SubscriptionLockout)))) == 2
        assert not list(db.scalars(select(JoinRequest)))
