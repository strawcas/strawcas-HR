import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.application_models import Application, Document
from backend.applications import get_application
from backend.audit import record
from backend.config import Settings
from backend.db import utcnow
from backend.documents import current_document
from backend.errors import Problem, conflict, missing
from backend.intake_ai import NOTICE, digest
from backend.job_models import Job
from backend.jobs import get_job
from backend.screening_models import ScreeningRun, Status
from backend.staff import organization
from backend.staff_models import Membership, Organization
from backend.subscriptions import permits_recruitment, recruiting_organizations

ACTIVE = (Status.PENDING, Status.RUNNING)


def context(
    db: Session, actor: str | Membership, application_id: str, *, lock: bool = False
) -> tuple[Application, Job, Document | None]:
    applicant = get_application(db, actor, application_id)
    job = get_job(db, actor, applicant.job_id, lock=lock)
    if lock:
        db.refresh(applicant)
    return applicant, job, current_document(db, application_id)


def input_versions(applicant: Application, job: Job, document: Document | None) -> dict[str, str]:
    return {
        "applicant": digest(applicant.additional_info),
        "job": digest(
            json.dumps([job.title, job.description, job.responsibilities, job.qualifications])
        ),
        "resume": document.id if document else "",
    }


def snapshot(settings: Settings) -> dict[str, int | str]:
    return {
        "model": settings.openrouter_screening_model,
        "extraction_model": settings.openrouter_extraction_model,
        "provider": settings.provider_for(extraction=False),
        "extraction_provider": settings.provider_for(extraction=True),
        "elapsed_seconds": settings.screening_max_elapsed_seconds,
        "active_seconds": settings.screening_max_active_seconds,
        "model_timeout": settings.screening_model_timeout_seconds,
        "attempts": settings.screening_max_attempts,
        "model_calls": settings.screening_max_model_calls,
        "tool_calls": settings.screening_max_tool_calls,
        "input_tokens": settings.screening_max_input_tokens_per_call,
        "output_tokens": settings.screening_max_output_tokens_per_call,
        "total_tokens": settings.screening_max_total_tokens,
    }


def history(application_id: str, org: str):
    return (
        select(ScreeningRun)
        .where(
            ScreeningRun.application_id == application_id,
            ScreeningRun.organization_id == org,
        )
        .order_by(ScreeningRun.created_at.desc(), ScreeningRun.id.desc())
    )


def get_run(db: Session, org: str, run_id: str) -> ScreeningRun:
    row = db.scalar(
        select(ScreeningRun).where(ScreeningRun.id == run_id, ScreeningRun.organization_id == org)
    )
    if row is None:
        raise missing()
    return row


def opted_in(applicant: Application) -> bool:
    return applicant.ai_screening is True and applicant.ai_notice == NOTICE


def start(
    db: Session,
    settings: Settings,
    org: str,
    application_id: str,
    key: str,
    *,
    actor_id: str | None = None,
    previous_id: str | None = None,
    retry: bool = False,
) -> ScreeningRun:
    applicant, job, document = context(db, org, application_id, lock=True)
    if not permits_recruitment(db, organization(db, org), utcnow()):
        raise Problem(403, "Recruitment requires an active organization subscription.")
    query = history(application_id, org)
    existing = db.scalar(query.where(ScreeningRun.request_key == key))
    if existing is not None:
        return existing
    if not opted_in(applicant):
        raise conflict("The applicant has not opted into AI screening.")
    if document is None:
        raise conflict("Upload a résumé before requesting AI screening.")
    latest = db.scalar(query.limit(1))
    if latest and latest.status in ACTIVE:
        raise conflict("A screening request is already active.")
    if previous_id != (latest.id if latest else None) or (
        retry and (latest is None or latest.status != Status.FAILED)
    ):
        raise conflict("The screening history has changed. Refresh and try again.")
    execution = ScreeningRun(
        organization_id=org,
        application_id=applicant.id,
        job_id=job.id,
        request_key=key,
        previous_id=previous_id,
        input_versions=input_versions(applicant, job, document),
        configuration=snapshot(settings),
    )
    applicant.screening_pending = False
    db.add(execution)
    db.flush()
    record(
        db,
        org,
        actor_id,
        "screening.requested",
        "application",
        applicant.id,
        execution_id=execution.id,
    )
    db.commit()
    return execution


def reconcile_one(db: Session, settings: Settings, application_id: str | None = None) -> bool:
    query = (
        select(Application.id, Job.organization_id)
        .join(Job)
        .join(Organization, Organization.id == Job.organization_id)
        .where(
            Application.screening_pending.is_(True),
            recruiting_organizations(db, utcnow()),
        )
        .order_by(Application.created_at)
        .limit(1)
    )
    if application_id is not None:
        query = query.where(Application.id == application_id)
    pending = db.execute(query).first()
    if pending is None:
        return False
    application_id, org = pending
    applicant, _, doc = context(db, org, application_id, lock=True)
    if not permits_recruitment(db, organization(db, org), utcnow()):
        return False
    if not applicant.screening_pending:
        return False
    if not opted_in(applicant) or doc is None or db.scalar(history(application_id, org).limit(1)):
        applicant.screening_pending = False
        db.commit()
    else:
        try:
            start(db, settings, org, application_id, "automatic")
        except Problem as error:
            if error.status != 403:
                raise
            return False
    return True
