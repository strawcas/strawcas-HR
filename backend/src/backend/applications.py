from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.application_models import Application, Note, Source
from backend.audit import record
from backend.documents import cleanup_document, current_document, publish_document, upload_pending
from backend.errors import Problem, conflict, missing
from backend.intake_ai import IntakeAI, consume_receipt
from backend.job_models import Job, Publication, Stage, StageKind
from backend.jobs import check_public_access, get_job
from backend.recruitment_access import job_scope, require_recruitment
from backend.resumes import Resume
from backend.staff_models import Membership
from backend.storage import Storage

DUPLICATE = "An application with this email already exists for the job."
MANUAL_INTAKE = IntakeAI()


@dataclass(frozen=True)
class Intake:
    name: str
    email: str
    phone: str
    additional_info: str
    source: Source


def get_application(db: Session, actor: str | Membership, application_id: str) -> Application:
    row = db.scalar(
        select(Application)
        .join(Job)
        .where(
            Application.id == application_id,
            job_scope(actor),
        )
    )
    if row is None:
        raise missing()
    return row


def listing(
    db: Session,
    actor: str | Membership,
    search: str = "",
    job_id: str | None = None,
    stage_id: str | None = None,
    source: Source | None = None,
    stage_kind: str | None = None,
    since: datetime | None = None,
    stage_label: str | None = None,
    until: datetime | None = None,
    default_stage: bool = False,
) -> list[Application]:
    query = (
        select(Application)
        .join(Job)
        .join(Stage, Application.stage_id == Stage.id)
        .where(
            job_scope(actor),
        )
    )
    if search:
        query = query.where(
            Application.name.icontains(search, autoescape=True)
            | Application.email.icontains(search, autoescape=True)
        )
    if job_id:
        query = query.where(Application.job_id == job_id)
    if stage_id:
        query = query.where(Application.stage_id == stage_id)
    if source:
        query = query.where(Application.source == source)
    if stage_kind:
        query = query.where(Stage.kind == stage_kind)
    if since:
        query = query.where(Application.created_at >= since)
    if stage_label:
        query = query.where(Stage.label == stage_label)
    if until:
        query = query.where(Application.created_at <= until)
    if default_stage:
        query = query.where(Stage.is_default)
    return list(db.scalars(query.order_by(Application.created_at.desc(), Application.id.desc())))


def eligible(db: Session, job: Job, actor: Membership | None) -> None:
    if actor is None:
        check_public_access(db, job)
    elif job.status == Publication.DRAFT:
        raise conflict("Publish the job before registering applicants.")


def duplicate(db: Session, job_id: str, email: str, excluding: str | None = None) -> bool:
    return (
        db.scalar(
            select(Application.id).where(
                Application.job_id == job_id,
                Application.email == email,
                Application.id != excluding,
            )
        )
        is not None
    )


def register(
    db: Session,
    storage: Storage,
    job: Job,
    intake: Intake,
    resume: Resume | None,
    actor: Membership | None = None,
    ai: IntakeAI = MANUAL_INTAKE,
) -> Application | None:
    eligible(db, job, actor)
    org, job_id = job.organization_id, job.id
    doc = upload_pending(db, storage, job_id, resume) if resume else None
    doc_id = doc.id if doc else None
    try:
        if actor is not None:
            require_recruitment(db, actor, write=True, fresh=True)
        job = get_job(db, actor if actor is not None else org, job_id, lock=True)
        db.refresh(job)
        eligible(db, job, actor)
        if duplicate(db, job_id, intake.email):
            raise conflict(DUPLICATE)
        applied = db.scalars(
            select(Stage.id).where(
                Stage.job_id == job_id,
                Stage.kind == StageKind.APPLIED,
            )
        ).one()
        row = Application(
            job_id=job_id,
            stage_id=applied,
            name=intake.name,
            email=intake.email,
            phone=intake.phone,
            additional_info=intake.additional_info,
            source=intake.source,
            ai_screening=ai.choice,
            ai_notice=ai.notice,
            screening_pending=ai.choice is True and doc is not None,
        )
        db.add(row)
        db.flush()
        if doc is not None and resume is not None:
            publish_document(doc, row.id)
            consume_receipt(db, job_id, doc.id, resume, ai)
        record(
            db,
            org,
            actor.id if actor else None,
            "application.received",
            "application",
            row.id,
            source=intake.source,
        )
        db.commit()
        return row
    except (Problem, SQLAlchemyError) as error:
        db.rollback()
        is_duplicate = (isinstance(error, Problem) and error.detail == DUPLICATE) or (
            isinstance(error, IntegrityError) and duplicate(db, job_id, intake.email)
        )
        if doc_id:
            cleanup_document(db, storage, doc_id)
        if is_duplicate:
            if actor is None:
                return None
            raise conflict(DUPLICATE) from None
        if isinstance(error, SQLAlchemyError):
            raise Problem(503, "The application could not be saved.") from None
        raise


def update_contact(
    db: Session,
    actor: Membership,
    row: Application,
    values: dict[str, object],
) -> Application:
    org, job_id, row_id = actor.organization_id, row.job_id, row.id
    get_job(db, actor, job_id, lock=True)
    db.refresh(row)
    for key, value in values.items():
        setattr(row, key, value)
    record(db, org, actor.id, "application.updated", "application", row_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if duplicate(db, job_id, str(values["email"]), row_id):
            raise conflict(DUPLICATE) from None
        raise
    return row


def add_note(db: Session, actor: Membership, row: Application, text: str) -> Note:
    note = Note(application_id=row.id, author_id=actor.id, text=text)
    db.add(note)
    db.flush()
    record(db, actor.organization_id, actor.id, "application.note_added", "application", row.id)
    db.commit()
    return note


def replace_resume(
    db: Session,
    storage: Storage,
    actor: Membership,
    row: Application,
    resume: Resume,
) -> None:
    doc = upload_pending(db, storage, row.job_id, resume)
    doc_id = doc.id
    try:
        require_recruitment(db, actor, write=True, fresh=True)
        get_job(db, actor, row.job_id, lock=True)
        old = current_document(db, row.id)
        if old:
            old.state = "cleanup"
        publish_document(doc, row.id)
        record(
            db, actor.organization_id, actor.id, "application.resume_updated", "application", row.id
        )
        db.commit()
    except (Problem, SQLAlchemyError) as error:
        db.rollback()
        cleanup_document(db, storage, doc_id)
        if isinstance(error, Problem):
            raise
        raise Problem(503, "The résumé update could not be saved.") from None
    if old:
        cleanup_document(db, storage, old.id)
