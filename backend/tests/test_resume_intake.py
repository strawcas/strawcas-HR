import json
from datetime import timedelta
from io import BytesIO

import httpx
import pytest
from backend.application_models import Application
from backend.config import NEMOTRON_FREE
from backend.db import utcnow
from backend.extraction import Extraction
from backend.extraction_models import ExtractionReceipt, ResumeQualifications
from backend.intake_ai import NOTICE, digest, purge_receipts, store_receipt
from backend.job_models import Job
from backend.openrouter import OpenRouter
from backend.resumes import Resume
from docx import Document
from pilot_helpers import CONTACT, OUTSIDER, R, make_job, pdf
from pydantic import SecretStr
from sqlalchemy import select


def test_public_ai_opt_in_and_receipt(pilot):
    client, _, storage = pilot
    job = make_job(client)
    org = client.get("/api/me", headers=R).json()["organization"]["id"]
    settings = client.app.state.settings
    settings.screening_synthetic_organization_id = org
    settings.openrouter_key = SecretStr("synthetic")
    calls: list[object] = []

    def post(_url, **kwargs):
        calls.append(kwargs["json"])
        fields = {
            "name": "Casey Example",
            "email": "casey@example.com",
            "phone": "+1 202 555 0147",
            "skills": [{"value": "SQL", "evidence": "Skills: SQL"}],
            "experience": [],
            "education": [],
            "certifications": [],
        }
        return httpx.Response(
            200,
            json={
                "model": NEMOTRON_FREE,
                "choices": [{"message": {"content": json.dumps(fields)}}],
            },
            request=httpx.Request("POST", "https://example.test"),
        )

    client.app.state.openrouter = OpenRouter(settings, post)
    document = Document()
    for line in ("Casey Example", "casey@example.com", "+1 202 555 0147", "Skills: SQL"):
        document.add_paragraph(line)
    stream = BytesIO()
    document.save(stream)
    files = {"resume": ("resume.docx", stream.getvalue())}
    public = f"/api/public/jobs/{job['public_id']}"
    assert client.post(f"{public}/resume-extraction", files=files).status_code == 422
    assert calls == []
    autofill = client.post(
        f"{public}/resume-extraction", files=files, data={"ai_autofill": "yes", "ai_notice": NOTICE}
    )
    assert autofill.status_code == 200
    assert autofill.json()["email"] == "casey@example.com"
    assert len(calls) == 1
    contact = {**CONTACT, "ai_notice": NOTICE, "extraction_receipt": autofill.json()["receipt"]}
    submitted = client.post(
        f"{public}/applications", data={**contact, "ai_screening": "no"}, files=files
    )
    repeated = client.post(
        f"{public}/applications", data={**contact, "ai_screening": "no"}, files=files
    )
    assert submitted.status_code == repeated.status_code == 200
    assert submitted.json() == repeated.json()
    assert len(storage.documents) == 1
    with client.app.state.session_factory() as db:
        row = db.scalars(select(Application).where(Application.job_id == job["id"])).one()
        assert row.ai_screening is False and not row.screening_pending
        assert row.name == CONTACT["name"] and row.email == CONTACT["email"]
        assert db.scalar(select(ExtractionReceipt)) is None
        assert db.scalar(select(ResumeQualifications)) is None
    assert len(calls) == 1

    manual = f"/api/jobs/{job['id']}"
    receipt = client.post(
        f"{manual}/resume-extraction",
        headers=R,
        files=files,
        data={"ai_autofill": "yes", "ai_notice": NOTICE},
    )
    assert receipt.status_code == 200
    staff_data = {
        **contact,
        "email": "second@example.com",
        "source": "Referral",
        "ai_screening": "yes",
        "extraction_receipt": receipt.json()["receipt"],
    }
    storage.fail_upload = True
    assert (
        client.post(f"{manual}/applications", headers=R, files=files, data=staff_data).status_code
        == 503
    )
    storage.fail_upload = False
    with client.app.state.session_factory() as db:
        assert db.get(ExtractionReceipt, digest(staff_data["extraction_receipt"])) is not None
    saved = client.post(
        f"{manual}/applications",
        headers=R,
        files=files,
        data=staff_data,
    )
    assert saved.status_code == 201
    with client.app.state.session_factory() as db:
        row = db.get(Application, saved.json()["id"])
        assert row and row.ai_screening is True and row.screening_pending
        assert db.scalar(select(ResumeQualifications)) is not None
        assert db.scalar(select(ExtractionReceipt)) is None
        saved_job = db.get(Job, job["id"])
        assert saved_job is not None
        saved_job.deadline = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.post(f"{public}/resume-extraction", files=files).status_code == 404
    consent = {"ai_autofill": "yes", "ai_notice": NOTICE}
    assert (
        client.post(f"{manual}/resume-extraction", headers=R, files=files, data=consent).status_code
        == 200
    )
    assert client.post(f"{manual}/publication/close", headers=R).status_code == 200
    assert (
        client.post(f"{manual}/resume-extraction", headers=R, files=files, data=consent).status_code
        == 200
    )


def test_extraction_denials_make_no_model_calls(pilot):
    client, _, _ = pilot
    job = make_job(client)
    draft = make_job(client, publish=False)
    settings = client.app.state.settings
    settings.openrouter_key = SecretStr("synthetic")
    client.app.state.openrouter = OpenRouter(
        settings, lambda *_, **__: pytest.fail("Unexpected model call")
    )
    consent = {"ai_autofill": "yes", "ai_notice": NOTICE}
    file = {"resume": ("resume.pdf", pdf())}
    route = f"/api/jobs/{job['id']}/resume-extraction"
    assert client.post(route, files=file, data=consent).status_code == 401
    assert client.post(route, files=file, data=consent, headers=OUTSIDER).status_code == 404
    assert (
        client.post(
            f"/api/jobs/{draft['id']}/resume-extraction", files=file, data=consent, headers=R
        ).status_code
        == 409
    )
    public = f"/api/public/jobs/{job['public_id']}/resume-extraction"
    assert (
        client.post(
            "/api/public/jobs/unknown/resume-extraction", files=file, data=consent
        ).status_code
        == 404
    )
    assert client.post(public, files=file, data=consent).status_code == 422
    assert (
        client.post(
            public, files={"resume": ("invalid.docx", b"invalid")}, data=consent
        ).status_code
        == 422
    )
    assert client.post(public, headers={"Content-Length": str(12 * 1024 * 1024)}).status_code == 413
    assert client.post(public, content=iter([b" " * (11 * 1024 * 1024)])).status_code == 413
    assert client.post(f"/api/jobs/{job['id']}/publication/close", headers=R).status_code == 200
    assert client.post(public, files=file, data=consent).status_code == 404


@pytest.mark.parametrize("staff", [False, True])
@pytest.mark.parametrize("truncated", [False, True])
def test_autofill_keeps_verified_contacts_when_qualifications_fail(pilot, staff, truncated):
    client, _, _ = pilot
    job = make_job(client)
    settings = client.app.state.settings
    settings.screening_synthetic_organization_id = client.get("/api/me", headers=R).json()[
        "organization"
    ]["id"]
    settings.openrouter_key = SecretStr("synthetic")
    contact = dict(name="Casey Example", email="casey@example.com", phone="+1 202 555 0147")
    if truncated:
        content = json.dumps(contact)[:-1] + ', "skills":[{"value":"SQL'
    else:
        content = json.dumps(
            dict(
                **contact,
                skills=[{"value": "SQL queries", "evidence": "Skills: SQL"}],
                experience=[],
                education=[],
                certifications=[],
            )
        )

    def post(url, **kwargs):
        schema = kwargs["json"]["response_format"]["json_schema"]["schema"]
        assert list(schema["properties"])[:3] == list(contact)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"model": NEMOTRON_FREE, "choices": [{"message": {"content": content}}]},
        )

    client.app.state.openrouter = OpenRouter(settings, post)
    document = Document()
    for line in (contact["name"], f"{contact['email']} | {contact['phone']}", "Skills: SQL"):
        document.add_paragraph(line)
    output = BytesIO()
    document.save(output)
    files = {"resume": ("resume.docx", output.getvalue())}
    route = f"/api/jobs/{job['id']}" if staff else f"/api/public/jobs/{job['public_id']}"
    headers = R if staff else {}
    response = client.post(
        f"{route}/resume-extraction",
        headers=headers,
        files=files,
        data={"ai_autofill": "yes", "ai_notice": NOTICE},
    )
    assert response.status_code == 200
    assert response.json() == {**contact, "receipt": ""}
    assert "Set-Cookie" not in response.headers
    submitted = client.post(
        f"{route}/applications",
        headers=headers,
        files=files,
        data={**contact, "source": "Referral", "ai_notice": NOTICE, "ai_screening": "yes"},
    )
    assert submitted.status_code == (201 if staff else 200)
    with client.app.state.session_factory() as db:
        row = db.scalars(select(Application).where(Application.job_id == job["id"])).one()
        assert row.screening_pending
        assert db.scalar(select(ExtractionReceipt)) is None
        assert db.scalar(select(ResumeQualifications)) is None


@pytest.mark.parametrize("mismatch", ["job", "staff", "file", "expired", "consumed"])
def test_extraction_receipt_cannot_attach_to_a_different_intake(pilot, mismatch):
    client, _, storage = pilot
    job = make_job(client)
    original_job = make_job(client) if mismatch == "job" else job
    contents = pdf()
    original_file = contents if mismatch != "file" else contents + b"\n"
    owner = "different-session" if mismatch == "staff" else R["Authorization"]
    result = Extraction(
        name=None, email=None, phone=None, skills=[], experience=[], education=[], certifications=[]
    )
    with client.app.state.session_factory() as db:
        token = store_receipt(db, original_job["id"], Resume("pdf", original_file), owner, result)
        if mismatch == "expired":
            receipt = db.get(ExtractionReceipt, digest(token))
            assert receipt is not None
            receipt.expires_at = utcnow() - timedelta(seconds=1)
            db.commit()

    def submit(email):
        response = client.post(
            f"/api/jobs/{job['id']}/applications",
            headers=R,
            files={"resume": ("resume.pdf", contents)},
            data={
                **CONTACT,
                "email": email,
                "ai_notice": NOTICE,
                "ai_screening": "yes",
                "source": "Referral",
                "extraction_receipt": token,
            },
        )
        assert response.status_code == 201

    if mismatch == "consumed":
        submit("receipt-first@example.com")
    submit("receipt-next@example.com")
    with client.app.state.session_factory.begin() as db:
        assert len(db.scalars(select(ResumeQualifications)).all()) == int(mismatch == "consumed")
        if mismatch == "expired":
            assert db.get(ExtractionReceipt, digest(token)) is not None
            purge_receipts(db)
            assert db.get(ExtractionReceipt, digest(token)) is None
    assert contents in storage.documents.values()


def test_extraction_quota_uses_the_peer_despite_spoofed_forwarding(pilot):
    client, _, _ = pilot
    job = make_job(client)
    settings = client.app.state.settings
    settings.screening_synthetic_organization_id = client.get("/api/me", headers=R).json()[
        "organization"
    ]["id"]
    settings.openrouter_key = SecretStr("synthetic")
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs["json"]["model"])
        fields = dict(
            name=None,
            email=None,
            phone=None,
            skills=[],
            experience=[],
            education=[],
            certifications=[],
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "model": NEMOTRON_FREE,
                "choices": [{"message": {"content": json.dumps(fields)}}],
            },
        )

    client.app.state.openrouter = OpenRouter(settings, post)
    document = Document()
    document.add_paragraph("Skills: SQL")
    output = BytesIO()
    document.save(output)
    for index in range(5):
        reply = client.post(
            f"/api/public/jobs/{job['public_id']}/resume-extraction",
            headers={"X-Forwarded-For": f"192.0.2.{index + 1}"},
            data={"ai_autofill": "yes", "ai_notice": NOTICE},
            files={"resume": ("resume.docx", output.getvalue())},
        )
        assert reply.status_code == (200 if index < 4 else 429)
    assert calls == [NEMOTRON_FREE] * 4


@pytest.mark.parametrize("upstream_status", [402, 403, 429, 503])
def test_extraction_returns_safe_provider_errors(pilot, upstream_status):
    client, _, _ = pilot
    job = make_job(client)
    settings = client.app.state.settings
    settings.screening_synthetic_organization_id = client.get("/api/me", headers=R).json()[
        "organization"
    ]["id"]
    settings.openrouter_key = SecretStr("synthetic")
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(
            upstream_status,
            request=httpx.Request("POST", url),
            headers={"Retry-After": "3"},
            json={
                "error": {
                    "message": "Private provider diagnostic",
                    "metadata": {
                        "limit_source": "openrouter_workspace_budget",
                    },
                }
            },
        )

    client.app.state.openrouter = OpenRouter(settings, post)
    document = Document()
    document.add_paragraph("Skills: SQL")
    output = BytesIO()
    document.save(output)
    response = client.post(
        f"/api/public/jobs/{job['public_id']}/resume-extraction",
        data={"ai_autofill": "yes", "ai_notice": NOTICE},
        files={"resume": ("resume.docx", output.getvalue())},
    )
    assert response.status_code == (429 if upstream_status == 429 else 503)
    assert "Private provider diagnostic" not in response.text
    if upstream_status == 429:
        assert response.headers["Retry-After"] == "3"
    assert len(calls) == 1 and calls[0]["model"] == NEMOTRON_FREE
    assert calls[0]["provider"]["allow_fallbacks"] is False and "models" not in calls[0]
    submitted = client.post(
        f"/api/public/jobs/{job['public_id']}/applications",
        data={**CONTACT, "ai_notice": NOTICE, "ai_screening": "no"},
        files={"resume": ("resume.docx", output.getvalue())},
    )
    assert submitted.status_code in (200, 201, 202), submitted.text
    assert len(calls) == 1
