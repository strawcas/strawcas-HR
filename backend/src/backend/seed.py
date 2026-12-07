from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.application_models import Application, Note, Source
from backend.audit import record
from backend.config import Settings
from backend.errors import Problem
from backend.job_models import Job, Publication
from backend.jobs import new_job, stages
from backend.staff import invite, organization
from backend.staff_models import Membership, Organization, Role
from backend.supabase_auth import Auth


def setup(db: Session, settings: Settings, auth: Auth, email: str) -> Membership:
    key = settings.dev_supabase_project_ref
    org = db.scalar(select(Organization).where(Organization.setup_key == key))
    if org is None:
        org = Organization(name=settings.dev_organization_name, setup_key=key)
        db.add(org)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            org = db.scalars(select(Organization).where(Organization.setup_key == key)).one()
    organization(db, org.id, lock=True)
    existing = db.scalar(
        select(Membership)
        .where(
            Membership.organization_id == org.id,
            Membership.role == Role.ADMIN,
            Membership.state == "active",
        )
        .limit(1)
    )
    if existing:
        return existing
    pending = db.scalar(
        select(Membership)
        .where(
            Membership.organization_id == org.id,
            Membership.role == Role.ADMIN,
            Membership.state == "invited",
        )
        .order_by(Membership.id)
        .limit(1)
    )
    return invite(db, auth, org.id, pending.email if pending else email, Role.ADMIN, None)


def populate(db: Session, key: str) -> None:
    org = db.scalar(select(Organization).where(Organization.setup_key == key).with_for_update())
    if org is None:
        raise Problem(409, "Run setup before seeding sample recruitment records.")
    actor = db.scalar(
        select(Membership)
        .where(
            Membership.organization_id == org.id,
            Membership.role == Role.ADMIN,
            Membership.state == "active",
        )
        .limit(1)
    )
    if actor is None:
        raise Problem(409, "Accept the first admin invitation before running seed.")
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
