"""AWS pilot only. Notify after commit and check the durable queue before starting a VM."""

import json
import logging
import os
from collections.abc import Callable
from contextlib import closing
from functools import cache
from typing import Any
from uuid import UUID

from backend.application_models import Application
from backend.audit import record
from backend.db import engine_for, utcnow
from backend.documents import current_document
from backend.intake_ai import purge_receipts
from backend.screening import opted_in, reconcile_one
from backend.screening_models import ScreeningRun, Status
from sqlalchemy import ColumnElement, and_, event, or_, select
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)
PENDING = "screening_notifications"


def notify(application_id: str) -> None:
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "lambda",
        config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}),
    )
    response = client.invoke(
        FunctionName=os.environ["SCREENING_DISPATCHER"],
        InvocationType="Event",
        Payload=json.dumps({"application_id": application_id}).encode(),
    )
    if response["StatusCode"] != 202:
        raise RuntimeError("Dispatcher did not accept the event.")


def watch_commits(factory: sessionmaker[Session], send: Callable[[str], None] = notify) -> None:
    @event.listens_for(factory, "after_flush")
    def collect(db: Session, _context: object) -> None:
        for row in db.new:
            if isinstance(row, Application) and row.screening_pending:
                db.info.setdefault(PENDING, set()).add(row.id)
            elif isinstance(row, ScreeningRun) and row.status == Status.PENDING:
                db.info.setdefault(PENDING, set()).add(row.application_id)

    @event.listens_for(factory, "after_rollback")
    def discard(db: Session) -> None:
        db.info.pop(PENDING, None)

    @event.listens_for(factory, "after_commit")
    def dispatch(db: Session) -> None:
        if db.in_nested_transaction():
            return
        for application_id in db.info.pop(PENDING, ()):
            try:
                send(application_id)
            except Exception:
                # The request is committed. The recovery schedule will see the same row.
                logger.warning("Screening notification failed. Pending work retained.")


def due() -> ColumnElement[bool]:
    now = utcnow()
    return or_(
        and_(ScreeningRun.status == Status.PENDING, ScreeningRun.available_at <= now),
        and_(ScreeningRun.status == Status.RUNNING, ScreeningRun.lease_until <= now),
    )


def recovery_batch(db: Session) -> list[str]:
    purge_receipts(db)
    pending = select(Application.id, Application.created_at).where(Application.screening_pending)
    runs = select(ScreeningRun.application_id, ScreeningRun.available_at).where(due())
    work = pending.union_all(runs).subquery()
    return list(db.scalars(select(work.c.id).order_by(work.c.created_at).limit(25)))


def ready(db: Session, application_id: str) -> str | None:
    run = db.scalar(
        select(ScreeningRun)
        .where(ScreeningRun.application_id == application_id, due())
        .with_for_update(skip_locked=True)
    )
    if run is None:
        return None
    applicant = db.get(Application, application_id)
    if applicant and opted_in(applicant) and current_document(db, application_id):
        return run.id

    # A queued request can lose consent before delivery. Close it without starting AgentCore.
    from backend.screening_worker import end

    end(run, utcnow(), Status.FAILED, "Screening requires current consent and a résumé.")
    record(
        db,
        run.organization_id,
        None,
        "screening.failed",
        "application",
        application_id,
        execution_id=run.id,
    )
    return None


def invoke(application_id: str, run_id: str) -> bool:
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "bedrock-agentcore",
        config=Config(connect_timeout=10, read_timeout=260, retries={"total_max_attempts": 1}),
    )
    result = client.invoke_agent_runtime(
        agentRuntimeArn=os.environ["AGENT_RUNTIME_ARN"],
        qualifier="DEFAULT",
        # Overlapping deliveries share one session. The worker claims the job atomically.
        runtimeSessionId=str(UUID(run_id)),
        contentType="application/json",
        accept="application/json",
        payload=json.dumps({"action": "tick", "application_id": application_id}).encode(),
    )
    with closing(result["response"]) as response:
        data = json.load(response)
    if result["statusCode"] != 200 or data.get("status") != "ok":
        raise RuntimeError("Unexpected screening result.")
    return data["processed"]


@cache
def database() -> sessionmaker[Session]:
    from aws_settings import settings

    return sessionmaker(engine_for(settings().database_url), expire_on_commit=False)


def handler(message: dict[str, str], context: Any) -> dict[str, int]:
    from aws_settings import settings

    try:
        factory = database()
        if message == {"action": "check"}:
            with factory() as db:
                db.execute(select(ScreeningRun.id).where(due()).limit(1))
            return {"checked": 1, "invocations": 0}
        if message == {}:
            with factory.begin() as db:
                candidates = recovery_batch(db)
        else:
            candidates = [message["application_id"]]

        calls = processed = failures = 0
        for application_id in candidates:
            if context.get_remaining_time_in_millis() < 275_000:
                break
            try:
                with factory() as db:
                    reconcile_one(db, settings(), application_id)
                with factory.begin() as db:
                    run_id = ready(db, application_id)
                if run_id:
                    calls += 1
                    processed += int(invoke(application_id, run_id))
            except Exception as error:
                logger.error("Screening delivery failed (%s).", type(error).__name__)
                failures += 1
        summary = {"invocations": calls, "processed": processed, "failures": failures}
        print(json.dumps(summary))
        if failures:
            raise RuntimeError("One or more screening deliveries failed.")
        return summary
    except Exception as error:
        raise RuntimeError(f"Screening dispatch failed ({type(error).__name__}).") from None
