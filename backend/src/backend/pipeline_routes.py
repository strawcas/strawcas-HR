from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from backend.application_routes import ApplicationView
from backend.dependencies import Db, Recruitment, RecruitmentWriter
from backend.job_routes import StageView
from backend.jobs import get_job, stages
from backend.pipeline import configure, move, reorder

router = APIRouter(prefix="/api")


class StageInput(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class StageOrder(BaseModel):
    stage_ids: list[str]


class MoveInput(BaseModel):
    stage_id: str
    revision: Annotated[int, Field(ge=0)]


@router.get("/jobs/{job_id}/stages", response_model=list[StageView])
def list_stages(job_id: str, db: Db, actor: Recruitment):
    return stages(db, get_job(db, actor, job_id).id)


@router.post("/jobs/{job_id}/stages", status_code=201, response_model=StageView)
def add_stage(job_id: str, payload: StageInput, db: Db, actor: RecruitmentWriter):
    return configure(db, actor, job_id, None, payload.label)


@router.put("/jobs/{job_id}/stages", response_model=list[StageView])
def order_stages(job_id: str, payload: StageOrder, db: Db, actor: RecruitmentWriter):
    return reorder(db, actor, job_id, payload.stage_ids)


@router.patch("/jobs/{job_id}/stages/{stage_id}", response_model=StageView)
def rename_stage(job_id: str, stage_id: str, payload: StageInput, db: Db, actor: RecruitmentWriter):
    return configure(db, actor, job_id, stage_id, payload.label)


@router.delete("/jobs/{job_id}/stages/{stage_id}", response_model=StageView)
def archive_stage(job_id: str, stage_id: str, db: Db, actor: RecruitmentWriter):
    return configure(db, actor, job_id, stage_id, None, archive=True)


@router.post("/applications/{application_id}/decision/{action}", response_model=ApplicationView)
def change_stage(
    application_id: str,
    action: Literal["move", "reopen"],
    payload: MoveInput,
    db: Db,
    actor: RecruitmentWriter,
):
    return move(
        db, actor, application_id, payload.stage_id, payload.revision, reopen=action == "reopen"
    )
