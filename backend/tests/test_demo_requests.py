from asyncio import run
from collections.abc import AsyncIterator

import httpx
import pytest
from backend.demo_models import DemoRequest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pilot_helpers import R, make_job
from sqlalchemy import select

PATH = "/api/demo-requests"
DEMO = {
    "full_name": "Demo Contact",
    "work_email": "demo@example.com",
    "company_name": "Example Studio",
    "company_size": "11-50",
    "job_title": "Recruiting Lead",
}


def test_demo_acceptance_is_anonymous_and_idempotent(pilot):
    client: TestClient = pilot[0]
    first = client.post(PATH, json={**DEMO, "full_name": "  Demo Contact  "})
    assert first.status_code == 202
    assert first.json() == {"message": "Thank you. Your demo request has been received."}
    duplicate = client.post(
        PATH, json={**DEMO, "work_email": "  DEMO@Example.COM  ", "full_name": "Replacement"}
    )
    trap = client.post(PATH, json={"website": "https://example.com"})
    assert duplicate.status_code == trap.status_code == 202
    assert duplicate.json() == trap.json() == first.json()
    assert isinstance(client.app, FastAPI)
    with client.app.state.session_factory() as db:
        row = db.scalars(select(DemoRequest)).one()
        assert row.full_name == "Demo Contact" and row.work_email == DEMO["work_email"]
        assert row.additional_info is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("full_name", " "),
        ("work_email", "contact at example.com"),
        ("work_email", "Demo Contact <demo@example.com>"),
        ("company_name", "X" * 161),
        ("company_size", "unknown"),
        ("job_title", "Recruiter\x00"),
        ("additional_info", "X" * 2001),
    ],
)
def test_demo_field_errors_are_safe(pilot, field: str, value: str):
    response = pilot[0].post(PATH, json={**DEMO, field: value})
    assert response.status_code == 422
    assert response.json() == {
        "detail": "Check the demo request fields.",
        "fields": [["body", field]],
    }


def test_demo_bounds_and_validates_json_before_saving(pilot):
    client: TestClient = pilot[0]

    async def oversized() -> AsyncIterator[bytes]:
        yield b"[" * 17_000
        yield b"[" * 17_000

    async def stream_request() -> None:
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(
            transport=transport, base_url=str(client.base_url)
        ) as streaming:
            request = streaming.build_request("POST", PATH, headers=headers, content=oversized())
            assert "content-length" not in request.headers
            assert (await streaming.send(request)).status_code == 413

    headers = {"Content-Type": "application/json"}
    malformed = client.post(PATH, headers=headers, content=b'{"work_email": "not complete"')
    assert malformed.status_code == 422
    assert malformed.json() == {"detail": "Check the demo request fields."}
    assert (
        client.post(PATH, headers=headers, content=b'{"website": NaN}').json() == malformed.json()
    )
    declared = client.post(PATH, headers=headers, content=b" " * 32_769)
    assert declared.status_code == 413
    run(stream_request())
    assert (
        client.post(PATH, content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 422
    )


def test_demo_limit_uses_connection_and_leaves_other_intake_available(pilot):
    client = pilot[0]
    job = make_job(client)
    for _ in range(5):
        assert client.post(PATH, json=DEMO).status_code == 202
    assert (
        client.post(PATH, json=DEMO, headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 429
    )
    public = f"/api/public/jobs/{job['public_id']}"
    assert client.post(f"{public}/applications").status_code == 422
    assert client.post(f"{public}/resume-extraction").status_code == 422
    assert client.get(PATH).status_code == client.get(PATH, headers=R).status_code == 405
