from sqlalchemy import false, select
from sqlalchemy.orm import Session, aliased

from backend.db import utcnow
from backend.errors import Problem
from backend.job_models import Job
from backend.staff import organization
from backend.staff_models import Membership, Role, ViewerRecruiter
from backend.subscriptions import permits_recruitment


def job_scope(actor: Membership | str):
    if isinstance(actor, str):
        return Job.organization_id == actor
    same_org = Job.organization_id == actor.organization_id
    if actor.role == Role.ADMIN:
        return same_org
    if actor.role == Role.RECRUITER:
        return same_org & (Job.creator_id == actor.id)
    if actor.role == Role.VIEWER:
        return same_org & Job.creator_id.in_(viewer_scope(actor))
    return false()


def viewer_scope(actor: Membership):
    recruiter = aliased(Membership)
    return (
        select(ViewerRecruiter.recruiter_id)
        .join(recruiter, recruiter.id == ViewerRecruiter.recruiter_id)
        .where(
            ViewerRecruiter.viewer_id == actor.id,
            recruiter.organization_id == actor.organization_id,
            recruiter.state == "active",
            recruiter.role == Role.RECRUITER,
        )
    )


def require_recruitment(
    db: Session, actor: Membership, *, write: bool = False, fresh: bool = False
) -> Membership:
    if fresh:
        db.refresh(actor)
    if actor.state != "active" or actor.role not in (Role.ADMIN, Role.RECRUITER, Role.VIEWER):
        raise Problem(403, "A recruitment role is required.")
    if write and actor.role == Role.VIEWER:
        raise Problem(403, "Your role has read-only recruitment access.")
    org = organization(db, actor.organization_id)
    if not permits_recruitment(db, org, utcnow()):
        raise Problem(403, "Recruitment requires an active organization subscription.")
    return actor
