from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.audit import record
from backend.db import utcnow
from backend.errors import conflict, missing
from backend.job_models import DEFAULT_STAGES, Job, Publication, Stage
from backend.staff_models import Membership


def get_job(db: Session, org: str, job_id: str, *, lock: bool = False) -> Job:
    query = select(Job).where(Job.id == job_id, Job.organization_id == org)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise missing()
    return row


def list_jobs(db: Session, org: str) -> list[Job]:
    return list(
        db.scalars(
            select(Job)
            .where(Job.organization_id == org)
            .order_by(Job.created_at.desc(), Job.id.desc())
        )
    )


def is_open(job: Job, now: datetime) -> bool:
    return job.status == Publication.PUBLISHED and (job.deadline is None or now < job.deadline)


def public_job(db: Session, public_id: str) -> Job:
    row = db.scalar(select(Job).where(Job.public_id == public_id))
    if row is None or not is_open(row, utcnow()):
        raise missing()
    return row


def stages(db: Session, job_id: str) -> list[Stage]:
    return list(
        db.scalars(
            select(Stage)
            .where(Stage.job_id == job_id, ~Stage.archived)
            .order_by(Stage.position, Stage.id)
        )
    )


def new_job(db: Session, org: str, values: dict[str, object]) -> Job:
    row = Job(organization_id=org, **values)
    db.add(row)
    db.flush()
    db.add_all(
        [
            Stage(job_id=row.id, label=label, kind=kind, position=position, is_default=True)
            for position, (label, kind) in enumerate(DEFAULT_STAGES)
        ]
    )
    return row


def save_job(db: Session, actor: Membership, values: dict[str, object], job_id: str | None) -> Job:
    if job_id is None:
        row = new_job(db, actor.organization_id, values)
        action = "job.created"
    else:
        row = get_job(db, actor.organization_id, job_id, lock=True)
        for key, value in values.items():
            setattr(row, key, value)
        action = "job.updated"
    record(db, row.organization_id, actor.id, action, "job", row.id)
    db.commit()
    return row


def publish_or_close(db: Session, actor: Membership, job_id: str, action: str) -> Job:
    row = get_job(db, actor.organization_id, job_id, lock=True)
    source, dest = (
        (Publication.DRAFT, Publication.PUBLISHED)
        if action == "publish"
        else (Publication.PUBLISHED, Publication.CLOSED)
    )
    if row.status != source:
        raise conflict("The job cannot change to that publication status.")
    row.status = dest
    record(db, row.organization_id, actor.id, f"job.{dest}", "job", row.id)
    db.commit()
    return row
