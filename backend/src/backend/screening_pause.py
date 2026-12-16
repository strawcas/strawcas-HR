from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backend.screening_models import ScreeningRun, Status
from backend.staff_models import SubscriptionLockout


def execution_deadline(run: ScreeningRun) -> datetime:
    return run.created_at + timedelta(
        seconds=int(run.configuration["elapsed_seconds"]), microseconds=run.paused_us
    )


def resume_queue(db: Session, org_id: str, locked_at: datetime, renewed_at: datetime) -> None:
    db.add(SubscriptionLockout(organization_id=org_id, started_at=locked_at, ended_at=renewed_at))
    runs = db.scalars(
        select(ScreeningRun)
        .where(
            ScreeningRun.organization_id == org_id,
            or_(
                ScreeningRun.status == Status.PENDING,
                and_(ScreeningRun.status == Status.RUNNING, ScreeningRun.lease_until <= renewed_at),
            ),
        )
        .with_for_update()
    )
    for run in runs:
        if run.status == Status.RUNNING:
            queued = run.lease_until or renewed_at
        elif run.queued_at is not None:
            queued = run.queued_at
        elif run.attempts and "finished_at" in run.attempts[-1]:
            queued = datetime.fromisoformat(run.attempts[-1]["finished_at"])
        else:
            queued = run.created_at
        pause = renewed_at - max(locked_at, queued)
        if pause > timedelta():
            run.paused_us += pause // timedelta(microseconds=1)
            if run.status == Status.PENDING:
                run.available_at = max(renewed_at, run.available_at + pause)
