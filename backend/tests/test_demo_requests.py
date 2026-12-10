from asyncio import run
from collections.abc import AsyncIterator
from email.message import EmailMessage
from smtplib import SMTPRecipientsRefused
from ssl import CERT_REQUIRED
from unittest.mock import Mock

import httpx
import pytest
from backend.api import create_app
from backend.config import Settings
from backend.db import Base
from backend.demo_models import Confirmation, DemoRequest
from backend.hostinger_smtp import SENDER
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pilot_helpers import R, make_job
from pydantic import SecretStr
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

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
        assert row.confirmation_status == Confirmation.UNCONFIRMED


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


@pytest.mark.parametrize("implicit_tls", [True, False])
def test_smtp_sends_one_confirmation_after_database_commit(tmp_path, monkeypatch, implicit_tls):
    settings = Settings.isolated(tmp_path / "demo.sqlite3")
    settings.smtp_username = SENDER
    settings.smtp_password = SecretStr("offline-password")
    settings.smtp_use_ssl = implicit_tls
    settings.smtp_port = 465 if implicit_tls else 587
    app = create_app(settings)
    connection = Mock()
    connect = Mock(return_value=connection)
    adapter = "SMTP_SSL" if implicit_tls else "SMTP"
    monkeypatch.setattr(f"backend.hostinger_smtp.{adapter}", connect)
    recipient = "Demo@Example.com"

    def capture(message: EmailMessage, *, from_addr: str, to_addrs: list[str]) -> None:
        assert message["From"] == from_addr == SENDER
        assert to_addrs == ["Demo@example.com"]
        assert message["To"] == to_addrs[0]
        assert message["Subject"] == "We received your Strawcas HR demo request"
        assert message.get_content_type() == "multipart/alternative"
        plain = message.get_body(preferencelist=("plain",))
        styled = message.get_body(preferencelist=("html",))
        assert plain is not None and styled is not None
        for part in (plain, styled):
            body = part.get_content()
            assert "Demo request received" in body
            assert "Thank you for requesting a Strawcas HR demo." in body
            assert "We will contact you at this address about the demo." in body
            assert "You received this confirmation because" in body
            assert to_addrs[0] not in body
        assert '<table role="presentation"' in styled.get_content()
        assert DEMO["full_name"] not in message.as_string()
        assert DEMO["company_name"] not in message.as_string()
        assert DEMO["job_title"] not in message.as_string()
        with app.state.session_factory() as db:
            committed = db.scalars(select(DemoRequest)).one()
            assert committed.work_email == DEMO["work_email"]
            assert committed.confirmation_status == Confirmation.PENDING

    connection.send_message.side_effect = capture
    with app.state.session_factory() as db:
        Base.metadata.create_all(db.get_bind())
    with TestClient(app) as client:
        assert client.post(PATH, json={**DEMO, "work_email": recipient}).status_code == 202
        assert client.post(PATH, json=DEMO).status_code == 202
        with app.state.session_factory() as db:
            assert (
                db.scalars(select(DemoRequest)).one().confirmation_status == Confirmation.ACCEPTED
            )
    assert connect.call_args.args == ("smtp.hostinger.com", settings.smtp_port)
    assert connect.call_args.kwargs["timeout"] == settings.smtp_timeout_seconds
    if implicit_tls:
        context = connect.call_args.kwargs["context"]
        connection.starttls.assert_not_called()
    else:
        connection.starttls.assert_called_once()
        context = connection.starttls.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == CERT_REQUIRED
    connection.login.assert_called_once_with(SENDER, "offline-password")
    connection.send_message.assert_called_once()
    connection.close.assert_called_once()


@pytest.mark.parametrize(
    ("operation", "error", "category"),
    [
        (
            "send_message",
            SMTPRecipientsRefused({"demo@example.com": (550, b"private response")}),
            "smtp_error",
        ),
        ("send_message", TimeoutError("private response"), "timeout"),
        (
            "login",
            UnicodeEncodeError("ascii", "é", 0, 1, "private response"),
            "configuration_error",
        ),
    ],
)
def test_confirmation_failure_preserves_request_and_does_not_retry(
    tmp_path, monkeypatch, caplog, operation: str, error: Exception, category: str
):
    settings = Settings.isolated(tmp_path / "demo.sqlite3")
    settings.smtp_username = SENDER
    settings.smtp_password = SecretStr("offline-password")
    app = create_app(settings)
    connection = Mock()
    getattr(connection, operation).side_effect = error
    monkeypatch.setattr("backend.hostinger_smtp.SMTP_SSL", Mock(return_value=connection))
    with app.state.session_factory() as db:
        Base.metadata.create_all(db.get_bind())
    with TestClient(app) as client:
        accepted = client.post(PATH, json={**DEMO, "additional_info": "Synthetic request"})
        repeated = client.post(PATH, json=DEMO)
        assert accepted.status_code == repeated.status_code == 202
        assert accepted.json() == repeated.json()
        with app.state.session_factory() as db:
            row = db.scalars(select(DemoRequest)).one()
            assert row.confirmation_status == Confirmation.UNCONFIRMED
            assert row.additional_info == "Synthetic request"
            assert f"{category} request_id={row.id}" in caplog.text
    assert DEMO["work_email"] not in caplog.text
    assert "private response" not in caplog.text
    getattr(connection, operation).assert_called_once()


@pytest.mark.parametrize("fail_at", [1, 2])
def test_demo_commit_failures_preserve_receipt_semantics(tmp_path, fail_at: int):
    sender = Mock(return_value=None)
    app = create_app(Settings.isolated(tmp_path / "demo.sqlite3"), send_demo_confirmation=sender)
    with app.state.session_factory() as db:
        Base.metadata.create_all(db.get_bind())
    commits = 0

    def fail_commit(_db: Session) -> None:
        nonlocal commits
        commits += 1
        if commits == fail_at:
            raise SQLAlchemyError("Synthetic commit failure")

    event.listen(app.state.session_factory, "before_commit", fail_commit)
    with TestClient(app) as client:
        receipt = client.post(PATH, json=DEMO)
        with app.state.session_factory() as db:
            row = db.scalars(select(DemoRequest)).one_or_none()
        if fail_at == 1:
            assert receipt.status_code == 503 and row is None
            sender.assert_not_called()
        else:
            assert receipt.status_code == 202 and row is not None
            assert row.confirmation_status == Confirmation.PENDING
            assert client.post(PATH, json=DEMO).json() == receipt.json()
            sender.assert_called_once()
