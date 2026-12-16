from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from backend.application_models import Application
from backend.application_routes import ListApplication, summary
from backend.audit import Audit
from backend.db import utcnow
from backend.dependencies import Db, Recruitment
from backend.job_models import DEFAULT_STAGES, Job, Stage
from backend.job_routes import JobView
from backend.jobs import is_open, list_jobs
from backend.recruitment_access import job_scope
from backend.staff_models import Role
from backend.staff_routes import EventView, events

router = APIRouter(prefix="/api")


class StageCount(BaseModel):
    label: str
    count: int
    stage_id: str | None = None
    stage_kind: str | None = None
    job_id: str | None = None


class Dashboard(BaseModel):
    total_applicants: int
    active_jobs: int
    new_applications: int
    since: datetime
    until: datetime
    hired: int
    rejected: int
    stages: list[StageCount]
    jobs: list[JobView]
    recent: list[ListApplication]
    activity: list[EventView]


@router.get("/dashboard")
def dashboard(db: Db, actor: Recruitment) -> Dashboard:
    org = actor.organization_id
    now = utcnow()
    since = now - timedelta(days=7)
    scope = job_scope(actor)
    jobs = list_jobs(db, actor)
    active = [job for job in jobs if is_open(job, now)]
    rows = db.execute(
        select(Application, Job, Stage)
        .join(Job, Application.job_id == Job.id)
        .join(Stage, Application.stage_id == Stage.id)
        .where(scope)
        .order_by(Application.created_at.desc(), Application.id.desc())
        .limit(8)
    ).all()
    groups = db.execute(
        select(Stage, Job, func.count(Application.id))
        .join(Job, Stage.job_id == Job.id)
        .outerjoin(Application, Application.stage_id == Stage.id)
        .where(
            scope,
            ~Stage.archived,
        )
        .group_by(Stage.id, Job.id)
        .order_by(Job.title, Stage.position, Stage.id)
    ).all()
    standard = {
        label: StageCount(label=label, count=0, stage_kind=kind) for label, kind in DEFAULT_STAGES
    }
    custom = []
    for stage, job, count in groups:
        if (
            stage.is_default
            and stage.label in standard
            and standard[stage.label].stage_kind == stage.kind
        ):
            standard[stage.label].count += count
        else:
            custom.append(
                StageCount(
                    label=f"{stage.label} · {job.title}",
                    count=count,
                    stage_id=stage.id,
                    job_id=job.id,
                )
            )
    recent_count = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .join(Job)
            .where(
                scope,
                Application.created_at >= since,
                Application.created_at <= now,
            )
        )
        or 0
    )
    visible_jobs = select(Job.id).where(scope)
    visible_applications = select(Application.id).where(Application.job_id.in_(visible_jobs))
    visible_activity = ((Audit.entity_type == "job") & Audit.entity_id.in_(visible_jobs)) | (
        (Audit.entity_type == "application") & Audit.entity_id.in_(visible_applications)
    )
    return Dashboard(
        total_applicants=sum(count for _, _, count in groups),
        active_jobs=len(active),
        new_applications=recent_count,
        since=since,
        until=now,
        hired=standard["Hired"].count,
        rejected=standard["Rejected"].count,
        stages=[*standard.values(), *custom],
        jobs=[JobView.model_validate(job) for job in active[:8]],
        recent=[summary(row, job, stage) for row, job, stage in rows],
        activity=events(
            db, org, limit=12, scope=None if actor.role == Role.ADMIN else visible_activity
        ),
    )
