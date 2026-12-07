import json
from io import BytesIO

import httpx
from backend.application_models import Application
from backend.config import NEMOTRON_FREE
from backend.extraction_models import ExtractionReceipt, ResumeQualifications
from backend.intake_ai import NOTICE
from backend.openrouter import OpenRouter
from docx import Document
from pilot_helpers import CONTACT, R, make_job
from pydantic import SecretStr
from sqlalchemy import select


def test_public_ai_opt_in_and_receipt(pilot):
    client, _, _ = pilot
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
    assert (
        client.post(
            f"{public}/applications", data={**contact, "ai_screening": "no"}, files=files
        ).status_code
        == 200
    )
    with client.app.state.session_factory() as db:
        row = db.scalar(select(Application).where(Application.job_id == job["id"]))
        assert row and row.ai_screening is False and not row.screening_pending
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
    saved = client.post(
        f"{manual}/applications",
        headers=R,
        files=files,
        data={
            **contact,
            "email": "second@example.com",
            "source": "Referral",
            "ai_screening": "yes",
            "extraction_receipt": receipt.json()["receipt"],
        },
    )
    assert saved.status_code == 201
    with client.app.state.session_factory() as db:
        row = db.get(Application, saved.json()["id"])
        assert row and row.ai_screening is True and row.screening_pending
        assert db.scalar(select(ResumeQualifications)) is not None
        assert db.scalar(select(ExtractionReceipt)) is None
