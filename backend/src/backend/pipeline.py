from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.application_models import Application
from backend.applications import get_application
from backend.audit import Audit, record
from backend.errors import conflict, missing
from backend.job_models import DECISIONS, Stage, StageKind
from backend.jobs import get_job, stages
from backend.staff_models import Membership


def get_stage(db: Session, job_id: str, stage_id: str) -> Stage:
    stage = db.scalar(select(Stage).where(Stage.id == stage_id, Stage.job_id == job_id))
    if stage is None:
        raise missing()
    return stage


def move(
    db: Session,
    actor: Membership,
    application_id: str,
    stage_id: str,
    revision: int,
    *,
    reopen: bool,
) -> Application:
    row = get_application(db, actor.organization_id, application_id)
    get_job(db, actor.organization_id, row.job_id, lock=True)
    db.refresh(row)
    current = get_stage(db, row.job_id, row.stage_id)
    dest = get_stage(db, row.job_id, stage_id)
    if dest.archived:
        raise conflict("Choose an active destination stage.")
    if not reopen and row.stage_id == stage_id and revision == row.stage_revision - 1:
        previous = db.scalar(
            select(Audit.id).where(
                Audit.organization_id == actor.organization_id,
                Audit.entity_id == row.id,
                Audit.action == "application.moved",
                Audit.actor_id == actor.id,
                Audit.details["revision"].as_string() == str(row.stage_revision),
            )
        )
        if previous is not None:
            return row
    if revision != row.stage_revision:
        raise conflict("The application stage changed. Refresh and try again.")
    if reopen:
        if current.kind not in DECISIONS or dest.kind in DECISIONS:
            raise conflict("Reopen a decided application into an active nonterminal stage.")
    elif current.kind in DECISIONS or current.id == dest.id:
        raise conflict("Use Reopen to correct a decision, or choose a different stage.")
    row.stage_id = dest.id
    row.stage_revision += 1
    record(
        db,
        actor.organization_id,
        actor.id,
        "application.reopened" if reopen else "application.moved",
        "application",
        row.id,
        previous_stage_id=current.id,
        previous_stage=current.label,
        revision=str(row.stage_revision),
        stage_id=dest.id,
        stage=dest.label,
    )
    db.commit()
    return row


def configure(
    db: Session,
    actor: Membership,
    job_id: str,
    stage_id: str | None,
    label: str | None,
    archive: bool = False,
) -> Stage:
    job = get_job(db, actor.organization_id, job_id, lock=True)
    active = stages(db, job.id)
    row = get_stage(db, job.id, stage_id) if stage_id else None
    if row is not None and (row.kind != StageKind.INTERMEDIATE or row.archived):
        raise conflict("Only active intermediate stages can be changed.")
    if label and any(s.label.casefold() == label.casefold() and s != row for s in active):
        raise conflict("That stage name is already in use.")
    if row is None and label:
        intermediate = [stage for stage in active if stage.kind == StageKind.INTERMEDIATE]
        row = Stage(job_id=job.id, label=label, kind=StageKind.INTERMEDIATE, position=1)
        ordered = [active[0], *intermediate, row, *active[-2:]]
        for index, stage in enumerate(ordered):
            stage.position = index
        db.add(row)
        action = "stage.added"
    elif row is not None and archive:
        occupied = db.scalar(
            select(func.count())
            .select_from(Application)
            .where(
                Application.stage_id == row.id,
            )
        )
        if occupied:
            raise conflict("Move applications out of this stage before archiving it.")
        row.archived = True
        action = "stage.archived"
    elif row is not None and label:
        row.label = label
        action = "stage.renamed"
    else:
        raise conflict("Supply a stage name.")
    db.flush()
    record(
        db, job.organization_id, actor.id, action, "job", job.id, stage_id=row.id, stage=row.label
    )
    db.commit()
    return row


def reorder(db: Session, actor: Membership, job_id: str, ids: list[str]) -> list[Stage]:
    job = get_job(db, actor.organization_id, job_id, lock=True)
    active = stages(db, job.id)
    intermediate = {stage.id: stage for stage in active if stage.kind == StageKind.INTERMEDIATE}
    if set(ids) != set(intermediate) or len(ids) != len(intermediate):
        raise conflict("Provide all active intermediate stages exactly once.")
    ordered = [active[0], *(intermediate[stage_id] for stage_id in ids), *active[-2:]]
    for index, stage in enumerate(ordered):
        stage.position = index
    record(db, job.organization_id, actor.id, "stage.reordered", "job", job.id)
    db.commit()
    return ordered
