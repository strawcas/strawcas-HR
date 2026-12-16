from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

from backend.db import utcnow
from backend.dependencies import Db, Recruitment, RecruitmentWriter
from backend.job_models import Job, Publication, StageKind
from backend.jobs import get_job, is_open, list_jobs, public_job, publish_or_close, save_job, stages
from backend.staff_routes import EventView, Name, events

router = APIRouter(prefix="/api")
Paragraph = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]


class JobInput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: Name
    department: Name
    location: Name
    employment_type: Name
    description: Paragraph
    responsibilities: Paragraph
    qualifications: Paragraph
    deadline: AwareDatetime | None = None


class StageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    label: str
    kind: StageKind


class JobView(JobInput):
    id: str
    public_id: str
    status: Publication


class JobDetail(JobView):
    stages: list[StageView]


@router.get("/jobs", response_model=list[JobView])
def jobs(db: Db, actor: Recruitment, active: bool = False) -> list[Job]:
    rows = list_jobs(db, actor)
    now = utcnow()
    return [row for row in rows if is_open(row, now)] if active else rows


@router.post("/jobs", status_code=201, response_model=JobView)
def create_job(payload: JobInput, db: Db, actor: RecruitmentWriter) -> Job:
    return save_job(db, actor, payload.model_dump(), None)


@router.get("/jobs/{job_id}", response_model=JobDetail)
def detail(job_id: str, db: Db, actor: Recruitment) -> JobDetail:
    job = get_job(db, actor, job_id)
    return JobDetail(
        **JobView.model_validate(job).model_dump(),
        stages=[StageView.model_validate(stage) for stage in stages(db, job.id)],
    )


@router.put("/jobs/{job_id}", response_model=JobView)
def update_job(job_id: str, payload: JobInput, db: Db, actor: RecruitmentWriter) -> Job:
    return save_job(db, actor, payload.model_dump(), job_id)


class PublicationView(JobView):
    history: list[EventView]


@router.post("/jobs/{job_id}/publication/{action}", response_model=PublicationView)
def change_publication(
    job_id: str, action: Literal["publish", "close"], db: Db, actor: RecruitmentWriter
) -> PublicationView:
    job = publish_or_close(db, actor, job_id, action)
    return PublicationView(
        **JobView.model_validate(job).model_dump(),
        history=events(db, actor.organization_id, job.id),
    )


@router.get("/public/jobs/{public_id}", response_model=JobInput)
def public_detail(public_id: str, db: Db) -> Job:
    return public_job(db, public_id)
