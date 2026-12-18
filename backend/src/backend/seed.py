from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.application_models import Application, Note, Source
from backend.audit import record
from backend.config import Settings
from backend.db import utcnow
from backend.errors import Problem
from backend.job_models import Job, Publication
from backend.jobs import new_job, stages
from backend.screening_pause import resume_queue
from backend.staff_models import Membership, Organization
from backend.subscriptions import Plan, access


def setup(db: Session, settings: Settings, email: str, *, renew: bool = False) -> Membership:
    key = settings.dev_supabase_project_ref
    candidates = db.execute(
        select(Organization, Membership)
        .join(Membership, Organization.management_id == Membership.id)
        .where(
            Organization.name == settings.dev_organization_name,
            Membership.email == email,
            Membership.user_id.is_not(None),
            Membership.state == "active",
        )
        .with_for_update(of=Organization)
    ).all()
    if len(candidates) != 1:
        raise Problem(
            409,
            "Create or rename the designated test organization with the verified test admin first.",
        )
    org, manager = candidates[0]
    if (
        org.setup_key not in (None, key)
        or db.scalar(
            select(Organization.id).where(Organization.setup_key == key, Organization.id != org.id)
        )
        is not None
    ):
        raise Problem(409, "The development fixture points to a different organization.")
    org.setup_key = key
    if org.subscription_expires_at is None or renew:
        renew_monthly(db, org)
    db.commit()
    return manager


def renew_monthly(db: Session, org: Organization) -> None:
    now = utcnow()
    expires = org.subscription_expires_at
    previous = access(db, org, now)
    if previous.locked_at and not previous.allowed and previous.locked_at < now:
        resume_queue(db, org.id, previous.locked_at, now)
    org.subscription_plan = Plan.MONTHLY
    org.subscription_expires_at = max(now, expires or now) + timedelta(days=30)


def populate(db: Session, key: str) -> None:
    org = db.scalar(select(Organization).where(Organization.setup_key == key).with_for_update())
    if org is None:
        raise Problem(409, "Run setup before seeding sample recruitment records.")
    actor = db.get(Membership, org.management_id) if org.management_id else None
    if actor is None or actor.state != "active":
        raise Problem(409, "The synthetic organization requires an active management account.")
    for slug, title, status in (
        ("coordinator", "Recruitment Coordinator", Publication.PUBLISHED),
        ("designer", "Product Designer", Publication.CLOSED),
    ):
        job_key = f"{org.id}:{slug}"
        if db.scalar(select(Job.id).where(Job.seed_key == job_key)):
            continue
        job = new_job(
            db,
            org.id,
            {
                "seed_key": job_key,
                "creator_id": actor.id,
                "title": title,
                "department": "People & Operations",
                "location": "Manila · Hybrid",
                "employment_type": "Full-time",
                "status": status,
                "description": f"Help our sample team grow as a {title.lower()}.",
                "responsibilities": "Coordinate with team members and document project progress.",
                "qualifications": "Relevant experience and clear written communication.",
            },
        )
        active_stages = stages(db, job.id)
        record(db, org.id, actor.id, "job.created", "job", job.id)
        record(db, org.id, actor.id, "job.published", "job", job.id)
        if status == Publication.CLOSED:
            record(db, org.id, actor.id, "job.closed", "job", job.id)
        for index, name in enumerate(("Mika Ramos", "Jamie Flores", "Nico Cruz")):
            stage = active_stages[index if status == Publication.PUBLISHED else index + 3]
            row = Application(
                seed_key=f"{job_key}:{index}",
                job_id=job.id,
                stage_id=stage.id,
                name=name,
                email=f"{slug}.{index}@example.com",
                phone="+1 202 555 0100",
                source=Source.REFERRAL,
                stage_revision=int(stage.id != active_stages[0].id),
            )
            db.add(row)
            db.flush()
            record(
                db,
                org.id,
                actor.id,
                "application.received",
                "application",
                row.id,
                source=Source.REFERRAL,
            )
            if row.stage_revision:
                record(
                    db,
                    org.id,
                    actor.id,
                    "application.moved",
                    "application",
                    row.id,
                    previous_stage_id=active_stages[0].id,
                    previous_stage=active_stages[0].label,
                    stage_id=stage.id,
                    stage=stage.label,
                )
            db.add(Note(application_id=row.id, author_id=actor.id, text="Synthetic pilot sample."))
            record(db, org.id, actor.id, "application.note_added", "application", row.id)
    db.commit()
