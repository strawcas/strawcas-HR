from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import aliased

from backend.application_models import Application
from backend.applications import get_application
from backend.audit import record
from backend.dependencies import Db, Recruitment, RecruitmentWriter
from backend.errors import Problem
from backend.extraction_models import ResumeQualifications
from backend.intake_ai import NOTICE
from backend.job_models import Job
from backend.recruitment_access import job_scope
from backend.screening import context, get_run, history, input_versions, start
from backend.screening_models import ScreeningRun, Status
from backend.staff_models import Role

router = APIRouter(prefix="/api")


class RunInput(BaseModel):
    request_key: Annotated[
        str, StringConstraints(min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    ]
    previous_id: str | None = None


class Permission(BaseModel):
    opted_in: bool
    notice: str


class RunView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    application_id: str
    job_id: str
    status: Status
    previous_id: str | None
    created_at: datetime
    available_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    model_used: str | None
    configuration: dict[str, int | str]
    attempts: list[dict[str, str]]
    active_ms: int
    input_tokens: int | None
    output_tokens: int | None
    cost: float | None
    retryable: bool = False


class RunDetail(RunView):
    assessment: dict[str, object] | None


class Activity(RunView):
    application_name: str
    job_title: str


class ScreeningView(BaseModel):
    ai_screening: bool | None
    pending: bool
    qualifications: dict[str, object] | None
    current_id: str | None
    current: RunDetail | None
    outdated: bool
    runs: list[RunDetail]


@router.get("/applications/{application_id}/screening", response_model=ScreeningView)
def detail(application_id: str, db: Db, staff: Recruitment):
    org = staff.organization_id
    applicant, job, document = context(db, staff, application_id)
    qualifications = db.get(ResumeQualifications, document.id) if document else None
    history_query = history(application_id, org)
    runs = list(db.scalars(history_query.limit(100)))
    current = db.scalar(history_query.where(ScreeningRun.status == Status.COMPLETED).limit(1))
    return ScreeningView(
        ai_screening=applicant.ai_screening,
        pending=applicant.screening_pending,
        qualifications=qualifications.qualifications if qualifications else None,
        current_id=current.id if current else None,
        current=RunDetail.model_validate(current) if current else None,
        outdated=bool(
            current and current.input_versions != input_versions(applicant, job, document)
        ),
        runs=[RunDetail.model_validate(run) for run in runs],
    )


@router.put("/applications/{application_id}/screening/permission")
def permission(application_id: str, choice: Permission, db: Db, staff: RecruitmentWriter):
    if choice.notice != NOTICE:
        raise Problem(422, "Use the current applicant AI notice.")
    applicant, _, _ = context(db, staff, application_id, lock=True)
    applicant.ai_screening = choice.opted_in
    applicant.ai_notice = choice.notice
    if not choice.opted_in:
        applicant.screening_pending = False
    record(
        db,
        staff.organization_id,
        staff.id,
        "screening.permission",
        "application",
        application_id,
        choice="opted_in" if choice.opted_in else "declined",
    )
    db.commit()
    return {"ai_screening": choice.opted_in}


@router.post("/applications/{application_id}/screening", status_code=202, response_model=RunView)
def request_run(
    application_id: str, payload: RunInput, request: Request, db: Db, staff: RecruitmentWriter
):
    get_application(db, staff, application_id)
    return start(
        db,
        request.app.state.settings,
        staff.organization_id,
        application_id,
        payload.request_key,
        actor_id=staff.id,
        previous_id=payload.previous_id,
    )


@router.post("/screening/executions/{run_id}/retry", status_code=202, response_model=RunView)
def retry_run(run_id: str, payload: RunInput, request: Request, db: Db, staff: RecruitmentWriter):
    original = get_run(db, staff.organization_id, run_id)
    get_application(db, staff, original.application_id)
    return start(
        db,
        request.app.state.settings,
        staff.organization_id,
        original.application_id,
        payload.request_key,
        actor_id=staff.id,
        previous_id=original.id,
        retry=True,
    )


@router.get("/screening/executions", response_model=list[Activity])
def activity(
    db: Db,
    staff: Recruitment,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    candidate = aliased(ScreeningRun)
    latest = (
        select(candidate.id)
        .where(candidate.application_id == Application.id)
        .order_by(
            candidate.created_at.desc(),
            candidate.id.desc(),
        )
        .limit(1)
        .correlate(Application)
        .scalar_subquery()
    )
    records = db.execute(
        select(
            ScreeningRun,
            Application.name,
            Job.title,
            Application.ai_screening,
            Application.ai_notice,
            latest.label("latest"),
        )
        .join(Application, Application.id == ScreeningRun.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(
            ScreeningRun.organization_id == staff.organization_id,
            job_scope(staff),
        )
        .order_by(ScreeningRun.created_at.desc(), ScreeningRun.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [
        Activity(
            **RunView.model_validate(run).model_dump(exclude={"retryable"}),
            application_name=name,
            job_title=title,
            retryable=bool(
                staff.role != Role.VIEWER
                and opted_in
                and notice == NOTICE
                and run.id == last
                and run.status == Status.FAILED
            ),
        )
        for run, name, title, opted_in, notice, last in records
    ]
