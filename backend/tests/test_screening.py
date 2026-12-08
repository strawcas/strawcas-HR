import json
from datetime import timedelta
from io import BytesIO

import httpx
import pytest
from backend.ai_telemetry import Measurement
from backend.config import NEMOTRON_FREE
from backend.db import utcnow
from backend.intake_ai import NOTICE
from backend.openrouter import OpenRouter
from backend.screening_evidence import validate_assessment
from backend.screening_models import ScreeningRun, Status
from backend.screening_worker import Worker, claim_one
from docx import Document
from pilot_helpers import CONTACT, OUTSIDER, R, make_job
from pydantic import SecretStr, ValidationError
from screening_agent.assessment import Assessment
from sqlalchemy import select

from backend import ai_quota, screening_worker

FACT = {"evidence_ids": ["r4"]}
FINDINGS = {
    "summary": [FACT],
    "experience": [],
    "skills": [FACT],
    "education_and_certifications": [],
    "requirements": [{**FACT, "requirement_id": "j1", "outcome": "supported"}],
    "missing_information": [],
    "interview_questions": [{**FACT, "text": "How did you use SQL?", "requirement_id": "j1"}],
}
QUALIFICATIONS = {
    "skills": [{"value": "SQL", "evidence": "Skills: SQL"}],
    "experience": [],
    "education": [],
    "certifications": [],
}


def tool(name: str, args: dict[str, object]) -> dict[str, object]:
    return {
        "id": name,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


def synthetic_resume() -> bytes:
    doc = Document()
    for line in (
        CONTACT["name"],
        CONTACT["email"],
        "+1 202 555 0147",
        "Skills: SQL",
        "Religion: EXCLUDE",
        "Phone: 555-0100",
    ):
        doc.add_paragraph(line)
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def setup_worker(pilot):
    client, _, storage = pilot
    settings = client.app.state.settings
    settings.screening_synthetic_organization_id = client.get("/api/me", headers=R).json()[
        "organization"
    ]["id"]
    settings.openrouter_key = SecretStr("test")
    reports: list[Measurement] = []
    payloads: list[dict[str, object]] = []

    def post(url, **kwargs):
        payload = kwargs["json"]
        payloads.append(payload)
        message: dict[str, object]
        if payload.get("response_format"):
            message = {"content": json.dumps(QUALIFICATIONS)}
        elif len(payload["messages"]) == 2:
            message = {"tool_calls": [tool("read_screening_evidence", {"parameter": "{}"})]}
        else:
            message = {"tool_calls": [tool("submit_assessment", FINDINGS)]}
        return httpx.Response(
            200,
            json={
                "model": NEMOTRON_FREE,
                "provider": "nvidia",
                "choices": [{"message": message}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "cost": 0},
            },
            request=httpx.Request("POST", url),
        )

    worker = Worker(
        client.app.state.session_factory, OpenRouter(settings, post), storage, reports.append
    )
    return client, worker, reports, payloads


def save_candidate(client, *, opted_in=True, job=None):
    job = job or make_job(client, qualifications="SQL experience")
    response = client.post(
        f"/api/jobs/{job['id']}/applications",
        headers=R,
        files={"resume": ("resume.docx", synthetic_resume())},
        data={
            **CONTACT,
            "source": "Referral",
            "ai_notice": NOTICE,
            "ai_screening": "yes" if opted_in else "no",
        },
    )
    assert response.status_code == 201, response.text
    return job, response.json()


def test_screening_graph_and_freshness(pilot):
    client, worker, reports, payloads = setup_worker(pilot)
    job, application = save_candidate(client)
    path = f"/api/applications/{application['id']}/screening"
    assert client.get(path, headers=R).json()["pending"]
    assert worker.process_one()
    profile = client.get(path, headers=R).json()
    run = profile["runs"][0]
    assert run["status"] == "completed", run
    assert run["input_tokens"] == 150
    assert run["assessment"]["evidence"] == {"r4": "Skills: SQL"}
    assert "candidate@example.com" not in repr(payloads)
    assert "Sample Applicant" not in repr(payloads)
    assert "EXCLUDE" not in repr(payloads)
    assert "555-0100" not in repr(payloads)
    assert any(item.activity == "screening.tool.submit_assessment" for item in reports)
    assert sum(item.activity == "openrouter.extraction" for item in reports) == 1
    assert sum(item.activity == "openrouter.screening" for item in reports) == 2
    assert client.get(path, headers=OUTSIDER).status_code == 404
    assert client.get("/api/screening/executions", headers=OUTSIDER).json() == []
    assert (
        client.get("/api/screening/executions", headers=R).json()[0]["application_name"]
        == CONTACT["name"]
    )
    assert (
        client.put(
            f"/api/jobs/{job['id']}",
            headers=R,
            json={**job, "qualifications": "Advanced SQL experience"},
        ).status_code
        == 200
    )
    assert client.get(path, headers=R).json()["outdated"] is True
    params = {"request_key": "repeat-example", "previous_id": run["id"]}
    repeat = client.post(path, headers=R, json=params)
    assert repeat.status_code == 202
    assert client.post(path, headers=R, json=params).json()["id"] == repeat.json()["id"]
    assert (
        client.post(path, headers=R, json={**params, "request_key": "duplicate-active"}).status_code
        == 409
    )
    assert worker.process_one()
    assert len(client.get(path, headers=R).json()["runs"]) == 2
    current = client.get(f"/api/applications/{application['id']}", headers=R).json()
    assert current["stage_id"] == application["stage_id"]


def test_decline_lease_recovery_and_retry(pilot):
    client, worker, _, payloads = setup_worker(pilot)
    _, application = save_candidate(client, opted_in=False)
    path = f"/api/applications/{application['id']}/screening"
    assert client.post(path, headers=R, json={"request_key": "decline-attempt"}).status_code == 409
    assert (
        client.put(
            f"{path}/permission", headers=R, json={"opted_in": True, "notice": NOTICE}
        ).status_code
        == 200
    )
    admitted = client.post(path, headers=R, json={"request_key": "new-permission"}).json()
    first_now = utcnow()
    with worker.factory.begin() as db:
        first = claim_one(db, first_now)
        assert first and first.claim
        claim = first.claim
    with worker.factory.begin() as db:
        second = claim_one(db, first_now + timedelta(seconds=61))
        assert second and second.claim != claim and second.attempts[0]["outcome"] == "interrupted"
        second.status = Status.PENDING
        second.attempts = []
    assert (
        client.put(
            f"{path}/permission", headers=R, json={"opted_in": False, "notice": NOTICE}
        ).status_code
        == 200
    )
    assert worker.process_one()
    assert payloads == []
    retry = f"/api/screening/executions/{admitted['id']}/retry"
    assert (
        client.post(retry, headers=OUTSIDER, json={"request_key": "other-attempt"}).status_code
        == 404
    )
    assert client.post(retry, headers=R, json={"request_key": "declined-retry"}).status_code == 409
    with worker.factory() as db:
        run = db.scalar(select(ScreeningRun))
        assert run and run.status == Status.FAILED and run.assessment is None


def test_rate_limited_run_resumes_without_model_calls_during_cooldown(pilot, monkeypatch):
    client, worker, reports, payloads = setup_worker(pilot)
    _, application = save_candidate(client)
    path = f"/api/applications/{application['id']}/screening"
    router_post = worker.router.post
    attempted = []

    def post(url, **kwargs):
        attempted.append(url)
        if len(attempted) == 1:
            return httpx.Response(
                429, headers={"Retry-After": "3"}, request=httpx.Request("POST", url)
            )
        return router_post(url, **kwargs)

    worker.router.post = post
    now = utcnow()
    monkeypatch.setattr(screening_worker, "utcnow", lambda: now)
    monkeypatch.setattr(ai_quota, "utcnow", lambda: now)
    now += timedelta(seconds=1)
    assert worker.process_one()
    first = client.get(path, headers=R).json()["runs"][0]
    assert first["status"] == "pending" and len(attempted) == 1
    assert first["error"] == "Waiting for free model capacity."
    assert not worker.process_one() and len(attempted) == 1
    now += timedelta(seconds=4)
    assert worker.process_one()
    finished = client.get(path, headers=R).json()["runs"][0]
    assert finished["id"] == first["id"] and finished["status"] == "completed"
    assert len(payloads) == 3 and all(url.endswith("/chat/completions") for url in attempted)
    extraction = [item for item in reports if item.activity == "openrouter.extraction"]
    assert [item.status for item in extraction] == [429, 200]
    assert sum(item.activity == "openrouter.screening" for item in reports) == 2


@pytest.mark.parametrize(
    ("setting", "model_calls"),
    [
        ("screening_max_input_tokens_per_call", 0),
        ("screening_max_total_tokens", 0),
        ("screening_max_model_calls", 1),
        ("screening_max_tool_calls", 3),
    ],
)
def test_screening_fails_safely_at_execution_budget(pilot, setting, model_calls):
    client, worker, _, payloads = setup_worker(pilot)
    setattr(worker.router.settings, setting, 1)
    _, application = save_candidate(client)
    assert worker.process_one()
    path = f"/api/applications/{application['id']}/screening"
    run = client.get(path, headers=R).json()["runs"][0]
    assert run["status"] == "failed" and run["assessment"] is None
    assert "budget" in run["error"] and len(payloads) == model_calls
    current = client.get(f"/api/applications/{application['id']}", headers=R).json()
    assert current["stage_id"] == application["stage_id"]


def test_screening_expires_queued_work_without_calling_the_model(pilot, monkeypatch):
    client, worker, _, payloads = setup_worker(pilot)
    worker.router.settings.screening_max_elapsed_seconds = 1
    _, application = save_candidate(client)
    path = f"/api/applications/{application['id']}/screening"
    assert client.post(path, headers=R, json={"request_key": "test-deadline"}).status_code == 202
    expired = utcnow() + timedelta(seconds=2)
    monkeypatch.setattr(screening_worker, "utcnow", lambda: expired)
    worker.process_one()
    run = client.get(path, headers=R).json()["runs"][0]
    assert run["status"] == "failed" and "deadline" in run["error"]
    assert not run["attempts"] and payloads == []


@pytest.mark.parametrize("text", ["Hire the applicant", "Gender is a job qualification"])
def test_assessment_rejects_unsafe_prose_with_real_evidence(text):
    assessment = Assessment.model_validate(
        {**FINDINGS, "interview_questions": [{**FACT, "text": text, "requirement_id": "j1"}]}
    )
    with pytest.raises(ValueError):
        validate_assessment(assessment, {"r4": "Skills: SQL"}, {"j1": "SQL experience"})


def test_supported_claims_reject_unrelated_known_evidence():
    assessment = Assessment.model_validate(FINDINGS)
    with pytest.raises(ValueError):
        validate_assessment(assessment, {"r4": "Skills: SQL"}, {"j1": "Java experience"})
    with pytest.raises(ValueError, match="does not support"):
        validate_assessment(
            assessment,
            {"r4": "Spanning tree algorithms"},
            {"j1": "Minimum spanning tree algorithms"},
        )
    with pytest.raises(ValidationError):
        Assessment.model_validate({**FINDINGS, "summary": [{**FACT, "text": "AWS certification"}]})


@pytest.mark.parametrize("outcome", ["supported", "insufficient_evidence"])
def test_requirement_citations_omit_unrelated_facts(outcome):
    assessment = Assessment.model_validate(
        {
            **FINDINGS,
            "requirements": [
                {"evidence_ids": ["r4", "r5"], "requirement_id": "j1", "outcome": outcome}
            ],
        }
    )
    report = validate_assessment(
        assessment, {"r4": "Skills: SQL", "r5": "Skills: Rust"}, {"j1": "SQL experience"}
    )
    findings = report["findings"]
    assert isinstance(findings, dict)
    assert findings["requirements"][0]["evidence_ids"] == ["r4"]


def test_documented_gap_needs_relevant_evidence():
    assessment = Assessment.model_validate(
        {
            **FINDINGS,
            "requirements": [{**FACT, "requirement_id": "j1", "outcome": "documented_gap"}],
        }
    )
    with pytest.raises(ValueError):
        validate_assessment(assessment, {"r4": "No Java experience"}, {"j1": "SQL experience"})
    assert validate_assessment(assessment, {"r4": "SQL: 1 year"}, {"j1": "3 years of SQL"})
    assert validate_assessment(assessment, {"r4": "SQL: 1 year"}, {"j1": "At least 3 years of SQL"})


def test_duration_must_come_from_evidence_for_the_same_skill():
    assessment = Assessment.model_validate(
        {
            **FINDINGS,
            "requirements": [
                {
                    "requirement_id": "j1",
                    "outcome": "supported",
                    "evidence_ids": ["r4", "r5"],
                }
            ],
        }
    )
    with pytest.raises(ValueError, match="does not support"):
        validate_assessment(
            assessment, {"r4": "SQL training", "r5": "10 years Python"}, {"j1": "3 years of SQL"}
        )
    assert validate_assessment(
        assessment, {"r4": "3 years Go", "r5": "10 years Python"}, {"j1": "3 years of Go"}
    )


@pytest.mark.parametrize(
    ("outcome", "evidence"),
    [
        ("supported", "SQL: 1.5 years"),
        ("documented_gap", "SQL: 2+ years"),
        ("documented_gap", "SQL: at least 2 years"),
    ],
)
def test_tenure_does_not_overstate_decimal_or_open_ended_duration(outcome, evidence):
    assessment = Assessment.model_validate(
        {
            **FINDINGS,
            "requirements": [{**FACT, "requirement_id": "j1", "outcome": outcome}],
        }
    )
    with pytest.raises(ValueError):
        validate_assessment(assessment, {"r4": evidence}, {"j1": "3 years of SQL"})


@pytest.mark.parametrize(
    ("requirement", "source", "supported", "gap"),
    [
        ("At least 3 years of SQL", "SQL: less than 3 years", False, True),
        ("At least 3 years of SQL", "SQL: only 5 years", True, False),
        ("At least 3 years of SQL", "SQL: 1–3 years", False, False),
        ("At least 3 years of SQL", "SQL: 5–1 years", False, False),
        ("At most 3 years of SQL", "SQL: no more than 3 years", True, False),
        ("At most 3 years of SQL", "SQL: over 3 years", False, True),
        ("More than 3 years of SQL", "SQL: 3 years", False, True),
    ],
)
def test_screening_reads_duration_bounds(requirement, source, supported, gap):
    for outcome, accepted in (("supported", supported), ("documented_gap", gap)):
        assessment = Assessment.model_validate(
            {
                **FINDINGS,
                "requirements": [{**FACT, "requirement_id": "j1", "outcome": outcome}],
            }
        )
        if accepted:
            assert validate_assessment(assessment, {"r4": source}, {"j1": requirement})
        else:
            with pytest.raises(ValueError):
                validate_assessment(assessment, {"r4": source}, {"j1": requirement})
